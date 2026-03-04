from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd

from .analytics import build_result_bundle, export_results, plot_nav_curve


@dataclass
class BacktestConfig:
    init_cash: float
    trade_time: str = "09:00:00"
    tradeable_rate: float = 0.2
    fee_rate: float = 0.0003
    stamp_duty_rate: float = 0.001
    trade_unit: int = 100


class DataProvider:
    """
    你只需要实现 get_daily_data(date, time, symbols)：
    返回列至少包含：
    - date, time, symbol
    - ref_price, trade_price
    - adj_factor_ratio
    - trade_unit
    - volume
    - buy_trading_status (bool/int)
    - sell_trading_status (bool/int)
    """

    def __init__(self, market_data: pd.DataFrame) -> None:
        self.market_data = market_data.copy()
        self.market_data["date"] = pd.to_datetime(self.market_data["date"])
        self.market_data["time"] = self.market_data["time"].astype(str)

    def get_daily_data(
        self, date: pd.Timestamp, trade_time: str, symbols: List[str]
    ) -> pd.DataFrame:
        return self.market_data[
            (self.market_data["date"] == pd.to_datetime(date))
            & (self.market_data["time"] == str(trade_time))
            & (self.market_data["symbol"].isin(symbols))
        ].copy()


class PortfolioBacktester:
    def __init__(self, cfg: BacktestConfig, data_provider: DataProvider) -> None:
        self.cfg = cfg
        self.dp = data_provider

    @staticmethod
    def _round_to_unit(shares: float, unit: int) -> int:
        return int(np.round(shares / unit) * unit)

    def _prepare_weights(self, target_weights: pd.DataFrame) -> pd.DataFrame:
        tw = target_weights.copy()
        tw["date"] = pd.to_datetime(tw["date"])
        return tw.sort_values(["date", "symbol"])

    def _get_market_data(self, date: pd.Timestamp, symbols: List[str]) -> pd.DataFrame:
        md = self.dp.get_daily_data(date, self.cfg.trade_time, symbols).copy()
        if md.empty:
            return md
        if "trade_price" not in md.columns:
            md["trade_price"] = md["ref_price"]
        if "trade_unit" not in md.columns:
            md["trade_unit"] = self.cfg.trade_unit
        md["buy_trading_status"] = md["buy_trading_status"].astype(bool)
        md["sell_trading_status"] = md["sell_trading_status"].astype(bool)
        return md

    def _calc_total_value(
        self,
        cash: float,
        holdings: Dict[str, int],
        md_map: Dict[str, Dict[str, float]],
    ) -> float:
        total_value = cash
        for symbol, shares in holdings.items():
            if symbol not in md_map:
                continue
            px = float(md_map[symbol]["ref_price"])
            adj_ratio = float(md_map[symbol].get("adj_factor_ratio", 1.0))
            total_value += px * adj_ratio * shares
        return total_value

    def _calc_target_shares(
        self,
        symbols: List[str],
        holdings: Dict[str, int],
        w_map: Dict[str, float],
        md_map: Dict[str, Dict[str, float]],
        total_value: float,
    ) -> Dict[str, int]:
        target_shares: Dict[str, int] = {}
        for symbol in symbols:
            weight = float(w_map.get(symbol, 0.0))
            if symbol not in md_map or md_map[symbol]["ref_price"] <= 0:
                target_shares[symbol] = holdings.get(symbol, 0)
                continue
            unit = int(md_map[symbol].get("trade_unit", self.cfg.trade_unit))
            price = float(md_map[symbol]["ref_price"])
            target_value = total_value * weight
            desired = target_value / price
            target_shares[symbol] = self._round_to_unit(desired, unit) # 这一步中的trade unit 因股票而异
        return target_shares

    def _build_orders(
        self,
        date: pd.Timestamp,
        symbols: List[str],
        holdings: Dict[str, int],
        target_shares: Dict[str, int],
        order_rows: List[Dict[str, object]],
    ) -> tuple[list[Dict[str, object]], list[Dict[str, object]]]:
        sells: list[Dict[str, object]] = []
        buys: list[Dict[str, object]] = []
        for symbol in symbols:
            cur_n = holdings.get(symbol, 0)
            tgt_n = target_shares.get(symbol, cur_n)
            delta = tgt_n - cur_n
            if delta == 0:
                continue
            side = "buy" if delta > 0 else "sell"
            order = {"date": date, "symbol": symbol, "side": side, "volume": abs(int(delta))}
            order_rows.append(order)
            (buys if side == "buy" else sells).append(order)
        return sells, buys

    def _exec_order(
        self,
        date: pd.Timestamp,
        order: Dict[str, object],
        md_map: Dict[str, Dict[str, float]],
        holdings: Dict[str, int],
        cash: float,
        trade_rows: List[Dict[str, object]],
    ) -> float:
        symbol = str(order["symbol"])
        side = str(order["side"])
        req_vol = int(order["volume"])
        row = md_map[symbol]

        status_ok = row["buy_trading_status"] if side == "buy" else row["sell_trading_status"]
        if not status_ok:
            fill = 0
        else:
            max_fill = int(np.floor(float(row["volume"]) * self.cfg.tradeable_rate)) # 计算可以最大成交的部分
            fill = min(req_vol, max_fill)
            unit = int(row.get("trade_unit", self.cfg.trade_unit))
            fill = int(np.floor(fill / unit) * unit) # 实际可以交易的部分

        if fill <= 0: # 如果可以供成交的部分不到一手则直接返回现金，在交易记录上fillvolume为0
            trade_rows.append(
                {
                    "date": date,
                    "symbol": symbol,
                    "side": side,
                    "req_volume": req_vol,
                    "fill_volume": 0,
                    "trade_price": np.nan,
                    "turnover": 0.0,
                    "fee": 0.0,
                    "stamp_duty": 0.0,
                }
            )
            return cash
        price = float(row["trade_price"])
        turnover = fill * price
        fee = turnover * self.cfg.fee_rate
        stamp = turnover * self.cfg.stamp_duty_rate if side == "sell" else 0.0

        if side == "buy":
            cash -= turnover + fee
            holdings[symbol] = holdings.get(symbol, 0) + fill
        else:
            fill = min(fill, holdings.get(symbol, 0))
            turnover = fill * price
            fee = turnover * self.cfg.fee_rate
            stamp = turnover * self.cfg.stamp_duty_rate
            cash += turnover - fee - stamp
            holdings[symbol] = holdings.get(symbol, 0) - fill
            if holdings[symbol] == 0:
                holdings.pop(symbol, None)

        trade_rows.append(
            {
                "date": date,
                "symbol": symbol,
                "side": side,
                "req_volume": req_vol,
                "fill_volume": fill,
                "trade_price": price,
                "turnover": turnover,
                "fee": fee,
                "stamp_duty": stamp,
            }
        )
        return cash

    def _calc_eod_value(
        self,
        date: pd.Timestamp,
        cash: float,
        holdings: Dict[str, int],
        md_map: Dict[str, Dict[str, float]],
        holding_rows: List[Dict[str, object]],
    ) -> float:
        eod_value = cash
        for symbol, shares in holdings.items():
            if symbol in md_map:
                eod_value += shares * float(md_map[symbol]["ref_price"])
            holding_rows.append({"date": date, "symbol": symbol, "shares": shares})
        return eod_value

    def run(self, target_weights: pd.DataFrame) -> Dict[str, pd.DataFrame]:
        tw = self._prepare_weights(target_weights)
        all_dates = sorted(tw["date"].unique())

        holdings: Dict[str, int] = {}
        cash = float(self.cfg.init_cash)

        daily_rows: List[Dict[str, object]] = []
        holding_rows: List[Dict[str, object]] = []
        trade_rows: List[Dict[str, object]] = []
        order_rows: List[Dict[str, object]] = []

        for date in all_dates:
            tw_d = tw[tw["date"] == date].copy()
            symbols = sorted(set(list(holdings.keys()) + tw_d["symbol"].tolist()))
            if not symbols:
                continue

            md = self._get_market_data(date, symbols)
            if md.empty:
                continue

            md_map = md.set_index("symbol").to_dict("index")
            w_map = tw_d.set_index("symbol")["weight"].to_dict()

            total_value = self._calc_total_value(cash, holdings, md_map)
            target_shares = self._calc_target_shares(symbols, holdings, w_map, md_map, total_value)
            sells, buys = self._build_orders(date, symbols, holdings, target_shares, order_rows)

            for order in sells: # 先卖出后买入
                cash = self._exec_order(date, order, md_map, holdings, cash, trade_rows)
            for order in buys:
                cash = self._exec_order(date, order, md_map, holdings, cash, trade_rows)

            eod_value = self._calc_eod_value(date, cash, holdings, md_map, holding_rows)

            daily_rows.append(
                {
                    "date": date,
                    "trade_time": self.cfg.trade_time,
                    "cash": cash,
                    "total_trade_book_value": eod_value,
                }
            )

        return {
            "daily_book": pd.DataFrame(daily_rows).sort_values("date"),
            "holdings": pd.DataFrame(holding_rows).sort_values(["date", "symbol"]),
            "trades": pd.DataFrame(trade_rows).sort_values(["date", "symbol", "side"]),
            "order_plan": pd.DataFrame(order_rows).sort_values(["date", "symbol", "side"]),
        }


def run_backtest_api(
    target_weights: pd.DataFrame,
    begin_date: str | pd.Timestamp,
    end_date: str | pd.Timestamp,
    trade_time: str,
    output_dir: str | None = None,
    market_data: pd.DataFrame | None = None,
    init_cash: float = 1_000_000,
) -> Dict[str, pd.DataFrame]:
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if market_data is None:
        market_data = pd.read_csv(os.path.join(base_dir, "data", "marketdata.csv"))

    begin = pd.to_datetime(begin_date)
    end = pd.to_datetime(end_date)

    tw = target_weights.copy()
    tw["date"] = pd.to_datetime(tw["date"])
    tw = tw[(tw["date"] >= begin) & (tw["date"] <= end)]

    md = market_data.copy()
    md["date"] = pd.to_datetime(md["date"])
    md = md[(md["date"] >= begin) & (md["date"] <= end)]

    cfg = BacktestConfig(init_cash=init_cash, trade_time=trade_time)
    dp = DataProvider(md)
    bt = PortfolioBacktester(cfg, dp)
    result = bt.run(tw)

    nav_curve, metrics, outputs = build_result_bundle(
        daily_book=result["daily_book"],
        holdings=result["holdings"],
        trades=result["trades"],
        order_plan=result["order_plan"],
        init_cash=cfg.init_cash,
    )

    if output_dir is not None:
        os.makedirs(output_dir, exist_ok=True)
        export_results(outputs, output_dir)
        plot_nav_curve(nav_curve, metrics, output_path=os.path.join(output_dir, "nav_curve.png"))
    else:
        plot_nav_curve(nav_curve, metrics, output_path=None, show=True)

    return outputs

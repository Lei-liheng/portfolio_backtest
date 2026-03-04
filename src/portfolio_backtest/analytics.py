from __future__ import annotations

from typing import Dict, Tuple

import matplotlib
import numpy as np
import pandas as pd


def compute_nav_curve(daily_book: pd.DataFrame, init_cash: float) -> pd.DataFrame:
    df = daily_book.copy()
    df = df.sort_values("date").reset_index(drop=True)
    df["nav"] = df["total_trade_book_value"] / float(init_cash)
    df["daily_return"] = df["nav"].pct_change().fillna(0.0)
    df["cumulative_return"] = df["nav"] - 1.0
    cummax = df["nav"].cummax()
    df["drawdown"] = (df["nav"] - cummax) / cummax
    return df[["date", "nav", "daily_return", "cumulative_return", "drawdown"]]


def _metrics_from_nav(nav_curve: pd.DataFrame, trades: pd.DataFrame) -> Dict[str, float]:
    if nav_curve.empty:
        return {
            "cumulative_return": 0.0,
            "annualized_return": 0.0,
            "max_drawdown": 0.0,
            "sharpe": 0.0,
            "karma_ratio": 0.0,
            "trade_cost": 0.0,
        }

    nav = nav_curve["nav"] / float(nav_curve["nav"].iloc[0])
    daily_returns = nav.pct_change().fillna(0.0).values
    periods = max(len(daily_returns) - 1, 1)
    nav_last = float(nav.iloc[-1])
    cumulative_return = nav_last - 1.0
    annualized_return = nav_last ** (252.0 / periods) - 1.0
    cummax = nav.cummax()
    drawdown = (nav - cummax) / cummax
    max_drawdown = float(drawdown.min())
    ret_std = float(np.std(daily_returns, ddof=1)) if len(daily_returns) > 1 else 0.0
    sharpe = 0.0 if ret_std == 0 else float(np.sqrt(252.0) * np.mean(daily_returns) / ret_std)
    max_drawdown_abs = abs(max_drawdown)
    karma_ratio = 0.0 if max_drawdown_abs == 0 else float(annualized_return / max_drawdown_abs)

    if trades.empty:
        trade_cost = 0.0
    else:
        trade_cost = float((trades["fee"].fillna(0.0) + trades["stamp_duty"].fillna(0.0)).sum())

    return {
        "cumulative_return": cumulative_return,
        "annualized_return": annualized_return,
        "max_drawdown": max_drawdown,
        "sharpe": sharpe,
        "karma_ratio": karma_ratio,
        "trade_cost": trade_cost,
    }


def compute_performance_metrics(nav_curve: pd.DataFrame, trades: pd.DataFrame) -> pd.DataFrame:
    if nav_curve.empty:
        return pd.DataFrame(
            [
                {
                    "year": "all",
                    "cumulative_return": 0.0,
                    "annualized_return": 0.0,
                    "max_drawdown": 0.0,
                    "sharpe": 0.0,
                    "karma_ratio": 0.0,
                    "trade_cost": 0.0,
                }
            ]
        )

    nav_curve = nav_curve.copy()
    nav_curve["date"] = pd.to_datetime(nav_curve["date"])
    trades = trades.copy()
    if not trades.empty:
        trades["date"] = pd.to_datetime(trades["date"])

    metrics_rows = []
    metrics_rows.append({"year": "all", **_metrics_from_nav(nav_curve, trades)})

    for year, nav_group in nav_curve.groupby(nav_curve["date"].dt.year):
        if trades.empty:
            trade_group = trades
        else:
            trade_group = trades[trades["date"].dt.year == year]
        metrics_rows.append({"year": int(year), **_metrics_from_nav(nav_group, trade_group)})

    return pd.DataFrame(metrics_rows)


def build_result_bundle(
    daily_book: pd.DataFrame,
    holdings: pd.DataFrame,
    trades: pd.DataFrame,
    order_plan: pd.DataFrame,
    init_cash: float,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, pd.DataFrame]]:
    nav_curve = compute_nav_curve(daily_book, init_cash)
    metrics = compute_performance_metrics(nav_curve, trades)
    outputs = {
        "daily_book": daily_book,
        "holdings": holdings,
        "trades": trades,
        "order_plan": order_plan,
        "nav_curve": nav_curve,
        "metrics": metrics,
    }
    return nav_curve, metrics, outputs


def export_results(outputs: Dict[str, pd.DataFrame], output_dir: str) -> None:
    for name, df in outputs.items():
        df.to_csv(f"{output_dir}/{name}.csv", index=False)


def plot_nav_curve(
    nav_curve: pd.DataFrame,
    metrics: pd.DataFrame,
    output_path: str | None = None,
    show: bool = False,
) -> None:
    if nav_curve.empty:
        return
    if output_path is not None:
        matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    nav_curve = nav_curve.copy()
    nav_curve["date"] = pd.to_datetime(nav_curve["date"])
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(nav_curve["date"], nav_curve["nav"], linewidth=1.5)
    ax.set_title("NAV Curve")
    ax.set_xlabel("Date")
    ax.set_ylabel("NAV")
    ax.grid(True, alpha=0.3)

    lines = []
    for _, row in metrics.iterrows():
        year = row["year"]
        line = (
            f"{year}: cum={row['cumulative_return']:.2%}, ann={row['annualized_return']:.2%}, "
            f"mdd={row['max_drawdown']:.2%}, sharpe={row['sharpe']:.2f}, "
            f"karma={row['karma_ratio']:.2f}, cost={row['trade_cost']:.2f}"
        )
        lines.append(line)
    metrics_text = "\n".join(lines)
    ax.text(0.01, 0.99, metrics_text, transform=ax.transAxes, va="top", ha="left", fontsize=8)

    fig.tight_layout()
    if output_path is not None:
        fig.savefig(output_path, dpi=150)
    if show:
        plt.show()
    plt.close(fig)

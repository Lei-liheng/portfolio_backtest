from __future__ import annotations

import os

import pandas as pd

from .backtester import run_backtest_api


def main() -> None:
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    data_dir = os.path.join(base_dir, "data")
    output_dir = os.path.join(base_dir, "data", "output")
    os.makedirs(output_dir, exist_ok=True)

    market_data = pd.read_csv(os.path.join(data_dir, "marketdata.csv"))
    target_weights = pd.read_csv(os.path.join(data_dir, "target_weights.csv"))

    begin_date = target_weights["date"].min()
    end_date = target_weights["date"].max()
    run_backtest_api(
        target_weights=target_weights,
        begin_date=begin_date,
        end_date=end_date,
        trade_time="09:00:00",
        output_dir=output_dir,
        market_data=market_data,
    )


if __name__ == "__main__":
    main()

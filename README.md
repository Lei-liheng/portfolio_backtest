# Portfolio Backtest

轻量级组合回测工具，支持目标权重调仓、交易约束、净值曲线与绩效指标输出。

## 数据组织形式

### marketdata.csv

路径：data/marketdata.csv  
必需字段：
- date：交易日期
- time：交易时间（字符串，例如 09:00:00）
- symbol：标的代码
- ref_price：参考价（用于估值）
- trade_price：成交价（用于撮合成交）
- tradeunit: 最小成交单位用于计算实际成交的手数
- adj_factor_ratio：复权比例（当日 adj_factor / 前一交易日 adj_factor）
- volume：当日成交量
- buy_trading_status：买入是否允许（0/1）
- sell_trading_status：卖出是否允许（0/1）

### target_weights.csv

路径：data/target_weights.csv  
必需字段：
- date：调仓日期
- symbol：标的代码
- weight：目标权重（0-1）

## 代码逻辑（开发者）

1. 对目标权重按日期排序，逐日回测
2. 根据 trade_time 从 marketdata 过滤当日行情
3. 计算组合估值与目标持仓
4. 生成订单（先卖后买），按成交率和交易状态撮合
5. 结算现金与持仓，输出日度净值
6. 计算全区间与分年度绩效指标，绘制净值曲线

## 模块功能

- backtester.py  
  回测核心逻辑与统一 API 接口
- analytics.py  
  净值曲线、绩效指标、图表绘制与结果导出
- cli.py  
  入口脚本，直接读取 data 目录示例数据执行回测

## 使用方法

### 命令行

```bash
uv run portfolio-backtest
```

### 函数调用

```python
import pandas as pd
from portfolio_backtest import run_backtest_api

target_weights = pd.read_csv("data/target_weights.csv")

outputs = run_backtest_api(
    target_weights=target_weights,
    begin_date="2021-01-01",
    end_date="2023-12-31",
    trade_time="09:00:00",
    output_dir="data/output"
)
```

### 仅交互显示净值曲线

```python
outputs = run_backtest_api(
    target_weights=target_weights,
    begin_date="2021-01-01",
    end_date="2023-12-31",
    trade_time="09:00:00",
    output_dir=None
)
```

## 输出内容

当 output_dir 被指定时，会生成：
- daily_book.csv：每日现金与组合估值
- holdings.csv：每日真实持仓
- trades.csv：成交明细
- order_plan.csv：订单计划
- nav_curve.csv：净值、日收益、累计收益、回撤
- metrics.csv：全区间与分年度绩效指标
- nav_curve.png：净值曲线图（带指标标注）

# Rdata / Market SDK

Windows 市场数据一键抓取 SDK。

- 多数据源：东方财富、新浪财经、腾讯财经、FRED、Yahoo Finance、Stooq、AKShare
- 数据范围：核心数据 + 增强数据
- 多源交叉校验，避免单一数据源失效导致错误数据
- 一键输出：终端汇总、JSON、Excel

## 安装

```bat
python -m pip install -r requirements.txt
```

或安装为本地包：

```bash
pip install -e .
```

AKShare 是必备依赖，用于补充美债收益率、A股指数多源校验、北向资金等数据。

## 一键运行

双击：

```
scripts\fetch_all.bat
```

或命令行：

```bash
market fetch --all
market summary
```

## Python 调用

```python
from market_sdk import fetch_daily_summary

summary = fetch_daily_summary()
print(summary.to_text())
summary.save_json("output/summary.json")
summary.save_excel("output/report.xlsx")
```

## 当前指标

### 核心数据

- 上证指数、深证成指、创业板指、沪深300、科创50
- 两市成交额、上涨/下跌家数
- 标普500、纳斯达克、道琼斯
- 美债 2Y / 10Y / 30Y
- 布伦特原油
- 巴菲特指标

### 增强数据

- 北向资金、主力资金
- 行业板块涨幅、涨停/跌停家数
- 中国10年期国债收益率
- 沪深300/上证50 PE、PB、股息率、股债性价比
- 两融余额
- 破净股数量/比例（依赖东财全A接口）
- 港股恒生指数、恒生科技
- 离岸人民币、铜价、黄金、美元指数、VIX
- 近7日回购汇总
- 新基金发行/募集数量
- 新股首日破发率（近似）
- 巴菲特指标估算值

## 数据质量

每个指标都会带有：

- `high`：多源确认
- `medium`：单源 + 缓存交叉验证
- `low`：单源数据
- `stale`：使用缓存
- `conflict`：多源冲突
- `unavailable`：无数据

## 配置

复制 `config.example.json` 为 `config.json` 后可自定义：

- 数据源开关
- 超时时间
- 输出目录
- 是否启用增强数据

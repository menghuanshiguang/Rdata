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
market fetch --all      # 核心 + 增强（资金/估值/两融/情绪/回购/破净/新基金/IPO），25 个数据源
market fetch            # 只抓核心（行情/全球/宏观/汇率），14 个数据源，快一倍
market summary
```

`--all` 决定跑不跑增强数据源：不加就只出核心指标，增强那一批指标不会以 `unavailable`
的形式假装抓过。

## 个股/ETF 级数据命令 (v0.2 新增)

```bash
market quote 512480 006810 hkHSI        # 实时行情(多只,自动识别sh/sz/hk)
market quote 512480 hkHSI --json        # 输出JSON
market kline sz159530 --period month    # K线 day/week/month
market kline sh513180 --n 300           # 自定义长度
market minute sh513180 --interval m30   # 分钟K线 m5/m15/m30/m60
market fund 006810                      # 基金最新净值(东财API,风控时自动回退)
market fund-history 006810 --n 30       # 基金历史净值
market fund-search 动漫游戏 --limit 5   # 基金关键词搜索
market macd sh512200 --period month     # MACD(DIF/DEA/HIST+状态判断)
market scan                             # 地量地价扫描(36只ETF打分排序)
```

## Python 调用

```python
from market_sdk import fetch_daily_summary, fetch_quotes, fetch_kline, macd_by_code, scan_volume_low_price

summary = fetch_daily_summary()
print(summary.to_text())
summary.save_json("output/summary.json")
summary.save_excel("output/report.xlsx")

quotes = fetch_quotes(["512480", "hkHSI"])       # 实时行情
kline = fetch_kline("sz159530", period="month")  # 月K线
macd = macd_by_code("sh512200", period="month")  # 月线MACD
top = scan_volume_low_price(n=12)                # 地量地价Top12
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

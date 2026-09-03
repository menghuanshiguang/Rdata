"""Market SDK - one-click daily market data for Windows."""

from .collector import fetch_daily_summary, fetch_snapshot
from .models import Indicator, MarketSnapshot
from .summarizer import Summary
from .sources.tencent import fetch_quotes
from .sources.tencent_kline import fetch_kline, fetch_minute
from .sources.eastmoney_fund import fetch_fund_nav, fetch_fund_history, search_fund
from .analysis import macd_by_code, scan_volume_low_price
from .sources.daxiao_package import fetch_daxiao_package

__all__ = [
    "fetch_daily_summary",
    "fetch_snapshot",
    "Indicator",
    "MarketSnapshot",
    "Summary",
    "fetch_quotes",
    "fetch_kline",
    "fetch_minute",
    "fetch_fund_nav",
    "fetch_fund_history",
    "search_fund",
    "macd_by_code",
    "scan_volume_low_price",
    "fetch_daxiao_package",
]

__version__ = "0.2.0"

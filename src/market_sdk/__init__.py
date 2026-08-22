"""Market SDK - one-click daily market data for Windows."""

from .collector import fetch_daily_summary, fetch_snapshot
from .models import Indicator, MarketSnapshot
from .summarizer import Summary

__all__ = [
    "fetch_daily_summary",
    "fetch_snapshot",
    "Indicator",
    "MarketSnapshot",
    "Summary",
]

__version__ = "0.1.0"

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .base import http_get  # noqa: F401  # keep same deps style


def _to_float(v: Any) -> float | None:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def fetch_us_bond_yields() -> dict[str, Any]:
    """可选 AKShare 数据源：中美国债收益率，如果未安装 akshare 返回空。"""
    try:
        import akshare as ak  # type: ignore
    except ImportError:
        return {}

    try:
        end = datetime.now()
        start = end - timedelta(days=45)
        df = ak.bond_zh_us_rate(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
        if df is None or df.empty:
            return {}
        row = df.iloc[-1]
        return {
            "us2y": _to_float(row.get("美国国债收益率2年")),
            "us10y": _to_float(row.get("美国国债收益率10年")),
            "us30y": _to_float(row.get("美国国债收益率30年")),
            "date": str(row.get("日期", "")),
            "source": "akshare",
        }
    except Exception:
        return {}

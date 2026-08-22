from __future__ import annotations

from typing import Any, Optional

from .base import http_get


def _to_float(v: Optional[str]) -> Optional[float]:
    try:
        if v in (None, "", "."):
            return None
        return float(v)
    except ValueError:
        return None


def fetch_csv(symbol: str, timeout: float = 8) -> list[dict[str, Any]]:
    """Stooq 历史/日线 CSV。该站在部分网络环境可能被反爬拦截。"""
    url = f"https://stooq.com/q/d/l/?s={symbol}&i=d"
    resp = http_get(url, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"Stooq HTTP {resp.status_code} for {symbol}")

    text = resp.text
    # 如果返回 HTML 说明被拦截
    if "<html" in text.lower() or "<!doctype" in text.lower():
        raise RuntimeError(f"Stooq bot protection for {symbol}")

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    header = lines[0].lower().split(",")
    out: list[dict[str, Any]] = []
    for line in lines[1:]:
        parts = line.split(",")
        row = dict(zip(header, parts))
        if "close" in row:
            out.append({
                "date": row.get("date", ""),
                "close": _to_float(row.get("close")),
                "high": _to_float(row.get("high")),
                "low": _to_float(row.get("low")),
                "open": _to_float(row.get("open")),
                "volume": _to_float(row.get("volume")),
                "source": "stooq",
            })
    return out


def fetch_latest(symbol: str, timeout: float = 8) -> Optional[dict[str, Any]]:
    rows = fetch_csv(symbol, timeout=timeout)
    if not rows:
        return None
    return rows[-1]

"""腾讯 个股/ETF K线与分钟线数据源。"""
from __future__ import annotations

from typing import Any, Optional

from .base import http_get

KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
MINUTE_URL = "https://ifzq.gtimg.cn/appstock/app/kline/mkline"

PERIODS = {"day": "day", "week": "week", "month": "month"}
INTERVALS = {"m5": "m5", "m15": "m15", "m30": "m30", "m60": "m60"}


def normalize_code(code: str) -> str:
    """6位数字自动加 sh/sz 前缀; 已带前缀/hk/us 原样返回(保留大小写)。"""
    code = code.strip()
    low = code.lower()
    if low.startswith(("sh", "sz", "hk", "us")):
        return code
    if code.isdigit() and len(code) == 6:
        return ("sh" if code[0] in "569" else "sz") + code
    return code


def fetch_kline(code: str, period: str = "day", n: int = 260,
                timeout: float = 10) -> list[dict[str, Any]]:
    """日/周/月 K线。返回 [{date,open,close,high,low,volume,source}]"""
    sym = normalize_code(code)
    if period not in PERIODS:
        raise ValueError(f"period 必须是 {list(PERIODS)} , 收到 {period}")
    url = f"{KLINE_URL}?param={sym},{period},,,{n},qfq"
    resp = http_get(url, timeout=timeout)
    data = resp.json()["data"][sym]
    rows = data.get(period) or data.get(period + "qfq") or list(data.values())[0]
    out = []
    for x in rows:
        out.append({
            "date": x[0],
            "open": float(x[1]),
            "close": float(x[2]),
            "high": float(x[3]),
            "low": float(x[4]),
            "volume": float(x[5] or 0),
            "source": "tencent",
        })
    return out


def fetch_minute(code: str, interval: str = "m30", n: int = 40,
                 timeout: float = 10) -> list[dict[str, Any]]:
    """分钟K线。interval: m5/m15/m30/m60。"""
    sym = normalize_code(code)
    if interval not in INTERVALS:
        raise ValueError(f"interval 必须是 {list(INTERVALS)} , 收到 {interval}")
    url = f"{MINUTE_URL}?param={sym},{interval},,,{n}"
    resp = http_get(url, timeout=timeout)
    data = resp.json()["data"][sym]
    rows = data.get(interval) or []
    out = []
    for x in rows:
        out.append({
            "time": x[0],
            "open": float(x[1]),
            "high": float(x[2]) if len(x) > 2 else None,
            "low": float(x[3]) if len(x) > 3 else None,
            "close": float(x[2]) if len(x) > 2 else None,
            "volume": float(x[5] or 0) if len(x) > 5 else 0,
            "source": "tencent",
        })
    return out

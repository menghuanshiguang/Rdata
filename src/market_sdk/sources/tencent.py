from __future__ import annotations

import re
from typing import Any, Optional

from .base import http_get, decode_response

A_INDEX_SYMBOLS = {
    "sh000001": "上证指数",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
    "sh000300": "沪深300",
    "sh000688": "科创50",
}

GLOBAL_SYMBOL_MAP = {
    "usDJI": "us_dji",
    "usIXIC": "us_ixic",
    "usINX": "us_spx",
    "usVIX": "vix",
}

COMMODITY_MAP = {
    "hf_OIL": "brent",
    "hf_GC": "gold",
    "hf_CL": "wti",
    "hf_CAD": "copper",
}


def _to_float(v: Optional[str]) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def _parse_tencent_line(line: str) -> tuple[Optional[str], list[str]]:
    m = re.match(r'v_([^=]+)="([^"]*)"', line.strip())
    if not m:
        return None, []
    return m.group(1), m.group(2).split("~")


def fetch_indices(codes: Optional[list[str]] = None,
                  timeout: float = 6) -> dict[str, dict[str, Any]]:
    codes = codes or list(A_INDEX_SYMBOLS.keys())
    url = "https://qt.gtimg.cn/q=" + ",".join(codes)
    resp = http_get(url, headers={"Referer": "https://gu.qq.com"}, timeout=timeout)
    text = decode_response(resp, "gbk")

    out: dict[str, dict[str, Any]] = {}
    for line in text.split(";"):
        code, fields = _parse_tencent_line(line)
        if code not in A_INDEX_SYMBOLS or len(fields) < 38:
            continue
        price = _to_float(fields[3])
        prev = _to_float(fields[4])
        out[code] = {
            "name": A_INDEX_SYMBOLS[code],
            "price": price,
            "prev_close": prev,
            "open": _to_float(fields[5]),
            "high": _to_float(fields[33]) if len(fields) > 33 else None,
            "low": _to_float(fields[34]) if len(fields) > 34 else None,
            "volume": _to_float(fields[36]) if len(fields) > 36 else None,
            "amount": (_to_float(fields[37]) * 10000) if len(fields) > 37 and _to_float(fields[37]) else None,
            "change_pct": _to_float(fields[32]) if len(fields) > 32 else None,
            "source": "tencent",
            "timestamp": fields[30] if len(fields) > 30 else "",
        }
    return out


def fetch_quotes(codes: list[str], timeout: float = 8) -> dict[str, dict[str, Any]]:
    """任意代码实时行情(个股/ETF/港股/指数), 自动添加 sh/sz 前缀。"""
    from .tencent_kline import normalize_code
    syms = [normalize_code(c) for c in codes]
    url = "https://qt.gtimg.cn/q=" + ",".join(syms)
    resp = http_get(url, headers={"Referer": "https://gu.qq.com"}, timeout=timeout)
    text = decode_response(resp, "gbk")

    out: dict[str, dict[str, Any]] = {}
    for line in text.split(";"):
        code, fields = _parse_tencent_line(line)
        if not code or len(fields) < 38:
            continue
        out[code] = {
            "name": fields[1],
            "price": _to_float(fields[3]),
            "prev_close": _to_float(fields[4]),
            "open": _to_float(fields[5]),
            "high": _to_float(fields[33]) if len(fields) > 33 else None,
            "low": _to_float(fields[34]) if len(fields) > 34 else None,
            "volume": _to_float(fields[36]) if len(fields) > 36 else None,
            "change_pct": _to_float(fields[32]) if len(fields) > 32 else None,
            "source": "tencent",
            "timestamp": fields[30] if len(fields) > 30 else "",
        }
    return out


def fetch_globals(timeout: float = 6) -> dict[str, dict[str, Any]]:
    codes = list(GLOBAL_SYMBOL_MAP.keys()) + list(COMMODITY_MAP.keys())
    url = "https://qt.gtimg.cn/q=" + ",".join(codes)
    resp = http_get(url, headers={"Referer": "https://gu.qq.com"}, timeout=timeout)
    text = decode_response(resp, "gbk")

    out: dict[str, dict[str, Any]] = {}

    for line in text.split(";"):
        code, fields = _parse_tencent_line(line)
        if not code or not fields:
            continue
        if code in COMMODITY_MAP:
            # 商品行情是逗号分隔，不是 ~ 分隔
            if len(fields) == 1 and "," in fields[0]:
                fields = fields[0].split(",")
            if len(fields) < 6:
                continue
            out[COMMODITY_MAP[code]] = {
                "name": code,
                "price": _to_float(fields[0]),
                "change_pct": _to_float(fields[1]),
                "high": _to_float(fields[4]) if len(fields) > 4 else None,
                "low": _to_float(fields[5]) if len(fields) > 5 else None,
                "source": "tencent",
                "timestamp": "",
            }
            continue
        if code in GLOBAL_SYMBOL_MAP:
            if len(fields) < 38:
                continue
            key = GLOBAL_SYMBOL_MAP[code]
            out[key] = {
                "name": fields[1],
                "price": _to_float(fields[3]),
                "prev_close": _to_float(fields[4]),
                "open": _to_float(fields[5]),
                "high": _to_float(fields[33]) if len(fields) > 33 else None,
                "low": _to_float(fields[34]) if len(fields) > 34 else None,
                "change_pct": _to_float(fields[32]) if len(fields) > 32 else None,
                "source": "tencent",
                "timestamp": fields[30] if len(fields) > 30 else "",
            }
    return out

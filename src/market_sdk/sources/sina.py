from __future__ import annotations

from typing import Any, Optional

from .base import http_get, decode_response, parse_vars

A_INDEX_SYMBOLS = {
    "sh000001": "上证指数",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
    "sh000300": "沪深300",
    "sh000688": "科创50",
}

GLOBAL_SYMBOL_MAP = {
    "gb_dji": "us_dji",
    "gb_ixic": "us_ixic",
    "gb_inx": "us_spx",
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


def fetch_indices(codes: Optional[list[str]] = None,
                  timeout: float = 6) -> dict[str, dict[str, Any]]:
    codes = codes or list(A_INDEX_SYMBOLS.keys())
    url = "https://hq.sinajs.cn/list=" + ",".join(codes)
    headers = {"Referer": "https://finance.sina.com.cn"}
    resp = http_get(url, headers=headers, timeout=timeout)
    text = decode_response(resp)
    parsed = parse_vars(text)

    out: dict[str, dict[str, Any]] = {}
    for code, parts in parsed.items():
        if code not in A_INDEX_SYMBOLS or len(parts) < 10:
            continue
        out[code] = {
            "name": A_INDEX_SYMBOLS[code],
            "price": _to_float(parts[3]),
            "prev_close": _to_float(parts[2]),
            "open": _to_float(parts[1]),
            "high": _to_float(parts[4]),
            "low": _to_float(parts[5]),
            "volume": _to_float(parts[8]),
            "amount": _to_float(parts[9]),
            "source": "sina",
            "timestamp": " ".join(p for p in parts[30:32] if p) if len(parts) > 31 else "",
        }
        price = out[code]["price"]
        prev = out[code]["prev_close"]
        if price and prev:
            out[code]["change_pct"] = (price / prev - 1) * 100
        else:
            out[code]["change_pct"] = None
    return out


def fetch_globals(timeout: float = 6) -> dict[str, dict[str, Any]]:
    """新浪全球行情：美股指数、原油、黄金、美元指数。"""
    codes = list(GLOBAL_SYMBOL_MAP.keys()) + list(COMMODITY_MAP.keys()) + ["DINIW"]
    url = "https://hq.sinajs.cn/list=" + ",".join(codes)
    headers = {"Referer": "https://finance.sina.com.cn"}
    resp = http_get(url, headers=headers, timeout=timeout)
    parsed = parse_vars(decode_response(resp))

    out: dict[str, dict[str, Any]] = {}

    for code, mapped in GLOBAL_SYMBOL_MAP.items():
        parts = parsed.get(code)
        if not parts or len(parts) < 3:
            continue
        out[mapped] = {
            "name": parts[0],
            "price": _to_float(parts[1]),
            "change_pct": _to_float(parts[2]),
            "source": "sina",
            "timestamp": parts[3] if len(parts) > 3 else "",
        }

    for code, mapped in COMMODITY_MAP.items():
        parts = parsed.get(code)
        if not parts:
            continue
        out[mapped] = {
            "name": parts[13] if len(parts) > 13 else code,
            "price": _to_float(parts[0]),
            "change_pct": _to_float(parts[1]) if len(parts) > 1 else None,
            "high": _to_float(parts[4]) if len(parts) > 4 else None,
            "low": _to_float(parts[5]) if len(parts) > 5 else None,
            "source": "sina",
            "timestamp": parts[6] if len(parts) > 6 else "",
        }

    dini = parsed.get("DINIW")
    if dini and len(dini) > 1:
        out["dollar_index"] = {
            "name": "美元指数",
            "price": _to_float(dini[1]),
            "source": "sina",
            "timestamp": dini[0] if dini else "",
        }

    return out


def fetch_cnh(timeout: float = 6) -> dict[str, Any]:
    """新浪离岸人民币 USD/CNH。"""
    resp = http_get(
        "https://hq.sinajs.cn/list=fx_susdcnh",
        headers={"Referer": "https://finance.sina.com.cn"},
        timeout=timeout,
    )
    parsed = parse_vars(decode_response(resp))
    parts = parsed.get("fx_susdcnh")
    if not parts or len(parts) < 10:
        return {}
    return {
        "price": _to_float(parts[1]),
        "name": "离岸人民币",
        "source": "sina",
        "timestamp": parts[0] if parts else "",
    }

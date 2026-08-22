from __future__ import annotations

import time
from typing import Any, Optional

from .base import http_get

A_INDEX_SECIDS = {
    "sh000001": ("1.000001", "上证指数"),
    "sz399001": ("0.399001", "深证成指"),
    "sz399006": ("0.399006", "创业板指"),
    "sh000300": ("1.000300", "沪深300"),
    "sh000688": ("1.000688", "科创50"),
}


def _to_float(v: Optional[Any]) -> Optional[float]:
    try:
        if v in (None, "", "-", "--"):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _get_json(url: str, timeout: float = 6, retries: int = 2) -> Optional[dict]:
    headers = {
        "Referer": "https://data.eastmoney.com/",
        "Accept": "application/json, text/plain, */*",
    }
    last_err: Optional[Exception] = None
    for i in range(retries + 1):
        try:
            resp = http_get(url, headers=headers, timeout=timeout)
            if resp.status_code != 200:
                return None
            return resp.json()
        except Exception as e:
            last_err = e
            time.sleep(0.3 * (i + 1))
    return None


def fetch_indices(codes: Optional[list[str]] = None,
                  timeout: float = 6) -> dict[str, dict[str, Any]]:
    codes = codes or list(A_INDEX_SECIDS.keys())
    secids = ",".join(A_INDEX_SECIDS[c][0] for c in codes if c in A_INDEX_SECIDS)
    url = (
        "https://push2.eastmoney.com/api/qt/ulist.np/get"
        f"?secids={secids}"
        "&fields=f2,f3,f4,f5,f6,f12,f14&fltt=2&invt=2"
    )
    data = _get_json(url, timeout=timeout)
    if not data or not data.get("data"):
        return {}

    out: dict[str, dict[str, Any]] = {}
    for item in data["data"].get("diff", []):
        name = item.get("f14", "")
        # 根据 f12 与映射匹配
        matched_code = None
        for code, (secid, cname) in A_INDEX_SECIDS.items():
            if secid.endswith(item.get("f12", "")):
                matched_code = code
                name = cname
                break
        if not matched_code:
            continue
        out[matched_code] = {
            "name": name,
            "price": _to_float(item.get("f2")),
            "change_pct": _to_float(item.get("f3")),
            "change": _to_float(item.get("f4")),
            "volume": _to_float(item.get("f5")),
            "amount": _to_float(item.get("f6")),
            "source": "eastmoney",
            "timestamp": "",
        }
    return out


def fetch_breadth(timeout: float = 6) -> dict[str, Any]:
    """东方财富涨跌分布，返回上涨/下跌/平盘家数。"""
    url = (
        "https://push2ex.eastmoney.com/getTopicZDFenBu"
        "?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
    )
    data = _get_json(url, timeout=timeout)
    if not data or not data.get("data"):
        return {"up": None, "down": None, "flat": None}
    fenbu = data["data"].get("fenbu", [])
    up = down = flat = 0
    for item in fenbu:
        for k, v in item.items():
            try:
                idx = int(k)
                cnt = int(v)
            except (TypeError, ValueError):
                continue
            if idx < 0:
                down += cnt
            elif idx > 0:
                up += cnt
            else:
                flat += cnt
    return {"up": up, "down": down, "flat": flat}


def fetch_fund_flow(timeout: float = 6) -> dict[str, Any]:
    """东方财富大盘主力资金流向（以上证指数为代理）。"""
    url = (
        "https://push2.eastmoney.com/api/qt/stock/fflow/kline/get"
        "?lmt=1&klt=1&secid=1.000001"
        "&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65"
    )
    data = _get_json(url, timeout=timeout)
    if not data or not data.get("data") or not data["data"].get("klines"):
        return {}
    line = data["data"]["klines"][-1]
    parts = line.split(",")
    # fields: date, main, small, medium, large, super_large
    if len(parts) >= 2:
        return {
            "main_net": _to_float(parts[1]),
            "small_net": _to_float(parts[2]) if len(parts) > 2 else None,
            "medium_net": _to_float(parts[3]) if len(parts) > 3 else None,
            "large_net": _to_float(parts[4]) if len(parts) > 4 else None,
            "super_large_net": _to_float(parts[5]) if len(parts) > 5 else None,
            "timestamp": parts[0],
        }
    return {}


def fetch_north_money(timeout: float = 6) -> dict[str, Any]:
    """东方财富北向资金（沪股通+深股通净流入）。"""
    url = (
        "https://push2.eastmoney.com/api/qt/kamt/get"
        "?fields1=f1,f2,f3,f4&fields2=f51,f52,f53,f54,f55,f56"
    )
    data = _get_json(url, timeout=timeout)
    if not data or not data.get("data"):
        return {}
    d = data["data"]
    north = 0.0
    found = False
    for key in ("hk2sh", "hk2sz"):
        node = d.get(key) or {}
        v = _to_float(node.get("dayNetAmtIn"))
        if v is not None:
            north += v
            found = True
    return {"north_net": north if found else None}


def fetch_industry_sectors(timeout: float = 6, top: int = 5) -> list[dict[str, Any]]:
    """东方财富行业板块涨幅榜（增强数据，失败不影响主流程）。"""
    url = (
        "https://push2.eastmoney.com/api/qt/clist/get"
        f"?pn=1&pz={top}&po=1&np=1&fltt=2&invt=2&fid=f3&fs=m:90+t:2+f:!50"
        "&fields=f2,f3,f12,f14"
    )
    data = _get_json(url, timeout=timeout)
    if not data or not data.get("data"):
        return []
    result = []
    for item in data["data"].get("diff", []):
        result.append({
            "name": item.get("f14"),
            "change_pct": _to_float(item.get("f3")),
            "source": "eastmoney",
        })
    return result

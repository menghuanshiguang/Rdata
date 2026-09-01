"""东方财富/天天基金 基金净值数据源。"""
from __future__ import annotations

import re
import json
import random
import datetime
import time
from typing import Any, Optional

from .base import http_get, decode_response

_HEADERS = {"Referer": "https://fund.eastmoney.com/"}

NAV_URL = ("https://fundmobapi.eastmoney.com/FundMNewApi/FundMNFInfo"
           "?pageIndex=1&pageSize=20&plat=Android&appType=ttjj&product=EFund"
           "&Version=1&deviceid={dev}&Fcodes={code}")
PINGZHONG_URL = "https://fund.eastmoney.com/pingzhongdata/{code}.js"
SEARCH_URL = ("https://fundsuggest.eastmoney.com/FundSearch/api/"
              "FundSearchAPI.ashx?m=1&key={kw}")


def _get_json(url: str, headers: dict, timeout: float = 12, retries: int = 2) -> dict:
    """带重试的JSON请求(东财有风控, 偶发61136403网络繁忙)。"""
    last = None
    for attempt in range(retries + 1):
        try:
            resp = http_get(url, headers=headers, timeout=timeout)
            data = resp.json()
            if isinstance(data, dict) and data.get("ErrCode") == 61136403:
                last = data
                time.sleep(1.2 * (attempt + 1))
                continue
            return data
        except Exception as e:
            last = {"ErrMsg": str(e)}
            time.sleep(1.0 * (attempt + 1))
    return last or {}


def _rand_dev() -> str:
    return format(random.getrandbits(48), "012x")


def fetch_fund_nav(code: str, timeout: float = 10) -> dict[str, Any]:
    """基金最新净值+今日估值。东财被风控时回退新浪接口。"""
    d = _get_json(NAV_URL.format(code=code, dev=_rand_dev()), _HEADERS, timeout=timeout)
    items = d.get("Datas") or []
    if not items:
        return _fetch_sina_nav(code, timeout=timeout)
    it = items[0]
    return {
        "code": it.get("FCODE"),
        "name": it.get("SHORTNAME"),
        "nav": it.get("NAV"),
        "nav_date": it.get("PDATE"),
        "nav_chg_pct": it.get("NAVCHGRT"),
        "estimate": it.get("GSZZL"),
        "source": "eastmoney",
    }


def _fetch_sina_nav(code: str, timeout: float = 10) -> dict[str, Any]:
    """备用: 从 pingzhongdata 历史净值取最新一条(无今日估值)。"""
    try:
        rows = fetch_fund_history(code, n=2, timeout=timeout)
        if not rows:
            return {"code": code, "error": "not found"}
        last, prev = rows[-1], rows[-2] if len(rows) > 1 else rows[-1]
        chg = (last["nav"] / prev["nav"] - 1) * 100 if prev["nav"] else None
        return {
            "code": code, "name": code, "nav": f"{last['nav']:.4f}",
            "nav_date": last["date"], "nav_chg_pct": f"{chg:.2f}" if chg is not None else None,
            "estimate": None, "source": "eastmoney-history",
        }
    except Exception:
        return {"code": code, "error": "not found"}


def fetch_fund_history(code: str, n: int = 20, timeout: float = 12) -> list[dict[str, Any]]:
    """基金历史净值(近n条)。"""
    resp = http_get(PINGZHONG_URL.format(code=code),
                    headers={"Referer": f"https://fund.eastmoney.com/{code}.html"},
                    timeout=timeout)
    m = re.search(r"var Data_netWorthTrend\s*=\s*(\[.*?\]);", resp.text)
    if not m:
        return []
    arr = json.loads(m.group(1))
    out = []
    for it in arr[-n:]:
        dt = datetime.datetime.fromtimestamp(it["x"] / 1000).strftime("%Y-%m-%d")
        out.append({
            "date": dt,
            "nav": it["y"],
            "chg_pct": it.get("equityReturn"),
            "source": "eastmoney",
        })
    return out


def search_fund(kw: str, limit: int = 8, timeout: float = 10) -> list[dict[str, Any]]:
    """按关键词搜索基金。"""
    resp = http_get(SEARCH_URL.format(kw=kw), headers=_HEADERS, timeout=timeout)
    d = resp.json()
    out = []
    for it in (d.get("Datas") or [])[:limit]:
        out.append({
            "code": it.get("CODE"),
            "name": it.get("NAME"),
            "type": (it.get("FundBaseInfo") or {}).get("FTYPE", ""),
            "source": "eastmoney",
        })
    return out

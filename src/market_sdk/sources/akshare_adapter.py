from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

A_INDEX_CODES = {
    "sh000001": "sh000001",
    "sz399001": "sz399001",
    "sz399006": "sz399006",
    "sh000300": "sh000300",
    "sh000688": "sh000688",
}


def _to_float(v: Any) -> float | None:
    try:
        if v is None or v == "" or v == "-" or v == "--":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _import_akshare():
    try:
        import akshare as ak  # type: ignore
        return ak
    except ImportError:
        return None


def fetch_us_bond_yields() -> dict[str, Any]:
    """AKShare：中美国债收益率。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        start = datetime.now() - timedelta(days=45)
        df = ak.bond_zh_us_rate(start_date=start.strftime("%Y%m%d"))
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


def fetch_a_indexes() -> dict[str, dict[str, Any]]:
    """AKShare：新浪 A股指数行情，作为独立数据源参与多源校验。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        df = ak.stock_zh_index_spot_sina()
        if df is None or df.empty:
            return {}
        out: dict[str, dict[str, Any]] = {}
        for _, row in df.iterrows():
            code = str(row.get("代码", ""))
            if code not in A_INDEX_CODES:
                continue
            price = _to_float(row.get("最新价"))
            prev = _to_float(row.get("昨收"))
            change_pct = _to_float(row.get("涨跌幅"))
            if price is not None and prev:
                change_pct = (price / prev - 1) * 100
            out[code] = {
                "name": str(row.get("名称", "")),
                "price": price,
                "prev_close": prev,
                "open": _to_float(row.get("今开")),
                "high": _to_float(row.get("最高")),
                "low": _to_float(row.get("最低")),
                "volume": _to_float(row.get("成交量")),
                "amount": _to_float(row.get("成交额")),
                "change_pct": change_pct,
                "source": "akshare",
                "timestamp": "",
            }
        return out
    except Exception:
        return {}


def fetch_north_money() -> dict[str, Any]:
    """AKShare：沪深港通北向资金汇总。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        df = ak.stock_hsgt_fund_flow_summary_em()
        if df is None or df.empty:
            return {}
        north = 0.0
        found = False
        for _, row in df.iterrows():
            direction = str(row.get("资金方向", ""))
            if "北向" in direction:
                v = _to_float(row.get("资金净流入"))
                if v is not None:
                    north += v
                    found = True
        return {"north_net": north if found else None, "source": "akshare"}
    except Exception:
        return {}

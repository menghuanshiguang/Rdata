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


def _parse_pct(v: Any) -> float | None:
    if v is None:
        return None
    s = str(v).replace(",", "").replace("%", "").strip()
    return _to_float(s)


def _parse_date_flex(v: Any) -> datetime | None:
    from datetime import datetime
    if v is None or str(v).strip() in ("", "-", "--"):
        return None
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            if fmt == "%m-%d":
                dt = dt.replace(year=datetime.now().year)
            return dt
        except ValueError:
            continue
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
            "cn10y": _to_float(row.get("中国国债收益率10年")),
            "cn2y": _to_float(row.get("中国国债收益率2年")),
            "cn30y": _to_float(row.get("中国国债收益率30年")),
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


def _latest_row(df):
    if df is None or df.empty:
        return None
    return df.iloc[-1]


def fetch_index_valuation() -> dict[str, Any]:
    """AKShare：上证50/沪深300 PE、PB、股息率。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    out: dict[str, Any] = {}
    try:
        # 中证指数官网：PE + 股息率
        for index_name, symbol in [("hs300", "000300"), ("sz50", "000016")]:
            df = ak.stock_zh_index_value_csindex(symbol=symbol)
            row = _latest_row(df)
            if row is None:
                continue
            out[f"{index_name}_pe"] = _to_float(row.get("市盈率1"))
            out[f"{index_name}_dividend_yield"] = _to_float(row.get("股息率1"))
    except Exception:
        pass
    try:
        # 乐咕乐股：市净率
        for index_name, symbol in [("hs300", "沪深300"), ("sz50", "上证50")]:
            df = ak.stock_index_pb_lg(symbol=symbol)
            row = _latest_row(df)
            if row is None:
                continue
            out[f"{index_name}_pb"] = _to_float(row.get("市净率"))
    except Exception:
        pass
    return out


def fetch_margin_balance() -> dict[str, Any]:
    """AKShare：沪深两融余额。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        df = ak.stock_margin_account_info()
        row = _latest_row(df)
        if row is None:
            return {}
        return {
            "margin_finance_balance": _to_float(row.get("融资余额")),
            "margin_security_balance": _to_float(row.get("融券余额")),
            "date": str(row.get("日期", "")),
            "source": "akshare",
        }
    except Exception:
        return {}


def fetch_market_sentiment() -> dict[str, Any]:
    """AKShare：涨停/跌停家数、板块情绪、新股首日破发率。

    使用最近有数据的交易日。
    """
    ak = _import_akshare()
    if ak is None:
        return {}
    from datetime import datetime, timedelta
    out: dict[str, Any] = {}
    # 尝试最近 7 个自然日作为交易日
    dates = []
    d = datetime.now()
    for i in range(0, 14):
        dt = d - timedelta(days=i)
        if dt.weekday() < 5:
            dates.append(dt.strftime("%Y%m%d"))
    for date in dates:
        try:
            df_zt = ak.stock_zt_pool_em(date=date)
            if df_zt is not None and not df_zt.empty:
                out["limit_up_count"] = len(df_zt)
                if "所属行业" in df_zt.columns:
                    sector_counts = df_zt["所属行业"].value_counts()
                    out["sector_top"] = [
                        {"name": str(k), "count": int(v)}
                        for k, v in sector_counts.head(5).items()
                    ]
                out["date"] = date
                break
        except Exception:
            continue
    for date in dates:
        try:
            df_dt = ak.stock_zt_pool_dtgc_em(date=date)
            if df_dt is not None and not df_dt.empty:
                out["limit_down_count"] = len(df_dt)
                break
        except Exception:
            continue
    return out


def fetch_hk_index() -> dict[str, Any]:
    """AKShare：恒生指数、恒生科技指数。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        df = ak.stock_hk_index_spot_sina()
        if df is None or df.empty:
            return {}
        out: dict[str, Any] = {}
        for _, row in df.iterrows():
            code = str(row.get("代码", ""))
            if code == "HSI":
                out["hsi"] = {
                    "price": _to_float(row.get("最新价")),
                    "change_pct": _to_float(row.get("涨跌幅")),
                    "name": str(row.get("名称", "")),
                    "source": "akshare",
                }
            elif code == "HSTECH":
                out["hstech"] = {
                    "price": _to_float(row.get("最新价")),
                    "change_pct": _to_float(row.get("涨跌幅")),
                    "name": str(row.get("名称", "")),
                    "source": "akshare",
                }
        return out
    except Exception:
        return {}


def fetch_repurchase_summary() -> dict[str, Any]:
    """AKShare：近期回购计划/已回购汇总（较慢，作为增强项）。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        from datetime import datetime, timedelta
        df = ak.stock_repurchase_em()
        if df is None or df.empty:
            return {}
        end = datetime.now()
        start = end - timedelta(days=7)
        count = 0
        total_amount = 0.0
        for _, row in df.iterrows():
            try:
                d = datetime.strptime(str(row.get("最新公告日期", "")), "%Y-%m-%d")
            except Exception:
                continue
            if start <= d <= end:
                count += 1
                amt = _to_float(row.get("已回购金额"))
                if amt is None:
                    amt = _to_float(row.get("计划回购金额区间-下限"))
                total_amount += amt or 0.0
        return {
            "repurchase_count_7d": count,
            "repurchase_amount_7d": total_amount,
            "date": end.strftime("%Y-%m-%d"),
            "source": "akshare",
        }
    except Exception:
        return {}


def fetch_new_funds() -> dict[str, Any]:
    """AKShare：新基金发行/募集情况。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        from datetime import datetime
        df = ak.fund_new_found_ths()
        if df is None or df.empty:
            return {}
        total = len(df)
        month_count = 0
        now = datetime.now()
        for _, row in df.iterrows():
            try:
                start = _parse_date_flex(row.get("募集起始日"))
                if start is not None and start.year == now.year and start.month == now.month:
                    month_count += 1
            except Exception:
                continue
        return {
            "new_fund_total": total,
            "new_fund_month": month_count,
            "date": now.strftime("%Y-%m-%d"),
            "source": "akshare",
        }
    except Exception:
        return {}


def fetch_ipo_break_rate() -> dict[str, Any]:
    """AKShare：近期新股首日表现（以首日最高涨幅近似破发率）。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        from datetime import datetime, timedelta
        df = ak.stock_ipo_ths(symbol="全部A股")
        if df is None or df.empty:
            return {}
        now = datetime.now()
        start = now - timedelta(days=90)
        gains = []
        count = 0
        for _, row in df.iterrows():
            listing = _parse_date_flex(row.get("上市日期"))
            if listing is None:
                continue
            if listing < start or listing > now:
                continue
            count += 1
            g = _parse_pct(row.get("首日最高涨幅"))
            if g is not None:
                gains.append(g)
        if not gains:
            return {}
        broken = sum(1 for g in gains if g < 0)
        return {
            "ipo_count_90d": count,
            "ipo_break_count": broken,
            "ipo_break_rate": broken / len(gains) * 100,
            "ipo_avg_gain": sum(gains) / len(gains),
            "date": now.strftime("%Y-%m-%d"),
            "source": "akshare",
        }
    except Exception:
        return {}


def fetch_break_net() -> dict[str, Any]:
    """AKShare：破净股数量与比例（东方财富全A，包含市净率）。

    如果东财接口不可用或被限流，返回空，不影响主流程。
    """
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        df = ak.stock_zh_a_spot_em()
        if df is None or df.empty or "市净率" not in df.columns:
            return {}
        pb_values = []
        for v in df["市净率"]:
            pb = _to_float(v)
            if pb is not None and pb > 0:
                pb_values.append(pb)
        broken = sum(1 for x in pb_values if x < 1)
        total = len(pb_values)
        return {
            "break_net_count": broken,
            "break_net_ratio": (broken / total * 100) if total else None,
            "total": total,
            "source": "akshare",
        }
    except Exception:
        return {}

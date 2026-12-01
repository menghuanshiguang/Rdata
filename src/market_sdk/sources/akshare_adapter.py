from __future__ import annotations

import math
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
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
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
        # akshare 1.20.41 起 bond_zh_us_rate 更名为 bond_zh_us_yield_em（只有 start_date
        # 一个参数）。请求里虽是 sr=-1 倒序，但函数返回前会 sort_values("日期") 重新升序
        # （bond_em.py:136，v1.20.70 源码），再按 start_date 切片，所以末行才是最新。
        df = ak.bond_zh_us_yield_em(start_date=start.strftime("%Y%m%d"))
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
            return _fetch_north_history()
        north = 0.0
        found = False
        for _, row in df.iterrows():
            direction = str(row.get("资金方向", ""))
            if "北向" in direction:
                v = _to_float(row.get("资金净流入"))
                if v is not None:
                    north += v
                    found = True
        if found and north != 0:
            # akshare 的资金净流入单位是亿元，这里统一折成元交给上游，单位随值一起声明。
            return {"north_net": north * 1e8, "source": "akshare",
                    "date": str(row.get("交易日期", "")), "current": True, "unit": "元"}
        # 当前为0/休市时，回退到最近一个有效历史交易日
        hist = _fetch_north_history()
        if hist:
            return hist
        return {"north_net": None, "source": "akshare", "unit": "元"}
    except Exception:
        return _fetch_north_history()


def _fetch_north_history() -> dict[str, Any]:
    """从东方财富沪深港通历史中找最近一个有效北向净流入日。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        df = ak.stock_hsgt_hist_em(symbol="北向资金")
        if df is None or df.empty:
            return {}
        # 优先使用“当日资金流入”，其次“当日成交净买额”
        for col in ("当日资金流入", "当日成交净买额"):
            if col not in df.columns:
                continue
            for _, row in df.iloc[::-1].iterrows():
                v = _to_float(row.get(col))
                if v is not None:
                    return {
                        # 同上：亿元折元；历史回退必须把源日期带上去，否则上游算不出年龄
                        "north_net": v * 1e8,
                        "unit": "元",
                        "source": "akshare_history",
                        "date": str(row.get("日期", "")),
                        "historical": True,
                    }
        return {}
    except Exception:
        return {}


def _latest_row(df):
    if df is None or df.empty:
        return None
    return df.iloc[-1]


def _percentile_recent(df, value_col: str, latest: float, rows: int = 2520) -> float | None:
    """计算最近 rows 个交易日中的历史分位。"""
    if df is None or value_col not in df.columns:
        return None
    vals = []
    for v in df[value_col].tail(rows):
        x = _to_float(v)
        if x is not None:
            vals.append(x)
    if not vals:
        return None
    below = sum(1 for x in vals if x <= latest)
    return below / len(vals) * 100


def fetch_index_valuation() -> dict[str, Any]:
    """AKShare：上证50/沪深300 PE、PB、股息率、历史分位。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    out: dict[str, Any] = {}
    for index_name, pe_symbol, cs_symbol in [
        ("hs300", "沪深300", "000300"),
        ("sz50", "上证50", "000016"),
    ]:
        try:
            df = ak.stock_index_pe_lg(symbol=pe_symbol)
            row = _latest_row(df)
            if row is not None:
                pe = _to_float(row.get("滚动市盈率"))
                if pe is not None:
                    out[f"{index_name}_pe"] = pe
                    out[f"{index_name}_pe_percentile_10y"] = _percentile_recent(df, "滚动市盈率", pe)
        except Exception:
            pass
        try:
            df = ak.stock_index_pb_lg(symbol=pe_symbol)
            row = _latest_row(df)
            if row is not None:
                pb = _to_float(row.get("市净率"))
                if pb is not None:
                    out[f"{index_name}_pb"] = pb
                    out[f"{index_name}_pb_percentile_10y"] = _percentile_recent(df, "市净率", pb)
        except Exception:
            pass
        try:
            # 中证指数官网：股息率
            df = ak.stock_zh_index_value_csindex(symbol=cs_symbol)
            row = _latest_row(df)
            if row is not None:
                out[f"{index_name}_dividend_yield"] = _to_float(row.get("股息率1"))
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
                if "所属行业" in df_dt.columns:
                    sector_counts = df_dt["所属行业"].value_counts()
                    out["sector_top_down"] = [
                        {"name": str(k), "count": int(v)}
                        for k, v in sector_counts.head(5).items()
                    ]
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


def fetch_volume_change() -> dict[str, Any]:
    """AKShare：沪深两市成交量环比（基于上证/深证指数成交量）。"""
    ak = _import_akshare()
    if ak is None:
        return {}
    try:
        sh = ak.stock_zh_index_daily(symbol="sh000001")
        sz = ak.stock_zh_index_daily(symbol="sz399001")
        if sh is None or sz is None or len(sh) < 2 or len(sz) < 2:
            return {}
        # 取最近两个交易日
        sh_last = sh.iloc[-1]
        sh_prev = sh.iloc[-2]
        sz_last = sz.iloc[-1]
        sz_prev = sz.iloc[-2]
        last_vol = _to_float(sh_last.get("volume")) or 0.0
        prev_vol = _to_float(sh_prev.get("volume")) or 0.0
        if "volume" in sh.columns and "volume" in sz.columns:
            last_vol += _to_float(sz_last.get("volume")) or 0.0
            prev_vol += _to_float(sz_prev.get("volume")) or 0.0
        if prev_vol <= 0:
            return {}
        return {
            "volume_change_pct": (last_vol / prev_vol - 1) * 100,
            "date": str(sh_last.get("date", "")),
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

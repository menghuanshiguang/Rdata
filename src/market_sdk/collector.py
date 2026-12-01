from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable, Optional

from .cache import DailyCache
from .config import DEFAULT_CONFIG, ensure_dirs, load_config
from .models import Indicator, MarketSnapshot
from .quality import (DEFAULT_MAX_AGE_DAYS, apply_freshness, derive, finalize,
                      parse_as_of, reconcile, to_float)
from .sources import akshare_adapter, eastmoney, fred, multpl, sina, stooq, tencent, yahoo

A_INDEX_KEYS = {
    "sh000001": ("a_shanghai", "上证指数"),
    "sz399001": ("a_shenzhen", "深证成指"),
    "sz399006": ("a_chinext", "创业板指"),
    "sh000300": ("a_hs300", "沪深300"),
    "sh000688": ("a_kc50", "科创50"),
}

GLOBAL_KEYS = {
    "us_dji": ("us_dow", "道琼斯"),
    "us_ixic": ("us_nasdaq", "纳斯达克"),
    "us_spx": ("us_spx", "标普500"),
}


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def _safe_task(name: str, fn: Callable[[], Any], status: dict[str, Any]):
    try:
        result = fn()
        status[name] = {"ok": True, "data": result}
        return name, result, None
    except Exception as e:
        status[name] = {"ok": False, "error": str(e)}
        return name, None, e


def _fred_latest_all(timeout: float) -> dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    series = {
        "dgs2": "DGS2",
        "dgs10": "DGS10",
        "dgs30": "DGS30",
        "gdp": "GDP",
        "equity_market_cap": "BOGZ1FL892050005Q",
    }
    out: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=min(5, len(series))) as pool:
        futures = {pool.submit(fred.fetch_latest, sid, timeout): key for key, sid in series.items()}
        for fut in as_completed(futures):
            key = futures[fut]
            try:
                out[key] = fut.result()
            except Exception:
                out[key] = None
    return out


def _source_quote_candidates(
    source_name: str,
    source_data: Optional[dict],
    key_map: dict[str, tuple[str, str]],
) -> list[dict[str, Any]]:
    """从某个数据源的结果里抽取统一候选列表。"""
    candidates: list[dict[str, Any]] = []
    if not source_data:
        return candidates
    for src_key, (out_key, _name) in key_map.items():
        item = source_data.get(src_key)
        if item and item.get("price") is not None:
            candidates.append({
                "source": source_name,
                "value": item["price"],
                "change_pct": item.get("change_pct"),
                "timestamp": item.get("timestamp", ""),
                "raw": item,
            })
    return candidates


def _reconcile_quotes(
    result_map: dict[str, Any],
    source_keys: list[str],
    key_map: dict[str, tuple[str, str]],
    tolerance: float,
) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}
    for src_key, (out_key, name) in key_map.items():
        candidates = []
        for source_name in source_keys:
            data = result_map.get(source_name)
            if not data:
                continue
            item = None
            if source_name == "eastmoney_indices":
                item = data.get(src_key)
            elif source_name == "sina_indices":
                item = data.get(src_key)
            elif source_name == "tencent_indices":
                item = data.get(src_key)
            elif source_name == "sina_global":
                item = data.get(src_key)
            elif source_name == "tencent_global":
                item = data.get(src_key)
            elif source_name == "akshare_indices":
                item = data.get(src_key)
            elif source_name == "yahoo_global":
                yahoo_key = {
                    "us_dji": "^DJI",
                    "us_ixic": "^IXIC",
                    "us_spx": "^GSPC",
                }.get(src_key)
                item = data.get(yahoo_key) if yahoo_key else None
            if item and item.get("price") is not None:
                candidates.append({
                    "source": source_name.replace("_indices", "").replace("_global", ""),
                    "value": item["price"],
                    "change_pct": item.get("change_pct"),
                    "timestamp": item.get("timestamp", ""),
                    "raw": item,
                })
        out[out_key] = reconcile(out_key, name, candidates, unit="点", tolerance=tolerance)
    return out


def _build_a_index_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    source_keys = ["eastmoney_indices", "sina_indices", "tencent_indices", "akshare_indices"]
    return _reconcile_quotes(result_map, source_keys, A_INDEX_KEYS, tolerance)


def _build_global_index_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    source_keys = ["sina_global", "tencent_global", "yahoo_global"]
    # sina/tencent/yahoo indicator keys already in GLOBAL_KEYS
    return _reconcile_quotes(result_map, source_keys, GLOBAL_KEYS, tolerance)


def _amount_sum_from_index_data(data: Optional[dict], keys: list[str]) -> Optional[float]:
    if not data:
        return None
    total = 0.0
    found = False
    for k in keys:
        item = data.get(k)
        if item and item.get("amount") is not None:
            total += float(item["amount"])
            found = True
    return total if found else None


def _build_volume_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    amt_candidates: list[dict[str, Any]] = []
    vol_candidates: list[dict[str, Any]] = []

    for source_name in ("eastmoney_indices", "sina_indices", "tencent_indices"):
        data = result_map.get(source_name)
        amt = _amount_sum_from_index_data(data, ["sh000001", "sz399001"])
        if amt is not None:
            amt_candidates.append({"source": source_name.replace("_indices", ""), "value": amt})

    # 成交量优先使用东财/腾讯（手单位），避免新浪“股”单位混用导致冲突
    for source_name in ("eastmoney_indices", "tencent_indices"):
        data = result_map.get(source_name)
        if not data:
            continue
        vol = 0.0
        found = False
        for k in ("sh000001", "sz399001"):
            item = data.get(k)
            if item and item.get("volume") is not None:
                vol += float(item["volume"])
                found = True
        if found:
            vol_candidates.append({"source": source_name.replace("_indices", ""), "value": vol})
            break

    indicators: dict[str, Indicator] = {}
    indicators["a_market_amount"] = reconcile(
        "a_market_amount", "两市成交额", amt_candidates, unit="元", tolerance=tolerance
    )
    indicators["a_market_volume"] = reconcile(
        "a_market_volume", "两市成交量", vol_candidates, unit="手", tolerance=tolerance
    )
    vchg = result_map.get("akshare_volume_change") or {}
    if vchg.get("volume_change_pct") is not None:
        indicators["a_volume_change_pct"] = reconcile(
            "a_volume_change_pct", "量能环比(成交量)",
            [{"source": "akshare", "value": vchg["volume_change_pct"]}],
            unit="%", tolerance=tolerance,
        )

    breadth = result_map.get("eastmoney_breadth")
    if breadth:
        indicators["a_up_count"] = reconcile(
            "a_up_count", "上涨家数", [{"source": "eastmoney", "value": breadth.get("up")}],
            unit="家", tolerance=tolerance,
        )
        indicators["a_down_count"] = reconcile(
            "a_down_count", "下跌家数", [{"source": "eastmoney", "value": breadth.get("down")}],
            unit="家", tolerance=tolerance,
        )
        indicators["a_flat_count"] = reconcile(
            "a_flat_count", "平盘家数", [{"source": "eastmoney", "value": breadth.get("flat")}],
            unit="家", tolerance=tolerance,
        )
    return indicators


def _build_bond_indicators(
    fred_data: Optional[dict],
    akshare_data: Optional[dict],
    tolerance: float,
) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}
    mapping = {
        "dgs2": ("us2y", "us2y", "美债2Y"),
        "dgs10": ("us10y", "us10y", "美债10Y"),
        "dgs30": ("us30y", "us30y", "美债30Y"),
    }
    if not fred_data and not akshare_data:
        for key, (_, _, name) in mapping.items():
            out[key] = Indicator(key=key, name=name, unit="%", quality="unavailable")
        return out
    for key, (ak_key, out_key, name) in mapping.items():
        candidates: list[dict[str, Any]] = []
        if fred_data:
            row = fred_data.get(key)
            value = row.get("value") if row else None
            if value is not None:
                # FRED 取的是序列里最后一个有效值，不一定是今天 → 必须带源日期
                candidates.append({"source": "fred", "value": value,
                                   "timestamp": row.get("date", "")})
        if akshare_data:
            ak_value = akshare_data.get(ak_key)
            if ak_value is not None:
                # bond_zh_us_rate 给的是按日期排的历史表，最后一行不一定是今天（周末、
                # 节假日、源自身滞后都有可能）——它返回的 日期 必须带上，不能默认 live。
                candidates.append({"source": "akshare", "value": ak_value,
                                   "timestamp": akshare_data.get("date", "")})
        dated = [c for c in candidates if c.get("timestamp")]
        # 取最旧的那条日期：调和中位数是所有候选混出来的，只能按最旧的来源算新鲜度，
        # 否则一条八个月前的 akshare 值会被一条新鲜的 FRED 日期洗白。
        as_of = min((c["timestamp"] for c in dated), default="")
        out[out_key] = reconcile(
            out_key, name, candidates, unit="%", tolerance=tolerance,
            date_source="source" if as_of else "live", as_of=as_of,
        )
    return out


def _build_buffett(
    fred_data: Optional[dict],
    spx_value: Optional[float],
    us_gdp_trillion: Optional[float],
    tolerance: float,
    coeff: float = 8.3e9,
) -> Indicator:
    if fred_data:
        gdp = fred_data.get("gdp")
        cap = fred_data.get("equity_market_cap")
        gval = gdp.get("value") if gdp else None
        cval = cap.get("value") if cap else None
        if gval and cval and gval > 0:
            ratio = cval / gval * 100
            return finalize(Indicator(
                "buffett", "巴菲特指标", value=ratio, unit="%", source="fred",
                sources=["fred"], quality="medium",
                timestamp=gdp.get("date", ""),
                warnings=["由 FRED GDP + 美股总市值计算，非多源验证"],
            ), date_source="source", as_of=gdp.get("date", ""))
    # 自定义估算：标普500点位 * 系数 ≈ 美股总市值，再除以美国名义GDP
    if spx_value and us_gdp_trillion:
        estimated_market_cap = spx_value * coeff
        ratio = estimated_market_cap / (us_gdp_trillion * 1e12) * 100
        return finalize(Indicator(
            "buffett", "巴菲特指标（估算）", value=ratio, unit="%",
            source="multpl+spx", sources=["multpl", "spx"],
            quality="low", timestamp="",
            raw={
                "formula": "美股总市值估算 = 标普500点位 × 市值系数(8.3e9)；巴菲特指标 = 估算市值 ÷ 美国名义GDP × 100%",
                "spx": spx_value,
                "gdp_trillion": us_gdp_trillion,
                "coefficient": coeff,
                "market_cap_estimate": estimated_market_cap,
            },
            warnings=["估算值：标普500点位×市值系数÷美国GDP，非官方精确数据，口径为总市值/GDP"],
        ), date_source="unknown")
    return Indicator("buffett", "巴菲特指标", unit="%", quality="unavailable")


def _build_global_extra(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}

    # 布伦特原油
    brent_candidates = []
    for source_name, data_key in [("sina_global", "brent"), ("tencent_global", "brent"), ("yahoo_global", "BZ=F")]:
        data = result_map.get(source_name)
        if not data:
            continue
        item = data.get(data_key)
        if item and item.get("price") is not None:
            brent_candidates.append({
                "source": source_name.replace("_global", ""),
                "value": item["price"],
                "change_pct": item.get("change_pct"),
                "timestamp": item.get("timestamp", ""),
            })
    out["brent"] = reconcile("brent", "布伦特原油", brent_candidates, unit="美元/桶", tolerance=tolerance)

    # 黄金
    gold_candidates = []
    for source_name, data_key in [("sina_global", "gold"), ("tencent_global", "gold"), ("yahoo_global", "GC=F")]:
        data = result_map.get(source_name)
        if not data:
            continue
        item = data.get(data_key)
        if item and item.get("price") is not None:
            gold_candidates.append({
                "source": source_name.replace("_global", ""),
                "value": item["price"],
                "change_pct": item.get("change_pct"),
                "timestamp": item.get("timestamp", ""),
            })
    out["gold"] = reconcile("gold", "黄金", gold_candidates, unit="美元/盎司", tolerance=tolerance)

    # 美元指数
    dxy_candidates = []
    for source_name, data_key in [("sina_global", "dollar_index"), ("tencent_global", "dollar_index"), ("yahoo_global", "DX-Y.NYB")]:
        data = result_map.get(source_name)
        if not data:
            continue
        item = data.get(data_key)
        if item and item.get("price") is not None:
            dxy_candidates.append({
                "source": source_name.replace("_global", ""),
                "value": item["price"],
                "change_pct": item.get("change_pct"),
                "timestamp": item.get("timestamp", ""),
            })
    out["dollar_index"] = reconcile("dollar_index", "美元指数", dxy_candidates, unit="点", tolerance=tolerance)

    # VIX
    vix_candidates = []
    for source_name, data_key in [("sina_global", "vix"), ("tencent_global", "vix"), ("yahoo_global", "^VIX")]:
        data = result_map.get(source_name)
        if not data:
            continue
        item = data.get(data_key)
        if item and item.get("price") is not None:
            vix_candidates.append({
                "source": source_name.replace("_global", ""),
                "value": item["price"],
                "change_pct": item.get("change_pct"),
                "timestamp": item.get("timestamp", ""),
            })
    out["vix"] = reconcile("vix", "VIX恐慌指数", vix_candidates, unit="点", tolerance=tolerance)

    # 铜（LME铜 / COMEX铜）
    copper_candidates = []
    for source_name, data_key in [("sina_global", "copper"), ("tencent_global", "copper"), ("yahoo_global", "HG=F")]:
        data = result_map.get(source_name)
        if not data:
            continue
        item = data.get(data_key)
        if item and item.get("price") is not None:
            copper_candidates.append({
                "source": source_name.replace("_global", ""),
                "value": item["price"],
                "change_pct": item.get("change_pct"),
                "timestamp": item.get("timestamp", ""),
            })
    out["copper"] = reconcile("copper", "铜价", copper_candidates, unit="美元", tolerance=tolerance)

    # 离岸人民币 CNH
    cnh_data = result_map.get("sina_cnh") or {}
    if cnh_data.get("price") is not None:
        out["cnh"] = reconcile(
            "cnh", "离岸人民币USD/CNH",
            [{"source": "sina", "value": cnh_data["price"]}],
            unit="", tolerance=tolerance,
        )
    return out


def _build_enhanced_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}

    north_candidates: list[dict[str, Any]] = []
    for source_name in ("eastmoney_north", "akshare_enhanced"):
        north = result_map.get(source_name)
        if north and north.get("north_net") is not None:
            north_candidates.append({
                "source": "akshare" if source_name == "akshare_enhanced" else "eastmoney",
                "value": north["north_net"],
                "timestamp": north.get("date", ""),
                # 单位必须由 adapter 声明：eastmoney 给元、akshare 给亿元，
                # 落到 reconcile 的默认值就会把亿元当元印出来（379.75 亿 → 379 元）。
                "unit": north.get("unit") or "元",
            })
    if north_candidates:
        nonzero = [c for c in north_candidates if c.get("value")]
        if nonzero:
            # 北向资金最容易被“回退到上一个有效交易日”坑：akshare 在休市/当日为 0 时会
            # 回退到历史，2026-12-01 那次拿到的是 2026-04-08 的数。有源日期就按 source
            # 判年龄（超阈值 → stale、不可用），没有日期的一律 unknown。
            dated = [c for c in nonzero if c.get("timestamp")]
            as_of = max((c["timestamp"] for c in dated), default="")
            out["north_money"] = reconcile(
                "north_money", "北向资金", nonzero, unit="元", tolerance=tolerance,
                date_source="source" if as_of else "live", as_of=as_of,
            )
        else:
            out["north_money"] = Indicator(
                "north_money", "北向资金", unit="元", quality="unavailable",
                warnings=["休市或数据源未提供有效北向资金，不以0元冒充"],
            )
    else:
        out["north_money"] = Indicator("north_money", "北向资金", unit="元", quality="unavailable")

    flow = result_map.get("eastmoney_fund_flow")
    if flow and flow.get("main_net") is not None:
        out["main_flow"] = reconcile(
            "main_flow", "主力资金净流入",
            [{"source": "eastmoney", "value": flow["main_net"]}],
            unit="元", tolerance=tolerance,
        )
    else:
        out["main_flow"] = Indicator("main_flow", "主力资金净流入", unit="元", quality="unavailable")

    sectors = result_map.get("eastmoney_sectors") or []
    if sectors:
        out["sector_top"] = Indicator(
            "sector_top", "行业板块涨幅榜", value=None, unit="",
            source="eastmoney", sources=["eastmoney"], quality="medium",
            raw={"top": sectors[:5]},
        )
    return out


def _build_hk_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    """恒指/恒科：腾讯主源，akshare 备选，两路都拿不到才 unavailable。

    akshare 的 stock_hk_index_spot_sina() 在 GitHub runner 上稳定返回空，
    而腾讯的 fetch_quotes 一直有值 —— 恒生科技是李大霄每天讲的东西，不能空着。
    """
    out: dict[str, Indicator] = {}
    tencent_hk = {str(k).lower(): v for k, v in (result_map.get("tencent_hk") or {}).items()}
    ak_hk = result_map.get("akshare_hk") or {}
    for key, tkey, name in [("hsi", "hkhsi", "恒生指数"), ("hstech", "hkhstech", "恒生科技")]:
        candidates: list[dict[str, Any]] = []
        t = tencent_hk.get(tkey)
        if t and t.get("price") is not None:
            candidates.append({
                "source": "tencent", "value": t["price"],
                "change_pct": t.get("change_pct"), "timestamp": t.get("timestamp", ""),
            })
        a = ak_hk.get(key)
        if a and a.get("price") is not None:
            candidates.append({
                "source": "akshare", "value": a["price"],
                "change_pct": a.get("change_pct"), "timestamp": a.get("timestamp", ""),
            })
        if candidates:
            out[key] = reconcile(key, name, candidates, unit="点", tolerance=tolerance)
        else:
            out[key] = Indicator(key=key, name=name, unit="点", quality="unavailable",
                                 warnings=["腾讯与 akshare 两路都没拿到"])
    return out


def _build_valuation_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}
    data = result_map.get("akshare_valuation") or {}
    mapping = [
        ("hs300_pe", "沪深300市盈率", "pe", ""),
        ("hs300_pe_percentile_10y", "沪深300 PE 10年分位", "hs300_pe_percentile_10y", "%"),
        ("hs300_pb", "沪深300市净率", "pb", ""),
        ("hs300_pb_percentile_10y", "沪深300 PB 10年分位", "hs300_pb_percentile_10y", "%"),
        ("hs300_dividend_yield", "沪深300股息率", "dividend", "%"),
        ("sz50_pe", "上证50市盈率", "pe", ""),
        ("sz50_pe_percentile_10y", "上证50 PE 10年分位", "sz50_pe_percentile_10y", "%"),
        ("sz50_pb", "上证50市净率", "pb", ""),
        ("sz50_pb_percentile_10y", "上证50 PB 10年分位", "sz50_pb_percentile_10y", "%"),
        ("sz50_dividend_yield", "上证50股息率", "dividend", "%"),
    ]
    for key, name, kind, unit in mapping:
        data_key = key if kind.startswith(("hs300", "sz50")) else key
        value = data.get(data_key)
        out[key] = reconcile(key, name, [{"source": "akshare", "value": value}] if value is not None else [], unit=unit, tolerance=tolerance)
    return out


def _build_sentiment_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}
    data = result_map.get("akshare_sentiment") or {}
    if data.get("limit_up_count") is not None:
        out["limit_up_count"] = reconcile(
            "limit_up_count", "涨停家数",
            [{"source": "akshare", "value": data["limit_up_count"]}],
            unit="家", tolerance=tolerance,
        )
    if data.get("limit_down_count") is not None:
        out["limit_down_count"] = reconcile(
            "limit_down_count", "跌停家数",
            [{"source": "akshare", "value": data["limit_down_count"]}],
            unit="家", tolerance=tolerance,
        )
    sectors = data.get("sector_top") or []
    if sectors:
        out["sector_top"] = Indicator(
            "sector_top", "涨停板块分布", value=None, unit="",
            source="akshare", sources=["akshare"], quality="medium",
            raw={"top": sectors[:5]},
        )
    sectors_down = data.get("sector_top_down") or []
    if sectors_down:
        out["sector_top_down"] = Indicator(
            "sector_top_down", "跌停板块分布", value=None, unit="",
            source="akshare", sources=["akshare"], quality="medium",
            raw={"top": sectors_down[:5]},
        )
    return out


def _build_margin_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}
    data = result_map.get("akshare_margin") or {}
    if data.get("margin_finance_balance") is not None:
        out["margin_finance_balance"] = reconcile(
            "margin_finance_balance", "融资余额",
            [{"source": "akshare", "value": data["margin_finance_balance"]}],
            unit="亿元", tolerance=tolerance,
        )
    if data.get("margin_security_balance") is not None:
        out["margin_security_balance"] = reconcile(
            "margin_security_balance", "融券余额",
            [{"source": "akshare", "value": data["margin_security_balance"]}],
            unit="亿元", tolerance=tolerance,
        )
    return out


def _build_institutional_indicators(result_map: dict[str, Any], tolerance: float) -> dict[str, Indicator]:
    out: dict[str, Indicator] = {}
    rep = result_map.get("akshare_repurchase") or {}
    if rep.get("repurchase_count_7d") is not None:
        out["repurchase_count_7d"] = reconcile(
            "repurchase_count_7d", "近7日回购公司数",
            [{"source": "akshare", "value": rep["repurchase_count_7d"]}],
            unit="家", tolerance=tolerance,
        )
    if rep.get("repurchase_amount_7d") is not None:
        out["repurchase_amount_7d"] = reconcile(
            "repurchase_amount_7d", "近7日已回购金额",
            [{"source": "akshare", "value": rep["repurchase_amount_7d"]}],
            unit="元", tolerance=tolerance,
        )
    bn = result_map.get("akshare_breaknet") or {}
    if bn.get("break_net_count") is not None:
        out["break_net_count"] = reconcile(
            "break_net_count", "破净股数量",
            [{"source": "akshare", "value": bn["break_net_count"]}],
            unit="只", tolerance=tolerance,
        )
    if bn.get("break_net_ratio") is not None:
        out["break_net_ratio"] = reconcile(
            "break_net_ratio", "破净股比例",
            [{"source": "akshare", "value": bn["break_net_ratio"]}],
            unit="%", tolerance=tolerance,
        )
    nf = result_map.get("akshare_newfund") or {}
    if nf.get("new_fund_total") is not None:
        out["new_fund_total"] = reconcile(
            "new_fund_total", "新基金数量",
            [{"source": "akshare", "value": nf["new_fund_total"]}],
            unit="只", tolerance=tolerance,
        )
    if nf.get("new_fund_month") is not None:
        out["new_fund_month"] = reconcile(
            "new_fund_month", "本月新基金",
            [{"source": "akshare", "value": nf["new_fund_month"]}],
            unit="只", tolerance=tolerance,
        )
    ipo = result_map.get("akshare_ipo") or {}
    if ipo.get("ipo_count_90d") is not None:
        out["ipo_count_90d"] = reconcile(
            "ipo_count_90d", "近90日新股数量",
            [{"source": "akshare", "value": ipo["ipo_count_90d"]}],
            unit="只", tolerance=tolerance,
        )
    if ipo.get("ipo_break_count") is not None:
        out["ipo_break_count"] = reconcile(
            "ipo_break_count", "新股破发数量",
            [{"source": "akshare", "value": ipo["ipo_break_count"]}],
            unit="只", tolerance=tolerance,
        )
    if ipo.get("ipo_break_rate") is not None:
        out["ipo_break_rate"] = reconcile(
            "ipo_break_rate", "新股破发率(近似)",
            [{"source": "akshare", "value": ipo["ipo_break_rate"]}],
            unit="%", tolerance=tolerance,
        )
    if ipo.get("ipo_avg_gain") is not None:
        out["ipo_avg_gain"] = reconcile(
            "ipo_avg_gain", "新股首日平均涨幅",
            [{"source": "akshare", "value": ipo["ipo_avg_gain"]}],
            unit="%", tolerance=tolerance,
        )
    return out


#: 只有 `market fetch --all` 才跑的数据源：它们只喂增强指标（资金/估值/两融/情绪/
#: 回购/破净/新基金/IPO）。核心行情与宏观走另一批，不受 --all 影响。
ENHANCED_TASKS = frozenset({
    "eastmoney_fund_flow", "eastmoney_north", "eastmoney_sectors",
    "akshare_enhanced", "akshare_valuation", "akshare_margin", "akshare_sentiment",
    "akshare_repurchase", "akshare_breaknet", "akshare_newfund", "akshare_ipo",
})


def _run_collect_tasks(cfg: dict[str, Any], enhanced: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
    """并行执行数据源任务，返回 (result_map, source_status)。

    enhanced=False 时跳过 ENHANCED_TASKS（`market fetch` 的默认行为）；`--all` 打开。
    """
    timeout = float(cfg.get("timeout", 6))
    tasks: dict[str, Callable[[], Any]] = {
        "eastmoney_indices": lambda: eastmoney.fetch_indices(timeout=timeout),
        "sina_indices": lambda: sina.fetch_indices(timeout=timeout),
        "tencent_indices": lambda: tencent.fetch_indices(timeout=timeout),
        "eastmoney_breadth": lambda: eastmoney.fetch_breadth(timeout=timeout),
        "eastmoney_fund_flow": lambda: eastmoney.fetch_fund_flow(timeout=timeout),
        "eastmoney_north": lambda: eastmoney.fetch_north_money(timeout=timeout),
        "eastmoney_sectors": lambda: eastmoney.fetch_industry_sectors(timeout=timeout, top=5),
        # 恒指/恒科走腾讯：akshare 的 stock_hk_index_spot_sina() 在 runner 上返回空，
        # 而同一个库的 fetch_quotes(["hkHSI","hkHSTECH"]) 一直有数据（market daxiao 就是用它）。
        "tencent_hk": lambda: tencent.fetch_quotes(["hkHSI", "hkHSTECH"], timeout=timeout),
        "sina_global": lambda: sina.fetch_globals(timeout=timeout),
        "tencent_global": lambda: tencent.fetch_globals(timeout=timeout),
        "yahoo_global": lambda: yahoo.fetch_quotes(
            ["^DJI", "^IXIC", "^GSPC", "BZ=F", "GC=F", "DX-Y.NYB", "^VIX"],
            timeout=timeout,
        ),
        "fred_data": lambda: _fred_latest_all(timeout=timeout),
        "akshare_bond": lambda: akshare_adapter.fetch_us_bond_yields(),
        "akshare_indices": lambda: akshare_adapter.fetch_a_indexes(),
        "akshare_enhanced": lambda: akshare_adapter.fetch_north_money(),
        "akshare_hk": lambda: akshare_adapter.fetch_hk_index(),
        "akshare_valuation": lambda: akshare_adapter.fetch_index_valuation(),
        "akshare_margin": lambda: akshare_adapter.fetch_margin_balance(),
        "akshare_sentiment": lambda: akshare_adapter.fetch_market_sentiment(),
        "akshare_repurchase": lambda: akshare_adapter.fetch_repurchase_summary(),
        "akshare_breaknet": lambda: akshare_adapter.fetch_break_net(),
        "akshare_newfund": lambda: akshare_adapter.fetch_new_funds(),
        "akshare_ipo": lambda: akshare_adapter.fetch_ipo_break_rate(),
        "akshare_volume_change": lambda: akshare_adapter.fetch_volume_change(),
        "sina_cnh": lambda: sina.fetch_cnh(timeout=timeout),
        "multpl_gdp": lambda: multpl.fetch_us_gdp(),
    }

    if not enhanced:
        tasks = {k: v for k, v in tasks.items() if k not in ENHANCED_TASKS}

    status: dict[str, Any] = {}
    result_map: dict[str, Any] = {}
    workers = int(cfg.get("max_workers", 8))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {}
        for name, fn in tasks.items():
            futures[pool.submit(_safe_task, name, fn, status)] = name
        for fut in as_completed(futures):
            name, result, error = fut.result()
            result_map[name] = result
    return result_map, status


def fetch_snapshot(
    config: Optional[dict[str, Any]] = None,
    use_cache: bool = True,
    force_refresh: bool = False,
    enhanced: bool = True,
) -> MarketSnapshot:
    """抓取当日数据并返回 MarketSnapshot。

    enhanced=False 只抓核心行情与宏观，不碰增强数据源、也不产出增强指标 —— 这是
    `market fetch` 的默认档；`market fetch --all` 传 True。
    """
    cfg = load_config(config) if config is None else config
    ensure_dirs(cfg)
    date = _today()
    cache = DailyCache(cfg.get("cache_dir", ".cache"))

    if use_cache and not force_refresh:
        cached = cache.get(date)
        if cached and cached.indicators:
            # 缓存命中的值不是本次实时取的，但它知道自己是什么时候抓的（generated_at）。
            # 标成 source 并按抓取日期算年龄，别冒充 live。
            captured = parse_as_of(cached.generated_at) or parse_as_of(date)
            for ind in cached.indicators.values():
                ind.date_source = "source"
                ind.timestamp = captured.isoformat() if captured else ""
            apply_freshness(cached.indicators,
                            max_age_days=float(cfg.get("max_age_days", DEFAULT_MAX_AGE_DAYS)),
                            today=captured)
            return cached

    start = time.time()
    errors: list[str] = []
    result_map, source_status = _run_collect_tasks(cfg, enhanced=enhanced)
    tolerance = float(cfg.get("tolerance", 0.005))

    indicators: dict[str, Indicator] = {}
    indicators.update(_build_a_index_indicators(result_map, tolerance))
    indicators.update(_build_volume_indicators(result_map, tolerance))
    indicators.update(_build_global_index_indicators(result_map, tolerance))
    indicators.update(_build_global_extra(result_map, tolerance))

    fred_data = result_map.get("fred_data")
    akshare_bond = result_map.get("akshare_bond") or {}
    indicators.update(_build_bond_indicators(fred_data, akshare_bond, tolerance))
    spx_ind = indicators.get("us_spx")
    us_gdp_data = result_map.get("multpl_gdp") or {}
    indicators["buffett"] = _build_buffett(
        fred_data,
        spx_ind.value if spx_ind else None,
        us_gdp_data.get("gdp_trillion") if us_gdp_data else None,
        tolerance,
    )
    # 国债这几条同样带源日期：akshare 最后一行就是它的数据日期，不是"现在"。
    bond_date = akshare_bond.get("date", "")
    indicators["cn10y"] = reconcile(
        "cn10y", "中国10年期国债收益率",
        [{"source": "akshare", "value": akshare_bond.get("cn10y"), "timestamp": bond_date}]
        if akshare_bond.get("cn10y") is not None else [],
        unit="%", tolerance=tolerance,
        date_source="source" if bond_date else "live", as_of=bond_date if bond_date else "",
    )
    indicators["cn2y"] = reconcile(
        "cn2y", "中国2年期国债收益率",
        [{"source": "akshare", "value": akshare_bond.get("cn2y"), "timestamp": bond_date}]
        if akshare_bond.get("cn2y") is not None else [],
        unit="%", tolerance=tolerance,
        date_source="source" if bond_date else "live", as_of=bond_date if bond_date else "",
    )
    cn10 = indicators.get("cn10y")
    cn2 = indicators.get("cn2y")
    if cn10 and cn2 and cn10.value is not None and cn2.value is not None:
        indicators["cn_yield_spread"] = derive(
            [cn10, cn2], key="cn_yield_spread", name="中国10Y-2Y期限利差",
            value=cn10.value - cn2.value, unit="%",
            source="akshare", sources=["akshare"],
            warnings=["中国10年期国债收益率 - 中国2年期国债收益率"],
        )
    indicators.update(_build_hk_indicators(result_map, tolerance))

    # 股息率 - 中国10Y国债 = 股债性价比（正值说明股息率高于国债利率）
    cn10 = indicators.get("cn10y")
    for div_key, spread_key, name in [
        ("hs300_dividend_yield", "spread_hs300", "沪深300股息率-10Y国债"),
        ("sz50_dividend_yield", "spread_sz50", "上证50股息率-10Y国债"),
    ]:
        div = indicators.get(div_key)
        if cn10 and div and cn10.value is not None and div.value is not None:
            indicators[spread_key] = derive(
                [div, cn10], key=spread_key, name=name, value=div.value - cn10.value,
                unit="%", source="akshare", sources=["akshare"],
                warnings=["股息率减去中国10年期国债收益率"],
            )

    # 增强指标只随 --all 产出：没抓增强源却把它们印成 unavailable 等于谎报「抓过」。
    if enhanced:
        indicators.update(_build_valuation_indicators(result_map, tolerance))
        indicators.update(_build_sentiment_indicators(result_map, tolerance))
        indicators.update(_build_margin_indicators(result_map, tolerance))
        indicators.update(_build_institutional_indicators(result_map, tolerance))
        if cfg.get("enable_enhanced", True):
            indicators.update(_build_enhanced_indicators(result_map, tolerance))

    # 记录错误
    for name, st in source_status.items():
        if not st.get("ok"):
            errors.append(f"{name}: {st.get('error', 'unknown')}")

    # 新鲜度只在**这一处**判：所有指标（含没走 reconcile 的手工构造项）统一算
    # as_of / age_days / usable，并把过期的降成 stale。下游只许读 usable。
    apply_freshness(
        indicators,
        max_age_days=float(cfg.get("max_age_days", DEFAULT_MAX_AGE_DAYS)),
        today=datetime.strptime(date, "%Y%m%d").date(),
    )

    snapshot = MarketSnapshot(
        date=date,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        indicators=indicators,
        source_status=source_status,
        errors=errors,
        performance={
            "elapsed_seconds": round(time.time() - start, 2),
            "source_count": len(source_status),
            "ok_count": sum(1 for st in source_status.values() if st.get("ok")),
            "fail_count": sum(1 for st in source_status.values() if not st.get("ok")),
        },
    )

    cache.put(snapshot)
    return snapshot


def fetch_daily_summary(
    config: Optional[dict[str, Any]] = None,
    use_cache: bool = True,
    force_refresh: bool = False,
    enhanced: bool = True,
):
    from .summarizer import Summary
    snapshot = fetch_snapshot(config=config, use_cache=use_cache, force_refresh=force_refresh,
                              enhanced=enhanced)
    return Summary(snapshot)

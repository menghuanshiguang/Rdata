from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable, Optional

from .cache import DailyCache
from .config import DEFAULT_CONFIG, ensure_dirs, load_config
from .models import Indicator, MarketSnapshot
from .quality import reconcile, to_float
from .sources import akshare_adapter, eastmoney, fred, sina, stooq, tencent, yahoo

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
                candidates.append({"source": "fred", "value": value})
        if akshare_data:
            ak_value = akshare_data.get(ak_key)
            if ak_value is not None:
                candidates.append({"source": "akshare", "value": ak_value})
        out[out_key] = reconcile(out_key, name, candidates, unit="%", tolerance=tolerance)
    return out


def _build_buffett(fred_data: Optional[dict], tolerance: float) -> Indicator:
    if not fred_data:
        return Indicator("buffett", "巴菲特指标", unit="%", quality="unavailable")
    gdp = fred_data.get("gdp")
    cap = fred_data.get("equity_market_cap")
    gval = gdp.get("value") if gdp else None
    cval = cap.get("value") if cap else None
    if gval and cval and gval > 0:
        ratio = cval / gval * 100
        # 两个来源其实是同一FRED，无法多源校验，标记 medium
        return Indicator(
            "buffett", "巴菲特指标", value=ratio, unit="%", source="fred",
            sources=["fred"], quality="medium",
            timestamp=gdp.get("date", ""),
            warnings=["由 FRED GDP + 美股总市值计算，非多源验证"],
        )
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
            })
    if north_candidates:
        out["north_money"] = reconcile(
            "north_money", "北向资金", north_candidates, unit="元", tolerance=tolerance,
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


def _run_collect_tasks(cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """并行执行所有数据源任务，返回 (result_map, source_status)。"""
    timeout = float(cfg.get("timeout", 6))
    tasks: dict[str, Callable[[], Any]] = {
        "eastmoney_indices": lambda: eastmoney.fetch_indices(timeout=timeout),
        "sina_indices": lambda: sina.fetch_indices(timeout=timeout),
        "tencent_indices": lambda: tencent.fetch_indices(timeout=timeout),
        "eastmoney_breadth": lambda: eastmoney.fetch_breadth(timeout=timeout),
        "eastmoney_fund_flow": lambda: eastmoney.fetch_fund_flow(timeout=timeout),
        "eastmoney_north": lambda: eastmoney.fetch_north_money(timeout=timeout),
        "eastmoney_sectors": lambda: eastmoney.fetch_industry_sectors(timeout=timeout, top=5),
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
    }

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
) -> MarketSnapshot:
    """抓取当日核心 + 增强数据并返回 MarketSnapshot。"""
    cfg = load_config(config) if config is None else config
    ensure_dirs(cfg)
    date = _today()
    cache = DailyCache(cfg.get("cache_dir", ".cache"))

    if use_cache and not force_refresh:
        cached = cache.get(date)
        if cached and cached.indicators:
            return cached

    start = time.time()
    errors: list[str] = []
    result_map, source_status = _run_collect_tasks(cfg)
    tolerance = float(cfg.get("tolerance", 0.005))

    indicators: dict[str, Indicator] = {}
    indicators.update(_build_a_index_indicators(result_map, tolerance))
    indicators.update(_build_volume_indicators(result_map, tolerance))
    indicators.update(_build_global_index_indicators(result_map, tolerance))
    indicators.update(_build_global_extra(result_map, tolerance))

    fred_data = result_map.get("fred_data")
    akshare_bond = result_map.get("akshare_bond") or {}
    indicators.update(_build_bond_indicators(fred_data, akshare_bond, tolerance))
    indicators["buffett"] = _build_buffett(fred_data, tolerance)

    if cfg.get("enable_enhanced", True):
        indicators.update(_build_enhanced_indicators(result_map, tolerance))

    # 记录错误
    for name, st in source_status.items():
        if not st.get("ok"):
            errors.append(f"{name}: {st.get('error', 'unknown')}")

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
):
    from .summarizer import Summary
    snapshot = fetch_snapshot(config=config, use_cache=use_cache, force_refresh=force_refresh)
    return Summary(snapshot)

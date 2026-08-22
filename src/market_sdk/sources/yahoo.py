from __future__ import annotations

from typing import Any, Optional

from .base import http_get


def _to_float(v: Optional[Any]) -> Optional[float]:
    try:
        if v in (None, "", "-"):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def fetch_quote(symbol: str, timeout: float = 8) -> dict[str, Any]:
    """Yahoo Finance chart API，单标的。"""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {
        "interval": "1d",
        "range": "5d",
    }
    resp = http_get(url, timeout=timeout, params=params)
    if resp.status_code != 200:
        raise RuntimeError(f"Yahoo HTTP {resp.status_code} for {symbol}")
    data = resp.json()
    result = data.get("chart", {}).get("result", [])
    if not result:
        raise RuntimeError(f"Yahoo empty result for {symbol}")
    meta = result[0].get("meta", {})
    price = _to_float(meta.get("regularMarketPrice"))
    prev = _to_float(meta.get("chartPreviousClose") or meta.get("previousClose"))
    pct = None
    if price is not None and prev:
        pct = (price / prev - 1) * 100
    return {
        "symbol": symbol,
        "price": price,
        "prev_close": prev,
        "change_pct": pct,
        "source": "yahoo",
        "timestamp": meta.get("regularMarketTime", ""),
    }


def fetch_quotes(symbols: list[str], timeout: float = 8) -> dict[str, dict[str, Any]]:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    out: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=min(8, len(symbols) or 1)) as pool:
        futures = {pool.submit(fetch_quote, sym, timeout): sym for sym in symbols}
        for fut in as_completed(futures):
            sym = futures[fut]
            try:
                out[sym] = fut.result()
            except Exception:
                continue
    return out

from __future__ import annotations

from typing import Any, Optional

from .base import http_get


def _to_float(v: Optional[str]) -> Optional[float]:
    try:
        if v in (None, "", "."):
            return None
        return float(v)
    except ValueError:
        return None


def fetch_series(series_id: str, timeout: float = 10) -> list[dict[str, Any]]:
    """从 FRED 免费 CSV 接口抓取序列。"""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    resp = http_get(url, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"FRED HTTP {resp.status_code} for {series_id}")

    text = resp.text
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return []

    rows: list[dict[str, Any]] = []
    header = lines[0].split(",")
    for line in lines[1:]:
        parts = line.split(",")
        if len(parts) < 2:
            continue
        rows.append({
            "date": parts[0].strip(),
            "value": _to_float(parts[1]),
        })
    return rows


def fetch_latest(series_id: str, timeout: float = 10) -> Optional[dict[str, Any]]:
    rows = fetch_series(series_id, timeout=timeout)
    if not rows:
        return None
    # 找最后一个有效值
    for row in reversed(rows):
        if row["value"] is not None:
            return row
    return None

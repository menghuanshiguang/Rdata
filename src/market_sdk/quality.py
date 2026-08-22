from __future__ import annotations

import math
import statistics
from typing import Any, Iterable, Optional

from .models import Indicator


def to_float(value: Any) -> Optional[float]:
    """安全转 float，拒绝 None/NaN/inf。"""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def is_valid_price(value: Optional[float]) -> bool:
    return value is not None and value > 0


def reconcile(
    key: str,
    name: str,
    candidates: Iterable[dict[str, Any]],
    unit: str = "",
    tolerance: float = 0.005,
    min_abs_tolerance: float = 0.01,
    single_quality: str = "medium",
) -> Indicator:
    """多源调和：合并多个数据源结果并生成置信度。

    candidates 每个元素:
      {source, value, change_pct?, timestamp?, raw?}
    """
    items: list[dict[str, Any]] = []
    for item in candidates:
        value = to_float(item.get("value"))
        if value is None:
            continue
        items.append(
            {
                "source": str(item.get("source", "")),
                "value": value,
                "change_pct": to_float(item.get("change_pct")),
                "timestamp": str(item.get("timestamp") or ""),
                "raw": item.get("raw") or {},
            }
        )

    if not items:
        return Indicator(key=key, name=name, unit=unit, quality="unavailable",
                         warnings=["所有数据源均无有效数据"])

    sources = [i["source"] for i in items]
    values = [i["value"] for i in items]
    warnings: list[str] = []

    if len(items) == 1:
        it = items[0]
        return Indicator(
            key=key,
            name=name,
            value=it["value"],
            unit=unit,
            change_pct=it["change_pct"],
            source=it["source"],
            sources=sources,
            quality=single_quality,
            timestamp=it["timestamp"],
            raw=it["raw"],
            warnings=["单源数据，未经过多源交叉确认"],
        )

    # 多个源：先找最大一致组
    # 简单策略：如果所有值与中位数偏差小于容差 -> high
    median = statistics.median(values)
    close = [
        i for i in items
        if abs(i["value"] - median) <= max(min_abs_tolerance, abs(median) * tolerance)
    ]

    if len(close) >= 2:
        final_value = statistics.median([i["value"] for i in close])
        final_sources = [i["source"] for i in close]
        quality = "high" if len(close) == len(items) else "medium"
        if len(close) < len(items):
            warnings.append(
                f"多源不一致，采用 {len(close)}/{len(items)} 个源的共识值；"
                f"忽略 {', '.join(i['source'] for i in items if i not in close)}"
            )
        return Indicator(
            key=key,
            name=name,
            value=final_value,
            unit=unit,
            change_pct=next((i["change_pct"] for i in close if i["change_pct"] is not None), None),
            source="+".join(final_sources),
            sources=sources,
            quality=quality,
            timestamp=max([i["timestamp"] for i in items], default=""),
            raw={"candidates": items, "median": final_value},
            warnings=warnings,
        )

    # 没有形成一致组：冲突
    return Indicator(
        key=key,
        name=name,
        value=median,
        unit=unit,
        change_pct=None,
        source="conflict",
        sources=sources,
        quality="conflict",
        timestamp="",
        raw={"candidates": items, "median": median},
        warnings=["多源数据冲突，当前值为中位数，请人工确认"],
    )


def format_num(value: Optional[float], unit: str = "", digits: int = 2) -> str:
    if value is None:
        return "暂无数据"
    if unit in ("%", "pct"):
        return f"{value:.{digits}f}%"
    return f"{value:.{digits}f} {unit}".strip()


def format_amount_cn(value: Optional[float]) -> str:
    """把金额格式化为 万/亿/万亿。"""
    if value is None:
        return "暂无数据"
    v = abs(value)
    sign = "-" if value < 0 else ""
    if v >= 1e12:
        return f"{sign}{v / 1e12:.2f}万亿"
    if v >= 1e8:
        return f"{sign}{v / 1e8:.2f}亿"
    if v >= 1e4:
        return f"{sign}{v / 1e4:.2f}万"
    return f"{sign}{v:.2f}"

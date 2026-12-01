from __future__ import annotations

import datetime as _dt
import math
import statistics
from typing import Any, Iterable, Optional

from .models import Indicator

#: 数据超过这么多天就判 stale（config 的 max_age_days 可覆盖）。
DEFAULT_MAX_AGE_DAYS: float = 3

#: 源给的时间格式五花八门，这里能认出几种就认几种；认不出就返回 None（= 不知道新旧）。
_AS_OF_FORMATS = ("%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d", "%Y%m%d", "%Y-%m", "%Y")


def parse_as_of(raw: Any) -> Optional[_dt.date]:
    """把源给的日期串解析成 date；解析不出返回 None。"""
    s = str(raw or "").strip()
    if not s:
        return None
    for fmt in _AS_OF_FORMATS:
        try:
            return _dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    m = s[:10].replace("/", "-")
    try:
        return _dt.datetime.strptime(m, "%Y-%m-%d").date()
    except ValueError:
        return None


def finalize(ind: Indicator, max_age_days: float = DEFAULT_MAX_AGE_DAYS,
             today: Optional[_dt.date] = None, date_source: str = "",
             as_of: str = "") -> Indicator:
    """算 as_of / age_days / usable（督查 2026-12-01 定的口径）。

    date_source 三选一：
      live    本次实时取到的（行情类都是这种）→ as_of=""、age_days=0
      source  源端明确给了数据日期 → age_days=今天-as_of，超阈值 → quality="stale"
      unknown 来自缓存或跨日回退但不知道日期 → age_days=None，一律不可用

    usable = value 不是 None 且 quality ∈ {high, medium}
             且（live 或（source 且 age_days 不为 None 且未超阈值））
    conflict / unavailable / stale 一律 usable=False；value 里留数字只供人看。
    """
    today = today or _dt.date.today()
    ds = (date_source or ind.date_source or "live").strip() or "live"
    if ds not in ("live", "source", "unknown"):
        ds = "unknown"
    ind.date_source = ds

    if ds == "live":
        ind.as_of = ""
        ind.age_days = 0.0
    else:
        d = parse_as_of(as_of or ind.as_of or ind.timestamp)
        if d is None:
            ind.as_of = ""
            ind.age_days = None
            if ds == "source":
                # 自称 source 却给不出日期，等于不知道 —— 降成 unknown 别硬装知道
                ind.date_source = ds = "unknown"
                note = "源端没给出数据日期，无法判断新旧"
                if note not in ind.warnings:
                    ind.warnings.append(note)
        else:
            ind.as_of = d.isoformat()
            ind.age_days = float((today - d).days)
            if ds == "source" and ind.age_days > max_age_days and ind.quality in ("high", "medium"):
                ind.quality = "stale"
                note = (f"数据日期 {ind.as_of}，距今 {int(ind.age_days)} 天，"
                        f"超过 {max_age_days} 天阈值")
                if note not in ind.warnings:
                    ind.warnings.append(note)

    fresh = (ds == "live"
             or (ds == "source" and ind.age_days is not None and ind.age_days <= max_age_days))
    ind.usable = bool(ind.value is not None
                      and ind.quality in ("high", "medium")
                      and fresh)
    return ind


def apply_freshness(indicators: dict[str, Indicator], max_age_days: float = DEFAULT_MAX_AGE_DAYS,
                    today: Optional[_dt.date] = None) -> dict[str, Indicator]:
    """对整张表跑一遍 finalize（含手工构造、没走 reconcile 的指标）。"""
    for ind in indicators.values():
        finalize(ind, max_age_days=max_age_days, today=today)
    return indicators


#: 时效与质量的严重程度：派生指标继承输入里最差的那一档。
_DS_RANK = {"live": 0, "source": 1, "unknown": 2}
_Q_RANK = {"high": 0, "medium": 1, "stale": 2, "conflict": 3, "unavailable": 4}


def derive(inputs: Iterable[Indicator], key: str, name: str, value: Optional[float],
           unit: str = "", source: str = "", sources: Optional[Iterable[str]] = None,
           warnings: Optional[Iterable[str]] = None,
           max_age_days: float = DEFAULT_MAX_AGE_DAYS,
           today: Optional[_dt.date] = None) -> Indicator:
    """派生指标（相减、比值）继承输入里最差的时效与质量。

    直接构造的 Indicator 默认 date_source="live"，finalize 会判它新鲜可用；
    若输入其实是 stale/unknown（如跨日回退的国债收益率），相减出来的
    「股债性价比」就会被当成今天的数。派生值不得比它的来源更新。
    """
    ins = list(inputs)
    ind = Indicator(
        key=key, name=name, value=value, unit=unit, source=source,
        sources=list(sources or []), warnings=list(warnings or []),
    )
    if ins:
        ind.date_source = max((i.date_source or "live" for i in ins),
                              key=lambda s: _DS_RANK.get(s, 2))
        worst_q = max((i.quality or "medium" for i in ins), key=lambda s: _Q_RANK.get(s, 4))
        # 派生值不经过多源交叉，最好只算 medium
        ind.quality = worst_q if _Q_RANK.get(worst_q, 4) > _Q_RANK["medium"] else "medium"
        dates = sorted(i.as_of for i in ins if i.as_of)
        ind.as_of = dates[0] if dates else ""
    else:
        ind.date_source = "unknown"
    return finalize(ind, max_age_days=max_age_days, today=today)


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
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
    as_of: str = "",
    date_source: str = "live",
    today: Optional[_dt.date] = None,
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
        ind = Indicator(key=key, name=name, unit=unit, quality="unavailable",
                        warnings=["所有数据源均无有效数据"])
        return finalize(ind, max_age_days=max_age_days, today=today,
                        date_source=date_source, as_of=as_of)

    sources = [i["source"] for i in items]
    values = [i["value"] for i in items]
    warnings: list[str] = []

    if len(items) == 1:
        it = items[0]
        ind = Indicator(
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
        return finalize(ind, max_age_days=max_age_days, today=today,
                        date_source=date_source, as_of=as_of)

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
        ind = Indicator(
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
        return finalize(ind, max_age_days=max_age_days, today=today,
                        date_source=date_source, as_of=as_of)

    # 没有形成一致组：冲突。值仍留中位数**只供人看**，但 usable 必为 False ——
    # 下游只许读 usable，读裸 value 就是把冲突吞掉（2026-12-01 的 vix 就是这样漏出去的）。
    # 各源候选留在 raw.candidates 里，人工判断时能看到到底哪几个源、差多少。
    ind = Indicator(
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
        warnings=[f"多源数据冲突（{len(items)} 个源），value 仅展示中位数，不可用于计算"],
    )
    return finalize(ind, max_age_days=max_age_days, today=today,
                        date_source=date_source, as_of=as_of)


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

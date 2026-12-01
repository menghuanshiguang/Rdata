from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional


@dataclass
class Indicator:
    """标准化后的单个指标。"""

    key: str
    name: str
    value: Optional[float] = None
    unit: str = ""
    change_pct: Optional[float] = None
    source: str = ""
    sources: list[str] = field(default_factory=list)
    quality: str = "unavailable"
    timestamp: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    #: 这个值是怎么来的，只有三种：live=本次实时取到 ｜ source=源端给了数据日期
    #: ｜ unknown=来自缓存或跨日回退但不知道日期。"不知道"一律 usable=False。
    date_source: str = "live"
    #: 数据本身的日期（来自源），不是采集时间。判不出来就留空。
    as_of: str = ""
    #: 距今多少天；as_of 判不出 → None（= 不知道新旧，不许当可用）。
    age_days: Optional[float] = None
    #: 下游唯一允许读的开关。usable 为假时 value 里的数字只供人看。
    usable: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "change_pct": self.change_pct,
            "source": self.source,
            "sources": self.sources,
            "quality": self.quality,
            "timestamp": self.timestamp,
            "raw": self.raw,
            "warnings": self.warnings,
            "date_source": self.date_source,
            "as_of": self.as_of,
            "age_days": self.age_days,
            "usable": self.usable,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Indicator":
        # 旧归档（没有 as_of/age_days/usable）也要能读回来，多余的键忽略。
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class MarketSnapshot:
    """一次采集的完整快照。"""

    date: str
    generated_at: str
    indicators: dict[str, Indicator] = field(default_factory=dict)
    source_status: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    performance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "generated_at": self.generated_at,
            "indicators": {k: v.to_dict() for k, v in self.indicators.items()},
            "source_status": self.source_status,
            "errors": self.errors,
            "performance": self.performance,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MarketSnapshot":
        indicators = {
            k: Indicator.from_dict(v)
            for k, v in data.get("indicators", {}).items()
        }
        return cls(
            date=data.get("date", ""),
            generated_at=data.get("generated_at", ""),
            indicators=indicators,
            source_status=data.get("source_status", {}),
            errors=data.get("errors", []),
            performance=data.get("performance", {}),
        )

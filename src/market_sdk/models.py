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
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Indicator":
        return cls(**data)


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

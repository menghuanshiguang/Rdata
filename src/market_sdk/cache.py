from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .models import MarketSnapshot


class DailyCache:
    """简单的按日 JSON 缓存。"""

    def __init__(self, cache_dir: str | Path = ".cache"):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, date: str) -> Path:
        return self.dir / f"{date}.json"

    def get(self, date: str) -> Optional[MarketSnapshot]:
        p = self._path(date)
        if not p.exists():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return MarketSnapshot.from_dict(data)
        except Exception:
            return None

    def put(self, snapshot: MarketSnapshot) -> None:
        p = self._path(snapshot.date)
        p.write_text(
            json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def latest_date(self) -> Optional[str]:
        dates = [f.stem for f in self.dir.glob("*.json") if f.stem.isdigit()]
        return max(dates) if dates else None

    def get_latest(self) -> Optional[MarketSnapshot]:
        date = self.latest_date()
        if not date:
            return None
        return self.get(date)

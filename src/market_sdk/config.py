from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    "cache_dir": ".cache",
    "output_dir": "output",
    "timezone": "Asia/Shanghai",
    "timeout": 6,
    "max_workers": 8,
    "time_budget_seconds": 15,
    "enable_enhanced": True,
    #: 数据日期距今超过这么多天就判 stale、usable=False（不复用旧数据喂信号）
    "max_age_days": 3,
    "tolerance": 0.005,
    "sources": {
        "china": ["eastmoney", "sina", "tencent"],
        "global": ["sina", "tencent", "yahoo"],
        "macro": ["fred"],
    },
}


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """加载 config.json，未提供时使用默认配置。"""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))

    candidates: list[Path] = []
    if path is not None:
        candidates.append(Path(path))
    else:
        for name in ("config.json", "config.example.json"):
            p = Path(name)
            if p.exists():
                candidates.append(p)
                break

    for p in candidates:
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                cfg.update(data)
                for key, value in data.get("sources", {}).items():
                    cfg["sources"][key] = value
            except Exception:
                pass
            break

    return cfg


def ensure_dirs(cfg: dict[str, Any]) -> None:
    for key in ("cache_dir", "output_dir"):
        raw = cfg.get(key, ".")
        Path(raw).mkdir(parents=True, exist_ok=True)

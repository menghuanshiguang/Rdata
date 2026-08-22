from __future__ import annotations

import re
from typing import Any, Optional

from .base import http_get


def fetch_us_gdp() -> Optional[dict[str, Any]]:
    """从 multpl.com 获取美国名义 GDP（万亿美元）。"""
    try:
        resp = http_get("https://www.multpl.com/us-gdp", timeout=10)
        if resp.status_code != 200:
            return None
        text = resp.text
        m = re.search(r"Current US GDP is\s+([\d.]+)\s+trillion", text, re.IGNORECASE)
        if not m:
            m2 = re.search(r">\s*([\d.]+)\s+trillion\s*<", text)
            m = m2
        if not m:
            return None
        return {"gdp_trillion": float(m.group(1)), "source": "multpl"}
    except Exception:
        return None

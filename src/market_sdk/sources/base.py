from __future__ import annotations

import re
from typing import Any, Optional

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def http_get(url: str, *, headers: Optional[dict[str, str]] = None,
             timeout: float = 6, params: Optional[dict] = None) -> requests.Response:
    h = dict(HEADERS)
    if headers:
        h.update(headers)
    return SESSION.get(url, headers=h, timeout=timeout, params=params)


def decode_response(resp: requests.Response, encoding: str = "gb18030") -> str:
    resp.encoding = encoding
    return resp.text


def parse_vars(text: str) -> dict[str, list[str]]:
    """解析形如 var hq_str_code=\"a,b,c\"; 的行情文本。"""
    result: dict[str, list[str]] = {}
    pattern = re.compile(r'var\s+hq_str_([^=]+)="([^"]*)"')
    for m in pattern.finditer(text):
        code = m.group(1).strip()
        body = m.group(2)
        result[code] = [x.strip() for x in body.split(",")]
    return result

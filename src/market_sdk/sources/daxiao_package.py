"""大霄策略定级数据包: 全球核心指标一键汇总。

数据源分层(稳定性优先):
  - 腾讯(稳定): 美股三大+VIX+布油/黄金/WTI+恒指/恒科/沪指
  - 东财(尽力而为): 日经225/韩国KOSPI,失败自动跳过
"""
from __future__ import annotations

from typing import Any

from .base import http_get
from .tencent import fetch_globals, fetch_quotes

EM_URL = ("https://push2.eastmoney.com/api/qt/ulist.np/get"
          "?secids=100.N225,100.KS11&fields=f2,f3,f12,f14")
EM_FIELDS = {"N225": "日经225", "KS11": "韩国KOSPI"}

GLOBALS = {
    "us_dji": "道琼斯",
    "us_ixic": "纳斯达克综合",
    "us_spx": "标普500",
    "vix": "VIX恐慌指数",
    "brent": "布伦特原油",
    "gold": "伦敦金",
    "wti": "WTI原油",
}


def _fetch_em_asia(timeout: float = 8) -> dict[str, dict[str, Any]]:
    """日经/韩综(东财, 风控时跳过)。"""
    out = {}
    try:
        resp = http_get(EM_URL, headers={"Referer": "https://quote.eastmoney.com/"},
                        timeout=timeout)
        for it in resp.json().get("data", {}).get("diff", []):
            code = it.get("f12", "")
            if code not in EM_FIELDS:
                continue
            price, chg = it.get("f2"), it.get("f3")
            if not isinstance(price, (int, float)) or price <= 0:
                continue
            out[EM_FIELDS[code]] = {
                "price": round(price / 100, 2),
                "change_pct": round(chg / 100, 2) if isinstance(chg, (int, float)) else None,
                "source": "eastmoney",
            }
    except Exception:
        pass
    return out


def fetch_daxiao_package(timeout: float = 10) -> dict[str, Any]:
    """大霄定级数据包。"""
    pkg: dict[str, Any] = {"source": "rdata-daxiao"}
    # 1) 腾讯全球(美股/VIX/商品) — 稳定主源
    g = fetch_globals(timeout=timeout)
    for key, name in GLOBALS.items():
        if key in g:
            pkg[name] = {
                "price": g[key].get("price"),
                "change_pct": g[key].get("change_pct"),
                "source": "tencent",
            }
    # 2) 港股/恒科/沪指
    quotes = fetch_quotes(["hkHSI", "hkHSTECH", "sh000001"], timeout=timeout)
    qmap = {k.lower(): v for k, v in quotes.items()}
    for qcode, name in [("hkhsi", "恒生指数"), ("hkhstech", "恒生科技"), ("sh000001", "上证指数")]:
        q = qmap.get(qcode)
        if q:
            pkg[name] = {"price": q["price"], "change_pct": q["change_pct"], "source": "tencent"}
    # 3) 日经/韩综(东财) — 尽力而为
    pkg.update(_fetch_em_asia(timeout=timeout))
    return pkg


def render_package(pkg: dict[str, Any]) -> str:
    lines = ["=== 大霄定级数据包 ==="]
    for k, v in pkg.items():
        if k == "source":
            continue
        if isinstance(v, dict):
            price = v.get("price")
            chg = v.get("change_pct")
            lines.append(f"{k:<14} {price if price is not None else 'N/A':>12}  "
                         f"{chg if chg is not None else 'N/A'}%")
    return "\n".join(lines)

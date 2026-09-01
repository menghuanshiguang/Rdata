"""技术分析工具: MACD / 地量地价扫描。"""
from __future__ import annotations

from typing import Any, Optional

from .sources.tencent_kline import fetch_kline


def _ema(vals: list[float], n: int) -> list[float]:
    e = [vals[0]]
    for v in vals[1:]:
        e.append(e[-1] * (n - 1) / (n + 1) + v * 2 / (n + 1))
    return e


def compute_macd(closes: list[float], fast: int = 12, slow: int = 26,
                 signal: int = 9) -> dict[str, Any]:
    """MACD。返回最新值+状态判断。"""
    e_fast = _ema(closes, fast)
    e_slow = _ema(closes, slow)
    dif = [a - b for a, b in zip(e_fast, e_slow)]
    dea = _ema(dif, signal)
    hist = [(d - s) * 2 for d, s in zip(dif, dea)]
    cross = "金叉" if dif[-1] > dea[-1] else "死叉/未金叉"
    trend = "扩大" if abs(hist[-1]) > abs(hist[-2]) else "收窄"
    zone = ("零轴上" if dif[-1] > 0
            else "零轴下但接近" if dif[-1] > -0.05
            else "零轴下深水")
    return {
        "dif": round(dif[-1], 4),
        "dea": round(dea[-1], 4),
        "hist": round(hist[-1], 4),
        "dif_prev": round(dif[-2], 4),
        "hist_prev": round(hist[-2], 4),
        "cross": cross,
        "trend": trend,
        "zone": zone,
    }


def macd_by_code(code: str, period: str = "day", n: int = 120) -> dict[str, Any]:
    """直接对代码计算MACD(默认日线, 可用 week/month)。"""
    rows = fetch_kline(code, period=period, n=n)
    closes = [r["close"] for r in rows]
    result = compute_macd(closes)
    result["code"] = code
    result["period"] = period
    result["last_date"] = rows[-1]["date"]
    return result


# 地量地价扫描候选池
SCAN_CANDIDATES = [
    ("sh512480", "半导体"), ("sz159995", "芯片"), ("sh512010", "医药"),
    ("sz512170", "医疗"), ("sz159992", "创新药A"), ("sh513120", "创新药港"),
    ("sh512690", "白酒"), ("sz159928", "消费"), ("sh515170", "食品饮料"),
    ("sz159755", "电池"), ("sh515790", "光伏"), ("sz159967", "创业板"),
    ("sh512660", "军工"), ("sh512000", "券商"), ("sh512800", "银行"),
    ("sh512070", "保险"), ("sh512200", "房地产"), ("sh515220", "煤炭"),
    ("sz159611", "电力"), ("sh512400", "有色"), ("sh512720", "计算机"),
    ("sz159852", "软件"), ("sh515880", "通信"), ("sh516510", "云计算"),
    ("sz159819", "人工智能"), ("sz159869", "游戏"), ("sh512980", "传媒"),
    ("sh562500", "机器人"), ("sh513180", "恒生科技"), ("sz159920", "恒生"),
    ("sh513100", "纳指"), ("sh513050", "中概互联"), ("sz513330", "港股互联网"),
    ("sh510880", "红利"), ("sh512890", "红利低波"),
]


def scan_volume_low_price(n: int = 12) -> list[dict[str, Any]]:
    """地量地价扫描: 量分位低 + 跌幅深 + 波动收敛 + 接近前低。"""
    rows = []
    for sym, name in SCAN_CANDIDATES:
        try:
            k = fetch_kline(sym, n=260)
            if len(k) < 60:
                continue
            cls = [r["close"] for r in k]
            vols = [r["volume"] for r in k]
            cur = cls[-1]
            v5 = sum(vols[-5:]) / 5
            vol_pct = sum(1 for v in vols if v <= v5) / len(vols) * 100
            vol20 = (max(cls[-20:]) / min(cls[-20:]) - 1) * 100
            d_hi = (cur / max(cls) - 1) * 100
            near_low = cur <= min(cls[-30:]) * 1.02
            score = (3 if vol_pct <= 15 else 2 if vol_pct <= 25 else 1 if vol_pct <= 35 else 0) + \
                    (3 if d_hi <= -30 else 2 if d_hi <= -20 else 1 if d_hi <= -12 else 0) + \
                    (2 if vol20 <= 6 else 1 if vol20 <= 9 else 0) + (2 if near_low else 0)
            rows.append({
                "code": sym, "name": name, "price": round(cur, 3),
                "vol_pct": round(vol_pct, 1), "dist_high": round(d_hi, 1),
                "vol20_amp": round(vol20, 1), "near_low": near_low,
                "score": score,
            })
        except Exception:
            continue
    rows.sort(key=lambda r: -r["score"])
    return rows[:n]

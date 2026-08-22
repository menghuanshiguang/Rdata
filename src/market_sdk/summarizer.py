from __future__ import annotations

from typing import Any, Optional

from .models import Indicator, MarketSnapshot
from .quality import format_amount_cn


def _num(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return "暂无数据"
    return f"{value:.{digits}f}"


def _pct(value: Optional[float]) -> str:
    if value is None:
        return ""
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.2f}%"


def _line(name: str, indicator: Optional[Indicator], suffix: str = "") -> str:
    if indicator is None or indicator.value is None:
        return f"{name}：暂无数据"
    value = _num(indicator.value)
    pct = _pct(indicator.change_pct)
    warn = ""
    if indicator.quality == "stale":
        warn = "（缓存数据）"
    elif indicator.quality == "low":
        warn = "（单源）"
    elif indicator.quality == "conflict":
        warn = "（冲突）"
    elif indicator.quality == "unavailable":
        warn = "（缺失）"
    return f"{name}：{value}{suffix}{pct}{warn}"


class Summary:
    """今日市场汇总。"""

    def __init__(self, snapshot: MarketSnapshot):
        self.snapshot = snapshot

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.snapshot.date,
            "generated_at": self.snapshot.generated_at,
            "indicators": self.snapshot.to_dict()["indicators"],
            "performance": self.snapshot.performance,
            "errors": self.snapshot.errors,
        }

    def to_text(self) -> str:
        s = self.snapshot
        ind = s.indicators
        date_str = f"{s.date[:4]}-{s.date[4:6]}-{s.date[6:8]}"
        lines: list[str] = [
            f"📅 今日（{date_str}）",
            "",
            "【A股大盘】",
        ]
        lines.append(_line("上证指数", ind.get("a_shanghai"), " 点"))
        lines.append(_line("深证成指", ind.get("a_shenzhen"), " 点"))
        lines.append(_line("创业板指", ind.get("a_chinext"), " 点"))
        lines.append(_line("沪深300", ind.get("a_hs300"), " 点"))
        lines.append(_line("科创50", ind.get("a_kc50"), " 点"))

        lines += ["", "【市场量能】"]
        amt = ind.get("a_market_amount")
        lines.append(f"两市成交额：{format_amount_cn(amt.value) if amt and amt.value is not None else '暂无数据'}")
        vol = ind.get("a_market_volume")
        lines.append(f"两市成交量：{format_amount_cn(vol.value) if vol and vol.value is not None else '暂无数据'}（手）")
        up = ind.get("a_up_count")
        down = ind.get("a_down_count")
        if up and up.value is not None and down and down.value is not None:
            lines.append(f"上涨/下跌家数：{int(up.value)} / {int(down.value)}")
        else:
            lines.append("上涨/下跌家数：暂无数据")

        lines += ["", "【全球市场】"]
        lines.append(_line("标普500", ind.get("us_spx"), " 点"))
        lines.append(_line("纳斯达克", ind.get("us_nasdaq"), " 点"))
        lines.append(_line("道琼斯", ind.get("us_dow"), " 点"))

        lines += ["", "【债市与商品】"]
        lines.append(_line("美债 2Y", ind.get("us2y"), "%"))
        lines.append(_line("美债 10Y", ind.get("us10y"), "%"))
        lines.append(_line("美债 30Y", ind.get("us30y"), "%"))
        lines.append(_line("布伦特原油", ind.get("brent"), " 美元/桶"))
        lines.append(_line("巴菲特指标", ind.get("buffett"), "%"))

        lines += ["", "【增强数据】"]
        lines.append(_line("北向资金", ind.get("north_money"), " 元"))
        lines.append(_line("主力资金净流入", ind.get("main_flow"), " 元"))
        lines.append(_line("美元指数", ind.get("dollar_index"), " 点"))
        lines.append(_line("黄金", ind.get("gold"), " 美元/盎司"))
        lines.append(_line("VIX", ind.get("vix"), " 点"))

        sector = ind.get("sector_top")
        if sector and sector.raw.get("top"):
            tops = sector.raw["top"][:3]
            tex = "、".join(f"{x.get('name')} {_pct(x.get('change_pct'))}" for x in tops)
            lines.append(f"行业板块：{tex}")

        lines += ["", "【数据质量】"]
        quality_counts: dict[str, int] = {}
        for item in ind.values():
            quality_counts[item.quality] = quality_counts.get(item.quality, 0) + 1
        quality_text = "，".join(f"{k}:{v}" for k, v in sorted(quality_counts.items()))
        lines.append(f"质量分布：{quality_text}")
        if s.performance:
            lines.append(
                f"耗时：{s.performance.get('elapsed_seconds', '?')} 秒；"
                f"数据源成功 {s.performance.get('ok_count', 0)}/{s.performance.get('source_count', 0)}"
            )
        if s.errors:
            lines.append("错误：" + "；".join(s.errors[:5]))
        return "\n".join(lines)

    def to_markdown(self) -> str:
        text = self.to_text()
        return text.replace("📅 今日", "## 📅 今日")

    def to_json(self) -> str:
        import json
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    def save_json(self, path: str) -> None:
        from .report import export_json
        export_json(self.snapshot, path)

    def save_excel(self, path: str) -> None:
        from .report import export_excel
        export_excel(self.snapshot, path)

    def save_text(self, path: str) -> None:
        from pathlib import Path
        Path(path).write_text(self.to_text(), encoding="utf-8")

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


def _market_status(date_str: str) -> str:
    """简单判断：周末休市；工作日按时间显示交易中/已收盘。"""
    from datetime import datetime
    try:
        dt = datetime.strptime(date_str, "%Y%m%d")
    except Exception:
        return "未知"
    if dt.weekday() >= 5:
        return "休市"
    now = datetime.now()
    if now.date() == dt.date():
        t = now.time()
        if t < datetime.now().replace(hour=9, minute=30, second=0).time():
            return "休市"
        if t <= datetime.now().replace(hour=11, minute=30, second=0).time():
            return "交易中"
        if t < datetime.now().replace(hour=13, minute=0, second=0).time():
            return "午间休市"
        if t <= datetime.now().replace(hour=15, minute=0, second=0).time():
            return "交易中"
        return "已收盘"
    return "已收盘"


def _line(name: str, indicator: Optional[Indicator], suffix: str = "") -> str:
    if indicator is not None and indicator.quality == "conflict" and indicator.value is None:
        n = len((indicator.raw or {}).get("candidates") or [])
        return f"{name}：数据冲突（{n} 个源不一致，不给值）"
    if indicator is None or indicator.value is None:
        return f"{name}：暂无数据"
    # 金额类（元）用万/亿缩写，别印成 -15045853156.00 元；后缀自己带亿/万亿，不再拼单位
    if (suffix or "").strip() == "元":
        value, suffix = format_amount_cn(indicator.value), "元"
    else:
        value = _num(indicator.value)
    pct = _pct(indicator.change_pct)
    warn = ""
    if indicator.quality == "stale":
        age = f"，{int(indicator.age_days)} 天前" if indicator.age_days is not None else ""
        warn = f"（数据过期{age}）"
    elif indicator.quality == "conflict":
        warn = "（冲突）"
    elif indicator.quality == "unavailable":
        warn = "（缺失）"
    elif len(indicator.sources) <= 1:
        warn = "（单源）"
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
        date_str = f"{s.date[:4]}年{s.date[4:6]}月{s.date[6:8]}日"
        status = _market_status(s.date)
        lines: list[str] = [
            f"📅 今日（{date_str}）（{status}）",
            "",
            "【A股大盘】",
        ]
        lines.append(_line("上证指数", ind.get("a_shanghai"), " 点"))
        lines.append(_line("深证成指", ind.get("a_shenzhen"), " 点"))
        lines.append(_line("创业板指", ind.get("a_chinext"), " 点"))
        lines.append(_line("沪深300", ind.get("a_hs300"), " 点"))
        lines.append(_line("科创50", ind.get("a_kc50"), " 点"))

        lines += ["", "【港股】"]
        lines.append(_line("恒生指数", ind.get("hsi"), " 点"))
        lines.append(_line("恒生科技", ind.get("hstech"), " 点"))

        lines += ["", "【市场量能与情绪】"]
        amt = ind.get("a_market_amount")
        lines.append(f"两市成交额：{format_amount_cn(amt.value) if amt and amt.value is not None else '暂无数据'}")
        vol = ind.get("a_market_volume")
        lines.append(f"两市成交量：{format_amount_cn(vol.value) if vol and vol.value is not None else '暂无数据'}（手）")
        lines.append(_line("量能环比(成交量)", ind.get("a_volume_change_pct"), "%"))
        up = ind.get("a_up_count")
        down = ind.get("a_down_count")
        if up and up.value is not None and down and down.value is not None:
            lines.append(f"上涨/下跌家数：{int(up.value)} / {int(down.value)}")
        else:
            lines.append("上涨/下跌家数：暂无数据")
        lines.append(_line("涨停家数", ind.get("limit_up_count"), " 家"))
        lines.append(_line("跌停家数", ind.get("limit_down_count"), " 家"))
        lines.append(_line("破净股数量", ind.get("break_net_count"), " 只"))
        lines.append(_line("破净股比例", ind.get("break_net_ratio"), "%"))

        sector = ind.get("sector_top")
        if sector and sector.raw.get("top"):
            tops = sector.raw["top"][:4]
            parts = []
            for x in tops:
                if x.get("count") is not None:
                    parts.append(f"{x.get('name')}({x.get('count')})")
                else:
                    parts.append(f"{x.get('name')} {_pct(x.get('change_pct'))}")
            lines.append(f"领涨板块：{'、'.join(parts)}")
        sector_down = ind.get("sector_top_down")
        if sector_down and sector_down.raw.get("top"):
            tops = sector_down.raw["top"][:4]
            parts = []
            for x in tops:
                if x.get("count") is not None:
                    parts.append(f"{x.get('name')}({x.get('count')})")
                else:
                    parts.append(f"{x.get('name')} {_pct(x.get('change_pct'))}")
            lines.append(f"领跌板块：{'、'.join(parts)}")

        lines += ["", "【估值与债市】"]
        lines.append(_line("中国10年期国债收益率", ind.get("cn10y"), "%"))
        lines.append(_line("中国2年期国债收益率", ind.get("cn2y"), "%"))
        lines.append(_line("中国10Y-2Y期限利差", ind.get("cn_yield_spread"), "%"))
        lines.append(_line("美债 2Y", ind.get("us2y"), "%"))
        lines.append(_line("美债 10Y", ind.get("us10y"), "%"))
        lines.append(_line("美债 30Y", ind.get("us30y"), "%"))
        lines.append(_line("沪深300 PE", ind.get("hs300_pe"), ""))
        lines.append(_line("沪深300 PE 10年分位", ind.get("hs300_pe_percentile_10y"), "%"))
        lines.append(_line("沪深300 PB", ind.get("hs300_pb"), ""))
        lines.append(_line("沪深300 PB 10年分位", ind.get("hs300_pb_percentile_10y"), "%"))
        lines.append(_line("沪深300股息率", ind.get("hs300_dividend_yield"), "%"))
        lines.append(_line("沪深300股债性价比", ind.get("spread_hs300"), "%"))
        lines.append(_line("上证50 PE", ind.get("sz50_pe"), ""))
        lines.append(_line("上证50 PE 10年分位", ind.get("sz50_pe_percentile_10y"), "%"))
        lines.append(_line("上证50 PB", ind.get("sz50_pb"), ""))
        lines.append(_line("上证50 PB 10年分位", ind.get("sz50_pb_percentile_10y"), "%"))
        lines.append("  PE口径：乐咕乐股滚动市盈率；此前14.85为中证官网口径，已统一为滚动口径")
        lines.append(_line("上证50股息率", ind.get("sz50_dividend_yield"), "%"))
        lines.append(_line("上证50股债性价比", ind.get("spread_sz50"), "%"))
        buff = ind.get("buffett")
        lines.append(_line("巴菲特指标", buff, "%"))
        if buff and buff.raw.get("formula"):
            lines.append(f"  口径：{buff.raw['formula']}")

        lines += ["", "【全球市场】"]
        lines.append(_line("标普500", ind.get("us_spx"), " 点"))
        lines.append(_line("纳斯达克", ind.get("us_nasdaq"), " 点"))
        lines.append(_line("道琼斯", ind.get("us_dow"), " 点"))

        lines += ["", "【商品与汇率】"]
        lines.append(_line("布伦特原油", ind.get("brent"), " 美元/桶"))
        lines.append(_line("铜价", ind.get("copper"), " 美元"))
        lines.append(_line("黄金", ind.get("gold"), " 美元/盎司"))
        lines.append(_line("美元指数", ind.get("dollar_index"), " 点"))
        lines.append(_line("离岸人民币", ind.get("cnh"), ""))
        lines.append(_line("VIX", ind.get("vix"), " 点"))

        lines += ["", "【资金与机构动向】"]
        north = ind.get("north_money")
        if north and north.value is None:
            lines.append("北向资金：暂无有效数据（不以0元冒充）")
        elif north and north.value is not None:
            # value 现在统一是元（adapter 把亿元折成元），别再用「亿元」写死格式。
            note = ""
            if north.date_source == "source" and north.as_of:
                note = (f"（数据日期 {north.as_of}，{int(north.age_days)} 天前，"
                        f"{'不可用' if not north.usable else '可用'}）")
            lines.append(f"北向资金：{format_amount_cn(north.value)}元{note}")
        lines.append(_line("主力资金净流入", ind.get("main_flow"), " 元"))
        margin = ind.get("margin_finance_balance")
        if margin and margin.value is not None:
            lines.append(f"融资余额：{margin.value:.2f} 亿元")
        else:
            lines.append("融资余额：暂无数据")
        sec = ind.get("margin_security_balance")
        if sec and sec.value is not None:
            lines.append(f"融券余额：{sec.value:.2f} 亿元")
        else:
            lines.append("融券余额：暂无数据")
        lines.append(_line("近7日回购公司数", ind.get("repurchase_count_7d"), " 家"))
        rep = ind.get("repurchase_amount_7d")
        if rep and rep.value is not None:
            lines.append(f"近7日已回购金额：{format_amount_cn(rep.value)}")
        else:
            lines.append("近7日已回购金额：暂无数据")
        lines.append(_line("新基金数量", ind.get("new_fund_total"), " 只"))
        lines.append(_line("本月新基金", ind.get("new_fund_month"), " 只"))
        lines.append(_line("近90日新股数量", ind.get("ipo_count_90d"), " 只"))
        lines.append(_line("新股破发数量", ind.get("ipo_break_count"), " 只"))
        lines.append(_line("新股破发率(近似)", ind.get("ipo_break_rate"), "%"))
        lines.append(_line("新股首日平均涨幅", ind.get("ipo_avg_gain"), "%"))
        ipo_count_ind = ind.get("ipo_count_90d")
        if ipo_count_ind and ipo_count_ind.value is not None and ipo_count_ind.value < 20:
            lines.append("⚠️ 新股样本不足20只，破发率仅作参考")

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

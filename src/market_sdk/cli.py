from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .collector import fetch_daily_summary, fetch_snapshot
from .config import load_config, ensure_dirs
from .report import export_excel, export_json, export_text
from .sources.tencent import fetch_quotes
from .sources.tencent_kline import fetch_kline, fetch_minute
from .sources.eastmoney_fund import fetch_fund_nav, fetch_fund_history, search_fund
from .analysis import macd_by_code, scan_volume_low_price
from .sources.daxiao_package import fetch_daxiao_package, render_package


def _date_text(date: str) -> str:
    return f"{date[:4]}-{date[4:6]}-{date[6:8]}" if len(date) == 8 else date


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="market", description="Rdata 市场数据一键抓取 SDK")
    sub = parser.add_subparsers(dest="command")

    fetch_p = sub.add_parser("fetch", help="抓取市场数据并生成报告")
    fetch_p.add_argument("--all", action="store_true",
                         help="抓核心+增强数据(资金/估值/两融/情绪/回购/破净/新基金/IPO)；不加只抓核心")
    fetch_p.add_argument("--force", action="store_true", help="忽略当日缓存强制刷新")
    fetch_p.add_argument("--output", default=None, help="输出目录，默认使用 config.json")

    summary_p = sub.add_parser("summary", help="直接输出今日市场汇总")
    summary_p.add_argument("--force", action="store_true", help="忽略当日缓存强制刷新")
    summary_p.add_argument("--output", default=None, help="输出目录")

    # ---- 个股/ETF级查询(新增) ----
    quote_p = sub.add_parser("quote", help="实时行情(个股/ETF/港股/指数, 可多只)")
    quote_p.add_argument("codes", nargs="+", help="代码, 如 512480 006810 hkHSI")
    quote_p.add_argument("--json", action="store_true")

    kline_p = sub.add_parser("kline", help="K线 (day/week/month)")
    kline_p.add_argument("code")
    kline_p.add_argument("--period", default="day", choices=["day", "week", "month"])
    kline_p.add_argument("--n", type=int, default=260)
    kline_p.add_argument("--show", type=int, default=12)
    kline_p.add_argument("--json", action="store_true")

    minute_p = sub.add_parser("minute", help="分钟K线 (m5/m15/m30/m60)")
    minute_p.add_argument("code")
    minute_p.add_argument("--interval", default="m30", choices=["m5", "m15", "m30", "m60"])
    minute_p.add_argument("--n", type=int, default=40)
    minute_p.add_argument("--show", type=int, default=12)

    fund_p = sub.add_parser("fund", help="基金最新净值+今日估值")
    fund_p.add_argument("code")
    fund_p.add_argument("--json", action="store_true")

    fhis_p = sub.add_parser("fund-history", help="基金历史净值")
    fhis_p.add_argument("code")
    fhis_p.add_argument("--n", type=int, default=20)

    fsearch_p = sub.add_parser("fund-search", help="按关键词搜索基金")
    fsearch_p.add_argument("kw")
    fsearch_p.add_argument("--limit", type=int, default=8)

    macd_p = sub.add_parser("macd", help="MACD计算 (默认日线, 可week/month)")
    macd_p.add_argument("code")
    macd_p.add_argument("--period", default="day", choices=["day", "week", "month"])
    macd_p.add_argument("--n", type=int, default=120)

    scan_p = sub.add_parser("scan", help="地量地价扫描(全市场ETF)")
    scan_p.add_argument("--n", type=int, default=12)

    daxiao_p = sub.add_parser("daxiao", help="大霄策略定级数据包(美股/日韩/VIX/油价/金价/恒指/沪指)")
    daxiao_p.add_argument("--json", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

    args = build_parser().parse_args(argv)
    cfg = load_config()
    ensure_dirs(cfg)

    # ---- 个股/ETF级查询(新增, 不依赖config) ----
    if args.command == "quote":
        quotes = fetch_quotes(args.codes)
        if args.json:
            print(json.dumps(quotes, ensure_ascii=False, indent=1))
            return 0
        for code, q in quotes.items():
            chg = f"{q['change_pct']:+.2f}%" if q.get("change_pct") is not None else "?"
            vol = f"{q['volume'] / 1e4:.0f}万手" if q.get("volume") else ""
            print(f"{q['name']:<14}{code:<10}{q['price']:>10.3f}  {chg:>7}  {vol}")
        return 0
    if args.command == "kline":
        rows = fetch_kline(args.code, period=args.period, n=args.n)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False))
            return 0
        print(f"== {args.code} {args.period}K 共{len(rows)}根 ==")
        for r in rows[-args.show:]:
            print(f"  {r['date']}  C{r['close']}  H{r['high']}  L{r['low']}  V{r['volume'] / 1e4:.0f}万手")
        return 0
    if args.command == "minute":
        rows = fetch_minute(args.code, interval=args.interval, n=args.n)
        print(f"== {args.code} {args.interval} 最近{len(rows)}根 ==")
        for r in rows[-args.show:]:
            print(f"  {r['time']}  C{r['close']}  V{r['volume'] / 1e4:.1f}万手")
        return 0
    if args.command == "fund":
        nav = fetch_fund_nav(args.code)
        if args.json:
            print(json.dumps(nav, ensure_ascii=False, indent=1))
            return 0
        if "error" in nav:
            print(f"ERR: {nav['error']}"); return 1
        print(f"{nav['code']} {nav['name']} | 净值 {nav['nav']} ({nav['nav_date']}) "
              f"{float(nav['nav_chg_pct']):+.2f}% | 今日估 {nav['estimate']}%")
        return 0
    if args.command == "fund-history":
        rows = fetch_fund_history(args.code, n=args.n)
        print(f"== {args.code} 历史净值(最近{len(rows)}条) ==")
        for r in rows:
            chg = f"{r['chg_pct']:+.2f}%" if r["chg_pct"] is not None else ""
            print(f"  {r['date']}  {r['nav']:.4f}  {chg}")
        return 0
    if args.command == "fund-search":
        for it in search_fund(args.kw, limit=args.limit):
            print(f"{it['code']}  {it['name']}  |  {it['type']}")
        return 0
    if args.command == "macd":
        r = macd_by_code(args.code, period=args.period, n=args.n)
        print(f"== {r['code']} {r['period']}K MACD (截至{r['last_date']}) ==")
        print(f"DIF {r['dif']:+.4f} | DEA {r['dea']:+.4f} | HIST {r['hist']:+.4f}")
        print(f"状态: {r['cross']} | HIST {r['trend']} | {r['zone']}")
        return 0
    if args.command == "scan":
        rows = scan_volume_low_price(n=args.n)
        print("=== 地量地价扫描 (量分位低+跌幅深+波动收敛+近前低) ===")
        print(f"{'名称':<10}{'现价':>8}{'量分位':>8}{'距高点':>8}{'20日振幅':>10}{'近前低':>6}")
        for r in rows:
            print(f"{r['name']:<10}{r['price']:>8}{r['vol_pct']:>6.0f}%{r['dist_high']:>7.0f}%"
                  f"{r['vol20_amp']:>9.1f}%{'Y' if r['near_low'] else 'N':>6}")
        return 0
    if args.command == "daxiao":
        pkg = fetch_daxiao_package()
        if args.json:
            print(json.dumps(pkg, ensure_ascii=False, indent=1))
        else:
            print(render_package(pkg))
        return 0

    output_dir = Path(args.output) if args.output else Path(cfg.get("output_dir", "output"))
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.command == "fetch":
        # 只抓一次：早先这里调了两次 fetch_snapshot，JSON/Excel 来自第一次、文本摘来自第二次，
        # 源端一抖动两份产物就自相矛盾（2026-12-01 出现过 JSON 里恒指为空、文本里有值）。
        snapshot = fetch_snapshot(config=cfg, force_refresh=args.force, enhanced=args.all)
        from .summarizer import Summary
        summary = Summary(snapshot)
    else:
        # 默认/ summary
        summary = fetch_daily_summary(config=cfg, force_refresh=getattr(args, "force", False))
        snapshot = summary.snapshot

    date_text = _date_text(snapshot.date)
    text_path = output_dir / f"market_summary_{snapshot.date}.txt"
    json_path = output_dir / f"market_summary_{snapshot.date}.json"
    excel_path = output_dir / f"market_report_{snapshot.date}.xlsx"

    export_text(summary.to_text(), text_path)
    export_json(snapshot, json_path)
    export_excel(snapshot, excel_path)

    print(summary.to_text())
    print(f"\n📁 报告已保存：{output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

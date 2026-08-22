from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .collector import fetch_daily_summary, fetch_snapshot
from .config import load_config, ensure_dirs
from .report import export_excel, export_json, export_text


def _date_text(date: str) -> str:
    return f"{date[:4]}-{date[4:6]}-{date[6:8]}" if len(date) == 8 else date


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="market", description="Rdata 市场数据一键抓取 SDK")
    sub = parser.add_subparsers(dest="command")

    fetch_p = sub.add_parser("fetch", help="抓取市场数据并生成报告")
    fetch_p.add_argument("--all", action="store_true", help="抓取核心+增强数据")
    fetch_p.add_argument("--force", action="store_true", help="忽略当日缓存强制刷新")
    fetch_p.add_argument("--output", default=None, help="输出目录，默认使用 config.json")

    summary_p = sub.add_parser("summary", help="直接输出今日市场汇总")
    summary_p.add_argument("--force", action="store_true", help="忽略当日缓存强制刷新")
    summary_p.add_argument("--output", default=None, help="输出目录")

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

    output_dir = Path(args.output) if args.output else Path(cfg.get("output_dir", "output"))
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.command == "fetch":
        snapshot = fetch_snapshot(config=cfg, force_refresh=args.force)
        summary = fetch_daily_summary(config=cfg, force_refresh=args.force)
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

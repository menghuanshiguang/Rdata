from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font

from .models import MarketSnapshot


def export_json(snapshot: MarketSnapshot, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def export_text(text: str, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def export_excel(snapshot: MarketSnapshot, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "市场数据"
    headers = ["指标", "值", "单位", "涨跌幅%", "数据质量", "数据源", "时间", "备注"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    for key, ind in snapshot.indicators.items():
        ws.append([
            ind.name,
            ind.value,
            ind.unit,
            ind.change_pct,
            ind.quality,
            "+".join(ind.sources),
            ind.timestamp,
            "；".join(ind.warnings),
        ])

    # 数据源状态
    ws2 = wb.create_sheet("数据源状态")
    ws2.append(["数据源", "状态", "错误"])
    for name, st in snapshot.source_status.items():
        ws2.append([name, "成功" if st.get("ok") else "失败", st.get("error", "")])

    summary = wb.create_sheet("汇总")
    summary.append(["日期", snapshot.date])
    summary.append(["生成时间", snapshot.generated_at])
    summary.append(["耗时(秒)", snapshot.performance.get("elapsed_seconds")])
    summary.append(["数据源成功数", snapshot.performance.get("ok_count")])
    summary.append(["数据源失败数", snapshot.performance.get("fail_count")])
    for err in snapshot.errors[:20]:
        summary.append(["错误", err])

    wb.save(p)

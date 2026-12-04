#!/usr/bin/env python3
"""Generate 4-Sheet Supply-Chain Channel Network & Partner Workbook (.xlsx)."""
from __future__ import annotations

import math
import pathlib
import unicodedata
from typing import Any, Mapping, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from channel_network_model import build_channel_network_model


_NAVY_FILL = PatternFill("solid", fgColor="FF0B3768")
_WHITE_FILL = PatternFill("solid", fgColor="FFFFFFFF")
_ZEBRA_FILL = PatternFill("solid", fgColor="FFF8FBFF")

_HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_MUTED_FONT = Font(name="PingFang SC", size=9, color="FF64748B")

_THIN = Side(style="thin", color="FFCBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _vw(text: str) -> float:
    return sum(2.05 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.0 for ch in text)


def _lines(text: str, width: float) -> int:
    if not text:
        return 1
    usable = max(8.0, width - 2.5)
    return max(1, sum(max(1, math.ceil((_vw(ln) * 1.08) / usable)) for ln in str(text).split("\n")))


def _banner(ws, max_col: int, title: str, subtitle: str) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(1, 1, title).font = _TITLE_FONT
    ws.cell(2, 1, subtitle).font = _MUTED_FONT
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 24
    return 4


def _table(ws, start_row: int, headers: Sequence[str], rows: Sequence[Sequence[Any]], widths: Sequence[float], *, wrap_cols: set[int] | None = None, center_cols: set[int] | None = None) -> int:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w
        c = ws.cell(start_row, idx, h)
        c.fill = _NAVY_FILL
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER
    if not rows:
        ws.merge_cells(start_row=start_row + 1, start_column=1, end_row=start_row + 1, end_column=len(headers))
        c = ws.cell(start_row + 1, 1, "当前未返回明细记录（不推定合作关系不存在）。")
        c.fill = _ZEBRA_FILL
        c.font = _MUTED_FONT
        for idx in range(1, len(headers) + 1):
            ws.cell(start_row + 1, idx).border = _BORDER
        ws.row_dimensions[start_row + 1].height = 24
        return start_row + 3
    cur = start_row + 1
    for r_i, row in enumerate(rows):
        zebra = r_i % 2 == 1
        max_ln = 1
        for c_i, val in enumerate(row, start=1):
            cell = ws.cell(cur, c_i, val if val not in (None, "") else "-")
            cell.fill = _ZEBRA_FILL if zebra else _WHITE_FILL
            cell.font = _BOLD_FONT if c_i == 1 else _BODY_FONT
            horiz = "center" if c_i in center_cols else ("right" if isinstance(val, (int, float)) else "left")
            cell.alignment = Alignment(horizontal=horiz, vertical="top" if c_i in wrap_cols else "center", wrap_text=(c_i in wrap_cols))
            cell.border = _BORDER
            if c_i in wrap_cols:
                max_ln = max(max_ln, _lines(str(cell.value), widths[c_i - 1]))
        ws.row_dimensions[cur].height = max(22, min(110, max_ln * 15 + 8))
        cur += 1
    return cur + 1


def build_channel_workbook(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    """Write Supply-Chain Channel Network, L3 Dual-Role Forensics & Optional L4 Counterparty Workbook (.xlsx)."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    ds_enabled = ds.get("enabled_modules") or {}
    forensics = core.get("channel_forensics") if isinstance(core.get("channel_forensics"), Mapping) else {}
    hygiene = ds.get("data_hygiene") if isinstance(ds.get("data_hygiene"), Mapping) else {}

    extended_enabled = bool(
        forensics.get("extended_enabled")
        if "extended_enabled" in forensics
        else ds_enabled.get("extended_enabled", True)
    )
    deep_probe_enabled = bool(
        forensics.get("deep_probe_enabled")
        if "deep_probe_enabled" in forensics
        else ds_enabled.get("deep_probe_enabled", bool(forensics.get("counterparty_probes")))
    )

    model = core.get("channel_network") or build_channel_network_model(
        payload, dry_run=bool(ds.get("dry_run"))
    )
    fkpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}
    wb = openpyxl.Workbook()

    ws1 = wb.active
    ws1.title = "渠道同行位置总览"
    subtitle = model["methodology_note"]
    if hygiene.get("summary_text"):
        subtitle += f" ｜ 首步质检：{hygiene['summary_text']}"
    r = _banner(ws1, 3, f"{model['subject_name']} · 渠道规模与同行参考位置", subtitle)
    kv_rows = [[k, v, "保留上游序位口径，不推导高低优劣"] for k, v in (model.get("analysis_kv") or {}).items()]
    if extended_enabled and forensics:
        kv_rows.append([
            "L3 客商同体/循环贸易预警",
            f"命中 {fkpis.get('dual_role_count', 0)} 家（客户 {fkpis.get('customer_count', 0)} / 供应商 {fkpis.get('supplier_count', 0)}）",
            "同时出现在上下游名录的客商须核验贸易实质",
        ])
        kv_rows.append([
            "L3 高频复购/重复往来客商",
            f"{fkpis.get('repeat_partner_count', 0)} 家",
            "基于清洗后客商明细频次统计",
        ])
    if deep_probe_enabled and forensics:
        kv_rows.append([
            "L4 客商隐性关联与风控传导",
            f"穿透 {fkpis.get('probed_counterparties', 0)} 家（隐性关联 {fkpis.get('related_party_hits', 0)} / 风险传导 {fkpis.get('risk_contagion_hits', 0)}）",
            "跨工商四层图谱、主要人员与企业风险 MCP 穿透结果",
        ])
    r = _table(ws1, r, ["渠道分析指标", "上游返回值 / 取证摘要", "口径注释"], kv_rows, [28, 42, 42], wrap_cols={2, 3})

    # L3 Dual-Role Round-Tripping & Repeat Cooperation subtables in Sheet 1 when extended_enabled
    if extended_enabled and forensics:
        dual_alerts = list(forensics.get("dual_role_alerts") or [])
        if dual_alerts:
            ws1.cell(r, 1, "L3 客商同体循环贸易预警（同时为客户且为供应商）").font = _BOLD_FONT
            r += 1
            da_rows = [[x["partner"], f"{x['customer_detail']} / {x['supplier_detail']}", f"[{x['alert_level']}] {x['note']}"] for x in dual_alerts]
            r = _table(ws1, r, ["双角色主体", "上下游交叉明细", "预警与核查建议"], da_rows, [32, 42, 44], wrap_cols={1, 2, 3})
        rep_rows = list(forensics.get("repeat_partners") or [])
        if rep_rows:
            ws1.cell(r, 1, "L3 高频重复往来客商清单").font = _BOLD_FONT
            r += 1
            _table(ws1, r, ["客商名称", "角色与频次", "说明"], [[x["partner"], f"{x['side']}（{x['occurrences']}次）", x["note"]] for x in rep_rows], [34, 24, 48], wrap_cols={1, 3})
    ws1.freeze_panes = "A5"

    # Extended Customer & Supplier Sheets STRICTLY omitted when extended_enabled=False (--basic-only)
    if extended_enabled:
        def _prune_cs(headers, rows, widths, wraps, centers):
            if len(rows) < 3 or len(headers) <= 3:
                return headers, rows, widths, wraps, centers
            keep = [0]
            for i in range(1, len(headers)):
                emp = sum(1 for r in rows if i >= len(r) or str(r[i] if r[i] is not None else "").strip() in ("", "-", "—", "暂无", "None"))
                if emp / len(rows) < 0.60:
                    keep.append(i)
            if len(keep) < 3 or len(keep) == len(headers):
                return headers, rows, widths, wraps, centers
            m = {o + 1: n + 1 for n, o in enumerate(keep)}
            return [headers[i] for i in keep], [[r[i] for i in keep] for r in rows], [widths[i] for i in keep], {m[c] for c in wraps if c in m}, {m[c] for c in centers if c in m}

        ws2 = wb.create_sheet("下游客户生态名录")
        r = _banner(ws2, 5, f"{model['subject_name']} · 企业下游关联客户明细", "来自下游客户接口与经营图谱（已兼容 customName 字段并执行首步去重）。")
        c_rows = [[x.get("name"), x.get("relation"), x.get("amount_or_share"), x.get("date"), x.get("products")] for x in (model.get("customers") or [])]
        ch, cr, cw, cwrap, cctr = _prune_cs(["客户企业名称", "关系类型", "规模/频次线索", "最近合作/日期", "关联产品/标的"], c_rows, [34, 18, 22, 16, 36], {1, 5}, {2, 4})
        _table(ws2, r, ch, cr, cw, wrap_cols=cwrap, center_cols=cctr)
        ws2.freeze_panes = "A5"

        ws3 = wb.create_sheet("上游供应商生态名录")
        r = _banner(ws3, 5, f"{model['subject_name']} · 企业上游关联供应商明细", "来自上游供应商接口与经营图谱（已执行首步去重与纯数字噪声过滤）。")
        s_rows = [[x.get("name"), x.get("relation"), x.get("amount_or_share"), x.get("date"), x.get("products")] for x in (model.get("suppliers") or [])]
        sh, sr, sw, swrap, sctr = _prune_cs(["供应商企业名称", "关系类型", "规模/频次线索", "最近合作/日期", "供应产品/标的"], s_rows, [34, 18, 22, 16, 36], {1, 5}, {2, 4})
        _table(ws3, r, sh, sr, sw, wrap_cols=swrap, center_cols=sctr)
        ws3.freeze_panes = "A5"

    ws4 = wb.create_sheet("渠道搜索候选池")
    r = _banner(ws4, 5, f"{model['subject_name']} · 渠道/供应商关键词候选池", "注：仅关键词搜索候选，未与目标主体进行股权或合同归属校验。")
    sr_rows = [
        [x.get("渠道/供应商名称") or x.get("企业名称"), x.get("名称含关键词"), x.get("主营产品") or x.get("主营产品原文"), x.get("成立时间"), x.get("注册资本")]
        for x in (model.get("search_rows") or [])
    ]
    _table(ws4, r, ["候选企业名称", "名称命中", "主营产品(标签摘要)", "成立时间", "注册资本"], sr_rows, [34, 14, 42, 16, 20], wrap_cols={1, 3}, center_cols={2, 4})
    ws4.freeze_panes = "A5"

    # L4 Sheet STRICTLY omitted when deep_probe_enabled=False (--no-deep-probe)
    if deep_probe_enabled and forensics:
        ws5 = wb.create_sheet("客商关联交易与风险穿透(L4)")
        r = _banner(
            ws5, 7,
            f"{model['subject_name']} · 核心客商隐性关联交易与司法风险传导穿透（L4）",
            "跨工商四层股权图谱/主要人员与企业风险评分/诉讼画像 MCP 穿透，用于排查隐性关联方与回款/断供风险。",
        )
        cp_probes = list(forensics.get("counterparty_probes") or [])
        if cp_probes:
            cp_rows = [
                [
                    x.get("name"), x.get("role"), x.get("legal_rep"),
                    x.get("related_party_clues"),
                    f"{x.get('risk_score', '-')} / {x.get('risk_level', '-')}",
                    x.get("risk_flags"), x.get("severity"),
                ]
                for x in cp_probes
            ]
            _table(
                ws5, r,
                ["客商主体名称", "上下游角色", "法定代表人", "隐性关联排查线索", "风险评分/等级", "司法风险标签", "关注等级"],
                cp_rows,
                [30, 18, 14, 34, 18, 26, 12],
                wrap_cols={1, 4, 6},
                center_cols={2, 3, 5, 7},
            )
        else:
            ws5.cell(r, 1, f"已执行 L4 跨 MCP 客商穿透（探测 {fkpis.get('probed_counterparties', 0)} 家主体），暂未检出隐性股权/高管关联或司法风险传导线索。").font = _MUTED_FONT
        ws5.freeze_panes = "A5"

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return out

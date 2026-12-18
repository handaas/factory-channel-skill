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
        c = ws.cell(start_row + 1, 1, "本次查询没有可列示的公开明细。")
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
    ws1.title = "渠道规模及同行参考"
    subtitle = model["methodology_note"]
    if hygiene.get("summary_text"):
        subtitle += f" ｜ 数据整理：{hygiene['summary_text']}"
    r = _banner(ws1, 3, f"{model['subject_name']} · 渠道规模与同行参考位置", subtitle)
    kv_rows = [[k, v, "按来源公布的顺序列示"] for k, v in (model.get("analysis_kv") or {}).items()]
    if extended_enabled and forensics:
        kv_rows.append([
            "同时列为客户和供应商的企业",
            f"共 {fkpis.get('dual_role_count', 0)} 家（客户 {fkpis.get('customer_count', 0)} / 供应商 {fkpis.get('supplier_count', 0)}）",
            "同时列名的企业可通过合同和交易凭证核实合作内容",
        ])
        kv_rows.append([
            "有多次往来记录的客商",
            f"{fkpis.get('repeat_partner_count', 0)} 家",
            "按去重后的合作记录次数统计",
        ])
    if deep_probe_enabled and forensics:
        kv_rows.append([
            "客商关联及司法记录",
            f"核查 {fkpis.get('probed_counterparties', 0)} 家（隐性关联 {fkpis.get('related_party_hits', 0)} / 当前风险 {fkpis.get('risk_contagion_hits', 0)} / 仅历史记录 {fkpis.get('historical_only_hits', 0)}）",
            "核对四级股权、主要人员和公开司法记录",
        ])
    risk_dual = payload.get("risk_dual_track")
    if isinstance(risk_dual, Mapping) and (risk_dual.get("current_items") or risk_dual.get("historical_items")):
        cur_txt = "；".join(str(x.get("label") or "") for x in (risk_dual.get("current_items") or [])[:4]) or "本次查询未见近12个月新增记录"
        hist_txt = "；".join(str(x.get("label") or "") for x in (risk_dual.get("historical_items") or [])[:4]) or "本次查询未见12个月前的记录"
        kv_rows.append([
            "目标企业司法记录",
            f"{risk_dual.get('verdict', '-')}（日期分界 {risk_dual.get('cutoff_date', '-')}）",
            f"当前：{cur_txt} ｜ 历史：{hist_txt}",
        ])
    r = _table(ws1, r, ["渠道分析指标", "查得结果", "口径注释"], kv_rows, [28, 42, 42], wrap_cols={2, 3})

    # L3 Dual-Role Round-Tripping & Repeat Cooperation subtables in Sheet 1 when extended_enabled
    if extended_enabled and forensics:
        dual_alerts = list(forensics.get("dual_role_alerts") or [])
        if dual_alerts:
            ws1.cell(r, 1, "同时列为客户和供应商的企业").font = _BOLD_FONT
            r += 1
            da_rows = [[x["partner"], f"{x['customer_detail']} / {x['supplier_detail']}", f"[{x['alert_level']}] {x['note']}"] for x in dual_alerts]
            r = _table(ws1, r, ["企业名称", "客户和供应商记录", "核查说明"], da_rows, [32, 42, 44], wrap_cols={1, 2, 3})
        rep_rows = list(forensics.get("repeat_partners") or [])
        if rep_rows:
            ws1.cell(r, 1, "多次往来客商").font = _BOLD_FONT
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

        ws2 = wb.create_sheet("下游客户名录")
        r = _banner(ws2, 5, f"{model['subject_name']} · 企业下游关联客户明细", "根据公开客户名录和经营关系记录整理，重复企业只列一次。")
        c_rows = [[x.get("name"), x.get("relation"), x.get("amount_or_share"), x.get("date"), x.get("products")] for x in (model.get("customers") or [])]
        ch, cr, cw, cwrap, cctr = _prune_cs(["客户企业名称", "关系类型", "规模/频次线索", "最近合作/日期", "关联产品/标的"], c_rows, [34, 18, 22, 16, 36], {1, 5}, {2, 4})
        _table(ws2, r, ch, cr, cw, wrap_cols=cwrap, center_cols=cctr)
        ws2.freeze_panes = "A5"

        ws3 = wb.create_sheet("上游供应商名录")
        r = _banner(ws3, 5, f"{model['subject_name']} · 企业上游关联供应商明细", "根据公开供应商名录和经营关系记录整理，重复企业只列一次。")
        s_rows = [[x.get("name"), x.get("relation"), x.get("amount_or_share"), x.get("date"), x.get("products")] for x in (model.get("suppliers") or [])]
        sh, sr, sw, swrap, sctr = _prune_cs(["供应商企业名称", "关系类型", "规模/频次线索", "最近合作/日期", "供应产品/标的"], s_rows, [34, 18, 22, 16, 36], {1, 5}, {2, 4})
        _table(ws3, r, sh, sr, sw, wrap_cols=swrap, center_cols=sctr)
        ws3.freeze_panes = "A5"

    sr_rows = [
        [x.get("渠道/供应商名称") or x.get("企业名称"), x.get("名称含关键词"), x.get("主营产品") or x.get("主营产品原文"), x.get("成立时间"), x.get("注册资本")]
        for x in (model.get("search_rows") or [])
    ]
    if sr_rows:
        ws4 = wb.create_sheet("候选渠道企业")
        r = _banner(ws4, 5, f"{model['subject_name']} · 按关键词查得的渠道商和供应商", "名单按关键词检索。合作或股权关系需核对合同和工商记录。")
        _table(ws4, r, ["候选企业名称", "名称含检索词", "公开主营产品", "成立时间", "注册资本"], sr_rows, [34, 14, 42, 16, 20], wrap_cols={1, 3}, center_cols={2, 4})
        ws4.freeze_panes = "A5"

    # Counterparty Risk Sheet STRICTLY omitted when deep_probe_enabled=False (--no-deep-probe)
    if deep_probe_enabled and forensics:
        ws5 = wb.create_sheet("客商关联关系与风险核查")
        r = _banner(
            ws5, 7,
            f"{model['subject_name']} · 主要客商关联及司法记录",
            "查阅四级股权、主要人员和公开司法记录，供核查客商关系与履约情况参考。",
        )
        cp_probes = list(forensics.get("counterparty_probes") or [])
        if cp_probes:
            cp_rows = [
                [
                    x.get("name"), x.get("role"), x.get("legal_rep"),
                    x.get("related_party_clues"),
                    x.get("current_risk_flags") or x.get("risk_flags") or "-",
                    x.get("historical_risk_flags") or "本次查询未见历史记录",
                    x.get("severity"),
                ]
                for x in cp_probes
            ]
            _table(
                ws5, r,
                ["客商主体名称", "上下游角色", "法定代表人", "隐性关联排查线索", "当前存续/近12月风险", "历史记录（12个月前）", "关注等级"],
                cp_rows,
                [30, 18, 14, 34, 28, 24, 14],
                wrap_cols={1, 4, 5, 6},
                center_cols={2, 3, 7},
            )
        else:
            ws5.cell(r, 1, f"已执行客商关联关系与风险核查（核查 {fkpis.get('probed_counterparties', 0)} 家主体），本次查询未见股权或高管关联或相关司法记录。").font = _MUTED_FONT
        ws5.freeze_panes = "A5"

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return out

#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into mode-specific final deliverables.

Final V3 deliverable matrix for `factory-channel-skill` (per 最终确认交付物规范_v3):
  - `enterprise`   : Interactive HTML Board + Institutional Word (.docx) + data.json (NO .xlsx/.md/.pdf)
  - `compare`      : Interactive HTML Board + Institutional Word (.docx) + data.json (NO .xlsx/.md/.pdf)
  - `supply_audit` : Institutional Word (.docx) + Multi-sheet Excel (.xlsx) + data.json (NO .html/.md/.pdf)
  - `search`       : Institutional Word (.docx) + Multi-sheet Excel (.xlsx) + data.json (NO .html/.md/.pdf)

For modes where HTML is retired (`supply_audit`, `search`), ECharts SVGs are rendered strictly
in memory to supply 2x Retina PNG figures for Word so ZERO `.html` files ever land on disk.
`--pdf` is retained as a harmless CLI compatibility no-op.
Automatically executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional

from channel_network_model import build_channel_network_model
from channel_scenarios import get_scenario_meta, refresh_compare_reporting, resolve_scenario_mode
from common import REPORT_TYPE, json_dumps, print_json
from deliver_channel_graph import render_channel_graph_html
from deliver_channel_scenarios import (
    build_channel_docx,
    build_search_workbook,
    build_supply_audit_workbook,
    render_compare_cockpit_html,
    render_search_cockpit_html,
    render_supply_audit_cockpit_html,
)
from v2_visual_kit import (
    enhance_flagship_html,
    sanitize_scope_copy,
)
from verify_gate import verify_directory

MODE_DELIVERABLES: Dict[str, Dict[str, bool]] = {
    "enterprise": {"html": True, "docx": True, "xlsx": False},
    "compare": {"html": True, "docx": True, "xlsx": False},
    "supply_audit": {"html": False, "docx": True, "xlsx": True},
    "search": {"html": False, "docx": True, "xlsx": True},
}


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _purge_retired_files(
    out_dir: pathlib.Path,
    *,
    allow_html: bool,
    allow_xlsx: bool,
    clear_active: bool = False,
) -> None:
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()
    globs: List[str] = ["*.md", "*.pdf", "*.pptx"]
    if not allow_html or clear_active:
        globs.extend(["*.html", "*.htm"])
    if not allow_xlsx or clear_active:
        globs.append("*.xlsx")
    if clear_active:
        globs.append("*.docx")
    for pat in globs:
        for stale in out_dir.glob(pat):
            if stale.is_file() and not stale.name.startswith("~$"):
                stale.unlink()


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


_LEGACY_REPORT_COPY = (
    ("行业同赛道企业总量", "同行业企业数量"),
    ('当前(近12月/存续) vs 历史(12月前)双轨司法风险', '当前及近12个月的司法记录和历史记录'),
    ('广泛长尾触达客户池，可结合招采周期追踪二次复购转化', '样本中仅见一次合作，可继续核对后续是否有新记录'),
    ('当前(近12月)/历史(12月前)双轨司法风险', '近期与历史司法记录'),
    ('区域交锋、合作粘性与双轨风险可视化对比', '地区分布、重复合作与司法记录对比'),
    ('核心上下游客商关联穿透与双轨风控核查', '主要客户和供应商的关联及司法记录'),
    ('辅助研判供应链依赖与单一客商波动风险', '用于查看合作在主要客商中的集中程度'),
    ('核心上下游客商与关联风控核查明细', '主要客户、供应商及关联核查'),
    ('触达前复核交易对手的实际角色', '接洽前核对交易对手的实际角色'),
    ('当前/历史双轨司法风险核查', '近期及历史司法记录核查'),
    ('当前/历史双轨司法风险传导', '近期及历史司法记录'),
    ('当前风险 · 历史风险双轨', '当前与历史记录'),
    ('供应链深度审计与客商风控', '供应链及主要客商核查'),
    ('当前/历史双轨司法风险', '近期及历史司法记录'),
    ('核心客商关联与双轨风控', '主要客商关联及司法记录'),
    ('供应链深度审计核心研判', '供应链核查主要发现'),
    ('双轨司法风险横向对比', '近期及历史司法记录对比'),
    ('供应链深度审计与风控', '供应链及交易风险核查'),
    ('渠道寻源核心决策研判', '渠道寻源主要发现'),
    ('辅助断供与回款风控', '供核查履约和回款情况参考'),
    ('区域产业集聚研判', '地区分布说明'),
    ('双轨风险横向体检', '近期及历史司法记录对比'),
    ('双轨司法风险核查', '近期及历史司法记录核查'),
    ('双轨司法风险尽调', '近期及历史司法记录核查'),
    ('双轨司法风险研判', '司法记录摘要'),
    ('风险双轨综合研判', '近期及历史风险摘要'),
    ('双轨风险时效原则', '风险记录的时间范围'),
    ('主体双轨风险画像', '目标企业司法记录'),
    ('风险时效分层研判', '近期与历史风险记录'),
    ('客商双轨风控穿透', '客商关联及司法记录核查'),
    ('核心决策研判摘要', '主要发现'),
    ('全国省份触达', '下游客户覆盖地区'),
    ('双轨风险底座', '企业司法记录'),
    ('自身双轨风险', '目标企业司法记录'),
    ('双轨风险对照', '近期与历史风险记录对照'),
    ('双轨风险排查', '近期及历史司法记录核查'),
    ('双轨风险清单', '近期及历史司法记录'),
    ('自身时效研判', '目标企业司法记录'),
    ('客商风控核查', '客商司法记录'),
    ('账期风控复核', '账期及履约条件复核'),
    ('核心研判标题', '核查事项'),
    ('详细研判结论', '核查结果'),
    ('综合信用研判', '司法记录核查结果'),
    ('当前风险研判', '当前风险核查结果'),
    ('核心决策研判', '主要发现'),
    ('双轨风险', '近期及历史风险'),
    ('时效研判', '司法记录摘要'),
    ('综合研判', '核查结果'),
    ('核心研判', '主要发现'),
    ('研判说明', '核查说明'),
    ('高风险关注（存在当前存续或近12月实质红线风险）', '已查得当前或近12个月的高风险记录'),
    ('（高危红线）', ''),
    ('推算综合评分 ≥78 分且无当前高危红线', '初筛得分至少78分，未查得当前高风险记录或经营异常'),
    ('须触发强风控拦截或足额担保前置审查', '建议暂缓授信或在授信前核实担保安排'),
    ('当前及历史均未见涉诉红线', '在已查当前及历史记录中未发现高风险司法事项'),
    ('拦截当前红线/涉诉风险', '查得当前或近12个月司法记录'),
    ('当前风险拦截', '当前或近12个月有司法记录'),
    ('历史清洁保留', '仅有历史记录'),
    ('当前红线风险', '当前高风险司法记录'),
    ('命中当前高危红线风险', '查得当前高风险司法记录'),
    ('高危红线 ', '高风险记录 '),
    ('（红线 ', '（其中有高风险记录 '),
    ('双轨风险排雷', '近期及历史记录'),
    ('核心客商穿透排雷', '主要客户和供应商核查'),
    ('风险缓行', '暂缓接洽'),
    ('低风险清洁', '未发现近期或当前风险记录'),
    ('当前清洁(仅存12月前历史记录)', '仅查得12个月前的记录'),
    ('当前与历史均清洁', '在已查范围内未发现司法记录'),
    ('全维度清洁', '在已查范围内未发现司法记录'),
    ('当前清洁（含仅存历史', '未查得当前或近期记录（含仅查得历史记录'),
    ('（避免误杀优质老经销商）', ''),
    ('风险时效分层：严格区分当前存续/近12个月新增风险与12个月前历史记录，避免仅因历史陈案误杀经营稳健的老牌经销商。', '按时间和有效状态区分当前、近12个月及历史司法记录。'),
)


def _scrub_user_copy(obj: Any, *, key: str = "") -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "scenario_mode", "keywordType",
        "schema_version", "tier", "report_type", "domain", "kind", "path", "url",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, str):
        # Captions and report text are updated without rewriting company names or raw records.
        if key not in ("name", "enterprise", "matchKeyword", "match_raw", "buyer", "short_name", "entity_a", "entity_b", "path"):
            for old, new in _LEGACY_REPORT_COPY:
                obj = obj.replace(old, new)
        return sanitize_scope_copy(obj)
    if isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_user_copy(v, key=str(k)) for k, v in obj.items()}
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    out["schema_version"] = "v3"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    _ = emit_pdf  # Retained as harmless CLI compatibility no-op under V3 spec.
    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="factory-channel-skill", domain_label="经销渠道与上下游供应链")
    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    bundle = _clean_v2_bundle(payload)
    if not bundle.get("report_type") and not bundle.get("domain"):
        bundle["report_type"] = REPORT_TYPE
    scen_mode = resolve_scenario_mode(bundle)
    if scen_mode == "compare":
        refresh_compare_reporting(bundle)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, ai_insights)

    from report_evidence import enrich_report
    enrich_report(bundle, "factory-channel")

    meta = get_scenario_meta(scen_mode)
    matrix = MODE_DELIVERABLES.get(scen_mode, MODE_DELIVERABLES["enterprise"])
    allow_html = bool(matrix["html"])
    allow_xlsx = bool(matrix["xlsx"])

    bundle.setdefault("data_source", {})["scenario_mode"] = scen_mode
    bundle.setdefault("core_analysis", {})["scenario_mode"] = scen_mode

    # Purge retired & stale files before compilation
    _purge_retired_files(out_dir, allow_html=allow_html, allow_xlsx=allow_xlsx, clear_active=True)

    if bundle.get("data_insights_source") != "ai_override" or not bundle.get("data_insights"):
        from data_insights_engine import build_data_insights as _build_di
        bundle["data_insights"] = _build_di(bundle)

    subj = bundle.get("subject") or {}
    safe_name = _safe_filename(
        str(subj.get("enterprise") or subj.get("keywords") or subj.get("matchKeyword") or subj.get("match_raw") or "企业分析")
    )

    deliverables: List[Dict[str, str]] = []
    docx_path = out_dir / f"{meta['docx_prefix']}_{safe_name}.docx"

    if scen_mode in ("search", "supply_audit"):
        # Word + Excel + data.json ONLY; render HTML strictly in memory for 2x Retina chart PNGs
        xlsx_path = out_dir / f"{meta['xlsx_prefix']}_{safe_name}.xlsx"
        if scen_mode == "search":
            in_memory_html = render_search_cockpit_html(bundle)
            build_search_workbook(bundle, xlsx_path)
        else:
            in_memory_html = render_supply_audit_cockpit_html(bundle)
            build_supply_audit_workbook(bundle, xlsx_path)

        build_channel_docx(bundle, docx_path, cockpit_html=in_memory_html)
        deliverables = [
            {"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)},
            {"kind": "xlsx", "title": f"{meta['xlsx_prefix']}（Excel台账）", "path": str(xlsx_path)},
        ]
    elif scen_mode == "compare":
        # HTML看板 + Word + data.json ONLY (NO Excel/MD/PDF)
        html_path = out_dir / f"{meta['html_prefix']}_{safe_name}.html"
        main_html_text = render_compare_cockpit_html(bundle)
        from report_layout_flow import apply_institutional_html_flow as _apply_html_flow
        main_html_text = _apply_html_flow(main_html_text, bundle)
        html_path.write_text(main_html_text, encoding="utf-8")
        build_channel_docx(bundle, docx_path, cockpit_html=main_html_text)
        deliverables = [
            {"kind": "cockpit_html", "title": f"{meta['html_prefix']}（HTML看板）", "path": str(html_path)},
            {"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)},
        ]
    else:
        # enterprise: HTML看板 + Word + data.json ONLY (NO Excel/MD/PDF)
        core = bundle.setdefault("core_analysis", {})
        if "channel_network" not in core:
            core["channel_network"] = build_channel_network_model(
                bundle, dry_run=bool((bundle.get("data_source") or {}).get("dry_run"))
            )
        html_path = out_dir / f"{meta['html_prefix']}_{safe_name}.html"
        raw_html = render_channel_graph_html(bundle)
        main_html_text = enhance_flagship_html(raw_html, bundle)
        html_path.write_text(main_html_text, encoding="utf-8")
        build_channel_docx(bundle, docx_path, cockpit_html=main_html_text)
        deliverables = [
            {"kind": "graph_html", "title": f"{meta['html_prefix']}（HTML看板）", "path": str(html_path)},
            {"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)},
        ]

    # Apply institutional Word reading flow (colored one-sentence 「数据洞察」 + bottom appendices ONLY)
    from report_layout_flow import apply_institutional_docx_flow as _apply_docx_flow
    for _dx_p in sorted(p for p in out_dir.glob("*.docx") if p.is_file() and not p.name.startswith("~$")):
        _apply_docx_flow(_dx_p, bundle)

    data_path = out_dir / "data.json"
    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})
    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    # Final safeguard: purge any retired artifacts
    _purge_retired_files(out_dir, allow_html=allow_html, allow_xlsx=allow_xlsx, clear_active=False)

    from html_report_style import apply_html_style
    apply_html_style(deliverables, bundle)

    from workbook_style import style_deliverables
    style_deliverables(deliverables, bundle)

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "scenario_mode": scen_mode,
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into mode-specific final deliverables."
    )
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()

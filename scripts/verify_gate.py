#!/usr/bin/env python3
"""V3 Step 3 — Mode-Aware Deliverable Quality Gate for `factory-channel-skill`.

Enforces exact mode-specific deliverable presence AND absence of retired formats:
  - `enterprise` / `compare`      : HTML看板 + Word (.docx) + data.json  (FORBIDS .xlsx/.md/.pdf/.pptx)
  - `supply_audit` / `search`     : Word (.docx) + Excel (.xlsx) + data.json (FORBIDS .html/.md/.pdf/.pptx)
"""
from __future__ import annotations

import argparse
from html import unescape
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List

from report_layout_flow import has_ordered_insight_copy

_VISIBLE_MCP_RE = re.compile(r"(?:\bMCP\b|[a-z]+(?:-[a-z]+)*-mcp-server)", re.I)


def _find_visible_mcp_leaks(text: str) -> List[str]:
    if not text or "mcp" not in text.lower():
        return []
    hits: List[str] = []
    for m in _VISIBLE_MCP_RE.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


_VISIBLE_SKILL_META_RE = re.compile(
    r"(?:智能模式识别|当前自动启用|自动路由依据|识别依据：自动识别"
    r"|\b[a-z]+(?:-[a-z]+)+-skill\b|本\s*Skill|专项\s*Skill"
    r"|--max-pages|--deep-probe|--sweep-top|china-geo\.json|无外链\s*CDN|回归审查工具)",
    re.I,
)


def _find_visible_skill_meta_leaks(text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in _VISIBLE_SKILL_META_RE.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _strip_html_for_text(html_txt: str) -> str:
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", " ", html_txt, flags=re.S | re.I)
    cleaned = re.sub(r"<style\b[^>]*>.*?</style>", " ", cleaned, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", cleaned)


FORBIDDEN_PHRASES = (
    "数据问题发现以及处理方式",
    "数据清洗与问题处理",
    "MCP 回数质检与清洗",
    "回数质检与清洗",
    "MCP回数质检与清洗",
    "不能据此推断总体",
    "明细含未完整采集的来源",
    "数据草稿（待AI语义审校）",
    "严禁将样本金额",
    "V2 旗舰",
    "旗舰出版级",
    "出版级",
    "作战驾驶舱",
    "按需模块直隐",
    "未选即直隐",
    "零空壳",
    "严禁甩锅",
    "草稿黄条",
    "宿主 AI",
    "跨源核验",
    "跨源穿透",
    "上游开放标记",
    "-公开数据源",
    "AI 潜在机会",
    "AI 机会排雷",
    "多因子智能研判",
    "客户心智占位",
    "商业落地抓手",
)

_VISIBLE_TIER_LEAK_RE = re.compile(
    r"(?:(?:穿透|核验|核查|投资|股东|关联|风控|传导|取证)\s*[（(]L[1-4][)）]|(?<![A-Za-z0-9/-])L[34](?![店层楼号铺室区座馆期门])(?=[\u4e00-\u9fff]{2}))"
)

_RAW_MD_BOLD_RE = re.compile(r"\*\*[^*\n]{1,60}\*\*")

MODE_EXPECTED_FORMATS: Dict[str, Dict[str, bool]] = {
    "enterprise": {"html": True, "docx": True, "xlsx": False},
    "compare": {"html": True, "docx": True, "xlsx": False},
    "supply_audit": {"html": False, "docx": True, "xlsx": True},
    "search": {"html": False, "docx": True, "xlsx": True},
}

FORBIDDEN_LEGACY_FILES = ("report.html", "report.md")


def _find_visible_tier_leaks(text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in _VISIBLE_TIER_LEAK_RE.finditer(text):
        s = max(0, m.start() - 8)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _resolve_mode_from_data(data: Dict[str, Any]) -> str:
    ds = data.get("data_source") or {}
    core = data.get("core_analysis") or {}
    subj = data.get("subject") or {}
    raw = str(ds.get("scenario_mode") or core.get("scenario_mode") or subj.get("mode") or "").strip().lower()
    if raw in MODE_EXPECTED_FORMATS:
        return raw
    if core.get("channel_compare"):
        return "compare"
    if core.get("supply_audit"):
        return "supply_audit"
    if core.get("channel_sourcing"):
        return "search"
    return "enterprise"


def _check_js_syntax(html_txt: str, errors: List[str], checks: Dict[str, Any]) -> None:
    scripts = [s for s in re.findall(r"<script\b[^>]*>([\s\S]*?)</script>", html_txt, flags=re.I) if s.strip()]
    checks["html_script_blocks"] = len(scripts)
    node_bin = shutil.which("node")
    if not node_bin or not scripts:
        checks["html_js_syntax_ok"] = True
        return
    js_errors: List[str] = []
    for idx, sc in enumerate(scripts):
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(sc)
            tp = pathlib.Path(tf.name)
        try:
            proc = subprocess.run([node_bin, "--check", str(tp)], capture_output=True, text=True, timeout=15)
            if proc.returncode != 0:
                js_errors.append(f"script[{idx}]: {(proc.stderr or proc.stdout).strip()[:200]}")
        except Exception as exc:
            js_errors.append(f"script[{idx}]: {exc}")
        finally:
            tp.unlink(missing_ok=True)
    checks["html_js_syntax_ok"] = len(js_errors) == 0
    if js_errors:
        errors.append(f"HTML 存在 JS 语法错误：{'；'.join(js_errors)}")


def _check_cross_file_consistency(
    data: Dict[str, Any],
    *,
    docx_text: str,
    html_text: str,
    errors: List[str],
    checks: Dict[str, Any],
) -> None:
    ds = data.get("data_source") or {}
    is_dry = bool(ds.get("dry_run"))
    if not is_dry:
        if docx_text and "样例演练" in docx_text:
            errors.append("Word 专报残留演练占位文本（样例演练），与实采 data.json 不一致")
        if html_text and "样例演练" in html_text:
            errors.append("HTML 看板残留演练占位文本（样例演练），与实采 data.json 不一致")

    metrics = [m for m in (data.get("metrics") or []) if isinstance(m, dict)]
    checked = 0
    mismatches: List[str] = []
    if docx_text and metrics:
        docx_compact = docx_text.replace(",", "")
        for m in metrics:
            lbl = str(m.get("label") or "").strip()
            val = str(m.get("value") or "").strip()
            if not lbl or not val or val in ("-", "0", "0 条", "0 家"):
                continue
            checked += 1
            val_compact = val.replace(",", "")
            if val not in docx_text and val_compact not in docx_compact:
                m_num = re.search(r"\d+(?:\.\d+)?", val_compact)
                if not (m_num and m_num.group(0) in docx_compact):
                    mismatches.append(f"{lbl}={val}")
            if checked >= 3:
                break
    checks["cross_file_metrics_checked"] = checked
    if mismatches and checked > 0 and len(mismatches) == checked:
        errors.append(f"Word 专报与 data.json 核心指标不一致：{'、'.join(mismatches)}")


def _verify_data_insights_gate(
    *,
    html_raw: str,
    docx_paragraphs: List[str],
    errors: List[str],
    checks: Dict[str, Any],
    data: dict,
) -> None:

    if html_raw:
        vis = re.sub(r"<(?:style|script)\b[^>]*>[\s\S]*?</(?:style|script)>", "", html_raw, flags=re.I)
        p_di = vis.find('id="v2-data-insights"')
        has_old_exec = bool(re.search(r'<(?:section|div)\b[^>]*class="[^"]*\bexec-strip\b[^"]*"', vis, flags=re.I))
        items = re.findall(
            r'<div\s+class="v2-ins-item\s+tone-[^"]*"[^>]*>[\s\S]*?(?=<div\s+class="v2-ins-item\s+tone-|</div>\s*</section>)',
            vis,
            flags=re.I,
        )
        checks["data_insights_html_count"] = len(items)
        checks["redundant_exec_strip_removed"] = not has_old_exec
        if p_di < 0:
            errors.append("HTML 看板缺少「数据洞察」板块（#v2-data-insights）")
        if has_old_exec:
            errors.append("HTML 看板仍保留重复的旧 exec-strip 核心研判摘要条")
        if not items:
            from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE
            if INSIGHTS_INSUFFICIENT_NOTICE not in vis:
                errors.append("HTML 看板「数据洞察」缺少条目或证据不足说明")
        bad_logic = 0
        from data_insights_engine import highlight_insight_sentence_html

        low_hl = 0
        for it_html in items:
            m_s = re.search(r'<p\s+class="v2-ins-sent"[^>]*>([\s\S]*?)</p>', it_html, flags=re.I)
            if not m_s:
                bad_logic += 1
                continue
            inner = m_s.group(1)
            plain = re.sub(r"<[^>]+>", "", inner).strip()
            highlighted = highlight_insight_sentence_html(unescape(plain))
            minimum_highlights = min(2, highlighted.count('class="hl-'))
            if inner.count('class="hl-') < minimum_highlights:
                low_hl += 1
            if not has_ordered_insight_copy(plain, data):
                bad_logic += 1
        if bad_logic:
            errors.append(f"HTML 看板「数据洞察」有 {bad_logic} 条未按事实、判断的顺序展示数据包中的内容")
        if low_hl:
            errors.append(f"HTML 看板「数据洞察」有 {low_hl} 条核心关键词色彩高亮不足")

    if docx_paragraphs:
        joined = "\n".join(docx_paragraphs)
        from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE

        has_dx_di = "数据洞察" in joined and (
            has_ordered_insight_copy(joined, data)
            or INSIGHTS_INSUFFICIENT_NOTICE in joined
        )
        checks["data_insights_docx_ok"] = has_dx_di
        if not has_dx_di:
            errors.append("Word 专报缺少「数据洞察」先事实后判断的条目")


def verify_directory(out_dir: pathlib.Path, *, require_ai_insights: bool = False) -> Dict[str, Any]:
    out_dir = out_dir.expanduser().resolve()
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}

    for leg in FORBIDDEN_LEGACY_FILES:
        if (out_dir / leg).is_file():
            errors.append(f"存在已废除的历史模板文件：{leg}")

    data_json = out_dir / "data.json"
    html_files = sorted(p for p in out_dir.glob("*.html") if p.is_file() and p.name != "report.html")
    htm_files = sorted(p for p in out_dir.glob("*.htm") if p.is_file())
    md_files = sorted(p for p in out_dir.glob("*.md") if p.is_file() and p.name != "report.md")
    xlsx_files = sorted(p for p in out_dir.glob("*.xlsx") if p.is_file() and not p.name.startswith("~$"))
    docx_files = sorted(p for p in out_dir.glob("*.docx") if p.is_file() and not p.name.startswith("~$"))
    pptx_files = sorted(p for p in out_dir.glob("*.pptx") if p.is_file() and not p.name.startswith("~$"))
    pdf_files = sorted(p for p in out_dir.glob("*.pdf") if p.is_file())

    data: Dict[str, Any] = {}
    scen_mode = "enterprise"
    if data_json.is_file():
        data = json.loads(data_json.read_text(encoding="utf-8"))
        scen_mode = _resolve_mode_from_data(data)
        ds = data.get("data_source") or {}
        checks["schema_version"] = data.get("schema_version") or "v3"
        checks["scenario_mode"] = scen_mode
        checks["ai_insights_applied"] = bool(ds.get("ai_insights_applied"))
        if require_ai_insights and not checks["ai_insights_applied"]:
            errors.append("未检测到宿主 AI 深度研判注入（ai_insights_applied=false）")
    else:
        errors.append("缺少必需交付物：data_json")

    expected = MODE_EXPECTED_FORMATS.get(scen_mode, MODE_EXPECTED_FORMATS["enterprise"])
    expect_html = bool(expected["html"])
    expect_xlsx = bool(expected["xlsx"])
    checks["expected_formats"] = [
        k for k, on in (("html", expect_html), ("docx", True), ("xlsx", expect_xlsx), ("json", True)) if on
    ]

    # Always-retired formats across ALL modes
    retired_found: List[str] = [p.name for p in (md_files + pdf_files + pptx_files + htm_files)]
    if not expect_html:
        retired_found.extend(p.name for p in html_files)
    if not expect_xlsx:
        retired_found.extend(p.name for p in xlsx_files)
    checks["retired_files_found"] = sorted(retired_found)
    if retired_found:
        errors.append(
            f"模式 {scen_mode} 存在已退场交付物文件（期望仅 {', '.join(checks['expected_formats'])}）：{'、'.join(sorted(retired_found))}"
        )

    # Required formats presence & uniqueness
    files_found: Dict[str, Any] = {
        "data_json": str(data_json) if data_json.is_file() else None,
        "docx": str(docx_files[0]) if docx_files else None,
    }
    if expect_html:
        files_found["html"] = str(html_files[0]) if html_files else None
        if not html_files:
            errors.append(f"模式 {scen_mode} 缺少必需交付物：HTML 看板（.html）")
        elif len(html_files) > 1:
            errors.append(f"输出目录存在多个 HTML 文件（期望仅 1 份）：{'、'.join(p.name for p in html_files)}")
    if expect_xlsx:
        files_found["xlsx"] = str(xlsx_files[0]) if xlsx_files else None
        if not xlsx_files:
            errors.append(f"模式 {scen_mode} 缺少必需交付物：Excel 台账（.xlsx）")
        elif len(xlsx_files) > 1:
            errors.append(f"输出目录存在多个 Excel 文件（期望仅 1 份）：{'、'.join(p.name for p in xlsx_files)}")
    if not docx_files:
        errors.append(f"模式 {scen_mode} 缺少必需交付物：Word 专报（.docx）")
    elif len(docx_files) > 1:
        errors.append(f"输出目录存在多个 Word 文件（期望仅 1 份）：{'、'.join(p.name for p in docx_files)}")

    # Validate data.json deliverables registry
    if data:
        deliv_kinds = [str(d.get("kind") or "") for d in (data.get("deliverables") or []) if isinstance(d, dict)]
        forbidden_kinds = {"brief_md", "md", "pdf", "pptx"}
        if not expect_html:
            forbidden_kinds.update({"cockpit_html", "graph_html", "html"})
        if not expect_xlsx:
            forbidden_kinds.add("xlsx")
        bad_kinds = [k for k in deliv_kinds if k in forbidden_kinds]
        if bad_kinds:
            errors.append(f"data.json deliverables 字段包含模式 {scen_mode} 已退场格式：{'、'.join(bad_kinds)}")

    # Validate HTML (when expected for mode)
    html_raw = ""
    vis_html = ""
    if expect_html and html_files:
        html_raw = html_files[0].read_text(encoding="utf-8")
        checks["html_svg_count"] = html_raw.count("<svg")
        checks["html_highlight_count"] = html_raw.count('class="hl-')
        empty_tbodies = re.findall(r"<tbody\b[^>]*>\s*</tbody>", html_raw, flags=re.I)
        checks["empty_tbody_count"] = len(empty_tbodies)
        if empty_tbodies:
            errors.append(f"HTML 看板存在 {len(empty_tbodies)} 个空 <tbody> 表格空壳")
        attn_items = html_raw.count('class="bv-attn-item"')
        checks["attention_items_count"] = attn_items
        if "需要注意的点" in html_raw and attn_items < 1:
            errors.append("HTML 看板存在空的「需要注意的点」空壳容器")
        if checks["html_svg_count"] < 1:
            errors.append("HTML 看板未检测到离线内嵌静态 SVG 图表")
        if checks["html_highlight_count"] < 3:
            errors.append(f"HTML 看板结论性关键词语义高亮不足（{checks['html_highlight_count']}）")
        for marker, label in (
            ("v2-data-insights", "数据洞察板块"),
            ("bv-bento-caliber", "正式三段 Bento 口径组件"),
            ("v2-appendix-box", "默认直接展开的底部附录备注"),
            ("bv-gloss-item", "专业术语注释"),
            ("@media print", "原生 A4 打印排版样式"),
        ):
            if marker not in html_raw:
                errors.append(f"HTML 看板缺少 {label}（{marker}）")

        # Verify #v2-appendix is directly expanded (no <details>) and ONLY contains 口径与边界 + 术语注释
        appx_idx = html_raw.find('id="v2-appendix"')
        if appx_idx >= 0:
            appx_tail = html_raw[appx_idx:appx_idx + 12000]
            appx_end = appx_tail.find("</section>")
            appx_block = appx_tail[:appx_end] if appx_end > 0 else appx_tail
            checks["html_appendix_directly_expanded"] = "<details" not in appx_block.lower()
            if "<details" in appx_block.lower():
                errors.append("HTML 看板 #v2-appendix 仍使用折叠 <details>（须默认直接展开）")
            if "口径与边界" not in appx_block or "术语注释" not in appx_block:
                errors.append("HTML 看板 #v2-appendix 缺少「口径与边界」或「术语注释」")

        # Verify .row-extra interactive expand/filter hooks when present
        if 'class="row-extra"' in html_raw:
            row_extra_ok = (
                "toggleFoldRows" in html_raw
                and "filterScenarioTable" in html_raw
                and ".row-extra{display:none;}" in html_raw
            )
            checks["html_row_extra_ok"] = row_extra_ok
            if not row_extra_ok:
                errors.append("HTML 看板 .row-extra 折叠行缺少展开/筛选交互脚本或样式")

        _check_js_syntax(html_raw, errors, checks)

        vis_html = _strip_html_for_text(html_raw)
        for bad in FORBIDDEN_PHRASES:
            if bad in vis_html:
                errors.append(f"HTML 看板可见正文残留禁用文案：{bad}")
        mcp_leaks = _find_visible_mcp_leaks(vis_html)
        if mcp_leaks:
            errors.append(f"HTML 看板可见正文残留底层术语 MCP：{'；'.join(mcp_leaks)}")
        meta_leaks = _find_visible_skill_meta_leaks(vis_html)
        if meta_leaks:
            errors.append(f"HTML 看板可见正文残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
        tier_leaks = _find_visible_tier_leaks(vis_html)
        if tier_leaks:
            errors.append(f"HTML 看板可见正文残留内部层级标签：{'；'.join(tier_leaks)}")

    # Validate Excel (when expected for mode)
    if expect_xlsx and xlsx_files:
        try:
            import openpyxl
            wb = openpyxl.load_workbook(xlsx_files[0])
            checks["excel_sheets"] = len(wb.sheetnames)
            checks["excel_sheetnames"] = list(wb.sheetnames)
            if len(wb.sheetnames) < 2:
                errors.append("Excel 工作表数量过少")
            x_parts = list(wb.sheetnames)
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        if isinstance(cell, str):
                            x_parts.append(cell)
            x_joined = "\n".join(x_parts)
            for bad in FORBIDDEN_PHRASES:
                if bad in x_joined:
                    errors.append(f"Excel 台账残留禁用文案：{bad}")
            raw_md_x = _RAW_MD_BOLD_RE.findall(x_joined)
            if raw_md_x:
                errors.append(f"Excel 台账残留原始 Markdown 粗体标记：{'；'.join(raw_md_x[:3])}")
            mcp_leaks = _find_visible_mcp_leaks(x_joined)
            if mcp_leaks:
                errors.append(f"Excel 台账残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(x_joined)
            if meta_leaks:
                errors.append(f"Excel 台账残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(x_joined)
            if tier_leaks:
                errors.append(f"Excel 台账残留内部层级标签：{'；'.join(tier_leaks)}")
        except Exception as exc:
            errors.append(f"Excel 打开校验失败：{exc}")

    # Validate Word (.docx — required for ALL modes)
    d_joined = ""
    docx_paras: List[str] = []
    if docx_files:
        try:
            import docx
            d = docx.Document(str(docx_files[0]))
            checks["docx_paragraphs"] = len(d.paragraphs)
            checks["docx_tables"] = len(d.tables)
            checks["docx_images"] = len(d.inline_shapes)
            if len(d.inline_shapes) < 1:
                errors.append("Word 专报未嵌入可视化图表图片（docx_images < 1）")
            if len(d.tables) < 4:
                errors.append(f"Word 专报结构化表格数过少（{len(d.tables)} < 4）")

            docx_paras = [p.text for p in d.paragraphs if p.text]
            d_parts = list(docx_paras)
            for s in d.sections:
                for p in list(s.header.paragraphs) + list(s.footer.paragraphs):
                    if p.text:
                        d_parts.append(p.text)
            for tb in d.tables:
                for row in tb.rows:
                    for c in row.cells:
                        if c.text:
                            d_parts.append(c.text)
            d_joined = "\n".join(d_parts)

            for req in ("口径与边界", "数据范围", "参考依据", "需要注意的点", "术语注释"):
                if req not in d_joined:
                    errors.append(f"Word 专报缺少必需口径/附录项：{req}")

            for bad in FORBIDDEN_PHRASES:
                if bad in d_joined:
                    errors.append(f"Word 文档残留禁用文案：{bad}")
            raw_md_d = _RAW_MD_BOLD_RE.findall(d_joined)
            if raw_md_d:
                errors.append(f"Word 文档残留原始 Markdown 粗体标记：{'；'.join(raw_md_d[:3])}")
            mcp_leaks = _find_visible_mcp_leaks(d_joined)
            if mcp_leaks:
                errors.append(f"Word 文档残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(d_joined)
            if meta_leaks:
                errors.append(f"Word 文档残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(d_joined)
            if tier_leaks:
                errors.append(f"Word 文档残留内部层级标签：{'；'.join(tier_leaks)}")
        except Exception as exc:
            errors.append(f"Word DOCX 校验失败：{exc}")

    if data:
        _check_cross_file_consistency(
            data,
            docx_text=d_joined,
            html_text=vis_html,
            errors=errors,
            checks=checks,
        )

    _verify_data_insights_gate(
        html_raw=html_raw,
        docx_paragraphs=d_parts,
        errors=errors,
        checks=checks,
        data=data,
    )

    # Universal V3 30-point Word (.docx) + HTML JS hard-gate (cover, font, insights, appendices, zero leaks)
    _vg_scripts_dir = str(pathlib.Path(__file__).resolve().parent)
    if _vg_scripts_dir not in sys.path:
        sys.path.insert(0, _vg_scripts_dir)
    from report_layout_flow import enforce_v3_directory_quality
    enforce_v3_directory_quality(out_dir, checks, errors, files_map=files_found)

    return {
        "ok": len(errors) == 0,
        "dir": str(out_dir),
        "scenario_mode": scen_mode,
        "files": files_found,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_dir", nargs="?", help="V3 deliverable output directory (positional)")
    parser.add_argument("--dir", dest="dir_flag", help="V3 deliverable output directory (flag)")
    parser.add_argument("--require-ai-insights", action="store_true")
    args = parser.parse_args()
    out_dir = args.dir_flag or args.target_dir
    if not out_dir:
        parser.error("请提供交付物目录路径（位置参数或 --dir）")
    res = verify_directory(pathlib.Path(out_dir), require_ai_insights=args.require_ai_insights)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Bespoke V2 multi-format deliverables for factory-channel-skill scenarios & editable Word memo.

Generates synchronized outputs across all scenario modes (`search`, `supply_audit`, `compare`)
plus an institutional editable Word (.docx) generator covering default `enterprise` mode as well:
  1. Flagship Dual-Mode HTML (Interactive Board + offline ECharts SVG + native @media print A4)
  2. Multi-sheet Excel Workbook (.xlsx)
  3. Editable Word Report (.docx) with styled callouts, tables, and rasterized SVG charts
  4. Executive IM Markdown Brief (.md)
"""
from __future__ import annotations

import html
import io
import json
import math
import pathlib
import re
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from channel_scenarios import get_scenario_meta, resolve_scenario_mode
from risk_time_split import render_risk_dual_track_html
from static_charts import embed_static_charts
from v2_visual_kit import (
    DOMAIN_GLOSSARY,
    V2_ENHANCE_CSS,
    highlight_conclusion_html,
    highlight_conclusion_markdown,
    sanitize_scope_copy,
)

# --------------------------------------------------------------------------- #
# Scenario-Specific Glossaries
# --------------------------------------------------------------------------- #

SCENARIO_GLOSSARY: Dict[str, List[Tuple[str, str]]] = {
    "search": [
        ("渠道寻源候选池", "按行业或产品关键词检索形成的公开渠道与贸易商名录，反映公开市场供给广度，不直接等同于已签约授权代理商。"),
        ("经销商综合评分（推算）", "满分为 100 分的准入初筛排序指标，综合工商存续与异常状态（25分）、注册资本与成立年限（25分）、主营产品与业态契合度（20分）以及当前司法风险清洁度（30分）。"),
        ("司法记录的时间范围", "当前仍有效的失信、限高和近12个月的被执行等记录纳入近期核查；12个月前的历史涉诉记录另列。经营异常另作核查。"),
        ("企业名称地域前缀统计", "针对多页检索样本池，按企业名称行政区划前缀归纳区域分布（含未标明地区）；深度核查的 Top 候选商则采用工商登记注册地省市。"),
        ("经销商接洽建议", "有当前高风险记录、经营异常或评分低于55分的，建议暂缓接洽。其余候选中，得分达到78分的优先接洽，55至77分的列为备选并复核。"),
        ("主营标签共现", "汇总渠道商公开披露的主营产品词频，帮助识别逆变器、控制器、组件与储能系统等复合型渠道生态结构。"),
    ],
    "supply_audit": [
        ("公开合作频次（粘性指标）", "基于公开招投标与业务合作记录累计统计的往来次数，用于区分高频核心伙伴（≥5次）、稳定复购伙伴（2–4次）与单次合作方。"),
        ("直客与招采/贸易代理区分", "自动识别并标注招标代理、政府采购中心及进出口贸易机构，帮助业务团队剥离中间环节、精准评估终端客户集中度。"),
        ("客商同体循环交易预警", "同一主体同时出现在企业下游客户与上游供应商名录中，提示重点核查委托加工抵消、贸易走账或关联往来实质。"),
        ("Top 5 频次/金额集中度（推算）", "衡量前 5 大客商占样本总合作频次或已披露合同总额的推算比重，用于查看合作在主要客商中的集中程度。"),
        ("隐性关联关系核查", "综合企业四级股权结构、主要人员交叉任职及工商注册同址线索，识别潜在关联交易方。"),
        ("近期与历史风险记录", "严格区分当前存续/近 12 个月新增实质涉诉风险与 12 个月前历史已结记录，防止陈旧案件干扰当前合作决策。"),
    ],
    "compare": [
        ("正面重合客户", "在多家对标企业的公开下游记录中共同出现的客户，按可查合作记录统计频次。"),
        ("重合上游供应商", "在多家对标企业已纳入的公开供应商记录中出现的相同主体。"),
        ("单方样本客户", "在本次样本中只出现在一方公开记录且合作至少两次的客户。"),
        ("各地客户分布比较", "按省份比较各企业的下游客户数量，列出共同覆盖和各自覆盖的地区。"),
        ("复购粘性结构（推算）", "比较各对标企业高频核心（≥5次）、稳定复购（2–4次）与单次合作客户占比，反映客户留存与二次成交能力。"),
        ("近期及历史司法记录对比", "以统一 12 个月时间切分点横向对照各方当前存续/近 12 个月涉诉压力与历史已结记录体量。"),
    ],
}

# --------------------------------------------------------------------------- #
# Common HTML Helpers
# --------------------------------------------------------------------------- #

_INTERACTIVE_JS = r"""
function filterScenarioTable(inputId, bodyId, selId, selCol){
  var q = (document.getElementById(inputId) ? document.getElementById(inputId).value : '').trim().toLowerCase();
  var sv = (selId && document.getElementById(selId)) ? document.getElementById(selId).value : '';
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var filtering = !!(q || sv);
  var shown = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    var okQ = !q || tr.textContent.toLowerCase().indexOf(q) >= 0;
    var okS = true;
    if(sv && typeof selCol === 'number'){
      var td = tr.children[selCol];
      okS = td ? td.textContent.trim().indexOf(sv) >= 0 : false;
    }
    var okFold = filtering || tr.getAttribute('data-expanded') === '1' || !tr.classList.contains('row-extra');
    var vis = okQ && okS && okFold;
    tr.style.display = vis ? 'table-row' : 'none';
    if(vis) shown++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + shown + ' 条';
}

function toggleFoldRows(bodyId, btn){
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var nextOpen = btn.getAttribute('data-open') !== '1';
  btn.setAttribute('data-open', nextOpen ? '1' : '0');
  tbody.querySelectorAll('tr.row-extra').forEach(function(tr){
    tr.setAttribute('data-expanded', nextOpen ? '1' : '0');
    tr.style.display = nextOpen ? 'table-row' : 'none';
  });
  var tot = btn.getAttribute('data-total') || '';
  var lim = btn.getAttribute('data-limit') || '20';
  btn.textContent = nextOpen ? ('收起至前 ' + lim + ' 条') : ('展开全部 ' + tot + ' 条');
  var vis = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){ if(window.getComputedStyle(tr).display !== 'none') vis++; });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + vis + ' 条';
}

function exportTableCsv(tableId, filename){
  var tbl = document.getElementById(tableId);
  if(!tbl) return;
  var rows = [];
  tbl.querySelectorAll('tr').forEach(function(tr){
    if(tr.style.display === 'none' && !tr.classList.contains('row-extra')) return;
    var cols = [];
    tr.querySelectorAll('th,td').forEach(function(cell){
      var t = (cell.textContent || '').replace(/\s+/g, ' ').trim().replace(/"/g, '""');
      cols.push('"' + t + '"');
    });
    if(cols.length) rows.push(cols.join(','));
  });
  var blob = new Blob(['\uFEFF' + rows.join('\n')], {type: 'text/csv;charset=utf-8;'});
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 300);
}

(function(){
  var btnTheme = document.getElementById('btnTheme');
  if(btnTheme){ btnTheme.onclick = function(){ document.body.classList.toggle('theme-dark'); }; }
  if(typeof echarts === 'undefined' || typeof handaasChartOption !== 'function') return;
  var charts = [];
  document.querySelectorAll('.chart-frame').forEach(function(frame){
    var c = frame.querySelector('.chart-canvas');
    if(!c) return;
    try{
      var spec = JSON.parse(c.getAttribute('data-spec') || 'null');
      var opt = handaasChartOption(spec);
      if(!opt) return;
      var inst = echarts.init(c);
      inst.setOption(opt);
      frame.setAttribute('data-chart-state', 'ready');
      charts.push(inst);
    }catch(e){}
  });
  if(charts.length){
    window.addEventListener('resize', function(){
      charts.forEach(function(ch){ try{ ch.resize(); }catch(e){} });
    });
  }
})();
"""


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _sec_head(num: str, title: str, subtitle: str, badge: str) -> str:
    return (
        '<div class="bv-sec-head"><div>'
        f'<div class="bv-sec-title-row"><span class="bv-sec-num">{_esc(num)}</span>'
        f'<h2 class="bv-sec-h2">{_esc(title)}</h2></div>'
        f'<p class="bv-sec-sub">{_esc(subtitle)}</p>'
        f'</div><span class="v2-badge">{_esc(badge)}</span></div>'
    )


def _render_exec_strip(cards: Sequence[Mapping[str, Any]], gen_date: str, pill: str) -> str:
    ec = "".join(
        f'<article class="exec-card tone-{_esc(c.get("tone") or "navy")}">'
        f'<div class="exec-head"><span class="exec-tag">{_esc(c.get("tag") or "主要发现")}</span>'
        f'<strong class="exec-title">{_esc(c.get("title") or "")}</strong></div>'
        f'<div class="exec-body">{highlight_conclusion_html(c.get("body") or "")}</div>'
        '</article>'
        for c in cards[:4]
    )
    return (
        '<section class="exec-strip" id="v2-exec">'
        '<div class="exec-strip-head">'
        f'<span class="exec-strip-pill">{_esc(pill)}</span>'
        f'<span class="exec-strip-meta">数据生成日期：{_esc(gen_date)} ｜ 多维交叉核对</span>'
        '</div>'
        f'<div class="exec-grid">{ec}</div>'
        '</section>'
    )


def _render_caliber_section(cf: Mapping[str, Any], num: str = "01") -> str:
    pts = [str(p).strip() for p in (cf.get("attention_points") or []) if str(p).strip()]
    if not pts and cf.get("attention_text"):
        pts = [str(cf["attention_text"]).strip()]
    attn_cards = "".join(
        f'<div class="bv-attn-item"><span class="bv-attn-num">{i:02d}</span><span>{highlight_conclusion_html(pt)}</span></div>'
        for i, pt in enumerate(pts, 1)
    )
    attn_block = (
        f'<div class="bv-cal-attn"><div class="bv-cal-k">需要注意的点</div><div class="bv-attn-grid">{attn_cards}</div></div>'
        if attn_cards else ""
    )
    return (
        '<section class="v2-sec" id="v2-caliber">'
        + _sec_head(num, "口径与边界", "明确本次分析的数据范围、公开参考依据以及阅读与使用边界。", "数据范围 · 参考依据 · 注意事项")
        + '<div class="bv-bento-caliber">'
        + '<div class="bv-cal-top">'
        + f'<div class="bv-cal-box"><div class="bv-cal-k">数据范围</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("data_scope") or "-")}</div></div>'
        + f'<div class="bv-cal-box ref"><div class="bv-cal-k">参考依据</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("reference_basis") or "-")}</div></div>'
        + '</div>'
        + attn_block
        + '</div></section>'
    )


def _render_hygiene_section(hyg: Mapping[str, Any], num: str = "02") -> str:
    raw_c = int(hyg.get("raw_records") or hyg.get("raw_count") or 0)
    cln_c = int(hyg.get("clean_records") or hyg.get("clean_count") or 0)
    ded_c = int(hyg.get("dedup_removed") or 0)
    ano_c = int(hyg.get("anomaly_count") or len(hyg.get("anomalies") or []))
    anoms = list(hyg.get("anomalies") or [])

    findings: List[Dict[str, str]] = []
    if ded_c > 0:
        findings.append({
            "问题类型": "重复记录与纯数字噪声清理",
            "发现情况": f"在原始 {raw_c} 条记录中检出 {ded_c} 条重复项或电话号码类噪声记录。",
            "处理方式": f"已按规范主键自动归并并剔除噪声，保留 {cln_c} 条唯一有效记录进入分析建模。",
        })
    if ano_c > 0:
        sample_txt = "；".join(str(a.get("issue") or a.get("item") or a)[:50] for a in anoms[:3] if a)
        findings.append({
            "问题类型": "字段格式与异常标注",
            "发现情况": f"共检出 {ano_c} 处格式/日期/噪声异常（{sample_txt or '已标准化处理'}）。",
            "处理方式": "已完成日期格式归一、注册资本币种换算标定与异常项隔离标注。",
        })
    if not findings:
        findings.append({
            "问题类型": "全量数据核查通过",
            "发现情况": f"已对本次采集的 {cln_c or raw_c} 条记录执行主体去重、统一日期及注册资本格式，并检查是否包含无关记录。",
            "处理方式": "全部有效记录已核查处理并直接进入下游结构化分析与可视化展示。",
        })

    funnel = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard"><div class="bv-flbl">原始采集记录</div><div class="bv-fval">{raw_c} 条</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">清洗有效可用</div><div class="bv-fval">{cln_c} 条</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">去重与无关记录剔除</div><div class="bv-fval">{ded_c} 条</div></div>'
        f'<div class="bv-fcard warn"><div class="bv-flbl">异常校准标注</div><div class="bv-fval">{ano_c} 处</div></div>'
        '</div>'
    )
    cards = "".join(
        '<article class="bv-issue-card">'
        f'<div class="bv-issue-head"><span class="bv-issue-title">{_esc(it["问题类型"])}</span><span class="bv-issue-badge">已核查处理</span></div>'
        f'<div class="bv-issue-find"><strong>发现情况：</strong>{highlight_conclusion_html(it["发现情况"])}</div>'
        f'<div class="bv-issue-fix"><strong>处理方式：</strong>{highlight_conclusion_html(it["处理方式"])}</div>'
        '</article>'
        for it in findings
    )
    return (
        '<section class="v2-sec" id="v2-issues">'
        + _sec_head(num, "数据问题发现以及处理方式", sanitize_scope_copy(hyg.get("summary_text") or "已完成全维度原始字段清洗与去重核查。"), "透明披露 · 自动净化")
        + funnel
        + f'<div class="bv-issue-grid">{cards}</div>'
        + '</section>'
    )


def _render_kpis(metrics: Sequence[Mapping[str, Any]]) -> str:
    items = "".join(
        '<div class="kpi">'
        f'<div class="label">{_esc(m.get("label"))}</div>'
        f'<div class="val">{_esc(m.get("value"))}</div>'
        f'<div class="hint">{_esc(m.get("hint"))}</div>'
        '</div>'
        for m in metrics[:6]
    )
    return f'<div class="kpi-grid">{items}</div>'


def _render_charts_grid(charts: Sequence[Mapping[str, Any]]) -> str:
    cards: List[str] = []
    for ch in charts:
        spec = ch.get("spec")
        if not isinstance(spec, Mapping):
            continue
        spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
        sub = f'<div class="chart-sub">{_esc(ch.get("subtitle"))}</div>' if ch.get("subtitle") else ""
        cards.append(
            '<div class="chart-card">'
            f'<div class="panel-title"><span>{_esc(str(ch.get("title") or "").replace("重点省市下游客户布局正面交锋（Top 12 省份）", "下游客户分布对比（前 12 个省级地区）"))}</span></div>'
            f'{sub}'
            f'<div class="chart-canvas" data-chart="{_esc(spec.get("type", "bar"))}" data-spec="{spec_json}"></div>'
            '</div>'
        )
    return f'<div class="chart-grid">{"".join(cards)}</div>' if cards else ""


def _render_glossary_section(glossary: Sequence[Tuple[str, str]], target: str, label: str, gen_date: str) -> str:
    items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(t)}</div><div class="bv-gloss-def">{_esc(d)}</div></div>'
        for t, d in glossary
    )
    return (
        '<section class="v2-sec" id="v2-glossary">'
        + _sec_head("注释", "指标口径与专业术语注释", "对本看板涉及的专业统计口径、取证逻辑与符号约定做统一解释，便于业务与管理层快速准确解读。", "阅读说明与术语表")
        + f'<div class="bv-gloss-grid">{items}</div>'
        + '</section>'
        + f'<footer class="v2-print-footer">{_esc(target)} · {_esc(label)} · 生成时间 {_esc(gen_date)}</footer>'
    )


def _html_shell(
    *,
    title: str,
    hero_title: str,
    hero_pill: str,
    hero_sub: str,
    nav_links: Sequence[Tuple[str, str]],
    body_sections: str,
    csv_table_id: str,
    csv_filename: str,
) -> str:
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.is_file() else ""
    nav_html = (
        '<nav class="v2-quicknav" aria-label="板块直达"><div class="v2-quicknav-in">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted,#64748b);">板块直达：</span>'
        + "".join(f'<a class="v2-qlink" href="{h}">{_esc(l)}</a>' for h, l in nav_links)
        + '</div></nav>'
    )
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)}</title>
<style>
:root{{--bg:#f4f7fb;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--navy:#0f3a6e;--accent:#0284c7;--border:#dbe5f0;--badge:#e8f2fc;--badge-fg:#0b4f94;}}
body.theme-dark{{--bg:#09111f;--card:#101c30;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1d4ed8;--accent:#38bdf8;--border:#1e304d;--badge:#172b4d;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}
html{{scroll-behavior:smooth;}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:linear-gradient(120deg,#082040,#0f4c81 62%,#0284c7);color:#fff;padding:20px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;}}
.topbar-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.topbar h1{{margin:0;font-size:21px;}}
.hero-pill{{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.32);color:#fff;padding:2px 10px;border-radius:999px;font-size:11px;font-weight:700;}}
.sub{{font-size:12px;opacity:.92;margin-top:5px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-primary{{background:#ffffff;color:#0b2952;border-color:#ffffff;font-weight:700;}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:4px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini:hover{{background:var(--navy);color:#fff;border-color:var(--navy);}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 44px;display:flex;flex-direction:column;gap:16px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:13px 15px;}}
.kpi .label{{font-size:12px;color:var(--muted);font-weight:600;}}
.kpi .val{{font-size:20px;font-weight:800;color:var(--navy);margin:4px 0;font-variant-numeric:tabular-nums;}}
body.theme-dark .kpi .val{{color:var(--accent);}}
.kpi .hint{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.chart-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;}}
@media (max-width:920px){{.chart-grid{{grid-template-columns:1fr;}}}}
.chart-card{{background:var(--card);border:1px solid var(--border);border-radius:11px;padding:15px 17px;}}
.chart-sub{{font-size:11.5px;color:var(--muted);margin:-4px 0 8px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14.5px;margin-bottom:8px;border-bottom:2px solid var(--border);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:8px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.filter-bar{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:10px;}}
.filter-bar input,.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--ink);font-size:12px;}}
.tbl-wrap{{overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;font-weight:700;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tbody tr:nth-child(even){{background:rgba(148,163,184,.05);}}
.pill{{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-ok{{background:#dcfce7;color:#166534;}}
.pill-warn{{background:#fef3c7;color:#92400e;}}
.pill-risk{{background:#fee2e2;color:#b91c1c;}}
.pill-hist{{background:#e2e8f0;color:#334155;}}
.pill-info{{background:#e0f2fe;color:#0369a1;}}
.score-bar{{display:inline-flex;align-items:center;gap:6px;font-weight:800;}}
.score-track{{width:56px;height:7px;background:#e2e8f0;border-radius:999px;overflow:hidden;display:inline-block;}}
.score-fill{{height:100%;border-radius:999px;}}
.empty-note{{padding:12px 14px;border-radius:8px;background:var(--bg);border:1px solid var(--border);border-left:4px solid var(--accent);font-size:12.5px;color:var(--ink);}}
.row-extra{{display:none;}}tr.row-extra[data-expanded="1"],tr.row-extra[data-open="1"]{{display:table-row;}}
@media print{{.row-extra{{display:table-row !important;}}.chart-grid{{grid-template-columns:1fr !important;}}}}
{V2_ENHANCE_CSS}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <div class="topbar-row">
      <h1>{_esc(hero_title)}</h1>
      <span class="hero-pill">{_esc(hero_pill)}</span>
    </div>
    <div class="sub">{_esc(hero_sub)}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换显示主题</button>
    <button class="btn" type="button" onclick="exportTableCsv('{_esc(csv_table_id)}','{_esc(csv_filename)}')">导出核心台账 CSV</button>
    <button class="btn btn-primary" type="button" onclick="window.print()">打印 / 导出 A4 PDF</button>
  </div>
</header>
{nav_html}
<main class="wrap">
{body_sections}
</main>
<script>{vendor_js}</script>
<script>{_INTERACTIVE_JS}</script>
</body>
</html>"""
    return embed_static_charts(doc, vendor_path)


# --------------------------------------------------------------------------- #
# 1. HTML Renderers (`search`, `supply_audit`, `compare`)
# --------------------------------------------------------------------------- #

def _channel_tier_label(tier: str | None) -> str:
    return "暂缓接洽" if tier == "风险缓行" else tier or "-"


def render_search_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("channel_sourcing") or {}
    kw = str(m.get("keyword") or "渠道寻源")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    kpis = m.get("kpis") or {}
    shortlist = list(m.get("shortlist") or [])
    pool_records = list(m.get("pool_records") or [])
    upstream_total = m.get("upstream_total")
    total_display = f"{int(upstream_total):,} 家" if upstream_total is not None else "待核实"
    top_tags = list(m.get("top_product_tags") or [])
    dual = payload.get("risk_dual_track") or {}

    def _tier_pill(tier: str) -> str:
        if tier == "优先接洽":
            return '<span class="pill pill-ok">优先接洽</span>'
        if tier == "风险缓行":
            return f'<span class="pill pill-risk">{_channel_tier_label(tier)}</span>'
        return '<span class="pill pill-warn">备选复核</span>'

    def _risk_pill(verdict: str) -> str:
        if "高风险" in verdict:
            return f'<span class="pill pill-risk">{_esc(verdict)}</span>'
        if "中度" in verdict:
            return f'<span class="pill pill-warn">{_esc(verdict)}</span>'
        if "历史" in verdict:
            return f'<span class="pill pill-hist">{_esc(verdict)}</span>'
        return f'<span class="pill pill-ok">{_esc(verdict)}</span>'

    sl_rows = []
    for idx, x in enumerate(shortlist, 1):
        sc = int(x.get("score") or 0)
        bar_col = "#16a34a" if sc >= 78 else ("#d97706" if sc >= 60 else "#dc2626")
        sl_rows.append(
            f'<tr><td><strong>{idx}</strong></td>'
            f'<td><strong>{_esc(x["name"])}</strong><div style="font-size:11px;color:var(--muted);">{_esc(x.get("province"))} · {_esc(x.get("city"))} ｜ {_esc(x.get("classification"))}</div></td>'
            f'<td>{_esc(x.get("reg_capital"))}<div style="font-size:11px;color:var(--muted);">成立 {_esc(x.get("found_time"))}</div></td>'
            f'<td>{_esc(x.get("peer_capital_scope"))}<div style="font-size:11px;color:var(--muted);">排名 {_esc(x.get("peer_capital_rank"))}</div></td>'
            f'<td>{_esc(x.get("current_risk_flags"))}</td>'
            f'<td style="color:var(--muted);">{_esc(x.get("historical_risk_flags"))}</td>'
            f'<td>{_risk_pill(str(x.get("risk_verdict") or "-"))}</td>'
            f'<td><span class="score-bar"><span class="score-track"><span class="score-fill" style="width:{sc}%;background:{bar_col};"></span></span>{sc}</span></td>'
            f'<td>{_tier_pill(str(x.get("tier") or "-"))}<div style="font-size:11px;color:var(--muted);margin-top:2px;">{_esc(x.get("reason_summary"))}</div></td></tr>'
        )
    shortlist_sec = (
        '<section class="v2-sec" id="sec-shortlist">'
        + _sec_head("04", f"Top {len(shortlist)} 候选经销商深度尽调与准入评分表", "同步核查工商存续、同行规模与当前(近12月)/历史(12月前)司法风险，输出分级接洽建议。", "综合评分与司法记录")
        + (
            '<div class="tbl-wrap"><table id="tblShortlist"><thead><tr>'
            '<th>#</th><th>经销商主体与注册地</th><th>注册资本与年限</th><th>同行资本基准</th>'
            '<th>当前存续/近12月风险</th><th>历史记录(12月前)</th><th>司法记录摘要</th><th>推算评分</th><th>准入分层建议</th>'
            f'</tr></thead><tbody>{"".join(sl_rows)}</tbody></table></div>'
            if sl_rows
            else '<div class="empty-note">当前检索条件下未形成深度尽调候选名单。</div>'
        )
        + '</section>'
    )

    tag_badges = " ".join(f'<span class="pill pill-info">{_esc(t["tag"])} ({t["count"]})</span>' for t in top_tags[:12])
    pool_trs = []
    fold_limit = 20
    for idx, r in enumerate(pool_records, 1):
        extra = ' class="row-extra"' if idx > fold_limit else ""
        pool_trs.append(
            f'<tr{extra}><td>{idx}</td><td><strong>{_esc(r["name"])}</strong></td>'
            f'<td>{_esc(r["inferred_province"])}</td><td>{_esc(r["found_time"])}（{_esc(r["age_bucket"])}）</td>'
            f'<td>{_esc(r["reg_capital"])}</td><td>{_esc(r["main_products"])}</td></tr>'
        )
    fold_btn = (
        f'<button class="btn-mini" type="button" data-open="0" data-total="{len(pool_records)}" data-limit="{fold_limit}" '
        f'onclick="toggleFoldRows(\'poolBody\', this)">展开全部 {len(pool_records)} 条</button>'
        if len(pool_records) > fold_limit else ""
    )
    pool_sec = (
        '<section class="v2-sec" id="sec-pool">'
        + _sec_head("05", f"多页渠道寻源样本池（共 {len(pool_records)} 家 / 总池 {total_display}）", "支持按企业名称、主营产品与地域前缀实时过滤，或导出完整 CSV 台账。", "可筛选样本池")
        + (f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;"><strong style="font-size:12px;color:var(--muted);">高频主营产品标签：</strong>{tag_badges}</div>' if tag_badges else "")
        + '<div class="filter-bar">'
        + '<input id="poolKw" type="text" placeholder="搜索经销商名称、省市或主营产品..." oninput="filterScenarioTable(\'poolKw\',\'poolBody\',\'poolCap\',4)" style="min-width:240px;">'
        + '<select id="poolCap" onchange="filterScenarioTable(\'poolKw\',\'poolBody\',\'poolCap\',4)">'
        + '<option value="">全部资本档位</option><option value="亿">亿元级</option><option value="万">万元级</option></select>'
        + f'<span class="v2-badge" id="poolBody_cnt">当前显示 {min(len(pool_records), fold_limit)} 条</span>'
        + fold_btn
        + '</div>'
        + (
            '<div class="tbl-wrap"><table id="tblPool"><thead><tr>'
            '<th>#</th><th>渠道/经销商名称</th><th>名称地域前缀</th><th>成立时间与年限</th><th>注册资本</th><th>主营产品（公开标签）</th>'
            f'</tr></thead><tbody id="poolBody">{"".join(pool_trs)}</tbody></table></div>'
            if pool_trs
            else '<div class="empty-note">当前条件下未检索到渠道样本记录。</div>'
        )
        + '</section>'
    )

    dual_inner = render_risk_dual_track_html(dual)
    dual_sec = (
        '<section class="v2-sec" id="v2-risk-dual">'
        + _sec_head("03", "风险时效分层（Top 候选商当前存续/近12月 vs 历史已结）", "现有司法记录按当前有效状态、近12个月和更早时间分别列示。", "近期及历史记录")
        + dual_inner
        + '</section>'
    ) if dual_inner else ""

    body_parts = [
        _render_exec_strip(m.get("executive_highlights") or [], gen_date, "渠道寻源主要发现"),
        _render_kpis(payload.get("metrics") or []),
        _render_caliber_section(m.get("caliber_formal") or {}, "01"),
        dual_sec,
        '<section class="v2-sec" id="sec-charts">'
        + _sec_head("图谱", "渠道池地域、资金实力、年限与评分可视化", "离线预渲染矢量图表，支持交互悬停与 A4 打印排版。", "结构全景")
        + _render_charts_grid(m.get("charts") or [])
        + '</section>',
        shortlist_sec,
        pool_sec,
        _render_glossary_section(SCENARIO_GLOSSARY["search"], kw, "渠道寻源与经销商筛选", gen_date),
    ]
    nav = [
        ("#v2-exec", "主要发现"),
        ("#v2-caliber", "口径与边界"),
        ("#v2-issues", "数据清洗"),
        ("#sec-charts", "分布图表"),
        ("#sec-shortlist", "Top候选评分"),
        ("#sec-pool", "完整样本池"),
        ("#v2-glossary", "术语注释"),
    ]
    return _html_shell(
        title=f"{kw} · 渠道寻源与经销商筛选看板",
        hero_title=f"{kw} · 渠道寻源与经销商筛选看板",
        hero_pill="渠道寻源与准入初筛",
        hero_sub=f"公开渠道总池 {total_display} ｜ 采样清洗 {len(pool_records)} 家 ｜ 深度核查 {len(shortlist)} 家（优先接洽 {kpis.get('priority_count', 0)} 家 · 当前或近12个月有司法记录 {kpis.get('current_risk_count', 0)} 家）",
        nav_links=nav,
        body_sections="\n".join(p for p in body_parts if p),
        csv_table_id="tblShortlist" if sl_rows else "tblPool",
        csv_filename=f"{kw}_经销商寻源评分名单.csv",
    )


def render_supply_audit_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("supply_audit") or {}
    ent = str(m.get("enterprise") or (payload.get("subject") or {}).get("enterprise") or "目标企业")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    kpis = m.get("kpis") or {}
    dual = payload.get("risk_dual_track") or m.get("target_risk_dual") or {}
    probes = list(m.get("counterparty_probes") or [])
    top_custs = list(m.get("all_customers") or [])
    all_supps = list(m.get("all_suppliers") or [])
    dual_roles = list(m.get("dual_role_alerts") or [])

    def _sev_pill(sev: str) -> str:
        if sev == "高关注":
            return '<span class="pill pill-risk">高关注</span>'
        if sev == "中关注":
            return '<span class="pill pill-warn">中关注</span>'
        if sev == "仅存历史记录":
            return '<span class="pill pill-hist">仅存历史记录</span>'
        return '<span class="pill pill-ok">正常参考</span>'

    # Target risk dual track
    dual_inner = render_risk_dual_track_html(dual)
    dual_sec = (
        '<section class="v2-sec" id="v2-risk-dual">'
        + _sec_head("03", "目标企业自身司法风险时效分层（当前存续/近12月 vs 历史已结）", "按当前有效状态和发生时间查看司法记录。", "企业司法记录")
        + dual_inner
        + '</section>'
    ) if dual_inner else ""

    # Counterparty deep risk table
    cp_rows = "".join(
        f'<tr><td><strong>{_esc(x.get("name"))}</strong></td>'
        f'<td><span class="pill pill-info">{_esc(x.get("role"))}</span></td>'
        f'<td><strong>{_esc(x.get("cooperation_times", 1))} 次</strong><div style="font-size:11px;color:var(--muted);">{_esc(x.get("amount_display", "-"))}</div></td>'
        f'<td>{_esc(x.get("legal_rep"))}<div style="font-size:11px;color:var(--muted);">{_esc(x.get("oper_status", "-"))}</div></td>'
        f'<td>{_esc(x.get("related_party_clues"))}</td>'
        f'<td>{_esc(x.get("current_risk_flags"))}</td>'
        f'<td style="color:var(--muted);">{_esc(x.get("historical_risk_flags"))}</td>'
        f'<td>{_sev_pill(str(x.get("severity") or "-"))}</td></tr>'
        for x in probes
    )
    probe_sec = (
        '<section class="v2-sec" id="sec-probes">'
        + _sec_head("04", f"核心上下游客商关联与近期及历史司法记录核查（Top {len(probes)} 重点客商）", "覆盖高频核心下游客户与关键上游供应商，核查隐性股权/高管关联及当前(近12月) vs 历史(12月前)涉诉风险。", "主要客户和供应商核查")
        + (
            '<div class="tbl-wrap"><table id="tblProbes"><thead><tr>'
            '<th>客商主体</th><th>供应链角色</th><th>合作频次/披露额</th><th>法人/状态</th>'
            '<th>隐性股权/高管关联</th><th>当前存续/近12月风险</th><th>历史已结(12月前)</th><th>关注等级</th>'
            f'</tr></thead><tbody>{cp_rows}</tbody></table></div>'
            if cp_rows
            else '<div class="empty-note">本次未返回核心客商穿透记录。</div>'
        )
        + '</section>'
    )

    # Dual-role overlap section (0 empty tbody guarantee!)
    if dual_roles:
        dr_rows = "".join(
            f'<tr><td><strong>{_esc(d["partner"])}</strong></td><td>{_esc(d["customer_detail"])}</td>'
            f'<td>{_esc(d["supplier_detail"])}</td><td><span class="pill pill-risk">{_esc(d["alert_level"])}</span></td><td>{_esc(d["note"])}</td></tr>'
            for d in dual_roles
        )
        dual_role_block = (
            '<div class="tbl-wrap"><table><thead><tr><th>双角色主体</th><th>下游客户线索</th><th>上游供应商线索</th><th>预警等级</th><th>核查建议</th></tr></thead>'
            f'<tbody>{dr_rows}</tbody></table></div>'
        )
    else:
        dual_role_block = (
            f'<div class="empty-note"><strong>双角色同体核查结论：</strong>在当前采集的 {len(top_custs)} 家下游客户与 {len(all_supps)} 家上游供应商名录中，'
            '<strong>检出客商同体（既是客户又是供应商）0 家</strong>，上下游主体边界清晰，暂未发现公开循环贸易或双向走账线索。</div>'
        )

    # Customers sticky table with filter + fold
    fold_c = 25
    c_trs = []
    for idx, c in enumerate(top_custs, 1):
        extra = ' class="row-extra"' if idx > fold_c else ""
        ag_badge = '<span class="pill pill-warn">招采/贸易代理</span>' if c.get("is_agency") else f'<span class="pill pill-info">{_esc(c.get("sector"))}</span>'
        c_trs.append(
            f'<tr{extra}><td>{idx}</td><td><strong>{_esc(c["name"])}</strong></td>'
            f'<td>{ag_badge}</td><td><strong>{int(c["cooperation_times"])} 次</strong></td>'
            f'<td>{_esc(c["amount_display"])}</td><td>{_esc(c["province"])}</td>'
            f'<td>{_esc(c["latest_date"])}</td><td>{_esc(c["bidding_title"])}</td></tr>'
        )
    fold_c_btn = (
        f'<button class="btn-mini" type="button" data-open="0" data-total="{len(top_custs)}" data-limit="{fold_c}" '
        f'onclick="toggleFoldRows(\'custBody\', this)">展开全部 {len(top_custs)} 条</button>'
        if len(top_custs) > fold_c else ""
    )
    cust_sec = (
        '<section class="v2-sec" id="sec-customers">'
        + _sec_head("05", f"下游客户合作粘性台账（纳入分析 {len(top_custs)} 家）", f"复购率约 {kpis.get('customer_repeat_pct', 0)}% · Top5 频次集中度 {kpis.get('customer_top5_freq_share', '-')} · 已单列标识招采/贸易代理机构。", "客户粘性排行")
        + '<div class="filter-bar">'
        + '<input id="custKw" type="text" placeholder="搜索客户名称、省份或项目标题..." oninput="filterScenarioTable(\'custKw\',\'custBody\',\'custSec\',2)" style="min-width:240px;">'
        + '<select id="custSec" onchange="filterScenarioTable(\'custKw\',\'custBody\',\'custSec\',2)">'
        + '<option value="">全部机构类型</option><option value="医疗卫生">医疗卫生机构</option><option value="代理">招采/贸易代理</option><option value="高校">高校科研院所</option><option value="政府">政府与公共机构</option><option value="企业">企业及其他</option></select>'
        + f'<span class="v2-badge" id="custBody_cnt">当前显示 {min(len(top_custs), fold_c)} 条</span>'
        + fold_c_btn
        + '</div>'
        + (
            '<div class="tbl-wrap"><table id="tblCustomers"><thead><tr>'
            '<th>#</th><th>客户名称</th><th>机构类型</th><th>合作频次</th><th>披露合同额</th><th>省份</th><th>最近合作</th><th>代表项目/标的</th>'
            f'</tr></thead><tbody id="custBody">{"".join(c_trs)}</tbody></table></div>'
            if c_trs else '<div class="empty-note">当前未返回下游客户明细。</div>'
        )
        + '</section>'
    )

    # Full suppliers table
    s_trs = [
        f'<tr><td>{idx}</td><td><strong>{_esc(s["name"])}</strong></td><td><strong>{int(s["cooperation_times"])} 次</strong></td>'
        f'<td>{_esc(s["amount_display"])}</td><td>{_esc(s["province"])}</td><td>{_esc(s["latest_date"])}</td><td>{_esc(s["subjects"])}</td></tr>'
        for idx, s in enumerate(all_supps, 1)
    ]
    supp_sec = (
        '<section class="v2-sec" id="sec-suppliers">'
        + _sec_head("06", f"上游供应商全量名录与客商同体检查（{len(all_supps)} / {int(kpis.get('supplier_total') or 0)} 家）", "完整采集全部公开上游供应商，核查供货频次、地域来源及双角色重合风险。", "上游全量台账")
        + dual_role_block
        + '<div style="height:12px;"></div>'
        + (
            '<div class="tbl-wrap"><table id="tblSuppliers"><thead><tr>'
            '<th>#</th><th>上游供应商名称</th><th>合作频次</th><th>披露金额</th><th>省份</th><th>最近合作</th><th>供应标的/项目</th>'
            f'</tr></thead><tbody>{"".join(s_trs)}</tbody></table></div>'
            if s_trs else '<div class="empty-note">当前未返回公开上游供应商明细。</div>'
        )
        + '</section>'
    )

    body_parts = [
        _render_exec_strip(m.get("executive_highlights") or [], gen_date, "供应链核查主要发现"),
        _render_kpis(payload.get("metrics") or []),
        _render_caliber_section(m.get("caliber_formal") or {}, "01"),
        dual_sec,
        '<section class="v2-sec" id="sec-charts">'
        + _sec_head("图谱", "客户粘性、机构类型与全国省份布局可视化", "离线预渲染矢量图表，支持交互查看与 A4 打印排版。", "网络结构全景")
        + _render_charts_grid(m.get("charts") or [])
        + '</section>',
        probe_sec,
        cust_sec,
        supp_sec,
        _render_glossary_section(SCENARIO_GLOSSARY["supply_audit"], ent, "供应链及主要客商核查", gen_date),
    ]
    nav = [
        ("#v2-exec", "主要发现"),
        ("#v2-caliber", "口径与边界"),
        ("#v2-risk-dual", "目标企业司法记录"),
        ("#sec-charts", "结构图表"),
        ("#sec-probes", "客商司法记录"),
        ("#sec-customers", "下游客户粘性"),
        ("#sec-suppliers", "上游全量名录"),
        ("#v2-glossary", "术语注释"),
    ]
    return _html_shell(
        title=f"{ent} · 供应链及交易风险核查看板",
        hero_title=f"{ent} · 供应链及交易风险核查看板",
        hero_pill="供应链及交易风险核查",
        hero_sub=f"纳入分析的下游客户 {len(top_custs)} 家（复购约 {kpis.get('customer_repeat_pct', 0)}%）｜ 上游全量 {len(all_supps)}/{int(kpis.get('supplier_total') or 0)} 家 ｜ Top {len(probes)} 客商近期及历史风险核查",
        nav_links=nav,
        body_sections="\n".join(p for p in body_parts if p),
        csv_table_id="tblCustomers" if c_trs else "tblSuppliers",
        csv_filename=f"{ent}_供应链深度审计台账.csv",
    )


def render_compare_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("channel_compare") or {}
    sname = str(m.get("subject_name") or "竞品供应链对标")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    comps = list(m.get("enterprises") or [])
    overlaps = list(m.get("overlapping_customers") or [])
    ov_supps = list(m.get("overlapping_suppliers") or [])
    exclusives = list(m.get("exclusive_customers") or [])
    exclusive_total = (m.get("kpis") or {}).get("exclusive_high_freq_count", len(exclusives))
    dual = payload.get("risk_dual_track") or {}

    def _risk_pill(verdict: str) -> str:
        if "高风险" in verdict:
            return f'<span class="pill pill-risk">{_esc(verdict)}</span>'
        if "中度" in verdict:
            return f'<span class="pill pill-warn">{_esc(verdict)}</span>'
        if "历史" in verdict:
            return f'<span class="pill pill-hist">{_esc(verdict)}</span>'
        return f'<span class="pill pill-ok">{_esc(verdict)}</span>'

    # Head-to-head comparison matrix
    cmp_rows = "".join(
        f'<tr><td><strong>{_esc(c["name"])}</strong><div style="font-size:11px;color:var(--muted);">{_esc(c["hq_province"])} · 注册资本 {_esc(c["reg_capital"])}</div></td>'
        f'<td>{c["customer_sampled"]:,} 家</td>'
        f'<td><strong>{c["supplier_sampled"]:,} 家</strong></td>'
        f'<td><strong>约 {c["repeat_pct"]}%</strong>（{c["repeat_count"]} 家）</td>'
        f'<td>均 {c["avg_coop"]} 次 / 最高 {c["max_coop"]} 次</td>'
        f'<td>{_esc(c["disclosed_amt_display"])}</td>'
        f'<td><strong>{c["province_count"]} 省</strong><div style="font-size:11px;color:var(--muted);">{_esc(c["top_provinces"])}</div></td>'
        f'<td>{_risk_pill(str(c["risk_verdict"]))}<div style="font-size:11px;color:var(--muted);margin-top:2px;">当前：{_esc(c["current_risk_flags"])}</div></td></tr>'
        for c in comps
    )
    matrix_sec = (
        '<section class="v2-sec" id="sec-matrix">'
        + _sec_head("04", "竞品供应链核心指标横向对照矩阵", "一屏对比上下游规模、复购粘性、全国省市覆盖广度与近期及历史司法记录。", "全景横向对比")
        + (
            '<div class="tbl-wrap"><table id="tblMatrix"><thead><tr>'
            '<th>对标企业</th><th>纳入下游客户</th><th>纳入上游供应商</th><th>复购率(≥2次)</th>'
            '<th>合作频次(均/最高)</th><th>样本披露金额</th><th>全国覆盖省市</th><th>司法记录摘要</th>'
            f'</tr></thead><tbody>{cmp_rows}</tbody></table></div>'
            if cmp_rows else '<div class="empty-note">当前未返回对标企业汇总数据。</div>'
        )
        + '</section>'
    )

    # Overlapping customers & suppliers
    def _ov_badge(o: Mapping[str, Any]) -> str:
        if o.get("is_agency"):
            return '<span class="pill pill-warn">招采/贸易代理</span>'
        return f'<span class="pill pill-info">{_esc(o.get("sector"))}</span>'

    ov_c_rows = "".join(
        f'<tr><td>{idx}</td><td><strong>{_esc(o["customer"])}</strong></td>'
        f'<td>{_ov_badge(o)}</td>'
        f'<td>{_esc(o["province"])}</td><td>{_esc(o["breakdown_display"])}</td>'
        f'<td><span class="pill pill-ok">{_esc(o["leader"])}</span></td><td>{_esc(o["latest_date"])}</td></tr>'
        for idx, o in enumerate(overlaps, 1)
    )
    if ov_supps:
        ov_s_block = (
            '<div class="tbl-wrap" style="margin-top:12px;"><table><thead><tr><th>重合上游供应商</th><th>省份</th><th>各方合作频次</th><th>供应标的</th></tr></thead><tbody>'
            + "".join(
                f'<tr><td><strong>{_esc(s["supplier"])}</strong></td><td>{_esc(s["province"])}</td><td>{_esc(s["breakdown_display"])}</td><td>{_esc(s["subjects"])}</td></tr>'
                for s in ov_supps
            )
            + '</tbody></table></div>'
        )
    else:
        supp_counts = " vs ".join(f"{c['short_name']} {c['supplier_sampled']} 家" for c in comps)
        ov_s_block = (
            f'<div class="empty-note" style="margin-top:12px;"><strong>上游供应商交叉核查结论：</strong>在当前保存的供应商记录（{supp_counts}）中，'
            '<strong>检出重合上游供应商 0 家</strong>。</div>'
        )

    overlap_sec = (
        '<section class="v2-sec" id="sec-overlap">'
        + _sec_head("05", f"共同客户（{len(overlaps)} 家）与上游供应商交集核查（{len(ov_supps)} 家）", "核对客户与供应商是否同时出现在多家企业的公开合作记录中。", "公开合作记录")
        + (
            '<div class="tbl-wrap"><table id="tblOverlap"><thead><tr>'
            '<th>#</th><th>共同客户</th><th>机构类型</th><th>省份</th><th>各方公开合作频次与披露额</th><th>记录次数最多的一方</th><th>最近合作</th>'
            f'</tr></thead><tbody>{ov_c_rows}</tbody></table></div>'
            if ov_c_rows
            else '<div class="empty-note">已纳入的公开客户记录中暂未发现共同客户。</div>'
        )
        + ov_s_block
        + '</section>'
    )

    # Exclusive high-frequency customers
    fold_ex = 20
    ex_trs = []
    for idx, e in enumerate(exclusives, 1):
        extra = ' class="row-extra"' if idx > fold_ex else ""
        ex_trs.append(
            f'<tr{extra}><td>{idx}</td><td><span class="pill pill-info">{_esc(e["owner"])}</span></td>'
            f'<td><strong>{_esc(e["customer"])}</strong></td><td>{_esc(e["sector"])}</td>'
            f'<td>{_esc(e["province"])}</td><td><strong>{int(e["cooperation_times"])} 次</strong></td>'
            f'<td>{_esc(e["amount_display"])}</td><td>{_esc(e["latest_date"])}</td></tr>'
        )
    owner_opts = "".join(f'<option value="{_esc(c["short_name"])}">{_esc(c["short_name"])}</option>' for c in comps)
    fold_ex_btn = (
        f'<button class="btn-mini" type="button" data-open="0" data-total="{len(exclusives)}" data-limit="{fold_ex}" '
        f'onclick="toggleFoldRows(\'exBody\', this)">展开全部 {len(exclusives)} 条</button>'
        if len(exclusives) > fold_ex else ""
    )
    excl_sec = (
        '<section class="v2-sec" id="sec-exclusive">'
        + _sec_head("06", f"样本中仅单方可见的重复合作客户（{exclusive_total} 家）", f"在单方公开记录中出现两次及以上合作且未见于对手样本。本表列出 {len(exclusives)} 家。", "单方样本客户")
        + '<div class="filter-bar">'
        + '<input id="exKw" type="text" placeholder="搜索客户名称或省份..." oninput="filterScenarioTable(\'exKw\',\'exBody\',\'exOwner\',1)" style="min-width:240px;">'
        + f'<select id="exOwner" onchange="filterScenarioTable(\'exKw\',\'exBody\',\'exOwner\',1)"><option value="">全部主导方</option>{owner_opts}</select>'
        + f'<span class="v2-badge" id="exBody_cnt">当前显示 {min(len(exclusives), fold_ex)} 条</span>'
        + fold_ex_btn
        + '</div>'
        + (
            '<div class="tbl-wrap"><table id="tblExclusive"><thead><tr>'
            '<th>#</th><th>主导方</th><th>客户名称</th><th>机构类型</th><th>省份</th><th>合作频次</th><th>披露额</th><th>最近合作</th>'
            f'</tr></thead><tbody id="exBody">{"".join(ex_trs)}</tbody></table></div>'
            if ex_trs else '<div class="empty-note">当前样本未检出只出现在单方且存在两次及以上合作记录的客户。</div>'
        )
        + '</section>'
    )

    dual_inner = render_risk_dual_track_html(dual)
    dual_sec = (
        '<section class="v2-sec" id="v2-risk-dual">'
        + _sec_head("03", "对标企业司法风险时效分层对比（当前存续/近12月 vs 历史已结）", "以统一近12个月时间切分点横向比较各方实时风险压力与历史涉诉包袱。", "近期与历史风险记录对照")
        + dual_inner
        + '</section>'
    ) if dual_inner else ""

    body_parts = [
        _render_exec_strip(m.get("executive_highlights") or [], gen_date, "竞品供应链对标主要发现"),
        _render_kpis(payload.get("metrics") or []),
        _render_caliber_section(m.get("caliber_formal") or {}, "01"),
        dual_sec,
        '<section class="v2-sec" id="sec-charts">'
        + _sec_head("图谱", "地区分布、重复合作与司法记录对比", "离线预渲染矢量图表，直观对比双方渠道腹地与风险结构。", "四维对照图")
        + _render_charts_grid(m.get("charts") or [])
        + '</section>',
        matrix_sec,
        overlap_sec,
        excl_sec,
        _render_glossary_section([(term.replace("正面重合客户", "共同客户"), definition) for term, definition in SCENARIO_GLOSSARY["compare"]], sname, "竞品供应链与渠道对标", gen_date),
    ]
    nav = [
        ("#v2-exec", "主要发现"),
        ("#v2-caliber", "口径与边界"),
        ("#v2-risk-dual", "近期及历史风险"),
        ("#sec-charts", "对照图表"),
        ("#sec-matrix", "核心矩阵"),
        ("#sec-overlap", "重合客商"),
        ("#sec-exclusive", "单方样本客户"),
        ("#v2-glossary", "术语注释"),
    ]
    return _html_shell(
        title=f"{sname} · 竞品供应链与渠道对标看板",
        hero_title=f"{sname} · 竞品供应链与渠道对标看板",
        hero_pill="竞品供应链横向对标",
        hero_sub=f"对标企业 {len(comps)} 家 ｜ 重合客户 {len(overlaps)} 家 ｜ 重合供应商 {len(ov_supps)} 家 ｜ 仅单方样本可见的重复合作客户 {exclusive_total} 家",
        nav_links=nav,
        body_sections="\n".join(p for p in body_parts if p),
        csv_table_id="tblOverlap" if ov_c_rows else "tblMatrix",
        csv_filename=f"{sname}_竞品供应链对标台账.csv",
    )


# --------------------------------------------------------------------------- #
# 2. Multi-sheet Excel Workbooks (`search`, `supply_audit`, `compare`)
# --------------------------------------------------------------------------- #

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


def _lines_est(text: str, width: float) -> int:
    if not text:
        return 1
    usable = max(8.0, width - 2.5)
    return max(1, sum(max(1, math.ceil((_vw(ln) * 1.08) / usable)) for ln in str(text).split("\n")))


def _xl_banner(ws: Any, max_col: int, title: str, subtitle: str) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(1, 1, sanitize_scope_copy(title)).font = _TITLE_FONT
    ws.cell(2, 1, sanitize_scope_copy(subtitle)).font = _MUTED_FONT
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 24
    ws.freeze_panes = "A5"
    return 4


def _xl_table(
    ws: Any,
    start_row: int,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    widths: Sequence[float],
    *,
    wrap_cols: Optional[set[int]] = None,
    center_cols: Optional[set[int]] = None,
) -> int:
    wrap_cols = wrap_cols or set()
    center_cols = center_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), 1):
        ws.column_dimensions[get_column_letter(idx)].width = w
        c = ws.cell(start_row, idx, h)
        c.fill = _NAVY_FILL
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER
    if not rows:
        ws.merge_cells(start_row=start_row + 1, start_column=1, end_row=start_row + 1, end_column=len(headers))
        c = ws.cell(start_row + 1, 1, "当前未检出对应记录。")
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
        for c_i, val in enumerate(row, 1):
            v = sanitize_scope_copy(val) if isinstance(val, str) else (val if val not in (None, "") else "-")
            cell = ws.cell(cur, c_i, v)
            cell.fill = _ZEBRA_FILL if zebra else _WHITE_FILL
            cell.font = _BOLD_FONT if c_i == 1 else _BODY_FONT
            horiz = "center" if c_i in center_cols else ("right" if isinstance(val, (int, float)) else "left")
            cell.alignment = Alignment(horizontal=horiz, vertical="top" if c_i in wrap_cols else "center", wrap_text=(c_i in wrap_cols))
            cell.border = _BORDER
            if c_i in wrap_cols:
                max_ln = max(max_ln, _lines_est(str(cell.value), widths[c_i - 1]))
        ws.row_dimensions[cur].height = max(22, min(110, max_ln * 15 + 8))
        cur += 1
    return cur + 1


def _channel_excel_copy(value: Any) -> str:
    text = str(value if value is not None else "-")
    for old, new in (
        ("多页采样清洗有效渠道", "查阅多页名录后保留"),
        ("（总池 ", "（公开检索结果 "),
        ("按企业名称地域前缀识别，头部聚集省市为 ", "按企业名称中的地名归类，样本较多的省市为"),
        ("多页去重清洗后用于结构分析的样本规模", "企业去重后的样本数"),
        ("全国公开渠道池", "全国公开检索结果"),
        ("公开检索命中总量", "公开查询结果数"),
        ("公开检索总池", "公开检索结果"),
        ("本次分页采样并清洗有效渠道", "本次保留样本"),
        ("排名前 ", "前 "),
        ("候选渠道执行工商资质、规模同行基准与近期及历史司法记录核查", "候选企业核对工商、同行注册资本和公开司法记录"),
        ("候选池总盘", "查询范围"),
        ("寻源短名单", "候选经销商"),
        ("近期及历史风险排雷", "近期及历史司法记录"),
        ("品类生态特征", "主营产品"),
        ("主营标签共现", "公开主营产品共涉及"),
        ("样本渠道高频共现主营产品包括", "样本常见的主营产品有"),
        ("老牌渠道", "渠道商"),
        ("老牌占比", "企业占比"),
        ("本次采样清洗渠道", "本次纳入的候选企业"),
        ("深度核查候选商", "已核查候选企业"),
        ("注册资本较厚(约", "注册资本(约"),
        ("主营高度契合", "相关主营产品"),
        ("上游供应商全量采集", "查得上游供应商"),
        ("下游客户分页采集并清洗", "纳入下游客户"),
        ("融合企业经营关系图谱去重归并", "按公开经营关系记录去重"),
        ("核心上下游客商", "家主要客户和供应商"),
        ("执行当前及近12个月的司法记录和历史记录与隐性关联核查", "查阅公开司法记录和股权、人员关系"),
        ("并对 Top ", "另核查 "),
        ("与目标主体自身查阅", "及目标企业的"),
        ("清洗有效样本", "纳入样本"),
        ("公开池", "公开检索结果"),
        ("双角色重合客商", "同时为客户和供应商的企业"),
        ("同时为客户与供应商的同体预警主体", "同一企业在客户和供应商名录均有记录"),
        ("Top客商当前风险", "主要客商的当前及近期司法记录"),
    ):
        text = text.replace(old, new)
    return re.sub(r"Top (\d+) 深度核查", r"核查 \1 家候选企业", text)


def build_search_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    m = (payload.get("core_analysis") or {}).get("channel_sourcing") or {}
    kw = str(m.get("keyword") or "渠道寻源")
    wb = openpyxl.Workbook()

    ws1 = wb.active
    ws1.title = "寻源总览与主要发现"
    scope = _channel_excel_copy((m.get("caliber_formal") or {}).get("data_scope") or "")
    if m.get("requested_channel_trade_type") in {"内贸", "外贸"}:
        scope += "样本的内外贸归类待逐家核验。"
    r = _xl_banner(ws1, 3, f"{kw} · 渠道寻源与经销商筛选总览", scope)
    m_rows = [[_channel_excel_copy(x.get("label")), x.get("value"), _channel_excel_copy(x.get("hint"))] for x in (payload.get("metrics") or [])]
    r = _xl_table(ws1, r, ["核心指标", "统计值", "口径说明"], m_rows, [26, 24, 56], wrap_cols={3}, center_cols={2})
    hl_rows = [
        [_channel_excel_copy(c.get("tag")), _channel_excel_copy(c.get("title")), _channel_excel_copy(c.get("body"))]
        for c in (m.get("executive_highlights") or [])
    ]
    _xl_table(ws1, r, ["事项", "主要发现", "查得结果"], hl_rows, [22, 36, 64], wrap_cols={1, 2, 3})

    ws2 = wb.create_sheet("候选经销商评分")
    r = _xl_banner(ws2, 10, f"{kw} · 候选经销商核查与评分", "按工商登记、同行注册资本和公开司法记录评分。签约前请核验品牌授权与履约条件。")
    sl_rows = [
        [
            idx, x["name"], f"{x.get('province', '-')}/{x.get('city', '-')}", x.get("reg_capital"),
            x.get("found_time"), x.get("peer_capital_scope"), x.get("current_risk_flags"),
            x.get("historical_risk_flags"), int(x.get("score") or 0), f"{_channel_tier_label(x.get('tier'))}（{_channel_excel_copy(x.get('reason_summary'))}）",
        ]
        for idx, x in enumerate(m.get("shortlist") or [], 1)
    ]
    _xl_table(
        ws2, r,
        ["排名", "经销商名称", "工商注册地", "注册资本", "成立时间", "同行资本区间", "当前存续/近12月风险", "历史记录(12月前)", "推算评分", "跟进建议与依据"],
        sl_rows, [7, 30, 16, 16, 13, 14, 24, 22, 10, 36],
        wrap_cols={2, 7, 8, 10}, center_cols={1, 5, 6, 9},
    )

    ws3 = wb.create_sheet("地区、资本及成立年限")
    r = _xl_banner(ws3, 4, f"{kw} · 候选企业地区、注册资本与成立年限", "以下统计以去重后的候选企业为范围。")
    r = _xl_table(ws3, r, ["地域前缀(省市)", "样本家数", "说明", "口径"], [[x["province"], x["count"], "根据企业名称中的地名归类", "样本统计"] for x in (m.get("province_distribution") or [])], [20, 14, 34, 16], center_cols={2, 4})
    r = _xl_table(ws3, r, ["注册资本档位", "样本家数", "成立年限档位", "样本家数"], [
        [
            (m.get("capital_distribution") or [])[i]["bucket"] if i < len(m.get("capital_distribution") or []) else "-",
            (m.get("capital_distribution") or [])[i]["count"] if i < len(m.get("capital_distribution") or []) else "-",
            (m.get("age_distribution") or [])[i]["bucket"] if i < len(m.get("age_distribution") or []) else "-",
            (m.get("age_distribution") or [])[i]["count"] if i < len(m.get("age_distribution") or []) else "-",
        ]
        for i in range(max(len(m.get("capital_distribution") or []), len(m.get("age_distribution") or [])))
    ], [22, 14, 22, 14], center_cols={2, 4})

    ws4 = wb.create_sheet("候选渠道企业明细")
    r = _xl_banner(ws4, 6, f"{kw} · 候选企业明细", "同一企业仅列一次。地区按企业名称识别。")
    p_rows = [[i, x["name"], x["inferred_province"], x["found_time"], x["reg_capital"], x["main_products"]] for i, x in enumerate(m.get("pool_records") or [], 1)]
    _xl_table(ws4, r, ["#", "企业名称", "名称地域前缀", "成立时间", "注册资本", "主营产品（公开标签）"], p_rows, [7, 34, 15, 13, 18, 48], wrap_cols={2, 6}, center_cols={1, 3, 4})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


def build_supply_audit_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    m = (payload.get("core_analysis") or {}).get("supply_audit") or {}
    ent = str(m.get("enterprise") or "目标企业")
    wb = openpyxl.Workbook()

    ws1 = wb.active
    ws1.title = "供应链审计总览"
    r = _xl_banner(ws1, 3, f"{ent} · 供应链核查总览", _channel_excel_copy((m.get("caliber_formal") or {}).get("data_scope") or ""))
    r = _xl_table(ws1, r, ["核心指标", "统计值", "口径说明"], [[_channel_excel_copy(x.get("label")), x.get("value"), _channel_excel_copy(x.get("hint"))] for x in (payload.get("metrics") or [])], [26, 24, 56], wrap_cols={3}, center_cols={2})
    dual = payload.get("risk_dual_track") or {}
    cur_txt = "；".join(str(x.get("label") or "") for x in (dual.get("current_items") or [])[:5]) or "本次查询未见近12个月新增记录"
    hist_txt = "；".join(str(x.get("label") or "") for x in (dual.get("historical_items") or [])[:5]) or "本次查询未见历史记录"
    _xl_table(ws1, r, ["司法记录期间", "核查结果", "明细摘要"], [
        ["目标企业当前/近12月风险", str(dual.get("verdict") or "-"), cur_txt],
        ["目标企业12个月前历史记录", f"日期分界 {dual.get('cutoff_date', '-')}", hist_txt],
    ], [26, 36, 56], wrap_cols={2, 3})

    ws2 = wb.create_sheet("下游客户与合作次数")
    r = _xl_banner(ws2, 8, f"{ent} · 下游客户及合作次数", "按公开合作次数及披露合同额降序排列。机构类型列标注采购或贸易代理。")
    c_rows = [[i, c["name"], c["sector"], int(c["cooperation_times"]), c["amount_display"], c["province"], c["latest_date"], c["bidding_title"]] for i, c in enumerate(m.get("all_customers") or [], 1)]
    _xl_table(ws2, r, ["#", "客户名称", "机构类型", "合作频次", "披露合同额", "省份", "最近合作", "代表项目/标的"], c_rows, [7, 34, 18, 11, 16, 11, 13, 44], wrap_cols={2, 8}, center_cols={1, 3, 4, 6, 7})

    ws3 = wb.create_sheet("上游供应商名录")
    r = _xl_banner(ws3, 7, f"{ent} · 已查得的上游供应商", "根据本次查得的公开记录整理，重复企业只列一次。")
    s_rows = [[i, s["name"], int(s["cooperation_times"]), s["amount_display"], s["province"], s["latest_date"], s["subjects"]] for i, s in enumerate(m.get("all_suppliers") or [], 1)]
    _xl_table(ws3, r, ["#", "供应商名称", "合作频次", "披露金额", "省份", "最近合作", "供应标的/项目"], s_rows, [7, 36, 11, 16, 12, 13, 44], wrap_cols={2, 7}, center_cols={1, 3, 5, 6})

    ws4 = wb.create_sheet("主要客商关联及司法记录")
    r = _xl_banner(ws4, 8, f"{ent} · 主要客商股权、人员及司法记录", "分别列出当前仍有效或近12个月新增的事项，以及12个月前的历史记录。")
    p_rows = [[p.get("name"), p.get("role"), p.get("cooperation_times", 1), p.get("legal_rep"), p.get("related_party_clues"), p.get("current_risk_flags"), p.get("historical_risk_flags"), p.get("severity")] for p in (m.get("counterparty_probes") or [])]
    _xl_table(ws4, r, ["客商主体", "角色", "合作频次", "法定代表人", "股权及高管关联", "当前存续/近12月风险", "历史记录(12月前)", "关注等级"], p_rows, [30, 14, 10, 13, 30, 26, 24, 14], wrap_cols={1, 5, 6, 7}, center_cols={2, 3, 4, 8})

    ws5 = wb.create_sheet("地区分布与客户合作次数")
    r = _xl_banner(ws5, 4, f"{ent} · 省份分布与客户合作次数", "按登记省份统计客户和供应商。合作次数以公开记录为准。")
    r = _xl_table(ws5, r, ["省/直辖市", "下游客户数", "上游供应商数", "合计客商数"], [[p["province"], p["customers"], p["suppliers"], p["total"]] for p in (m.get("province_matrix") or [])], [18, 14, 14, 14], center_cols={2, 3, 4})
    _xl_table(ws5, r, ["合作次数区间", "客户家数", "样本占比(推算)", "说明"], [[t["tier"], t["count"], f"约 {t['share_pct']}%", "按公开合作次数分组"] for t in (m.get("stickiness_tiers") or [])], [22, 14, 16, 36], center_cols={2, 3})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


def build_compare_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    m = (payload.get("core_analysis") or {}).get("channel_compare") or {}
    sname = str(m.get("subject_name") or "竞品供应链对标")
    comps = list(m.get("enterprises") or [])
    wb = openpyxl.Workbook()

    ws1 = wb.active
    ws1.title = "竞品供应链总览对比"
    r = _xl_banner(ws1, 9, f"{sname} · 竞品供应链与渠道横向对标总览", (m.get("caliber_formal") or {}).get("data_scope") or "")
    c_rows = [
        [
            c["name"], f"{c['customer_sampled']:,} 家", f"{c['supplier_sampled']:,} 家",
            f"约 {c['repeat_pct']}%", f"均 {c['avg_coop']} / 高 {c['max_coop']}", c["disclosed_amt_display"],
            f"{c['province_count']} 省（{c['top_provinces']}）", c["current_risk_flags"], c["historical_risk_flags"],
        ]
        for c in comps
    ]
    _xl_table(
        ws1, r,
        ["对标企业", "纳入下游客户", "纳入上游供应商", "复购率(≥2次)", "合作频次(均/高)", "样本披露额", "全国省市覆盖", "当前/近12月风险", "历史记录(12月前)"],
        c_rows, [30, 16, 15, 13, 15, 16, 26, 24, 24],
        wrap_cols={1, 7, 8, 9}, center_cols={2, 3, 4, 5},
    )

    ws2 = wb.create_sheet("共同客户")
    r = _xl_banner(ws2, 7, f"{sname} · 正面重合客户交集明细", "已纳入记录中出现的共同客户，含各方公开合作频次。")
    ov_rows = [[i, o["customer"], o["sector"], o["province"], o["breakdown_display"], o["leader"], o["latest_date"]] for i, o in enumerate(m.get("overlapping_customers") or [], 1)]
    _xl_table(ws2, r, ["#", "重合客户名称", "机构类型", "省份", "各方合作频次与金额对照", "频次主导方", "最近合作"], ov_rows, [7, 34, 18, 12, 38, 14, 13], wrap_cols={2, 5}, center_cols={1, 3, 4, 6, 7})

    ws3 = wb.create_sheet("单方样本客户")
    r = _xl_banner(ws3, 7, f"{sname} · 样本中仅单方可见的重复合作客户", "单方公开记录中至少出现两次合作且未见于对手样本的客户。")
    ex_rows = [[i, e["owner"], e["customer"], e["sector"], e["province"], int(e["cooperation_times"]), e["amount_display"]] for i, e in enumerate(m.get("exclusive_customers") or [], 1)]
    _xl_table(ws3, r, ["#", "主导方", "客户名称", "机构类型", "省份", "合作频次", "披露金额"], ex_rows, [7, 14, 34, 18, 12, 11, 16], wrap_cols={3}, center_cols={1, 2, 4, 5, 6})

    ws4 = wb.create_sheet("主要省份客户数对比")
    prov_headers = ["省/直辖市", *[f"{c['short_name']}(家)" for c in comps], "合计(家)"]
    r = _xl_banner(ws4, len(prov_headers), f"{sname} · Top 12 省份渠道密度正面交锋", "按省级区域对比各方下游客户数量分布。")
    p_rows = [[p["province"], *[p.get(c["short_name"], 0) for c in comps], p["total"]] for p in (m.get("province_battleground") or [])]
    _xl_table(ws4, r, prov_headers, p_rows, [18, *([16] * len(comps)), 14], center_cols=set(range(2, len(prov_headers) + 1)))

    ws5 = wb.create_sheet("各方上游供应商对照")
    r = _xl_banner(ws5, 6, f"{sname} · 各方核心上游供应商与重合度核查", f"重合上游供应商共 {len(m.get('overlapping_suppliers') or [])} 家；下表列示各方公开主要供应商。")
    s_rows = []
    for c in comps:
        for s in (c.get("top_suppliers") or []):
            s_rows.append([c["short_name"], s["name"], int(s.get("cooperation_times") or 1), s.get("amount_display") or "-", s.get("province") or "-", s.get("subjects") or "-"])
    _xl_table(ws5, r, ["归属企业", "上游供应商名称", "合作频次", "披露金额", "省份", "供应标的"], s_rows, [14, 34, 11, 16, 12, 38], wrap_cols={2, 6}, center_cols={1, 3, 5})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 3. Editable Word (.docx) Builder (ALL 4 modes: search, supply_audit, compare, enterprise)
# --------------------------------------------------------------------------- #

_DOCX_NAVY = RGBColor(0x0B, 0x37, 0x68)
_DOCX_INK = RGBColor(0x0F, 0x17, 0x2A)
_DOCX_MUTED = RGBColor(0x64, 0x74, 0x8B)
_DOCX_TONE = {
    "navy": ("0F3A6E", "F1F5F9"),
    "accent": ("0284C7", "F0F9FF"),
    "ok": ("16A34A", "F0FDF4"),
    "warn": ("D97706", "FFFBEB"),
    "risk": ("DC2626", "FEF2F2"),
}


def _d_run(run: Any, *, size: float = 9.5, bold: bool = False, color: RGBColor = _DOCX_INK) -> None:
    run.font.name = "PingFang SC"
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), "PingFang SC")


def _d_shade(cell: Any, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _clean_docx_text(val: Any) -> str:
    txt = sanitize_scope_copy(val if val not in (None, "") else "-")
    return re.sub(r"\*\*([^*\n]{1,120})\*\*", r"\1", txt)


def _d_heading(doc: Any, title: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _d_run(p.add_run(_clean_docx_text(title)), size=13.0, bold=True, color=_DOCX_NAVY)
    pPr = p._p.get_or_add_pPr()
    pPr.append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="12" w:space="3" w:color="0B3768"/></w:pBdr>'))
    if subtitle:
        ps = doc.add_paragraph()
        ps.paragraph_format.space_before = Pt(0)
        ps.paragraph_format.space_after = Pt(5)
        ps.paragraph_format.keep_with_next = True
        _d_run(ps.add_run(_clean_docx_text(subtitle)), size=8.5, color=_DOCX_MUTED)


def _d_sub_heading(doc: Any, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _d_run(p.add_run(_clean_docx_text(title)), size=10.0, bold=True, color=RGBColor(0x02, 0x84, 0xC7))


def _d_callout(doc: Any, title: str, body: str, tone: str = "navy") -> None:
    bd_hex, bg_hex = _DOCX_TONE.get(tone, _DOCX_TONE["navy"])
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    cell.width = Cm(17.0)
    _d_shade(cell, bg_hex)
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{bd_hex}"/>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="DBE5F0"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="DBE5F0"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="DBE5F0"/>'
        '</w:tcBorders>'
    ))
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(2)
    _d_run(p.add_run(_clean_docx_text(title)), size=9.8, bold=True, color=_DOCX_NAVY)
    p2 = cell.add_paragraph()
    p2.paragraph_format.space_before = Pt(0)
    p2.paragraph_format.space_after = Pt(3)
    _d_run(p2.add_run(_clean_docx_text(body)), size=9.0, color=_DOCX_INK)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(3)


def _d_table(doc: Any, headers: Sequence[str], rows: Sequence[Sequence[Any]], col_widths_cm: Sequence[float]) -> None:
    tbl = doc.add_table(rows=1 + max(1, len(rows)), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tblPr = tbl._tbl.tblPr
    tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    ))
    hdr_trPr = tbl.rows[0]._tr.get_or_add_trPr()
    hdr_trPr.append(OxmlElement("w:tblHeader"))
    hdr_trPr.append(OxmlElement("w:cantSplit"))
    for i, h in enumerate(headers):
        cell = tbl.cell(0, i)
        cell.width = Cm(col_widths_cm[i])
        _d_shade(cell, "0B3768")
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        _d_run(p.add_run(_clean_docx_text(h)), size=8.6, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
    body_rows = list(rows) if rows else [["暂无对应公开记录", *["-" for _ in range(len(headers) - 1)]]]
    for r_idx, row in enumerate(body_rows, 1):
        tbl.rows[r_idx]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        bg = "F8FAFC" if r_idx % 2 == 0 else "FFFFFF"
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx, c_idx)
            cell.width = Cm(col_widths_cm[c_idx])
            _d_shade(cell, bg)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(2.5)
            p.paragraph_format.space_after = Pt(2.5)
            _d_run(p.add_run(_clean_docx_text(val)), size=8.4, bold=(c_idx == 0))
    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def _extract_svgs_from_html(cockpit_html: str) -> List[Tuple[str, str]]:
    """Extract (caption, svg_str) pairs from embedded static charts and topology SVG in HTML."""
    out: List[Tuple[str, str]] = []
    topo_pat = re.compile(
        r'<div class="panel-title">([^<]*上下游生态有向拓扑图[^<]*)</div>\s*(<svg\b.*?</svg>)',
        re.S | re.I,
    )
    for m in topo_pat.finditer(cockpit_html or ""):
        cap = " ".join(re.sub(r"<[^>]+>", " ", m.group(1)).replace("（离线静态矢量图）", "").split())
        out.append((cap or "上下游生态有向拓扑图", m.group(2)))
    card_pat = re.compile(r'<div class="chart-card">.*?<div class="panel-title">(.*?)</div>.*?<div class="chart-static">(<svg\b.*?</svg>)</div>', re.S | re.I)
    for m in card_pat.finditer(cockpit_html or ""):
        raw_t = re.sub(r"<[^>]+>", " ", m.group(1))
        cap = " ".join(raw_t.replace("可视化图", "").split())
        out.append((cap or f"图表 {len(out) + 1}", m.group(2)))
    if not out:
        for idx, m in enumerate(re.finditer(r"(<svg\b[^>]*>.*?</svg>)", cockpit_html or "", flags=re.S | re.I), 1):
            out.append((f"供应链可视化图 {idx}", m.group(1)))
            if len(out) >= 4:
                break
    return out[:4]


from chart_evidence import bind_chart_sources, launch_chart_browser


@bind_chart_sources
def _rasterize_svgs(svgs: Sequence[Tuple[str, str]]) -> List[Tuple[str, bytes]]:
    if not svgs:
        return []
    rendered: List[Tuple[str, bytes]] = []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = launch_chart_browser(p)
            page = browser.new_page(viewport={"width": 1080, "height": 560}, device_scale_factor=2)
            for cap, svg_str in svgs:
                page.set_content(f"<!doctype html><html><body style='margin:0;background:#fff;padding:8px;'>{svg_str}</body></html>")
                el = page.locator("svg").first
                if el.count() > 0:
                    png = el.screenshot(type="png")
                    rendered.append((cap, png))
            browser.close()
    except Exception:
        return []
    return rendered


def build_channel_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str = "",
) -> pathlib.Path:
    """Build an institutional editable A4 Word (.docx) report for any scenario mode."""
    mode = resolve_scenario_mode(payload)
    meta = get_scenario_meta(mode)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    subj = payload.get("subject") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    target = str(subj.get("enterprise") or subj.get("match_raw") or "供应链分析")

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)

    # Banner header block
    banner_tbl = doc.add_table(rows=1, cols=1)
    banner_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    bcell = banner_tbl.cell(0, 0)
    bcell.width = Cm(17.0)
    _d_shade(bcell, "0B3768")
    bp1 = bcell.paragraphs[0]
    bp1.paragraph_format.space_before = Pt(8)
    bp1.paragraph_format.space_after = Pt(2)
    _d_run(bp1.add_run(meta["cover_tag"]), size=9.0, bold=True, color=RGBColor(0x93, 0xC5, 0xFD))
    bp2 = bcell.add_paragraph()
    bp2.paragraph_format.space_before = Pt(2)
    bp2.paragraph_format.space_after = Pt(4)
    report_title = "供应链及交易风险核查" if mode == "supply_audit" else meta["docx_prefix"]
    _d_run(bp2.add_run(f"{target} · {report_title}"), size=16.0, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))
    bp3 = bcell.add_paragraph()
    bp3.paragraph_format.space_before = Pt(0)
    bp3.paragraph_format.space_after = Pt(8)
    _d_run(bp3.add_run(f"生成日期：{gen_date} ｜ 业务专题：{meta['label']}"), size=8.8, color=RGBColor(0xE2, 0xE8, 0xF0))

    # Running header
    hdr = sec0.header.paragraphs[0]
    hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _d_run(hdr.add_run(f"{target} · {report_title}"), size=8.0, color=_DOCX_MUTED)

    # Section 1: Executive highlights
    _d_heading(doc, "一、主要发现", "基于公开数据核验与多维交叉核对提炼的行动结论")
    cards = payload.get("executive_highlights") or []
    if cards:
        for c in cards[:4]:
            _d_callout(doc, f"【{c.get('tag', '核查说明')}】{c.get('title', '')}", str(c.get("body") or ""), str(c.get("tone") or "navy"))
    else:
        for idx, line in enumerate((payload.get("executive_summary") or [])[:4], 1):
            _d_callout(doc, f"主要发现 {idx}", str(line), "navy")

    # Section 2: Caliber & Boundaries (strictly 口径与边界 only — NO hygiene/cleaning disclosure)
    cal = payload.get("caliber") or {}
    _d_heading(doc, "二、口径与边界", "明确数据范围、公开参考依据与使用边界")
    _d_table(
        doc,
        ["口径项", "详细说明"],
        [
            ["数据范围", cal.get("data_scope") or "-"],
            ["参考依据", cal.get("reference_basis") or "公开企业渠道名录、招投标合作记录、工商登记与司法涉诉公告。"],
            ["需要注意的点", cal.get("limit") or "仅覆盖公开可查记录，请结合原件与商务访谈复核。"],
        ],
        [3.6, 13.4],
    )

    # Section 3: Dual-Track Risk
    dual = payload.get("risk_dual_track") or {}
    if dual.get("current_items") or dual.get("historical_items"):
        _d_heading(doc, "三、风险时效分层（当前存续/近12月 vs 历史已结）", f"时间切分点：{dual.get('cutoff_date', '-')} ｜ {dual.get('verdict', '-')}")
        cur_txt = "\n".join(f"• {x.get('category', '')}：{x.get('label', '')}" for x in (dual.get("current_items") or [])) or "当前存续及近12个月内未检出新增实质风险"
        hist_txt = "\n".join(f"• {x.get('category', '')}：{x.get('label', '')}" for x in (dual.get("historical_items") or [])) or "未检出12个月前历史风险记录"
        _d_table(doc, ["风险时效轨道", "核查结果与明细"], [["当前存续 / 近12个月新增（优先核验）", cur_txt], ["历史已结 / 12个月前记录（背景参考）", hist_txt]], [4.6, 12.4])

    # Section 4: Key Metrics & Charts
    _d_heading(doc, "四、核心量化指标与可视化图表", "关键业务指标一览及高清静态图表")
    m_rows = [[x.get("label"), x.get("value"), x.get("hint")] for x in (payload.get("metrics") or [])[:8]]
    if m_rows:
        _d_table(doc, ["指标名称", "统计结果", "口径说明"], m_rows, [4.2, 3.8, 9.0])

    figs = _rasterize_svgs(_extract_svgs_from_html(cockpit_html))
    for idx, (cap, png_bytes) in enumerate(figs, 1):
        p_img = doc.add_paragraph()
        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_img.paragraph_format.space_before = Pt(4)
        p_img.paragraph_format.space_after = Pt(2)
        p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Cm(15.6))
        p_cap = doc.add_paragraph()
        p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_cap.paragraph_format.space_before = Pt(0)
        p_cap.paragraph_format.space_after = Pt(6)
        _d_run(p_cap.add_run(f"图 {idx}：{sanitize_scope_copy(cap)}"), size=8.5, color=_DOCX_MUTED)

    # Section 5+: Mode-specific detail chapters & tables
    ch_base = 3 if (dual.get("current_items") or dual.get("historical_items")) else 2
    if mode == "search":
        m = core.get("channel_sourcing") or {}
        kpis_s = m.get("kpis") or {}
        sampled_n = max(1, int(kpis_s.get("sampled_count") or len(m.get("pool_records") or []) or 1))
        prov_dist = [x for x in (m.get("province_distribution") or []) if isinstance(x, Mapping)]
        cap_dist = [x for x in (m.get("capital_distribution") or []) if isinstance(x, Mapping)]
        age_dist = [x for x in (m.get("age_distribution") or []) if isinstance(x, Mapping)]
        prod_tags = [x for x in (m.get("top_product_tags") or []) if isinstance(x, Mapping)]
        shortlist = [x for x in (m.get("shortlist") or []) if isinstance(x, Mapping)]
        pool_recs = [x for x in (m.get("pool_records") or []) if isinstance(x, Mapping)]

        # Chapter 5 (-> ch_base): 样本渠道池地域、注册资本、年限与主营产品画像
        _d_heading(doc, "五、样本渠道池地域、资本、年限与主营产品画像", f"基于 {sampled_n} 家有效候选渠道样本的结构化分布特征")
        if prov_dist:
            _d_sub_heading(doc, f"{ch_base}.1 样本渠道地域聚集分布（按企业名称地域前缀）")
            prov_rows = []
            for idx_p, item in enumerate(prov_dist[:12], 1):
                cnt = int(item.get("count") or 0)
                pct = cnt / sampled_n * 100.0
                prov_name = str(item.get("province") or "-")
                if idx_p == 1 and prov_name != "未标明地区":
                    note = "全国第一核心产业带聚集区，优先定点建联"
                elif prov_name == "未标明地区":
                    note = "名称未冠省市前缀，须以工商注册地复核"
                elif cnt >= 5:
                    note = "次级重点渠道集群，可纳入区域代理备选"
                else:
                    note = "区域零散补充节点，按需定向跟进"
                prov_rows.append([str(idx_p), prov_name, f"{cnt} 家", f"约 {pct:.1f}%", note])
            _d_table(doc, ["#", "省市/地区", "样本家数", "样本占比(推算)", "地区分布说明"], prov_rows, [0.9, 2.8, 2.0, 2.8, 8.5])

        if cap_dist or age_dist:
            _d_sub_heading(doc, f"{ch_base}.2 注册资本规模与经营年限结构分布")
            if cap_dist:
                cap_hints = {
                    "5000万及以上": "大型实力厂商/一级总代梯队，履约与垫资能力强",
                    "1000万–5000万": "中大型骨干渠道商，适合作为重点区域核心代理",
                    "500万–1000万": "中型区域经销商，资金门槛达标、合作灵活度高",
                    "100万–500万": "中小型贸易与分销主体，适合作为地市级二级分销",
                    "100万以下": "小微贸易商，建议实行现款现货或严格授信管控",
                    "未披露": "公开名录未标注注册资本，签约前核验营业执照",
                }
                cap_rows = [
                    [
                        str(item.get("bucket") or "-"),
                        f"{int(item.get('count') or 0)} 家",
                        f"约 {int(item.get('count') or 0) / sampled_n * 100.0:.1f}%",
                        cap_hints.get(str(item.get("bucket") or ""), "按注册资本区间分层评估授信与履约能力"),
                    ]
                    for item in cap_dist
                ]
                _d_table(doc, ["注册资本区间", "样本家数", "样本占比(推算)", "资本体量分层解读"], cap_rows, [3.4, 2.1, 2.8, 8.7])
            if age_dist:
                age_hints = {
                    "10年以上": "长期深耕老牌渠道，抗周期能力与客户积淀较优",
                    "5–10年": "成长期成熟渠道商，处于市场扩张活跃期",
                    "3–5年": "中短期新兴主体，需重点核查团队背景与履约记录",
                }
                age_rows = [
                    [
                        str(item.get("bucket") or "-"),
                        f"{int(item.get('count') or 0)} 家",
                        f"约 {int(item.get('count') or 0) / sampled_n * 100.0:.1f}%",
                        age_hints.get(str(item.get("bucket") or ""), "结合实际经营年限与近年动态综合评估"),
                    ]
                    for item in age_dist
                ]
                _d_table(doc, ["经营年限区间", "样本家数", "样本占比(推算)", "渠道成熟度特征"], age_rows, [3.4, 2.1, 2.8, 8.7])

        if prod_tags:
            _d_sub_heading(doc, f"{ch_base}.3 高频主营产品标签分布（Top {min(12, len(prod_tags))}）")
            tag_rows = [
                [
                    str(idx_t),
                    str(item.get("tag") or "-"),
                    f"{int(item.get('count') or 0)} 家",
                    f"约 {int(item.get('count') or 0) / sampled_n * 100.0:.1f}%",
                    "核心精准标的标签" if idx_t <= 3 else "强关联配套产品线",
                ]
                for idx_t, item in enumerate(prod_tags[:12], 1)
            ]
            _d_table(doc, ["#", "主营产品 / 业务标签", "命中家数", "样本渗透率(推算)", "品类契合度"], tag_rows, [0.9, 4.4, 2.2, 3.0, 6.5])

        # Chapter 6 (-> ch_base + 1): Top 候选经销商深度尽调评分清单
        _d_heading(doc, "六、Top 候选经销商深度尽调评分清单", "按准入分层、近期及历史记录与综合评分排序")
        _d_sub_heading(doc, f"{ch_base + 1}.1 准入评分与近期及历史记录总表")
        _d_table(
            doc,
            ["#", "经销商名称", "注册地", "注册资本", "当前风险", "历史记录", "评分/建议"],
            [
                [str(i), x.get("name"), str(x.get("province") or "-"), str(x.get("reg_capital") or "-"), str(x.get("current_risk_flags") or "-"), str(x.get("historical_risk_flags") or "-"), f"{x.get('score')}分/{_channel_tier_label(x.get('tier'))}"]
                for i, x in enumerate(shortlist, 1)
            ],
            [0.8, 4.4, 1.5, 2.1, 3.0, 2.7, 2.5],
        )
        if shortlist:
            _d_sub_heading(doc, f"{ch_base + 1}.2 重点尽调候选主体工商画像与准入依据")
            _d_table(
                doc,
                ["#", "经销商名称", "法定代表人", "成立日期(年限)", "企业形态", "所属行业", "核心主营与准入依据"],
                [
                    [
                        str(i),
                        x.get("name"),
                        str(x.get("legal_rep") or "-"),
                        f"{str(x.get('found_time') or '-')[:10]}（{x.get('age_years', '-')}年）",
                        str(x.get("classification") or "-"),
                        str(x.get("industry") or "-"),
                        __import__("docx_report_kit")._fit_complete_clauses(str(x.get("reason_summary") or x.get("main_products") or "-"), max_chars=96, end_period=False),
                    ]
                    for i, x in enumerate(shortlist, 1)
                ],
                [0.8, 3.6, 1.6, 2.4, 2.0, 2.2, 4.4],
            )

        # Chapter 7 (-> ch_base + 2): 候选渠道与制造商综合排位台账
        shortlist_names = {str(x.get("name") or "") for x in shortlist}
        seen_pool: set[str] = set()
        dedup_pool: List[Mapping[str, Any]] = []
        for rec in pool_recs:
            nm = str(rec.get("name") or "").strip()
            if not nm or nm in seen_pool:
                continue
            seen_pool.add(nm)
            dedup_pool.append(rec)
        dedup_pool.sort(
            key=lambda r: (
                0 if str(r.get("name") or "") in shortlist_names else 1,
                -int(r.get("product_count") or 0),
                -float(r.get("reg_capital_wan") or 0.0),
                str(r.get("found_time") or "9999-99-99"),
            )
        )
        top_pool = dedup_pool[:30]
        _d_heading(doc, f"七、候选渠道与制造商综合排位台账（精选前 {len(top_pool)} 家）", f"从 {len(dedup_pool)} 家有效候选池中按尽调入围、主营产品契合度与注册资本综合排序")
        _d_table(
            doc,
            ["#", "企业名称", "推断地区", "成立日期", "注册资本", "产品数", "核心主营产品线索"],
            [
                [
                    str(i),
                    f"{rec.get('name')}{'【已尽调】' if str(rec.get('name') or '') in shortlist_names else ''}",
                    str(rec.get("inferred_province") or "-"),
                    str(rec.get("found_time") or "-")[:10],
                    str(rec.get("reg_capital") or "-"),
                    f"{int(rec.get('product_count') or 0)} 项",
                    __import__("docx_report_kit")._fit_complete_clauses(str(rec.get("main_products") or "-"), max_chars=96, end_period=False),
                ]
                for i, rec in enumerate(top_pool, 1)
            ],
            [0.8, 4.5, 1.5, 1.9, 2.2, 1.3, 4.8],
        )
        glossary = SCENARIO_GLOSSARY["search"]
    elif mode == "supply_audit":
        m = core.get("supply_audit") or {}
        base_info = m.get("base_info") if isinstance(m.get("base_info"), Mapping) else {}
        peer_bench = m.get("peer_bench") if isinstance(m.get("peer_bench"), Mapping) else {}
        kpis_a = m.get("kpis") if isinstance(m.get("kpis"), Mapping) else {}
        stickiness = [x for x in (m.get("stickiness_tiers") or []) if isinstance(x, Mapping)]
        sectors = [x for x in (m.get("sector_distribution") or []) if isinstance(x, Mapping)]
        proj_types = [x for x in (m.get("project_type_distribution") or []) if isinstance(x, Mapping)]
        prov_mat = [x for x in (m.get("province_matrix") or []) if isinstance(x, Mapping)]
        probes = [x for x in (m.get("counterparty_probes") or []) if isinstance(x, Mapping)]
        all_custs = [x for x in (m.get("all_customers") or []) if isinstance(x, Mapping)]
        all_supps = [x for x in (m.get("all_suppliers") or []) if isinstance(x, Mapping)]
        cust_sampled = max(1, int(kpis_a.get("customer_sampled") or len(all_custs) or 1))

        # Chapter 5 (-> ch_base): 审计主体行业基准与上下游生态结构画像
        _d_heading(doc, "五、审计主体行业基准与上下游生态结构画像", "主体工商规模同行定位、客户粘性分层、行业结构及全国省域覆盖矩阵")
        _d_sub_heading(doc, f"{ch_base}.1 审计主体工商画像与行业规模同行基准")
        bench_rows = [
            [
                "主体工商概况",
                f"法定代表人：{base_info.get('legal_rep', '-')} ｜ 经营状态：{base_info.get('oper_status', '-')} ｜ 成立日期：{str(base_info.get('found_time') or '-')[:10]}",
                f"所属地区：{base_info.get('province', '-')} · {base_info.get('city', '-')}",
            ],
            [
                "行业分类与形态",
                f"所属行业：{base_info.get('industry', '-')} ｜ 企业形态：{base_info.get('classification', '-')}",
                f"组织形式：{base_info.get('enterprise_type', '-')}",
            ],
            [
                "注册资本同行基准",
                f"注册资本：{base_info.get('reg_capital', '-')} ｜ 行业规模档位：{peer_bench.get('reg_capital_scope', '-')}",
                f"同行排位：{peer_bench.get('reg_capital_rank', '-')}（样本池 {int(peer_bench.get('peer_total') or 0):,} 家）",
            ],
            [
                "营收规模与人员体量",
                f"营收规模档位：{peer_bench.get('turnover_scope', '-')} ｜ 人员规模：{base_info.get('scale', '-')}",
                f"营收同行排位：{peer_bench.get('turnover_rank', '-')}",
            ],
            [
                "下游客户覆盖与集中度",
                f"纳入分析的下游客户 {int(kpis_a.get('customer_sampled') or 0):,} 家（覆盖 {int(kpis_a.get('customer_province_count') or 0)} 省），复购率约 {kpis_a.get('customer_repeat_pct', '-')}%",
                f"Top5 频次占比 {kpis_a.get('customer_top5_freq_share', '-')} · Top5 金额占比 {kpis_a.get('customer_top5_amt_share', '-')}",
            ],
            [
                "上游供应与代理机构提示",
                f"上游全量 {int(kpis_a.get('supplier_sampled') or 0)}/{int(kpis_a.get('supplier_total') or 0)} 家（覆盖 {int(kpis_a.get('supplier_province_count') or 0)} 省），复购率约 {kpis_a.get('supplier_repeat_pct', '-')}%",
                f"招采代理机构 {int(kpis_a.get('agency_customer_count') or 0)} 家 · 既是客户又是供应商 {int(kpis_a.get('dual_role_count') or 0)} 家",
            ],
        ]
        _d_table(doc, ["审计画像维度", "核心事实与规模定位", "同行基准与结构补充"], bench_rows, [3.4, 7.2, 6.4])

        if stickiness or sectors or proj_types:
            _d_sub_heading(doc, f"{ch_base}.2 客户合作粘性分层、下游行业结构与标的类型")
            if stickiness:
                st_hints = {
                    "高频核心（≥5次）": "高度粘性核心大客户，构成稳定复购基本盘，须重点维护",
                    "稳定复购（2–4次）": "连续复购成长客户群，具备进一步扩大份额与交叉销售空间",
                    "单次合作（1次）": "样本中仅见一次合作，可继续核对后续是否有新记录",
                }
                _d_table(
                    doc,
                    ["客户粘性分层", "客户家数", "样本占比(推算)", "渠道粘性特征与业务解读"],
                    [
                        [
                            str(item.get("tier") or "-"),
                            f"{int(item.get('count') or 0)} 家",
                            f"约 {item.get('share_pct', '-')}%",
                            st_hints.get(str(item.get("tier") or ""), "反映下游合作复购深度结构"),
                        ]
                        for item in stickiness
                    ],
                    [3.6, 2.2, 2.8, 8.4],
                )
            if sectors:
                _d_table(
                    doc,
                    ["下游机构 / 行业类型", "客户家数", "样本占比(推算)", "终端属性与渠道判断"],
                    [
                        [
                            str(item.get("sector") or "-"),
                            f"{int(item.get('count') or 0)} 家",
                            f"约 {item.get('share_pct', '-')}%",
                            "核心终端直采主力客群" if idx_sec == 1 else ("中间招采/贸易通道，需穿透背后终端" if "代理" in str(item.get("sector") or "") else "补充生态客群"),
                        ]
                        for idx_sec, item in enumerate(sectors, 1)
                    ],
                    [4.2, 2.2, 2.8, 7.8],
                )
            if proj_types:
                _d_table(
                    doc,
                    ["公开招采标的类型", "下游客户数", "占样本比例(推算)", "业务履约形态说明"],
                    [
                        [
                            str(item.get("type") or "-"),
                            f"{int(item.get('count') or 0)} 家",
                            f"约 {int(item.get('count') or 0) / cust_sampled * 100.0:.1f}%",
                            "标准化设备/产品交付为主" if str(item.get("type") or "") == "货物" else "配套工程施工或技术维保服务",
                        ]
                        for item in proj_types
                    ],
                    [3.6, 2.4, 3.0, 8.0],
                )

        if prov_mat:
            _d_sub_heading(doc, f"{ch_base}.3 全国重点省市上下游分布矩阵（Top {min(12, len(prov_mat))}）")
            _d_table(
                doc,
                ["#", "省市", "下游客户数", "上游供应商数", "上下游合计", "区域通道特征"],
                [
                    [
                        str(i),
                        str(item.get("province") or "-"),
                        f"{int(item.get('customers') or 0)} 家",
                        f"{int(item.get('suppliers') or 0)} 家",
                        f"{int(item.get('total') or 0)} 家",
                        "供需双向密集区域" if (int(item.get("customers") or 0) > 0 and int(item.get("suppliers") or 0) > 0) else ("下游销售主力省份" if int(item.get("customers") or 0) > 0 else "上游供应集中省份"),
                    ]
                    for i, item in enumerate(prov_mat[:12], 1)
                ],
                [0.9, 2.4, 2.6, 2.8, 2.6, 5.7],
            )

        # Chapter 6 (-> ch_base + 1): 核心上下游客商关联穿透与近期及历史风险核查
        _d_heading(doc, "六、主要客户和供应商的关联及司法记录", f"对 {len(probes)} 家主要客商核查四级股权关系、高管关联及近期和历史司法记录")
        _d_sub_heading(doc, f"{ch_base + 1}.1 重点客商关联关系与近期及历史司法记录")
        _d_table(
            doc,
            ["客商主体", "角色", "频次", "隐性关联排查", "当前/近12月风险", "历史记录", "关注等级"],
            [
                [p.get("name"), p.get("role"), f"{p.get('cooperation_times', 1)}次", p.get("related_party_clues"), p.get("current_risk_flags"), p.get("historical_risk_flags"), p.get("severity")]
                for p in probes
            ],
            [3.6, 1.8, 1.1, 3.0, 2.9, 2.6, 2.0],
        )
        if probes:
            _d_sub_heading(doc, f"{ch_base + 1}.2 重点客商工商底账与披露合作规模")
            _d_table(
                doc,
                ["客商主体", "省份", "成立日期", "注册资本", "披露合作额", "近期及历史风险摘要"],
                [
                    [
                        p.get("name"),
                        str(p.get("province") or "-"),
                        str(p.get("found_time") or "-")[:10],
                        str(p.get("reg_capital") or "-"),
                        str(p.get("amount_display") or "-"),
                        str(p.get("risk_dual_verdict") or p.get("risk_level") or "-"),
                    ]
                    for p in probes
                ],
                [4.2, 1.4, 2.0, 2.4, 2.2, 4.8],
            )

        # Chapter 7 (-> ch_base + 2): 高频下游客户与上游核心供应商深度台账
        top_c_n = min(25, len(all_custs))
        top_s_n = min(15, len(all_supps))
        _d_heading(doc, "七、高频下游客户与上游核心供应商深度台账", f"精选高频下游客户前 {top_c_n} 家与上游核心供应商前 {top_s_n} 家供业务对账与尽调抽查")
        _d_sub_heading(doc, f"{ch_base + 2}.1 高频下游客户精选台账（Top {top_c_n} / 样本 {len(all_custs)} 家）")
        _d_table(
            doc,
            ["#", "下游客户名称", "机构类型", "频次", "披露金额", "省份", "最近合作"],
            [
                [str(i), c.get("name"), c.get("sector"), f"{c.get('cooperation_times', 1)}次", c.get("amount_display"), c.get("province"), c.get("latest_date")]
                for i, c in enumerate(all_custs[:top_c_n], 1)
            ],
            [0.8, 5.4, 2.5, 1.3, 2.4, 1.6, 3.0],
        )
        if all_supps:
            _d_sub_heading(doc, f"{ch_base + 2}.2 上游核心供应商名录台账（Top {top_s_n} / 全量 {len(all_supps)} 家）")
            _d_table(
                doc,
                ["#", "上游供应商名称", "标的类型", "频次", "披露金额", "省份", "最近合作"],
                [
                    [str(i), s.get("name"), s.get("project_type") or "-", f"{s.get('cooperation_times', 1)}次", s.get("amount_display"), s.get("province"), s.get("latest_date")]
                    for i, s in enumerate(all_supps[:top_s_n], 1)
                ],
                [0.8, 5.8, 1.8, 1.3, 2.5, 1.8, 3.0],
            )
        glossary = SCENARIO_GLOSSARY["supply_audit"]
    elif mode == "compare":
        m = core.get("channel_compare") or {}
        comps = list(m.get("enterprises") or [])
        overlaps = list(m.get("overlapping_customers") or [])
        ov_supps = list(m.get("overlapping_suppliers") or [])
        exclusives = list(m.get("exclusive_customers") or [])
        ch_cmp = 3 if (dual.get("current_items") or dual.get("historical_items")) else 2

        _d_heading(doc, "五、竞品供应链核心对照与正面重合客户", "以本次纳入的公开客户及供应商记录核对交集")
        _d_sub_heading(doc, f"{ch_cmp}.1 竞品供应链核心指标横向对照矩阵")
        _d_table(
            doc,
            ["对标企业", "纳入下游客户", "纳入上游供应商", "复购率", "均/最高频次", "覆盖省数", "当前风险核查结果"],
            [
                [c["short_name"], f"{c['customer_sampled']:,} 家", f"{c['supplier_sampled']:,} 家", f"约 {c['repeat_pct']}%", f"{c['avg_coop']}/{c['max_coop']}次", f"{c['province_count']}省", c["risk_verdict"]]
                for c in comps
            ],
            [2.4, 2.2, 1.8, 1.8, 2.2, 1.6, 5.0],
        )
        _d_sub_heading(doc, f"{ch_cmp}.2 正面重合客户清单（共 {len(overlaps)} 家）")
        _d_table(
            doc,
            ["#", "正面重合客户", "类型", "省份", "各方合作频次对照", "主导方", "最近合作"],
            [
                [str(i), o["customer"], o["sector"], o["province"], o["breakdown_display"], o["leader"], o.get("latest_date", "-")]
                for i, o in enumerate(overlaps[:25], 1)
            ],
            [0.8, 4.4, 2.0, 1.4, 4.6, 1.8, 2.0],
        )
        _d_sub_heading(doc, f"{ch_cmp}.3 上游供应商交集核查结论（重合 {len(ov_supps)} 家）")
        if ov_supps:
            _d_table(
                doc,
                ["重合上游供应商", "省份", "各方合作频次", "供应标的"],
                [
                    [s.get("supplier", "-"), s.get("province", "-"), s.get("breakdown_display", "-"), s.get("subjects", "-")]
                    for s in ov_supps[:20]
                ],
                [5.0, 2.0, 4.6, 5.4],
            )
        else:
            supp_counts = " vs ".join(f"{c['short_name']} {c['supplier_sampled']} 家" for c in comps)
            p_os = doc.add_paragraph()
            p_os.paragraph_format.space_before = Pt(2)
            p_os.paragraph_format.space_after = Pt(6)
            _d_run(p_os.add_run("上游供应商交叉核查结论："), size=9.0, bold=True, color=_DOCX_NAVY)
            _d_run(
                p_os.add_run(
                    f"在当前保存的供应商记录（{supp_counts}）中，检出重合上游供应商 0 家。"
                ),
                size=8.8,
                color=_DOCX_INK,
            )

        top_excl = exclusives[:40]
        exclusive_total = (m.get("kpis") or {}).get("exclusive_high_freq_count", len(exclusives))
        _d_heading(
            doc,
            f"六、样本中仅单方可见的重复合作客户（列示 {len(top_excl)} / 共 {exclusive_total} 家）",
            "在单方公开记录中出现两次及以上合作且未见于对手样本",
        )
        if top_excl:
            _d_table(
                doc,
                ["#", "主导方", "客户名称", "机构类型", "省份", "合作频次", "披露额", "最近合作"],
                [
                    [str(i), e["owner"], e["customer"], e["sector"], e["province"], f"{int(e['cooperation_times'])} 次", e["amount_display"], e.get("latest_date", "-")]
                    for i, e in enumerate(top_excl, 1)
                ],
                [0.8, 1.5, 4.7, 2.3, 1.3, 1.6, 2.6, 2.2],
            )
            p_en = doc.add_paragraph()
            p_en.paragraph_format.space_before = Pt(0)
            p_en.paragraph_format.space_after = Pt(6)
            _d_run(
                p_en.add_run(
                    f"注：本表按公开合作频次列出 {len(top_excl)} 家，样本中共有 {exclusive_total} 家符合条件。"
                ),
                size=8.3,
                color=_DOCX_MUTED,
            )
        else:
            p_en = doc.add_paragraph()
            p_en.paragraph_format.space_after = Pt(6)
            _d_run(p_en.add_run("当前样本未检出只出现在单方且存在两次及以上合作记录的客户。"), size=8.8, color=_DOCX_MUTED)
        glossary = SCENARIO_GLOSSARY["compare"]
    else:
        # Default enterprise mode
        net = core.get("channel_network") or {}
        fore = core.get("channel_forensics") or {}
        _d_heading(doc, "五、主要客户、供应商及关联核查", "公开上下游伙伴台账及重点客商近期及历史司法记录核查")
        probes = list(fore.get("counterparty_probes") or [])
        if probes:
            _d_table(
                doc,
                ["客商主体", "角色", "法人", "隐性关联排查", "当前/近12月风险", "历史记录", "关注等级"],
                [
                    [p.get("name"), p.get("role"), p.get("legal_rep"), p.get("related_party_clues"), p.get("current_risk_flags") or p.get("risk_flags"), p.get("historical_risk_flags") or "无历史记录", p.get("severity")]
                    for p in probes[:12]
                ],
                [3.6, 1.8, 1.4, 3.0, 2.8, 2.5, 1.9],
            )
        custs = list(net.get("customers") or [])[:15]
        supps = list(net.get("suppliers") or [])[:15]
        if custs or supps:
            rows_cs = [
                ["下游客户", c.get("name"), c.get("amount_or_share"), c.get("date"), c.get("region")] for c in custs
            ] + [
                ["上游供应商", s.get("name"), s.get("amount_or_share"), s.get("date"), s.get("region")] for s in supps
            ]
            _d_table(doc, ["方向", "客商名称", "频次/金额线索", "最近日期", "区域"], rows_cs, [2.0, 5.6, 3.6, 2.4, 3.4])
        glossary = DOMAIN_GLOSSARY

    # Bottom Appendix: Glossary
    _d_heading(doc, "附录二：指标口径与专业术语注释", "")
    _d_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in glossary], [4.4, 12.6])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 4. Executive IM Markdown Briefs (`search`, `supply_audit`, `compare`)
# --------------------------------------------------------------------------- #

def render_scenario_brief_markdown(payload: Mapping[str, Any]) -> str:
    mode = resolve_scenario_mode(payload)
    meta = get_scenario_meta(mode)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    subj = payload.get("subject") or {}
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    target = str(subj.get("enterprise") or subj.get("match_raw") or meta["label"])

    if mode == "search":
        m = core.get("channel_sourcing") or {}
        glossary = SCENARIO_GLOSSARY["search"]
    elif mode == "supply_audit":
        m = core.get("supply_audit") or {}
        glossary = SCENARIO_GLOSSARY["supply_audit"]
    else:
        m = core.get("channel_compare") or {}
        glossary = SCENARIO_GLOSSARY["compare"]

    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or ds.get("data_hygiene") or {}
    dual = payload.get("risk_dual_track") or {}

    lines: List[str] = [
        f"# {meta['brief_prefix']} · {target}",
        "",
        "## 一、主要发现",
        "",
    ]
    for c in (m.get("executive_highlights") or [])[:4]:
        lines.append(f"- **【{c.get('tag', '核查说明')}】{c.get('title', '')}**：{highlight_conclusion_markdown(c.get('body', ''))}")

    lines.extend([
        "",
        "## 二、口径与边界",
        "",
        f"- **数据范围**：{highlight_conclusion_markdown(cf.get('data_scope') or '-')}",
        f"- **参考依据**：{sanitize_scope_copy(cf.get('reference_basis') or '-')}",
        f"- **需要注意的点**：{sanitize_scope_copy(cf.get('attention_text') or '-')}",
        "",
    ])

    if dual.get("current_items") or dual.get("historical_items"):
        lines.extend([
            "## 三、风险时效分层（当前存续/近12月 vs 历史已结）",
            "",
            f"- **核查结果**：{sanitize_scope_copy(dual.get('verdict') or '-')}（时间切分点：`{dual.get('cutoff_date', '-')}`）",
        ])
        cur = dual.get("current_items") or []
        hist = dual.get("historical_items") or []
        lines.append("- **当前存续 / 近12个月新增**：" + ("；".join(f"{x.get('category')}（{x.get('label')}）" for x in cur[:6]) if cur else "未检出当前在列或近12个月新增实质风险"))
        lines.append("- **历史已结 / 12个月前记录**：" + ("；".join(f"{x.get('category')}（{x.get('label')}）" for x in hist[:6]) if hist else "未检出12个月前历史记录"))
        lines.append("")

    # Core metrics table (matches data.json metrics exactly for cross-file consistency)
    metrics = [x for x in (payload.get("metrics") or []) if isinstance(x, Mapping) and x.get("value") not in (None, "", "-")]
    if metrics:
        lines.extend(["## 四、核心量化指标一览", "", "| 指标 | 数值 | 口径说明 |", "| --- | --- | --- |"])
        for mt in metrics[:10]:
            lines.append(f"| **{mt['label']}** | `{mt['value']}` | {sanitize_scope_copy(mt.get('hint') or '-')} |")
        lines.append("")

    # Mode-specific highlight list
    if mode == "search":
        lines.extend(["## 五、Top 候选经销商准入评分清单", "", "| # | 经销商名称 | 注册地 | 注册资本 | 当前风险 | 历史记录 | 评分/分层 |", "| ---: | --- | --- | --- | --- | --- | --- |"])
        for i, x in enumerate(m.get("shortlist") or [], 1):
            lines.append(f"| {i} | **{x['name']}** | {x.get('province', '-')} | {x.get('reg_capital', '-')} | {x.get('current_risk_flags', '-')} | {x.get('historical_risk_flags', '-')} | `{x.get('score')}分` / {_channel_tier_label(x.get('tier'))} |")
        lines.append("")
    elif mode == "supply_audit":
        lines.extend(["## 五、高频客户与核心客商风险核查要点", ""])
        for c in (m.get("all_customers") or [])[:8]:
            lines.append(f"- **核心客户**：`{c['name']}`（{c['sector']} · {c['province']}）｜合作 `{c['cooperation_times']} 次`｜披露额 {c['amount_display']}｜最近 {c['latest_date']}")
        lines.append("")
        for p in (m.get("counterparty_probes") or [])[:8]:
            lines.append(f"- **[{p.get('severity')}]** `{p.get('name')}`（{p.get('role')}）｜当前：{p.get('current_risk_flags')}｜历史：{p.get('historical_risk_flags')}｜关联：{p.get('related_party_clues')}")
        lines.append("")
    else:
        lines.extend(["## 五、重合客户与仅单方样本可见的重复合作客户", ""])
        overlaps = list(m.get("overlapping_customers") or [])
        if overlaps:
            for o in overlaps[:12]:
                lines.append(f"- **重合客户**：`{o['customer']}`（{o['sector']} · {o['province']}）｜{o['breakdown_display']}｜主导方：`{o['leader']}`")
        else:
            lines.append("- 当前客户样本暂未检出重合主体。")
        lines.append(f"- **重合上游供应商**：`{len(m.get('overlapping_suppliers') or [])} 家`（按本次纳入的记录核对）。")
        lines.append("")

    lines.extend([
        "## 六、数据问题发现以及处理方式",
        "",
        f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text') or '已完成主体去重与异常噪声清洗。')}",
        "",
        "## 七、指标口径与专业术语注释",
        "",
    ])
    for t, d in glossary:
        lines.append(f"- **{t}**：{d}")
    lines.extend([
        "",
        "---",
        f"注：完整交互式看板、离线矢量图表、可编辑 Excel 台账与 Word 专报请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成时间：{gen_date}）。",
    ])
    return sanitize_scope_copy("\n".join(lines).rstrip() + "\n")

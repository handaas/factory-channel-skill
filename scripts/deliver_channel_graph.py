#!/usr/bin/env python3
"""Offline interactive Supply-Chain Upstream-Downstream Network Graph HTML generator."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from channel_network_model import build_channel_network_model
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _short(name: str, limit: int = 16) -> str:
    return name if len(name) <= limit else name[: limit - 1] + "…"


def _svg_network_diagram(model: Mapping[str, Any]) -> str:
    """Deterministic inline bipartite-hub SVG placing Suppliers left -> Target center -> Customers right."""
    center_name = str(model.get("subject_name") or "目标企业")
    sup = list(model.get("suppliers") or [])[:8]
    cus = list(model.get("customers") or [])[:8]
    # Also surface top search rows as unconfirmed channel candidates when suppliers/customers are sparse
    cand = list(model.get("search_rows") or [])[:6]
    if not sup and not cus and cand:
        cus = [{"name": str(x.get("渠道/供应商名称") or x.get("企业名称") or "-"), "relation": "检索候选"} for x in cand]

    rows_n = max(len(sup), len(cus), 1)
    h = max(340, rows_n * 54 + 80)
    w = 960
    cy = h / 2.0
    parts: List[str] = [
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-height:520px;background:#fafcff;border:1px solid #dbe3ef;border-radius:10px;" xmlns="http://www.w3.org/2000/svg">',
        '<defs><marker id="arrSup" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#0284c7"/></marker>'
        '<marker id="arrCus" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 1 L 10 5 L 0 9 z" fill="#059669"/></marker></defs>',
        f'<text x="140" y="28" text-anchor="middle" font-size="12" font-weight="700" fill="#0b3768">上游供应商 / 供给节点（{len(sup)}）</text>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-size="12" font-weight="700" fill="#0b3768">核心企业</text>',
        f'<text x="{w-140}" y="28" text-anchor="middle" font-size="12" font-weight="700" fill="#0b3768">下游客户 / 渠道节点（{len(cus)}）</text>',
    ]
    # Draw edges first
    for i, _ in enumerate(sup):
        ny = 68 + (i + 0.5) * ((h - 90) / max(len(sup), 1))
        parts.append(f'<path d="M 250 {ny:.1f} C 330 {ny:.1f}, 340 {cy:.1f}, 390 {cy:.1f}" fill="none" stroke="#0284c7" stroke-width="1.6" marker-end="url(#arrSup)"/>')
    for i, _ in enumerate(cus):
        ny = 68 + (i + 0.5) * ((h - 90) / max(len(cus), 1))
        parts.append(f'<path d="M 570 {cy:.1f} C 620 {cy:.1f}, 630 {ny:.1f}, 710 {ny:.1f}" fill="none" stroke="#059669" stroke-width="1.6" marker-end="url(#arrCus)"/>')

    # Center node
    parts.append(f'<rect x="392" y="{cy-26:.1f}" width="176" height="52" rx="8" fill="#0b3768" stroke="#0b3768"/>')
    parts.append(f'<text x="480" y="{cy+4:.1f}" text-anchor="middle" font-size="12" font-weight="700" fill="#ffffff">{_esc(_short(center_name, 13))}</text>')

    # Supplier boxes
    for i, s in enumerate(sup):
        ny = 68 + (i + 0.5) * ((h - 90) / max(len(sup), 1))
        parts.append(f'<rect x="28" y="{ny-19:.1f}" width="220" height="38" rx="6" fill="#e0f2fe" stroke="#0284c7"/>')
        parts.append(f'<text x="138" y="{ny-1:.1f}" text-anchor="middle" font-size="11" font-weight="600" fill="#0f172a">{_esc(_short(str(s.get("name") or "-"), 15))}</text>')
        parts.append(f'<text x="138" y="{ny+13:.1f}" text-anchor="middle" font-size="9.5" fill="#475569">{_esc(_short(str(s.get("relation") or "-"), 18))}</text>')

    # Customer boxes
    for i, c in enumerate(cus):
        ny = 68 + (i + 0.5) * ((h - 90) / max(len(cus), 1))
        parts.append(f'<rect x="712" y="{ny-19:.1f}" width="220" height="38" rx="6" fill="#dcfce7" stroke="#059669"/>')
        parts.append(f'<text x="822" y="{ny-1:.1f}" text-anchor="middle" font-size="11" font-weight="600" fill="#0f172a">{_esc(_short(str(c.get("name") or "-"), 15))}</text>')
        parts.append(f'<text x="822" y="{ny+13:.1f}" text-anchor="middle" font-size="9.5" fill="#475569">{_esc(_short(str(c.get("relation") or "-"), 18))}</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def render_channel_graph_html(payload: Mapping[str, Any]) -> str:
    """Render offline interactive Supply-Chain & Channel Relation Graph HTML with L3/L4 forensics & opt-in hiding."""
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
    suppliers = list(model.get("suppliers") or []) if extended_enabled else []
    customers = list(model.get("customers") or []) if extended_enabled else []
    search_rows = list(model.get("search_rows") or [])

    svg_model = {**model, "suppliers": suppliers, "customers": customers}
    svg_html = _svg_network_diagram(svg_model)
    combined_nodes = (
        [{"side": "上游供应商", **s} for s in suppliers]
        + [{"side": "下游客户", **c} for c in customers]
        + [{"side": "检索候选池(未核归属)", "name": str(r.get("渠道/供应商名称") or r.get("企业名称") or "-"), "relation": "关键词搜索", "amount_or_share": str(r.get("注册资本") or "-"), "date": str(r.get("成立时间") or "-"), "products": str(r.get("主营产品") or "-")} for r in search_rows]
    )
    init_rows = "".join(
        f'<tr><td><span class="badge">{_esc(n.get("side"))}</span></td>'
        f'<td><strong>{_esc(n.get("name"))}</strong></td>'
        f'<td>{_esc(n.get("relation"))}</td>'
        f'<td>{_esc(n.get("amount_or_share"))}</td>'
        f'<td>{_esc(n.get("date"))}</td>'
        f'<td>{_esc(n.get("products"))}</td></tr>'
        for n in combined_nodes
    ) or '<tr><td colspan="6" style="color:#64748b;">当前未返回上下游关联或搜索节点明细。</td></tr>'

    kv_cards = "".join(
        f'<div class="kv"><div class="k">{_esc(k)}</div><div class="v">{_esc(v)}</div></div>'
        for k, v in (model.get("analysis_kv") or {}).items()
    )

    hygiene_bar = (
        f'<div class="hygiene-bar"><strong>MCP 首步数据质检：</strong>{_esc(hygiene.get("summary_text"))}</div>'
        if hygiene.get("summary_text") else ""
    )

    # L3 Forensics panels (Dual-Role Round-Tripping & Repeat Cooperation)
    l3_panels: List[str] = []
    if extended_enabled and forensics:
        dual_alerts = list(forensics.get("dual_role_alerts") or [])
        if dual_alerts:
            da_tr = "".join(
                f'<tr><td><strong>{_esc(x["partner"])}</strong></td><td>{_esc(x["customer_detail"])}</td>'
                f'<td>{_esc(x["supplier_detail"])}</td><td><span class="badge badge-warn">{_esc(x["alert_level"])}</span></td>'
                f'<td>{_esc(x["note"])}</td></tr>'
                for x in dual_alerts
            )
            l3_panels.append(
                f'<section class="card"><div class="panel-title">L3 客商同体/循环贸易预警（Dual-Role Round-Tripping · 命中 {len(dual_alerts)} 家）</div>'
                '<div style="overflow-x:auto;"><table><thead><tr><th>双角色主体</th><th>下游客户侧线索</th><th>上游供应商侧线索</th><th>预警等级</th><th>核查建议</th></tr></thead>'
                f'<tbody>{da_tr}</tbody></table></div></section>'
            )
        rep_rows = list(forensics.get("repeat_partners") or [])
        if rep_rows:
            rp_tr = "".join(
                f'<tr><td><strong>{_esc(x["partner"])}</strong></td><td><span class="badge">{_esc(x["side"])}</span></td>'
                f'<td><strong>{_esc(x["occurrences"])} 次</strong></td><td>{_esc(x["note"])}</td></tr>'
                for x in rep_rows
            )
            l3_panels.append(
                f'<section class="card"><div class="panel-title">L3 高频复购与重复往来客商（{len(rep_rows)} 家）</div>'
                '<div style="overflow-x:auto;"><table><thead><tr><th>客商主体</th><th>方向</th><th>出现频次</th><th>取证解读</th></tr></thead>'
                f'<tbody>{rp_tr}</tbody></table></div></section>'
            )
        reg_rows = list(forensics.get("regional_clusters") or [])
        if reg_rows:
            rg_tags = " ".join(f'<span class="badge">{_esc(x["region"])} ({_esc(x["count"])})</span>' for x in reg_rows)
            l3_panels.append(
                f'<section class="card"><div class="panel-title">L3 客商显式区域聚集</div><div style="display:flex;flex-wrap:wrap;gap:8px;">{rg_tags}</div></section>'
            )

    # L4 Cross-MCP Counterparty Related-Party & Risk Contagion panel (STRICTLY hidden when deep_probe_enabled=False)
    l4_panel = ""
    if deep_probe_enabled and forensics:
        cp_probes = list(forensics.get("counterparty_probes") or [])
        if cp_probes:
            cp_tr = "".join(
                f'<tr><td><strong>{_esc(x.get("name"))}</strong></td><td>{_esc(x.get("role"))}</td><td>{_esc(x.get("legal_rep"))}</td>'
                f'<td>{_esc(x.get("related_party_clues"))}</td><td>{_esc(x.get("risk_score"))} / {_esc(x.get("risk_level"))}</td>'
                f'<td>{_esc(x.get("risk_flags"))}</td><td><span class="badge {"badge-warn" if x.get("severity")=="高关注" else ""}">{_esc(x.get("severity"))}</span></td></tr>'
                for x in cp_probes
            )
            l4_panel = (
                f'<section class="card"><div class="panel-title">L4 核心客商隐性关联交易与司法风险传导穿透（已探测 {len(cp_probes)} 家）</div>'
                '<div style="overflow-x:auto;"><table><thead><tr><th>客商主体</th><th>上下游角色</th><th>法定代表人</th><th>隐性股权/高管关联排查</th><th>风险评分/等级</th><th>司法风险提示</th><th>关注等级</th></tr></thead>'
                f'<tbody>{cp_tr}</tbody></table></div></section>'
            )
        else:
            l4_panel = (
                '<section class="card"><div class="panel-title">L4 核心客商隐性关联交易与司法风险传导穿透</div>'
                f'<p style="font-size:12.5px;color:var(--muted);margin:0;">已跨工商/风险 MCP 穿透 {_esc(fkpis.get("probed_counterparties", 0))} 家主体，暂未检出隐性关联交易或司法红线传导。</p></section>'
            )

    sub_parts: List[str] = []
    if extended_enabled:
        sub_parts.append(f"上游供应商 {len(suppliers)} 家")
        sub_parts.append(f"下游客户 {len(customers)} 家")
        if forensics:
            sub_parts.append(f"客商同体预警 {fkpis.get('dual_role_count', 0)} 家")
    sub_parts.append(f"渠道搜索候选 {len(search_rows)} 家")
    if deep_probe_enabled and forensics:
        sub_parts.append(f"L4 客商穿透 {fkpis.get('probed_counterparties', 0)} 家")

    side_options = ['<option value="">全部节点</option>']
    if extended_enabled:
        side_options.append('<option value="上游供应商">上游供应商</option>')
        side_options.append('<option value="下游客户">下游客户</option>')
    side_options.append('<option value="检索候选池(未核归属)">检索候选池</option>')

    ch_json = json.dumps({"subject": model.get("subject_name"), "nodes": combined_nodes}, ensure_ascii=False).replace("</", "<\\/")

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(model.get('subject_name'))} · 供应链上下游关系图谱</title>
<style>
:root{{--bg:#f4f7fb;--card:#fff;--ink:#0f172a;--muted:#475569;--navy:#0b3768;--accent:#0284c7;--border:#dbe3ef;--amber-bg:#fef3c7;--amber-fg:#92400e;--badge:#e8f1fa;--badge-fg:#0b3768;}}
body.theme-dark{{--bg:#0b1220;--card:#111a2e;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1e3a5f;--accent:#38bdf8;--border:#24324d;--amber-bg:#3b2d12;--amber-fg:#fcd34d;--badge:#1b2c48;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:var(--navy);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}} .topbar .sub{{font-size:12px;opacity:.85;margin-top:4px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.wrap{{max-width:1280px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--amber-bg);color:var(--amber-fg);border-left:4px solid #d97706;padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.hygiene-bar{{background:var(--card);border:1px solid var(--border);border-left:4px solid var(--accent);padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:16px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:10px;border-bottom:2px solid var(--border);padding-bottom:6px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.kv-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px;}}
.kv{{border:1px solid var(--border);border-radius:6px;padding:8px 10px;}} .kv .k{{font-size:11px;color:var(--muted);}} .kv .v{{font-size:12.5px;font-weight:600;margin-top:2px;}}
.filter-bar{{display:flex;gap:12px;flex-wrap:wrap;align-items:end;margin-bottom:10px;}}
.fgroup{{display:flex;flex-direction:column;gap:4px;min-width:160px;}} .fgroup label{{font-size:11.5px;color:var(--muted);}}
select,input{{padding:6px 9px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12px;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}} th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;}}
.badge-warn{{background:#fee2e2;color:#991b1b;}}
@media print{{.actions,.filter-bar{{display:none !important;}}}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <h1>{_esc(model.get('subject_name'))} · 供应链上下游关系交互图谱</h1>
    <div class="sub">{_esc(" ｜ ".join(sub_parts))}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换暗夜/晴空</button>
    <button class="btn" id="btnCsv" type="button">导出节点台账 CSV</button>
    <button class="btn" onclick="window.print()" type="button">打印 / 存PDF</button>
  </div>
</header>
<main class="wrap">
  <div class="notice"><strong>口径边界：</strong>{_esc(model.get('methodology_note'))}</div>
  {hygiene_bar}
  <section class="card"><div class="panel-title">上下游生态有向拓扑图（离线静态矢量图）</div>{svg_html}</section>
  {f'<section class="card"><div class="panel-title">渠道规模同行参考位置</div><div class="kv-grid">{kv_cards}</div></section>' if kv_cards else ''}
  {"".join(l3_panels)}
  {l4_panel}
  <section class="card">
    <div class="panel-title">生态伙伴与候选节点清单（<span id="nCnt">{len(combined_nodes)}</span> 家）</div>
    <div class="filter-bar">
      <div class="fgroup"><label>节点方向</label><select id="fSide">{"".join(side_options)}</select></div>
      <div class="fgroup" style="flex:1;"><label>企业名称 / 主营产品过滤</label><input id="fKw" type="text" placeholder="输入企业名、产品关键词..."></div>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead><tr><th>方向/角色</th><th>企业名称</th><th>关联来源</th><th>规模/资本线索</th><th>日期/成立</th><th>产品/标的</th></tr></thead>
        <tbody id="nBody">{init_rows}</tbody>
      </table>
    </div>
  </section>
</main>
<script>
const CH_DATA = {ch_json};
(function(){{
  const fSide=document.getElementById('fSide'), fKw=document.getElementById('fKw'), tbody=document.getElementById('nBody');
  function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
  function render(){{
    const sd=fSide.value, kw=fKw.value.trim().toLowerCase();
    const rows=CH_DATA.nodes.filter(n=>{{
      if(sd && n.side!==sd) return false;
      if(kw && !(n.name+' '+n.products+' '+n.relation).toLowerCase().includes(kw)) return false;
      return true;
    }});
    document.getElementById('nCnt').textContent=rows.length;
    tbody.innerHTML=rows.length ? rows.map(n=>'<tr><td><span class="badge">'+esc(n.side)+'</span></td><td><strong>'+esc(n.name)+'</strong></td><td>'+esc(n.relation)+'</td><td>'+esc(n.amount_or_share)+'</td><td>'+esc(n.date)+'</td><td>'+esc(n.products)+'</td></tr>').join('') : '<tr><td colspan="6" style="color:#64748b;">当前筛选条件下无节点。</td></tr>';
  }}
  fSide.addEventListener('input',render); fKw.addEventListener('input',render);
  document.getElementById('btnTheme').onclick=()=>document.body.classList.toggle('theme-dark');
  document.getElementById('btnCsv').onclick=()=>{{
    const head=['方向','企业名称','关联来源','规模线索','日期','产品/标的'];
    const lines=[head.join(',')].concat(CH_DATA.nodes.map(n=>[n.side,n.name,n.relation,n.amount_or_share,n.date,n.products].map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')));
    const blob=new Blob(['\\uFEFF'+lines.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
    const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download=(CH_DATA.subject||'企业')+'_供应链生态节点.csv'; a.click();
  }};
}})();
</script>
</body>
</html>"""
    return html_doc

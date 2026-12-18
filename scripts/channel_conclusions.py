#!/usr/bin/env python3
"""Executive Conclusion Synthesis Engine for factory-channel-skill (Severity x Confidence ranked, sample-gated)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SEV_WEIGHT = {
    "P0红线": 100.0,
    "P0阻断": 100.0,
    "高关注": 86.0,
    "合规核查(控股/管理)": 82.0,
    "合规核查(集团关联)": 74.0,
    "合规核查": 74.0,
    "中关注": 66.0,
    "核心发现": 58.0,
    "样本观察": 48.0,
    "提示参考": 42.0,
}

_PROTECTED_PHRASES = (
    "未提供当事人角色",
    "未按事件去重",
    "跨产品数量不可相加",
    "不代表独立案件数",
    "负面舆情提示",
    "主体未确认",
    "未返回下游行业",
    "不作违法定性",
    "采购侧统计为空，不能据此宣称该企业存在采购需求",
)

_PROTECTED_FEATURES = (
    "司法记录核验",
    "关联投资与司法暴露",
    "扩张活动与司法暴露",
    "扩张活动交叉线索",
    "采购与中标角色区分",
    "负面舆情提示",
)

_GAP_PREFIXES = ("主体解析受阻", "数据缺口", "数据状态", "输入未唯一")

_HEDGE_ONLY_RE = re.compile(
    r"(仅描述|仅表示|仅为|仅说明|仅按|不能据此|不代表|不等同|不直接|不作|不推断|不足以)"
)
_ACTION_RE = re.compile(r"(建议|优先|应当|核查|核验|跟进|重点|立即|纳入|锁定|预警|排查|切入|拓展)")


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _num(v: Any) -> Optional[float]:
    if v in (None, "", "-", "—") or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def _is_blocked_or_empty(report: Mapping[str, Any]) -> bool:
    subj = report.get("subject") or {}
    ds = report.get("data_source") or {}
    qr = ds.get("quality_report") or {}
    if subj.get("blocked_reason") or subj.get("requires_confirmation") or ds.get("blocked_reason"):
        return True
    if subj.get("resolved") is False:
        return True
    if "populated_sections" in qr and int(qr.get("populated_sections") or 0) == 0:
        return True
    return False


def _pagination_gate(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Compute sample-size gate and truncation status from pagination + data_hygiene."""
    ds = report.get("data_source") or {}
    pag = ds.get("pagination") or {}
    hyg = ds.get("data_hygiene") or {}
    truncated: List[Tuple[str, int, int]] = []
    max_total = 0
    total_fetched = 0
    items = pag.items() if isinstance(pag, Mapping) else []
    for lbl, info in items:
        if not isinstance(info, Mapping):
            continue
        f = int(info.get("fetched") or info.get("count") or 0)
        t = int(info.get("total") or 0)
        total_fetched += f
        max_total = max(max_total, t)
        if t > f and f > 0:
            truncated.append((str(lbl), f, t))
    clean_n = int(hyg.get("clean_records") or hyg.get("clean_rows") or hyg.get("raw_records") or hyg.get("raw_total") or total_fetched or 0)
    small_truncated = any(f < 30 and t > f for _, f, t in truncated)
    return {
        "clean_n": clean_n,
        "max_total": max_total,
        "truncated": truncated,
        "small_truncated": small_truncated,
    }


def _detail_conf(sample_n: int, gate: Mapping[str, Any], *, is_stats: bool = False, is_l4: bool = False) -> Tuple[str, float]:
    if is_l4:
        return "高置信(多维交叉核对)", 1.0
    if is_stats:
        return "高置信(全量统计)", 0.95
    trunc = gate.get("truncated") or []
    if sample_n >= 30:
        return f"中置信(样本{sample_n}条)", 0.85
    if trunc and sample_n > 0:
        lbl, f, t = trunc[0]
        return f"样本观察({f}/{t}条，可扩样复核)", 0.68
    if sample_n > 0:
        return f"样本观察(样本{sample_n}条)", 0.72
    return "线索观察(待补采)", 0.60


def _mk(
    severity: str,
    confidence: str,
    conf_score: float,
    layer: str,
    headline: str,
    evidence: str,
    action: str,
) -> Dict[str, Any]:
    sev = severity.strip() or "核心发现"
    w = _SEV_WEIGHT.get(sev, 52.0) * max(0.5, min(1.0, conf_score))
    act = action.strip().rstrip("。")
    if not act.startswith("建议"):
        act = "建议" + act
    hl = headline.strip().rstrip("。")
    ev = evidence.strip().rstrip("。")
    return {
        "severity": sev,
        "confidence": confidence,
        "score": round(w, 1),
        "layer": layer,
        "headline": hl,
        "evidence": ev,
        "action": act + "。",
        "summary_line": f"【{sev}｜{confidence}】{hl}；{act}。",
    }


def _apply_conclusions(
    report: Dict[str, Any],
    forensics_key: str,
    findings: List[Dict[str, Any]],
    *,
    consolidated_limit_note: str = "",
) -> Dict[str, Any]:
    if not findings:
        return report

    # Deduplicate by headline prefix and rank by severity * confidence
    seen: set[str] = set()
    uniq: List[Dict[str, Any]] = []
    for item in sorted(findings, key=lambda x: (-float(x.get("score") or 0), x.get("headline", ""))):
        key = re.sub(r"\s+", "", item.get("headline", ""))[:26]
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(item)

    top = uniq[:6]
    for idx, item in enumerate(top, 1):
        item["rank"] = idx

    # Store structured conclusions under forensics (never affects quality_report section count)
    core = report.setdefault("core_analysis", {})
    fobj = core.get(forensics_key)
    if isinstance(fobj, dict):
        fobj["synthesized_conclusions"] = top
    else:
        report["synthesized_conclusions"] = top

    # 1. Wire executive_summary: preserve leading gap lines, then Top 5 ranked conclusions
    existing_exec = list(report.get("executive_summary") or [])
    gap_lines = [str(x) for x in existing_exec if any(str(x).startswith(p) for p in _GAP_PREFIXES)]
    new_exec = gap_lines + [c["summary_line"] for c in top[:5]]
    report["executive_summary"] = list(dict.fromkeys(new_exec))

    # 2. Wire insights: prepend actionable forensic insights + retain protected compliance insights
    old_insights = [x for x in (report.get("insights") or []) if isinstance(x, Mapping)]
    protected: List[Dict[str, Any]] = []
    other_informative: List[Dict[str, Any]] = []
    for ins in old_insights:
        feat = str(ins.get("feature") or "")
        blob = f"{feat} {ins.get('evidence', '')} {ins.get('interpretation', '')}"
        if feat in _PROTECTED_FEATURES or any(p in blob for p in _PROTECTED_PHRASES):
            protected.append(dict(ins))
        elif _ACTION_RE.search(str(ins.get("interpretation") or "")) and not _HEDGE_ONLY_RE.search(str(ins.get("interpretation") or "")):
            other_informative.append(dict(ins))

    synth_insights: List[Dict[str, Any]] = [
        {
            "feature": f"[{c['severity']}] {c['layer']}",
            "evidence": f"{c['evidence']}（{c['confidence']}）。",
            "interpretation": f"{c['headline']}；{c['action']}",
        }
        for c in top[:5]
    ]
    report["insights"] = synth_insights + protected + other_informative[:2]

    # 3. Consolidate boundary disclaimer once in caliber.limit
    caliber = report.get("caliber")
    if isinstance(caliber, dict):
        gate = _pagination_gate(report)
        extra_bits: List[str] = []
        if consolidated_limit_note and consolidated_limit_note not in str(caliber.get("limit") or ""):
            extra_bits.append(consolidated_limit_note)
        if gate["small_truncated"]:
            lbl, f, t = gate["truncated"][0]
            gate_txt = f"采样边界提示：{lbl}当前仅采集 {f}/{t} 条，明细级规律标注为「样本观察」，如需全量统计可扩大分页采样范围复核。"
            if "采样边界提示" not in str(caliber.get("limit") or ""):
                extra_bits.append(gate_txt)
        if extra_bits:
            caliber["limit"] = (str(caliber.get("limit") or "").rstrip("；。") + "；" + "；".join(extra_bits)).lstrip("；")

    return report


def _extract_findings(report: Mapping[str, Any]) -> List[Dict[str, Any]]:
    core = report.get("core_analysis") or {}
    f = core.get("channel_forensics") or {}
    fk = f.get("summary_kpis") or {}
    gate = _pagination_gate(report)
    out: List[Dict[str, Any]] = []

    duals = list(f.get("dual_role_alerts") or [])
    if duals:
        conf, cs = _detail_conf(len(duals), gate, is_stats=True)
        out.append(_mk(
            "高关注", conf, cs, "客商同体循环交易预警",
            f"检出 {len(duals)} 家主体同时出现在上下游名录（首家：{duals[0].get('partner')}）",
            f"{duals[0].get('customer_detail', '-')} ｜ {duals[0].get('supplier_detail', '-')}",
            "重点核查委托加工抵消、贸易走账或关联对倒交易实质",
        ))

    c_cnt, s_cnt = int(fk.get("customer_count") or 0), int(fk.get("supplier_count") or 0)
    if c_cnt or s_cnt:
        conf, cs = _detail_conf(c_cnt + s_cnt, gate)
        out.append(_mk(
            "核心发现", conf, cs, "上下游客商集中度与高频合作",
            f"清洗后识别下游客户 {c_cnt} 家（Top5 占比 {fk.get('customer_top5_share', '-')}）、上游供应商 {s_cnt} 家（Top5 占比 {fk.get('supplier_top5_share', '-')}），高频合作方 {fk.get('repeat_partner_count', 0)} 家",
            f"显式地域聚集 Top 省：{'、'.join(r['region'] for r in (f.get('regional_clusters') or [])[:3]) or '-'}",
            "围绕高频复购客商核查供应链议价权与单一客商依赖风险",
        ))

    cps = list(f.get("counterparty_probes") or [])
    if cps:
        rel_n = int(fk.get("related_party_hits") or 0)
        risk_n = int(fk.get("risk_contagion_hits") or 0)
        high_n = int(fk.get("current_high_hits") or 0)
        hist_n = int(fk.get("historical_only_hits") or 0)
        conf, cs = _detail_conf(len(cps), gate, is_l4=True)
        out.append(_mk(
            "高关注" if (rel_n > 0 or high_n > 0) else ("中关注" if risk_n > 0 else "核心发现"),
            conf, cs, "客商隐性关联与当前/历史风险传导",
            f"已核查 {len(cps)} 家主要客户和供应商。{rel_n} 家有股权或高管关联线索，{risk_n} 家有近12个月或仍有效的风险记录（其中 {high_n} 家有高风险记录），另有 {hist_n} 家仅有12个月前的记录",
            f"首要核查客商：{cps[0].get('name', '-')}（{cps[0].get('risk_level', '-')}｜{cps[0].get('current_risk_flags', cps[0].get('risk_flags', '-'))}）",
            "对有当前高风险记录的客商，建议核实履约保障或评估备选供应商。仅有历史记录的客商按常规流程复核，有关联线索的客商另行核实交易价格和条件",
        ))

    dual = report.get("risk_dual_track")
    if isinstance(dual, Mapping) and (dual.get("current_items") or dual.get("historical_items")):
        cur_items = list(dual.get("current_items") or [])
        hist_items = list(dual.get("historical_items") or [])
        has_high = any(x.get("severity") == "high" for x in cur_items)
        out.append(_mk(
            "高关注" if has_high else ("中关注" if cur_items else "核心发现"),
            "高置信(风险时效切分)", 0.96, "目标企业自身司法风险时效分层",
            f"按切分点 {dual.get('cutoff_date', '-')} 划分：当前存续/近12月涉诉动态 {len(cur_items)} 类，12个月前历史记录 {len(hist_items)} 类（{dual.get('verdict', '-')}）",
            "；".join(str(x.get("label") or "") for x in (cur_items[:2] or hist_items[:2])),
            "聚焦近12个月新增诉讼进展与履约影响，历史已结或超期记录仅作背景参考",
        ))
    return out


def synthesize_channel_conclusions(report: Dict[str, Any]) -> Dict[str, Any]:
    """Synthesize top ranked, numbered, confidence-tagged, actionable conclusions from L3+L4 forensics."""
    if not isinstance(report, dict) or _is_blocked_or_empty(report):
        return report
    findings = _extract_findings(report)
    if not findings:
        return report
    return _apply_conclusions(
        report,
        "channel_forensics",
        findings,
        consolidated_limit_note="所有口径局限与样本边界已统一收口至本附录，结论严格基于已返回客观数据与标注置信度。",
    )

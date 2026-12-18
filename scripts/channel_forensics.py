#!/usr/bin/env python3
"""L3 concentration, repeat cooperation, dual-role round-tripping & regional clustering + L4 counterparty probe for factory-channel-skill."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Mapping, Optional, Sequence


_PROVINCE_PAT = re.compile(
    r"(北京|上海|天津|重庆|广东|浙江|江苏|四川|湖北|湖南|福建|山东|河南|河北|安徽|江西|陕西|山西|辽宁|吉林|黑龙江|广西|云南|贵州|海南|甘肃|青海|内蒙古|宁夏|新疆|西藏)"
)
_CITY_TO_PROV = {
    "广州": "广东", "深圳": "广东", "佛山": "广东", "东莞": "广东", "珠海": "广东", "惠州": "广东",
    "杭州": "浙江", "宁波": "浙江", "温州": "浙江", "苏州": "江苏", "南京": "江苏", "无锡": "江苏", "常州": "江苏",
    "成都": "四川", "武汉": "湖北", "长沙": "湖南", "厦门": "福建", "福州": "福建", "青岛": "山东", "济南": "山东",
    "郑州": "河南", "合肥": "安徽", "西安": "陕西", "沈阳": "辽宁", "大连": "辽宁",
}


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _norm_name(name: str) -> str:
    s = _s(name, "").replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return "" if s in ("", "-") else s.casefold()


def _infer_region(row: Mapping[str, Any]) -> str:
    for k in ("region", "province", "city", "area", "address"):
        v = _s(row.get(k), "")
        if v and v != "-":
            m = _PROVINCE_PAT.search(v)
            if m:
                return m.group(1)
            for c, p in _CITY_TO_PROV.items():
                if c in v:
                    return p
    return ""


def _build_dry_run_forensics(
    subject_name: str,
    *,
    extended_enabled: bool,
    deep_probe_enabled: bool,
) -> Dict[str, Any]:
    cp_probes = (
        [
            {
                "name": "示例精密部件贸易有限公司（样例）",
                "role": "下游客户+上游供应商",
                "legal_rep": "张某（样例）",
                "related_party_clues": "【样例演练】董监高/法人交叉任职(张某)、共同上层股东(示例控股)",
                "is_related_party": True,
                "risk_level": "高风险关注",
                "current_risk_flags": "被执行人(1)、开庭公告(2)",
                "historical_risk_flags": "历史裁判文书(3)",
                "current_risk_count": 2,
                "current_high_count": 1,
                "historical_risk_count": 1,
                "latest_current_date": "2026-08-15",
                "risk_flags": "当前：被执行人(1)、开庭公告(2) ｜ 历史：历史裁判文书(3)",
                "has_risk_contagion": True,
                "has_historical_only": False,
                "severity": "高关注",
            },
            {
                "name": "示例华东智能整机股份有限公司（样例）",
                "role": "下游客户",
                "legal_rep": "李某（样例）",
                "related_party_clues": "暂未检出显性股权/高管关联",
                "is_related_party": False,
                "risk_level": "低风险清洁",
                "current_risk_flags": "当前/近12月无新增",
                "historical_risk_flags": "无历史记录",
                "current_risk_count": 0,
                "current_high_count": 0,
                "historical_risk_count": 0,
                "latest_current_date": "-",
                "risk_flags": "在已查当前及历史记录中未发现高风险司法事项",
                "has_risk_contagion": False,
                "has_historical_only": False,
                "severity": "正常参考",
            },
        ]
        if deep_probe_enabled
        else []
    )
    if not extended_enabled:
        return {
            "dry_run": True,
            "extended_enabled": False,
            "deep_probe_enabled": bool(deep_probe_enabled),
            "summary_kpis": {
                "customer_count": 0,
                "supplier_count": 0,
                "dual_role_count": 0,
                "repeat_partner_count": 0,
                "probed_counterparties": len(cp_probes),
                "related_party_hits": sum(1 for x in cp_probes if x["is_related_party"]),
                "risk_contagion_hits": sum(1 for x in cp_probes if x["has_risk_contagion"]),
            },
            "dual_role_alerts": [],
            "repeat_partners": [],
            "regional_clusters": [],
            "counterparty_probes": cp_probes,
            "probe_errors": [],
            "methodology": "【样例演练】基础模式未调用扩展上下游客户/供应商接口。",
        }

    return {
        "dry_run": True,
        "extended_enabled": True,
        "deep_probe_enabled": bool(deep_probe_enabled),
        "summary_kpis": {
            "customer_count": 4,
            "supplier_count": 3,
            "dual_role_count": 1,
            "repeat_partner_count": 2,
            "probed_counterparties": len(cp_probes),
            "related_party_hits": sum(1 for x in cp_probes if x["is_related_party"]),
            "risk_contagion_hits": sum(1 for x in cp_probes if x["has_risk_contagion"]),
        },
        "dual_role_alerts": [
            {
                "partner": "示例精密部件贸易有限公司（样例）",
                "customer_detail": "下游客户｜精密结构件采购（样例）",
                "supplier_detail": "上游供应商｜通用元器件供货（样例）",
                "alert_level": "高关注（客商同体预警）",
                "note": f"【样例演练】该主体同时出现在 {subject_name} 客户与供应商名录中，需核验委托加工抵消、贸易走账或循环交易风险",
            }
        ],
        "repeat_partners": [
            {"partner": "示例华东智能整机股份有限公司（样例）", "side": "下游客户", "occurrences": 3, "note": "多批次/多记录高频复购合作（样例）"},
            {"partner": "示例精密部件贸易有限公司（样例）", "side": "客户+供应商", "occurrences": 2, "note": "双向往来主体，须核对贸易实质（样例）"},
        ],
        "regional_clusters": [
            {"region": "广东", "count": 3, "note": "客商显式区域字段汇总（样例）"},
            {"region": "江苏", "count": 2, "note": "客商显式区域字段汇总（样例）"},
        ],
        "counterparty_probes": cp_probes,
        "probe_errors": [],
        "methodology": "【样例演练】执行客商频次/集中度统计、客商同体循环交易预警与显式区域聚类，并核查核心客商的隐性关联关系与司法风险传导。",
    }


def build_channel_forensics(
    network_model: Mapping[str, Any],
    *,
    raw_customers: Sequence[Mapping[str, Any]] = (),
    raw_suppliers: Sequence[Mapping[str, Any]] = (),
    probe_result: Optional[Mapping[str, Any]] = None,
    extended_enabled: bool = True,
    deep_probe_enabled: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Compute L3 concentration, repeat cooperation, dual-role round-tripping & region clustering + L4 counterparty probe."""
    subject_name = _s(network_model.get("subject_name"), "目标企业")
    if dry_run:
        return _build_dry_run_forensics(
            subject_name,
            extended_enabled=extended_enabled,
            deep_probe_enabled=deep_probe_enabled,
        )

    customers = list(network_model.get("customers") or []) if extended_enabled else []
    suppliers = list(network_model.get("suppliers") or []) if extended_enabled else []

    # Track normalized names & repeat frequency across customer/supplier records
    cust_by_key: Dict[str, List[Mapping[str, Any]]] = {}
    supp_by_key: Dict[str, List[Mapping[str, Any]]] = {}
    for c in customers:
        k = _norm_name(str(c.get("name") or ""))
        if k:
            cust_by_key.setdefault(k, []).append(c)
    for s in suppliers:
        k = _norm_name(str(s.get("name") or ""))
        if k:
            supp_by_key.setdefault(k, []).append(s)

    # 1. Dual-role customer-AND-supplier round-tripping alerts
    dual_role_alerts: List[Dict[str, str]] = []
    for k in sorted(set(cust_by_key) & set(supp_by_key)):
        c0 = cust_by_key[k][0]
        s0 = supp_by_key[k][0]
        pname = _s(c0.get("name") or s0.get("name"))
        dual_role_alerts.append({
            "partner": pname,
            "customer_detail": f"下游客户（{len(cust_by_key[k])}条｜{_s(c0.get('products'))}）",
            "supplier_detail": f"上游供应商（{len(supp_by_key[k])}条｜{_s(s0.get('products'))}）",
            "alert_level": "高关注（客商同体预警）",
            "note": f"「{pname}」同时出现在客户与供应商名录中，建议核查是否存在委托加工、贸易走账、对倒或关联循环交易",
        })

    # 2. Repeat cooperation frequency (incorporating upstream cooperationTimes) & Top-5 concentration
    repeat_partners: List[Dict[str, Any]] = []
    for k in set(cust_by_key) | set(supp_by_key):
        c_rows = cust_by_key.get(k) or []
        s_rows = supp_by_key.get(k) or []
        cc = sum(max(1, int(x.get("cooperation_times") or 1)) for x in c_rows)
        sc = sum(max(1, int(x.get("cooperation_times") or 1)) for x in s_rows)
        tot = cc + sc
        if tot >= 2:
            sample = (c_rows or s_rows)[0]
            side = "客户+供应商" if (cc and sc) else ("下游客户" if cc else "上游供应商")
            repeat_partners.append({
                "partner": _s(sample.get("name")),
                "side": side,
                "occurrences": tot,
                "note": "双向角色交叉出现，需重点核验业务实质" if (cc and sc) else f"累计公开合作频次 {tot} 次，体现持续/高频往来线索",
            })
    repeat_partners.sort(key=lambda x: (-int(x["occurrences"]), x["partner"]))

    def _top5_concentration(rows: List[Mapping[str, Any]]) -> Dict[str, Any]:
        if not rows:
            return {"metric": "-", "top5_share_pct": "-", "sample_n": 0}
        amt_vals = sorted([float(r["amount_num"]) for r in rows if isinstance(r.get("amount_num"), (int, float)) and float(r["amount_num"]) > 0], reverse=True)
        if len(amt_vals) >= 2 and sum(amt_vals) > 0:
            cr5 = sum(amt_vals[:5]) / sum(amt_vals) * 100.0
            return {"metric": "金额口径(含金额样本)", "top5_share_pct": f"约 {cr5:.1f}%", "sample_n": len(amt_vals)}
        freq_vals = sorted([max(1, int(r.get("cooperation_times") or 1)) for r in rows], reverse=True)
        if sum(freq_vals) > 0:
            cr5 = sum(freq_vals[:5]) / sum(freq_vals) * 100.0
            return {"metric": "合作频次口径(当前页样本)", "top5_share_pct": f"约 {cr5:.1f}%", "sample_n": len(freq_vals)}
        return {"metric": "-", "top5_share_pct": "-", "sample_n": 0}

    cust_cr5 = _top5_concentration(customers)
    supp_cr5 = _top5_concentration(suppliers)

    # 3. Regional clustering (strictly single-counted from normalized customers + suppliers)
    reg_counter: Counter[str] = Counter()
    for row in list(customers) + list(suppliers):
        if isinstance(row, Mapping):
            rg = _infer_region(row)
            if rg:
                reg_counter[rg] += 1
    regional_clusters = [
        {"region": rg, "count": cnt, "note": "基于清洗后客商明细显式地域字段统计"}
        for rg, cnt in reg_counter.most_common(12)
    ]

    # 4. Counterparty probes (strictly empty when deep_probe_enabled is False)
    cp_probes = list((probe_result or {}).get("counterparty_probes") or []) if deep_probe_enabled else []
    probe_errors = list((probe_result or {}).get("errors") or []) if deep_probe_enabled else []

    return {
        "dry_run": False,
        "extended_enabled": bool(extended_enabled),
        "deep_probe_enabled": bool(deep_probe_enabled),
        "summary_kpis": {
            "customer_count": len(cust_by_key),
            "supplier_count": len(supp_by_key),
            "customer_top5_share": cust_cr5["top5_share_pct"],
            "supplier_top5_share": supp_cr5["top5_share_pct"],
            "dual_role_count": len(dual_role_alerts),
            "repeat_partner_count": len(repeat_partners),
            "probed_counterparties": len(cp_probes),
            "related_party_hits": sum(1 for x in cp_probes if x.get("is_related_party")),
            "risk_contagion_hits": sum(1 for x in cp_probes if x.get("has_risk_contagion")),
            "current_high_hits": sum(1 for x in cp_probes if int(x.get("current_high_count") or 0) > 0),
            "historical_only_hits": sum(1 for x in cp_probes if x.get("has_historical_only")),
        },
        "concentration": {"customers": cust_cr5, "suppliers": supp_cr5},
        "dual_role_alerts": dual_role_alerts,
        "repeat_partners": repeat_partners[:15],
        "regional_clusters": regional_clusters,
        "counterparty_probes": cp_probes,
        "probe_errors": probe_errors,
        "methodology": "基于清洗后客商明细核查 Top5 集中度、重复合作频次、客商同体循环交易预警与显式区域聚集；开启关联核查时同步核对核心客商的隐性关联关系与近期及历史司法记录。",
    }

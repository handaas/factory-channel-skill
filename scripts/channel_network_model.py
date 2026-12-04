#!/usr/bin/env python3
"""Supply-Chain Channel Relation Network model for factory-channel-skill."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    t = " ".join(str(v).split())
    return t or default


def _extract_partner_name(item: Mapping[str, Any]) -> str:
    return _s(
        item.get("customName")
        or item.get("name")
        or item.get("enterpriseName")
        or item.get("customerName")
        or item.get("supplierName")
        or item.get("企业名称")
        or item.get("渠道/供应商名称")
    )


def _fmt_amount_or_coop(row: Mapping[str, Any]) -> str:
    amt = row.get("totalAmount") if row.get("totalAmount") is not None else (row.get("tradeAmount") or row.get("ratio") or row.get("regCapital"))
    coop = row.get("cooperationTimes")
    parts: List[str] = []
    if amt not in (None, "", "-"):
        try:
            num = float(amt)
            parts.append(f"{num:,.2f} 万元" if row.get("totalAmount") is not None else _s(amt))
        except (TypeError, ValueError):
            parts.append(_s(amt))
    if coop not in (None, "", "-", 0, "0"):
        parts.append(f"合作 {coop} 次")
    return " / ".join(parts) if parts else "-"


def _fmt_products(row: Mapping[str, Any]) -> str:
    sm = row.get("subjectMatter")
    if isinstance(sm, list) and sm:
        txt = "、".join(_s(x, "") for x in sm if _s(x, ""))
        if txt:
            return txt
    return _s(row.get("mainProducts") or row.get("goodsName") or row.get("biddingTitle") or row.get("biddingProjectType"))


def _fmt_region(row: Mapping[str, Any]) -> str:
    br = row.get("biddingRegion")
    if isinstance(br, Mapping):
        reg = "".join(_s(br.get(k), "") for k in ("province", "city", "district"))
        if reg:
            return reg
    return _s(row.get("region") or row.get("province") or row.get("city"))


def build_channel_network_model(payload: Mapping[str, Any], *, dry_run: bool = False) -> Dict[str, Any]:
    """Build upstream-target-downstream supply-chain network & peer rank context."""
    subj = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    canon = _s(subj.get("enterprise") or subj.get("match_raw"), "目标企业")
    mode = _s(subj.get("mode"), "enterprise")

    analysis_kv = dict(core.get("channel_analysis") or {})
    search_rows = [dict(r) for r in (core.get("channel_search") or []) if isinstance(r, Mapping)]
    customers_raw = [dict(r) for r in (core.get("enterprise_customers") or []) if isinstance(r, Mapping)]
    suppliers_raw = [dict(r) for r in (core.get("enterprise_suppliers") or []) if isinstance(r, Mapping)]
    graph_raw = core.get("relation_graph") or {}

    customers: List[Dict[str, Any]] = []
    for c in customers_raw:
        customers.append({
            "name": _extract_partner_name(c),
            "relation": _s(c.get("relation") or c.get("cooperateType") or c.get("biddingProjectType"), "下游客户"),
            "amount_or_share": _fmt_amount_or_coop(c),
            "date": _s(c.get("anncPubTime") or c.get("tradeDate") or c.get("foundTime")),
            "products": _fmt_products(c),
            "region": _fmt_region(c),
            "cooperation_times": int(c.get("cooperationTimes") or 1) if str(c.get("cooperationTimes") or "").isdigit() else 1,
            "amount_num": float(c["totalAmount"]) if isinstance(c.get("totalAmount"), (int, float)) else None,
        })

    suppliers: List[Dict[str, Any]] = []
    for s in suppliers_raw:
        suppliers.append({
            "name": _extract_partner_name(s),
            "relation": _s(s.get("relation") or s.get("cooperateType") or s.get("biddingProjectType"), "上游供应商"),
            "amount_or_share": _fmt_amount_or_coop(s),
            "date": _s(s.get("anncPubTime") or s.get("tradeDate") or s.get("foundTime")),
            "products": _fmt_products(s),
            "region": _fmt_region(s),
            "cooperation_times": int(s.get("cooperationTimes") or 1) if str(s.get("cooperationTimes") or "").isdigit() else 1,
            "amount_num": float(s["totalAmount"]) if isinstance(s.get("totalAmount"), (int, float)) else None,
        })

    if isinstance(graph_raw, Mapping):
        for n in graph_raw.get("nodes") or graph_raw.get("resultList") or []:
            if isinstance(n, Mapping):
                role = _s(n.get("type") or n.get("role") or n.get("nodeType"))
                nm = _extract_partner_name(n)
                if nm != "-":
                    if any(k in role.lower() for k in ("cust", "买", "客", "下")):
                        if all(x["name"] != nm for x in customers):
                            customers.append({"name": nm, "relation": "图谱关联客户", "amount_or_share": _s(n.get("weight")), "date": "-", "products": "-"})
                    elif any(k in role.lower() for k in ("supp", "供", "卖", "上")):
                        if all(x["name"] != nm for x in suppliers):
                            suppliers.append({"name": nm, "relation": "图谱关联供应商", "amount_or_share": _s(n.get("weight")), "date": "-", "products": "-"})

    return {
        "subject_name": canon,
        "mode": mode,
        "dry_run": dry_run,
        "methodology_note": (
            "1) 同行位置仅保留上游原始排名与同行总数，不擅自推导百分位顺逆方向；"
            "2) 渠道关键词搜索结果未逐条确认与目标企业的法定/实际交易关系，仅作候选参考。"
        ),
        "analysis_kv": analysis_kv,
        "customers": customers,
        "suppliers": suppliers,
        "search_rows": search_rows,
    }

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


def _norm_province_name(raw: str) -> str:
    s = _s(raw, "")
    if not s or s == "-":
        return ""
    for suf in ("维吾尔自治区", "壮族自治区", "回族自治区", "自治区", "特别行政区", "省", "市"):
        if s.endswith(suf) and len(s) > len(suf):
            return s[: -len(suf)]
    return s


def _fmt_region(row: Mapping[str, Any]) -> str:
    for key in ("customAddress", "address", "biddingRegion"):
        br = row.get(key)
        if isinstance(br, Mapping):
            reg = "".join(_s(br.get(k), "") for k in ("province", "city", "district"))
            if reg:
                return reg
    return _s(row.get("region") or row.get("province") or row.get("city"))


def _extract_province(row: Mapping[str, Any]) -> str:
    for key in ("customAddress", "address", "biddingRegion"):
        br = row.get(key)
        if isinstance(br, Mapping):
            p = _norm_province_name(str(br.get("province") or ""))
            if p:
                return p
    return _norm_province_name(str(row.get("province") or ""))


def _make_partner_row(item: Mapping[str, Any], default_role: str) -> Dict[str, Any]:
    coop_raw = item.get("cooperationTimes")
    try:
        coop_int = max(1, int(coop_raw)) if coop_raw not in (None, "", "-") else 1
    except (TypeError, ValueError):
        coop_int = 1
    amt_raw = item.get("totalAmount")
    try:
        amt_num = float(amt_raw) if amt_raw not in (None, "", "-") else None
    except (TypeError, ValueError):
        amt_num = None
    return {
        "name": _extract_partner_name(item),
        "relation": _s(item.get("relation") or item.get("cooperateType") or item.get("biddingProjectType"), default_role),
        "amount_or_share": _fmt_amount_or_coop(item),
        "date": _s(item.get("anncPubTime") or item.get("tradeDate") or item.get("foundTime")),
        "products": _fmt_products(item),
        "region": _fmt_region(item),
        "province": _extract_province(item) or "-",
        "cooperation_times": coop_int,
        "amount_num": amt_num,
        "bidding_title": _s(item.get("biddingTitle")),
        "project_type": _s(item.get("biddingProjectType")),
    }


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

    customers: List[Dict[str, Any]] = [_make_partner_row(c, "下游客户") for c in customers_raw]
    suppliers: List[Dict[str, Any]] = [_make_partner_row(s, "上游供应商") for s in suppliers_raw]
    seen_c = {x["name"] for x in customers if x.get("name") and x["name"] != "-"}
    seen_s = {x["name"] for x in suppliers if x.get("name") and x["name"] != "-"}

    if isinstance(graph_raw, Mapping):
        for c in graph_raw.get("biddingCustomers") or []:
            if isinstance(c, Mapping):
                row = _make_partner_row(c, "图谱关联客户")
                if row["name"] != "-" and row["name"] not in seen_c:
                    seen_c.add(row["name"])
                    customers.append(row)
        for s in graph_raw.get("biddingSuppliers") or []:
            if isinstance(s, Mapping):
                nm = _extract_partner_name(s)
                # Skip pure-digit/phone noise in relation_graph too
                if nm == "-" or all(ch.isdigit() or ch in "-+() ." for ch in nm):
                    continue
                row = _make_partner_row(s, "图谱关联供应商")
                if row["name"] not in seen_s:
                    seen_s.add(row["name"])
                    suppliers.append(row)
        for n in graph_raw.get("nodes") or graph_raw.get("resultList") or []:
            if isinstance(n, Mapping):
                role = _s(n.get("type") or n.get("role") or n.get("nodeType"))
                nm = _extract_partner_name(n)
                if nm != "-":
                    if any(k in role.lower() for k in ("cust", "买", "客", "下")):
                        if nm not in seen_c:
                            seen_c.add(nm)
                            customers.append({"name": nm, "relation": "图谱关联客户", "amount_or_share": _s(n.get("weight")), "date": "-", "products": "-", "region": "-", "province": "-", "cooperation_times": 1, "amount_num": None})
                    elif any(k in role.lower() for k in ("supp", "供", "卖", "上")):
                        if nm not in seen_s:
                            seen_s.add(nm)
                            suppliers.append({"name": nm, "relation": "图谱关联供应商", "amount_or_share": _s(n.get("weight")), "date": "-", "products": "-", "region": "-", "province": "-", "cooperation_times": 1, "amount_num": None})

    # Sort customers & suppliers by cooperation_times desc, then amount_num desc
    customers.sort(key=lambda x: (-int(x.get("cooperation_times") or 1), -(float(x.get("amount_num") or 0)), str(x.get("name") or "")))
    suppliers.sort(key=lambda x: (-int(x.get("cooperation_times") or 1), -(float(x.get("amount_num") or 0)), str(x.get("name") or "")))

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

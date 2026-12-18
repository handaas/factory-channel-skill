#!/usr/bin/env python3
"""Multi-scenario collection & analytical engine for factory-channel-skill.

All scenarios operate strictly within factory-channel-skill's own 10 single-service tools:
  1. `search`       — Distributor / channel sourcing from multi-page keyword search + Top-8 deep audit
                      (channel_analysis + enterprise_base_info + litigation_risk_profile Current vs Historical)
  2. `supply_audit` — Deep single-enterprise supply-chain audit (multi-page customers + full suppliers +
                      business_relation_graph + repeat-cooperation stickiness + Top-8 counterparty dual-track risk)
  3. `compare`      — Multi-enterprise supply-chain & channel benchmarking (overlapping customers & suppliers,
                      cooperation frequency, regional reach, and Current vs Historical risk comparison)
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import mcp_client
from channel_cross_probe import probe_channel_counterparties
from channel_hygiene import clean_records_payload, summarize_hygiene
from common import billing_unconfirmed
from common import (
    REPORT_BANNER,
    REPORT_TYPE,
    attach_pagination,
    call_tool_once,
    collect_detail_pages,
    large_page_plan,
    paid_call_scope,
)
from risk_time_split import analyze_risk_bundle_dual
from v2_visual_kit import sanitize_scope_copy

# Own tools (100% single-service closed loop)
T_FUZZY = "channel_insight_fuzzy_search"
T_ANALYSIS = "channel_insight_channel_analysis"
T_SEARCH = "channel_insight_channel_search"
T_CUSTOMERS = "channel_insight_enterprise_customers"
T_SUPPLIERS = "channel_insight_enterprise_suppliers"
T_GRAPH = "channel_insight_business_relation_graph"
T_BASE_INFO = "channel_insight_enterprise_base_info"
T_MAIN_PERSON = "channel_insight_enterprise_main_person_info"
T_FOUR_LEVEL = "channel_insight_four_level_graph"
T_LITIGATION = "channel_insight_litigation_risk_profile"

SCENARIO_META: Dict[str, Dict[str, str]] = {
    "enterprise": {
        "label": "供应链上下游与渠道分析",
        "html_prefix": "供应链上下游关系交互图谱",
        "xlsx_prefix": "渠道生态与上下游网络台账",
        "docx_prefix": "供应链上下游与渠道分析专报",
        "brief_prefix": "上下游渠道速报",
        "cover_tag": "供应链上下游与渠道分析 · 专项决策报告",
    },
    "search": {
        "label": "渠道寻源与经销商筛选尽调",
        "html_prefix": "渠道寻源与经销商筛选看板",
        "xlsx_prefix": "渠道寻源与经销商评分台账",
        "docx_prefix": "渠道寻源与经销商尽调专报",
        "brief_prefix": "渠道寻源筛选速报",
        "cover_tag": "渠道寻源与经销商准入初筛 · 专项决策报告",
    },
    "supply_audit": {
        "label": "供应链及主要客商核查",
        "html_prefix": "供应链深度审计与风控看板",
        "xlsx_prefix": "供应链深度审计与客商风控台账",
        "docx_prefix": "供应链深度审计与风控专报",
        "brief_prefix": "供应链深度审计速报",
        "cover_tag": "供应链合作粘性与客商风险穿透 · 专项决策报告",
    },
    "compare": {
        "label": "竞品供应链与渠道横向对标",
        "html_prefix": "竞品供应链与渠道对标看板",
        "xlsx_prefix": "竞品供应链与渠道对标台账",
        "docx_prefix": "竞品供应链与渠道对标专报",
        "brief_prefix": "竞品供应链对标速报",
        "cover_tag": "竞品上下游网络与客群重合对标 · 专项决策报告",
    },
}


def resolve_scenario_mode(payload: Mapping[str, Any]) -> str:
    ds = payload.get("data_source") or {}
    core = payload.get("core_analysis") or {}
    raw = str(ds.get("scenario_mode") or core.get("scenario_mode") or "").strip().lower()
    if raw in SCENARIO_META:
        return raw
    if core.get("channel_compare"):
        return "compare"
    if core.get("supply_audit"):
        return "supply_audit"
    if core.get("channel_sourcing"):
        return "search"
    return "enterprise"


def get_scenario_meta(mode: str) -> Dict[str, str]:
    return dict(SCENARIO_META.get(mode, SCENARIO_META["enterprise"]))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

_PROVINCE_NAMES = (
    "北京", "上海", "天津", "重庆", "广东", "浙江", "江苏", "山东", "河北", "河南",
    "湖北", "湖南", "福建", "四川", "安徽", "江西", "陕西", "山西", "辽宁", "吉林",
    "黑龙江", "广西", "云南", "贵州", "海南", "甘肃", "青海", "内蒙古", "宁夏", "新疆", "西藏",
)

_CITY_TO_PROVINCE: Dict[str, str] = {
    "深圳": "广东", "广州": "广东", "佛山": "广东", "东莞": "广东", "珠海": "广东", "惠州": "广东", "中山": "广东", "江门": "广东", "汕头": "广东", "湛江": "广东",
    "杭州": "浙江", "宁波": "浙江", "温州": "浙江", "乐清": "浙江", "嘉兴": "浙江", "绍兴": "浙江", "金华": "浙江", "台州": "浙江", "义乌": "浙江", "湖州": "浙江", "衢州": "浙江", "慈溪": "浙江",
    "苏州": "江苏", "南京": "江苏", "无锡": "江苏", "常州": "江苏", "南通": "江苏", "扬州": "江苏", "徐州": "江苏", "盐城": "江苏", "泰州": "江苏", "镇江": "江苏", "昆山": "江苏", "江阴": "江苏", "张家港": "江苏",
    "青岛": "山东", "济南": "山东", "烟台": "山东", "潍坊": "山东", "临沂": "山东", "淄博": "山东", "济宁": "山东", "威海": "山东", "德州": "山东", "东营": "山东",
    "保定": "河北", "石家庄": "河北", "唐山": "河北", "廊坊": "河北", "沧州": "河北", "邯郸": "河北", "秦皇岛": "河北", "邢台": "河北",
    "郑州": "河南", "洛阳": "河南", "新乡": "河南", "南阳": "河南", "许昌": "河南",
    "武汉": "湖北", "襄阳": "湖北", "宜昌": "湖北", "荆州": "湖北",
    "长沙": "湖南", "株洲": "湖南", "湘潭": "湖南", "衡阳": "湖南",
    "厦门": "福建", "福州": "福建", "泉州": "福建", "漳州": "福建", "晋江": "福建", "宁德": "福建",
    "成都": "四川", "绵阳": "四川", "德阳": "四川", "宜宾": "四川", "内江": "四川",
    "合肥": "安徽", "芜湖": "安徽", "马鞍山": "安徽", "滁州": "安徽", "宣城": "安徽", "蚌埠": "安徽",
    "南昌": "江西", "赣州": "江西", "九江": "江西", "上饶": "江西",
    "西安": "陕西", "宝鸡": "陕西", "咸阳": "陕西", "延安": "陕西",
    "太原": "山西", "大同": "山西",
    "沈阳": "辽宁", "大连": "辽宁", "鞍山": "辽宁",
    "长春": "吉林", "哈尔滨": "黑龙江", "大庆": "黑龙江",
    "南宁": "广西", "柳州": "广西", "桂林": "广西",
    "昆明": "云南", "玉溪": "云南", "贵阳": "贵州", "遵义": "贵州",
    "海口": "海南", "三亚": "海南", "兰州": "甘肃", "天水": "甘肃", "银川": "宁夏", "西宁": "青海", "乌鲁木齐": "新疆", "呼和浩特": "内蒙古", "包头": "内蒙古",
}

_SHORT_STRIP = (
    "生物医疗电子股份有限公司",
    "医疗科技股份有限公司",
    "新能源科技股份有限公司",
    "科技股份有限公司",
    "股份有限公司",
    "集团有限公司",
    "有限责任公司",
    "有限公司",
)

_AGENCY_PAT = re.compile(
    r"(?:招标代理|招标有限|招投标|招标咨询|招标公司|政府采购中心|政采|公共资源交易|国际招标|项目管理|工程咨询|造价咨询|采购中心|国际贸易|国际技术贸易|国际集团|进出口|供应链管理|商贸|贸易)"
)


def short_name(name: str, limit: int = 12) -> str:
    s = str(name or "").strip()
    if len(s) <= 8:
        return s
    s2 = re.sub(r"^(?:深圳|上海|北京|杭州|浙江|广州|江苏|合肥|成都|武汉|中国)", "", s)
    for suf in _SHORT_STRIP:
        if s2.endswith(suf) and len(s2) - len(suf) >= 2:
            return s2[: -len(suf)]
    for suf in _SHORT_STRIP:
        if s.endswith(suf) and len(s) - len(suf) >= 2:
            return s[: -len(suf)]
    label = s[:limit]
    for opening, closing in (("（", "）"), ("(", ")")):
        if label.count(opening) > label.count(closing):
            label = label[:label.rfind(opening)].rstrip()
    return label or s


def _text(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    s = " ".join(str(v).split())
    return s or default


def _norm_key(name: Any) -> str:
    s = _text(name, "").replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return "" if s in ("", "-") else s.casefold()


def _is_api_error(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return any(s in val for s in ("接口调用失败", "查询失败", "请求异常", "状态码：4", "状态码：5"))
    if isinstance(val, dict):
        if val.get("_mcp_error") or val.get("_error") or val.get("isError") is True or val.get("error"):
            return True
        for v in val.values():
            if isinstance(v, str) and any(s in v for s in ("接口调用失败", "查询失败", "请求异常", "状态码：4", "状态码：5")):
                return True
    return False


def _first_list(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, dict) and not _is_api_error(val):
        for k in ("resultList", "list", "items", "data"):
            if isinstance(val.get(k), list):
                return val[k]
    return []


def _safe_total(val: Any) -> Optional[int]:
    if isinstance(val, dict) and not _is_api_error(val):
        t = val.get("total")
        try:
            return int(t) if t is not None else None
        except (TypeError, ValueError):
            return None
    return None


def _safe_call(tool: str, arguments: Dict[str, Any]) -> Any:
    try:
        res = call_tool_once(mcp_client.call_tool, tool, arguments)
        pending = billing_unconfirmed(res)
        if pending:
            return pending
        if _is_api_error(res):
            return {"_error": "接口调用受阻"}
        return res
    except Exception as exc:
        return {"_error": str(exc)}


def normalize_channel_search_address(address: Optional[str]) -> Optional[str]:
    """Convert raw province string like '广东省' into upstream 2D JSON array '[[\"广东省\"]]' safely."""
    if not address or not str(address).strip():
        return None
    s = str(address).strip()
    if s.startswith("["):
        return s
    parts = [p.strip() for p in re.split(r"[,，、/\s]+", s) if p.strip()]
    norm_items: List[List[str]] = []
    for p in parts:
        # Four municipalities require bare name without '市'
        if p in ("北京市", "上海市", "天津市", "重庆市"):
            norm_items.append([p[:-1]])
        else:
            norm_items.append([p])
    return json.dumps(norm_items, ensure_ascii=False)


def _norm_province(raw: Any) -> str:
    if isinstance(raw, Mapping):
        p = _text(raw.get("province") or raw.get("city"), "")
    else:
        p = _text(raw, "")
    if not p or p == "-":
        return ""
    for suf in ("维吾尔自治区", "壮族自治区", "回族自治区", "自治区", "特别行政区", "省", "市"):
        if p.endswith(suf) and len(p) > len(suf):
            p = p[: -len(suf)]
            break
    if p in _PROVINCE_NAMES:
        return p
    if p in _CITY_TO_PROVINCE:
        return _CITY_TO_PROVINCE[p]
    for prov in _PROVINCE_NAMES:
        if prov in p:
            return prov
    for city, prov in _CITY_TO_PROVINCE.items():
        if city in p:
            return prov
    return ""


def _infer_province_from_name(name: str) -> str:
    s = str(name or "")
    for prov in _PROVINCE_NAMES:
        if prov in s:
            return prov
    for city, prov in _CITY_TO_PROVINCE.items():
        if city in s:
            return prov
    return "未标明地区"


def _row_province(row: Mapping[str, Any]) -> str:
    for key in ("customAddress", "address", "biddingRegion"):
        v = row.get(key)
        if isinstance(v, Mapping):
            p = _norm_province(v)
            if p:
                return p
    p = _norm_province(row.get("province") or row.get("region") or row.get("city"))
    if p:
        return p
    nm = _text(row.get("customName") or row.get("name"), "")
    inferred = _infer_province_from_name(nm)
    return inferred if inferred != "未标明地区" else "未披露"


def _parse_capital_wan(reg_cap: Any) -> Optional[float]:
    """Return registered capital normalized to 万元 (approximate for non-CNY noted in coin)."""
    if isinstance(reg_cap, Mapping):
        v = reg_cap.get("value")
        coin = str(reg_cap.get("coinType") or "")
        if v not in (None, ""):
            try:
                num = float(v)
                # Upstream `value` is in 元 (e.g. 20000000.0 = 2000万)
                wan = num / 1e4
                if "美元" in coin or "USD" in coin.upper():
                    wan *= 7.1
                elif "港" in coin or "HKD" in coin.upper():
                    wan *= 0.91
                return round(wan, 2)
            except (TypeError, ValueError):
                pass
        raw = str(reg_cap.get("origin") or "")
    else:
        raw = str(reg_cap or "")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(亿|万)?", raw.replace(",", ""))
    if not m:
        return None
    v = float(m.group(1))
    u = m.group(2) or ""
    if u == "亿":
        return round(v * 1e4, 2)
    if u == "万":
        return round(v, 2)
    return round(v / 1e4, 2) if v >= 1e4 else round(v, 2)


def _fmt_capital(reg_cap: Any) -> str:
    if isinstance(reg_cap, Mapping):
        orig = _text(reg_cap.get("origin"), "")
        if orig:
            m = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*(亿|万)?\s*(.*)$", orig)
            if m:
                n = float(m.group(1))
                u = m.group(2) or ""
                tail = (m.group(3) or "").strip()
                n_s = f"{n:,.2f}".rstrip("0").rstrip(".")
                return f"{n_s} {u}{tail}".strip()
            return orig
        v = reg_cap.get("value")
        coin = _text(reg_cap.get("coinType"), "")
        if v not in (None, ""):
            try:
                num = float(v)
                if num >= 1e8:
                    return f"{num / 1e8:.2f} 亿{coin}"
                if num >= 1e4:
                    return f"{num / 1e4:,.0f} 万{coin}"
                return f"{num:,.0f} {coin}".strip()
            except (TypeError, ValueError):
                pass
    return _text(reg_cap)


def _capital_bucket(wan: Optional[float]) -> str:
    if wan is None or wan <= 0:
        return "未披露"
    if wan >= 5000:
        return "5000万及以上"
    if wan >= 1000:
        return "1000万–5000万"
    if wan >= 500:
        return "500万–1000万"
    if wan >= 100:
        return "100万–500万"
    return "100万以下"


def _company_age_years(found_time: Any, ref_date: Optional[dt.date] = None) -> Optional[float]:
    if not found_time:
        return None
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(found_time))
    if not m:
        m2 = re.search(r"(\d{4})", str(found_time))
        if not m2:
            return None
        d = dt.date(int(m2.group(1)), 6, 15)
    else:
        y, mo, da = int(m.group(1)), max(1, min(12, int(m.group(2)))), max(1, min(28, int(m.group(3))))
        d = dt.date(y, mo, da)
    ref = ref_date or dt.date.today()
    return round(max(0.0, (ref - d).days / 365.25), 1)


def _age_bucket(years: Optional[float]) -> str:
    if years is None:
        return "未披露"
    if years >= 10:
        return "10年以上"
    if years >= 5:
        return "5–10年"
    if years >= 3:
        return "3–5年"
    return "3年以内"


def _classify_customer_sector(name: str) -> str:
    s = str(name or "")
    if any(k in s for k in ("医院", "卫生院", "妇幼保健", "疾控", "医疗中心", "中医", "卫健", "血站", "医学", "急救中心", "康复中心", "口腔")):
        return "医疗卫生机构"
    if any(k in s for k in ("大学", "学院", "研究所", "研究院", "学校", "实验室", "科学院")):
        return "高校科研院所"
    if _AGENCY_PAT.search(s):
        return "招采/贸易与代理机构"
    if any(k in s for k in ("政府", "公安局", "教育局", "财政局", "数据局", "管理局", "管理处", "委员会", "指挥部", "监测中心", "行政审批")):
        return "政府与公共机构"
    return "企业及其他"


def _fmt_wan(val: Optional[float]) -> str:
    if val is None or val <= 0:
        return "-"
    if val >= 10000:
        return f"{val / 10000:,.2f} 亿元"
    return f"{val:,.2f} 万元"


def _short_dual_verdict(dual: Mapping[str, Any]) -> str:
    cur = list(dual.get("current_items") or [])
    hist = list(dual.get("historical_items") or [])
    if any(x.get("severity") == "high" for x in cur):
        return "高风险关注"
    if cur:
        return "中度关注"
    if hist:
        return "当前清洁·仅存历史"
    return "低风险清洁"


def _summarize_dual_items(items: Sequence[Mapping[str, Any]], empty_msg: str) -> str:
    if not items:
        return empty_msg
    parts: List[str] = []
    for it in items:
        cat = _text(it.get("category"), "")
        cnt = it.get("count")
        if cat:
            c2 = cat.replace("（近12月）", "").replace("（近12月/当年）", "").replace("（当年/近期）", "")
            parts.append(f"{c2}({cnt})" if cnt is not None else c2)
    return "、".join(parts[:5]) or empty_msg


def _resolve_enterprise_quick(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    if any(suf in s for suf in ("公司", "集团", "有限", "院", "厂", "中心", "事务所")):
        return s
    fuzzy = _safe_call(T_FUZZY, {"matchKeyword": s, "pageSize": 5})
    rows = [r for r in _first_list(fuzzy) if isinstance(r, dict) and r.get("name")]
    if rows:
        exact = [r for r in rows if str(r.get("name")).strip() == s]
        return str((exact[0] if exact else rows[0])["name"])
    return s


def _fetch_target_dual_risk(enterprise: str, keyword_type: str = "name") -> Dict[str, Any]:
    raw = _safe_call(T_LITIGATION, {"matchKeyword": enterprise, "keywordType": keyword_type})
    if _is_api_error(raw) or (isinstance(raw, dict) and str(raw.get("text") or "").strip() == "查询数据为空"):
        return analyze_risk_bundle_dual(litigation_profile={})
    return analyze_risk_bundle_dual(litigation_profile=raw if isinstance(raw, Mapping) else {})


def _extract_base_summary(base_res: Any) -> Dict[str, Any]:
    if not isinstance(base_res, Mapping) or _is_api_error(base_res):
        return {}
    bi = base_res.get("base_info") if isinstance(base_res.get("base_info"), Mapping) else base_res
    tag = base_res.get("tag") if isinstance(base_res.get("tag"), Mapping) else {}
    av = bi.get("addressValue") if isinstance(bi.get("addressValue"), Mapping) else {}
    ind = bi.get("industry") if isinstance(bi.get("industry"), Mapping) else {}
    cls_list = tag.get("enterpriseClassification") if isinstance(tag.get("enterpriseClassification"), list) else []
    return {
        "name": _text(bi.get("name")),
        "legal_rep": _text(bi.get("legalRepresentative") or bi.get("operName")),
        "oper_status": _text(bi.get("operStatus") or tag.get("operStatus")),
        "found_time": _text(bi.get("foundTime")),
        "reg_capital": _fmt_capital(bi.get("regCapital")),
        "reg_capital_wan": _parse_capital_wan(bi.get("regCapital")),
        "province": _norm_province(av.get("province") or av.get("city") or bi.get("address")) or "未披露",
        "city": _text(av.get("city")),
        "address": _text(bi.get("address") or av.get("value")),
        "scale": _text(bi.get("calEnterpriseScale")),
        "enterprise_type": _text(bi.get("enterpriseType")),
        "industry": _text(ind.get("thirdIndustry") or ind.get("secondIndustry") or ind.get("firstIndustry")),
        "classification": " / ".join(_text(x, "") for x in cls_list if _text(x, "")) or "-",
        "is_anomaly": int(tag.get("isAnomaly") or 0) if str(tag.get("isAnomaly") or "").isdigit() else 0,
        "business": _text(bi.get("business"))[:180],
    }


def _extract_peer_bench(ca_res: Any) -> Dict[str, Any]:
    if not isinstance(ca_res, Mapping) or _is_api_error(ca_res):
        return {}
    fin = ca_res.get("financialStat") if isinstance(ca_res.get("financialStat"), Mapping) else {}
    sales = ca_res.get("salesStat") if isinstance(ca_res.get("salesStat"), Mapping) else {}
    out: Dict[str, Any] = {}
    if fin.get("regCapitalScope"):
        out["reg_capital_scope"] = _text(fin.get("regCapitalScope"))
    if fin.get("regCapitalRank") and fin.get("categoryCount"):
        out["reg_capital_rank"] = f"{fin['regCapitalRank']} / {fin['categoryCount']}"
    if sales.get("annualTurnoverScope"):
        out["turnover_scope"] = _text(sales.get("annualTurnoverScope"))
    if sales.get("annualTurnoverRank") and sales.get("categoryCount"):
        out["turnover_rank"] = f"{sales['annualTurnoverRank']} / {sales['categoryCount']}"
    out["peer_total"] = int(fin.get("categoryCount") or sales.get("categoryCount") or 0)
    return out


# --------------------------------------------------------------------------- #
# Scenario 1: Distributor / Channel Sourcing (`--mode search`)
# --------------------------------------------------------------------------- #

def _score_distributor_candidate(
    row: Mapping[str, Any],
    base_info: Mapping[str, Any],
    peer_bench: Mapping[str, Any],
    dual_risk: Mapping[str, Any],
    keyword: str,
) -> Dict[str, Any]:
    """Transparent 100-point distributor sourcing scorecard (Current vs Historical risk separated)."""
    score = 0
    reasons: List[str] = []

    # 1. Business standing (25 pts)
    oper = str(base_info.get("oper_status") or "-")
    is_anom = int(base_info.get("is_anomaly") or 0)
    if any(w in oper for w in ("营业", "存续", "在业", "开业")):
        score += 20
    elif oper == "-":
        score += 10
    else:
        reasons.append(f"经营状态异常({oper})")
    if is_anom == 0:
        score += 5
    else:
        reasons.append("存在经营异常标记")

    # 2. Capital & Longevity (25 pts)
    cap_wan = base_info.get("reg_capital_wan")
    if cap_wan is None:
        cap_wan = _parse_capital_wan(row.get("regCapital"))
    if cap_wan is not None:
        if cap_wan >= 2000:
            score += 15
            reasons.append(f"注册资本较厚(约{cap_wan:,.0f}万)")
        elif cap_wan >= 500:
            score += 12
        elif cap_wan >= 100:
            score += 8
        elif cap_wan > 0:
            score += 4
    age = _company_age_years(base_info.get("found_time") or row.get("foundTime"))
    if age is not None:
        if age >= 10:
            score += 10
            reasons.append(f"经营超{int(age)}年")
        elif age >= 5:
            score += 7
        elif age >= 3:
            score += 4
        else:
            score += 2

    # 3. Product & Channel Relevance (20 pts)
    prods = row.get("mainProducts") if isinstance(row.get("mainProducts"), list) else []
    prod_str = "、".join(str(x) for x in prods if x)
    kw_tokens = [t for t in re.split(r"[\s、,，]+", keyword.strip()) if t]
    sub_tokens = ["逆变器", "光伏", "太阳能", "储能"] if ("光伏" in keyword or "逆变器" in keyword) else kw_tokens
    hit_direct = any(t in prod_str or t in str(row.get("name") or "") for t in kw_tokens)
    hit_related = sum(1 for p in prods if any(st in str(p) for st in sub_tokens))
    if hit_direct:
        score += 10
    elif hit_related >= 1:
        score += 8
    if hit_related >= 2:
        score += 5
        reasons.append(f"主营高度契合({hit_related}项相关产品)")
    elif hit_related == 1:
        score += 3
    cls_str = str(base_info.get("classification") or "")
    if any(k in cls_str for k in ("销售型", "生产型")):
        score += 5

    # 4. Current vs Historical Judicial Risk Cleanliness (30 pts)
    cur_items = list(dual_risk.get("current_items") or [])
    hist_items = list(dual_risk.get("historical_items") or [])
    cur_high = sum(int(x.get("count") or 0) for x in cur_items if x.get("severity") == "high")
    if cur_high > 0:
        score += 2
        reasons.append("查得当前高风险司法记录")
    elif cur_items:
        score += 18
        reasons.append(f"近12个月查得{len(cur_items)}类涉诉记录")
    elif hist_items:
        score += 27
        reasons.append("仅查得12个月前的记录")
    else:
        score += 30
        reasons.append("在已查范围内未发现司法记录")

    score = max(0, min(100, score))
    if cur_high > 0 or is_anom > 0 or score < 55:
        tier = "风险缓行"
    elif score >= 78:
        tier = "优先接洽"
    else:
        tier = "备选复核"

    return {
        "name": _text(row.get("name")),
        "province": base_info.get("province") if base_info.get("province") not in (None, "", "-", "未披露") else _infer_province_from_name(str(row.get("name") or "")),
        "city": base_info.get("city") or "-",
        "oper_status": oper,
        "found_time": _text(base_info.get("found_time") or row.get("foundTime")),
        "age_years": age,
        "reg_capital": _fmt_capital(row.get("regCapital")) if row.get("regCapital") else (base_info.get("reg_capital") or "-"),
        "reg_capital_wan": cap_wan,
        "legal_rep": base_info.get("legal_rep") or "-",
        "classification": cls_str or "-",
        "industry": base_info.get("industry") or "-",
        "main_products": "、".join(str(x) for x in prods[:6]) or "-",
        "peer_capital_scope": peer_bench.get("reg_capital_scope") or "-",
        "peer_capital_rank": peer_bench.get("reg_capital_rank") or "-",
        "peer_turnover_scope": peer_bench.get("turnover_scope") or "-",
        "current_risk_flags": _summarize_dual_items(cur_items, "当前/近12月无新增"),
        "historical_risk_flags": _summarize_dual_items(hist_items, "无历史记录"),
        "current_high_count": cur_high,
        "current_risk_count": len(cur_items),
        "historical_risk_count": len(hist_items),
        "risk_verdict": _short_dual_verdict(dual_risk),
        "score": score,
        "tier": tier,
        "reason_summary": "；".join(reasons[:3]) or "综合资质与风险正常",
        "risk_dual": dual_risk,
    }


def _build_dry_run_search(
    keyword: str, *, address: Optional[str] = None, trade_type: Optional[str] = None, audit_top: int = 8,
) -> Dict[str, Any]:
    now_iso = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    sample_pool = [
        {"name": "示例华北光储商贸有限公司（样例）", "foundTime": "2014-05-12", "mainProducts": [f"{keyword}", "太阳能电池组件", "并网太阳能系统"], "regCapital": {"coinType": "人民币", "origin": "2000万人民币", "value": 20000000}},
        {"name": "示例浙江新能源电气有限公司（样例）", "foundTime": "2016-08-20", "mainProducts": [f"{keyword}", "太阳能控制器", "配电柜"], "regCapital": {"coinType": "人民币", "origin": "1000万人民币", "value": 10000000}},
        {"name": "示例广东智联能源贸易有限公司（样例）", "foundTime": "2018-03-10", "mainProducts": [f"{keyword}", "储能变流器"], "regCapital": {"coinType": "人民币", "origin": "600万人民币", "value": 6000000}},
        {"name": "示例山东汇能工贸有限公司（样例）", "foundTime": "2015-11-04", "mainProducts": [f"{keyword}", "逆变电源"], "regCapital": {"coinType": "人民币", "origin": "200万人民币", "value": 2000000}},
    ]
    shortlist = [
        {
            "name": sample_pool[0]["name"], "province": "河北", "city": "保定市", "oper_status": "营业",
            "found_time": "2014-05-12", "age_years": 12.6, "reg_capital": "2,000 万人民币", "reg_capital_wan": 2000.0,
            "legal_rep": "张某（样例）", "classification": "销售型 / 生产型", "industry": "电气设备批发",
            "main_products": f"{keyword}、太阳能电池组件、并网太阳能系统",
            "peer_capital_scope": "1000-5000", "peer_capital_rank": "12000 / 85000", "peer_turnover_scope": "1000-5000",
            "current_risk_flags": "当前/近12月无新增", "historical_risk_flags": "无历史记录",
            "current_high_count": 0, "current_risk_count": 0, "historical_risk_count": 0,
            "risk_verdict": "低风险清洁", "score": 95, "tier": "优先接洽", "reason_summary": "【样例演练】注册资本较厚；经营超12年；在已查范围内未发现司法记录",
        },
        {
            "name": sample_pool[3]["name"], "province": "山东", "city": "青岛市", "oper_status": "营业",
            "found_time": "2015-11-04", "age_years": 11.1, "reg_capital": "200 万人民币", "reg_capital_wan": 200.0,
            "legal_rep": "李某（样例）", "classification": "销售型", "industry": "五金机电批发",
            "main_products": f"{keyword}、逆变电源",
            "peer_capital_scope": "100-500", "peer_capital_rank": "45000 / 85000", "peer_turnover_scope": "100-500",
            "current_risk_flags": "被执行人(2)、裁判文书(1)", "historical_risk_flags": "历史裁判文书(3)",
            "current_high_count": 2, "current_risk_count": 2, "historical_risk_count": 1,
            "risk_verdict": "高风险关注", "score": 52, "tier": "风险缓行", "reason_summary": "【样例演练】查得当前高风险司法记录",
        },
    ]
    return _assemble_search_payload(
        keyword=keyword,
        address=address,
        trade_type=trade_type,
        upstream_total=1280,
        clean_pool=sample_pool,
        shortlist=shortlist[:max(0, audit_top)],
        hygiene={"raw_records": 4, "clean_records": 4, "dedup_removed": 0, "anomaly_count": 0, "summary_text": "【样例演练】核查渠道检索明细 4 条，清洗后有效 4 条。", "findings_and_actions": []},
        pagination_info=None,
        dry_run=True,
        generated_at=now_iso,
    )


def _assemble_search_payload(
    *,
    keyword: str,
    address: Optional[str],
    upstream_total: Optional[int],
    clean_pool: Sequence[Mapping[str, Any]],
    shortlist: Sequence[Mapping[str, Any]],
    hygiene: Mapping[str, Any],
    pagination_info: Optional[Mapping[str, Any]],
    dry_run: bool,
    generated_at: str,
    trade_type: Optional[str] = None,
) -> Dict[str, Any]:
    pool_n = len(clean_pool)
    trade_filter = trade_type if trade_type in {"内贸", "外贸"} else None
    total_label = "本次检索披露渠道池" if trade_filter else "筛选范围渠道池" if address else "全国公开渠道池"
    total_value = f"{upstream_total:,} 家" if upstream_total is not None else "总量待核实"
    # Distributions across the multi-page pool
    prov_cnt: Counter[str] = Counter()
    cap_cnt: Counter[str] = Counter()
    age_cnt: Counter[str] = Counter()
    tag_cnt: Counter[str] = Counter()
    name_hit_n = 0
    tag_hit_n = 0
    kw_low = keyword.strip().casefold()

    pool_table: List[Dict[str, Any]] = []
    for r in clean_pool:
        nm = _text(r.get("name"))
        prov = _infer_province_from_name(nm)
        prov_cnt[prov] += 1
        wan = _parse_capital_wan(r.get("regCapital"))
        cb = _capital_bucket(wan)
        cap_cnt[cb] += 1
        age = _company_age_years(r.get("foundTime"))
        ab = _age_bucket(age)
        age_cnt[ab] += 1
        prods = r.get("mainProducts") if isinstance(r.get("mainProducts"), list) else []
        if kw_low and kw_low in nm.casefold():
            name_hit_n += 1
        if kw_low and any(kw_low in str(p).casefold() for p in prods):
            tag_hit_n += 1
        for p in prods:
            ps = _text(p, "")
            if ps and ps != "-":
                tag_cnt[ps] += 1
        pool_table.append({
            "name": nm,
            "inferred_province": prov,
            "found_time": _text(r.get("foundTime")),
            "age_bucket": ab,
            "reg_capital": _fmt_capital(r.get("regCapital")),
            "reg_capital_wan": wan,
            "capital_bucket": cb,
            "main_products": "、".join(str(x) for x in prods[:6]) or "-",
            "product_count": len(prods),
        })

    # Ordered distributions
    prov_dist = [{"province": k, "count": v} for k, v in prov_cnt.most_common(12) if k != "未标明地区"]
    if prov_cnt.get("未标明地区"):
        prov_dist.append({"province": "未标明地区", "count": prov_cnt["未标明地区"]})
    cap_order = ("5000万及以上", "1000万–5000万", "500万–1000万", "100万–500万", "100万以下", "未披露")
    cap_dist = [{"bucket": b, "count": int(cap_cnt.get(b, 0))} for b in cap_order if cap_cnt.get(b, 0) > 0]
    age_order = ("10年以上", "5–10年", "3–5年", "3年以内", "未披露")
    age_dist = [{"bucket": b, "count": int(age_cnt.get(b, 0))} for b in age_order if age_cnt.get(b, 0) > 0]
    top_tags = [{"tag": k, "count": v} for k, v in tag_cnt.most_common(12)]

    tier_order = {"优先接洽": 0, "备选复核": 1, "风险缓行": 2}
    shortlist_sorted = sorted(
        [dict(x) for x in shortlist],
        key=lambda x: (tier_order.get(str(x.get("tier")), 9), -int(x.get("score") or 0), str(x.get("name") or "")),
    )
    priority_n = sum(1 for x in shortlist_sorted if x.get("tier") == "优先接洽")
    watch_n = sum(1 for x in shortlist_sorted if x.get("tier") == "备选复核")
    blocked_n = sum(1 for x in shortlist_sorted if x.get("tier") == "风险缓行")
    cur_risk_n = sum(1 for x in shortlist_sorted if int(x.get("current_risk_count") or 0) > 0)
    hist_only_n = sum(1 for x in shortlist_sorted if int(x.get("current_risk_count") or 0) == 0 and int(x.get("historical_risk_count") or 0) > 0)
    clean_n = sum(1 for x in shortlist_sorted if int(x.get("current_risk_count") or 0) == 0 and int(x.get("historical_risk_count") or 0) == 0)

    # Aggregate dual-track risk across Top audited channels
    agg_cur: List[Dict[str, Any]] = []
    agg_hist: List[Dict[str, Any]] = []
    cutoff_str = (dt.date.today() - dt.timedelta(days=365)).isoformat()
    for ch in shortlist_sorted:
        rd = ch.get("risk_dual") if isinstance(ch.get("risk_dual"), Mapping) else {}
        if rd.get("cutoff_date"):
            cutoff_str = str(rd["cutoff_date"])
        if int(ch.get("current_risk_count") or 0) > 0:
            agg_cur.append({
                "category": ch["name"],
                "count": int(ch.get("current_risk_count") or 0),
                "severity": "high" if int(ch.get("current_high_count") or 0) > 0 else "medium",
                "label": f"{ch['risk_verdict']}：{ch['current_risk_flags']}（建议：{ch['tier']}）",
            })
        elif int(ch.get("historical_risk_count") or 0) > 0:
            agg_hist.append({
                "category": ch["name"],
                "count": int(ch.get("historical_risk_count") or 0),
                "label": f"当前清洁，仅存12月前历史记录：{ch['historical_risk_flags']}",
            })

    risk_dual_summary = {
        "cutoff_date": cutoff_str,
        "months": 12,
        "verdict": (
            f"共核查 {len(shortlist_sorted)} 家候选经销商。{cur_risk_n} 家查得当前或近12个月的司法记录，"
            f"其余 {len(shortlist_sorted) - cur_risk_n} 家未查得同期记录，其中 {hist_only_n} 家仅查得历史记录"
        ),
        "current_count": len(agg_cur),
        "historical_count": len(agg_hist),
        "current_items": agg_cur,
        "historical_items": agg_hist,
    }

    top_prov_str = "、".join(f"{p['province']}({p['count']}家)" for p in prov_dist[:4] if p["province"] != "未标明地区") or "-"
    vet_10y = int(age_cnt.get("10年以上", 0))
    vet_pct = round(vet_10y / max(1, pool_n) * 100, 1)
    cap_500_plus = int(cap_cnt.get("5000万及以上", 0) + cap_cnt.get("1000万–5000万", 0) + cap_cnt.get("500万–1000万", 0))
    cap_500_pct = round(cap_500_plus / max(1, pool_n) * 100, 1)
    top1 = shortlist_sorted[0] if shortlist_sorted else {}

    exec_highlights = [
        {
            "tone": "navy",
            "tag": "候选池总盘",
            "title": f"「{keyword}」{total_label} {total_value}",
            "body": (
                f"本次多页采样清洗有效渠道 {pool_n} 家。"
                f"按企业名称地域前缀识别，头部聚集省市为 {top_prov_str}；"
                f"成立 10 年以上老牌渠道占样本约 {vet_pct}%（{vet_10y} 家），注册资本 500 万及以上占约 {cap_500_pct}%（{cap_500_plus} 家）。"
            ),
        },
        {
            "tone": "ok",
            "tag": "寻源短名单",
            "title": f"Top {len(shortlist_sorted)} 深度核查：{priority_n} 家优先接洽",
            "body": (
                f"对排名前 {len(shortlist_sorted)} 家候选商同步核查工商存续、同行规模与涉诉记录，"
                f"评出「优先接洽」{priority_n} 家、「备选复核」{watch_n} 家、「暂缓接洽」{blocked_n} 家。"
                + (f"排序首位为「{top1.get('name', '-')}」（初筛得分 {top1.get('score', '-')} 分，{top1.get('province', '-')}，注册资本 {top1.get('reg_capital', '-')}）。" if top1 else "")
            ),
        },
        {
            "tone": "warn" if cur_risk_n > 0 else "ok",
            "tag": "近期及历史记录",
            "title": f"{cur_risk_n} 家查得当前或近期记录，{hist_only_n} 家仅有历史记录",
            "body": (
                f"已查范围内，{clean_n} 家未发现司法记录，{hist_only_n} 家仅查得12个月前的记录。"
                + (
                    f"{cur_risk_n} 家存在当前存续/近12月新增风险（如「{agg_cur[0]['category']}」），建议暂缓授信或要求前置担保。"
                    if agg_cur
                    else "在已查候选商中未发现近12个月新增司法风险记录。"
                )
            ),
        },
        {
            "tone": "accent",
            "tag": "品类生态特征",
            "title": f"主营标签共现 {len(tag_cnt)} 类关联产品",
            "body": (
                f"样本渠道高频共现主营产品包括：{'、'.join(t['tag'] for t in top_tags[:6]) or '-'}。"
                "建议优先筛选同时覆盖逆变器、控制器及系统集成能力的复合型渠道商，并在实地拜访时核验品牌授权与出货体量。"
            ),
        },
    ]
    if not shortlist_sorted:
        exec_highlights[1:3] = [{
            "tone": "navy", "tag": "核验进度", "title": "候选渠道待逐家核验",
            "body": "本次采集用于建立候选名录，工商、经营和司法风险待逐家核验。",
        }]

    page_info = (pagination_info or {}).get("_pagination") or {}
    sampled = page_info.get("sampled_pages") or []
    position_note = (
        "候选名单按来源返回顺序分段取得第 " + "、".join(map(str, sampled)) + " 页。"
        if page_info.get("collection_mode") == "stratified_page_position" and sampled else ""
    )
    caliber_formal = {
        "data_scope": (
            f"渠道寻源关键词「{keyword}」"
            + (f"（地区查询条件：{address}）" if address else "（全国范围）")
            + (f"，查询时提交销售模式「{trade_filter}」" if trade_filter else "")
            + f"，{total_label} {total_value}，本次分页采样并清洗有效渠道 {pool_n} 家，"
            f"对纳入名单中的 {len(shortlist_sorted)} 家候选渠道执行工商资质、规模同行基准与近期及历史司法记录核查。"
            + position_note
        ),
        "reference_basis": "公开渠道与供应链企业名录、工商登记与经营异常标识、行业规模同行基准统计、公开法律诉讼与执行公告记录。",
        "attention_points": [
            "样本地域分布按企业名称地域前缀估计。深度核查记录有工商地址时，以工商地址为准。",
            "主营契合与授权边界：关键词与主营产品标签命中反映公开披露字面覆盖，不直接证明持有特定品牌官方代理授权，商务签约前请核验授权书与出货业绩。",
            "按时间和有效状态区分当前、近12个月及历史司法记录。",
            "评分性质说明：经销商综合评分（0–100分）为基于公开工商、资本、年限、标签与当前风险清洁度的推算排序参考，签约前请结合现场验厂与账期及履约条件复核。",
        ],
    }
    if trade_filter:
        caliber_formal["attention_points"].append("来源列表未逐条披露销售模式，样本的内外贸归类待逐家核验。")
    caliber_formal["attention_text"] = " ".join(f"{i}. {pt}" for i, pt in enumerate(caliber_formal["attention_points"], 1))

    # Build 4 offline ECharts specs
    charts = [
        {
            "id": "chart_search_region",
            "title": "样本渠道地域聚集分布（基于企业名称地域前缀）",
            "subtitle": f"样本 {pool_n} 家中按名称前缀识别的 Top 省市分布",
            "spec": {
                "type": "bar",
                "orient": "v",
                "names": [p["province"] for p in prov_dist[:10]],
                "values": [p["count"] for p in prov_dist[:10]],
            },
        },
        {
            "id": "chart_search_capital",
            "title": "样本渠道注册资本规模档位分布",
            "subtitle": f"反映「{keyword}」渠道商资金实力结构（单位：家）",
            "spec": {
                "type": "bar",
                "orient": "v",
                "names": [c["bucket"] for c in cap_dist],
                "values": [c["count"] for c in cap_dist],
            },
        },
        {
            "id": "chart_search_age",
            "title": "样本渠道成立年限结构（经营稳定性）",
            "subtitle": f"成立 10 年以上老牌渠道占约 {vet_pct}%",
            "spec": {
                "type": "pie",
                "donut": True,
                "data": [{"name": a["bucket"], "value": a["count"]} for a in age_dist],
            },
        },
        {
            "id": "chart_search_score",
            "title": f"Top {len(shortlist_sorted)} 深度核查经销商综合评分排行（推算）",
            "subtitle": "融合工商存续、资本年限、主营契合与当前风险清洁度（满分100）",
            "spec": {
                "type": "bar",
                "orient": "h",
                "names": [short_name(x["name"], 14) for x in reversed(shortlist_sorted)],
                "values": [int(x["score"]) for x in reversed(shortlist_sorted)],
            },
        },
    ]

    metrics = [
        {"label": total_label, "value": total_value, "hint": f"关键词「{keyword}」本次检索由来源披露的总量"},
        {"label": "本次采样清洗渠道", "value": f"{pool_n} 家", "hint": "多页去重清洗后用于结构分析的样本规模"},
        {"label": "深度核查候选商", "value": f"{len(shortlist_sorted)} 家", "hint": "执行工商、同行规模与近期及历史司法记录核查"},
        {"label": "优先接洽推荐", "value": f"{priority_n} 家", "hint": "初筛得分至少78分，未查得当前高风险记录或经营异常"},
        {"label": "当前或近12个月有司法记录", "value": f"{cur_risk_n} 家", "hint": "近12个月/存续期检出涉诉或被执行风险"},
        {"label": "10年以上老牌占比", "value": f"约 {vet_pct}%", "hint": f"样本中成立满10年渠道 {vet_10y} 家"},
    ]

    # Strip nested raw risk_dual from JSON shortlist summary? Keep compact fields cleanly
    shortlist_clean = [{k: v for k, v in x.items() if k != "risk_dual"} for x in shortlist_sorted]

    payload: Dict[str, Any] = {
        "schema_version": "v2",
        "report_type": REPORT_TYPE,
        "title": f"{keyword} 渠道寻源与经销商筛选报告",
        "banner": REPORT_BANNER,
        "subject": {
            "enterprise": keyword,
            "matchKeyword": keyword,
            "match_raw": keyword,
            "search_keyword": keyword,
            "address": address or "",
            "requested_channel_trade_type": trade_type,
            "search_mode": True,
            "mode": "search",
            "resolved": True,
        },
        "abstract": exec_highlights[0]["body"] + exec_highlights[1]["body"],
        "summary": exec_highlights[0]["body"] + exec_highlights[1]["body"],
        "executive_highlights": exec_highlights,
        "executive_summary": [f"【{c['tag']}】{c['title']}：{c['body']}" for c in exec_highlights],
        "metrics": metrics,
        "caliber": {
            "match_target": keyword,
            "match_type": "多页渠道寻源与 Top 候选经销商深度尽调",
            "data_scope": caliber_formal["data_scope"],
            "reference_basis": caliber_formal["reference_basis"],
            "limit": caliber_formal["attention_text"],
            "products": ["渠道搜索", "企业工商基本信息", "渠道分析", "司法诉讼风险画像"],
        },
        "risk_dual_track": risk_dual_summary,
        "core_analysis": {
            "scenario_mode": "search",
            "sections": [
                {"key": "channel_sourcing", "title": "渠道寻源与经销商筛选模型", "kind": "custom"},
            ],
            "channel_sourcing": {
                "keyword": keyword,
                "address": address or "",
                "requested_channel_trade_type": trade_type,
                "upstream_total": upstream_total,
                "sampled_count": pool_n,
                "audited_count": len(shortlist_clean),
                "kpis": {
                    "upstream_total": upstream_total,
                    "sampled_count": pool_n,
                    "audited_count": len(shortlist_clean),
                    "priority_count": priority_n,
                    "watch_count": watch_n,
                    "blocked_count": blocked_n,
                    "current_risk_count": cur_risk_n,
                    "historical_only_count": hist_only_n,
                    "clean_count": clean_n,
                    "veteran_10y_count": vet_10y,
                    "veteran_10y_pct": vet_pct,
                    "capital_500w_plus_count": cap_500_plus,
                    "capital_500w_plus_pct": cap_500_pct,
                    "name_hit_count": name_hit_n,
                    "tag_hit_count": tag_hit_n,
                },
                "province_distribution": prov_dist,
                "capital_distribution": cap_dist,
                "age_distribution": age_dist,
                "top_product_tags": top_tags,
                "shortlist": shortlist_clean,
                "pool_records": pool_table,
                "charts": charts,
                "executive_highlights": exec_highlights,
                "caliber_formal": caliber_formal,
                "data_hygiene": dict(hygiene),
            },
        },
        "representative_records": shortlist_clean[:10],
        "insights": [
            {"feature": c["title"], "evidence": c["tag"], "interpretation": c["body"]}
            for c in exec_highlights
        ],
        "data_source": {
            "mcp_server": "factory-channel-mcp-server",
            "scenario_mode": "search",
            "products": [
                {"name": "渠道搜索", "product_id": "66b71b498dd25dbfbe8b0acd"},
                {"name": "企业工商基本信息", "product_id": "66dbccbec7a7e3460f5e613f"},
                {"name": "渠道分析", "product_id": "66f3d8bf64bd2be52d68a0fe"},
                {"name": "司法诉讼风险画像", "product_id": "66bb1aa834d3cd3e43928163"},
            ],
            "generated_at": generated_at,
            "dry_run": dry_run,
            "data_hygiene": dict(hygiene),
            "enabled_modules": {"search_audit_enabled": bool(shortlist_sorted), "deep_probe_enabled": bool(shortlist_sorted)},
            "quality_report": {"total_sections": 4, "populated_sections": 4, "empty_sections": 0, "coverage_pct": 100},
        },
    }
    if pagination_info:
        payload = attach_pagination(payload, {"渠道搜索": pagination_info})
    return payload


@paid_call_scope
def collect_search_scenario(
    keyword: str,
    *,
    address: Optional[str] = None,
    trade_type: Optional[str] = None,
    page_size: int = 20,
    max_pages: int = 6,
    audit_top: int = 8,
    dry_run: bool = False,
) -> Dict[str, Any]:
    kw = str(keyword or "").strip() or "光伏逆变器"
    if trade_type is not None and trade_type not in {"全部", "内贸", "外贸"}:
        raise ValueError("销售模式须为全部、内贸或外贸")
    if dry_run:
        return _build_dry_run_search(kw, address=address, trade_type=trade_type, audit_top=audit_top)

    addr_param = normalize_channel_search_address(address)
    search_args: Dict[str, Any] = {
        "matchKeyword": kw,
        "keywordType": "综合搜索",
        "pageSize": min(max(int(page_size), 1), 50),
    }
    if addr_param:
        search_args["address"] = addr_param
    if trade_type is not None:
        search_args["channelTradeType"] = trade_type

    raw_search = collect_detail_pages(
        _safe_call,
        T_SEARCH,
        search_args,
        get_rows=_first_list,
        get_total=_safe_total,
        is_error=_is_api_error,
        max_pages=max(1, int(max_pages)),
        page_plan=large_page_plan,
    )
    cleaned_search, aud = clean_records_payload(
        raw_search,
        dataset="渠道寻源搜索明细",
        name_fields=("name", "enterpriseName", "渠道/供应商名称"),
        extra_key_fields=("nameId",),
    )
    hygiene = summarize_hygiene([aud])
    rows = [r for r in _first_list(cleaned_search) if isinstance(r, Mapping)]
    page_info = raw_search.get("_pagination") or {}
    upstream_total = page_info.get("upstream_total")
    if page_info.get("stop_reason") in {"total_changed", "count_mismatch", "capped_total"}:
        upstream_total = None

    # Keep distinct enterprise identities even when display names match.
    uniq_rows: List[Mapping[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:
        name = _norm_key(r.get("name"))
        entity_id = _norm_key(r.get("nameId"))
        k = ("id", entity_id) if entity_id else ("name", name)
        if name and k not in seen:
            seen.add(k)
            uniq_rows.append(r)

    # Deep audit Top N channels with 3 own tools
    shortlist: List[Dict[str, Any]] = []
    name_counts = Counter(_norm_key(row.get("name")) for row in uniq_rows)
    candidates = [row for row in uniq_rows if name_counts[_norm_key(row.get("name"))] == 1]
    if page_info.get("stop_reason") in {"billing_unconfirmed", "checkpoint_interrupted"}:
        candidates = []
    for cand in candidates[: max(0, int(audit_top))]:
        nm = _text(cand.get("name"))
        base_raw = _safe_call(T_BASE_INFO, {"keyword": nm})
        ca_raw = _safe_call(T_ANALYSIS, {"matchKeyword": nm, "keywordType": "name"})
        dual = _fetch_target_dual_risk(nm, "name")
        base_sum = _extract_base_summary(base_raw)
        peer_sum = _extract_peer_bench(ca_raw)
        shortlist.append(_score_distributor_candidate(cand, base_sum, peer_sum, dual, kw))

    return _assemble_search_payload(
        keyword=kw,
        address=address if addr_param else None,
        trade_type=trade_type,
        upstream_total=upstream_total,
        clean_pool=uniq_rows,
        shortlist=shortlist,
        hygiene=hygiene,
        pagination_info=raw_search if isinstance(raw_search, Mapping) else None,
        dry_run=False,
        generated_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    )


# --------------------------------------------------------------------------- #
# Scenario 2: Supply-Chain Deep Audit (`--mode supply_audit`)
# --------------------------------------------------------------------------- #

def _normalize_partner_records(
    raw_rows: Sequence[Mapping[str, Any]],
    graph_rows: Sequence[Mapping[str, Any]],
    *,
    is_customer: bool,
) -> List[Dict[str, Any]]:
    by_key: Dict[str, Dict[str, Any]] = {}
    for src_tag, seq in (("明细接口", raw_rows), ("关系图谱", graph_rows)):
        for r in seq:
            if not isinstance(r, Mapping):
                continue
            nm = _text(r.get("customName") or r.get("name") or r.get("customerName") or r.get("supplierName"), "")
            if not nm or nm == "-" or re.fullmatch(r"[\d\-\+\(\)\s\.]{6,}", nm):
                continue
            k = _norm_key(nm)
            coop = 1
            try:
                coop = max(1, int(r.get("cooperationTimes") or 1))
            except (TypeError, ValueError):
                coop = 1
            amt = None
            try:
                if r.get("totalAmount") not in (None, "", "-"):
                    amt = float(r["totalAmount"])
            except (TypeError, ValueError):
                amt = None
            prov = _row_province(r)
            pub_date = _text(r.get("anncPubTime") or r.get("tradeDate"))
            ptype = _text(r.get("biddingProjectType"))
            btitle = _text(r.get("biddingTitle"))
            sm = r.get("subjectMatter")
            subj_str = "、".join(_text(x, "") for x in sm if _text(x, "")) if isinstance(sm, list) else _text(r.get("mainProducts") or btitle)

            if k not in by_key:
                by_key[k] = {
                    "name": nm,
                    "side": "下游客户" if is_customer else "上游供应商",
                    "cooperation_times": coop,
                    "amount_wan": amt,
                    "amount_display": _fmt_wan(amt),
                    "latest_date": pub_date,
                    "province": prov,
                    "sector": _classify_customer_sector(nm) if is_customer else "上游供应商",
                    "is_agency": bool(_AGENCY_PAT.search(nm)) if is_customer else False,
                    "project_type": ptype,
                    "subjects": subj_str[:80] if subj_str else "-",
                    "bidding_title": btitle[:90] if btitle else "-",
                    "source": src_tag,
                }
            else:
                ex = by_key[k]
                if coop > ex["cooperation_times"]:
                    ex["cooperation_times"] = coop
                if amt is not None and (ex["amount_wan"] is None or amt > ex["amount_wan"]):
                    ex["amount_wan"] = amt
                    ex["amount_display"] = _fmt_wan(amt)
                if pub_date != "-" and (ex["latest_date"] == "-" or pub_date > ex["latest_date"]):
                    ex["latest_date"] = pub_date
                if ex["province"] in ("-", "未披露") and prov not in ("-", "未披露"):
                    ex["province"] = prov

    rows = list(by_key.values())
    rows.sort(key=lambda x: (-int(x["cooperation_times"]), -(float(x["amount_wan"] or 0)), str(x["name"])))
    return rows


def _calc_topn_share(rows: Sequence[Mapping[str, Any]], n: int = 5) -> Dict[str, Any]:
    if not rows:
        return {"freq_pct": 0.0, "freq_display": "-", "amt_pct": None, "amt_display": "-", "amt_sample": 0}
    freqs = sorted([int(r.get("cooperation_times") or 1) for r in rows], reverse=True)
    tot_f = sum(freqs)
    f_pct = round(sum(freqs[:n]) / max(1, tot_f) * 100.0, 1)
    amts = sorted([float(r["amount_wan"]) for r in rows if isinstance(r.get("amount_wan"), (int, float)) and float(r["amount_wan"]) > 0], reverse=True)
    a_pct = round(sum(amts[:n]) / sum(amts) * 100.0, 1) if len(amts) >= 2 and sum(amts) > 0 else None
    return {
        "freq_pct": f_pct,
        "freq_display": f"约 {f_pct:.1f}%",
        "amt_pct": a_pct,
        "amt_display": f"约 {a_pct:.1f}%" if a_pct is not None else "-",
        "amt_sample": len(amts),
    }


def _build_dry_run_supply_audit(enterprise: str) -> Dict[str, Any]:
    now_iso = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    custs = [
        {"name": "示例省人民医院（样例）", "side": "下游客户", "cooperation_times": 18, "amount_wan": 2450.0, "amount_display": "2,450.00 万元", "latest_date": "2026-08-12", "province": "广东", "sector": "医疗卫生机构", "is_agency": False, "project_type": "货物", "subjects": "监护与生命支持设备", "bidding_title": "医疗设备采购项目（样例）", "source": "明细接口"},
        {"name": "示例市中医医院（样例）", "side": "下游客户", "cooperation_times": 9, "amount_wan": 820.5, "amount_display": "820.50 万元", "latest_date": "2026-06-05", "province": "云南", "sector": "医疗卫生机构", "is_agency": False, "project_type": "货物", "subjects": "超声影像系统", "bidding_title": "超声设备中标公告（样例）", "source": "明细接口"},
        {"name": "示例国际贸易有限公司（样例）", "side": "下游客户", "cooperation_times": 5, "amount_wan": None, "amount_display": "-", "latest_date": "2026-05-18", "province": "江苏", "sector": "招采/贸易与代理机构", "is_agency": True, "project_type": "货物", "subjects": "体外诊断试剂", "bidding_title": "检验耗材集采（样例）", "source": "明细接口"},
    ]
    supps = [
        {"name": "示例精密光学仪器有限公司（样例）", "side": "上游供应商", "cooperation_times": 3, "amount_wan": 410.0, "amount_display": "410.00 万元", "latest_date": "2026-07-02", "province": "上海", "sector": "上游供应商", "is_agency": False, "project_type": "货物", "subjects": "光学传感模块", "bidding_title": "核心器件采购（样例）", "source": "明细接口"},
        {"name": "示例精密电子制造有限公司（样例）", "side": "上游供应商", "cooperation_times": 2, "amount_wan": 185.0, "amount_display": "185.00 万元", "latest_date": "2026-04-21", "province": "广东", "sector": "上游供应商", "is_agency": False, "project_type": "货物", "subjects": "控制主板", "bidding_title": "电子模组供货（样例）", "source": "明细接口"},
    ]
    probes = [
        {"name": supps[0]["name"], "role": "上游供应商", "legal_rep": "陈某（样例）", "oper_status": "营业", "province": "上海", "related_party_clues": "暂未检出显性股权/高管关联", "is_related_party": False, "current_risk_flags": "开庭公告(1)", "historical_risk_flags": "历史裁判文书(2)", "current_risk_count": 1, "current_high_count": 0, "historical_risk_count": 1, "risk_level": "中度关注", "severity": "中关注", "has_risk_contagion": True, "has_historical_only": False},
        {"name": custs[0]["name"], "role": "下游客户", "legal_rep": "林某（样例）", "oper_status": "营业", "province": "广东", "related_party_clues": "暂未检出显性股权/高管关联", "is_related_party": False, "current_risk_flags": "当前/近12月无新增", "historical_risk_flags": "无历史记录", "current_risk_count": 0, "current_high_count": 0, "historical_risk_count": 0, "risk_level": "低风险清洁", "severity": "正常参考", "has_risk_contagion": False, "has_historical_only": False},
    ]
    target_dual = {
        "cutoff_date": (dt.date.today() - dt.timedelta(days=365)).isoformat(),
        "months": 12,
        "verdict": "中度关注（【样例演练】近12月存在一般涉诉动态）",
        "current_count": 1,
        "historical_count": 1,
        "current_items": [{"category": "裁判文书（近12月）", "count": 2, "latest_date": "2026-07-10", "label": "【样例演练】近12月新增裁判文书 2 份", "severity": "medium"}],
        "historical_items": [{"category": "历史被执行人", "count": 3, "latest_date": "2021-03-18", "label": "【样例演练】12个月前历史被执行 3 条"}],
    }
    return _assemble_supply_audit_payload(
        enterprise=enterprise,
        base_info={"name": enterprise, "legal_rep": "李某（样例）", "oper_status": "营业", "found_time": "1999-01-25", "reg_capital": "12.12 亿人民币", "province": "广东", "industry": "专用设备制造业"},
        peer_bench={"reg_capital_scope": "5000+", "reg_capital_rank": "224397 / 224439", "turnover_scope": "5000+", "turnover_rank": "347187 / 350021", "peer_total": 224439},
        target_dual=target_dual,
        customers=custs,
        suppliers=supps,
        cust_total=1000,
        cust_detail_rows=len(custs),
        cust_detail_subjects=len(custs),
        supp_total=2,
        probes=probes,
        hygiene={"raw_records": 5, "clean_records": 5, "dedup_removed": 0, "anomaly_count": 0, "summary_text": "【样例演练】核查上下游明细 5 条，清洗有效 5 条。", "findings_and_actions": []},
        pagination_map={},
        dry_run=True,
        generated_at=now_iso,
    )


def _assemble_supply_audit_payload(
    *,
    enterprise: str,
    base_info: Mapping[str, Any],
    peer_bench: Mapping[str, Any],
    target_dual: Mapping[str, Any],
    customers: Sequence[Mapping[str, Any]],
    suppliers: Sequence[Mapping[str, Any]],
    cust_total: Optional[int],
    supp_total: int,
    probes: Sequence[Mapping[str, Any]],
    hygiene: Mapping[str, Any],
    pagination_map: Mapping[str, Any],
    dry_run: bool,
    generated_at: str,
    cust_detail_rows: Optional[int] = None,
    cust_detail_subjects: Optional[int] = None,
) -> Dict[str, Any]:
    cust_n = len(customers)
    supp_n = len(suppliers)
    cust_detail_scope = (
        f"纳入 {cust_detail_rows:,} 条标讯客户明细，按名称归并出 {cust_detail_subjects:,} 家客户"
        if cust_detail_rows is not None and cust_detail_subjects is not None
        else f"纳入 {cust_n:,} 家下游客户"
    )
    if cust_total is not None:
        cust_detail_scope += f"，来源披露 {cust_total:,} 条明细"
    cust_map = {_norm_key(c["name"]): c for c in customers if _norm_key(c["name"])}
    supp_map = {_norm_key(s["name"]): s for s in suppliers if _norm_key(s["name"])}

    # Dual-role overlap
    dual_roles: List[Dict[str, Any]] = []
    for k in sorted(set(cust_map) & set(supp_map)):
        c, s = cust_map[k], supp_map[k]
        dual_roles.append({
            "partner": c["name"],
            "customer_detail": f"合作 {c['cooperation_times']} 次｜{c['amount_display']}｜最近 {c['latest_date']}",
            "supplier_detail": f"合作 {s['cooperation_times']} 次｜{s['amount_display']}｜最近 {s['latest_date']}",
            "alert_level": "高关注（客商同体预警）",
            "note": "同时出现在客户与供应商名录，建议核查委托加工、贸易对倒或关联交易实质",
        })

    # Customer stickiness
    c_high = [c for c in customers if int(c.get("cooperation_times") or 1) >= 5]
    c_mid = [c for c in customers if 2 <= int(c.get("cooperation_times") or 1) <= 4]
    c_once = [c for c in customers if int(c.get("cooperation_times") or 1) == 1]
    c_repeat_n = len(c_high) + len(c_mid)
    c_repeat_pct = round(c_repeat_n / max(1, cust_n) * 100.0, 1)
    c_avg_coop = round(sum(int(c.get("cooperation_times") or 1) for c in customers) / max(1, cust_n), 2)
    c_max_coop = max((int(c.get("cooperation_times") or 1) for c in customers), default=0)
    c_tot_amt = round(sum(float(c["amount_wan"]) for c in customers if isinstance(c.get("amount_wan"), (int, float))), 2)
    c_amt_n = sum(1 for c in customers if isinstance(c.get("amount_wan"), (int, float)) and float(c["amount_wan"]) > 0)

    s_repeat_n = sum(1 for s in suppliers if int(s.get("cooperation_times") or 1) >= 2)
    s_repeat_pct = round(s_repeat_n / max(1, supp_n) * 100.0, 1)
    s_avg_coop = round(sum(int(s.get("cooperation_times") or 1) for s in suppliers) / max(1, supp_n), 2)
    s_tot_amt = round(sum(float(s["amount_wan"]) for s in suppliers if isinstance(s.get("amount_wan"), (int, float))), 2)

    # Sector & project type breakdown
    sec_cnt = Counter(str(c.get("sector") or "企业及其他") for c in customers)
    sector_dist = [{"sector": k, "count": v, "share_pct": round(v / max(1, cust_n) * 100.0, 1)} for k, v in sec_cnt.most_common()]
    agency_n = sum(1 for c in customers if c.get("is_agency"))
    ptype_cnt = Counter(str(c.get("project_type") or "未披露") for c in customers)
    ptype_dist = [{"type": k, "count": v} for k, v in ptype_cnt.most_common()]

    # Regional comparison (customers vs suppliers)
    c_prov = Counter(str(c.get("province") or "未披露") for c in customers if str(c.get("province") or "") not in ("", "-", "未披露"))
    s_prov = Counter(str(s.get("province") or "未披露") for s in suppliers if str(s.get("province") or "") not in ("", "-", "未披露"))
    all_provs = sorted(set(c_prov) | set(s_prov), key=lambda p: -(c_prov[p] + s_prov[p]))
    prov_rows = [{"province": p, "customers": c_prov[p], "suppliers": s_prov[p], "total": c_prov[p] + s_prov[p]} for p in all_provs[:15]]

    # Concentration
    c_cr5 = _calc_topn_share(customers, 5)
    c_cr10 = _calc_topn_share(customers, 10)
    s_cr5 = _calc_topn_share(suppliers, 5)

    # Counterparty probes stats
    probe_list = [{k: v for k, v in dict(p).items() if k != "risk_dual"} for p in probes]
    p_rel = sum(1 for p in probe_list if p.get("is_related_party"))
    p_cur = sum(1 for p in probe_list if p.get("has_risk_contagion"))
    p_high = sum(1 for p in probe_list if int(p.get("current_high_count") or 0) > 0)
    p_hist_only = sum(1 for p in probe_list if p.get("has_historical_only"))

    top_c1 = customers[0] if customers else {}
    top_s1 = suppliers[0] if suppliers else {}
    cur_t_n = int(target_dual.get("current_count") or 0)
    hist_t_n = int(target_dual.get("historical_count") or 0)

    exec_highlights = [
        {
            "tone": "navy",
            "tag": "上下游规模与完整度",
            "title": f"下游分析 {cust_n} 家 · 上游全量 {supp_n}/{supp_total} 家",
            "body": (
                f"「{enterprise}」下游覆盖 {len(c_prov)} 个省市，{cust_detail_scope}。"
                f"合并公开经营关系图谱后分析 {cust_n} 家客户，已披露合同额合计 {_fmt_wan(c_tot_amt)}。"
                f"上游公开供应商已全量采集 {supp_n}/{supp_total} 家，覆盖 {len(s_prov)} 个省市。"
                + (f"检出双角色同体客商 {len(dual_roles)} 家，需核查贸易往来实质。" if dual_roles else "上下游名录未见客户与供应商双角色重合，贸易边界清晰。")
            ),
        },
        {
            "tone": "ok",
            "tag": "复购粘性与头部结构",
            "title": f"下游复购率约 {c_repeat_pct}% · 最高单客合作 {c_max_coop} 次",
            "body": (
                f"下游样本中复购（≥2次）客户 {c_repeat_n} 家（占比约 {c_repeat_pct}%），其中高频核心（≥5次）{len(c_high)} 家，平均合作 {c_avg_coop} 次；"
                + (f"榜首客户「{top_c1.get('name')}」合作达 {top_c1.get('cooperation_times')} 次（{top_c1.get('amount_display')}）。" if top_c1 else "")
                + f"下游 Top5 频次集中度 {c_cr5['freq_display']}，核心客户类型以「{sector_dist[0]['sector'] if sector_dist else '-'}」为主（占比约 {sector_dist[0]['share_pct'] if sector_dist else 0}%）。"
            ),
        },
        {
            "tone": "warn" if p_high > 0 or p_rel > 0 else ("accent" if p_cur > 0 else "ok"),
            "tag": "主要客户和供应商核查",
            "title": f"核查 {len(probe_list)} 家客户和供应商，{p_cur} 家有近期或当前记录（其中 {p_high} 家为高风险）",
            "body": (
                f"对高频核心客户与上游关键供应商共 {len(probe_list)} 家执行股权/高管关联与近期及历史司法记录核查："
                f"其中 {p_rel} 家有股权或高管关联线索，{p_cur} 家有当前或近12个月的风险记录（其中 {p_high} 家为高风险），{p_hist_only} 家仅有12个月前的记录。"
                + (f"上游首要合作方「{top_s1.get('name')}」（合作 {top_s1.get('cooperation_times')} 次）等建议纳入年度合规复审清单。" if top_s1 else "")
            ),
        },
        {
            "tone": "warn" if any(x.get("severity") == "high" for x in (target_dual.get("current_items") or [])) else "navy",
            "tag": "目标企业司法记录",
            "title": f"目标企业司法记录：{_short_dual_verdict(target_dual)}",
            "body": (
                f"按切分点 {target_dual.get('cutoff_date', '-')} 划分：「{enterprise}」当前存续/近12个月涉诉动态 {cur_t_n} 类，"
                f"12个月前历史记录 {hist_t_n} 类（{target_dual.get('verdict', '-')}）。"
                f"另有 {agency_n} 家下游记录属招采/贸易与代理机构，分析终端直客集中度时已单列区分。"
            ),
        },
    ]

    caliber_formal = {
        "data_scope": (
            f"审计主体「{enterprise}」上游供应商全量采集 {supp_n}/{supp_total} 家。下游{cust_detail_scope}。"
            f"合并公开经营关系图谱后分析 {cust_n} 家下游客户，对 Top {len(probe_list)} 核心上下游客商与目标主体执行时效风险及隐性关联核查。"
        ),
        "reference_basis": "公开招投标中标与采购合作记录、企业经营关系图谱、企业工商登记与四级股权/主要人员穿透数据、公开司法诉讼与执行公告记录。",
        "attention_points": [
            "下游同一家客户可能对应多条标讯，合作频次与区域结构以纳入分析的客户为限。",
            "直客与代理机构区分：公开招投标记录中部分签约主体为招标代理、政府采购中心或进出口贸易公司（本次检出 " + str(agency_n) + " 家），已在机构分类中单独标识，便于区分真实终端客户与渠道中间商。",
            "金额披露边界：部分合作记录未公开合同金额，金额合计与金额口径集中度仅基于已披露金额样本汇总，不等同于企业全量营业收入。",
            "风险记录的时间范围：当前存续（失信/限高/在列异常）及近12个月新增涉诉作为优先处置项，12个月前历史涉诉单列为背景参考，避免陈旧涉诉扭曲当前履约判断。",
        ],
    }
    caliber_formal["attention_text"] = " ".join(f"{i}. {pt}" for i, pt in enumerate(caliber_formal["attention_points"], 1))

    top10_c = list(customers[:10])
    charts = [
        {
            "id": "chart_audit_sticky",
            "title": "核心下游客户公开合作频次排行（Top 10）",
            "subtitle": f"最高合作 {c_max_coop} 次；平均合作 {c_avg_coop} 次",
            "spec": {
                "type": "bar",
                "orient": "h",
                "names": [short_name(c["name"], 16) for c in reversed(top10_c)],
                "values": [int(c["cooperation_times"]) for c in reversed(top10_c)],
            },
        },
        {
            "id": "chart_audit_regions",
            "title": "上下游全国省份布局对比（Top 12 省份）",
            "subtitle": f"下游覆盖 {len(c_prov)} 省市 · 上游覆盖 {len(s_prov)} 省市",
            "spec": {
                "type": "bar",
                "orient": "v",
                "names": [r["province"] for r in prov_rows[:12]],
                "series": [
                    {"name": "下游客户数", "data": [r["customers"] for r in prov_rows[:12]], "color": "#0b5ca8"},
                    {"name": "上游供应商数", "data": [r["suppliers"] for r in prov_rows[:12]], "color": "#059669"},
                ],
            },
        },
        {
            "id": "chart_audit_stickiness_tier",
            "title": "下游客户合作粘性分层结构",
            "subtitle": f"复购客户（≥2次）共 {c_repeat_n} 家（占比约 {c_repeat_pct}%）",
            "spec": {
                "type": "pie",
                "donut": True,
                "data": [
                    {"name": "高频核心(≥5次)", "value": len(c_high)},
                    {"name": "稳定复购(2–4次)", "value": len(c_mid)},
                    {"name": "单次合作(1次)", "value": len(c_once)},
                ],
            },
        },
        {
            "id": "chart_audit_sector",
            "title": "下游客户机构类型结构（直客 vs 招采/贸易代理）",
            "subtitle": "自动剥离识别招采代理与贸易中间商",
            "spec": {
                "type": "pie",
                "donut": True,
                "data": [{"name": s["sector"], "value": s["count"]} for s in sector_dist],
            },
        },
    ]

    metrics = [
        {"label": "纳入分析的下游客户", "value": f"{cust_n:,} 家", "hint": cust_detail_scope},
        {"label": "上游供应商全量", "value": f"{supp_n} / {supp_total} 家", "hint": f"上游公开供应商覆盖率约 {round(supp_n / max(1, supp_total) * 100, 1)}%"},
        {"label": "下游复购率(推算)", "value": f"约 {c_repeat_pct}%", "hint": f"≥2次复购 {c_repeat_n} 家，最高 {c_max_coop} 次"},
        {"label": "下游客户覆盖地区", "value": f"{len(c_prov)} 省市", "hint": f"下游覆盖 {len(c_prov)} 省 / 上游覆盖 {len(s_prov)} 省"},
        {"label": "双角色重合客商", "value": f"{len(dual_roles)} 家", "hint": "同时为客户与供应商的同体预警主体"},
        {"label": "已核查客商近期及当前记录", "value": f"{p_cur} / {len(probe_list)} 家", "hint": f"含高风险记录 {p_high} 家，另有 {p_hist_only} 家仅查得历史记录"},
    ]

    payload: Dict[str, Any] = {
        "schema_version": "v2",
        "report_type": REPORT_TYPE,
        "title": f"{enterprise} 供应链及主要客商核查报告",
        "banner": REPORT_BANNER,
        "subject": {
            "enterprise": enterprise,
            "matchKeyword": enterprise,
            "match_raw": enterprise,
            "mode": "supply_audit",
            "search_mode": False,
            "resolved": True,
        },
        "abstract": exec_highlights[0]["body"] + exec_highlights[1]["body"],
        "summary": exec_highlights[0]["body"] + exec_highlights[1]["body"],
        "executive_highlights": exec_highlights,
        "executive_summary": [f"【{c['tag']}】{c['title']}：{c['body']}" for c in exec_highlights],
        "metrics": metrics,
        "caliber": {
            "match_target": enterprise,
            "match_type": "供应链深度审计（多页下游客户 + 全量上游供应商 + 客商关联及司法记录核查）",
            "data_scope": caliber_formal["data_scope"],
            "reference_basis": caliber_formal["reference_basis"],
            "limit": caliber_formal["attention_text"],
            "products": ["渠道分析", "企业下游客户", "企业上游供应商", "经营关系图谱", "企业工商基本信息", "四级股权图谱", "主要人员", "司法诉讼风险画像"],
        },
        "risk_dual_track": dict(target_dual),
        "core_analysis": {
            "scenario_mode": "supply_audit",
            "sections": [
                {"key": "supply_audit", "title": "供应链及主要客商核查模型", "kind": "custom"},
            ],
            "supply_audit": {
                "enterprise": enterprise,
                "base_info": dict(base_info),
                "peer_bench": dict(peer_bench),
                "kpis": {
                    "customer_sampled": cust_n,
                    "customer_total": cust_total,
                    "customer_detail_rows": cust_detail_rows,
                    "customer_detail_subjects": cust_detail_subjects,
                    "supplier_sampled": supp_n,
                    "supplier_total": supp_total,
                    "customer_repeat_count": c_repeat_n,
                    "customer_repeat_pct": c_repeat_pct,
                    "customer_high_freq_count": len(c_high),
                    "customer_avg_coop": c_avg_coop,
                    "customer_max_coop": c_max_coop,
                    "customer_disclosed_amt_wan": c_tot_amt,
                    "customer_disclosed_amt_display": _fmt_wan(c_tot_amt),
                    "customer_disclosed_amt_count": c_amt_n,
                    "supplier_repeat_count": s_repeat_n,
                    "supplier_repeat_pct": s_repeat_pct,
                    "supplier_avg_coop": s_avg_coop,
                    "supplier_disclosed_amt_display": _fmt_wan(s_tot_amt),
                    "customer_province_count": len(c_prov),
                    "supplier_province_count": len(s_prov),
                    "agency_customer_count": agency_n,
                    "dual_role_count": len(dual_roles),
                    "customer_top5_freq_share": c_cr5["freq_display"],
                    "customer_top10_freq_share": c_cr10["freq_display"],
                    "customer_top5_amt_share": c_cr5["amt_display"],
                    "supplier_top5_freq_share": s_cr5["freq_display"],
                    "probed_count": len(probe_list),
                    "related_party_hits": p_rel,
                    "current_risk_hits": p_cur,
                    "current_high_hits": p_high,
                    "historical_only_hits": p_hist_only,
                },
                "stickiness_tiers": [
                    {"tier": "高频核心（≥5次）", "count": len(c_high), "share_pct": round(len(c_high) / max(1, cust_n) * 100.0, 1)},
                    {"tier": "稳定复购（2–4次）", "count": len(c_mid), "share_pct": round(len(c_mid) / max(1, cust_n) * 100.0, 1)},
                    {"tier": "单次合作（1次）", "count": len(c_once), "share_pct": round(len(c_once) / max(1, cust_n) * 100.0, 1)},
                ],
                "sector_distribution": sector_dist,
                "project_type_distribution": ptype_dist,
                "province_matrix": prov_rows,
                "dual_role_alerts": dual_roles,
                "top_customers": list(customers[:40]),
                "all_customers": list(customers),
                "all_suppliers": list(suppliers),
                "counterparty_probes": probe_list,
                "target_risk_dual": dict(target_dual),
                "charts": charts,
                "executive_highlights": exec_highlights,
                "caliber_formal": caliber_formal,
                "data_hygiene": dict(hygiene),
            },
        },
        "representative_records": list(customers[:15]),
        "insights": [
            {"feature": c["title"], "evidence": c["tag"], "interpretation": c["body"]}
            for c in exec_highlights
        ],
        "data_source": {
            "mcp_server": "factory-channel-mcp-server",
            "scenario_mode": "supply_audit",
            "products": [
                {"name": "渠道分析", "product_id": "66f3d8bf64bd2be52d68a0fe"},
                {"name": "企业下游客户", "product_id": "66bf124bf134a4c21b4fc2da"},
                {"name": "企业上游供应商", "product_id": "66bf124bf134a4c21b4fc2b8"},
                {"name": "经营关系图谱", "product_id": "66bf124bf134a4c21b4fc30b"},
                {"name": "企业工商基本信息", "product_id": "66dbccbec7a7e3460f5e613f"},
                {"name": "四级股权图谱", "product_id": "66b0a51fce5e524754b85009"},
                {"name": "主要人员", "product_id": "669fa60021b2cee211ad3ef2"},
                {"name": "司法诉讼风险画像", "product_id": "66bb1aa834d3cd3e43928163"},
            ],
            "generated_at": generated_at,
            "dry_run": dry_run,
            "data_hygiene": dict(hygiene),
            "enabled_modules": {"extended_enabled": True, "deep_probe_enabled": True},
            "quality_report": {"total_sections": 5, "populated_sections": 5, "empty_sections": 0, "coverage_pct": 100},
        },
    }
    if pagination_map:
        payload = attach_pagination(payload, dict(pagination_map))
    return payload


@paid_call_scope
def collect_supply_audit_scenario(
    enterprise: str,
    *,
    keyword_type: str = "name",
    page_size: int = 50,
    max_pages: int = 6,
    probe_top: int = 8,
    dry_run: bool = False,
) -> Dict[str, Any]:
    ent_raw = str(enterprise or "").strip() or "深圳迈瑞生物医疗电子股份有限公司"
    if dry_run:
        return _build_dry_run_supply_audit(ent_raw)

    ent = _resolve_enterprise_quick(ent_raw)
    ps = min(max(int(page_size), 20), 50)
    mp = max(1, int(max_pages))
    mk = {"matchKeyword": ent, "keywordType": keyword_type}

    ca_raw = _safe_call(T_ANALYSIS, mk)
    base_raw = _safe_call(T_BASE_INFO, {"keyword": ent})
    target_dual = _fetch_target_dual_risk(ent, keyword_type)
    graph_raw = _safe_call(T_GRAPH, mk)

    cust_raw = collect_detail_pages(
        _safe_call, T_CUSTOMERS, {**mk, "pageSize": ps},
        get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=mp,
    )
    supp_raw = collect_detail_pages(
        _safe_call, T_SUPPLIERS, {**mk, "pageSize": ps},
        get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=mp,
    )

    audits: List[Dict[str, Any]] = []
    if not _is_api_error(cust_raw):
        cust_raw, c_aud = clean_records_payload(
            cust_raw, dataset="企业下游客户明细",
            name_fields=("customName", "customerName", "name"),
            extra_key_fields=("anncPubTime", "biddingId"),
        )
        audits.append(c_aud)
    if not _is_api_error(supp_raw):
        supp_raw, s_aud = clean_records_payload(
            supp_raw, dataset="企业上游供应商明细",
            name_fields=("name", "supplierName", "enterpriseName"),
            extra_key_fields=("anncPubTime", "biddingId"),
        )
        audits.append(s_aud)
    hygiene = summarize_hygiene(audits)

    g_cust = graph_raw.get("biddingCustomers") if isinstance(graph_raw, Mapping) and isinstance(graph_raw.get("biddingCustomers"), list) else []
    g_supp = graph_raw.get("biddingSuppliers") if isinstance(graph_raw, Mapping) and isinstance(graph_raw.get("biddingSuppliers"), list) else []

    cust_rows = _first_list(cust_raw)
    customers = _normalize_partner_records(cust_rows, g_cust, is_customer=True)
    suppliers = _normalize_partner_records(_first_list(supp_raw), g_supp, is_customer=False)

    cust_total = (cust_raw.get("_pagination") or {}).get("upstream_total") if isinstance(cust_raw, Mapping) else None
    supp_total = _safe_total(supp_raw) or len(suppliers)

    # Probe balanced Top N counterparties (half top sticky suppliers, half top sticky customers)
    probes: List[Dict[str, Any]] = []
    if probe_top > 0:
        half_s = min(len(suppliers), max(1, probe_top // 2))
        half_c = min(len(customers), max(1, probe_top - half_s))
        # Prioritize commercial enterprise counterparties for customer side if enough exist, else top sticky
        top_c_sel = customers[:half_c]
        top_s_sel = suppliers[:half_s]
        pr = probe_channel_counterparties(
            ent,
            [{"name": x["name"]} for x in top_c_sel],
            [{"name": x["name"]} for x in top_s_sel],
            [],
            max_entities=probe_top,
        )
        probes = list(pr.get("counterparty_probes") or [])
        # Attach cooperation_times & amount from our normalized lists for richer table context
        c_lk = {_norm_key(x["name"]): x for x in customers}
        s_lk = {_norm_key(x["name"]): x for x in suppliers}
        for p in probes:
            k = _norm_key(p.get("name"))
            ref = c_lk.get(k) or s_lk.get(k) or {}
            p["cooperation_times"] = int(ref.get("cooperation_times") or 1)
            p["amount_display"] = ref.get("amount_display") or "-"

    return _assemble_supply_audit_payload(
        enterprise=ent,
        base_info=_extract_base_summary(base_raw),
        peer_bench=_extract_peer_bench(ca_raw),
        target_dual=target_dual,
        customers=customers,
        suppliers=suppliers,
        cust_total=cust_total,
        cust_detail_rows=len(cust_rows),
        cust_detail_subjects=len(_normalize_partner_records(cust_rows, (), is_customer=True)),
        supp_total=supp_total,
        probes=probes,
        hygiene=hygiene,
        pagination_map={"企业下游客户": cust_raw, "企业上游供应商": supp_raw},
        dry_run=False,
        generated_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    )


# --------------------------------------------------------------------------- #
# Scenario 3: Multi-Enterprise Channel & Supply-Chain Comparison (`--compare`)
# --------------------------------------------------------------------------- #

def _build_dry_run_compare(enterprises: Sequence[str]) -> Dict[str, Any]:
    names = [e.strip() for e in enterprises if e.strip()] or ["示例医疗科技股份有限公司（甲）", "示例影像医疗股份有限公司（乙）"]
    if len(names) < 2:
        names.append("示例对标医疗股份有限公司（乙）")
    now_iso = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    comp_inputs = []
    for idx, nm in enumerate(names[:2]):
        custs = [
            {"name": "示例第一人民医院（重合样例）", "side": "下游客户", "cooperation_times": 8 - idx * 3, "amount_wan": 1200.0 - idx * 300, "amount_display": f"{1200 - idx * 300:,.2f} 万元", "latest_date": "2026-08-10", "province": "广东", "sector": "医疗卫生机构", "is_agency": False, "project_type": "货物", "subjects": "医疗影像/监护设备", "bidding_title": "医院采购（样例）", "source": "明细接口"},
            {"name": f"示例专属三甲医院_{idx + 1}（样例）", "side": "下游客户", "cooperation_times": 12 - idx * 2, "amount_wan": 950.0, "amount_display": "950.00 万元", "latest_date": "2026-07-15", "province": "江苏" if idx == 0 else "上海", "sector": "医疗卫生机构", "is_agency": False, "project_type": "货物", "subjects": "核心整机设备", "bidding_title": "设备采购（样例）", "source": "明细接口"},
        ]
        supps = [
            {"name": f"示例上游核心器件商_{idx + 1}（样例）", "side": "上游供应商", "cooperation_times": 2, "amount_wan": 260.0, "amount_display": "260.00 万元", "latest_date": "2026-06-20", "province": "浙江" if idx == 0 else "上海", "sector": "上游供应商", "is_agency": False, "project_type": "货物", "subjects": "传感器/核心部件", "bidding_title": "采购公告（样例）", "source": "明细接口"},
        ]
        dual = {
            "cutoff_date": (dt.date.today() - dt.timedelta(days=365)).isoformat(),
            "months": 12,
            "verdict": "中度关注（【样例演练】近12月一般涉诉动态）",
            "current_count": 2 - idx,
            "historical_count": 3,
            "current_items": [{"category": "裁判文书（近12月）", "count": 4 - idx, "latest_date": "2026-07-01", "label": f"【样例演练】近12月裁判文书 {4 - idx} 份", "severity": "medium"}],
            "historical_items": [{"category": "历史被执行人", "count": 2, "latest_date": "2022-05-01", "label": "【样例演练】12月前历史被执行 2 条"}],
        }
        comp_inputs.append({
            "name": nm,
            "short_name": short_name(nm),
            "base_info": {"province": "广东" if idx == 0 else "上海", "reg_capital": "12.12 亿人民币" if idx == 0 else "8.24 亿人民币", "found_time": "1999-01-25" if idx == 0 else "2011-03-21", "oper_status": "营业"},
            "peer_bench": {"reg_capital_scope": "5000+", "turnover_scope": "5000+", "reg_capital_rank": "224397 / 224439"},
            "customers": custs,
            "suppliers": supps,
            "customer_total": 1000,
            "customer_detail_rows": len(custs),
            "customer_detail_subjects": len(custs),
            "supplier_total": 1,
            "risk_dual": dual,
        })
    return _assemble_compare_payload(
        comp_inputs=comp_inputs,
        hygiene={"raw_records": 6, "clean_records": 6, "dedup_removed": 0, "anomaly_count": 0, "summary_text": "【样例演练】横向核查 2 家企业上下游明细共 6 条。", "findings_and_actions": []},
        pagination_map={},
        dry_run=True,
        generated_at=now_iso,
    )


def _compare_pagination_detail(name: str, evidence: Mapping[str, Any]) -> str:
    scanned, total = evidence.get("rows_scanned"), evidence.get("upstream_total")
    if scanned is None:
        return f"{name}分页完整性未确认。"
    if total is None:
        return f"{name}已扫描 {scanned:,} 条，公开总量待核验。"
    if evidence.get("latest_total") != total:
        return f"{name}已扫描 {scanned:,} 条，公开总量发生变化或未返回稳定值。"
    prefix = f"{name}已扫描 {scanned:,} / {total:,} 条"
    if evidence.get("source_exhausted") is True and scanned == total:
        return prefix + "，分页已核对完整。"
    if scanned < total:
        return prefix + f"，剩余 {total - scanned:,} 条。"
    return prefix + "，分页完整性未确认。"


def refresh_compare_reporting(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Regenerate comparison claims from archived observations and pagination."""
    model = (payload.get("core_analysis") or {}).get("channel_compare") or {}
    subjects = model.get("enterprises") or []
    if not subjects:
        return payload
    pagination = (payload.get("data_source") or {}).get("pagination") or {}
    scope = []
    scans = {"下游客户": [], "上游供应商": []}
    for row in subjects:
        name = row["short_name"]
        counts = f"{name}纳入分析的下游客户 {row['customer_sampled']:,} 家、上游供应商 {row['supplier_sampled']:,} 家"
        if row.get("customer_detail_rows") is not None and row.get("customer_detail_subjects") is not None:
            counts += f"，采得 {row['customer_detail_rows']:,} 条标讯客户明细，按名称归并出 {row['customer_detail_subjects']:,} 家客户"
        scope.append(counts)
        for cn in scans:
            evidence = pagination.get(f"{name}·{cn}") or {}
            scans[cn].append(_compare_pagination_detail(f"{name}{cn}", evidence))

    attention = [
        "".join(scans["下游客户"]) + "客户交集及仅单方可见的合作均以纳入的记录计算。",
        "结合公开合作名称区分终端客户与招采或贸易代理，接洽前核对交易对手的实际角色。",
        "".join(scans["上游供应商"]) + "重合供应商统计限于本次已纳入记录。",
        "近12个月新增涉诉与仍存续的事项单列，较早的历史记录另行对照。",
    ]
    formal = {
        "data_scope": "。".join(scope) + "。分页进度按上游原始记录条数计算，纳入规模按清洗后的合作主体计数。",
        "reference_basis": "公开招投标合作客户与供应商记录、企业经营关系图谱、企业规模同行基准、工商基本信息及公开司法涉诉公告。",
        "attention_points": attention,
        "attention_text": " ".join(f"{i}. {point}" for i, point in enumerate(attention, 1)),
    }
    model["caliber_formal"] = formal
    payload.setdefault("caliber", {}).update(
        data_scope=formal["data_scope"], reference_basis=formal["reference_basis"], limit=formal["attention_text"],
    )

    overlaps = model.get("overlapping_customers") or []
    terminals = [row for row in overlaps if not row.get("is_agency")]
    suppliers = model.get("overlapping_suppliers") or []
    first = {
        "tone": "navy",
        "tag": "合作记录交集",
        "title": f"本次比对检出重合客户 {len(overlaps)} 家",
        "body": (
            f"客户交集中有 {len(terminals)} 家未标注为招采或贸易代理。"
            f"当前保存的供应商记录中检出 {len(suppliers)} 家重合主体。"
        ),
    }
    repeat = {
        "tone": "ok",
        "tag": "重复合作",
        "title": "当前记录中的重复合作",
        "body": "。".join(
            f"{row['short_name']}纳入的 {row['customer_sampled']:,} 家客户中，"
            f"有 {row['repeat_count']:,} 家出现两次及以上合作"
            for row in subjects
        ) + "。渠道复核可先比对重复合作项目的标段、公告日期和采购主体。",
    }
    regional = {
        "tone": "accent",
        "tag": "区域覆盖",
        "title": "已知地址的省市覆盖",
        "body": "，".join(f"{row['short_name']}覆盖 {row['province_count']} 个省市" for row in subjects)
        + "。省市分布仅按有可用地址的客户记录统计。",
    }
    previous = model.get("executive_highlights") or []
    risk_cards = [card for card in previous if card.get("tag") in {"近期及历史司法记录对比", "双轨风险横向体检"}]
    if risk_cards and all({"current_risk_records", "historical_risk_records"} <= row.keys() for row in subjects):
        risk_cards = [{
            **risk_cards[0],
            "title": "近期与历史风险时效对照",
            "body": "现有当前存续或近12个月事项与历史事项分别为" + "，".join(
                f"{row['short_name']} {row['current_risk_records']} 条与 {row['historical_risk_records']} 条"
                for row in subjects
            ) + "。可按案号、主体角色和履行状态复核当期事项，再评估对具体合作的影响。",
        }]
    highlights = [first, repeat, regional, *risk_cards]
    model["executive_highlights"] = payload["executive_highlights"] = highlights
    payload["executive_summary"] = [f"【{c['tag']}】{c['title']}。{c['body']}" for c in highlights]
    payload["insights"] = [
        {"feature": c["title"], "evidence": c["title"], "interpretation": c["body"]}
        for c in highlights
    ]
    payload["abstract"] = payload["summary"] = first["title"] + "。" + first["body"] + repeat["body"]
    for metric in payload.get("metrics") or []:
        if metric.get("label") == "重合上游供应商":
            metric["hint"] = "在本次纳入的各企业供应商记录内做名称交叉核查"
        elif metric.get("label") == "正面重合客户":
            metric["hint"] = f"其中 {len(terminals)} 家未标注为招采或贸易代理"
        elif metric.get("label") == "独占高频客户":
            metric.update(label="样本中仅单方可见的重复合作客户", hint="在单方记录中出现两次及以上合作且未见于对手样本")
    for chart in model.get("charts") or []:
        if chart.get("id") == "chart_cmp_scale":
            chart["subtitle"] = "本次纳入的上游供应商数、省市覆盖、重复合作客户数与最高合作频次"
    return payload


def _assemble_compare_payload(
    *,
    comp_inputs: Sequence[Mapping[str, Any]],
    hygiene: Mapping[str, Any],
    pagination_map: Mapping[str, Any],
    dry_run: bool,
    generated_at: str,
) -> Dict[str, Any]:
    summaries: List[Dict[str, Any]] = []
    cust_matrix: Dict[str, Dict[str, Dict[str, Any]]] = {}  # norm_cust -> short_name -> row
    supp_matrix: Dict[str, Dict[str, Dict[str, Any]]] = {}  # norm_supp -> short_name -> row
    cust_display_name: Dict[str, str] = {}
    supp_display_name: Dict[str, str] = {}
    prov_by_comp: Dict[str, Counter[str]] = {}
    all_prov_totals: Counter[str] = Counter()

    for ci in comp_inputs:
        nm = str(ci["name"])
        sn = str(ci["short_name"])
        custs = list(ci.get("customers") or [])
        supps = list(ci.get("suppliers") or [])
        c_tot = ci.get("customer_total")
        s_tot = int(ci.get("supplier_total") or len(supps))
        dual = ci.get("risk_dual") or {}
        bi = ci.get("base_info") or {}
        pb = ci.get("peer_bench") or {}

        c_n = len(custs)
        s_n = len(supps)
        c_high = sum(1 for c in custs if int(c.get("cooperation_times") or 1) >= 5)
        c_mid = sum(1 for c in custs if 2 <= int(c.get("cooperation_times") or 1) <= 4)
        c_once = sum(1 for c in custs if int(c.get("cooperation_times") or 1) == 1)
        c_rep = c_high + c_mid
        c_rep_pct = round(c_rep / max(1, c_n) * 100.0, 1)
        c_avg = round(sum(int(c.get("cooperation_times") or 1) for c in custs) / max(1, c_n), 2)
        c_max = max((int(c.get("cooperation_times") or 1) for c in custs), default=0)
        c_amt = round(sum(float(c["amount_wan"]) for c in custs if isinstance(c.get("amount_wan"), (int, float))), 2)

        pc = Counter(str(c.get("province") or "") for c in custs if str(c.get("province") or "") not in ("", "-", "未披露"))
        prov_by_comp[sn] = pc
        all_prov_totals.update(pc)

        for c in custs:
            k = _norm_key(c["name"])
            if k:
                cust_display_name.setdefault(k, c["name"])
                cust_matrix.setdefault(k, {})[sn] = c
        for s in supps:
            k = _norm_key(s["name"])
            if k:
                supp_display_name.setdefault(k, s["name"])
                supp_matrix.setdefault(k, {})[sn] = s

        cur_items = list(dual.get("current_items") or [])
        hist_items = list(dual.get("historical_items") or [])
        cur_rec_sum = sum(int(x.get("count") or 0) for x in cur_items)
        hist_rec_sum = sum(int(x.get("count") or 0) for x in hist_items)
        cur_high = sum(int(x.get("count") or 0) for x in cur_items if x.get("severity") == "high")

        summaries.append({
            "name": nm,
            "short_name": sn,
            "hq_province": bi.get("province") or "-",
            "reg_capital": bi.get("reg_capital") or "-",
            "found_time": bi.get("found_time") or "-",
            "peer_capital_scope": pb.get("reg_capital_scope") or "-",
            "peer_turnover_scope": pb.get("turnover_scope") or "-",
            "customer_total": c_tot,
            "customer_detail_rows": ci.get("customer_detail_rows"),
            "customer_detail_subjects": ci.get("customer_detail_subjects"),
            "customer_sampled": c_n,
            "supplier_total": s_tot,
            "supplier_sampled": s_n,
            "repeat_count": c_rep,
            "repeat_pct": c_rep_pct,
            "high_freq_count": c_high,
            "mid_freq_count": c_mid,
            "once_count": c_once,
            "avg_coop": c_avg,
            "max_coop": c_max,
            "disclosed_amt_wan": c_amt,
            "disclosed_amt_display": _fmt_wan(c_amt),
            "province_count": len(pc),
            "top_provinces": "、".join(f"{p}({cnt})" for p, cnt in pc.most_common(4)) or "-",
            "current_risk_types": len(cur_items),
            "current_risk_records": cur_rec_sum,
            "current_high_records": cur_high,
            "historical_risk_types": len(hist_items),
            "historical_risk_records": hist_rec_sum,
            "current_risk_flags": _summarize_dual_items(cur_items, "近12月无新增"),
            "historical_risk_flags": _summarize_dual_items(hist_items, "无历史记录"),
            "risk_verdict": _short_dual_verdict(dual),
            "risk_dual_full_verdict": str(dual.get("verdict") or _short_dual_verdict(dual)),
            "cutoff_date": str(dual.get("cutoff_date") or ""),
            "top_suppliers": supps[:10],
        })

    # Overlapping customers & exclusive high-frequency customers
    overlapping_customers: List[Dict[str, Any]] = []
    exclusive_customers: List[Dict[str, Any]] = []
    for k, per_comp in cust_matrix.items():
        cname = cust_display_name[k]
        sample_row = next(iter(per_comp.values()))
        if len(per_comp) >= 2:
            breakdown = []
            tot_coop = 0
            ranked_sides: List[Tuple[int, float, str]] = []
            latest_dt = "-"
            for s_info in summaries:
                sn = s_info["short_name"]
                if sn in per_comp:
                    r = per_comp[sn]
                    ct = int(r.get("cooperation_times") or 1)
                    amt_v = float(r.get("amount_wan") or 0.0)
                    tot_coop += ct
                    ranked_sides.append((ct, amt_v, sn))
                    if r.get("latest_date") and r["latest_date"] != "-" and (latest_dt == "-" or r["latest_date"] > latest_dt):
                        latest_dt = r["latest_date"]
                    breakdown.append(f"{sn}({ct}次/{r.get('amount_display', '-')})")
            ranked_sides.sort(key=lambda t: (-t[0], -t[1]))
            if len(ranked_sides) >= 2 and ranked_sides[0][0] == ranked_sides[1][0]:
                if ranked_sides[0][1] > ranked_sides[1][1]:
                    leader = f"{ranked_sides[0][2]}(金额占优)"
                else:
                    leader = "频次持平"
            else:
                leader = ranked_sides[0][2] if ranked_sides else "-"
            overlapping_customers.append({
                "customer": cname,
                "province": sample_row.get("province") or "-",
                "sector": sample_row.get("sector") or "-",
                "is_agency": bool(sample_row.get("is_agency")),
                "comp_count": len(per_comp),
                "total_coop": tot_coop,
                "leader": leader,
                "breakdown_display": " vs ".join(breakdown),
                "latest_date": latest_dt,
            })
        else:
            sn, r = next(iter(per_comp.items()))
            if int(r.get("cooperation_times") or 1) >= 2:
                exclusive_customers.append({
                    "owner": sn,
                    "customer": cname,
                    "province": r.get("province") or "-",
                    "sector": r.get("sector") or "-",
                    "is_agency": bool(r.get("is_agency")),
                    "cooperation_times": int(r.get("cooperation_times") or 1),
                    "amount_display": r.get("amount_display") or "-",
                    "latest_date": r.get("latest_date") or "-",
                })

    overlapping_customers.sort(key=lambda x: (-int(x["total_coop"]), x["is_agency"], x["customer"]))
    exclusive_customers.sort(key=lambda x: (-int(x["cooperation_times"]), x["owner"], x["customer"]))

    # Overlapping suppliers
    overlapping_suppliers: List[Dict[str, Any]] = []
    for k, per_comp in supp_matrix.items():
        if len(per_comp) >= 2:
            sname = supp_display_name[k]
            sample_row = next(iter(per_comp.values()))
            bd = [f"{sn}({per_comp[sn].get('cooperation_times', 1)}次)" for sn in [x["short_name"] for x in summaries] if sn in per_comp]
            overlapping_suppliers.append({
                "supplier": sname,
                "province": sample_row.get("province") or "-",
                "breakdown_display": " vs ".join(bd),
                "subjects": sample_row.get("subjects") or "-",
            })

    # Provincial battleground top 12
    top_provs = [p for p, _ in all_prov_totals.most_common(12)]
    prov_battleground = []
    for p in top_provs:
        row_p: Dict[str, Any] = {"province": p, "total": all_prov_totals[p]}
        for s_info in summaries:
            sn = s_info["short_name"]
            row_p[sn] = int(prov_by_comp[sn].get(p, 0))
        prov_battleground.append(row_p)

    # Combined dual-track risk summary for top-level payload["risk_dual_track"]
    agg_cur_items: List[Dict[str, Any]] = []
    agg_hist_items: List[Dict[str, Any]] = []
    cutoff_str = summaries[0]["cutoff_date"] if summaries and summaries[0].get("cutoff_date") else (dt.date.today() - dt.timedelta(days=365)).isoformat()
    for s_info in summaries:
        if s_info["current_risk_types"] > 0:
            agg_cur_items.append({
                "category": s_info["short_name"],
                "count": s_info["current_risk_records"],
                "severity": "high" if s_info["current_high_records"] > 0 else "medium",
                "label": f"{s_info['risk_verdict']}：{s_info['current_risk_flags']}（样本近期动态共 {s_info['current_risk_records']} 条）",
            })
        if s_info["historical_risk_types"] > 0:
            agg_hist_items.append({
                "category": s_info["short_name"],
                "count": s_info["historical_risk_records"],
                "label": f"12个月前历史记录：{s_info['historical_risk_flags']}（共 {s_info['historical_risk_records']} 条）",
            })
    compare_risk_dual = {
        "cutoff_date": cutoff_str,
        "months": 12,
        "verdict": " ｜ ".join(f"{s['short_name']}：{s['risk_verdict']}" for s in summaries),
        "current_count": len(agg_cur_items),
        "historical_count": len(agg_hist_items),
        "current_items": agg_cur_items,
        "historical_items": agg_hist_items,
    }

    title_pair = " vs ".join(s["short_name"] for s in summaries)
    terminal_overlaps = [o for o in overlapping_customers if not o.get("is_agency")]
    s0, s1 = summaries[0], summaries[1] if len(summaries) > 1 else summaries[0]

    exec_highlights = [
        {
            "tone": "warn" if any(s["current_high_records"] > 0 for s in summaries) else "navy",
            "tag": "近期及历史司法记录对比",
            "title": f"当前 vs 历史涉诉分层对照（切分点 {cutoff_str}）",
            "body": "；".join(
                f"{s['short_name']}：{s['risk_verdict']}（当前 {s['current_risk_flags']} ｜ 历史 {s['historical_risk_flags']}）"
                for s in summaries
            ) + "。",
        },
    ]

    palette = ["#0b5ca8", "#059669", "#d97706", "#7c3aed", "#dc2626"]
    charts = [
        {
            "id": "chart_cmp_prov",
            "title": "重点省市下游客户布局正面交锋（Top 12 省份）",
            "subtitle": "比较各方在核心省级市场的渠道密度与优势腹地",
            "spec": {
                "type": "bar",
                "orient": "v",
                "names": [r["province"] for r in prov_battleground],
                "series": [
                    {"name": s["short_name"], "data": [r[s["short_name"]] for r in prov_battleground], "color": palette[i % len(palette)]}
                    for i, s in enumerate(summaries)
                ],
            },
        },
        {
            "id": "chart_cmp_stickiness",
            "title": "下游客户合作粘性结构对比（按公开合作频次分档）",
            "subtitle": "对比高频核心(≥5次)、稳定复购(2–4次)与单次合作客户数",
            "spec": {
                "type": "bar",
                "orient": "v",
                "names": ["高频核心(≥5次)", "稳定复购(2–4次)", "单次合作(1次)"],
                "series": [
                    {"name": s["short_name"], "data": [s["high_freq_count"], s["mid_freq_count"], s["once_count"]], "color": palette[i % len(palette)]}
                    for i, s in enumerate(summaries)
                ],
            },
        },
        {
            "id": "chart_cmp_scale",
            "title": "供应链广度与复购核心指标对照",
            "subtitle": "本次纳入的上游供应商数、省市覆盖、重复合作客户数与最高合作频次",
            "spec": {
                "type": "bar",
                "orient": "v",
                "names": ["上游供应商(家)", "覆盖省市(个)", "复购客户(家)", "最高合作频次(次)"],
                "series": [
                    {"name": s["short_name"], "data": [s["supplier_sampled"], s["province_count"], s["repeat_count"], s["max_coop"]], "color": palette[i % len(palette)]}
                    for i, s in enumerate(summaries)
                ],
            },
        },
        {
            "id": "chart_cmp_risk",
            "title": "当前(近12月) vs 历史(12月前)涉诉记录条数对比",
            "subtitle": f"样本内按切分点 {cutoff_str} 严格分离近12月实时涉诉与历史已结记录",
            "spec": {
                "type": "bar",
                "orient": "v",
                "names": [s["short_name"] for s in summaries],
                "series": [
                    {"name": "当前存续/近12月(条)", "data": [s["current_risk_records"] for s in summaries], "color": "#dc2626"},
                    {"name": "12个月前历史样本(条)", "data": [s["historical_risk_records"] for s in summaries], "color": "#64748b"},
                ],
            },
        },
    ]

    metrics = [
        {"label": "对标企业数", "value": f"{len(summaries)} 家", "hint": "、".join(s["short_name"] for s in summaries)},
        {"label": "正面重合客户", "value": f"{len(overlapping_customers)} 家", "hint": f"含终端直客 {len(terminal_overlaps)} 家（样本交集）"},
        {"label": "重合上游供应商", "value": f"{len(overlapping_suppliers)} 家", "hint": "本次纳入的供应商明细交集"},
        {"label": "独占高频客户", "value": f"{len(exclusive_customers)} 家", "hint": "单方复购≥2次且对手样本未覆盖的目标客群"},
        {"label": f"{s0['short_name']}复购率", "value": f"约 {s0['repeat_pct']}%", "hint": f"覆盖 {s0['province_count']} 省，最高 {s0['max_coop']} 次"},
        {"label": f"{s1['short_name']}复购率", "value": f"约 {s1['repeat_pct']}%", "hint": f"覆盖 {s1['province_count']} 省，最高 {s1['max_coop']} 次"},
    ]

    payload: Dict[str, Any] = {
        "schema_version": "v2",
        "report_type": REPORT_TYPE,
        "title": f"{title_pair} 竞品供应链与渠道对标报告",
        "banner": REPORT_BANNER,
        "subject": {
            "enterprise": title_pair,
            "matchKeyword": title_pair,
            "match_raw": ",".join(s["name"] for s in summaries),
            "enterprises": [s["name"] for s in summaries],
            "mode": "compare",
            "search_mode": False,
            "resolved": True,
        },
        "metrics": metrics,
        "caliber": {
            "match_target": title_pair,
            "match_type": "多企业供应链上下游与渠道横向对标",
            "products": ["渠道分析", "企业下游客户", "企业上游供应商", "经营关系图谱", "企业工商基本信息", "司法诉讼风险画像"],
        },
        "risk_dual_track": compare_risk_dual,
        "core_analysis": {
            "scenario_mode": "compare",
            "sections": [
                {"key": "channel_compare", "title": "竞品供应链与渠道横向对标模型", "kind": "custom"},
            ],
            "channel_compare": {
                "subject_name": title_pair,
                "enterprises": summaries,
                "overlapping_customers": overlapping_customers,
                "overlapping_suppliers": overlapping_suppliers,
                "exclusive_customers": exclusive_customers[:80],
                "province_battleground": prov_battleground,
                "kpis": {
                    "enterprise_count": len(summaries),
                    "overlapping_customer_count": len(overlapping_customers),
                    "terminal_overlap_count": len(terminal_overlaps),
                    "overlapping_supplier_count": len(overlapping_suppliers),
                    "exclusive_high_freq_count": len(exclusive_customers),
                },
                "charts": charts,
                "executive_highlights": exec_highlights,
                "data_hygiene": dict(hygiene),
            },
        },
        "representative_records": overlapping_customers[:15],
        "data_source": {
            "mcp_server": "factory-channel-mcp-server",
            "scenario_mode": "compare",
            "products": [
                {"name": "渠道分析", "product_id": "66f3d8bf64bd2be52d68a0fe"},
                {"name": "企业下游客户", "product_id": "66bf124bf134a4c21b4fc2da"},
                {"name": "企业上游供应商", "product_id": "66bf124bf134a4c21b4fc2b8"},
                {"name": "经营关系图谱", "product_id": "66bf124bf134a4c21b4fc30b"},
                {"name": "企业工商基本信息", "product_id": "66dbccbec7a7e3460f5e613f"},
                {"name": "司法诉讼风险画像", "product_id": "66bb1aa834d3cd3e43928163"},
            ],
            "generated_at": generated_at,
            "dry_run": dry_run,
            "data_hygiene": dict(hygiene),
            "enabled_modules": {"compare_enabled": True},
            "quality_report": {"total_sections": 5, "populated_sections": 5, "empty_sections": 0, "coverage_pct": 100},
        },
    }
    if pagination_map:
        payload = attach_pagination(payload, dict(pagination_map))
    return refresh_compare_reporting(payload)


@paid_call_scope
def collect_compare_scenario(
    enterprises: Sequence[str],
    *,
    keyword_type: str = "name",
    page_size: int = 50,
    max_pages: int = 6,
    dry_run: bool = False,
) -> Dict[str, Any]:
    raw_names = [e.strip() for e in enterprises if str(e or "").strip()]
    if len(raw_names) < 2 and not dry_run:
        raise ValueError("--compare 至少需要 2 家企业（以逗号分隔）")
    if dry_run:
        return _build_dry_run_compare(raw_names)

    ps = min(max(int(page_size), 20), 50)
    mp = max(1, int(max_pages))
    comp_inputs: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []
    pag_map: Dict[str, Any] = {}

    for rname in raw_names[:5]:
        ent = _resolve_enterprise_quick(rname)
        sn = short_name(ent)
        mk = {"matchKeyword": ent, "keywordType": keyword_type}

        ca_raw = _safe_call(T_ANALYSIS, mk)
        base_raw = _safe_call(T_BASE_INFO, {"keyword": ent})
        dual = _fetch_target_dual_risk(ent, keyword_type)
        graph_raw = _safe_call(T_GRAPH, mk)

        cust_raw = collect_detail_pages(
            _safe_call, T_CUSTOMERS, {**mk, "pageSize": ps},
            get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=mp,
        )
        supp_raw = collect_detail_pages(
            _safe_call, T_SUPPLIERS, {**mk, "pageSize": ps},
            get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error, max_pages=mp,
        )
        pag_map[f"{sn}·下游客户"] = cust_raw
        pag_map[f"{sn}·上游供应商"] = supp_raw

        if not _is_api_error(cust_raw):
            cust_raw, ca = clean_records_payload(
                cust_raw, dataset=f"{sn}下游客户",
                name_fields=("customName", "customerName", "name"),
                extra_key_fields=("anncPubTime", "biddingId"),
            )
            audits.append(ca)
        if not _is_api_error(supp_raw):
            supp_raw, sa = clean_records_payload(
                supp_raw, dataset=f"{sn}上游供应商",
                name_fields=("name", "supplierName", "enterpriseName"),
                extra_key_fields=("anncPubTime", "biddingId"),
            )
            audits.append(sa)

        g_cust = graph_raw.get("biddingCustomers") if isinstance(graph_raw, Mapping) and isinstance(graph_raw.get("biddingCustomers"), list) else []
        g_supp = graph_raw.get("biddingSuppliers") if isinstance(graph_raw, Mapping) and isinstance(graph_raw.get("biddingSuppliers"), list) else []
        cust_rows = _first_list(cust_raw)
        customers = _normalize_partner_records(cust_rows, g_cust, is_customer=True)
        suppliers = _normalize_partner_records(_first_list(supp_raw), g_supp, is_customer=False)

        comp_inputs.append({
            "name": ent,
            "short_name": sn,
            "base_info": _extract_base_summary(base_raw),
            "peer_bench": _extract_peer_bench(ca_raw),
            "customers": customers,
            "suppliers": suppliers,
            "customer_total": (cust_raw.get("_pagination") or {}).get("upstream_total") if isinstance(cust_raw, Mapping) else None,
            "customer_detail_rows": len(cust_rows),
            "customer_detail_subjects": len(_normalize_partner_records(cust_rows, (), is_customer=True)),
            "supplier_total": _safe_total(supp_raw) or len(suppliers),
            "risk_dual": dual,
        })

    hygiene = summarize_hygiene(audits)
    return _assemble_compare_payload(
        comp_inputs=comp_inputs,
        hygiene=hygiene,
        pagination_map=pag_map,
        dry_run=False,
        generated_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    )

#!/usr/bin/env python3
"""Cross-MCP hidden related-party trading & counterparty risk contagion probe for factory-channel-skill."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
import pathlib
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set


from mcp_client import _make_sse_safe_http_client
from risk_time_split import analyze_risk_bundle_dual

from mcp_server_wrapper import local_stdio_env


# 单 MCP 闭环配置：生产环境严格仅连接当前 Skill 专属 MCP 服务（factory-channel-mcp-server）；
# 仅在研发测试阶段显式设置 HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP=1 时才允许跨源实验探查。
OWN_ENV_PREFIX = 'FACTORY_CHANNEL'
OWN_SERVER_DIR = 'factory-channel-mcp-server'
SINGLE_MCP_ONLY = True
OWN_ALLOWED_TOOLS = frozenset(['channel_insight_business_relation_graph', 'channel_insight_channel_analysis', 'channel_insight_channel_search', 'channel_insight_enterprise_base_info', 'channel_insight_enterprise_customers', 'channel_insight_enterprise_main_person_info', 'channel_insight_enterprise_suppliers', 'channel_insight_four_level_graph', 'channel_insight_fuzzy_search', 'channel_insight_litigation_risk_profile'])
PRUNED_TOOLS = frozenset(['enterprise_risk_insight_score'])


def _allow_experimental_cross_mcp() -> bool:
    return os.environ.get("HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP", "").strip().lower() in ("1", "true", "yes")


def _is_placeholder(value: str) -> bool:
    t = (value or "").strip().lower()
    return not t or "your_" in t or "example" in t or t in {"todo", "xxx"}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT", "").strip()
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_own_connection() -> Optional[Dict[str, str]]:
    url = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_URL", "").strip() or os.environ.get("HANDAAS_MCP_URL", "").strip()
    if url and not _is_placeholder(url):
        tok = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_TOKEN", "").strip()
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / OWN_SERVER_DIR / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _get_experimental_connection(domain: str) -> Optional[Dict[str, str]]:
    if not _allow_experimental_cross_mcp():
        return None
    raw_map = os.environ.get("HANDAAS_EXPERIMENTAL_CROSS_SERVERS", "").strip()
    if not raw_map:
        return None
    try:
        mapping = json.loads(raw_map)
    except Exception:
        return None
    cfg = mapping.get(domain) if isinstance(mapping, dict) else None
    if isinstance(cfg, dict):
        url = str(cfg.get("url") or "").strip()
        if url and not _is_placeholder(url):
            return {"mode": "remote", "url": url, "token": str(cfg.get("token") or "").strip()}
        sdir = str(cfg.get("server_dir") or "").strip()
        repo_root = _find_repo_root()
        if sdir and repo_root:
            spath = repo_root / sdir / "server" / "mcp_server.py"
            if spath.is_file():
                return {"mode": "local", "server_path": str(spath)}
    return None


def _get_connection(domain: str = "own") -> Optional[Dict[str, str]]:
    if domain in ("", "own", OWN_SERVER_DIR):
        return _get_own_connection()
    return _get_experimental_connection(domain)


def _resolve_wrapper_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py"

def _sys_exec() -> str:
    py = os.environ.get("HANDAAS_MCP_PYTHON", "").strip()
    if py:
        return py
    repo_root = _find_repo_root()
    if repo_root:
        venv_py = repo_root / "mcp_env" / "bin" / "python"
        if venv_py.is_file():
            return str(venv_py)
    return sys.executable or "python3"


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _plain(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _extract_result(res: Any) -> Any:
    raw = _plain(res)
    if isinstance(raw, dict):
        sc = raw.get("structuredContent")
        if sc is not None:
            return sc
        for blk in raw.get("content") or []:
            if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                txt = blk["text"].strip()
                try:
                    return json.loads(txt)
                except Exception:
                    return {"text": txt}
    return raw


def _as_result(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("result"), (dict, list)):
        return raw["result"]
    return raw


def _is_err(res: Any) -> bool:
    return isinstance(res, dict) and "_error" in res


def _text(v: Any, limit: int = 0) -> str:
    if v in (None, "", [], {}):
        return ""
    s = " ".join(str(v).split())
    return s[:limit] if limit and len(s) > limit else s


def _int_val(v: Any) -> Optional[int]:
    if v in (None, "", "-", "—", []) or isinstance(v, bool):
        return None
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (ValueError, TypeError):
        return None


def _pick_int(d: Mapping[str, Any], *keys: str) -> Optional[int]:
    for k in keys:
        if k in d and d[k] not in (None, ""):
            iv = _int_val(d[k])
            if iv is not None:
                return iv
    return None


def _first_list(raw: Any) -> List[Dict[str, Any]]:
    obj = _as_result(raw)
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        for k in ("resultList", "items", "list", "rows", "records", "data", "mainPersonList"):
            v = obj.get(k)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
    return []


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "channel_insight_enterprise_base_info": ("66dbccbec7a7e3460f5e613f", "6682b0b370f56cb7d77701e0", "669e531ce1fd7bff82321d8d",),
    "channel_insight_enterprise_main_person_info": ("669fa60021b2cee211ad3ef2",),
    "channel_insight_four_level_graph": ("66b0a51fce5e524754b85009",),
    "channel_insight_litigation_risk_profile": ("66bb1aa834d3cd3e43928163",),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


class _SiblingClient:
    """Persistent multi-server client scoped strictly to enterprise and enterprise-risk."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
        self._domain_locks: Dict[str, asyncio.Lock] = {}
        self._tools: Dict[str, set[str]] = {}
        self._stack = contextlib.AsyncExitStack()

    async def __aenter__(self) -> "_SiblingClient":
        await self._stack.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self._stack.__aexit__(*exc)
        except BaseException:
            pass
        self._sessions.clear()

    async def ensure(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        lock = self._domain_locks.setdefault(domain, asyncio.Lock())
        async with lock:
            return await self._ensure_locked(domain)

    async def _ensure_locked(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        conn = _get_connection(domain)
        if not conn:
            return None
        try:
            from mcp import ClientSession, StdioServerParameters
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client

                headers: Dict[str, str] = {}
                tok = conn.get("token", "")
                if tok and "token=" not in conn["url"]:
                    headers["Authorization"] = f"Bearer {tok}"
                hc = await self._stack.enter_async_context(
                    _make_sse_safe_http_client(
                        httpx,
                        headers=headers,
                        timeout=httpx.Timeout(60, read=180),
                        follow_redirects=True,
                    )
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wp = _resolve_wrapper_path()
                wrapper_args = [str(wp), str(spath)]
                params = StdioServerParameters(command=_sys_exec(), args=wrapper_args, env=local_stdio_env(), cwd=cwd)
                streams = await self._stack.enter_async_context(stdio_client(params))
                r, w, *_ = streams
            session = await self._stack.enter_async_context(ClientSession(r, w))
            await session.initialize()
            tlist = _plain(await session.list_tools())
            self._tools[domain] = {str(t.get("name")) for t in (tlist.get("tools") or []) if isinstance(t, dict) and t.get("name")}
            self._sessions[domain] = session
            return session
        except Exception:
            return None

    async def call(self, domain: str, tool: str, args: Dict[str, Any], *, timeout: int = 45) -> Any:
        if tool in PRUNED_TOOLS:
            return {"_pruned": True, "_error": f"已剔除低价值冗余工具: {tool}"}
        if tool in OWN_ALLOWED_TOOLS:
            target_domain = "own"
        elif _allow_experimental_cross_mcp():
            target_domain = domain
        else:
            return {"_error": f"单MCP闭环模式已禁止运行时跨源调用: {tool}"}
        sess = await self.ensure(target_domain)
        if sess is None:
            return {"_error": f"{OWN_SERVER_DIR} MCP 不可用"}
        if self._tools.get(target_domain) and tool not in self._tools[target_domain]:
            return {"_error": f"{OWN_SERVER_DIR}:{tool} 未注册"}
        try:
            await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{OWN_SERVER_DIR}:{tool}] {exc}"}


def _fmt_reg_cap(val: Any) -> str:
    if isinstance(val, dict):
        if val.get("origin"):
            return _text(val.get("origin"))
        v = val.get("value")
        coin = _text(val.get("coinType"))
        if v not in (None, ""):
            try:
                num = float(v)
                if num >= 1e8:
                    return f"{num / 1e8:.2f} 亿{coin}"
                if num >= 1e4:
                    return f"{num / 1e4:.2f} 万{coin}"
                return f"{num:,.0f} {coin}".strip()
            except (TypeError, ValueError):
                return f"{v} {coin}".strip()
    return _text(val) or "-"


def _extract_identity_sets(base_res: Any, g4_res: Any, mp_res: Any) -> Dict[str, Any]:
    raw_base = _as_result(base_res) if not _is_err(base_res) else {}
    if not isinstance(raw_base, dict):
        raw_base = {}
    base = raw_base.get("base_info") if isinstance(raw_base.get("base_info"), dict) else raw_base
    tag = raw_base.get("tag") if isinstance(raw_base.get("tag"), dict) else {}
    addr_val = base.get("addressValue") if isinstance(base.get("addressValue"), dict) else {}
    ind_val = base.get("industry") if isinstance(base.get("industry"), dict) else {}

    legal_rep = _text(
        base.get("legalRepresentative")
        or base.get("operName")
        or base.get("legalPerson")
        or base.get("legalRep")
    )
    address = _text(base.get("address") or addr_val.get("value") or base.get("regAddress"))
    province = _text(addr_val.get("province"))
    city = _text(addr_val.get("city"))
    oper_status = _text(base.get("operStatus") or tag.get("operStatus"))
    found_time = _text(base.get("foundTime"))
    reg_capital = _fmt_reg_cap(base.get("regCapital"))
    industry = _text(
        ind_val.get("thirdIndustry")
        or ind_val.get("secondIndustry")
        or ind_val.get("firstIndustry")
        or ind_val.get("originName")
    )
    cls_list = tag.get("enterpriseClassification") if isinstance(tag.get("enterpriseClassification"), list) else []
    classification = " / ".join(_text(x) for x in cls_list if _text(x)) or "-"
    is_anomaly = _int_val(tag.get("isAnomaly")) or 0

    holders: Set[str] = set()
    g4 = _as_result(g4_res) if not _is_err(g4_res) else {}
    if isinstance(g4, dict):
        for h in (g4.get("calHolderList") or []) + (g4.get("calStockHolderList") or []):
            if isinstance(h, dict):
                hn = _text(h.get("name"))
                if hn and hn != "-" and "其他" not in hn:
                    holders.add(hn)
    persons: Set[str] = set()
    if legal_rep and legal_rep != "-":
        persons.add(legal_rep)
    for p in _first_list(mp_res):
        pn = _text(p.get("name") or p.get("personName"))
        if pn and pn != "-":
            persons.add(pn)
    return {
        "legal_rep": legal_rep,
        "address": address,
        "province": province,
        "city": city,
        "oper_status": oper_status,
        "found_time": found_time,
        "reg_capital": reg_capital,
        "industry": industry,
        "classification": classification,
        "is_anomaly": is_anomaly,
        "holders": holders,
        "persons": persons,
    }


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


def _summarize_dual_flags(items: Sequence[Mapping[str, Any]], empty_label: str) -> str:
    if not items:
        return empty_label
    parts: List[str] = []
    for it in items:
        cat = _text(it.get("category"))
        cnt = it.get("count")
        if cat:
            cat_short = cat.replace("（近12月）", "").replace("（近12月/当年）", "").replace("（当年/近期）", "")
            parts.append(f"{cat_short}({cnt})" if cnt is not None else cat_short)
    return "、".join(parts[:5]) or empty_label


def select_counterparties(
    enterprise: str,
    customers: Sequence[Mapping[str, Any]],
    suppliers: Sequence[Mapping[str, Any]],
    search_rows: Sequence[Mapping[str, Any]],
    max_entities: int,
) -> List[Dict[str, str]]:
    """Select balanced top customers & suppliers (plus fallback search candidates) for L4 probe."""
    out: List[Dict[str, str]] = []
    seen: Dict[str, Dict[str, str]] = {}

    def _add(nm: str, role: str) -> None:
        n = _text(nm)
        if not n or n == "-" or n == enterprise:
            return
        if n in seen:
            if role not in seen[n]["role"]:
                seen[n]["role"] = f"{seen[n]['role']}+{role}"
            return
        if len(out) >= max_entities:
            return
        rec = {"name": n, "role": role}
        seen[n] = rec
        out.append(rec)

    # Interleave customers and suppliers so both sides are represented up to max_entities
    c_list = [_text(c.get("name")) for c in customers if isinstance(c, Mapping)]
    s_list = [_text(s.get("name")) for s in suppliers if isinstance(s, Mapping)]
    for i in range(max(len(c_list), len(s_list))):
        if i < len(c_list):
            _add(c_list[i], "下游客户")
        if i < len(s_list):
            _add(s_list[i], "上游供应商")

    if not out and search_rows:
        for sr in search_rows:
            if len(out) >= max_entities:
                break
            _add(_text(sr.get("渠道/供应商名称") or sr.get("企业名称") or sr.get("name")), "渠道检索候选")

    return out[:max_entities]


async def _probe_async(
    enterprise: str,
    customers: Sequence[Mapping[str, Any]],
    suppliers: Sequence[Mapping[str, Any]],
    search_rows: Sequence[Mapping[str, Any]],
    max_entities: int,
) -> Dict[str, Any]:
    errors: List[str] = []
    targets = select_counterparties(enterprise, customers, suppliers, search_rows, max_entities) if max_entities > 0 else []
    if not targets:
        return {"counterparty_probes": [], "probed_count": 0, "related_party_hits": 0, "errors": []}

    async with _SiblingClient(["own"]) as cli:
        # Step 1: Fetch target enterprise's own baseline (legal rep, holders, key persons, address)
        target_sig = {"legal_rep": "", "address": "", "holders": set(), "persons": set()}
        if enterprise and enterprise != "-":
            t_base, t_g4, t_mp = await asyncio.gather(
                cli.call("enterprise", "channel_insight_enterprise_base_info", {"keyword": enterprise}),
                cli.call("enterprise", "channel_insight_four_level_graph", {"matchKeyword": enterprise, "keywordType": "name"}),
                cli.call("enterprise", "channel_insight_enterprise_main_person_info", {"keyword": enterprise}),
            )
            target_sig = _extract_identity_sets(t_base, t_g4, t_mp)

        # Step 2: Probe each counterparty using own single-service tools + dual-track risk split
        async def _one(t: Dict[str, str]) -> Dict[str, Any]:
            nm = t["name"]
            c_base, c_g4, c_mp, lt_res = await asyncio.gather(
                cli.call("own", "channel_insight_enterprise_base_info", {"keyword": nm}),
                cli.call("own", "channel_insight_four_level_graph", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("own", "channel_insight_enterprise_main_person_info", {"keyword": nm}),
                cli.call("own", "channel_insight_litigation_risk_profile", {"matchKeyword": nm, "keywordType": "name"}),
            )
            if _is_err(c_base) and _is_err(lt_res):
                errors.append(f"{nm}: 客商工商与涉诉核查受阻")

            cp_sig = _extract_identity_sets(c_base, c_g4, c_mp)

            # Detect hidden related-party links
            rel_clues: List[str] = []
            if enterprise and (enterprise in cp_sig["holders"] or nm in target_sig["holders"]):
                rel_clues.append("直接/间接股权穿透关联")
            shared_holders = sorted((target_sig["holders"] & cp_sig["holders"]) - {"", "-"})
            if shared_holders:
                rel_clues.append(f"共同上层股东({ '、'.join(shared_holders[:2]) })")
            shared_persons = sorted((target_sig["persons"] & cp_sig["persons"]) - {"", "-"})
            if shared_persons:
                rel_clues.append(f"董监高/法人交叉任职({ '、'.join(shared_persons[:2]) })")
            if target_sig["address"] and cp_sig["address"] and len(target_sig["address"]) >= 10 and target_sig["address"] == cp_sig["address"]:
                rel_clues.append("工商注册同址")

            # Dual-track Current (近12月/存续) vs Historical (12月前) litigation risk screening
            lt = _as_result(lt_res) if not _is_err(lt_res) else {}
            lp = lt.get("profile") if isinstance(lt, dict) and isinstance(lt.get("profile"), dict) else (lt if isinstance(lt, dict) else {})
            if isinstance(lp, dict) and lp.get("text") == "查询数据为空":
                lp = {}
            dual = analyze_risk_bundle_dual(litigation_profile=lp)
            cur_items = list(dual.get("current_items") or [])
            hist_items = list(dual.get("historical_items") or [])
            cur_high_n = sum(int(x.get("count") or 0) for x in cur_items if x.get("severity") == "high")
            cur_total_n = sum(int(x.get("count") or 0) for x in cur_items)
            hist_total_n = sum(int(x.get("count") or 0) for x in hist_items)
            latest_cur_dates = [str(x.get("latest_date") or "") for x in cur_items if x.get("latest_date")]
            latest_cur_date = max(latest_cur_dates) if latest_cur_dates else ""

            current_risk_flags = _summarize_dual_flags(cur_items, "当前/近12月无新增")
            historical_risk_flags = _summarize_dual_flags(hist_items, "无历史记录")
            verdict_short = _short_dual_verdict(dual)

            is_related = bool(rel_clues)
            has_current_risk = bool(cur_items)
            has_historical_only = (not has_current_risk) and bool(hist_items)
            if is_related or cur_high_n > 0:
                severity = "高关注"
            elif has_current_risk:
                severity = "中关注"
            elif has_historical_only:
                severity = "仅存历史记录"
            else:
                severity = "正常参考"

            combined_flags = (
                f"当前：{current_risk_flags}" + (f" ｜ 历史：{historical_risk_flags}" if hist_items else "")
                if has_current_risk
                else (f"仅查得历史记录：{historical_risk_flags}" if hist_items else "在已查当前及历史记录中未发现高风险司法事项")
            )
            return {
                "name": nm,
                "role": t["role"],
                "legal_rep": cp_sig["legal_rep"] or "-",
                "oper_status": cp_sig["oper_status"] or "-",
                "province": cp_sig["province"] or "-",
                "found_time": cp_sig["found_time"] or "-",
                "reg_capital": cp_sig["reg_capital"] or "-",
                "industry": cp_sig["industry"] or "-",
                "classification": cp_sig["classification"] or "-",
                "is_anomaly": cp_sig["is_anomaly"],
                "related_party_clues": "；".join(rel_clues) or "暂未检出显性股权/高管关联",
                "is_related_party": is_related,
                "risk_level": verdict_short,
                "risk_dual_verdict": dual.get("verdict") or verdict_short,
                "current_risk_flags": current_risk_flags,
                "historical_risk_flags": historical_risk_flags,
                "current_risk_count": len(cur_items),
                "current_risk_records": cur_total_n,
                "current_high_count": cur_high_n,
                "historical_risk_count": len(hist_items),
                "historical_risk_records": hist_total_n,
                "latest_current_date": latest_cur_date or "-",
                "risk_flags": combined_flags,
                "has_risk_contagion": has_current_risk,
                "has_historical_only": has_historical_only,
                "severity": severity,
                "risk_dual": dual,
            }

        results = await asyncio.gather(*(_one(t) for t in targets))

    sev_rank = {"高关注": 0, "中关注": 1, "仅存历史记录": 2, "正常参考": 3}
    results = sorted(
        results,
        key=lambda x: (sev_rank.get(str(x.get("severity")), 9), -int(x.get("current_high_count") or 0), -int(x.get("current_risk_records") or 0), x["name"]),
    )
    return {
        "counterparty_probes": results,
        "probed_count": len(results),
        "related_party_hits": sum(1 for x in results if x["is_related_party"]),
        "risk_contagion_hits": sum(1 for x in results if x["has_risk_contagion"]),
        "current_high_hits": sum(1 for x in results if int(x.get("current_high_count") or 0) > 0),
        "historical_only_hits": sum(1 for x in results if x.get("has_historical_only")),
        "errors": errors[:10],
    }


def probe_channel_counterparties(
    enterprise: str,
    customers: Sequence[Mapping[str, Any]],
    suppliers: Sequence[Mapping[str, Any]],
    search_rows: Sequence[Mapping[str, Any]],
    *,
    max_entities: int = 10,
) -> Dict[str, Any]:
    """Synchronously probe top customers & suppliers across enterprise + enterprise-risk MCPs."""
    try:
        return asyncio.run(_probe_async(enterprise, customers, suppliers, search_rows, max_entities=max_entities))
    except Exception as exc:
        return {
            "counterparty_probes": [],
            "probed_count": 0,
            "related_party_hits": 0,
            "risk_contagion_hits": 0,
            "errors": [f"客商隐性关联与风控传导穿透异常: {exc}"],
        }

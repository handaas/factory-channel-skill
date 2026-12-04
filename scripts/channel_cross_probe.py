#!/usr/bin/env python3
"""Cross-MCP hidden related-party trading & counterparty risk contagion probe for factory-channel-skill."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import pathlib
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set


_SERVER_MAP = {
    "enterprise": ("ENTERPRISE", "enterprise-mcp-server"),
    "enterprise-risk": ("ENTERPRISE_RISK", "enterprise-risk-mcp-server"),
}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT")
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


def _get_connection(domain: str) -> Optional[Dict[str, str]]:
    prefix, server_dir = _SERVER_MAP[domain]
    url = os.environ.get(f"{prefix}_MCP_URL", "").strip()
    tok = os.environ.get(f"{prefix}_MCP_TOKEN", "").strip()
    if url:
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / server_dir / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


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


class _SiblingClient:
    """Persistent multi-server client scoped strictly to enterprise and enterprise-risk."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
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
                    httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(60, read=120), follow_redirects=True)
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wrapper = str(pathlib.Path(__file__).resolve().parents[2] / "assets" / "mcp_server_wrapper.py")
                params = StdioServerParameters(command=_sys_exec(), args=[wrapper, str(spath)], env=None, cwd=cwd)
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
        sess = await self.ensure(domain)
        if sess is None:
            return {"_error": f"{domain} MCP 不可用"}
        if self._tools.get(domain) and tool not in self._tools[domain]:
            return {"_error": f"{domain}:{tool} 未注册"}
        try:
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{domain}:{tool}] {exc}"}


def _extract_identity_sets(base_res: Any, g4_res: Any, mp_res: Any) -> Dict[str, Any]:
    base = _as_result(base_res) if not _is_err(base_res) else {}
    if not isinstance(base, dict):
        base = {}
    legal_rep = _text(base.get("operName") or base.get("legalPerson") or base.get("legalRep"))
    address = _text(base.get("address") or base.get("regAddress"))
    holders: Set[str] = set()
    g4 = _as_result(g4_res) if not _is_err(g4_res) else {}
    if isinstance(g4, dict):
        for h in (g4.get("calHolderList") or []):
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
    return {"legal_rep": legal_rep, "address": address, "holders": holders, "persons": persons}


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

    async with _SiblingClient(["enterprise", "enterprise-risk"]) as cli:
        # Step 1: Fetch target enterprise's own baseline (legal rep, holders, key persons, address)
        target_sig = {"legal_rep": "", "address": "", "holders": set(), "persons": set()}
        if enterprise and enterprise != "-":
            t_base, t_g4, t_mp = await asyncio.gather(
                cli.call("enterprise", "enterprise_get_enterprise_base_info", {"keyword": enterprise}),
                cli.call("enterprise", "enterprise_get_four_level_graph", {"matchKeyword": enterprise, "keywordType": "name"}),
                cli.call("enterprise", "enterprise_get_enterprise_main_person_info", {"keyword": enterprise}),
            )
            target_sig = _extract_identity_sets(t_base, t_g4, t_mp)

        # Step 2: Probe each counterparty across enterprise + enterprise-risk
        async def _one(t: Dict[str, str]) -> Dict[str, Any]:
            nm = t["name"]
            c_base, c_g4, c_mp, sc_res, lt_res = await asyncio.gather(
                cli.call("enterprise", "enterprise_get_enterprise_base_info", {"keyword": nm}),
                cli.call("enterprise", "enterprise_get_four_level_graph", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("enterprise", "enterprise_get_enterprise_main_person_info", {"keyword": nm}),
                cli.call("enterprise-risk", "enterprise_risk_insight_score", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("enterprise-risk", "risk_insight_litigation_risk_profile", {"matchKeyword": nm, "keywordType": "name"}),
            )
            if _is_err(c_base) and _is_err(sc_res):
                errors.append(f"{nm}: 跨MCP穿透失败")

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

            # Risk contagion signals
            sc = _as_result(sc_res) if not _is_err(sc_res) else {}
            lt = _as_result(lt_res) if not _is_err(lt_res) else {}
            lp = lt.get("profile") if isinstance(lt, dict) and isinstance(lt.get("profile"), dict) else (lt if isinstance(lt, dict) else {})
            ex_cnt = _pick_int(lp, "enforcementTotal", "executedCount", "bzxrCount") or 0
            sx_cnt = _pick_int(lp, "edTotal", "dishonestCount", "sxCount") or 0
            xg_cnt = _pick_int(lp, "limitedTotal", "limitHighCount", "xgCount") or 0
            kt_cnt = _pick_int(lp, "caKaitingTotal", "courtCount", "ktggCount") or 0
            score_v = sc.get("score") if isinstance(sc, dict) else None
            risk_level = _text(sc.get("riskLevel") or sc.get("grade")) or "-" if isinstance(sc, dict) else "-"

            risk_flags: List[str] = []
            if sx_cnt > 0:
                risk_flags.append(f"失信({sx_cnt})")
            if xg_cnt > 0:
                risk_flags.append(f"限高({xg_cnt})")
            if ex_cnt > 0:
                risk_flags.append(f"被执行({ex_cnt})")
            if kt_cnt > 0:
                risk_flags.append(f"开庭({kt_cnt})")

            is_related = bool(rel_clues)
            has_risk = bool(sx_cnt > 0 or xg_cnt > 0 or ex_cnt > 0)
            severity = "高关注" if (is_related or sx_cnt > 0 or xg_cnt > 0) else ("中关注" if ex_cnt > 0 else "正常参考")
            return {
                "name": nm,
                "role": t["role"],
                "legal_rep": cp_sig["legal_rep"] or "-",
                "related_party_clues": "；".join(rel_clues) or "暂未检出显性股权/高管关联",
                "is_related_party": is_related,
                "risk_score": str(score_v) if score_v is not None else "-",
                "risk_level": risk_level,
                "risk_flags": "、".join(risk_flags) or "暂无司法红线命中",
                "has_risk_contagion": has_risk,
                "severity": severity,
            }

        results = await asyncio.gather(*(_one(t) for t in targets))

    results = sorted(
        results,
        key=lambda x: (0 if x["is_related_party"] else (1 if x["has_risk_contagion"] else 2), x["name"]),
    )
    return {
        "counterparty_probes": results,
        "probed_count": len(results),
        "related_party_hits": sum(1 for x in results if x["is_related_party"]),
        "risk_contagion_hits": sum(1 for x in results if x["has_risk_contagion"]),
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

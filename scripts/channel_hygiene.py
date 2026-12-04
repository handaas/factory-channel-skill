#!/usr/bin/env python3
"""First-step MCP data hygiene (dedup, normalization, anomaly flags) for factory-channel-skill."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple

_SENTINELS = {"", "-", "—", "--", "null", "none", "n/a", "暂无", "无", "未知"}


def norm_key(val: Any) -> str:
    if val in (None, ""):
        return ""
    s = str(val).strip().replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return "" if s.casefold() in _SENTINELS else s.casefold()


def _normalize_date(val: Any) -> Tuple[str, str | None]:
    if val in (None, "", "-"):
        return "", None
    now_year = dt.datetime.now().year
    s = str(val).strip()
    if s.casefold() in _SENTINELS:
        return "", None
    if re.fullmatch(r"-?\d{10,13}", s):
        try:
            iv = int(s)
            ts = iv / 1000.0 if abs(iv) >= 10**11 else float(iv)
            d = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date()
            if d.year < 1949 or d.year > now_year + 5:
                return d.isoformat(), f"时间戳年份越界({val}->{d.isoformat()})"
            return d.isoformat(), None
        except (ValueError, OSError, OverflowError):
            return s, f"时间戳异常({val})"
    m = re.search(r"(\d{4})[-/.年](\d{1,2})(?:[-/.月](\d{1,2}))?", s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        da = int(m.group(3)) if m.group(3) else 1
        if y < 1949 or y > now_year + 5:
            return s, f"日期年份异常({s})"
        if 1 <= mo <= 12 and 1 <= da <= 31:
            return f"{y:04d}-{mo:02d}-{da:02d}" if m.group(3) else f"{y:04d}-{mo:02d}", None
    return s, None


def clean_records_payload(
    payload: Any,
    *,
    dataset: str,
    name_fields: Sequence[str],
    extra_key_fields: Sequence[str] = (),
    date_fields: Sequence[str] = ("tradeDate", "foundTime", "publishDate", "date"),
    amount_fields: Sequence[str] = ("tradeAmount", "amount", "regCapital"),
    ratio_fields: Sequence[str] = ("ratio", "percent", "tradeRatio"),
) -> Tuple[Any, Dict[str, Any]]:
    """Deduplicate list-carrying channel MCP payloads while preserving original envelope & ratio precision."""
    if not isinstance(payload, (Mapping, list)):
        return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}

    list_key: str | None = None
    container = payload
    nested_result = False
    if isinstance(payload, list):
        rows = payload
    else:
        if isinstance(payload.get("result"), Mapping):
            container = payload["result"]
            nested_result = True
        elif isinstance(payload.get("result"), list):
            rows = payload["result"]
            list_key = "result"
        if list_key is None:
            rows = []
            for k in ("resultList", "items", "list", "records", "rows", "data"):
                if isinstance(container.get(k), list):
                    list_key = k
                    rows = container[k]
                    break
            if list_key is None:
                return payload, {"dataset": dataset, "raw_count": 0, "dedup_removed": 0, "clean_count": 0, "anomaly_count": 0, "anomalies": []}

    raw_count = 0
    dedup_removed = 0
    seen: set[Tuple[str, ...]] = set()
    cleaned: List[Any] = []
    anomalies: List[Dict[str, str]] = []

    for row in rows:
        if not isinstance(row, Mapping):
            continue
        raw_count += 1
        primary_name = ""
        for nf in name_fields:
            v = norm_key(row.get(nf))
            if v:
                primary_name = v
                break
        # Filter phone-number / pure-digit OCR noise in partner names (e.g. "86-755-89937043")
        if primary_name and re.fullmatch(r"[\d\-\+\(\)\s\.]{6,}", primary_name):
            dedup_removed += 1
            anomalies.append({"dataset": dataset, "item": primary_name[:30], "issue": "客商名称疑似电话/纯数字噪声，已清洗剔除"})
            continue
        sig = (primary_name, *(norm_key(row.get(k)) for k in extra_key_fields))
        if any(sig):
            if sig in seen:
                dedup_removed += 1
                continue
            seen.add(sig)

        item_label = next((str(row.get(k))[:36] for k in name_fields if row.get(k) not in (None, "")), "-")
        out_row = dict(row)

        for dk in date_fields:
            if dk in out_row and out_row[dk] not in (None, "", "-"):
                nd, err = _normalize_date(out_row[dk])
                if nd:
                    out_row[dk] = nd
                if err:
                    anomalies.append({"dataset": dataset, "item": item_label, "issue": err})

        for ak in amount_fields:
            av = out_row.get(ak)
            if av not in (None, "", "-") and not isinstance(av, bool):
                s = str(av).strip()
                if s.casefold() in _SENTINELS:
                    out_row[ak] = None
                    continue
                m = re.search(r"-?\d+(?:\.\d+)?", s.replace(",", ""))
                if m and float(m.group(0)) < 0:
                    anomalies.append({"dataset": dataset, "item": item_label, "issue": f"金额为负({ak}={av})"})

        # Check ratio bounds without mutating upstream exact precision
        for rk in ratio_fields:
            rv = out_row.get(rk)
            if rv not in (None, "", "-") and not isinstance(rv, bool):
                m = re.search(r"-?\d+(?:\.\d+)?", str(rv))
                if m:
                    num = float(m.group(0))
                    if num < 0 or (num > 100 and "%" in str(rv)):
                        anomalies.append({"dataset": dataset, "item": item_label, "issue": f"比例越界({rk}={rv})"})

        cleaned.append(out_row)

    audit = {
        "dataset": dataset,
        "raw_count": raw_count,
        "dedup_removed": dedup_removed,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:8],
    }
    if isinstance(payload, list):
        return cleaned, audit
    if nested_result:
        out_top = dict(payload)
        out_res = dict(container)
        out_res[list_key] = cleaned
        out_top["result"] = out_res
        return out_top, audit
    out = dict(payload)
    out[list_key] = cleaned
    return out, audit


def summarize_hygiene(audits: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    raw_total = sum(int(a.get("raw_count") or 0) for a in audits)
    dedup_total = sum(int(a.get("dedup_removed") or 0) for a in audits)
    clean_total = sum(int(a.get("clean_count") or 0) for a in audits)
    anoms: List[Dict[str, str]] = []
    for a in audits:
        anoms.extend(a.get("anomalies") or [])
    parts = [f"核查渠道/客商原始明细 {raw_total} 条，清洗后有效 {clean_total} 条"]
    if dedup_total:
        parts.append(f"去重剔除 {dedup_total} 条")
    if anoms:
        parts.append(f"标注日期/金额/比例异常 {len(anoms)} 处")
    return {
        "raw_records": raw_total,
        "dedup_removed": dedup_total,
        "clean_records": clean_total,
        "anomaly_count": len(anoms),
        "anomalies": anoms[:10],
        "datasets": [dict(a) for a in audits],
        "summary_text": "；".join(parts) + "。",
    }

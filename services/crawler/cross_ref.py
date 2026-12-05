import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Set

STOPWORDS: Set[str] = {
    "cyber", "cybersecurity", "security", "hacker", "hackers", "hacking",
    "attack", "attacks", "attackers", "flaw", "flaws", "vulnerability",
    "vulnerabilities", "critical", "high", "medium", "warning", "warnings",
    "update", "updates", "updated", "report", "reports", "reported",
    "researcher", "researchers", "million", "billion", "system", "systems",
    "server", "servers", "user", "users", "data", "breach", "breaches",
    "actively", "exploited", "exploit", "exploits", "zero", "today", "after",
    "amid", "with", "from", "that", "this", "into", "over", "under", "first",
    "latest", "alert", "advisory", "advisories", "patch", "patches", "patched",
    "threat", "threats", "malware", "ransomware", "software", "hardware",
    "network", "device", "devices", "company", "firms", "firm", "online",
    "using", "used", "allows", "allow", "targets", "target", "targeting",
    "targeted", "exposed", "exposes", "expose", "found", "issue", "issues",
    "another", "other", "news", "more", "than", "about", "what", "when",
    "how", "your", "their", "them", "been", "were", "have", "will", "says",
    "amid", "against", "across", "during", "through", "between", "within",
}


def _parse_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    try:
        s = str(val).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _extract_tokens(title: str) -> Set[str]:
    cleaned = re.sub(r"[^a-z0-9\s-]", " ", (title or "").lower())
    tokens = set()
    for raw in cleaned.split():
        tok = raw.strip("-")
        if len(tok) >= 4 and tok not in STOPWORDS and not tok.isdigit():
            tokens.add(tok)
    return tokens


def compute_cross_references(
    articles: List[Dict[str, Any]],
    key_field: str = "id",
    max_refs: int = 6,
) -> Dict[Any, List[Dict[str, Any]]]:
    """
    Correlates articles reporting the same CVE or story across distinct sources.
    Returns mapping of article[key_field] -> list of cross-source references.
    """
    n = len(articles)
    if n == 0:
        return {}

    dts = [_parse_dt(a.get("published_at")) for a in articles]
    token_sets = [_extract_tokens(a.get("title", "")) for a in articles]
    cve_sets = [set(c.upper() for c in (a.get("cve_ids") or [])) for a in articles]

    cve_index: Dict[str, List[int]] = defaultdict(list)
    tok_index: Dict[str, List[int]] = defaultdict(list)

    for idx in range(n):
        for cve in cve_sets[idx]:
            cve_index[cve].append(idx)
        for tok in token_sets[idx]:
            tok_index[tok].append(idx)

    # Ignore overly frequent tokens across the corpus
    max_df = max(8, int(n * 0.06))
    filtered_tok_index = {
        tok: idxs for tok, idxs in tok_index.items() if len(idxs) <= max_df
    }

    result: Dict[Any, List[Dict[str, Any]]] = {}

    for i in range(n):
        src_i = articles[i].get("source_name", "")
        cand_counts: Dict[int, int] = defaultdict(int)

        for cve in cve_sets[i]:
            for j in cve_index[cve]:
                if j != i:
                    cand_counts[j] += 100

        for tok in token_sets[i]:
            if tok in filtered_tok_index:
                for j in filtered_tok_index[tok]:
                    if j != i:
                        cand_counts[j] += 1

        by_source: Dict[str, Dict[str, Any]] = {}

        for j, rough_score in cand_counts.items():
            src_j = articles[j].get("source_name", "")
            if not src_j or src_j == src_i:
                continue

            days_apart = abs((dts[i] - dts[j]).total_seconds()) / 86400.0
            shared_cves = sorted(cve_sets[i] & cve_sets[j])

            if shared_cves:
                if days_apart > 30:
                    continue
                score = 200 * len(shared_cves) - int(days_apart)
                reason = f"Mesmo CVE: {', '.join(shared_cves[:2])}"
            else:
                if days_apart > 7 or rough_score < 2:
                    continue
                shared_toks = token_sets[i] & token_sets[j]
                union_len = len(token_sets[i] | token_sets[j]) or 1
                jaccard = len(shared_toks) / union_len
                if not (len(shared_toks) >= 3 or (len(shared_toks) >= 2 and jaccard >= 0.28)):
                    continue
                score = len(shared_toks) * 20 + int(jaccard * 50) - int(days_apart * 2)
                top_toks = sorted(shared_toks, key=len, reverse=True)[:3]
                reason = f"Tema comum: {', '.join(top_toks)}"

            prev = by_source.get(src_j)
            if prev is None or score > prev["_score"]:
                pub_j = dts[j].astimezone(timezone.utc).isoformat()
                by_source[src_j] = {
                    "_score": score,
                    "id": articles[j].get("id"),
                    "title": articles[j].get("title", ""),
                    "source_name": src_j,
                    "source_domain": articles[j].get("source_domain", ""),
                    "url": articles[j].get("url", ""),
                    "published_at": pub_j,
                    "severity": articles[j].get("severity", "INFO"),
                    "match_reason": reason,
                }

        ranked = sorted(by_source.values(), key=lambda x: x["_score"], reverse=True)[:max_refs]
        for r in ranked:
            r.pop("_score", None)
        result[articles[i][key_field]] = ranked

    return result

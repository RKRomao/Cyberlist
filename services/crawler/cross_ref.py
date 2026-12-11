import math
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Set, Tuple

STOPWORDS: Set[str] = {
    "cyber", "cybersecurity", "security", "hacker", "hackers", "hacking",
    "attack", "attacks", "attackers", "flaw", "flaws", "vulnerability",
    "vulnerabilities", "critical", "high", "medium", "low", "info",
    "warning", "warnings", "warn", "warns", "warned",
    "update", "updates", "updated", "report", "reports", "reported",
    "researcher", "researchers", "million", "billion", "hundreds", "thousands",
    "system", "systems", "server", "servers", "user", "users", "data",
    "breach", "breaches", "breached", "actively", "exploited", "exploit", "exploits", "exploiting",
    "exploitation", "zero", "today", "after", "before", "amid", "with", "from",
    "that", "this", "into", "over", "under", "first", "latest", "alert",
    "advisory", "advisories", "patch", "patches", "patched", "patching",
    "threat", "threats", "malware", "ransomware", "software", "hardware",
    "network", "device", "devices", "company", "companies", "firms", "firm",
    "online", "using", "used", "allows", "allow", "allowing", "targets", "target",
    "targeting", "targeted", "exposed", "exposes", "expose", "found", "issue",
    "issues", "issued", "another", "other", "news", "more", "than", "about",
    "what", "when", "how", "your", "their", "them", "been", "were", "have",
    "will", "says", "said", "against", "across", "during", "through", "between",
    "within", "remote", "code", "execution", "execute", "executing", "could",
    "discloses", "disclosed", "disclose", "disclosure", "releases", "released", "release",
    "ships", "shipped", "emergency", "out-of-band", "takeover", "admin", "administrator",
    "authentication", "bypass", "unauthenticated", "multiple", "several", "various",
    "known", "details", "following", "confirms", "confirmed", "confirm", "claims", "claimed",
    "affecting", "impacting", "impacts", "impact", "compromising", "compromised", "compromise",
    "discovered", "discover", "uncovered", "uncover", "vendors", "vendor", "products", "product",
    "services", "service", "platforms", "platform", "organizations", "enterprises",
    "customers", "clients", "individuals", "people", "records", "accounts", "account",
    "access", "accessed", "gain", "steal", "stealing", "hijack", "hijacking",
    "malicious", "unauthorized", "improper", "verification", "controlled", "arbitrary",
    "privilege", "escalation", "denial", "injection", "scripting", "severe", "serious",
    "urgent", "massive", "widespread", "ongoing", "campaign", "campaigns",
    "actors", "actor", "group", "groups", "gang", "gangs", "tools", "tool",
    "leading", "options", "pricing", "value", "compared", "startups", "small",
    "businesses", "business", "monthly", "daily", "downloads", "download",
    "unpatched", "fixes", "fixed", "fixing", "adds", "added", "catalog",
    "requires", "immediate", "surge", "surges", "hits", "hit", "turns",
    "survives", "reboots", "appliances", "appliance", "shows", "launches", "launch",
    "quietly", "built", "point", "pointing", "hidden", "according", "source",
    "breaking", "newly", "stories", "week", "month", "year", "hours", "days",
    "months", "years", "single", "request", "observed", "wild", "draws",
    "attempts", "attempt", "just", "without", "login", "full", "root",
    "apps", "application", "applications", "makes", "make", "lets", "help", "helps",
    "file", "files", "post", "blog", "zero-day", "0-day", "2025", "2026", "2027",
    "hundred", "thousand", "nearly", "least", "possible", "potentially", "enable", "enables",
    "rce", "cvss", "cve", "tracked", "score", "versions", "version", "earlier", "later",
    "already", "still", "even", "also", "because", "while", "where", "which", "these",
    "those", "some", "many", "most", "such", "only", "both", "each", "very", "well",
    "there", "here", "then", "now", "however", "although", "including", "especially",
    "particular", "reportedly", "recently", "previously", "currently", "public", "private",
    "sandbox", "escape", "instructions", "cryptography", "cryptographic",
    # Portuguese filler words for Portuguese cybersecurity sources
    "para", "como", "esta", "estao", "sobre", "mais", "pode", "podem", "seus", "suas",
    "pela", "pelo", "pelos", "pelas", "alvo", "ataque", "ataques", "ciberataque",
    "ciberataques", "falha", "falhas", "dados", "seguranca", "ciberseguranca",
    "atacantes", "atacante", "servidores", "servidor", "risco", "riscos", "alerta",
    "alertas", "noticia", "noticias", "entre", "apos", "antes", "durante", "mesmo",
    "mesma", "ainda", "onde", "quando", "porque", "quais", "qual", "quem", "tudo",
    "todos", "todas", "outro", "outra", "outros", "outras", "novo", "nova", "novos",
    "novas", "sido", "sendo", "foram", "serao", "fazer", "feito", "feita", "portugal",
    "portugues", "portuguesa", "milhoes", "milhares", "empresas", "empresa",
    "utilizadores", "utilizador", "clientes", "cliente", "contas", "conta",
    "sistema", "sistemas", "expostos", "expostas", "exposto", "exposta", "revela",
    "revelam", "confirma", "confirmam", "avisa", "avisam", "acontece", "vista",
    "qualquer", "fornecedor", "fornecedores", "vulnerabilidade", "vulnerabilidades",
    "codigo", "remota", "remoto", "crise", "ameaca", "ameacas",
}

CVE_RE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)
ACRONYM_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,2})\b")
ROUNDUP_RE = re.compile(
    r"(?:^threatsday\b|^[\W_]*recap:|^\s*weekly\b|\+\s*\d+\s+more\s+stories|"
    r"^cisa adds\b.*\bknown exploited|patch tuesday|security updates for\b.*\bflaws|"
    r"\bacross\b.*,.*\band\b)",
    re.IGNORECASE,
)


def _strip_accents(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in norm if not unicodedata.combining(ch))
    return (
        stripped.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _normalize_title(title: str) -> str:
    low = _strip_accents(title).lower()
    low = re.sub(r"[^a-z0-9\s]", " ", low)
    return re.sub(r"\s+", " ", low).strip()


def _parse_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    try:
        s = str(val).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _extract_tokens(text: str) -> Set[str]:
    norm = _strip_accents(text)
    tokens: Set[str] = set()

    # Keep short uppercase acronyms (e.g., FBI, IIS, VPN, SSH, F5, AWS, ICS, SAP)
    for m in ACRONYM_RE.finditer(norm):
        acr = m.group(1).lower()
        if acr not in STOPWORDS and not acr.isdigit():
            tokens.add(acr)

    low = re.sub(r"'s\b", "", norm.lower())
    low = re.sub(r"[^a-z0-9\s-]", " ", low)
    for raw in low.split():
        tok = raw.strip("-")
        if not tok or tok.isdigit() or tok in STOPWORDS:
            continue
        has_alpha = any(c.isalpha() for c in tok)
        has_digit = any(c.isdigit() for c in tok)
        if len(tok) >= 4 or (len(tok) >= 2 and has_alpha and has_digit):
            tokens.add(tok)
    return tokens


def _extract_primary_cves(article: Dict[str, Any]) -> List[str]:
    head = f"{article.get('title', '')} {article.get('summary', '')}"
    seen: List[str] = []
    for match in CVE_RE.findall(head):
        up = match.upper()
        if up not in seen:
            seen.append(up)
    if seen:
        return seen[:2]
    return [c.upper() for c in (article.get("cve_ids") or [])[:2]]


def _primary_rank_key(article: Dict[str, Any], dt: datetime) -> Tuple[int, int, int, float]:
    is_cisa = article.get("source_name", "") in ("CISA KEV", "CISA Advisories")
    content_len = len(article.get("content_text") or "")
    has_full = content_len > 250
    img = article.get("image_url") or ""
    has_real_img = bool(img) and not img.startswith("data/fallback-")
    return (
        0 if is_cisa else 1,
        1 if has_full else 0,
        1 if has_real_img else 0,
        dt.timestamp(),
    )


def _score_pair_similarity(
    i: int,
    j: int,
    title_tokens: List[Set[str]],
    body_tokens: List[Set[str]],
    valid_tokens: Set[str],
    idf: Dict[str, float],
) -> Tuple[Set[str], Set[str], float, float, float]:
    shared_title = (title_tokens[i] & title_tokens[j]) & valid_tokens
    shared_body = (body_tokens[i] & body_tokens[j]) & valid_tokens
    title_idf = sum(idf[t] for t in shared_title)
    body_idf = sum(idf[t] for t in shared_body)
    union_idf = sum(idf[t] for t in ((body_tokens[i] | body_tokens[j]) & valid_tokens)) or 1.0
    weighted_jacc = body_idf / union_idf
    return shared_title, shared_body, title_idf, body_idf, weighted_jacc


def _matches_by_tokens(
    shared_title: Set[str],
    shared_body: Set[str],
    title_idf: float,
    body_idf: float,
    weighted_jacc: float,
) -> bool:
    return (
        (len(shared_title) >= 3 and title_idf >= 10.0)
        or (
            len(shared_title) >= 2
            and title_idf >= 5.5
            and (len(shared_body) >= 5 or weighted_jacc >= 0.25)
            and body_idf >= 18.0
        )
        or (
            len(shared_title) >= 1
            and title_idf >= 3.5
            and len(shared_body) >= 5
            and body_idf >= 22.0
            and weighted_jacc >= 0.15
        )
    )


def analyze_articles(
    articles: List[Dict[str, Any]],
    key_field: str = "id",
    max_refs: int = 8,
) -> Tuple[Dict[Any, List[Dict[str, Any]]], Dict[Any, Dict[str, Any]]]:
    """
    Correlates articles across distinct sources and groups duplicate coverage into story clusters.
    Returns:
      - xref_map: article[key_field] -> list of cross-source references (prioritizing cluster-mates)
      - cluster_map: article[key_field] -> {"cluster_id": primary_key, "is_duplicate": bool}
    """
    n = len(articles)
    if n == 0:
        return {}, {}

    dts = [_parse_dt(a.get("published_at")) for a in articles]
    norm_titles = [_normalize_title(a.get("title", "")) for a in articles]
    title_tokens = [_extract_tokens(a.get("title", "")) for a in articles]
    body_tokens = [
        title_tokens[i]
        | _extract_tokens(
            f"{articles[i].get('summary', '')} {(articles[i].get('content_text') or '')[:900]}"
        )
        for i in range(n)
    ]
    cve_sets = [set(c.upper() for c in (a.get("cve_ids") or [])) for a in articles]
    primary_cves = [_extract_primary_cves(a) for a in articles]
    is_roundup = [bool(ROUNDUP_RE.search(articles[i].get("title", ""))) for i in range(n)]
    is_multi_cve = [is_roundup[i] or len(cve_sets[i]) >= 4 for i in range(n)]

    df: Dict[str, int] = defaultdict(int)
    for toks in body_tokens:
        for tok in toks:
            df[tok] += 1

    idf = {tok: math.log((n + 1) / (cnt + 1)) + 1.0 for tok, cnt in df.items()}
    max_df = max(12, int(n * 0.08))
    valid_tokens = {tok for tok, cnt in df.items() if cnt <= max_df}

    cve_index: Dict[str, List[int]] = defaultdict(list)
    title_tok_index: Dict[str, List[int]] = defaultdict(list)

    for idx in range(n):
        for cve in cve_sets[idx]:
            cve_index[cve].append(idx)
        for tok in title_tokens[idx]:
            if tok in valid_tokens:
                title_tok_index[tok].append(idx)

    # 1. Greedy representative clustering (prevents transitive single-linkage chaining)
    order = sorted(
        range(n),
        key=lambda i: _primary_rank_key(articles[i], dts[i]),
        reverse=True,
    )
    cluster_rep: Dict[int, int] = {}
    cluster_members: Dict[int, List[int]] = defaultdict(list)

    for i in order:
        if i in cluster_rep:
            continue
        cluster_rep[i] = i
        cluster_members[i].append(i)
        if is_roundup[i]:
            continue

        cands: Set[int] = set()
        for cve in cve_sets[i]:
            cands.update(cve_index[cve])
        for tok in title_tokens[i]:
            if tok in title_tok_index:
                cands.update(title_tok_index[tok])

        src_i = articles[i].get("source_name", "")
        for j in cands:
            if j == i or j in cluster_rep:
                continue
            days_apart = abs((dts[i] - dts[j]).total_seconds()) / 86400.0
            src_j = articles[j].get("source_name", "")

            if src_j == src_i:
                if days_apart <= 3.0 and norm_titles[i] and norm_titles[i] == norm_titles[j] and len(norm_titles[i]) > 15:
                    cluster_rep[j] = i
                    cluster_members[i].append(j)
                continue

            if not src_j or is_roundup[j] or days_apart > 4.0:
                continue

            shared_cves = cve_sets[i] & cve_sets[j]
            shared_title, shared_body, title_idf, body_idf, weighted_jacc = _score_pair_similarity(
                i, j, title_tokens, body_tokens, valid_tokens, idf
            )

            is_same_story = False
            if shared_cves and not is_multi_cve[i] and not is_multi_cve[j] and primary_cves[i] and primary_cves[j]:
                if primary_cves[i][0] == primary_cves[j][0] or len(shared_cves) >= 2:
                    is_same_story = True
            if not is_same_story:
                is_same_story = _matches_by_tokens(shared_title, shared_body, title_idf, body_idf, weighted_jacc)

            if is_same_story:
                cluster_rep[j] = i
                cluster_members[i].append(j)

    cluster_map: Dict[Any, Dict[str, Any]] = {}
    for idx in range(n):
        rep_idx = cluster_rep.get(idx, idx)
        cluster_map[articles[idx][key_field]] = {
            "cluster_id": articles[rep_idx][key_field],
            "is_duplicate": rep_idx != idx,
        }

    # 2. Cross-source references (corroboration across distinct outlets)
    xref_map: Dict[Any, List[Dict[str, Any]]] = {}

    for i in range(n):
        src_i = articles[i].get("source_name", "")
        rep_i = cluster_rep.get(i, i)
        mate_set = set(cluster_members.get(rep_i, []))

        cands: Set[int] = set(mate_set)
        for cve in cve_sets[i]:
            cands.update(cve_index[cve])
        for tok in title_tokens[i]:
            if tok in title_tok_index:
                cands.update(title_tok_index[tok])

        by_source: Dict[str, Dict[str, Any]] = {}

        for j in cands:
            if j == i:
                continue
            src_j = articles[j].get("source_name", "")
            if not src_j or src_j == src_i:
                continue

            days_apart = abs((dts[i] - dts[j]).total_seconds()) / 86400.0
            is_mate = j in mate_set
            if not is_mate and days_apart > 30.0:
                continue

            shared_cves = sorted(cve_sets[i] & cve_sets[j])
            shared_title, shared_body, title_idf, body_idf, weighted_jacc = _score_pair_similarity(
                i, j, title_tokens, body_tokens, valid_tokens, idf
            )

            score = 0
            reason = ""

            if shared_cves:
                if days_apart > (14 if (is_multi_cve[i] or is_multi_cve[j]) else 30):
                    continue
                # Prevent unrelated promo/roundup articles from matching purely on incidental CVEs
                if (is_multi_cve[i] or is_multi_cve[j]) and len(shared_cves) < 2 and len(shared_body) < 1:
                    continue
                score = 200 * len(shared_cves) - int(days_apart)
                reason = f"Mesmo CVE: {', '.join(shared_cves[:2])}"
            else:
                if days_apart > 7:
                    continue
                matched = is_mate or _matches_by_tokens(
                    shared_title, shared_body, title_idf, body_idf, weighted_jacc
                )
                if not matched:
                    continue
                score = int(body_idf * 4 + title_idf * 6 + weighted_jacc * 50) - int(days_apart * 2)
                top_toks = sorted(shared_title or shared_body, key=lambda t: idf[t], reverse=True)[:3]
                reason = f"Tema comum: {', '.join(top_toks)}"

            if is_mate:
                score += 1000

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
        for ref in ranked:
            ref.pop("_score", None)
        xref_map[articles[i][key_field]] = ranked

    return xref_map, cluster_map


def compute_cross_references(
    articles: List[Dict[str, Any]],
    key_field: str = "id",
    max_refs: int = 8,
) -> Dict[Any, List[Dict[str, Any]]]:
    """
    Correlates articles reporting the same CVE or story across distinct sources.
    Returns mapping of article[key_field] -> list of cross-source references.
    """
    xref_map, _ = analyze_articles(articles, key_field=key_field, max_refs=max_refs)
    return xref_map

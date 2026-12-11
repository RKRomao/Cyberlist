import re
from typing import List, Optional
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="CyberNews Classifier Service", version="1.0.0")

# Weighted keyword taxonomy per cybersecurity domain
CATEGORY_RULES = {
    "frontend": {
        "label": "Frontend",
        "keywords": [
            (r"\bxss\b|cross-site scripting", 5),
            (r"\bcsrf\b|cross-site request forgery", 5),
            (r"\bdom\b|dom-based|clickjacking|cors\b", 4),
            (r"\breact\b|\bangular\b|\bvue\.js\b|\bnext\.js\b|\bnuxt\b|\bsvelte\b", 4),
            (r"\bbrowser\b|\bchrome\b|\bfirefox\b|\bsafari\b|\bedge\b|\bwebkit\b|\bchromium\b|\bv8\b", 3),
            (r"\bjavascript\b|\btypescript\b|\bhtml5\b|\bcss\b|\bwebassembly\b|\bwasm\b", 4),
            (r"\bextension\b|\badd-on\b|\bphishing page\b|\bui\b|\bclient-side\b|\bspa\b|\bextens[aã]o\b|\bnavegador\b", 3),
            (r"\bwordpress plugin\b|\bjquery\b|\bfrontend\b|\bfront-end\b", 4),
        ],
    },
    "backend": {
        "label": "Backend",
        "keywords": [
            (r"\bsql injection\b|\bsqli\b|\bnosql\b", 5),
            (r"\bssrf\b|server-side request forgery|\bxxe\b|\bssti\b", 5),
            (r"\bapi\b|\brest\b|\bgraphql\b|\bgrpc\b|\bwebhook\b", 4),
            (r"\bserver\b|\bapache\b|\bnginx\b|\biis\b|\btomcat\b|\bnode\.js\b|\bexpress\b", 4),
            (r"\bdatabase\b|\bpostgresql\b|\bmysql\b|\bmongodb\b|\bredis\b|\boracle db\b|\bbases? de dados\b", 4),
            (r"\bauthentication bypass\b|\boauth\b|\bjwt\b|\bsaml\b|\biam\b|\bkerberos\b|\bautentica[cç][aã]o\b|\bcredenciais\b", 4),
            (r"\bteamcity\b|\bjenkins\b|\bgitlab\b|\bphp\b|\bdjango\b|\bspring\b|\bjava\b|\bdotnet\b|\.net\b", 3),
            (r"\bbackend\b|\bback-end\b|\bmicroservice\b|\bdeserialization\b|\brce\b|\bservidores?\b", 3),
        ],
    },
    "hardware": {
        "label": "Hardware",
        "keywords": [
            (r"\bcpu\b|\bprocessor\b|\bintel\b|\bamd\b|\barm\b|\bapple silicon\b|\brisc-v\b", 5),
            (r"\bfirmware\b|\bbios\b|\buefi\b|\bbmc\b|\btpm\b|\bsecure boot\b", 5),
            (r"\bspectre\b|\bmeltdown\b|\bside-channel\b|\browhammer\b|\bmicroarchitectural\b", 5),
            (r"\biot\b|\bembedded\b|\bmicrocontroller\b|\bfpga\b|\bscada\b|\bot\b|\bics\b", 4),
            (r"\busb\b|\bthunderbolt\b|\bbluetooth\b|\bwifi\b|\bnfc\b|\brfid\b|\bgpu\b|\bnvidia\b", 4),
            (r"\brouter\b|\bmodem\b|\bnas\b|\bappliance\b|\bprinter\b|\bcamera\b|\bsmartwatch\b|\bplaca de rede\b|\bm[aá]quina virtual\b", 3),
            (r"\bhardware\b|\bchip\b|\bsilicon\b|\bmotherboard\b|\bmemory corruption\b|\bdispositivos?\b", 4),
        ],
    },
    "software": {
        "label": "Software",
        "keywords": [
            (r"\bwindows\b|\blinux\b|\bmacos\b|\bubuntu\b|\bdebian\b|\bred hat\b|\bkernel\b", 4),
            (r"\bandroid\b|\bios\b|\bmobile app\b|\bdesktop\b|\bexecutable\b", 3),
            (r"\bmicrosoft\b|\badobe\b|\boffice\b|\boutlook\b|\bexchange\b|\bsharepoint\b", 4),
            (r"\bnpm\b|\bpypi\b|\bnuget\b|\bmaven\b|\bpackage\b|\blibrary\b|\bsdk\b|\bsupply chain\b", 4),
            (r"\bpatch\b|\bupdate\b|\bbug\b|\bflaw\b|\bprivilege escalation\b|\bmemory leak\b|\bfalhas?\b|\bvulnerabilidades?\b|\batualiza[cç][aãõo]e?s?\b|\bcorre[cç][aãõo]e?s?\b", 2),
            (r"\bsoftware\b|\bdriver\b|\bapplication\b|\bopen-source\b|\bopen source\b|\bgit\b|\baplica[cç][aãõo]e?s?\b|\bsistema operativo\b", 3),
        ],
    },
    "cloud": {
        "label": "Cloud & DevSecOps",
        "keywords": [
            (r"\baws\b|\bazure\b|\bgcp\b|\bgoogle cloud\b|\bamazon s3\b|\biam role\b", 5),
            (r"\bkubernetes\b|\bk8s\b|\bdocker\b|\bcontainer\b|\bhelm\b|\bpod\b", 5),
            (r"\bci/cd\b|\bgithub actions\b|\bterraform\b|\bansible\b|\bdevops\b|\bdevsecops\b", 5),
            (r"\bcloud\b|\bsaas\b|\bm365\b|\bserverless\b|\blambda\b|\bvmware\b|\besxi\b|\bnuvem\b", 4),
        ],
    },
    "network": {
        "label": "Rede & Infra",
        "keywords": [
            (r"\bfirewall\b|\bfortinet\b|\bfortigate\b|\bpalo alto\b|\bcisco\b|\bivanti\b|\bsonicwall\b", 5),
            (r"\bvpn\b|\bddos\b|\bbgp\b|\bdns\b|\bproxy\b|\bwaf\b|\bload balancer\b", 5),
            (r"\bzero trust\b|\bssh\b|\btls\b|\bssl\b|\bnetwork\b|\btraffic\b|\bpacket\b|\bredes?\b|\btr[aá]fego\b", 3),
            (r"\bbotnet\b|\bport\b|\bswitch\b|\bgateway\b|\bactive directory\b", 3),
        ],
    },
    "malware": {
        "label": "Malware & Ameaças",
        "keywords": [
            (r"\bransomware\b|\bextortion\b|\blockbit\b|\bblackcat\b|\bclop\b|\bakira\b|\bextors[aã]o\b|\bresgate\b", 5),
            (r"\bapt\b|\bthreat actor\b|\bstate-sponsored\b|\bnation-state\b|\blazarus\b", 5),
            (r"\bmalware\b|\btrojan\b|\bstealer\b|\binfostealer\b|\bbackdoor\b|\brootkit\b|\bwiper\b|\bspyware\b", 5),
            (r"\bphishing\b|\bsocial engineering\b|\bdata breach\b|\bleaked\b|\bcampaign\b|\bfuga de dados\b|\broubo de dados\b|\bdados pessoais\b|\bburlas?\b|\bfraude\b", 4),
            (r"\bexploit\b|\battackers\b|\bhackers\b|\bcyberattack\b|\bciberataques?\b|\bataque inform[aá]tico\b|\batacantes?\b", 2),
        ],
    },
    "ai_crypto": {
        "label": "IA & Criptografia",
        "keywords": [
            (r"\bquantum\b|\bpost-quantum\b|\bpqc\b|\bencryption\b|\bcrypto\b|\bcipher\b|\bkey exchange\b|\bcriptografia\b|\bencripta[cç][aã]o\b", 5),
            (r"\bnist\b|\baes\b|\brsa\b|\becc\b|\bzero-knowledge\b|\bcertificate\b", 4),
            (r"\bai\b|\bartificial intelligence\b|\bllm\b|\bchatgpt\b|\banthropic\b|\bopenai\b|\bgemini\b|\bintelig[eê]ncia artificial\b", 4),
            (r"\bprompt injection\b|\bdeepfake\b|\bmachine learning\b|\bmodel poisoning\b", 5),
        ],
    },
}

CVE_PATTERN = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)


class ArticleInput(BaseModel):
    title: str
    summary: Optional[str] = ""
    content: Optional[str] = ""
    source_categories: Optional[List[str]] = []


class ClassificationOutput(BaseModel):
    primary_category: str
    secondary_categories: List[str]
    severity: str
    cve_ids: List[str]


def _infer_severity(text: str, cve_ids: List[str]) -> str:
    lower = text.lower()
    if any(
        term in lower
        for term in [
            "actively exploited",
            "zero-day",
            "0-day",
            "critical",
            "cvss 9.",
            "cvss 10",
            "remote code execution",
            "unauthenticated",
            "emergency",
            "explorada ativamente",
            "exploração ativa",
            "dia zero",
            "execução remota de código",
            "sem autenticação",
            "emergência",
        ]
    ):
        return "CRITICAL"
    if any(
        term in lower
        for term in [
            "high-severity",
            "high severity",
            "ransomware",
            "data breach",
            "authentication bypass",
            "privilege escalation",
            "exploit",
            "ciberataque",
            "ataque informático",
            "fuga de dados",
            "roubo de dados",
            "extorsão",
        ]
    ) or len(cve_ids) > 0:
        return "HIGH"
    if any(
        term in lower
        for term in [
            "vulnerability",
            "flaw",
            "malware",
            "phishing",
            "patch",
            "vulnerabilidade",
            "falha",
            "burla",
            "correção",
            "atualização",
        ]
    ):
        return "MEDIUM"
    return "INFO"


def classify_article(item: ArticleInput) -> ClassificationOutput:
    title_text = (item.title or "").lower()
    body_text = f"{item.summary or ''} {item.content or ''}".lower()
    source_cats = " ".join(item.source_categories or []).lower()
    full_text = f"{item.title or ''} {item.summary or ''} {item.content or ''}"

    cve_ids = sorted(set(m.upper() for m in CVE_PATTERN.findall(full_text)))

    scores = {}
    for cat_key, cfg in CATEGORY_RULES.items():
        score = 0
        for pattern, weight in cfg["keywords"]:
            title_hits = len(re.findall(pattern, title_text))
            body_hits = min(len(re.findall(pattern, body_text)), 4)
            cat_hits = len(re.findall(pattern, source_cats))
            # Title matches carry strong signal
            score += title_hits * (weight * 3) + body_hits * weight + cat_hits * (weight * 2)
        scores[cat_key] = score

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_cat, best_score = ranked[0]

    if best_score == 0:
        best_cat = "software"

    secondary = [cat for cat, sc in ranked[1:] if sc >= max(6, best_score * 0.45)][:3]
    severity = _infer_severity(full_text, cve_ids)

    return ClassificationOutput(
        primary_category=best_cat,
        secondary_categories=secondary,
        severity=severity,
        cve_ids=cve_ids[:8],
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "classifier"}


@app.get("/categories")
def list_categories():
    return [
        {"id": key, "label": cfg["label"]}
        for key, cfg in CATEGORY_RULES.items()
    ]


@app.post("/classify", response_model=ClassificationOutput)
def classify_single(item: ArticleInput):
    return classify_article(item)


@app.post("/classify/batch", response_model=List[ClassificationOutput])
def classify_batch(items: List[ArticleInput]):
    return [classify_article(item) for item in items]

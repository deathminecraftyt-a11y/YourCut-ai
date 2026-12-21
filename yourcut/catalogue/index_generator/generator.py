"""Générateur INDEX catalogue — prototype logique pure, dry-run seulement.

Selon ``docs/catalogue/plan-index-v3.md``, ``plan-corrections-index-v3.md``,
``qa-plan-corrections-index.md`` et ``plan-corrections-qa-index.md``
(checklist 16 contrôles, Jaccard ``\\w+`` référence décisions 0,387,
motifs ``verif``/``effet``, thème sécurité, gel jusqu'au commit).

Aucune fonction n'écrit : inventaire lecture seule du niveau supérieur,
classement par préfixe (table 12 sections, précédence fermée), orphelins,
liens cassés (tableau vs renvois), doublons exacts/H1/quasi-doublons,
rendu déterministe en mémoire. L'installation réelle (gel, sauvegarde
hors VM, renommage atomique, commit) reste au coordinateur.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

INDEX_NAME = "INDEX.md"
NEAR_DUP_THRESHOLD = 0.3
JACCARD_REFERENCE_PAIR = ("decisions-nlox.md", "decisions-nlox-v2.md")
JACCARD_REFERENCE_VALUE = 0.387

SECTIONS: tuple[tuple[int, str], ...] = (
    (1, "Catalogue et matrice (source)"),
    (2, "Synthèses, checkpoints et audits"),
    (3, "Décisions à trancher (Nlox)"),
    (4, "P0 — contrats bloquants"),
    (5, "P1 — contrats par domaine"),
    (6, "Intégration vagues A–G"),
    (7, "QA du catalogue"),
    (8, "Plans"),
    (9, "Prototypes"),
    (10, "Sécurité — baseline"),
    (11, "Licence et attribution"),
    (12, "Sauvegarde et restauration"),
)

# Listes/exceptions fermées : toute nouvelle entrée = décision coordinateur.
CLOSED: dict[str, int] = {
    "catalogue-fonctionnalites-1320.md": 1,
    "MATRICE-1320.md": 1,
    "attribution-craft-libs.md": 11,
    "validateur-matrice.md": 9,
    "renommage-rapports.md": 9,
    "manifest-sauvegarde.md": 12,
}

# Précédence (fort -> faible), type avant prototype : tout hybride
# préfixe + -prototype va dans sa section de préfixe, pas en §9.
PREFIX_RULES: tuple[tuple[tuple[str, ...], int], ...] = (
    (("qa-",), 7),
    (("plan-",), 8),
    (("p0-",), 4),
    (("p1-",), 5),
    (("integration-",), 6),
    (("decisions-",), 3),
    (("synthese-", "checkpoint-", "audit-", "reconciliation-"), 2),
    (("g0-",), 10),
    (("sauvegarde-",), 12),
)

# Thèmes : renvois = (matchs par motif ∪ inclusions) − exclusions.
# Matching : sous-chaîne, casefold + NFKD sans diacritiques.
THEMES: dict[str, dict[str, tuple[str, ...]]] = {
    "approbation": {
        "motifs": ("approbation", "approval", "jti", "auth", "consentement", "verif"),
        "inclusions": (),
        "exclusions": (),
    },
    "licence": {
        "motifs": ("licence", "notices", "attribution"),
        "inclusions": (),
        "exclusions": (),
    },
    "outils": {
        "motifs": ("outils", "registre", "alias", "ai-tool"),
        "inclusions": (),
        "exclusions": (),
    },
    "sauvegarde": {
        "motifs": ("sauvegarde", "manifest"),
        "inclusions": (),
        "exclusions": (),
    },
    "effets/templates": {
        "motifs": ("effect", "effet", "templates"),
        "inclusions": (),
        "exclusions": (),
    },
    "sécurité": {
        "motifs": ("securite", "security"),
        "inclusions": (
            "g0-baseline.md",
            "p0-deux-chemins-mcp.md",
            "p0-mlt-processus.md",
        ),
        "exclusions": (),
    },
}

# Paires v1/v2 structurées (ancien, nouveau, étiquette exacte).
V1_V2_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("decisions-nlox.md", "decisions-nlox-v2.md", "remplacé / historique"),
    ("synthese-integration.md", "synthese-integration-v2.md", "remplacé / historique"),
    ("g1-processus-prototype.md", "g1-processus-v2-prototype.md", "remplacé / historique"),
)

RENUMBERING = (
    "§1→§1, §2→§2, §3→§3, §4→§4, §5→§5, §6→§6, §7→§7, "
    "ex-§8 éclatée en §8 Plans / §9 Prototypes, Sécurité §9→§10, "
    "Licence §10→§11, Sauvegarde §11→§12, ex-§12 supprimée "
    "(g1-processus-prototype.md classé en §9)"
)

CHECKLIST_16: tuple[str, ...] = (
    "1 manifestes A=B=C(=D si commit) hors INDEX.md",
    "2 hash ancien index revérifié avant écrasement",
    "3 classification 100 %, 0 nom en attente",
    "4 0 lien cassé (tableau et renvois séparés)",
    "5 0 orphelin, 0 ligne de tableau en double",
    "6 sommes de sections et compteurs de titres exacts",
    "7 total et date d'en-tête = manifeste gelé",
    "8 ordre de collation vérifié par section",
    "9 dérive H1/lignes 0 sur relecture",
    "10 renvois thématiques diff formule = 0, alertes H1 disposées",
    "11 marquages v1/v2 présents avec étiquette exacte",
    "12 citations de sections cherchées, renvois internes renumérotés",
    "13 Jaccard référence décisions conforme, paires >0,3 expliquées/signalées",
    "14 sauvegarde durable + hors VM hash relu + restauration testée",
    "15 artefacts aux domiciles cités, aucun né dans docs/catalogue/",
    "16 git : commit atomique validé sur arbre exporté + scan secrets, ou non-commit explicite",
)


def classify(name: str) -> int | None:
    """Section 1-12 ou None (abort : décision coordinateur requise)."""
    if name in CLOSED:
        return CLOSED[name]
    low = name.casefold()
    for prefixes, section in PREFIX_RULES:
        if low.startswith(prefixes):
            return section
    if low.endswith("-prototype.md"):
        return 9
    return None


def sort_key(name: str) -> tuple[str, str]:
    """Collation : casefold, départage nom brut ASCII."""
    return (name.casefold(), name)


def _strip_frontmatter(lines: list[str]) -> list[str]:
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                return lines[i + 1 :]
    return lines


def extract_h1s(text: str) -> list[str]:
    """H1 ATX hors frontmatter et blocs clôturés ; setext non compté."""
    h1s: list[str] = []
    in_fence = False
    fence = ""
    for line in _strip_frontmatter(text.splitlines()):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence, fence = True, marker
            elif marker == fence:
                in_fence = False
            continue
        if in_fence or stripped.startswith("<!--"):
            continue
        m = re.match(r"#\s+(.+?)\s*$", line)
        if m:
            h1s.append(m.group(1))
    return h1s


def h1_errors(name: str, text: str) -> list[str]:
    h1s = extract_h1s(text)
    errors: list[str] = []
    if not h1s:
        errors.append(f"{name}: aucun H1 ATX")
    if len(h1s) > 1:
        errors.append(f"{name}: {len(h1s)} H1")
    for h1 in h1s:
        if re.search(r"\[[^\]]*\]\(", h1):
            errors.append(f"{name}: lien Markdown dans le H1")
        if h1.count("`") % 2:
            errors.append(f"{name}: backtick déséquilibré dans le H1")
        if r"\|" in h1:
            errors.append(f"{name}: \\| déjà échappé dans le H1")
    return errors


@dataclass(frozen=True)
class Document:
    name: str
    h1: str | None
    lines: int  # convention wc -l : nombre de \n
    sha256: str
    section: int | None


def make_document(name: str, text: str) -> Document:
    h1s = extract_h1s(text)
    return Document(
        name=name,
        h1=h1s[0] if len(h1s) == 1 else None,
        lines=text.count("\n"),
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        section=classify(name),
    )


def inventory(directory: Path) -> dict[str, str]:
    """Lecture seule, niveau supérieur uniquement, tri déterministe."""
    return {
        p.name: p.read_text(encoding="utf-8")
        for p in sorted(directory.glob("*.md"), key=lambda p: sort_key(p.name))
        if p.is_file()
    }


def manifest(documents: dict[str, str]) -> tuple[str, ...]:
    """Manifeste gel : sha256 + nom, hors INDEX.md, trié par nom."""
    return tuple(
        f"{hashlib.sha256(documents[n].encode('utf-8')).hexdigest()}  {n}"
        for n in sorted(documents, key=sort_key)
        if n != INDEX_NAME
    )


def manifest_diff(a: tuple[str, ...], b: tuple[str, ...]) -> list[str]:
    return sorted(set(a) ^ set(b), key=sort_key)


def artefact_name(prefix: str, timestamp_compact: str, sha256: str) -> str:
    """Nommage anti-collision : horodatage à la seconde + sha8."""
    return f"{prefix}-{timestamp_compact}-{sha256[:8]}.md"


# --- Liens ---------------------------------------------------------------

_LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(\s*(<[^>]+>|[^\s)]+)(?:\s+\"[^\"]*\")?\s*\)")
_REF_DEF_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S+", re.M)
_REF_LINK_RE = re.compile(r"\[[^\]]+\]\[[^\]]*\]")


def strip_code(text: str) -> str:
    """Retire blocs clôturés puis spans inline (double backtick d'abord).

    Les lignes sont préservées (remplacées par du vide) pour garder les
    numéros de ligne exacts.
    """
    out: list[str] = []
    in_fence, fence = False, ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            if not in_fence:
                in_fence, fence = True, marker
            elif marker == fence:
                in_fence = False
            out.append("")
            continue
        out.append("" if in_fence else line)
    cleaned = "\n".join(out)
    cleaned = re.sub(r"``[^`]*``", lambda m: " " * len(m.group(0)), cleaned)
    cleaned = re.sub(r"`[^`\n]*`", lambda m: " " * len(m.group(0)), cleaned)
    return cleaned


@dataclass(frozen=True)
class Link:
    target: str
    line: int
    kind: str  # tableau | renvoi
    forbidden: str | None = None  # image|référence|ancre|externe


def parse_links(index_text: str) -> list[Link]:
    """Liens de l'index ; tableau = sections numérotées 1-12 seulement."""
    links: list[Link] = []
    section: int | None = None
    for lineno, line in enumerate(strip_code(index_text).splitlines(), 1):
        heading = re.match(r"##\s+(\d+)\.", line)
        if heading:
            section = int(heading.group(1))
        elif line.startswith("## "):
            section = None
        for m in _LINK_RE.finditer(line):
            raw = m.group(3).strip("<>")
            target = unquote(raw)
            forbidden = None
            if m.group(1) == "!":
                forbidden = "image"
            elif target.startswith("#"):
                forbidden = "ancre"
            elif re.match(r"[a-z][a-z0-9+.-]*:", target, re.I):
                forbidden = "externe"
            kind = "tableau" if section is not None and 1 <= section <= 12 else "renvoi"
            links.append(Link(target=target, line=lineno, kind=kind, forbidden=forbidden))
        if _REF_DEF_RE.match(line) or _REF_LINK_RE.search(line):
            links.append(Link(target=line.strip(), line=lineno, kind="renvoi",
                              forbidden="référence"))
    return links


# --- Doublons / quasi-doublons -------------------------------------------

def shingles(text: str) -> set[tuple[str, ...]]:
    """Tokens \\w+ Unicode (underscore conservé), minuscules, shingles de 5."""
    tokens = re.findall(r"\w+", text.lower())
    # Hash des shingles : égalité exacte dans le processus, intersection rapide.
    return {hash(tuple(tokens[i : i + 5])) for i in range(len(tokens) - 4)}


def jaccard(a: set, b: set) -> float | None:
    """None si indéfini (ensemble vide : document < 5 tokens)."""
    if not a or not b:
        return None
    return len(a & b) / len(a | b)


def _fold(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", s.casefold())
        if not unicodedata.combining(c)
    )


def theme_members(names: list[str], theme: str) -> list[str]:
    cfg = THEMES[theme]
    motifs = [_fold(m) for m in cfg["motifs"]]
    matched = {n for n in names if any(m in _fold(n) for m in motifs)}
    members = (matched | set(cfg["inclusions"])) - set(cfg["exclusions"])
    return sorted(members & set(names), key=sort_key)


def h1_theme_alerts(documents: dict[str, str]) -> list[dict]:
    """Alerte seulement : mot de thème dans le H1, nom non membre."""
    names = [n for n in documents if n != INDEX_NAME]
    h1_by_name = {n: (extract_h1s(documents[n]) or [""])[0] for n in names}
    alerts = []
    for theme, cfg in THEMES.items():
        members = set(theme_members(names, theme))
        motifs = [_fold(m) for m in cfg["motifs"]]
        for name in names:
            if name in members:
                continue
            if any(m in _fold(h1_by_name[name]) for m in motifs):
                alerts.append({"theme": theme, "document": name})
    return sorted(alerts, key=lambda a: (a["theme"], sort_key(a["document"])))


# --- Analyse --------------------------------------------------------------

@dataclass
class Report:
    total_files: int
    indexed_table_unique: int
    orphans: list[str]
    unclassified: list[str]
    sections: dict[int, list[str]]
    links_total: int
    links_table: int
    links_renvoi: int
    broken: list[dict]
    forbidden_links: list[dict]
    duplicate_table_rows: list[str]
    exact_duplicates: list[list[str]]
    h1_duplicates: list[list[str]]
    near_duplicates: list[dict]
    jaccard_undefined: list[str]
    jaccard_reference: float | None
    h1_errors: list[str]
    themes: dict[str, list[str]]
    h1_alerts: list[dict]
    v1_v2_missing: list[str]
    stale_section_citations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total_files": self.total_files,
            "indexed_table_unique": self.indexed_table_unique,
            "orphans_count": len(self.orphans),
            "orphans": self.orphans,
            "unclassified": self.unclassified,
            "sections_counts": {str(k): len(v) for k, v in sorted(self.sections.items())},
            "links_total": self.links_total,
            "links_table": self.links_table,
            "links_renvoi": self.links_renvoi,
            "broken_links": self.broken,
            "forbidden_links": self.forbidden_links,
            "duplicate_table_rows": self.duplicate_table_rows,
            "exact_duplicates": self.exact_duplicates,
            "h1_duplicates": self.h1_duplicates,
            "near_duplicates_over_0_3": self.near_duplicates,
            "jaccard_undefined_under_5_tokens": self.jaccard_undefined,
            "jaccard_reference_decisions": self.jaccard_reference,
            "h1_errors": self.h1_errors,
            "themes": self.themes,
            "h1_theme_alerts": self.h1_alerts,
            "v1_v2_missing_files": self.v1_v2_missing,
            "stale_section_citations_in_index": self.stale_section_citations,
        }


def analyze(documents: dict[str, str]) -> Report:
    names = sorted((n for n in documents if n != INDEX_NAME), key=sort_key)
    docs = {n: make_document(n, documents[n]) for n in names}
    sections: dict[int, list[str]] = {num: [] for num, _ in SECTIONS}
    unclassified = []
    for n in names:
        if docs[n].section is None:
            unclassified.append(n)
        else:
            sections[docs[n].section].append(n)

    links = parse_links(documents.get(INDEX_NAME, ""))
    table_targets = [l.target for l in links if l.kind == "tableau" and not l.forbidden]
    broken = [
        {"target": l.target, "line": l.line, "kind": l.kind}
        for l in links
        if not l.forbidden and l.target not in documents
    ]
    forbidden = [
        {"target": l.target, "line": l.line, "kind": l.kind, "reason": l.forbidden}
        for l in links if l.forbidden
    ]
    seen: set[str] = set()
    dup_rows = sorted({t for t in table_targets if t in seen or seen.add(t)}, key=sort_key)  # type: ignore[func-returns-value]
    orphans = [n for n in names if n not in set(table_targets)]

    def groups(key) -> list[list[str]]:
        by: dict[object, list[str]] = {}
        for n in names:
            k = key(docs[n])
            if k is not None:
                by.setdefault(k, []).append(n)
        return sorted((sorted(v, key=sort_key) for v in by.values() if len(v) > 1),
                      key=lambda v: sort_key(v[0]))

    shingle_map = {n: shingles(documents[n]) for n in names}
    undefined = [n for n in names if not shingle_map[n]]
    near = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            score = jaccard(shingle_map[a], shingle_map[b])
            if score is not None and score > NEAR_DUP_THRESHOLD:
                near.append({"pair": [a, b], "jaccard": round(score, 3)})
    near.sort(key=lambda d: (-d["jaccard"], d["pair"]))
    ref_a, ref_b = JACCARD_REFERENCE_PAIR
    reference = None
    if ref_a in shingle_map and ref_b in shingle_map:
        raw = jaccard(shingle_map[ref_a], shingle_map[ref_b])
        reference = round(raw, 3) if raw is not None else None

    index_text = documents.get(INDEX_NAME, "")
    stale = [c for c in ("(§9)", "(§10)") if c in index_text]
    return Report(
        total_files=len(documents),
        indexed_table_unique=len(set(table_targets)),
        orphans=orphans,
        unclassified=unclassified,
        sections=sections,
        links_total=len(links),
        links_table=sum(1 for l in links if l.kind == "tableau"),
        links_renvoi=sum(1 for l in links if l.kind == "renvoi"),
        broken=broken,
        forbidden_links=forbidden,
        duplicate_table_rows=dup_rows,
        exact_duplicates=groups(lambda d: d.sha256),
        h1_duplicates=groups(lambda d: d.h1),
        near_duplicates=near,
        jaccard_undefined=undefined,
        jaccard_reference=reference,
        h1_errors=sorted((e for n in names for e in h1_errors(n, documents[n]))),
        themes={t: theme_members(names, t) for t in THEMES},
        h1_alerts=h1_theme_alerts(documents),
        v1_v2_missing=sorted({f for pair in V1_V2_PAIRS for f in pair[:2]
                               if f not in documents}, key=sort_key),
        stale_section_citations=stale,
    )


# --- Rendu déterministe (mémoire seulement) -------------------------------

def render_index(documents: dict[str, str], timestamp: str,
                 report: Report | None = None) -> str:
    """Rendu v3 déterministe ; fail-closed si non classé / H1 invalide."""
    if report is None:
        report = analyze(documents)
    problems = report.unclassified + report.h1_errors + report.v1_v2_missing
    if problems:
        raise ValueError("rendu refusé (abort) : " + "; ".join(problems))
    names = sorted((n for n in documents if n != INDEX_NAME), key=sort_key)
    docs = {n: make_document(n, documents[n]) for n in names}
    out = [
        "# Index — docs/catalogue/ (YourCut)",
        "",
        f"- Instantané : **{timestamp}** — **{len(names)} documents `.md`** "
        f"indexés ci-dessous (+ ce fichier `INDEX.md` = {len(names) + 1}).",
        "- Périmètre : `docs/catalogue/*.md` uniquement (liens relatifs).",
        f"- Correspondance des sections : {RENUMBERING}.",
        "- Généré en dry-run par `yourcut/catalogue/index_generator/` ; "
        "installation seulement après gel (manifestes A–D).",
        "",
    ]
    for num, title in SECTIONS:
        members = report.sections[num]
        out += [f"## {num}. {title} ({len(members)})", "",
                "| Document | Titre (H1) | Lignes |", "|---|---|---:|"]
        for n in members:
            h1 = (docs[n].h1 or "").replace("|", r"\|")
            out.append(f"| [{n}]({n}) | {h1} | {docs[n].lines} |")
        out.append("")
    out += ["## Doublons, v1/v2 et lectures ensemble", ""]
    if report.exact_duplicates:
        out.append(f"- **Doublons exacts SHA-256** : {report.exact_duplicates}.")
    else:
        out.append(f"- **Aucun doublon exact** : les {len(names)} fichiers ont des "
                   "empreintes SHA-256 toutes différentes.")
    for old, new, label in V1_V2_PAIRS:
        out.append(f"- [{old}]({old}) — **{label}** : lire [{new}]({new}).")
    for theme in THEMES:
        members = report.themes[theme]
        if members:
            liens = ", ".join(f"[{n}]({n})" for n in members)
            out.append(f"- **Thème {theme}** (motifs + inclusions − exclusions) : {liens}.")
    out += ["", "## Non vérifié", "",
            "- Contenu interne des documents non relu : noms, H1, lignes, "
            "liens, empreintes et similarité de surface seulement.",
            "- Avertissements manuels du gabarit de section finale : "
            "propriétaire coordinateur, hors ce prototype.", ""]
    return "\n".join(out)


def checklist_status(report: Report, rendered_ok: bool) -> list[dict]:
    """État des 16 contrôles en dry-run ; le reste = coordinateur/gel."""
    auto = {
        3: not report.unclassified,
        4: not report.broken and not report.forbidden_links,
        5: not report.orphans and not report.duplicate_table_rows,
        10: None,  # diff formule vérifié au rendu ; alertes à disposer
        11: not report.v1_v2_missing and rendered_ok,
        13: report.jaccard_reference == JACCARD_REFERENCE_VALUE,
    }
    return [
        {"controle": label,
         "statut": ("ok" if auto[i] else "echec") if auto.get(i) is not None
                   else "coordinateur/gel (dry-run)"}
        for i, label in enumerate(CHECKLIST_16, 1)
    ]


def dry_run(directory: Path, timestamp: str) -> dict:
    """Mesure lecture seule ; hash INDEX avant/après, aucun écrit."""
    index_path = directory / INDEX_NAME
    hash_before = (hashlib.sha256(index_path.read_bytes()).hexdigest()
                   if index_path.is_file() else None)
    documents = inventory(directory)
    report = analyze(documents)
    rendered_sha, rendered_lines, render_error = None, None, None
    try:
        rendered = render_index(documents, timestamp, report)
        rendered_sha = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
        rendered_lines = rendered.count("\n")
    except ValueError as exc:
        render_error = str(exc)
    hash_after = (hashlib.sha256(index_path.read_bytes()).hexdigest()
                  if index_path.is_file() else None)
    return {
        "timestamp": timestamp,
        "directory": str(directory),
        "index_sha256_before": hash_before,
        "index_sha256_after": hash_after,
        "index_unchanged": hash_before == hash_after,
        "manifest_entries": len(manifest(documents)),
        "rendered_sha256": rendered_sha,
        "rendered_lines": rendered_lines,
        "render_error": render_error,
        "report": report.to_dict(),
        "checklist_16": checklist_status(report, rendered_sha is not None),
    }

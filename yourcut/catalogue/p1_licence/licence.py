"""P1 licence/notices — logique pure (aucune E/S, aucun réseau).

Trois audits, tous fail-closed sur ce qui n'est pas prouvé :

1. **Inventaire notices par crate** : ``Cargo.lock`` ne contient ni
   licence ni copyright. Un paquet n'est donc jamais « vérifié » à
   partir du lock seul : il faut une preuve injectée (champ ``license``
   du ``Cargo.toml`` de la source épinglée, fichiers LICENSE/NOTICE
   présents dans cette source). Les statuts distinguent inventorié /
   licence déclarée / texte de notice présent / source absente, et la
   classification SPDX distingue permissif, exception MPL nommée,
   alternative copyleft non choisie (``MIT OR LGPL…`` : le choix
   permissif doit être documenté, pas supposé) et inconnu.
2. **THIRD-PARTY dans les installeurs** : chaque canal doit mentionner
   le bundle complet ``LICENSE + NOTICE + THIRD-PARTY.md + LICENSES/``.
   Une mention dans un commentaire ou un contrat de stage (nfpm) n'est
   pas une preuve d'embarquement : statut ``contrat_seulement``.
3. **Metainfo honnête** : alpha dit, vente interdite dite, crédit
   présent, base MIT-ou-Apache et polices OFL divulguées, moteurs
   externes en processus séparés, ``project_license`` résumé assumé
   (ses omissions sont un avertissement, jamais masquées), aucune
   affirmation « stable / complet / open source » non qualifiée.

La collecte réelle (lecture du dépôt et du cache Cargo local) vit dans
``collect.py`` ; ici tout est injecté et testable hors-ligne.
"""

from __future__ import annotations

import re
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional, Sequence

__all__ = [
    "ALLOW_PERMISSIVE",
    "BUNDLE",
    "CrateEntry",
    "Finding",
    "LicenceError",
    "audit_installers",
    "audit_metainfo",
    "classify_expression",
    "merge_inventory",
    "parse_cargo_lock",
    "parse_cargo_toml_licence",
    "parse_deny_exceptions",
    "render_notices_inventory",
    "source_label",
    "summarize",
]

# Miroir de l'allow-list des craft/*/deny.toml (politique, pas preuve).
ALLOW_PERMISSIVE = frozenset({
    "MIT", "MIT-0", "Apache-2.0", "Apache-2.0 WITH LLVM-exception",
    "BSD-1-Clause", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib",
    "0BSD", "BSL-1.0", "CC0-1.0", "Unlicense", "Unicode-DFS-2016",
    "Unicode-3.0", "OpenSSL", "OFL-1.1", "Ubuntu-font-1.0", "IJG",
    "CDLA-Permissive-2.0", "NCSA",
})
COPYLEFT = frozenset({
    "GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only",
    "GPL-3.0-or-later", "LGPL-2.1-only", "LGPL-2.1-or-later",
    "LGPL-3.0-only", "LGPL-3.0-or-later", "AGPL-3.0-only",
    "AGPL-3.0-or-later", "MPL-2.0", "EPL-2.0", "EUPL-1.2",
})
BUNDLE = ("LICENSE", "NOTICE", "THIRD-PARTY.md", "LICENSES")

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")
_TOKEN_RE = re.compile(r"\(|\)|[A-Za-z0-9][A-Za-z0-9.\-+]*")


class LicenceError(Exception):
    """Refus typé ; ``code`` est le contrat stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class CrateEntry:
    name: str
    version: str
    source: str                      # brut Cargo.lock ("" = workspace local)
    apps: set = field(default_factory=set)
    licence: Optional[str] = None    # expression déclarée (preuve injectée)
    licence_file: Optional[str] = None
    notice_files: tuple = ()         # fichiers LICENSE/NOTICE de la source
    source_present: bool = False     # source épinglée retrouvée localement

    @property
    def key(self):
        return (self.name, self.version, self.source)

    @property
    def external(self) -> bool:
        return bool(self.source)

    def status(self, exceptions: Mapping = None) -> str:
        """Jamais « vérifié » sans licence déclarée ET texte présent."""
        if not self.external:
            return "workspace_local"
        if not self.source_present:
            return "source_absente_locale"
        if not self.licence and not self.licence_file:
            return "sans_champ_licence"
        cls = classify_expression(self.licence or "", self.name,
                                  exceptions or {})
        if cls in ("copyleft_impose", "inconnu"):
            return cls
        if cls == "alternative_copyleft_non_choisie":
            # Utilisable sous la branche permissive, mais le choix doit
            # être documenté : jamais noyé dans un statut « présent ».
            return "choix_permissif_a_documenter"
        if not self.notice_files:
            return "licence_declaree_sans_texte"
        return "licence_et_texte_presents"


@dataclass(frozen=True)
class Finding:
    level: str      # "erreur" | "avertissement" | "info"
    code: str
    message: str


def source_label(source: str) -> str:
    if not source:
        return "workspace local"
    if source.startswith("registry+"):
        return "crates.io"
    if source.startswith("git+"):
        rest = source[4:]
        repo, _, query = rest.partition("?")
        rev = ""
        for part in query.split("&"):
            if part.startswith("rev="):
                rev = part[4:]
        if not rev and "#" in query:
            rev = query.rsplit("#", 1)[1]
        return f"git {repo}@{rev[:12]}" if rev else f"git {repo}"
    return source


def parse_cargo_lock(text: str, app: str) -> list:
    """Entrées d'un Cargo.lock. Le lock ne prouve aucune licence."""
    try:
        data = tomllib.loads(text)
    except Exception as exc:
        raise LicenceError("lock_illisible", f"Cargo.lock {app}: {exc}")
    out = []
    for pkg in data.get("package", []):
        name, version = pkg.get("name"), pkg.get("version")
        if not isinstance(name, str) or not _NAME_RE.match(name) \
                or not isinstance(version, str) or not version:
            raise LicenceError("lock_illisible",
                               f"paquet sans nom/version dans {app}")
        out.append(CrateEntry(name=name, version=version,
                              source=pkg.get("source") or "",
                              apps={app}))
    return out


def merge_inventory(groups: Iterable[Sequence[CrateEntry]]) -> list:
    """Fusionne les locks : même (nom, version, source) = une ligne."""
    merged = {}
    for group in groups:
        for entry in group:
            cur = merged.get(entry.key)
            if cur is None:
                merged[entry.key] = CrateEntry(
                    entry.name, entry.version, entry.source,
                    set(entry.apps), entry.licence, entry.licence_file,
                    tuple(entry.notice_files), entry.source_present)
            else:
                cur.apps |= entry.apps
                # Une preuve contradictoire n'écrase jamais en silence.
                for attr in ("licence", "licence_file"):
                    new, old = getattr(entry, attr), getattr(cur, attr)
                    if new and old and new != old:
                        raise LicenceError(
                            "preuve_contradictoire",
                            f"{entry.name} {entry.version}: {attr} "
                            f"{old!r} != {new!r}")
                    if new:
                        setattr(cur, attr, new)
                cur.notice_files = tuple(sorted(
                    set(cur.notice_files) | set(entry.notice_files)))
                cur.source_present = cur.source_present or entry.source_present
    return sorted(merged.values(),
                  key=lambda e: (e.name.lower(), e.version, e.source))


def parse_cargo_toml_licence(text: str,
                             workspace_licence: Optional[str] = None) -> dict:
    """Champ licence d'un Cargo.toml de crate (héritage workspace inclus).

    ``license.workspace = true`` sans ``workspace_licence`` fourni rend
    ``{"licence": None, "heritee_non_resolue": True}`` : jamais deviné.
    """
    try:
        pkg = tomllib.loads(text).get("package", {})
    except Exception as exc:
        raise LicenceError("cargo_toml_illisible", str(exc))
    out = {"licence": None, "licence_file": None,
           "heritee_non_resolue": False, "name": pkg.get("name")}
    for key, dest in (("license", "licence"), ("license-file", "licence_file")):
        value = pkg.get(key)
        if isinstance(value, str) and value.strip():
            out[dest] = value.strip()
        elif isinstance(value, dict) and value.get("workspace") is True:
            if key == "license" and workspace_licence:
                out[dest] = workspace_licence
            else:
                out["heritee_non_resolue"] = True
    return out


def parse_deny_exceptions(text: str) -> dict:
    """Exceptions nommées d'un deny.toml : {crate: {licences tolérées}}."""
    try:
        data = tomllib.loads(text)
    except Exception as exc:
        raise LicenceError("deny_illisible", str(exc))
    out = {}
    for exc in data.get("licenses", {}).get("exceptions", []):
        name = exc.get("crate") or exc.get("name")
        allow = exc.get("allow") or []
        if isinstance(name, str) and allow:
            out.setdefault(name, set()).update(
                a for a in allow if isinstance(a, str))
    return out


def _tokens(expression: str) -> list:
    # Séparateur historique crates.io "MIT/Apache-2.0" = OR.
    expr = expression.replace("/", " OR ")
    tokens, pos = [], 0
    for m in _TOKEN_RE.finditer(expr):
        if expr[pos:m.start()].strip():
            raise LicenceError("expression_illisible", expression)
        tokens.append(m.group(0))
        pos = m.end()
    if expr[pos:].strip() or not tokens:
        raise LicenceError("expression_illisible", expression)
    return tokens


def classify_expression(expression: str, crate: str = "",
                        exceptions: Mapping = None) -> str:
    """permissif | exception_nommee | alternative_copyleft_non_choisie |
    copyleft_impose | inconnu.

    Sémantique SPDX simplifiée mais prudente : un ``OR`` avec une branche
    permissive complète est utilisable sous cette branche (le choix doit
    être documenté si l'autre branche est copyleft) ; un ``AND`` exige
    que chaque terme soit permissif ou exception nommée pour ce crate.
    """
    exceptions = exceptions or {}
    if not expression or not expression.strip():
        return "inconnu"
    try:
        tokens = _tokens(expression)
    except LicenceError:
        return "inconnu"
    # Découpe en alternatives OR de niveau supérieur.
    alternatives, depth, current = [], 0, []
    for tok in tokens:
        if tok == "(":
            depth += 1
        elif tok == ")":
            depth -= 1
            if depth < 0:
                return "inconnu"
        if tok == "OR" and depth == 0:
            alternatives.append(current)
            current = []
        else:
            current.append(tok)
    if depth != 0:
        return "inconnu"
    alternatives.append(current)
    if any(not alt for alt in alternatives):
        return "inconnu"          # "MIT OR", "OR MIT" : fail-closed

    def term_status(terms):
        """Statut d'une conjonction (termes reliés par AND/WITH)."""
        licences, i = [], 0
        while i < len(terms):
            tok = terms[i]
            if tok in ("(", ")", "AND"):
                i += 1
            elif tok == "WITH":
                if not licences or i + 1 >= len(terms):
                    return "inconnu"
                licences[-1] = f"{licences[-1]} WITH {terms[i + 1]}"
                i += 2
            elif tok == "OR":      # OR parenthésé : traité prudemment
                return "groupe_or"
            else:
                licences.append(tok)
                i += 1
        if not licences:
            return "inconnu"
        named = exceptions.get(crate, set())
        if all(l in ALLOW_PERMISSIVE for l in licences):
            return "permissif"
        if all(l in ALLOW_PERMISSIVE or l in named for l in licences) \
                and any(l in named for l in licences):
            return "exception_nommee"
        if any(l in COPYLEFT for l in licences):
            return "copyleft_impose"
        return "inconnu"

    statuses = []
    for alt in alternatives:
        st = term_status(alt)
        if st == "groupe_or":
            # "(MIT OR Apache-2.0) AND Unicode-3.0" : chaque licence du
            # groupe doit être permissive/exception, sinon inconnu.
            inner = [t for t in alt if t not in ("(", ")", "AND", "OR")]
            named = exceptions.get(crate, set())
            if inner and all(t in ALLOW_PERMISSIVE or t in named
                             for t in inner):
                st = "permissif" if all(t in ALLOW_PERMISSIVE
                                        for t in inner) \
                    else "exception_nommee"
            elif any(t in COPYLEFT for t in inner):
                st = "alternative_copyleft_non_choisie"
            else:
                st = "inconnu"
        statuses.append(st)
    if "permissif" in statuses:
        if any(s in ("copyleft_impose",) for s in statuses):
            return "alternative_copyleft_non_choisie"
        return "permissif"
    if "exception_nommee" in statuses:
        return "exception_nommee"
    if "alternative_copyleft_non_choisie" in statuses:
        return "alternative_copyleft_non_choisie"
    if "copyleft_impose" in statuses:
        return "copyleft_impose"
    return "inconnu"


def summarize(entries: Sequence[CrateEntry],
              exceptions: Mapping = None) -> dict:
    external = [e for e in entries if e.external]
    by_status, by_class, by_source = {}, {}, {}
    for e in external:
        by_status[e.status(exceptions)] = \
            by_status.get(e.status(exceptions), 0) + 1
        cls = classify_expression(e.licence or "", e.name,
                                  exceptions or {}) if e.licence \
            else "sans_expression"
        by_class[cls] = by_class.get(cls, 0) + 1
        by_source[source_label(e.source)] = \
            by_source.get(source_label(e.source), 0) + 1
    names = {}
    for e in external:
        names.setdefault(e.name, set()).add(e.version)
    return {
        "externes_uniques": len(external),
        "workspace_local": len(entries) - len(external),
        "par_statut": dict(sorted(by_status.items())),
        "par_classe": dict(sorted(by_class.items())),
        "par_source": dict(sorted(by_source.items())),
        "noms_multi_versions": sum(1 for v in names.values() if len(v) > 1),
    }


def render_notices_inventory(entries: Sequence[CrateEntry],
                             exceptions: Mapping = None,
                             generated: str = "") -> str:
    """Inventaire notices par crate, déterministe, limites en tête."""
    external = [e for e in entries if e.external]
    summary = summarize(entries, exceptions)
    lines = [
        "# Inventaire notices par crate — YourCut AI by Quantum",
        "",
        f"Généré le {generated} par `yourcut/catalogue/p1_licence/` "
        "(collecte locale hors-ligne : Cargo.lock des 3 apps + sources "
        "épinglées du cache Cargo). Ne pas éditer à la main.",
        "",
        "## Ce que cet inventaire prouve — et ne prouve pas",
        "",
        "- `Cargo.lock` donne noms/versions/sources, **pas** les licences.",
        "- La colonne Licence est le champ `license` déclaré par la "
        "source épinglée retrouvée localement ; `—` = source absente du "
        "cache local ou champ manquant, **jamais** une licence devinée.",
        "- `licence_et_texte_presents` = expression déclarée permissive "
        "(ou exception nommée) ET au moins un fichier LICENSE/NOTICE "
        "dans la source. Ce n'est ni un avis juridique, ni la preuve "
        "que le texte couvre chaque fichier du crate, ni un "
        "`cargo deny` vert.",
        "- Le lock couvre toutes cibles/features/dev/build : sur-"
        "ensemble d'un binaire donné, pas son contenu exact.",
        "- Avant release binaire publique : `scripts/licences.sh` "
        "(cargo-deny) vert sur les 3 apps, notices par paquet "
        "embarquées (type `cargo about`), contenu réel de l'artefact "
        "listé. Voir `docs/catalogue/p1-licence.md`.",
        "",
        f"Externes uniques : {summary['externes_uniques']} ; "
        f"workspace local exclu : {summary['workspace_local']} ; "
        f"noms en plusieurs versions : {summary['noms_multi_versions']}.",
        "",
        "| Statut | Crates |",
        "|---|---:|",
    ]
    for status, count in summary["par_statut"].items():
        lines.append(f"| {status} | {count} |")
    lines += ["", "| Crate | Version | Source | Apps | Licence déclarée "
              "| Classe | Textes dans la source | Statut |",
              "|---|---|---|---|---|---|---|---|"]
    for e in external:
        cls = classify_expression(e.licence or "", e.name,
                                  exceptions or {}) if e.licence \
            else "sans_expression"
        lines.append(
            f"| {e.name} | {e.version} | {source_label(e.source)} | "
            f"{', '.join(sorted(e.apps))} | {e.licence or '—'} | {cls} | "
            f"{', '.join(e.notice_files) or '—'} | "
            f"{e.status(exceptions)} |")
    lines.append("")
    return "\n".join(lines)


# --- Installeurs -----------------------------------------------------------

# Canaux attendus : nom -> (jetons requis, marqueurs d'action réelle).
# Une simple mention en commentaire ne suffit pas pour les scripts
# d'action ; nfpm n'a pas de script de stage : contrat seulement.
_CHANNEL_ACTION = {
    "linux_tarball": ("cp ", "install "),
    "flatpak": ("install ", "cp "),
    "macos_dmg": ("cp ", "ditto"),
    "windows_msi": ("Copy-Item", "File Id"),
    "linux_nfpm": (),          # pas d'action possible dans le manifeste
}


def audit_installers(scripts: Mapping) -> list:
    """scripts : {canal: texte}. Retourne un Finding par écart + infos.

    Statuts émis en ``info`` : ``bundle_embarque_par_script`` (jetons +
    action), ``contrat_seulement`` (jetons sans action, ex. nfpm).
    """
    findings = []
    for channel in sorted(_CHANNEL_ACTION):
        text = scripts.get(channel)
        if text is None:
            findings.append(Finding(
                "erreur", "canal_absent",
                f"{channel}: aucun script/manifeste fourni à l'audit"))
            continue
        missing = [tok for tok in BUNDLE if tok not in text]
        if missing:
            findings.append(Finding(
                "erreur", "bundle_incomplet",
                f"{channel}: bundle licence incomplet, manquent "
                + ", ".join(missing)))
            continue
        actions = _CHANNEL_ACTION[channel]
        # L'action doit toucher le bundle, pas seulement exister.
        action_lines = [ln for ln in text.splitlines()
                        if any(a in ln for a in actions)
                        and any(tok in ln for tok in BUNDLE)
                        and not ln.strip().startswith(("#", "//"))]
        if action_lines:
            findings.append(Finding(
                "info", "bundle_embarque_par_script",
                f"{channel}: {len(action_lines)} ligne(s) d'action "
                "copient/installent le bundle (preuve script, pas "
                "preuve artefact)"))
        else:
            findings.append(Finding(
                "avertissement", "contrat_seulement",
                f"{channel}: bundle mentionné sans action de copie "
                "dans ce fichier — contrat à prouver par le listing "
                "réel de l'artefact, pas un embarquement prouvé"))
    for channel in sorted(set(scripts) - set(_CHANNEL_ACTION)):
        findings.append(Finding(
            "avertissement", "canal_inconnu",
            f"{channel}: canal non référencé, non audité"))
    return findings


# --- Metainfo AppStream ----------------------------------------------------

_DISHONEST = (
    (r"\bstable\b", "« stable » alors que le produit est alpha"),
    (r"\bcomplet\b|\bcomplete\b", "« complet » non prouvé"),
    (r"open[ -]source", "« open source » non qualifié : la licence "
     "YourCut est source-available sans vente, pas OSI"),
    (r"\bgratuit pour toujours\b|\bfree forever\b",
     "promesse perpétuelle non tenue par les textes"),
)


def audit_metainfo(xml_text: str, identity_licence: str = "") -> list:
    """Honnêteté d'une fiche metainfo ; les omissions sont dites."""
    findings = []

    def err(code, msg):
        findings.append(Finding("erreur", code, msg))

    def warn(code, msg):
        findings.append(Finding("avertissement", code, msg))

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return [Finding("erreur", "metainfo_illisible", str(exc))]

    def text(tag):
        el = root.find(tag)
        return (el.text or "").strip() if el is not None else ""

    project = text("project_license")
    metadata = text("metadata_license")
    summary = text("summary").lower()
    description = " ".join(
        "".join(p.itertext()) for p in root.findall("./description/p"))
    low = description.lower()

    if not project:
        err("project_license_absent", "project_license manquant")
    if identity_licence and project != identity_licence:
        err("project_license_incoherent",
            f"project_license {project!r} != identity {identity_licence!r}")
    if "LicenseRef-YourCut" not in project:
        err("licence_yourcut_absente",
            "project_license sans LicenseRef YourCut (vente interdite)")
    if "Apache-2.0" not in project:
        warn("apache_absent_expression",
             "base Craft choisie Apache-2.0 absente de l'expression")
    # Omissions connues d'une expression résumée : à divulguer, pas cacher.
    for token, label in (("MIT", "alternative MIT de la base Craft"),
                         ("OFL-1.1", "polices OFL-1.1"),
                         ("MPL-2.0", "exceptions MPL-2.0 (symphonia…)")):
        if token not in project:
            warn("expression_resumee",
                 f"project_license résumé : {label} non listée dans "
                 "l'expression — acceptable seulement si la description "
                 "et les notices embarquées la divulguent")
    if metadata == "CC0-1.0":
        warn("metadata_cc0",
             "metadata_license CC0-1.0 ne couvre que les métadonnées, "
             "pas le logiciel ni les captures : décision à assumer")
    elif not metadata:
        warn("metadata_license_absent", "metadata_license manquant")

    if "alpha" not in summary:
        err("alpha_non_dit", "le résumé ne dit pas alpha")
    checks = (
        ("vente du logiciel est interdite", "vente_interdite_non_dite",
         "la description ne dit pas la vente interdite"),
        ("based on yourcut ai by quantum, created by nlox",
         "credit_absent", "crédit obligatoire absent de la description"),
        ("mit ou apache-2.0", "base_non_divulguee",
         "base reprise MIT ou Apache-2.0 non divulguée"),
        ("ofl-1.1", "polices_non_divulguees",
         "polices OFL-1.1 non divulguées"),
        ("processus séparés", "moteurs_non_divulgues",
         "moteurs externes en processus séparés non divulgués"),
        ("aucun filigrane", "videos_non_dites",
         "monétisation/filigrane des vidéos non dits"),
    )
    for needle, code, msg in checks:
        if needle not in low:
            err(code, msg)
    # Négations honnêtes retirées avant le scan (« pas encore de
    # version stable », « fonctions incomplètes » ne sont pas des
    # affirmations de stabilité/complétude).
    scrubbed = re.sub(
        r"pas encore (de version )?stable|non stable|incompl[èe]tes?",
        "", low)
    for pattern, msg in _DISHONEST:
        if re.search(pattern, scrubbed) or re.search(pattern, summary):
            err("affirmation_deshonnete", msg)

    rating = root.find("content_rating")
    if rating is not None and len(rating) == 0:
        err("content_rating_vide",
            "content_rating vide : le remplir (OARS) ou le retirer")
    for shot in root.findall("./screenshots/screenshot"):
        if not (shot.findtext("image") or "").strip():
            err("screenshot_vide", "screenshot sans image réelle")
    releases = root.findall("./releases/release")
    if not releases:
        warn("sans_release", "aucune release déclarée")
    for rel in releases:
        if rel.get("type") not in (None, "development") \
                and "alpha" in summary:
            err("release_non_alpha",
                f"release {rel.get('version')} type={rel.get('type')} "
                "alors que le résumé dit alpha")
    if not findings:
        findings.append(Finding("info", "metainfo_honnete",
                                "aucun écart détecté"))
    return findings

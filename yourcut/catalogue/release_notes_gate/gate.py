"""Garde de publication des notes de release YourCut — logique pure.

Prototype né d'un incident réel : la pré-release v0.1.0-test a été
publiée avec le modèle brut à placeholders, et le brouillon corrigé
(``docs/catalogue/release-notes-v010-test.md``) annonce encore un MSI
Windows sans nom d'asset exact, sans empreinte SHA256 sourcée et sans
run d'origine (voir ``docs/catalogue/preuve-msi-windows.md``).
``scripts/release-notes.py`` génère des notes propres, mais son
``--check`` ne contrôle ni le SHA par asset annoncé, ni le triplet
nom/hash/run du MSI, ni les surpromesses de licence. Ce module est la
garde manquante : il lit un texte de notes et refuse la publication
tant qu'un contrôle bloquant échoue.

Logique pure : aucune lecture de fichier, aucun réseau, aucune
publication. ``evaluate_release_notes(texte)`` renvoie un
``GateResult`` ; ``ok`` vaut ``False`` dès qu'il y a une erreur.
Le CLI (``__main__``) n'est qu'un habillage de lecture/affichage.

Règles bloquantes (codes d'erreur) :
- ``PLACEHOLDER`` : ``<...>``, ``{{...}}``, ``${...}``, ``%VAR%``,
  TODO/TBD/FIXME/XXX, « à recopier / à compléter / à renseigner… »,
  empreinte « à venir ». Un champ à recopier n'est pas publiable.
- ``SHA_MANQUANT`` : tout asset annoncé (nom de fichier .tar.gz,
  .dmg, .msi, .mp4, .zip, .exe, .AppImage, .deb, .rpm, .pkg) doit
  porter une empreinte SHA256 complète (64 hex) sur la même ligne
  (ligne de tableau ou ligne ``<hash>  <asset>`` de SHA256SUMS).
  Un asset dit explicitement absent n'est pas « annoncé ».
- ``MSI_NOM_MANQUANT`` / ``MSI_SHA_MANQUANT`` / ``MSI_RUN_MANQUANT`` :
  si un MSI / installeur Windows est annoncé présent, il faut le nom
  exact de l'asset .msi (avec version), son empreinte SHA256 et le
  run d'origine (URL GitHub Actions ``.../actions/runs/<id>`` ou
  « run <id> »). « Build prouvé côté coordinateur » sans ces trois
  éléments ne suffit pas : la preuve doit être dans les notes.
- ``ALPHA_ABSENT`` / ``NON_SIGNE_ABSENT`` / ``STABLE_SURPROMIS`` :
  le statut alpha et le caractère non signé doivent être dits ;
  présenter la version comme stable (sans négation) est refusé.
- ``LICENCE_SURPROMESSE`` : les notes ne doivent pas promettre plus
  que la licence source-available permanente de YourCut : pas
  d'« open source » / « logiciel libre » affirmatif pour YourCut,
  pas de vente/revente du logiciel autorisée, pas de domaine
  public / « sans restriction », pas de redistribution payante.
  Les formulations niées (« ce n'est pas une licence open source »,
  « vendre le logiciel est interdit ») et les mentions de la base
  Craft / des moteurs externes (MIT/Apache-2.0 d'origine) passent.
- ``LICENCE_MENTION_ERRONEE`` : crédit/filigrane présenté comme
  obligatoire dans les vidéos, ou monétisation des vidéos présentée
  comme interdite — l'inverse de la licence (mention dans le
  logiciel seulement, vidéos monétisables).

Non bloquant (``warnings``) : licence absente des notes, ou licence
mentionnée sans « source-available ». L'honnêteté « non vérifié »
(lancement réel, appareil) n'est jamais refusée : seule l'absence
d'une preuve exigible (hash, nom, run) bloque.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

SHA256_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
ASSET_RE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._+-]*\.(?:tar\.gz|dmg|msi|mp4|zip|exe|AppImage|deb|rpm|pkg)\b"
)
RUN_URL_RE = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/actions/runs/\d+")
RUN_ID_RE = re.compile(
    r"\brun(?:\s+ci|\s+github(?:\s+actions)?)?\s*[:#n°]*\s*\d{6,}\b",
    re.IGNORECASE,
)
ANGLE_PLACEHOLDER_RE = re.compile(r"<[^<>\n]{1,80}>")
OTHER_PLACEHOLDER_RES = (
    re.compile(r"\{\{[^}\n]+\}\}"),
    re.compile(r"\$\{[^}\n]+\}"),
    re.compile(r"%[A-Z][A-Z0-9_]{2,}%"),
    re.compile(r"\b(?:TODO|TBD|FIXME)\b"),
    re.compile(r"\bXXX+\b", re.IGNORECASE),
    re.compile(r"\bplaceholder\b", re.IGNORECASE),
)
# Formulations « champ pas encore rempli » (texte normalisé sans accents).
INCOMPLETE_RE = re.compile(
    r"\ba (?:recopier|completer|renseigner|remplir|inserer|fournir)\b"
    r"|\b(?:empreinte|sha256|hash|lien|run) a venir\b"
)
ABSENT_MARKERS = (
    "absent", "non inclus", "pas inclus", "retire", "aucun installeur",
    "pas de msi", "aucun msi", "msi reporte", "en debug",
)
MSI_PRESENT_MARKERS = (
    "non signe", "smartscreen", "telecharger", "present", "disponible",
    "inclus", "asset", "installeur", "windows x86", "authenticode",
    "executer quand meme",
)
EXTERNAL_BASE_MARKERS = (
    "base craft", "moteurs externes", "moteur externe", "filmcraft",
    "effectcraft", "soundcraft", "craft-libs", "d'origine",
)


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    line: int | None = None
    excerpt: str = ""


@dataclass(frozen=True)
class GateResult:
    errors: tuple[Issue, ...]
    warnings: tuple[Issue, ...] = ()

    @property
    def ok(self) -> bool:
        """True seulement si la publication n'est pas refusée."""
        return not self.errors

    def codes(self) -> tuple[str, ...]:
        return tuple(issue.code for issue in self.errors)


def _normalize(text: str) -> str:
    """Minuscules sans accents, pour comparer les formulations FR."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _excerpt(line: str) -> str:
    return line.strip()[:160]


def _check_placeholders(lines: list[str], errors: list[Issue]) -> None:
    for number, line in enumerate(lines, start=1):
        for match in ANGLE_PLACEHOLDER_RE.finditer(line):
            content = match.group(0)[1:-1].strip()
            # Autoliens et courriels ne sont pas des placeholders.
            if content.startswith(("http://", "https://")) or (
                "@" in content and "." in content and " " not in content
            ):
                continue
            errors.append(Issue(
                "PLACEHOLDER",
                f"placeholder {match.group(0)!r} encore présent : "
                "remplacer par la valeur réelle ou ne pas publier",
                number, _excerpt(line)))
        for pattern in OTHER_PLACEHOLDER_RES:
            match = pattern.search(line)
            if match:
                errors.append(Issue(
                    "PLACEHOLDER",
                    f"marqueur d'inachèvement {match.group(0)!r} encore présent",
                    number, _excerpt(line)))
        if INCOMPLETE_RE.search(_normalize(line)):
            errors.append(Issue(
                "PLACEHOLDER",
                "champ annoncé « à recopier/compléter/renseigner » ou "
                "« à venir » : notes incomplètes, publication refusée",
                number, _excerpt(line)))


def _is_absent_context(normalized_line: str) -> bool:
    return any(marker in normalized_line for marker in ABSENT_MARKERS)


def _check_assets(
    lines: list[str], errors: list[Issue]
) -> dict[str, int]:
    """SHA par asset annoncé ; renvoie {asset: première ligne annoncée}."""
    announced: dict[str, int] = {}
    hashed: set[str] = set()
    for number, line in enumerate(lines, start=1):
        assets = ASSET_RE.findall(line)
        if not assets:
            continue
        if SHA256_RE.search(line):
            hashed.update(assets)
        if _is_absent_context(_normalize(line)):
            continue
        for asset in assets:
            announced.setdefault(asset, number)
    for asset, number in announced.items():
        if asset not in hashed:
            errors.append(Issue(
                "SHA_MANQUANT",
                f"asset annoncé {asset!r} sans empreinte SHA256 complète "
                "(64 hex) sur sa ligne de tableau ou sa ligne SHA256SUMS",
                number, _excerpt(lines[number - 1])))
    return announced


def _msi_announced(lines: list[str]) -> int | None:
    """Ligne annonçant un MSI/installeur Windows présent, si elle existe."""
    candidates: list[int] = []
    for number, line in enumerate(lines, start=1):
        normalized = _normalize(line)
        mentions_msi = re.search(r"\bmsi\b", normalized) is not None
        mentions_windows_installer = "windows" in normalized and any(
            marker in normalized
            for marker in ("installeur", "non signe", "smartscreen", "msi")
        )
        if not (mentions_msi or mentions_windows_installer):
            continue
        if _is_absent_context(normalized):
            continue
        # Une simple mention « installation du MSI non vérifiée » ne
        # promet pas l'asset ; il faut un marqueur de présence.
        if any(marker in normalized for marker in MSI_PRESENT_MARKERS):
            candidates.append(number)
    if not candidates:
        return None
    # Préférer une ligne d'annonce forte (plateforme, titre
    # d'installeurs, SmartScreen) à une simple mention de preuve.
    for number in candidates:
        normalized = _normalize(lines[number - 1])
        if any(marker in normalized for marker in
               ("windows x86", "installeurs", "smartscreen")):
            return number
    return candidates[0]


def _check_msi(lines: list[str], text: str, errors: list[Issue]) -> None:
    announced_at = _msi_announced(lines)
    if announced_at is None:
        return
    excerpt = _excerpt(lines[announced_at - 1])
    msi_assets = [
        asset for asset in ASSET_RE.findall(text)
        if asset.lower().endswith(".msi")
    ]
    exact_names = [
        name for name in msi_assets if re.search(r"\d+\.\d+", name)
    ]
    if not exact_names:
        errors.append(Issue(
            "MSI_NOM_MANQUANT",
            "MSI Windows annoncé sans nom exact d'asset .msi versionné "
            "(ex. yourcut-<version>-windows-x86_64-non-signe.msi avec la "
            "vraie version) : recopier le nom de l'asset réel",
            announced_at, excerpt))
    msi_hashed = any(
        SHA256_RE.search(line)
        and (
            any(name in line for name in exact_names)
            or re.search(r"\bmsi\b", _normalize(line))
        )
        for line in lines
    )
    if not msi_hashed:
        errors.append(Issue(
            "MSI_SHA_MANQUANT",
            "MSI Windows annoncé sans empreinte SHA256 complète : "
            "recopier l'empreinte de l'asset réel et de son SHA256SUMS, "
            "ne jamais l'inventer",
            announced_at, excerpt))
    if not (RUN_URL_RE.search(text) or RUN_ID_RE.search(text)):
        errors.append(Issue(
            "MSI_RUN_MANQUANT",
            "MSI Windows annoncé sans run d'origine (URL GitHub Actions "
            ".../actions/runs/<id> ou « run <id> ») : consigner le run "
            "qui a produit l'asset",
            announced_at, excerpt))


def _check_alpha_unsigned(text: str, errors: list[Issue]) -> None:
    normalized = _normalize(text)
    if not re.search(r"\balpha\b", normalized):
        errors.append(Issue(
            "ALPHA_ABSENT",
            "le statut alpha n'est pas dit dans les notes"))
    if not re.search(
        r"non[-\s]sign|unsigned|sans signature|aucune signature|ni signature",
        normalized,
    ):
        errors.append(Issue(
            "NON_SIGNE_ABSENT",
            "le caractère non signé des installeurs n'est pas dit"))
    for fragment in re.split(r"[.\n;]", normalized):
        match = re.search(r"version stable|release stable", fragment)
        if match and not re.search(
            r"\b(pas|non|aucune|aucun|jamais|n'est)\b",
            fragment[: match.start() + 20],
        ):
            errors.append(Issue(
                "STABLE_SURPROMIS",
                "la version est présentée comme stable alors que "
                "c'est une alpha de test",
                None, fragment.strip()[:160]))
            break


def _negated_before(fragment: str, start: int, window: int = 60) -> bool:
    before = fragment[max(0, start - window):start]
    return re.search(
        r"\b(pas|non|jamais|aucunement|aucune|aucun|n'est|ne)\b", before
    ) is not None


def _check_licence(lines: list[str], errors: list[Issue],
                   warnings: list[Issue]) -> None:
    normalized_text = _normalize("\n".join(lines))
    if "licence" not in normalized_text and "license" not in normalized_text:
        warnings.append(Issue(
            "LICENCE_ABSENTE",
            "aucune mention de licence dans les notes (non bloquant, "
            "mais la licence source-available devrait y figurer)"))
    elif "source-available" not in normalized_text and \
            "source available" not in normalized_text:
        warnings.append(Issue(
            "SOURCE_AVAILABLE_ABSENT",
            "licence mentionnée sans « source-available » (non bloquant)"))

    overpromise_patterns = (
        (re.compile(r"open[-\s]source|logiciel libre\b|licence libre\b|free software"),
         "YourCut présenté comme open source / logiciel libre, alors que "
         "la licence est source-available permanente (pas OSI)"),
        (re.compile(r"domaine public|\bcc0\b|sans aucune restriction|"
                    r"aucune restriction|faites-en ce que vous voulez|"
                    r"tous droits cedes"),
         "droits présentés comme illimités, au-delà de la licence"),
        (re.compile(r"(?:vous pouvez|il est permis de|droit de|autorise[es]? a|"
                    r"libre de)\s+(?:\w+\s+){0,3}?"
                    r"(?:vendre|revendre|commercialiser)\b[^.]{0,60}?"
                    r"(?:logiciel|yourcut|version|fork|produit)"),
         "vente du logiciel présentée comme autorisée, alors qu'elle "
         "est interdite pour toujours, fork et renommage compris"),
        (re.compile(r"vente (?:du logiciel|de yourcut)[^.]{0,40}?"
                    r"(?:autorisee|permise)"),
         "vente du logiciel présentée comme autorisée, alors qu'elle "
         "est interdite pour toujours"),
        (re.compile(r"redistribution payante[^.]{0,40}?(?:autorisee|permise)|"
                    r"redistribuer[^.]{0,60}?moyennant paiement"),
         "redistribution payante présentée comme autorisée, au-delà "
         "de la licence (redistribution gratuite seulement)"),
    )
    erroneous_patterns = (
        (re.compile(r"(?:credit|filigrane|mention)[^.]{0,40}?obligatoire"
                    r"[^.]{0,60}?(?:video|contenu exporte)"),
         "crédit/filigrane présenté comme obligatoire dans les vidéos, "
         "alors que la mention n'est exigée que dans le logiciel"),
        (re.compile(r"monetis\w*[^.]{0,60}?(?:video)[^.]{0,40}?interdit"),
         "monétisation des vidéos présentée comme interdite, alors "
         "que les vidéos sont à l'utilisateur et monétisables"),
    )

    # Analyse par phrase (texte joint) : une formulation coupée par un
    # retour à la ligne du Markdown reste détectée.
    for sentence in re.finditer(r"[^.;]+", normalized_text):
        fragment = sentence.group(0)
        number = normalized_text.count("\n", 0, sentence.start()) + 1
        line = lines[number - 1] if number <= len(lines) else ""
        if True:
            if any(marker in fragment for marker in EXTERNAL_BASE_MARKERS):
                # Base Craft / moteurs externes : leurs licences
                # d'origine (MIT, Apache-2.0…) ne sont pas une
                # surpromesse sur YourCut lui-même.
                continue
            for pattern, message in overpromise_patterns:
                match = pattern.search(fragment)
                if not match:
                    continue
                # « vous ne pouvez pas vendre » : négation entre le
                # modal et le verbe, ou juste avant l'affirmation.
                if _negated_before(fragment, match.start()) or re.search(
                    r"\b(ne|pas|jamais|interdit\w*)\b",
                    fragment[match.start():match.end()],
                ):
                    continue
                errors.append(Issue(
                    "LICENCE_SURPROMESSE", message, number, _excerpt(line)))
            for pattern, message in erroneous_patterns:
                match = pattern.search(fragment)
                if not match:
                    continue
                if _negated_before(fragment, match.start()) or re.search(
                    r"\b(aucun|aucune|pas|non|sans)\b",
                    fragment[max(0, match.start() - 30):match.end()],
                ):
                    continue
                errors.append(Issue(
                    "LICENCE_MENTION_ERRONEE", message, number,
                    _excerpt(line)))


def evaluate_release_notes(text: str) -> GateResult:
    """Évalue des notes de release ; ``result.ok`` autorise ou refuse."""
    lines = text.splitlines()
    errors: list[Issue] = []
    warnings: list[Issue] = []
    _check_placeholders(lines, errors)
    _check_assets(lines, errors)
    _check_msi(lines, text, errors)
    _check_alpha_unsigned(text, errors)
    _check_licence(lines, errors, warnings)
    return GateResult(errors=tuple(errors), warnings=tuple(warnings))


def format_report(result: GateResult, source: str = "notes") -> str:
    """Rapport lisible : verdict, refus motivés, avertissements."""
    if result.ok:
        verdict = f"OK {source} : publication non refusée par la garde."
    else:
        verdict = (
            f"REFUS {source} : publication refusée "
            f"({len(result.errors)} erreur(s) bloquante(s))."
        )
    out = [verdict]
    for issue in result.errors:
        where = f" ligne {issue.line}" if issue.line else ""
        out.append(f"- [{issue.code}]{where} : {issue.message}")
        if issue.excerpt:
            out.append(f"    > {issue.excerpt}")
    for issue in result.warnings:
        out.append(f"- avertissement [{issue.code}] : {issue.message}")
    return "\n".join(out)

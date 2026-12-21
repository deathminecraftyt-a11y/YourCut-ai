"""Garde metainfo honnête — prototype logique pure, aucune E/S.

Valide une fiche AppStream (texte XML fourni par l'appelant) contre des
faits mesurés fournis explicitement, jamais devinés :

- ``present_licences`` : licences réellement présentes dans le produit
  (ex. d'après l'inventaire P1 : base Craft MIT/Apache-2.0, polices
  OFL-1.1, exceptions MPL-2.0). Chacune doit être divulguée dans la
  partie *visible* de la fiche (``project_license`` ou description) ;
  un commentaire XML ne divulgue rien à l'utilisateur d'un store.
- ``proven_features`` : fonctionnalités prouvées branchées (clés de
  ``FEATURE_PROMISES``). Toute promesse de fonctionnalité non prouvée
  dans le résumé ou la description est refusée (ex. « montage IA
  complet » tant que l'IA n'est pas branchée et prouvée).
- YourCut est source-available (vente interdite), pas open source OSI :
  toute mention « open source / logiciel libre / OSI » appliquée à
  YourCut est refusée ; seule une mention explicitement limitée à la
  base/dépendances tierces passe.
- Captures et URLs au format strict : https, hôte public plausible,
  pas de placeholder/localhost/identifiants, image de capture en
  .png/.jpg/.webp avec légende.

Accepté = aucune erreur. Les avertissements (expression résumée mais
divulguée en description, CC0 métadonnées, gabarit non rendu) sont
dits, jamais masqués. Ce prototype ne remplace ni la validation du
canal (appstreamcli/Flathub…) ni un avis juriste.
"""

from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urlparse

__all__ = [
    "FEATURE_PROMISES", "Finding", "GateResult", "KNOWN_LICENCES",
    "evaluate_metainfo",
]

# Licences que la garde sait reconnaître dans une expression/description.
# Clé = identifiant fourni dans present_licences ; valeur = motifs visibles.
KNOWN_LICENCES = {
    "MIT": (r"\bMIT\b",),
    "Apache-2.0": (r"Apache-2\.0",),
    "OFL-1.1": (r"OFL-1\.1", r"\bOFL\b"),
    "MPL-2.0": (r"MPL-2\.0",),
    "CC0-1.0": (r"CC0-1\.0",),
    "BSD-3-Clause": (r"BSD-3-Clause",),
    "ISC": (r"\bISC\b",),
    "Zlib": (r"\bZlib\b",),
    "Unicode-DFS-2016": (r"Unicode-DFS-2016",),
    "CDLA-Permissive-2.0": (r"CDLA-Permissive-2\.0",),
}

# Promesses de fonctionnalité : clé prouvable -> motifs (texte normalisé
# sans accents, minuscules). Une promesse présente sans la clé dans
# proven_features est une erreur. Les phrases niées/incomplètes
# (« pas encore stable », « fonctions incomplètes », « en cours »)
# ne sont pas des promesses.
FEATURE_PROMISES = {
    "montage_ia_complet": (
        r"montage (ia|par ia|pilote par ia) complet",
        r"studio de montage complet",
        r"montage complet",
        r"complete (ai )?(video )?editor",
        r"full(y)?[- ]featured",
    ),
    "ia_integree": (
        r"\bia integree\b", r"intelligence artificielle integree",
        r"built-in ai", r"ai-powered editing",
        r"montage automatique par ia", r"edition automatique",
    ),
    "stable": (
        r"\bversion stable\b", r"\bstable\b", r"pret pour la production",
        r"production[- ]ready",
    ),
    "tous_formats": (
        r"tous les formats", r"all formats", r"tout format video",
    ),
    "temps_reel": (r"temps reel", r"real[- ]time"),
    "haute_resolution": (r"\b4k\b", r"\b8k\b", r"ultra hd"),
    # « aucun filigrane » est un terme de licence divulgué, pas une
    # fonctionnalité à prouver : hors garde promesses.
    "gratuit_perpetuel": (r"gratuit pour toujours", r"free forever"),
}

# Négations étroites seulement : un « pas » générique laisserait passer
# « Pas de souci : montage IA complet ».
_NEGATION = re.compile(
    r"pas encore|non stable|incomplet\w*|absent\w*|en cours|"
    r"a venir|prevu\w*|bientot|not yet|incomplete|missing|"
    r"coming soon|sans garantie")

_OPEN_SOURCE = re.compile(
    r"open[ -]source|logiciel libre|free software|\bosi\b|\bfoss\b|"
    r"licence libre|librement redistribuable")
# Mention limitée à la base tierce : sujet explicite, pas YourCut.
_BASE_QUALIFIER = re.compile(
    r"\b(base|craft|dependances?|bibliotheques?|polices?|moteurs?|"
    r"composants? tiers|third[- ]party)\b")

_URL_TYPES = {"homepage", "bugtracker", "help", "faq", "donation",
              "translate", "contact", "vcs-browser", "contribute"}
_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
_PLACEHOLDER = re.compile(
    r"@\w+@|\{\{.*?\}\}|<[^>]+>|placeholder|example\.(com|org|net)|"
    r"localhost|127\.0\.0\.1|\.invalid\b|todo|xxx", re.I)
_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9-]+\.)+[a-z]{2,}$")


@dataclass(frozen=True)
class Finding:
    level: str   # "erreur" | "avertissement"
    code: str
    message: str


@dataclass(frozen=True)
class GateResult:
    findings: tuple

    @property
    def accepted(self) -> bool:
        return not any(f.level == "erreur" for f in self.findings)

    @property
    def errors(self) -> tuple:
        return tuple(f for f in self.findings if f.level == "erreur")

    @property
    def warnings(self) -> tuple:
        return tuple(f for f in self.findings
                     if f.level == "avertissement")

    def codes(self) -> set:
        return {f.code for f in self.findings}


def _norm(text: str) -> str:
    """Minuscules sans accents, espaces normalisés (comparaisons FR/EN)."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    plain = "".join(c for c in decomposed
                    if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", plain.lower()).strip()


def _sentences(text: str) -> list:
    return [s for s in re.split(r"[;:\n]|\.\s", _norm(text)) if s.strip()]


def _strict_url(url: str, *, image: bool = False) -> str | None:
    """None si URL stricte OK, sinon raison du refus."""
    if not url or url != url.strip() or " " in url:
        return "URL vide ou avec espaces"
    if _PLACEHOLDER.search(url):
        return "URL placeholder/non rendue"
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return f"scheme {parsed.scheme!r} != https"
    if parsed.username or parsed.password:
        return "identifiants dans l'URL"
    host = (parsed.hostname or "").lower()
    if not _HOST.match(host):
        return f"hôte invalide {host!r}"
    if parsed.port is not None:
        return "port explicite interdit (format strict)"
    if image and not parsed.path.lower().endswith(_IMAGE_EXT):
        return "capture : extension image .png/.jpg/.webp exigée"
    return None


def evaluate_metainfo(xml_text: str, *,
                      present_licences=frozenset(),
                      proven_features=frozenset(),
                      identity_licence: str = "",
                      rendered: bool = False,
                      expect_alpha: bool = True) -> GateResult:
    """Évalue une fiche ; fail-closed sur toute entrée incohérente.

    ``rendered=False`` = gabarit ``.xml.in`` : les ``@VERSION@``/
    ``@DATE@`` de release sont un avertissement, pas une erreur ;
    ``rendered=True`` (fiche soumise à un store) les refuse, comme
    tout placeholder restant.
    """
    findings = []

    def err(code, msg):
        findings.append(Finding("erreur", code, msg))

    def warn(code, msg):
        findings.append(Finding("avertissement", code, msg))

    unknown_present = set(present_licences) - set(KNOWN_LICENCES)
    if unknown_present:
        err("licence_presente_inconnue",
            f"present_licences non reconnues {sorted(unknown_present)} : "
            "la garde ne devine pas leur divulgation")
    unknown_proven = set(proven_features) - set(FEATURE_PROMISES)
    if unknown_proven:
        err("fonction_prouvee_inconnue",
            f"proven_features non reconnues {sorted(unknown_proven)}")

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        err("metainfo_illisible", str(exc))
        return GateResult(tuple(findings))
    if root.tag != "component":
        err("racine_invalide", f"racine {root.tag!r} != component")

    def text(tag):
        el = root.find(tag)
        return (el.text or "").strip() if el is not None else ""

    name, summary = text("name"), text("summary")
    project, metadata = text("project_license"), text("metadata_license")
    description = " ".join(
        "".join(p.itertext()) for p in root.findall("./description/p"))
    visible = f"{name}. {summary}. {description}"
    low_desc, low_visible = _norm(description), _norm(visible)

    for tag, value in (("id", text("id")), ("name", name),
                       ("summary", summary),
                       ("project_license", project),
                       ("metadata_license", metadata),
                       ("description", description)):
        if not value:
            err(f"{tag}_absent", f"{tag} manquant ou vide")
    if summary and len(summary) > 100:
        warn("resume_long", "résumé > 100 caractères (AppStream)")

    # --- Résumé licence complet -------------------------------------
    if project and "LicenseRef-YourCut" not in project:
        err("licence_yourcut_absente",
            "project_license sans LicenseRef YourCut : la licence "
            "source-available sans vente doit y figurer")
    if identity_licence and project != identity_licence:
        err("project_license_incoherent",
            f"project_license {project!r} != identity "
            f"{identity_licence!r}")
    for licence in sorted(set(present_licences) & set(KNOWN_LICENCES)):
        patterns = KNOWN_LICENCES[licence]
        in_expr = any(re.search(p, project) for p in patterns)
        in_desc = any(
            re.search(p, sentence)
            and not re.search(
                r"\b(pas|non|jamais|aucun\w*|sans)\b[^.;:]{0,25}$",
                sentence[:re.search(p, sentence).start()])
            for p in patterns
            for sentence in re.split(r"[;:\n]|\.\s", description)
            if re.search(p, sentence))
        if not in_expr and not in_desc:
            err(f"licence_non_divulguee:{licence}",
                f"{licence} présente dans le produit mais absente de "
                "project_license ET de la description visible "
                "(un commentaire XML ne divulgue rien)")
        elif not in_expr:
            warn(f"expression_resumee:{licence}",
                 f"{licence} divulguée en description seulement, "
                 "absente de project_license (résumé assumé à "
                 "confirmer par le canal visé)")
    # Expression qui déclare une licence absente des faits fournis :
    # sur-déclaration (ou faits incomplets) — refus, pas de devinette.
    for licence, patterns in KNOWN_LICENCES.items():
        if licence in present_licences or licence == "CC0-1.0":
            continue
        if any(re.search(p, project) for p in patterns):
            err(f"licence_surdeclaree:{licence}",
                f"{licence} dans project_license mais pas dans "
                "present_licences : faits à corriger avant soumission")
    if re.search(r"\b(GPL|LGPL|AGPL)-", project):
        err("copyleft_dans_expression",
            "copyleft dans project_license : incompatible avec le "
            "résumé source-available annoncé, à trancher hors garde")

    # Divulgations licence YourCut obligatoires en description visible.
    disclosures = (
        (r"source-available|code source (consultable|disponible)",
         "source_available_non_dit",
         "la description ne dit pas source-available / code source "
         "consultable (YourCut n'est pas open source OSI)"),
        (r"vente du logiciel est interdite|vente interdite|"
         r"no[- ]sale|selling .{0,30}forbidden",
         "vente_interdite_non_dite",
         "la description ne dit pas la vente du logiciel interdite"),
        (r"monetisation|monetis\w+ (libre|autorisee)|"
         r"videos? .{0,40}(monetis|commercial)",
         "videos_non_dites",
         "la description ne dit pas les vidéos monétisables"),
        (r"based on yourcut ai by quantum, created by nlox",
         "credit_absent",
         "crédit « Based on YourCut AI by Quantum, created by "
         "Nlox » absent de la description"),
        (r"aucun credit impose dans les videos|"
         r"credit .{0,30}(logiciel|software) (seulement|only)|"
         r"pas de credit .{0,20}videos",
         "credit_logiciel_seulement_non_dit",
         "la description ne dit pas le crédit logiciel seulement "
         "(rien d'imposé dans les vidéos)"),
    )
    for pattern, code, msg in disclosures:
        if not re.search(pattern, low_desc):
            err(code, msg)
    if metadata == "CC0-1.0":
        warn("metadata_cc0",
             "metadata_license CC0-1.0 ne couvre que les métadonnées, "
             "pas le logiciel ni les captures : décision à assumer")
    elif metadata and metadata not in KNOWN_LICENCES:
        warn("metadata_license_inconnue",
             f"metadata_license {metadata!r} non reconnue par la garde")

    # --- Pas d'open source OSI pour YourCut --------------------------
    for sentence in _sentences(visible):
        if not _OPEN_SOURCE.search(sentence):
            continue
        qualified = (_BASE_QUALIFIER.search(sentence)
                     and "yourcut" not in sentence.split(
                         _OPEN_SOURCE.search(sentence).group(0))[0]
                     .replace("base", ""))
        # Qualification acceptée seulement si la phrase nomme la base
        # tierce et ne présente pas YourCut comme le sujet open source.
        if qualified and re.search(
                r"(base|craft|dependances?|bibliotheques?|polices?|"
                r"moteurs?|composants? tiers)[^.]{0,60}"
                r"(open[ -]source|logiciel libre)", sentence):
            continue
        err("open_source_yourcut",
            f"mention open source/libre non qualifiée base tierce : "
            f"« {sentence.strip()[:120]} » — YourCut est "
            "source-available, pas OSI")

    # --- Promesses de fonctionnalité non prouvées --------------------
    if expect_alpha and "alpha" not in _norm(summary):
        err("alpha_non_dit", "le résumé ne dit pas alpha")
    for sentence in _sentences(f"{summary}. {description}"):
        if _NEGATION.search(sentence):
            continue  # honnêteté négative, pas une promesse
        for feature, patterns in FEATURE_PROMISES.items():
            if feature in proven_features:
                continue
            if any(re.search(p, sentence) for p in patterns):
                err(f"promesse_non_prouvee:{feature}",
                    f"promesse « {feature} » non prouvée branchée : "
                    f"« {sentence.strip()[:120]} »")

    # --- URLs et captures strictes -----------------------------------
    seen_url_types = set()
    for url_el in root.findall("url"):
        url_type = url_el.get("type", "")
        url = (url_el.text or "").strip()
        if url_type not in _URL_TYPES:
            err("url_type_inconnu", f"type d'URL {url_type!r} inconnu")
        if url_type in seen_url_types:
            warn("url_type_duplique", f"URL {url_type} en double")
        seen_url_types.add(url_type)
        reason = _strict_url(url)
        if reason:
            err("url_invalide", f"url {url_type} {url!r} : {reason}")
    if "homepage" not in seen_url_types:
        warn("homepage_absente", "aucune URL homepage")

    for shot in root.findall("./screenshots/screenshot"):
        image_el = shot.find("image")
        image = (image_el.text or "").strip() if image_el is not None \
            else ""
        if not image:
            err("capture_sans_image", "screenshot sans image réelle")
            continue
        reason = _strict_url(image, image=True)
        if reason:
            err("capture_invalide", f"capture {image!r} : {reason}")
        caption = (shot.findtext("caption") or "").strip()
        if not caption:
            err("capture_sans_legende",
                "capture sans légende (quoi, quel build) exigée")
        elif _PLACEHOLDER.search(caption) or re.search(
                r"maquette|mockup|placeholder|exemple",
                _norm(caption)):
            err("capture_maquette",
                f"légende de capture suspecte : {caption!r}")
        for dim in ("width", "height"):
            value = image_el.get(dim) if image_el is not None else None
            if value is not None and not (value.isdigit()
                                          and int(value) > 0):
                err("capture_dimensions_invalides",
                    f"{dim}={value!r} non entier positif")

    # --- Divers AppStream honnête ------------------------------------
    rating = root.find("content_rating")
    if rating is not None and len(rating) == 0:
        err("content_rating_vide",
            "content_rating vide : le remplir (OARS) ou le retirer")
    releases = root.findall("./releases/release")
    if not releases:
        warn("sans_release", "aucune release déclarée")
    for rel in releases:
        version, date = rel.get("version", ""), rel.get("date", "")
        if _PLACEHOLDER.search(version) or _PLACEHOLDER.search(date):
            if rendered:
                err("placeholder_non_rendu",
                    f"release {version!r}/{date!r} : placeholder dans "
                    "une fiche rendue")
            else:
                warn("gabarit_non_rendu",
                     f"release {version!r}/{date!r} : gabarit .in, "
                     "à rendre avant soumission")
        elif not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date or ""):
            err("release_date_invalide", f"date {date!r} != AAAA-MM-JJ")
        if expect_alpha and rel.get("type") not in (None, "development"):
            err("release_non_alpha",
                f"release type={rel.get('type')} alors qu'alpha attendu")
    if rendered and re.search(
            r"@\w+@|\{\{.*?\}\}|placeholder|example\.(com|org|net)",
            xml_text, re.I):
        # Filet : placeholder hors release (URL/capture déjà couvertes).
        if "placeholder_non_rendu" not in {f.code for f in findings}:
            err("placeholder_non_rendu",
                "placeholder restant dans une fiche rendue")

    return GateResult(tuple(findings))

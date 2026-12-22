"""Garde-fous licences assets (ressources corrigées §3).

Décision par asset externe avant import et avant publication, à partir
de la preuve de licence (``core.rights`` : source, licence, crédit…)
et de l'usage visé. Trois issues, jamais de faux « sans risque » :

- ``refuse`` — l'usage visé viole la licence ou une règle Nlox :
  NC en monétisé, ND en modifié (un montage est une œuvre dérivée),
  SA sans accord explicite, licence « Restricted » (Mixkit Free
  License seulement), attribution exigée sans crédit, crédit exact
  Uppbeat absent/altéré, asset/licence audio-only utilisé avec une
  image, source en pause (Pixabay, décision Nlox 2026-12-15),
  bibliothèque de plateforme (YouTube/TikTok) hors de sa plateforme.
- ``warn`` — risque réel mais pas une violation établie : Voicy
  gratuit (la protection anti-réclamation est Premium payante),
  NC/ND hors de l'usage interdit déclaré, SA accepté explicitement,
  plateforme cible non déclarée pour une licence plateforme seule,
  preuve de licence absente à l'import.
- ``allow`` — aucun garde-fou déclenché (ne garantit pas zéro
  réclamation Content ID : la preuve §2 reste la protection).

Intégration prévue : appeler :func:`enforce_licence_guards` à
l'import d'un asset externe (``phase="import"``) et au paquet de
publication (``phase="publish"``, avec ``target_platform`` et
``credits_text`` = description finale) ; un ``refuse`` bloque, un
``warn`` est journalisé/montré, jamais avalé en silence. Aucun achat
n'est proposé comme contournement par ce module.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "LicenceGuardError", "GuardFinding", "evaluate_licence_guards",
    "enforce_licence_guards", "PAUSED_SOURCES", "PLATFORM_ONLY_SOURCES",
]

# Sources en pause par décision de Nlox : aucun nouvel import, aucune
# clé redéposée, tant qu'il ne rouvre pas explicitement le sujet.
PAUSED_SOURCES = {"pixabay": "Pixabay en pause (décision Nlox "
                             "2026-12-15) : ne pas relancer sans "
                             "qu'il rouvre le sujet"}

# Bibliothèques valables sur leur plateforme seulement.
PLATFORM_ONLY_SOURCES = {
    "youtube": "youtube", "youtube_audio_library": "youtube",
    "bibliotheque_audio_youtube": "youtube",
    "tiktok": "tiktok", "tiktok_commercial_music_library": "tiktok",
}

# Sources dont le crédit exact est une condition de licence.
_EXACT_CREDIT_SOURCES = {"uppbeat", "ncs"}

_PLATFORM_ALIASES = {"yt": "youtube", "youtube_shorts": "youtube",
                     "tt": "tiktok", "instagram": "instagram",
                     "reels": "instagram"}


@dataclass(frozen=True)
class GuardFinding:
    code: str
    severity: str  # "refuse" | "warn"
    message: str  # français, montrable à l'utilisateur

    def as_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity,
                "message": self.message}


class LicenceGuardError(ValueError):
    """Refus garde-fou licence : ``findings`` = tous les motifs."""

    def __init__(self, findings):
        self.findings = list(findings)
        super().__init__("; ".join(
            f.message for f in self.findings
            if f.severity == "refuse"))


def _norm_source(source) -> str:
    text = re.sub(r"[^a-z0-9]+", "_", str(source or "").lower())
    return text.strip("_")


def _licence_tokens(licence: str) -> set[str]:
    """Éléments CC d'une licence, formes courtes et longues."""
    upper = licence.upper()
    tokens = set()
    if re.search(r"\bNC\b|NON[- ]?COMMERCIAL", upper):
        tokens.add("NC")
    if re.search(r"\bND\b|NO[- ]?DERIV", upper):
        tokens.add("ND")
    if re.search(r"\bSA\b|SHARE[- ]?ALIKE|PARTAGE.*IDENTIQUE", upper):
        tokens.add("SA")
    if re.search(r"\bBY\b|ATTRIBUTION", upper) and "CC0" not in upper:
        tokens.add("BY")
    return tokens


def evaluate_licence_guards(rights, *, kind=None, probe=None,
                            monetized=True, modified=True,
                            target_platform=None, has_image=False,
                            credits_text=None, phase="import",
                            share_alike_accepted=False,
                            paused_source_override=False,
                            acknowledged=()) -> dict:
    """Évalue les garde-fous §3 pour un asset et un usage visé.

    ``rights`` : preuve §2 (source, licence, credit,
    attribution_required) plus, quand connus, ``plan`` (free/premium),
    ``scope`` (``audio_only``…), ``platforms`` (plateformes couvertes)
    et ``exact_credit``. ``kind``/``probe`` décrivent l'asset réel
    (``audio_only``, flux vidéo/image sondé). Retourne
    ``{"decision": allow|warn|refuse, "findings": [dict…]}``.
    Un avertissement acquitté (``acknowledged`` contient son code)
    reste listé, marqué ``acknowledged``, sans relever la décision
    au-dessus de ``allow`` ; un refus ne s'acquitte jamais.
    """
    findings: list[GuardFinding] = []

    def refuse(code, message):
        findings.append(GuardFinding(code, "refuse", message))

    def warn(code, message):
        findings.append(GuardFinding(code, "warn", message))

    if not isinstance(rights, dict) or not rights.get("licence"):
        # Fichier de l'utilisateur sans preuve : toléré à l'import
        # (test local), bloquant en publication monétisée.
        if phase == "publish" and monetized:
            refuse("rights_missing",
                   "publication monétisée sans preuve de licence : "
                   "source et licence exactes requises")
        else:
            warn("rights_missing",
                 "aucune preuve de licence : usage à vos risques, "
                 "rien ne prouve les droits en cas de réclamation")
        rights = rights if isinstance(rights, dict) else {}

    source = _norm_source(rights.get("source"))
    licence = str(rights.get("licence") or "")
    tokens = _licence_tokens(licence)
    credit = str(rights.get("credit") or "").strip()
    plan = _norm_source(rights.get("plan"))

    # --- Source en pause (Pixabay) ---------------------------------
    for paused, message in PAUSED_SOURCES.items():
        if source == paused or source.startswith(paused + "_"):
            if paused_source_override:
                warn("source_paused_override",
                     message + " — import forcé par dérogation "
                               "explicite, à journaliser")
            elif phase == "publish":
                warn("source_paused", message + " — asset déjà dans "
                     "le projet, preuve à conserver")
            else:
                refuse("source_paused", message)

    # --- Restricted (Mixkit : Free License seulement) --------------
    if "RESTRICTED" in licence.upper():
        refuse("restricted_licence",
               f"licence Restricted ({licence}) refusée : "
               "Mixkit Free License seulement, jamais Restricted")

    # --- NC / ND / SA ----------------------------------------------
    if "NC" in tokens:
        if monetized:
            refuse("non_commercial",
                   f"licence {licence} non commerciale : interdite "
                   "pour une vidéo monétisée")
        else:
            warn("non_commercial",
                 f"licence {licence} non commerciale : toute "
                 "monétisation ultérieure serait interdite")
    if "ND" in tokens:
        if modified:
            refuse("no_derivatives",
                   f"licence {licence} sans modification : un "
                   "montage (coupe, effet, synchronisation) est "
                   "une œuvre dérivée interdite")
        else:
            warn("no_derivatives",
                 f"licence {licence} sans modification : asset à "
                 "utiliser tel quel, aucune coupe ni effet")
    if "SA" in tokens:
        if share_alike_accepted:
            warn("share_alike",
                 f"licence {licence} partage à l'identique acceptée "
                 "explicitement : la vidéo publiée devra porter la "
                 "même licence")
        else:
            refuse("share_alike",
                   f"licence {licence} partage à l'identique : "
                   "évitée sauf accord explicite de Nlox")

    # --- Attribution / crédit exact --------------------------------
    attribution = bool(rights.get("attribution_required")) \
        or "BY" in tokens or source in _EXACT_CREDIT_SOURCES
    if attribution and not credit:
        refuse("attribution_missing",
               f"attribution obligatoire ({licence or source}) sans "
               "crédit à publier : crédit exact requis avant usage")
    exact = str(rights.get("exact_credit") or "").strip()
    if exact and credit and credit != exact:
        refuse("credit_not_exact",
               "crédit altéré : la licence exige le crédit exact, "
               "caractère pour caractère")
    if source in _EXACT_CREDIT_SOURCES and credit:
        # Uppbeat gratuit / NCS : crédit exact dans CHAQUE description.
        if credits_text is not None:
            if credit not in credits_text:
                refuse("credit_not_in_description",
                       f"crédit exact {source} absent de la "
                       "description de publication (condition de "
                       "licence, pas une politesse)")
        elif phase == "publish":
            refuse("credit_not_in_description",
                   f"publication {source} sans description vérifiée : "
                   "le crédit exact doit y figurer")
        else:
            warn("credit_pending_description",
                 f"crédit exact {source} à placer dans la "
                 "description de chaque publication")

    # --- Audio-only utilisé avec une image --------------------------
    scope = _norm_source(rights.get("scope"))
    probe = probe if isinstance(probe, dict) else {}
    asset_audio_only = kind == "audio_only" or bool(
        probe.get("audio_only"))
    image_present = has_image or bool(
        probe.get("has_video") or probe.get("has_image")
        or probe.get("video_streams") or probe.get("image_streams"))
    if scope == "audio_only" and image_present:
        refuse("audio_only_with_image",
               "licence audio seulement utilisée avec une image/"
               "vidéo : les droits image ne sont pas couverts")
    elif asset_audio_only and image_present:
        refuse("audio_only_with_image",
               "asset déclaré audio-only contenant une image/vidéo : "
               "déclaration incohérente, droits image non prouvés")

    # --- Voicy gratuit : risque, pas une garantie -------------------
    if source == "voicy" or source.startswith("voicy_"):
        premium = plan in ("premium", "paid", "payant") \
            or "premium" in licence.lower()
        if not premium:
            warn("voicy_free_risk",
                 "Voicy gratuit : aucune garantie anti-copyright "
                 "(la protection est Voicy Premium payante) ; "
                 "risque de réclamation, surtout memes/extraits "
                 "iconiques — aucun achat sans accord de Nlox")

    # --- Plateforme seule (YouTube / TikTok) ------------------------
    covered = {_PLATFORM_ALIASES.get(_norm_source(p),
                                     _norm_source(p))
               for p in (rights.get("platforms") or [])}
    if not covered and source in PLATFORM_ONLY_SOURCES:
        covered = {PLATFORM_ONLY_SOURCES[source]}
    if covered:
        target = _PLATFORM_ALIASES.get(_norm_source(target_platform),
                                       _norm_source(target_platform))
        if not target:
            warn("platform_only_undeclared",
                 "licence valable sur "
                 + "/".join(sorted(covered))
                 + " seulement : déclarer la plateforme cible "
                   "avant publication")
        elif target not in covered:
            refuse("platform_only",
                   "licence valable sur "
                   + "/".join(sorted(covered))
                   + f" seulement : publication {target} non couverte")

    ack = set(acknowledged or ())
    out = []
    decision = "allow"
    for finding in findings:
        entry = finding.as_dict()
        entry["acknowledged"] = finding.code in ack \
            and finding.severity == "warn"
        out.append(entry)
        if finding.severity == "refuse":
            decision = "refuse"
        elif not entry["acknowledged"] and decision == "allow":
            decision = "warn"
    return {"decision": decision, "findings": out}


def enforce_licence_guards(rights, **usage) -> dict:
    """Comme :func:`evaluate_licence_guards`, lève si ``refuse``."""
    result = evaluate_licence_guards(rights, **usage)
    if result["decision"] == "refuse":
        raise LicenceGuardError(
            GuardFinding(f["code"], f["severity"], f["message"])
            for f in result["findings"])
    return result

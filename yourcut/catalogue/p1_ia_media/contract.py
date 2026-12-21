"""Contrat P1 — IA média : traduction captions, B-roll, fond IA, upscale.

Logique pure, aucune E/S, aucun modèle exécuté, aucun réseau, aucune
horloge implicite. Ce module définit *ce qu'un moteur séparé a le droit de
recevoir et de rendre*, et les règles de licence qui décident si un moteur
peut être embarqué, téléchargé au premier lancement, appelé en processus
séparé ou seulement via le cloud avec la clé de l'utilisateur (BYOK).

Principes (alignés sur LICENSE v1.1 et la décision « moteurs séparés ») :

- **Jamais de liaison** avec du copyleft (GPL/AGPL/LGPL) : processus séparé
  uniquement, jamais importé/linké dans YourCut, jamais copié.
- **Code et poids sont deux licences distinctes** : un code MIT avec des
  poids CC-BY-NC (ex. NLLB) reste interdit pour des vidéos monétisées.
  Les deux sont déclarées et validées séparément.
- **Non vérifié = non embarquable** : un moteur dont la licence n'a pas été
  revérifiée sur la source officielle (``licence_verified=False``) ne peut
  être ni ``bundled`` ni ``download_first_run`` ; il reste un candidat.
- **Cloud = consentement explicite** par job, avec la liste exacte des
  données envoyées (``data_sent``) ; aucun secret, chemin ou URL dans un
  plan — uniquement des ``asset_id``.
- **Approbation humaine** avant exécution de tout job (``requires_approval``),
  plan adressé par ``job_hash`` (sha256 du JSON canonique) : ce qui est
  approuvé est exactement ce qui s'exécute.
- **Provenance de sortie** : chaque résultat doit porter moteur, version,
  licence du contenu produit et attribution éventuelle (B-roll stock).

Voir ``docs/catalogue/p1-ia-media.md`` pour le détail et les candidats.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "DISTRIBUTION_MODES",
    "ENGINE_REGISTRY",
    "JOB_KINDS",
    "LICENCE_CLASSES",
    "EngineSpec",
    "IaMediaError",
    "build_job",
    "plan_broll",
    "plan_caption_translation",
    "plan_fond_ia",
    "plan_upscale",
    "validate_engine",
    "validate_translated_captions",
]

JOB_KINDS = ("caption_translation", "broll", "fond_ia", "upscale")

# Classes de licence reconnues (liste fermée). "unknown" n'existe pas :
# une licence inconnue est une erreur, pas une classe.
LICENCE_CLASSES = (
    "permissive",        # MIT, Apache-2.0, BSD…
    "copyleft",          # GPL/AGPL/LGPL — processus séparé obligatoire
    "cc_by",             # attribution requise, usage commercial OK
    "cc_by_nc",          # non commercial — interdit si monétisation
    "open_rail",         # poids type Stable Diffusion (restrictions d'usage)
    "stock_terms",       # conditions d'une banque d'images/vidéos
    "proprietary_cloud", # API fermée, BYOK uniquement
)

DISTRIBUTION_MODES = (
    "bundled",             # livré avec YourCut
    "download_first_run",  # téléchargé au 1er lancement, licence affichée
    "separate_process",    # installé par l'utilisateur, appelé en sous-processus
    "cloud_byok",          # API distante, clé de l'utilisateur, consentement/job
)

_ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_LANG = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")  # fr, en, pt-BR…
_FORBIDDEN_TEXT = re.compile(r"(https?://|www\.|/home/|/Users/|[A-Za-z]:\\|api[_-]?key|secret|token\s*=)", re.I)

MAX_PROMPT_CHARS = 500
MAX_QUERY_CHARS = 120
MAX_SEGMENTS = 5000
MAX_BROLL_SLOTS = 200
MAX_CPS = 25.0          # caractères/seconde lisibles pour des captions
UPSCALE_FACTORS = (1.5, 2.0, 4.0)
MAX_OUTPUT_SIDE = 7680


class IaMediaError(ValueError):
    """Refus de contrat : plan ou moteur non conforme."""


def _asset(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _ASSET.match(value) or ".." in value:
        raise IaMediaError(f"{name} invalide (asset_id attendu, jamais un chemin)")
    return value


def _clean_text(value: Any, name: str, max_chars: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise IaMediaError(f"{name} vide")
    if len(value) > max_chars:
        raise IaMediaError(f"{name} trop long ({len(value)} > {max_chars})")
    if _FORBIDDEN_TEXT.search(value):
        raise IaMediaError(f"{name} contient une URL, un chemin ou un secret")
    return value.strip()


def _lang(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _LANG.match(value):
        raise IaMediaError(f"{name} invalide (code langue type fr, en, pt-BR)")
    return value


def _num(value: Any, lo: float, hi: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
        raise IaMediaError(f"{name} hors bornes [{lo}, {hi}]")
    return float(value)


# ---------------------------------------------------------------- moteurs

@dataclass(frozen=True)
class EngineSpec:
    """Un moteur candidat, avec ses deux licences (code et poids/contenu)."""

    engine_id: str
    kind: str                      # un de JOB_KINDS
    code_licence: str              # un de LICENCE_CLASSES
    weights_licence: str           # un de LICENCE_CLASSES (ou = code si N/A)
    distribution: str              # un de DISTRIBUTION_MODES
    linkage: str = "separate_process"   # separate_process | library | cloud_api
    licence_verified: bool = False      # revérifiée sur la source officielle
    attribution_required: bool = False
    notes: str = ""


def validate_engine(spec: EngineSpec, *, monetised: bool = True) -> EngineSpec:
    """Valide un moteur contre les règles de licence YourCut.

    ``monetised=True`` par défaut : YourCut autorise la monétisation des
    vidéos, donc tout ce qui l'interdit (CC-BY-NC) est refusé sauf demande
    explicite contraire de l'utilisateur pour un projet non monétisé.
    """
    if spec.kind not in JOB_KINDS:
        raise IaMediaError(f"kind inconnu : {spec.kind!r}")
    for label, lic in (("code", spec.code_licence), ("poids", spec.weights_licence)):
        if lic not in LICENCE_CLASSES:
            raise IaMediaError(f"licence {label} inconnue : {lic!r} (à classer avant usage)")
    if spec.distribution not in DISTRIBUTION_MODES:
        raise IaMediaError(f"distribution inconnue : {spec.distribution!r}")
    if spec.linkage not in ("separate_process", "library", "cloud_api"):
        raise IaMediaError(f"linkage inconnu : {spec.linkage!r}")

    # Copyleft : jamais lié, jamais embarqué comme bibliothèque.
    if "copyleft" in (spec.code_licence, spec.weights_licence):
        if spec.linkage != "separate_process":
            raise IaMediaError(
                f"{spec.engine_id} : copyleft => processus séparé obligatoire, "
                f"jamais {spec.linkage}")
        if spec.distribution == "bundled":
            raise IaMediaError(
                f"{spec.engine_id} : copyleft non embarqué dans YourCut "
                "(installé par l'utilisateur ou téléchargé avec sa licence)")

    # Non-commercial : incompatible avec des vidéos monétisées.
    if monetised and "cc_by_nc" in (spec.code_licence, spec.weights_licence):
        raise IaMediaError(
            f"{spec.engine_id} : licence non commerciale incompatible avec "
            "la monétisation des vidéos (projet non monétisé explicite requis)")

    # Cloud propriétaire : BYOK uniquement, jamais de clé YourCut.
    if spec.code_licence == "proprietary_cloud" or spec.linkage == "cloud_api":
        if spec.distribution != "cloud_byok":
            raise IaMediaError(f"{spec.engine_id} : API cloud => cloud_byok uniquement")

    # Non vérifié : candidat seulement, rien n'est livré/téléchargé.
    if not spec.licence_verified and spec.distribution in ("bundled", "download_first_run"):
        raise IaMediaError(
            f"{spec.engine_id} : licence non revérifiée sur la source "
            "officielle => ni embarqué ni téléchargé au premier lancement")
    return spec


# Registre des candidats. licence_verified=False partout tant que la
# revérification sur la source officielle n'a pas été faite et datée :
# ce sont des pistes documentées, pas des moteurs livrés.
ENGINE_REGISTRY: tuple[EngineSpec, ...] = (
    # --- Traduction de captions ---
    EngineSpec("argos-translate", "caption_translation", "permissive", "cc_by",
               "download_first_run", notes="Code MIT ; modèles Argos à revérifier un par un."),
    EngineSpec("opus-mt", "caption_translation", "permissive", "cc_by",
               "download_first_run", notes="Modèles OPUS-MT (Marian) ; licence par paire de langues."),
    EngineSpec("libretranslate", "caption_translation", "copyleft", "cc_by",
               "separate_process", notes="AGPL-3.0 : processus séparé auto-hébergé uniquement."),
    EngineSpec("nllb-200", "caption_translation", "permissive", "cc_by_nc",
               "download_first_run", notes="Poids CC-BY-NC : refusé si monétisé (piège classique)."),
    EngineSpec("cloud-llm-byok", "caption_translation", "proprietary_cloud", "proprietary_cloud",
               "cloud_byok", linkage="cloud_api", notes="Clé de l'utilisateur, consentement par job."),
    # --- B-roll ---
    EngineSpec("stock-pexels", "broll", "stock_terms", "stock_terms",
               "cloud_byok", linkage="cloud_api", attribution_required=False,
               notes="Licence Pexels : commercial OK, attribution non requise mais provenance gardée."),
    EngineSpec("stock-pixabay", "broll", "stock_terms", "stock_terms",
               "cloud_byok", linkage="cloud_api",
               notes="Licence contenu Pixabay ; clé utilisateur (connecteur en pause côté Nlox)."),
    EngineSpec("stock-openverse", "broll", "cc_by", "cc_by",
               "cloud_byok", linkage="cloud_api", attribution_required=True,
               notes="Licences CC par média : filtrer CC0/CC-BY, attribution obligatoire si CC-BY."),
    EngineSpec("broll-generated-cloud", "broll", "proprietary_cloud", "proprietary_cloud",
               "cloud_byok", linkage="cloud_api",
               notes="Génération vidéo cloud BYOK ; droits du contenu selon conditions du fournisseur."),
    # --- Fond IA ---
    EngineSpec("rembg-u2net", "fond_ia", "permissive", "permissive",
               "download_first_run", notes="rembg MIT, poids U2Net à revérifier ; détourage local."),
    EngineSpec("sd-inpaint-local", "fond_ia", "permissive", "open_rail",
               "download_first_run",
               notes="Poids Open RAIL-M : restrictions d'usage à afficher avant téléchargement."),
    EngineSpec("fond-cloud-byok", "fond_ia", "proprietary_cloud", "proprietary_cloud",
               "cloud_byok", linkage="cloud_api", notes="Remplacement de fond via API, clé utilisateur."),
    # --- Upscale ---
    EngineSpec("realesrgan", "upscale", "permissive", "permissive",
               "download_first_run", notes="Code BSD-3 ; poids à revérifier par modèle (anime/photo)."),
    EngineSpec("upscale-cloud-byok", "upscale", "proprietary_cloud", "proprietary_cloud",
               "cloud_byok", linkage="cloud_api", notes="Upscale cloud BYOK, consentement par job."),
)


def _engine(engine_id: Any, kind: str) -> EngineSpec:
    for spec in ENGINE_REGISTRY:
        if spec.engine_id == engine_id:
            if spec.kind != kind:
                raise IaMediaError(f"{engine_id} est un moteur {spec.kind}, pas {kind}")
            return spec
    raise IaMediaError(f"moteur inconnu : {engine_id!r} (registre fermé)")


# ------------------------------------------------------------------- plans

def _job(kind: str, spec: EngineSpec, params: Mapping[str, Any],
         data_sent: Sequence[str], *, monetised: bool,
         cloud_consent: bool) -> dict[str, Any]:
    # Un plan peut être construit pour un candidat non encore revérifié,
    # mais son exécution reste bloquée jusqu'à revérification datée de la
    # licence. Toute autre violation (copyleft lié, NC monétisé…) refuse
    # le plan lui-même.
    validate_engine(replace(spec, licence_verified=True), monetised=monetised)
    blocked = None
    if not spec.licence_verified and spec.distribution in ("bundled", "download_first_run"):
        blocked = ("licence non revérifiée sur la source officielle : "
                   "exécution bloquée, plan seulement")
    is_cloud = spec.distribution == "cloud_byok"
    if is_cloud and not cloud_consent:
        raise IaMediaError(
            f"{spec.engine_id} : envoi cloud sans consentement explicite "
            f"(données qui partiraient : {', '.join(data_sent)})")
    body = {
        "kind": kind,
        "engine_id": spec.engine_id,
        "distribution": spec.distribution,
        "linkage": spec.linkage,
        "code_licence": spec.code_licence,
        "weights_licence": spec.weights_licence,
        "attribution_required": spec.attribution_required,
        "network": is_cloud,
        "data_sent": list(data_sent) if is_cloud else [],
        "requires_approval": True,
        "execution_blocked": blocked,
        "monetised": monetised,
        "params": dict(params),
    }
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    body["job_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return body


def plan_caption_translation(engine_id: str, captions_asset_id: str,
                             source_lang: str, target_lang: str, *,
                             monetised: bool = True,
                             cloud_consent: bool = False) -> dict[str, Any]:
    """Traduit le texte des captions sans toucher aux timecodes.

    Le moteur reçoit les segments (id, début, fin, texte) et doit rendre
    exactement les mêmes ids/timecodes, texte traduit seul — vérifié par
    :func:`validate_translated_captions` avant tout usage dans la timeline.
    """
    spec = _engine(engine_id, "caption_translation")
    src, dst = _lang(source_lang, "source_lang"), _lang(target_lang, "target_lang")
    if src == dst:
        raise IaMediaError("langue source = langue cible : rien à traduire")
    return _job("caption_translation", spec, {
        "captions_asset_id": _asset(captions_asset_id, "captions_asset_id"),
        "source_lang": src, "target_lang": dst,
        "preserve_timecodes": True, "preserve_segment_ids": True,
    }, ["caption_text", "segment_timecodes"], monetised=monetised,
        cloud_consent=cloud_consent)


def validate_translated_captions(source: Sequence[Mapping[str, Any]],
                                 translated: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Vérifie qu'une traduction n'a ni déplacé ni perdu de segment.

    Retourne les avertissements de lisibilité (CPS) sans les bloquer :
    une traduction plus longue que l'original est normale, mais l'IA doit
    le voir avant approbation.
    """
    if not source or len(source) > MAX_SEGMENTS:
        raise IaMediaError(f"segments source : 1..{MAX_SEGMENTS} attendus")
    if len(translated) != len(source):
        raise IaMediaError(
            f"traduction : {len(translated)} segments pour {len(source)} source")
    warnings = []
    for src, dst in zip(source, translated):
        if dst.get("id") != src.get("id"):
            raise IaMediaError(f"id de segment modifié : {src.get('id')!r} -> {dst.get('id')!r}")
        for key in ("start_ms", "end_ms"):
            if dst.get(key) != src.get(key):
                raise IaMediaError(f"timecode {key} modifié sur {src.get('id')!r}")
        text = dst.get("text")
        if not isinstance(text, str) or not text.strip():
            raise IaMediaError(f"texte traduit vide sur {src.get('id')!r}")
        duration_s = (src["end_ms"] - src["start_ms"]) / 1000.0
        if duration_s <= 0:
            raise IaMediaError(f"segment {src.get('id')!r} de durée nulle/négative")
        cps = len(text) / duration_s
        if cps > MAX_CPS:
            warnings.append({"segment_id": src["id"], "cps": round(cps, 1),
                             "max_cps": MAX_CPS})
    return {"segments": len(source), "warnings": warnings,
            "readable": not warnings}


def plan_broll(engine_id: str, slots: Sequence[Mapping[str, Any]], *,
               monetised: bool = True,
               cloud_consent: bool = False) -> dict[str, Any]:
    """Plan B-roll : créneaux non chevauchants + requête ou asset par slot.

    Un slot stock/généré ne devient insérable qu'avec sa provenance
    (``licence_record``) : source, licence du média, attribution éventuelle.
    Sans provenance, le plan est refusé — pas de média orphelin en timeline.
    """
    spec = _engine(engine_id, "broll")
    if not slots or len(slots) > MAX_BROLL_SLOTS:
        raise IaMediaError(f"slots B-roll : 1..{MAX_BROLL_SLOTS} attendus")
    clean, prev_end = [], -1.0
    for i, slot in enumerate(slots):
        start = _num(slot.get("start_ms"), 0, 10**9, f"slots[{i}].start_ms")
        end = _num(slot.get("end_ms"), 0, 10**9, f"slots[{i}].end_ms")
        if end <= start:
            raise IaMediaError(f"slots[{i}] : fin <= début")
        if start < prev_end:
            raise IaMediaError(f"slots[{i}] chevauche le slot précédent")
        prev_end = end
        entry: dict[str, Any] = {"start_ms": start, "end_ms": end}
        if slot.get("asset_id") is not None:
            entry["asset_id"] = _asset(slot["asset_id"], f"slots[{i}].asset_id")
            record = slot.get("licence_record")
            if not isinstance(record, Mapping) or not record.get("source") \
                    or record.get("licence") not in LICENCE_CLASSES:
                raise IaMediaError(
                    f"slots[{i}] : licence_record (source + licence classée) "
                    "obligatoire avant insertion")
            if monetised and record["licence"] == "cc_by_nc":
                raise IaMediaError(f"slots[{i}] : média CC-BY-NC et vidéo monétisée")
            entry["licence_record"] = {
                "source": _clean_text(record["source"], "licence_record.source", 120),
                "licence": record["licence"],
                "attribution": (record.get("attribution") or None),
            }
            if record["licence"] == "cc_by" and not entry["licence_record"]["attribution"]:
                raise IaMediaError(f"slots[{i}] : CC-BY sans attribution")
        elif slot.get("query") is not None:
            entry["query"] = _clean_text(slot["query"], f"slots[{i}].query", MAX_QUERY_CHARS)
            entry["status"] = "a_chercher"  # provenance exigée au choix du média
        else:
            raise IaMediaError(f"slots[{i}] : query ou asset_id requis")
        clean.append(entry)
    return _job("broll", spec, {"slots": clean},
                ["search_queries"], monetised=monetised,
                cloud_consent=cloud_consent)


def plan_fond_ia(engine_id: str, asset_id: str, mode: str, *,
                 prompt: Optional[str] = None,
                 background_asset_id: Optional[str] = None,
                 seed: Optional[int] = None,
                 monetised: bool = True,
                 cloud_consent: bool = False) -> dict[str, Any]:
    """Fond IA : ``replace`` (fond fourni), ``generate`` (prompt+seed) ou
    ``remove`` (détourage -> alpha, aucun fond inventé)."""
    spec = _engine(engine_id, "fond_ia")
    if mode not in ("replace", "generate", "remove"):
        raise IaMediaError(f"mode fond inconnu : {mode!r}")
    params: dict[str, Any] = {"asset_id": _asset(asset_id, "asset_id"), "mode": mode}
    if mode == "replace":
        params["background_asset_id"] = _asset(background_asset_id, "background_asset_id")
    if mode == "generate":
        params["prompt"] = _clean_text(prompt, "prompt", MAX_PROMPT_CHARS)
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**31:
            raise IaMediaError("seed entier requis (génération reproductible)")
        params["seed"] = seed
    if mode == "remove" and (prompt or background_asset_id):
        raise IaMediaError("mode remove : ni prompt ni fond (alpha seulement)")
    return _job("fond_ia", spec, params,
                ["source_frames", "prompt"] if mode == "generate" else ["source_frames"],
                monetised=monetised, cloud_consent=cloud_consent)


def plan_upscale(engine_id: str, asset_id: str, width: int, height: int,
                 factor: float, *, monetised: bool = True,
                 cloud_consent: bool = False) -> dict[str, Any]:
    """Upscale IA : facteurs fermés, sortie paire (codecs), plafond 8K."""
    spec = _engine(engine_id, "upscale")
    for name, v in (("width", width), ("height", height)):
        if isinstance(v, bool) or not isinstance(v, int) or not 16 <= v <= MAX_OUTPUT_SIDE:
            raise IaMediaError(f"{name} hors bornes")
    if factor not in UPSCALE_FACTORS:
        raise IaMediaError(f"facteur {factor!r} refusé (fermé : {UPSCALE_FACTORS})")
    out_w, out_h = round(width * factor), round(height * factor)
    out_w -= out_w % 2
    out_h -= out_h % 2
    if max(out_w, out_h) > MAX_OUTPUT_SIDE:
        raise IaMediaError(f"sortie {out_w}x{out_h} > {MAX_OUTPUT_SIDE}px")
    return _job("upscale", spec, {
        "asset_id": _asset(asset_id, "asset_id"),
        "input": {"width": width, "height": height},
        "factor": factor, "output": {"width": out_w, "height": out_h},
    }, ["source_frames"], monetised=monetised, cloud_consent=cloud_consent)


def build_job(kind: str, engine_id: str, **kwargs: Any) -> dict[str, Any]:
    """Point d'entrée unique (futur outil MCP) : dispatch fermé par kind."""
    dispatch = {
        "caption_translation": plan_caption_translation,
        "broll": plan_broll,
        "fond_ia": plan_fond_ia,
        "upscale": plan_upscale,
    }
    if kind not in dispatch:
        raise IaMediaError(f"kind inconnu : {kind!r} (fermé : {JOB_KINDS})")
    return dispatch[kind](engine_id, **kwargs)

"""Catalogue typé des sources libres de droits (clips/musique/SFX).

Source de vérité éditoriale : liste de Nlox corrigée le 2026-12-22
(``RESSOURCES-LIBRES-DROITS-CORRIGEES.md``) relue contre le skill
``stock-assets``. Ce module est **lecture seule et hors ligne** :
aucun appel réseau, aucune clé, aucun achat, aucun téléchargement.
Il décrit les sources et leurs garde-fous pour qu'une IA (ou la CLI
``yourcut sources``) choisisse sans inventer de licence.

Règles portées ici, non négociables :

- Aucune plateforme ne garantit zéro réclamation Content ID ; la
  protection réelle est la preuve de licence conservée par asset
  (registre de preuve = chantier séparé, pas ce catalogue).
- Pixabay reste **en pause** à la décision de Nlox du 2026-12-15 :
  ne pas redéposer de clé ni relancer le connecteur sans qu'il
  rouvre explicitement le sujet. Le catalogue le marque
  ``paused_user_decision`` et ``check_usage`` le refuse.
- Pexels : émission de nouvelles clés API en pause constatée
  déc. 2026 ; usage manuel possible, ne pas bloquer dessus.
- CC BY-NC/ND : refusés pour un usage monétisé/modifié. CC BY-SA :
  refusé sauf accord explicite de Nlox (``allow_share_alike``).
  Assets « Restricted » (Mixkit) : refusés.
- Attribution obligatoire/exacte non fournie : refusé, pas un
  simple avertissement (condition de licence, ex. Uppbeat/NCS).

Exposition MCP : **volontairement aucune** à ce stade. Le registre
``yourcut.mcp.registry`` est gelé (cœur 72) et le budget hors-cœur
I est plein (5/5 : music_analyze, qa_sync, qa_freeze_check,
qa_contact_sheet_generate, asset_scene_list) ; les noms réservés
restants (marketplace/plugin, système, collaboration) ne décrivent
pas un catalogue de sources libres. Inventer ``yourcut.*`` hors
registre serait refusé par ``valider_enregistrement``. La fonction
pure :func:`list_sources` est le point de branchement prêt pour un
futur outil lecture seule (nom proposé ``stock_source_list``,
verbe ``list`` conforme) si Nlox décide d'augmenter/réaffecter un
budget hors-cœur. En attendant : CLI locale ``yourcut sources``.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional

__all__ = [
    "Kind", "Attribution", "Commercial", "Access", "Status",
    "StockSource", "SOURCES", "list_sources", "get_source",
    "check_usage", "validate_catalogue", "MCP_TOOL_PROPOSAL",
    "CATALOGUE_VERSION", "CATALOGUE_DATE",
]

CATALOGUE_VERSION = "1.0.0"
CATALOGUE_DATE = "2026-12-22"


class Kind(str, Enum):
    CLIP = "clip"
    MUSIQUE = "musique"
    SFX = "sfx"


class Attribution(str, Enum):
    NONE = "none"                    # pas de crédit obligatoire
    REQUIRED = "required"            # crédit obligatoire
    EXACT_CREDIT = "exact_credit"    # crédit exact imposé (texte fourni)
    PER_ASSET = "per_asset"          # dépend de la licence du fichier


class Commercial(str, Enum):
    YES = "yes"
    CONDITIONAL = "conditional"      # selon licence/plan par asset
    PLATFORM_ONLY = "platform_only"  # une seule plateforme couverte
    RISKY = "risky"                  # gratuit non protégé (ex. Voicy)
    NO = "no"


class Access(str, Enum):
    API_NO_KEY = "api_no_key"              # API publique sans clé
    API_KEY = "api_key"                    # clé gratuite via coffre
    API_KEY_PAUSED = "api_key_paused"      # nouvelles clés en pause
    MANUAL = "manual"                      # téléchargement manuel
    PLATFORM_LIBRARY = "platform_library"  # bibliothèque de la plateforme
    LOCAL = "local"                        # stock local déjà indexé


class Status(str, Enum):
    ACTIVE = "active"
    MANUAL_ONLY = "manual_only"
    VERIFY_PER_ASSET = "verify_per_asset"
    PAUSED_USER_DECISION = "paused_user_decision"  # décision Nlox
    API_KEYS_PAUSED = "api_keys_paused"
    PAID_PROTECTION = "paid_protection"  # protection réelle = payant
    RISKY_FREE = "risky_free"


@dataclass(frozen=True)
class StockSource:
    """Une source typée. Tous les champs sont des faits relus le
    2026-12-22 ; ce qui n'est pas établi est dit dans ``warnings``,
    jamais comblé par une promesse."""

    id: str
    name: str
    kinds: tuple[Kind, ...]
    licence: str                 # licence type, en clair
    licence_per_asset: bool      # True = vérifier chaque fichier
    attribution: Attribution
    commercial: Commercial
    free_limits: str             # limites du gratuit ("" si n/a)
    paid_tier: str               # ce que le payant change ("" si n/a)
    platforms: tuple[str, ...]   # ("all",) ou plateformes couvertes
    access: Access
    status: Status
    usable_now: bool             # utilisable sans achat ni clé nouvelle
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kinds"] = [k.value for k in self.kinds]
        data["platforms"] = list(self.platforms)
        data["warnings"] = list(self.warnings)
        for key in ("attribution", "commercial", "access", "status"):
            data[key] = getattr(self, key).value
        return data


_ALL = ("all",)
_PROPRIETARY = ("Licence propriétaire gratuite : commercial OK sans "
                "crédit en général, pas de revente/redistribution du "
                "fichier seul, marques/logos et personnes "
                "identifiables à traiter avec prudence. Ce n'est "
                "pas du CC0.")

SOURCES: tuple[StockSource, ...] = (
    # --- Clips -----------------------------------------------------
    StockSource(
        id="openverse", name="Openverse",
        kinds=(Kind.MUSIQUE, Kind.SFX),
        licence="CC0 par défaut (filtre licence), CC BY en option",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Sans clé ; audio = previews HQ des hébergeurs "
                    "d'origine (surtout Freesound). Pas de vidéo.",
        paid_tier="", platforms=_ALL, access=Access.API_NO_KEY,
        status=Status.ACTIVE, usable_now=True,
        warnings=("Priorité gratuit sans clé. Filtrer NC/ND/SA ; "
                  "CC BY = crédit obligatoire.",)),
    StockSource(
        id="wikimedia_commons", name="Wikimedia Commons",
        kinds=(Kind.CLIP,),
        licence="Licence par fichier (domaine public NASA/agences "
                "fédérales US, CC0, CC BY, parfois SA/NC/ND)",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Sans clé ; vidéos WebM/OGV, vérifier la "
                    "licence de chaque résultat.",
        paid_tier="", platforms=_ALL, access=Access.API_NO_KEY,
        status=Status.VERIFY_PER_ASSET, usable_now=True,
        warnings=("Écarter SA/NC/ND sauf accord Nlox (SA).",)),
    StockSource(
        id="local_stock", name="Stock local indexé YourCut",
        kinds=(Kind.CLIP, Kind.MUSIQUE, Kind.SFX),
        licence="Licence consignée par asset dans l'index local "
                "(source, URL, licence, crédit)",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Déjà téléchargé et indexé ; chercher dedans "
                    "avant toute source externe.",
        paid_tier="", platforms=_ALL, access=Access.LOCAL,
        status=Status.ACTIVE, usable_now=True,
        warnings=("Aucun asset sans licence claire dans l'index.",)),
    StockSource(
        id="pexels", name="Pexels Video",
        kinds=(Kind.CLIP,),
        licence="Licence Pexels (propriétaire gratuite)",
        licence_per_asset=False, attribution=Attribution.NONE,
        commercial=Commercial.YES,
        free_limits="Vertical disponible, sans attribution "
                    "obligatoire. API : 200 req/h, 20 000/mois "
                    "quand une clé existe.",
        paid_tier="", platforms=_ALL, access=Access.API_KEY_PAUSED,
        status=Status.API_KEYS_PAUSED, usable_now=True,
        warnings=(_PROPRIETARY,
                  "Nouvelles clés API en pause constatée déc. 2026 : "
                  "usage manuel, ne pas bloquer l'intégration "
                  "dessus, aucune clé à demander en chat/code.")),
    StockSource(
        id="pixabay", name="Pixabay (vidéo/musique/SFX)",
        kinds=(Kind.CLIP, Kind.MUSIQUE, Kind.SFX),
        licence="Licence Pixabay (propriétaire gratuite)",
        licence_per_asset=False, attribution=Attribution.NONE,
        commercial=Commercial.YES,
        free_limits="Commercial sans crédit quand la source est "
                    "rouverte ; API ~100 req/min avec clé.",
        paid_tier="", platforms=_ALL, access=Access.API_KEY,
        status=Status.PAUSED_USER_DECISION, usable_now=False,
        warnings=(_PROPRIETARY,
                  "EN PAUSE — décision de Nlox du 2026-12-15 (clé "
                  "coffre refusée, cause inconnue) : ne pas "
                  "redéposer de clé ni relancer le connecteur sans "
                  "qu'il rouvre explicitement le sujet.")),
    StockSource(
        id="mixkit", name="Mixkit",
        kinds=(Kind.CLIP, Kind.MUSIQUE, Kind.SFX),
        licence="Mixkit Free License uniquement",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Assets Free License seulement.",
        paid_tier="Assets Restricted : écartés, aucun achat sans "
                  "accord Nlox.",
        platforms=_ALL, access=Access.MANUAL,
        status=Status.VERIFY_PER_ASSET, usable_now=True,
        warnings=("Éviter tout asset Restricted (déjà vérifié).",)),
    StockSource(
        id="videvo", name="Videvo",
        kinds=(Kind.CLIP,),
        licence="Licence par fichier (gratuit vs premium)",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Filtrer gratuit uniquement.",
        paid_tier="Premium/filigrane : écartés.",
        platforms=_ALL, access=Access.MANUAL,
        status=Status.VERIFY_PER_ASSET, usable_now=True,
        warnings=("Vérifier l'attribution par fichier ; aucun "
                  "contournement de filigrane.",)),
    StockSource(
        id="coverr", name="Coverr",
        kinds=(Kind.CLIP,),
        licence="Licence Coverr (propriétaire gratuite)",
        licence_per_asset=False, attribution=Attribution.NONE,
        commercial=Commercial.YES,
        free_limits="B-roll, sans attribution obligatoire.",
        paid_tier="", platforms=_ALL, access=Access.MANUAL,
        status=Status.MANUAL_ONLY, usable_now=True,
        warnings=(_PROPRIETARY,)),
    # --- Musique ---------------------------------------------------
    StockSource(
        id="youtube_audio_library",
        name="Bibliothèque audio YouTube",
        kinds=(Kind.MUSIQUE, Kind.SFX),
        licence="Licence YouTube Audio Library, certains titres "
                "avec attribution",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.PLATFORM_ONLY,
        free_limits="La plus sûre pour YouTube seulement.",
        paid_tier="", platforms=("youtube",),
        access=Access.PLATFORM_LIBRARY, status=Status.ACTIVE,
        usable_now=True,
        warnings=("Ne couvre pas TikTok/Instagram.",)),
    StockSource(
        id="tiktok_commercial_music",
        name="TikTok Commercial Music Library",
        kinds=(Kind.MUSIQUE,),
        licence="Licence TikTok Commercial Music Library",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.PLATFORM_ONLY,
        free_limits="Équivalent TikTok de la bibliothèque YouTube.",
        paid_tier="", platforms=("tiktok",),
        access=Access.PLATFORM_LIBRARY, status=Status.ACTIVE,
        usable_now=True,
        warnings=("TikTok seulement ; ne couvre pas "
                  "YouTube/Instagram.",)),
    StockSource(
        id="uppbeat", name="Uppbeat",
        kinds=(Kind.MUSIQUE,),
        licence="Licence Uppbeat gratuite (crédit exact imposé)",
        licence_per_asset=False,
        attribution=Attribution.EXACT_CREDIT,
        commercial=Commercial.CONDITIONAL,
        free_limits="Très limité : 3 téléchargements au départ "
                    "puis +1/mois, partie du catalogue, pas de "
                    "safelist en gratuit, claims possibles à faire "
                    "lever (outil Claim Release limité).",
        paid_tier="Payant = safelist ; aucun achat sans accord "
                  "Nlox.",
        platforms=_ALL, access=Access.MANUAL,
        status=Status.MANUAL_ONLY, usable_now=True,
        warnings=("Crédit exact obligatoire dans chaque "
                  "description : condition de licence, pas "
                  "politesse.",)),
    StockSource(
        id="ncs", name="NCS (NoCopyrightSounds)",
        kinds=(Kind.MUSIQUE,),
        licence="Licence NCS créateurs indépendants, crédit exact",
        licence_per_asset=False,
        attribution=Attribution.EXACT_CREDIT,
        commercial=Commercial.CONDITIONAL,
        free_limits="Utilisable par les créateurs indépendants "
                    "avec le crédit exact fourni.",
        paid_tier="", platforms=_ALL, access=Access.MANUAL,
        status=Status.MANUAL_ONLY, usable_now=True,
        warnings=("Sans le crédit exact, l'usage n'est pas "
                  "couvert.",)),
    StockSource(
        id="auboutdufil", name="Auboutdufil",
        kinds=(Kind.MUSIQUE,),
        licence="Licence par morceau, à vérifier",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Vérifier la licence par morceau avant usage "
                    "monétisé, conserver la preuve.",
        paid_tier="", platforms=_ALL, access=Access.MANUAL,
        status=Status.VERIFY_PER_ASSET, usable_now=True,
        warnings=("Ne pas présumer « tout est libre ».",)),
    StockSource(
        id="unminus", name="Unminus",
        kinds=(Kind.MUSIQUE,),
        licence="Licence par morceau, à vérifier",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Vérifier la licence par morceau avant usage "
                    "monétisé, conserver la preuve.",
        paid_tier="", platforms=_ALL, access=Access.MANUAL,
        status=Status.VERIFY_PER_ASSET, usable_now=True,
        warnings=("Ne pas présumer « tout est libre ».",)),
    # --- SFX -------------------------------------------------------
    StockSource(
        id="freesound", name="Freesound",
        kinds=(Kind.SFX,),
        licence="Licence par son (CC0/CC BY/CC BY-NC)",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Compte gratuit + credential API ; previews "
                    "avec la clé, originaux WAV via OAuth2. "
                    "Openverse couvre déjà l'essentiel sans clé.",
        paid_tier="Conditions API gratuites orientées "
                  "non-commercial : usage commercial de l'API à "
                  "négocier.",
        platforms=_ALL, access=Access.API_KEY,
        status=Status.VERIFY_PER_ASSET, usable_now=True,
        warnings=("Filtrer NC ; préférer Openverse CC0 sans clé. "
                  "Clé uniquement via coffre, jamais en chat/code.",)),
    StockSource(
        id="lasonotheque", name="LaSonothèque",
        kinds=(Kind.SFX,),
        licence="Licence par son, à vérifier",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="Vérifier la licence par son avant usage "
                    "monétisé, conserver la preuve.",
        paid_tier="", platforms=_ALL, access=Access.MANUAL,
        status=Status.VERIFY_PER_ASSET, usable_now=True,
        warnings=("Ne pas présumer « tout est libre ».",)),
    StockSource(
        id="elevenlabs_sfx", name="ElevenLabs Sound Effects",
        kinds=(Kind.SFX,),
        licence="Droits commerciaux selon le plan/compte utilisé",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.CONDITIONAL,
        free_limits="À vérifier sur le compte réel avant "
                    "intégration.",
        paid_tier="Droits commerciaux liés au plan ; aucun achat "
                  "sans accord Nlox.",
        platforms=_ALL, access=Access.MANUAL,
        status=Status.VERIFY_PER_ASSET, usable_now=False,
        warnings=("Ne pas présumer gratuit = commercial.",)),
    StockSource(
        id="voicy", name="Voicy",
        kinds=(Kind.SFX,),
        licence="Gratuit non protégé ; offre « royalty free » "
                "protégée = Voicy Premium payante",
        licence_per_asset=True, attribution=Attribution.PER_ASSET,
        commercial=Commercial.RISKY,
        free_limits="Sons/memes gratuits populaires : aucune "
                    "garantie anti-copyright.",
        paid_tier="Premium payante avec vérification des chaînes "
                  "liées ; aucun achat sans accord Nlox.",
        platforms=_ALL, access=Access.MANUAL,
        status=Status.RISKY_FREE, usable_now=False,
        warnings=("En gratuit, traiter comme risque, surtout "
                  "memes/extraits iconiques.",)),
)

_PAR_ID = {s.id: s for s in SOURCES}

#: Proposition MCP non enregistrée (voir docstring du module).
#: Ne jamais l'exposer sans décision Nlox sur le budget hors-cœur
#: et inscription au registre gelé.
MCP_TOOL_PROPOSAL = {
    "name": "yourcut.stock_source_list",
    "registered": False,
    "scope": "quantum:yourcut:read",
    "reason_fr": "Registre gelé cœur 72, budget hors-cœur I plein "
                 "(5/5) ; aucun nom réservé ne décrit ce catalogue. "
                 "Branchement prêt via list_sources() si Nlox "
                 "augmente/réaffecte un budget hors-cœur.",
    "arguments": {
        "kind": "enum clip|musique|sfx (optionnel)",
        "status": "enum statut (optionnel)",
        "platform": "youtube|tiktok|instagram (optionnel)",
        "usable_only": "booléen (défaut false)",
    },
}


def get_source(source_id: str) -> Optional[StockSource]:
    return _PAR_ID.get(source_id)


def list_sources(kind: Optional[str] = None,
                 status: Optional[str] = None,
                 platform: Optional[str] = None,
                 usable_only: bool = False) -> dict[str, Any]:
    """Liste filtrée, forme JSON stable (CLI + futur MCP lecture).

    ``platform`` garde les sources couvrant toutes les plateformes
    plus celles de la plateforme demandée. Filtre inconnu =
    ``ValueError`` explicite, jamais une liste vide silencieuse.
    """
    kind_enum = None
    if kind is not None:
        try:
            kind_enum = Kind(kind)
        except ValueError:
            raise ValueError(
                f"kind inconnu : {kind!r} "
                f"(attendu {[k.value for k in Kind]})") from None
    status_enum = None
    if status is not None:
        try:
            status_enum = Status(status)
        except ValueError:
            raise ValueError(
                f"status inconnu : {status!r} "
                f"(attendu {[s.value for s in Status]})") from None
    selected = []
    for source in SOURCES:
        if kind_enum is not None and kind_enum not in source.kinds:
            continue
        if status_enum is not None and source.status is not status_enum:
            continue
        if platform is not None and "all" not in source.platforms \
                and platform not in source.platforms:
            continue
        if usable_only and not source.usable_now:
            continue
        selected.append(source.to_dict())
    return {
        "catalogue_version": CATALOGUE_VERSION,
        "catalogue_date": CATALOGUE_DATE,
        "count": len(selected),
        "sources": selected,
        "mcp_tool": dict(MCP_TOOL_PROPOSAL),
    }


def check_usage(source_id: str,
                licence_label: Optional[str] = None,
                attribution_provided: bool = False,
                commercial: bool = True,
                platform: Optional[str] = None,
                allow_share_alike: bool = False) -> dict[str, Any]:
    """Garde-fou avant usage d'un asset d'une source du catalogue.

    Verdict ``refused`` / ``warning`` / ``ok`` avec raisons en
    français. ``ok`` ne garantit jamais zéro réclamation Content
    ID : conserver la preuve de licence par asset reste requis.
    """
    source = get_source(source_id)
    if source is None:
        return {"source": source_id, "verdict": "refused",
                "reasons_fr": [f"Source inconnue du catalogue : "
                               f"{source_id!r}. Aucun usage sans "
                               "licence claire."]}
    refused: list[str] = []
    warnings: list[str] = list(source.warnings)
    label = (licence_label or "").strip().upper()
    # Jetons licence (CC BY-NC-ND, SA…) : jamais de sous-chaîne,
    # sinon « LICENCE »/« NCS » déclencheraient NC à tort.
    tokens = {t for t in
              re.split(r"[^A-Z0-9]+", label) if t}

    if source.status is Status.PAUSED_USER_DECISION:
        refused.append(
            "Source en pause par décision de Nlox (2026-12-15) : "
            "ne pas l'utiliser ni relancer son connecteur sans "
            "qu'il rouvre explicitement le sujet.")
    if source.status is Status.RISKY_FREE:
        warnings.append(
            "Gratuit non protégé : risque de réclamation, "
            "surtout memes/extraits iconiques.")
    if platform is not None and "all" not in source.platforms \
            and platform not in source.platforms:
        refused.append(
            f"Licence limitée à {list(source.platforms)} : ne "
            f"couvre pas {platform!r}.")
    if commercial and source.commercial is Commercial.NO:
        refused.append("Usage commercial non couvert par cette "
                       "source.")
    if label:
        if "RESTRICTED" in label:
            refused.append("Asset Restricted : écarté (Free "
                           "License seulement).")
        if commercial and ("NC" in tokens
                           or "NONCOMMERCIAL" in tokens):
            refused.append("Licence NC : interdite pour un usage "
                           "monétisé.")
        if "ND" in tokens:
            refused.append("Licence ND : interdite pour un usage "
                           "modifié (montage) ou monétisé.")
        if "SA" in tokens and not allow_share_alike:
            refused.append("Licence SA (partage à l'identique) : "
                           "éviter sauf accord explicite de Nlox.")
    elif source.licence_per_asset:
        warnings.append(
            "Licence exacte de l'asset non fournie : vérifier le "
            "fichier et conserver la preuve avant usage.")
    if source.attribution in (Attribution.REQUIRED,
                              Attribution.EXACT_CREDIT) \
            and not attribution_provided:
        refused.append(
            "Attribution obligatoire/exacte non fournie : "
            "condition de licence, usage refusé sans le crédit.")
    if source.attribution is Attribution.PER_ASSET and label \
            and "BY" in tokens and not attribution_provided:
        refused.append("Licence CC BY : crédit obligatoire non "
                       "fourni.")
    verdict = "refused" if refused else (
        "warning" if warnings else "ok")
    return {
        "source": source.id, "verdict": verdict,
        "reasons_fr": refused,
        "warnings_fr": warnings,
        "proof_reminder_fr": "Conserver la preuve par asset : "
                             "source, URL, "
                             "auteur, licence exacte, crédit à "
                             "publier, date, hash du fichier. "
                             "Aucune source ne garantit zéro "
                             "réclamation Content ID.",
    }


def validate_catalogue() -> list[str]:
    """Erreurs internes du catalogue (vide = cohérent)."""
    errors: list[str] = []
    seen: set[str] = set()
    for source in SOURCES:
        if source.id in seen:
            errors.append(f"doublon_id:{source.id}")
        seen.add(source.id)
        if not source.kinds:
            errors.append(f"sans_kind:{source.id}")
        if not source.licence.strip():
            errors.append(f"sans_licence:{source.id}")
        if not source.platforms:
            errors.append(f"sans_plateforme:{source.id}")
        if source.status is Status.PAUSED_USER_DECISION \
                and source.usable_now:
            errors.append(f"pause_mais_utilisable:{source.id}")
        if source.commercial is Commercial.PLATFORM_ONLY \
                and source.platforms == _ALL:
            errors.append(f"platform_only_sans_plateforme:"
                          f"{source.id}")
    for kind in Kind:
        if not any(kind in s.kinds for s in SOURCES):
            errors.append(f"kind_sans_source:{kind.value}")
    pixabay = get_source("pixabay")
    if pixabay is None or pixabay.status is not \
            Status.PAUSED_USER_DECISION or pixabay.usable_now:
        errors.append("pixabay_pause_absente")
    pexels = get_source("pexels")
    if pexels is None or pexels.status is not \
            Status.API_KEYS_PAUSED:
        errors.append("pexels_cles_pause_absente")
    return errors

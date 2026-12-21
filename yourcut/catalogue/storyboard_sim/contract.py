"""Prototype pur — contrat storyboard « script → plans IA ».

Catalogue 1320 : n° 612 (génération de storyboards) et n° 1264
(gestion des storyboards), tous deux ``a_creer``. Ce prototype simule
le contrat manquant, en logique pure (bibliothèque standard seule,
aucune E/S, aucun réseau, aucune horloge implicite) :

- **script borné** : scènes en nombre borné, textes bornés sans
  caractère de contrôle, durée cible par scène en **rationnel exact**
  (``Duration(num, den)`` normalisée, jamais de flottant) ;
- **plans IA bornés** : nombre total et par scène bornés, cadrage et
  mouvement de caméra en listes fermées, prompt borné, durée par plan
  bornée et **alignée sur la grille d'images** du fps (liste fermée) —
  un plan de 1/3 s à 25 fps est refusé, pas arrondi ;
- **fidélité au script** : chaque scène est couverte par au moins un
  plan, les plans suivent l'ordre des scènes sans y revenir, et la
  somme rationnelle des plans d'une scène égale **exactement** sa
  durée cible ; l'IA ne peut ni inventer une scène, ni allonger le film ;
- **assets par ID seulement** : personnages/lieux/accessoires/styles/
  voix/musiques référencés par identifiant opaque, licence déclarée en
  liste fermée obligatoire, et un plan ne peut référencer que les
  assets déclarés dans sa scène — aucun chemin, aucune URL, aucun
  média embarqué, et **aucun champ de média généré** dans le contrat ;
- **aperçu avant timeline** : un storyboard naît sans aperçu et ne
  peut être ni approuvé ni inséré ainsi ; l'aperçu (planche) couvre
  exactement un panneau ``pv_<sha256>`` par plan, dans l'ordre, lié au
  ``storyboard_hash`` exact, avec expiration ;
- **gate fail-closed** : aperçu absent, hash vu divergent, aperçu
  expiré/pas encore valide, storyboard remplacé, rejeu, registre plein
  = refus typé, aucun reçu. L'insertion timeline est **simulée**
  (opérations rationnelles cumulées, ``simulated=True``) et à usage
  unique ; rien n'est généré, rendu ni écrit dans un projet.

``draft_from_script`` fournit le découpage déterministe de référence
(script → plans) qu'une IA peut proposer de remplacer via
``build_storyboard`` ; les deux passent par la même validation.

Non câblé : ni génération d'image/vidéo, ni rendu de planche, ni
moteur Craft/MLT, ni transport MCP (dernière étape). Voir
``docs/catalogue/storyboard-sim.md``.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, floor
from typing import Any, Mapping, Optional

__all__ = [
    "ALLOWED_FPS",
    "ALLOWED_LICENCES",
    "ASSET_KINDS",
    "CAMERA_MOVES",
    "CAMERA_SHOTS",
    "CONTRACT_VERSION",
    "MAX_ASSETS",
    "MAX_ASSETS_PER_SCENE",
    "MAX_ASSETS_PER_SHOT",
    "MAX_PREVIEW_TTL_SECONDS",
    "MAX_SCENES",
    "MAX_SHOTS",
    "MAX_SHOTS_PER_SCENE",
    "MAX_SHOT_DURATION",
    "MAX_TOTAL_DURATION",
    "MIN_SHOT_DURATION",
    "ApprovedStoryboard",
    "ApprovalReceipt",
    "AssetRef",
    "Duration",
    "PanelRef",
    "PreviewBinding",
    "Script",
    "ScriptScene",
    "Shot",
    "Storyboard",
    "StoryboardGate",
    "StoryboardRefusal",
    "TimelineInsertResult",
    "TimelineOp",
    "attach_preview",
    "build_storyboard",
    "draft_from_script",
    "storyboard_from_dict",
    "storyboard_to_dict",
]

CONTRACT_VERSION = "yourcut.storyboard-sim/1"

MAX_SCENES = 64
MAX_SHOTS = 256
MAX_SHOTS_PER_SCENE = 32
MAX_ASSETS = 128
MAX_ASSETS_PER_SCENE = 8
MAX_ASSETS_PER_SHOT = 8
MAX_TITLE_CHARS = 120
MAX_HEADING_CHARS = 120
MAX_TEXT_CHARS = 500
MAX_PREVIEW_TTL_SECONDS = 900
MAX_GATE_REGISTRY = 10_000

MIN_SHOT_DURATION = Fraction(1, 4)       # 0,25 s : en dessous, illisible
MAX_SHOT_DURATION = Fraction(30, 1)      # 30 s par plan IA au plus
MAX_SCENE_DURATION = Fraction(600, 1)    # 10 min par scène
MAX_TOTAL_DURATION = Fraction(3600, 1)   # 1 h de storyboard au plus
_MAX_RATIONAL_DEN = 100_000

# (numérateur, dénominateur) — liste fermée, pas de fps libre.
ALLOWED_FPS = (
    (24000, 1001), (24, 1), (25, 1), (30000, 1001), (30, 1),
    (50, 1), (60000, 1001), (60, 1),
)

CAMERA_SHOTS = (
    "plan_tres_large", "plan_large", "plan_moyen", "plan_americain",
    "gros_plan", "tres_gros_plan", "plan_detail", "vue_aerienne",
)
CAMERA_MOVES = (
    "fixe", "panoramique", "travelling_avant", "travelling_arriere",
    "travelling_lateral", "grue", "main_levee", "zoom_avant",
    "zoom_arriere",
)
ASSET_KINDS = (
    "personnage", "lieu", "accessoire", "style", "voix", "musique",
)
# Licence *déclarée* en liste fermée simulée ; aucun registre consulté.
ALLOWED_LICENCES = frozenset({
    "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT", "Apache-2.0",
    "propriete-utilisateur", "licence-commerciale-declaree",
})

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
_PANEL_RE = re.compile(r"^pv_[0-9a-f]{64}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_BIDI_CONTROLS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")

# Clés désignant un chemin libre, des octets ou un média déjà généré :
# refus explicite — ce contrat ne transporte que des IDs et du texte.
_FORBIDDEN_KEYS = frozenset({
    "path", "file", "filename", "filepath", "url", "uri", "href",
    "data", "base64", "bytes", "content", "command", "shell",
    "generated_asset_id", "generated_media", "media", "video",
    "image", "audio", "render", "output",
})


class StoryboardRefusal(ValueError):
    """Refus typé du contrat ; ``code`` stable, message en français."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _refuse(code: str, message: str) -> StoryboardRefusal:
    return StoryboardRefusal(code, message)


def _check_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _refuse(
            "invalid_input",
            f"{field} doit être un identifiant opaque (lettres/chiffres"
            "/-_ , 3 à 128 caractères), jamais un chemin ni une URL.")
    return value


def _check_int(value: Any, field: str, lo: int, hi: int) -> int:
    # type() exact : True/1.0/"3" ne sont pas des entiers du contrat.
    if type(value) is not int or not lo <= value <= hi:
        raise _refuse(
            "invalid_input",
            f"{field} : entier {lo}..{hi} requis.")
    return value


def _check_text(value: Any, field: str, max_chars: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _refuse("invalid_input", f"{field} : texte non vide requis.")
    if len(value) > max_chars:
        raise _refuse(
            "invalid_input", f"{field} dépasse {max_chars} caractères.")
    if any(ord(c) < 0x20 or ord(c) == 0x7F
           or 0xD800 <= ord(c) <= 0xDFFF for c in value) \
            or (_BIDI_CONTROLS & set(value)):
        raise _refuse(
            "invalid_input",
            f"{field} contient un caractère de contrôle interdit.")
    return value


def _check_asset_ids(value: Any, field: str, cap: int) -> tuple[str, ...]:
    if type(value) is not tuple or len(value) > cap:
        raise _refuse(
            "invalid_input",
            f"{field} : tuple d'au plus {cap} asset_id requis.")
    for asset_id in value:
        _check_id(asset_id, f"{field}[]")
    if len(set(value)) != len(value):
        raise _refuse("invalid_input", f"{field} : asset_id en double.")
    return value


def _check_fps(fps_num: Any, fps_den: Any) -> tuple[int, int]:
    if (fps_num, fps_den) not in ALLOWED_FPS \
            or type(fps_num) is not int or type(fps_den) is not int:
        raise _refuse(
            "invalid_input",
            f"fps {fps_num!r}/{fps_den!r} hors liste fermée {ALLOWED_FPS}.")
    return fps_num, fps_den


def _canonical_hash(domain: str, payload: Mapping[str, Any]) -> str:
    raw = json.dumps(
        {"domain": domain, "payload": payload},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _check_keys(mapping: Any, allowed: frozenset, name: str) -> Mapping:
    if not isinstance(mapping, Mapping):
        raise _refuse("invalid_input", f"{name} : objet requis.")
    keys = set(mapping.keys())
    forbidden = keys & _FORBIDDEN_KEYS
    if forbidden:
        raise _refuse(
            "free_path_forbidden",
            f"{name} : clé(s) {sorted(forbidden)} interdite(s) — assets "
            "par ID seulement, aucun chemin/URL/octets/média généré.")
    if keys != allowed:
        raise _refuse(
            "invalid_input",
            f"{name} : clés exactes {sorted(allowed)} requises, reçu "
            f"{sorted(str(k) for k in keys)}.")
    return mapping


# ---------------------------------------------------------------- durées


@dataclass(frozen=True)
class Duration:
    """Durée rationnelle exacte en secondes, normalisée (2/4 → 1/2).

    Zéro est représentable (début de timeline) ; les bornes métier
    (plan, scène, total) sont vérifiées par leurs porteurs.
    """

    num: int
    den: int

    def __post_init__(self) -> None:
        _check_int(self.num, "duration.num", 0, 3600 * _MAX_RATIONAL_DEN)
        _check_int(self.den, "duration.den", 1, _MAX_RATIONAL_DEN)
        frac = Fraction(self.num, self.den)
        if frac > MAX_TOTAL_DURATION:
            raise _refuse(
                "duration_out_of_bounds",
                f"durée {frac} s > plafond {MAX_TOTAL_DURATION} s.")
        object.__setattr__(self, "num", frac.numerator)
        object.__setattr__(self, "den", frac.denominator)

    @property
    def fraction(self) -> Fraction:
        return Fraction(self.num, self.den)

    def frames_at(self, fps_num: int, fps_den: int) -> int:
        """Nombre d'images exact, ou refus si hors grille (pas d'arrondi)."""
        _check_fps(fps_num, fps_den)
        frames = self.fraction * Fraction(fps_num, fps_den)
        if frames.denominator != 1:
            raise _refuse(
                "duration_not_frame_aligned",
                f"durée {self.num}/{self.den} s non alignée sur la "
                f"grille {fps_num}/{fps_den} fps ({frames} images) : "
                "refusée, aucun arrondi silencieux.")
        return frames.numerator

    def to_dict(self) -> dict[str, Any]:
        return {"num": self.num, "den": self.den}

    @classmethod
    def from_dict(cls, data: Any, name: str = "duration") -> "Duration":
        m = _check_keys(data, frozenset({"num", "den"}), name)
        return cls(num=m["num"], den=m["den"])

    @classmethod
    def from_fraction(cls, frac: Fraction) -> "Duration":
        return cls(num=frac.numerator, den=frac.denominator)


def _revalidate_duration(value: Any, field: str) -> Duration:
    if type(value) is not Duration:
        raise _refuse("invalid_input", f"{field} : Duration requise.")
    try:
        return Duration(num=value.num, den=value.den)
    except AttributeError as exc:
        raise _refuse(
            "invalid_input", f"{field} forgée ou incomplète : {exc}.") from exc


# ---------------------------------------------------------------- entrées


@dataclass(frozen=True)
class AssetRef:
    """Asset référencé par ID seulement. ``licence=None`` est
    représentable (état déclaré) mais tout storyboard le refuse."""

    asset_id: str
    kind: str
    label: str
    licence: Optional[str] = None

    def __post_init__(self) -> None:
        _check_id(self.asset_id, "asset_id")
        if self.kind not in ASSET_KINDS:
            raise _refuse(
                "invalid_input",
                f"kind hors liste fermée {ASSET_KINDS} : {self.kind!r}.")
        _check_text(self.label, "label", MAX_TITLE_CHARS)
        if self.licence is not None and (
                not isinstance(self.licence, str)
                or len(self.licence) > 64):
            raise _refuse(
                "invalid_input", "licence : chaîne courte ou None requise.")

    def to_dict(self) -> dict[str, Any]:
        return {"asset_id": self.asset_id, "kind": self.kind,
                "label": self.label, "licence": self.licence}


def _check_licence(asset: AssetRef) -> None:
    if asset.licence is None or not asset.licence.strip():
        raise _refuse(
            "licence_missing",
            f"Asset {asset.asset_id} sans licence déclarée : refusé.")
    if asset.licence not in ALLOWED_LICENCES:
        raise _refuse(
            "licence_unknown",
            f"Licence « {asset.licence} » de l'asset {asset.asset_id} "
            "hors liste fermée simulée : refusée.")


@dataclass(frozen=True)
class ScriptScene:
    scene_id: str
    heading: str
    action: str
    target_duration: Duration
    asset_ids: tuple[str, ...] = ()
    dialogue: Optional[str] = None

    def __post_init__(self) -> None:
        _check_id(self.scene_id, "scene_id")
        _check_text(self.heading, "heading", MAX_HEADING_CHARS)
        _check_text(self.action, "action", MAX_TEXT_CHARS)
        duration = _revalidate_duration(self.target_duration,
                                        "target_duration")
        if not Fraction(0) < duration.fraction <= MAX_SCENE_DURATION:
            raise _refuse(
                "duration_out_of_bounds",
                f"scène {self.scene_id} : durée cible "
                f"{duration.fraction} s hors (0, {MAX_SCENE_DURATION}] s.")
        _check_asset_ids(self.asset_ids, "scene.asset_ids",
                         MAX_ASSETS_PER_SCENE)
        if self.dialogue is not None:
            _check_text(self.dialogue, "dialogue", MAX_TEXT_CHARS)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scene_id": self.scene_id, "heading": self.heading,
            "action": self.action,
            "target_duration": self.target_duration.to_dict(),
            "asset_ids": list(self.asset_ids),
            "dialogue": self.dialogue,
        }


@dataclass(frozen=True)
class Script:
    script_id: str
    title: str
    scenes: tuple[ScriptScene, ...]

    def __post_init__(self) -> None:
        _check_id(self.script_id, "script_id")
        _check_text(self.title, "title", MAX_TITLE_CHARS)
        if type(self.scenes) is not tuple \
                or not 1 <= len(self.scenes) <= MAX_SCENES:
            raise _refuse(
                "invalid_input",
                f"scenes : tuple de 1..{MAX_SCENES} scènes requis.")
        if any(type(s) is not ScriptScene for s in self.scenes):
            raise _refuse(
                "invalid_input", "scenes ne contient que des ScriptScene.")
        for scene in self.scenes:  # objets forgés sans __init__ inclus
            try:
                scene.__post_init__()
            except AttributeError as exc:
                raise _refuse(
                    "invalid_input",
                    f"scène forgée ou incomplète : {exc}.") from exc
        ids = [s.scene_id for s in self.scenes]
        if len(set(ids)) != len(ids):
            raise _refuse("invalid_input", "scene_id en double dans le script.")
        if self.total_duration > MAX_TOTAL_DURATION:
            raise _refuse(
                "duration_out_of_bounds",
                f"script de {self.total_duration} s > plafond "
                f"{MAX_TOTAL_DURATION} s.")

    @property
    def total_duration(self) -> Fraction:
        return sum((s.target_duration.fraction for s in self.scenes),
                   Fraction(0))

    @property
    def script_hash(self) -> str:
        return _canonical_hash(
            "yourcut.storyboard-sim/script/1", self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {"script_id": self.script_id, "title": self.title,
                "scenes": [s.to_dict() for s in self.scenes]}


@dataclass(frozen=True)
class Shot:
    """Plan proposé par l'IA : intention visuelle, aucun média généré."""

    shot_id: str
    scene_id: str
    index: int
    prompt: str
    camera: str
    movement: str
    duration: Duration
    asset_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_id(self.shot_id, "shot_id")
        _check_id(self.scene_id, "scene_id")
        _check_int(self.index, "index", 0, MAX_SHOTS - 1)
        _check_text(self.prompt, "prompt", MAX_TEXT_CHARS)
        if self.camera not in CAMERA_SHOTS:
            raise _refuse(
                "invalid_input",
                f"camera hors liste fermée {CAMERA_SHOTS} : "
                f"{self.camera!r}.")
        if self.movement not in CAMERA_MOVES:
            raise _refuse(
                "invalid_input",
                f"movement hors liste fermée {CAMERA_MOVES} : "
                f"{self.movement!r}.")
        duration = _revalidate_duration(self.duration, "shot.duration")
        if not MIN_SHOT_DURATION <= duration.fraction <= MAX_SHOT_DURATION:
            raise _refuse(
                "duration_out_of_bounds",
                f"plan {self.shot_id} : durée {duration.fraction} s "
                f"hors [{MIN_SHOT_DURATION}, {MAX_SHOT_DURATION}] s.")
        _check_asset_ids(self.asset_ids, "shot.asset_ids",
                         MAX_ASSETS_PER_SHOT)

    def to_dict(self) -> dict[str, Any]:
        return {
            "shot_id": self.shot_id, "scene_id": self.scene_id,
            "index": self.index, "prompt": self.prompt,
            "camera": self.camera, "movement": self.movement,
            "duration": self.duration.to_dict(),
            "asset_ids": list(self.asset_ids),
        }


# ---------------------------------------------------------------- aperçu


@dataclass(frozen=True)
class PanelRef:
    """Panneau d'aperçu d'un plan, adressé par contenu — jamais d'octets."""

    shot_id: str
    panel_asset_id: str

    def __post_init__(self) -> None:
        _check_id(self.shot_id, "panel.shot_id")
        if not isinstance(self.panel_asset_id, str) \
                or not _PANEL_RE.match(self.panel_asset_id):
            raise _refuse(
                "free_path_forbidden",
                "panel_asset_id : pv_<sha256 hex> requis — aucun "
                "chemin libre, URL ou identifiant arbitraire.")

    def to_dict(self) -> dict[str, Any]:
        return {"shot_id": self.shot_id,
                "panel_asset_id": self.panel_asset_id}


@dataclass(frozen=True)
class PreviewBinding:
    """Planche d'aperçu liée au storyboard exact (aucun rendu ici)."""

    preview_id: str
    storyboard_hash: str
    panels: tuple[PanelRef, ...]
    created_at_s: int
    expires_at_s: int

    def __post_init__(self) -> None:
        _check_id(self.preview_id, "preview_id")
        if not isinstance(self.storyboard_hash, str) \
                or not _SHA256_HEX_RE.match(self.storyboard_hash):
            raise _refuse(
                "invalid_input",
                "storyboard_hash : sha256 hexadécimal requis.")
        if type(self.panels) is not tuple \
                or not 1 <= len(self.panels) <= MAX_SHOTS:
            raise _refuse(
                "invalid_input",
                f"panels : tuple de 1..{MAX_SHOTS} panneaux requis.")
        if any(type(p) is not PanelRef for p in self.panels):
            raise _refuse(
                "invalid_input", "panels ne contient que des PanelRef.")
        for panel in self.panels:
            try:
                panel.__post_init__()
            except AttributeError as exc:
                raise _refuse(
                    "invalid_input",
                    f"panneau forgé ou incomplet : {exc}.") from exc
        if len({p.shot_id for p in self.panels}) != len(self.panels):
            raise _refuse("invalid_input", "panneau en double pour un plan.")
        if len({p.panel_asset_id for p in self.panels}) != len(self.panels):
            raise _refuse(
                "preview_unchanged",
                "deux plans partagent le même panneau : planche "
                "ambiguë, refusée.")
        _check_int(self.created_at_s, "created_at_s", 0, 2**53)
        _check_int(self.expires_at_s, "expires_at_s", 0, 2**53)
        if not 0 < self.expires_at_s - self.created_at_s \
                <= MAX_PREVIEW_TTL_SECONDS:
            raise _refuse(
                "invalid_input",
                f"durée de vie d'aperçu 1..{MAX_PREVIEW_TTL_SECONDS} s "
                "requise.")

    @property
    def preview_hash(self) -> str:
        return _canonical_hash(
            "yourcut.storyboard-sim/preview/1", self._fields())

    def _fields(self) -> dict[str, Any]:
        return {
            "preview_id": self.preview_id,
            "storyboard_hash": self.storyboard_hash,
            "panels": [p.to_dict() for p in self.panels],
            "created_at_s": self.created_at_s,
            "expires_at_s": self.expires_at_s,
        }

    def to_dict(self) -> dict[str, Any]:
        d = self._fields()
        d["preview_hash"] = self.preview_hash
        return d


# ------------------------------------------------------------- storyboard


@dataclass(frozen=True)
class Storyboard:
    """Script + assets + plans IA validés. Le hash exclut l'aperçu
    (sinon liaison circulaire) ; l'aperçu, s'il existe, porte ce hash
    et couvre exactement les plans, dans l'ordre."""

    script: Script
    assets: tuple[AssetRef, ...]
    shots: tuple[Shot, ...]
    fps_num: int
    fps_den: int
    preview: Optional[PreviewBinding] = None

    def __post_init__(self) -> None:
        if type(self.script) is not Script:
            raise _refuse("invalid_input", "script : Script requis.")
        try:
            self.script.__post_init__()
        except AttributeError as exc:
            raise _refuse(
                "invalid_input",
                f"script forgé ou incomplet : {exc}.") from exc
        _check_fps(self.fps_num, self.fps_den)
        if type(self.assets) is not tuple or len(self.assets) > MAX_ASSETS:
            raise _refuse(
                "invalid_input",
                f"assets : tuple d'au plus {MAX_ASSETS} AssetRef requis.")
        if any(type(a) is not AssetRef for a in self.assets):
            raise _refuse(
                "invalid_input", "assets ne contient que des AssetRef.")
        for asset in self.assets:
            try:
                asset.__post_init__()
            except AttributeError as exc:
                raise _refuse(
                    "invalid_input",
                    f"asset forgé ou incomplet : {exc}.") from exc
            _check_licence(asset)
        asset_ids = [a.asset_id for a in self.assets]
        if len(set(asset_ids)) != len(asset_ids):
            raise _refuse("invalid_input", "asset_id en double.")
        known_assets = set(asset_ids)

        scenes = {s.scene_id: s for s in self.script.scenes}
        for scene in self.script.scenes:
            unknown = set(scene.asset_ids) - known_assets
            if unknown:
                raise _refuse(
                    "unknown_asset",
                    f"scène {scene.scene_id} : asset(s) inconnu(s) "
                    f"{sorted(unknown)} — déclarer l'asset par ID "
                    "avant de le référencer.")

        if type(self.shots) is not tuple \
                or not 1 <= len(self.shots) <= MAX_SHOTS:
            raise _refuse(
                "invalid_input",
                f"shots : tuple de 1..{MAX_SHOTS} plans requis.")
        if any(type(s) is not Shot for s in self.shots):
            raise _refuse("invalid_input", "shots ne contient que des Shot.")
        for shot in self.shots:
            try:
                shot.__post_init__()
            except AttributeError as exc:
                raise _refuse(
                    "invalid_input",
                    f"plan forgé ou incomplet : {exc}.") from exc
        if len({s.shot_id for s in self.shots}) != len(self.shots):
            raise _refuse("invalid_input", "shot_id en double.")
        for position, shot in enumerate(self.shots):
            if shot.index != position:
                raise _refuse(
                    "invalid_input",
                    f"plans non contigus : position {position}, index "
                    f"déclaré {shot.index} ({shot.shot_id}).")

        scene_order = {s.scene_id: i
                       for i, s in enumerate(self.script.scenes)}
        per_scene: dict[str, list[Shot]] = {sid: [] for sid in scenes}
        last_scene_pos = -1
        for shot in self.shots:
            scene = scenes.get(shot.scene_id)
            if scene is None:
                raise _refuse(
                    "unknown_scene",
                    f"plan {shot.shot_id} : scène inconnue "
                    f"{shot.scene_id} — l'IA n'invente pas de scène.")
            pos = scene_order[shot.scene_id]
            if pos < last_scene_pos:
                raise _refuse(
                    "invalid_input",
                    f"plan {shot.shot_id} revient à la scène "
                    f"{shot.scene_id} après l'avoir quittée : ordre "
                    "du script non respecté.")
            last_scene_pos = pos
            unknown = set(shot.asset_ids) - known_assets
            if unknown:
                raise _refuse(
                    "unknown_asset",
                    f"plan {shot.shot_id} : asset(s) inconnu(s) "
                    f"{sorted(unknown)}.")
            outside = set(shot.asset_ids) - set(scene.asset_ids)
            if outside:
                raise _refuse(
                    "asset_outside_scene",
                    f"plan {shot.shot_id} : asset(s) {sorted(outside)} "
                    f"non déclaré(s) dans la scène {scene.scene_id} — "
                    "pas de personnage/lieu inventé en cours de plan.")
            shot.duration.frames_at(self.fps_num, self.fps_den)
            per_scene[shot.scene_id].append(shot)

        for scene in self.script.scenes:
            scene_shots = per_scene[scene.scene_id]
            if not scene_shots:
                raise _refuse(
                    "scene_uncovered",
                    f"scène {scene.scene_id} sans aucun plan : "
                    "storyboard incomplet, refusé.")
            if len(scene_shots) > MAX_SHOTS_PER_SCENE:
                raise _refuse(
                    "too_many_shots",
                    f"scène {scene.scene_id} : {len(scene_shots)} plans "
                    f"> plafond {MAX_SHOTS_PER_SCENE}.")
            total = sum((s.duration.fraction for s in scene_shots),
                        Fraction(0))
            if total != scene.target_duration.fraction:
                raise _refuse(
                    "duration_mismatch",
                    f"scène {scene.scene_id} : plans totalisant "
                    f"{total} s, cible script "
                    f"{scene.target_duration.fraction} s — égalité "
                    "rationnelle exacte requise, aucun ajustement "
                    "silencieux.")

        if self.preview is not None:
            if type(self.preview) is not PreviewBinding:
                raise _refuse(
                    "invalid_input", "preview : PreviewBinding requis.")
            try:
                self.preview.__post_init__()
            except AttributeError as exc:
                raise _refuse(
                    "invalid_input",
                    f"aperçu forgé ou incomplet : {exc}.") from exc
            if self.preview.storyboard_hash != self.storyboard_hash:
                raise _refuse(
                    "preview_hash_mismatch",
                    "aperçu lié à un autre storyboard : refusé. "
                    "Rendre une nouvelle planche pour ce storyboard "
                    "exact.")
            panel_shots = [p.shot_id for p in self.preview.panels]
            if panel_shots != [s.shot_id for s in self.shots]:
                raise _refuse(
                    "preview_incomplete",
                    "la planche doit couvrir exactement un panneau "
                    "par plan, dans l'ordre des plans : refusée.")

    @property
    def total_duration(self) -> Fraction:
        return sum((s.duration.fraction for s in self.shots), Fraction(0))

    def _content_dict(self) -> dict[str, Any]:
        return {
            "version": CONTRACT_VERSION,
            "script": self.script.to_dict(),
            "assets": [a.to_dict() for a in self.assets],
            "shots": [s.to_dict() for s in self.shots],
            "fps_num": self.fps_num,
            "fps_den": self.fps_den,
        }

    @property
    def storyboard_hash(self) -> str:
        return _canonical_hash(
            "yourcut.storyboard-sim/storyboard/1", self._content_dict())

    @property
    def storyboard_id(self) -> str:
        return f"sb_{self.storyboard_hash[:16]}"


def build_storyboard(script: Script, assets: tuple[AssetRef, ...],
                     shots: tuple[Shot, ...], *, fps_num: int,
                     fps_den: int) -> Storyboard:
    """Valide une proposition de plans IA contre le script exact.

    Le storyboard retourné n'a **pas** d'aperçu : approbation et
    insertion timeline impossibles avant ``attach_preview``.
    """
    return Storyboard(script=script, assets=assets, shots=shots,
                      fps_num=fps_num, fps_den=fps_den, preview=None)


def draft_from_script(script: Script, assets: tuple[AssetRef, ...], *,
                      fps_num: int, fps_den: int,
                      max_shot_duration: Duration = Duration(8, 1),
                      ) -> Storyboard:
    """Découpage déterministe de référence : script → plans.

    Chaque scène est découpée en images entières aussi égales que
    possible (reste distribué aux premiers plans), donc durées
    rationnelles exactes alignées fps, somme = cible de la scène.
    Premier plan de scène en ``plan_large``, suivants en
    ``plan_moyen``, mouvement ``fixe``, prompt = intitulé + action
    (le dialogue n'est pas un prompt visuel). Refus si une scène est
    trop courte pour un plan lisible ou exige trop de plans.
    """
    if type(script) is not Script:
        raise _refuse("invalid_input", "script : Script requis.")
    try:
        script.__post_init__()
    except AttributeError as exc:
        raise _refuse(
            "invalid_input", f"script forgé ou incomplet : {exc}.") from exc
    _check_fps(fps_num, fps_den)
    cap = _revalidate_duration(max_shot_duration, "max_shot_duration")
    if not MIN_SHOT_DURATION <= cap.fraction <= MAX_SHOT_DURATION:
        raise _refuse(
            "duration_out_of_bounds",
            f"max_shot_duration {cap.fraction} s hors "
            f"[{MIN_SHOT_DURATION}, {MAX_SHOT_DURATION}] s.")
    fps = Fraction(fps_num, fps_den)
    max_frames = floor(cap.fraction * fps)
    min_frames = ceil(MIN_SHOT_DURATION * fps)

    shots: list[Shot] = []
    for scene in script.scenes:
        total_frames = scene.target_duration.frames_at(fps_num, fps_den)
        count = ceil(total_frames / max_frames)
        if count > MAX_SHOTS_PER_SCENE:
            raise _refuse(
                "too_many_shots",
                f"scène {scene.scene_id} : {count} plans nécessaires "
                f"> plafond {MAX_SHOTS_PER_SCENE} ; raccourcir la "
                "scène ou relever max_shot_duration.")
        if total_frames < count * min_frames:
            raise _refuse(
                "duration_out_of_bounds",
                f"scène {scene.scene_id} de "
                f"{scene.target_duration.fraction} s trop courte pour "
                f"{count} plan(s) lisible(s) (min "
                f"{MIN_SHOT_DURATION} s).")
        base, remainder = divmod(total_frames, count)
        prompt = f"{scene.heading} — {scene.action}"
        if len(prompt) > MAX_TEXT_CHARS:
            prompt = prompt[:MAX_TEXT_CHARS - 1].rstrip() + "…"
        for i in range(count):
            frames = base + (1 if i < remainder else 0)
            index = len(shots)
            if index >= MAX_SHOTS:
                raise _refuse(
                    "too_many_shots",
                    f"storyboard > plafond {MAX_SHOTS} plans : refusé.")
            shots.append(Shot(
                shot_id=f"plan_{index + 1:04d}",
                scene_id=scene.scene_id,
                index=index,
                prompt=prompt,
                camera="plan_large" if i == 0 else "plan_moyen",
                movement="fixe",
                duration=Duration.from_fraction(Fraction(frames, 1) / fps),
                asset_ids=scene.asset_ids,
            ))
    return build_storyboard(script, assets, tuple(shots),
                            fps_num=fps_num, fps_den=fps_den)


def attach_preview(storyboard: Storyboard,
                   preview: PreviewBinding) -> Storyboard:
    """Lie une planche au storyboard ; refuse celle d'un autre."""
    storyboard = _revalidate_storyboard(storyboard)
    if type(preview) is not PreviewBinding:
        raise _refuse("invalid_input", "preview : PreviewBinding requis.")
    return replace(storyboard, preview=preview)


# ------------------------------------------------------- sérialisation


def storyboard_to_dict(storyboard: Storyboard) -> dict[str, Any]:
    d = storyboard._content_dict()
    d["preview"] = storyboard.preview.to_dict() \
        if storyboard.preview is not None else None
    d["storyboard_hash"] = storyboard.storyboard_hash
    return d


def _asset_ids_from_list(value: Any, name: str) -> tuple[str, ...]:
    if type(value) is not list:
        raise _refuse("invalid_input", f"{name} : liste requise.")
    return tuple(value)


def storyboard_from_dict(data: Any) -> Storyboard:
    """Lecture stricte d'un storyboard non fiable : tout écart = refus.

    Clés exactes à chaque niveau, clés chemin/URL/média généré
    refusées explicitement, version exacte, hash re-dérivé et comparé.
    """
    if data is None:
        raise _refuse("storyboard_absent", "aucun storyboard fourni.")
    m = _check_keys(data, frozenset({
        "version", "script", "assets", "shots", "fps_num", "fps_den",
        "preview", "storyboard_hash"}), "storyboard")
    if m["version"] != CONTRACT_VERSION:
        raise _refuse(
            "invalid_input", f"version {m['version']!r} non reconnue.")

    sm = _check_keys(m["script"], frozenset({
        "script_id", "title", "scenes"}), "script")
    if type(sm["scenes"]) is not list:
        raise _refuse("invalid_input", "script.scenes : liste requise.")
    scenes = []
    for raw in sm["scenes"]:
        cm = _check_keys(raw, frozenset({
            "scene_id", "heading", "action", "target_duration",
            "asset_ids", "dialogue"}), "scene")
        scenes.append(ScriptScene(
            scene_id=cm["scene_id"], heading=cm["heading"],
            action=cm["action"],
            target_duration=Duration.from_dict(
                cm["target_duration"], "scene.target_duration"),
            asset_ids=_asset_ids_from_list(cm["asset_ids"],
                                           "scene.asset_ids"),
            dialogue=cm["dialogue"]))
    script = Script(script_id=sm["script_id"], title=sm["title"],
                    scenes=tuple(scenes))

    if type(m["assets"]) is not list or type(m["shots"]) is not list:
        raise _refuse("invalid_input", "assets et shots : listes requises.")
    assets = []
    for raw in m["assets"]:
        am = _check_keys(raw, frozenset({
            "asset_id", "kind", "label", "licence"}), "asset")
        assets.append(AssetRef(asset_id=am["asset_id"], kind=am["kind"],
                               label=am["label"], licence=am["licence"]))
    shots = []
    for raw in m["shots"]:
        hm = _check_keys(raw, frozenset({
            "shot_id", "scene_id", "index", "prompt", "camera",
            "movement", "duration", "asset_ids"}), "shot")
        shots.append(Shot(
            shot_id=hm["shot_id"], scene_id=hm["scene_id"],
            index=hm["index"], prompt=hm["prompt"], camera=hm["camera"],
            movement=hm["movement"],
            duration=Duration.from_dict(hm["duration"], "shot.duration"),
            asset_ids=_asset_ids_from_list(hm["asset_ids"],
                                           "shot.asset_ids")))

    preview = None
    if m["preview"] is not None:
        pm = _check_keys(m["preview"], frozenset({
            "preview_id", "storyboard_hash", "panels", "created_at_s",
            "expires_at_s", "preview_hash"}), "preview")
        if type(pm["panels"]) is not list:
            raise _refuse("invalid_input", "preview.panels : liste requise.")
        panels = []
        for raw in pm["panels"]:
            nm = _check_keys(raw, frozenset({
                "shot_id", "panel_asset_id"}), "panel")
            panels.append(PanelRef(shot_id=nm["shot_id"],
                                   panel_asset_id=nm["panel_asset_id"]))
        preview = PreviewBinding(
            preview_id=pm["preview_id"],
            storyboard_hash=pm["storyboard_hash"], panels=tuple(panels),
            created_at_s=pm["created_at_s"],
            expires_at_s=pm["expires_at_s"])
        if pm["preview_hash"] != preview.preview_hash:
            raise _refuse(
                "preview_hash_mismatch",
                "preview_hash ne correspond pas à la planche : "
                "aperçu altéré ou forgé.")

    storyboard = Storyboard(script=script, assets=tuple(assets),
                            shots=tuple(shots), fps_num=m["fps_num"],
                            fps_den=m["fps_den"], preview=preview)
    if m["storyboard_hash"] != storyboard.storyboard_hash:
        raise _refuse(
            "storyboard_hash_mismatch",
            "storyboard_hash ne correspond pas au contenu : "
            "storyboard altéré ou forgé.")
    return storyboard


def _revalidate_storyboard(storyboard: Any) -> Storyboard:
    """Re-validation complète, objets forgés sans ``__init__`` inclus."""
    if type(storyboard) is not Storyboard:
        raise _refuse("storyboard_absent", "un Storyboard est requis.")
    try:
        data = storyboard_to_dict(storyboard)
    except (AttributeError, TypeError) as exc:
        raise _refuse(
            "invalid_input",
            f"storyboard forgé ou incomplet : {exc}.") from exc
    return storyboard_from_dict(data)


# ------------------------------------------------- approbation + timeline


@dataclass(frozen=True)
class ApprovalReceipt:
    approval_id: str
    approved_by: str
    approved_at_s: int
    storyboard_hash: str
    preview_hash: str

    def __post_init__(self) -> None:
        _check_id(self.approval_id, "approval_id")
        _check_id(self.approved_by, "approved_by")
        _check_int(self.approved_at_s, "approved_at_s", 0, 2**53)
        for field, value in (
                ("storyboard_hash", self.storyboard_hash),
                ("preview_hash", self.preview_hash)):
            if not isinstance(value, str) \
                    or not _SHA256_HEX_RE.match(value):
                raise _refuse(
                    "invalid_input",
                    f"{field} : sha256 hexadécimal requis.")

    @property
    def receipt_hash(self) -> str:
        return _canonical_hash("yourcut.storyboard-sim/receipt/1", {
            "approval_id": self.approval_id,
            "approved_by": self.approved_by,
            "approved_at_s": self.approved_at_s,
            "storyboard_hash": self.storyboard_hash,
            "preview_hash": self.preview_hash,
        })


@dataclass(frozen=True)
class ApprovedStoryboard:
    storyboard: Storyboard
    receipt: ApprovalReceipt

    def __post_init__(self) -> None:
        storyboard = _revalidate_storyboard(self.storyboard)
        if type(self.receipt) is not ApprovalReceipt:
            raise _refuse("invalid_input", "un ApprovalReceipt est requis.")
        try:
            self.receipt.__post_init__()
        except AttributeError as exc:
            raise _refuse(
                "invalid_input",
                f"reçu forgé ou incomplet : {exc}.") from exc
        if storyboard.preview is None:
            raise _refuse(
                "preview_absent",
                "storyboard sans aperçu : approbation impossible. "
                "Attacher une planche liée au storyboard exact d'abord.")
        if self.receipt.storyboard_hash != storyboard.storyboard_hash \
                or self.receipt.preview_hash \
                != storyboard.preview.preview_hash:
            raise _refuse(
                "preview_hash_mismatch",
                "reçu lié à un autre storyboard ou aperçu : refusé.")
        object.__setattr__(self, "storyboard", storyboard)


@dataclass(frozen=True)
class TimelineOp:
    """Insertion simulée d'un plan : début/durée rationnels exacts."""

    index: int
    shot_id: str
    scene_id: str
    timeline_start: Duration
    duration: Duration
    asset_ids: tuple[str, ...]
    camera: str
    movement: str


@dataclass(frozen=True)
class TimelineInsertResult:
    """Résumé d'insertion **simulée** : rien n'a été généré ni monté."""

    storyboard_id: str
    storyboard_hash: str
    receipt_hash: str
    total_duration: Duration
    operations: tuple[TimelineOp, ...]
    simulated: bool = True


class StoryboardGate:
    """Gate fail-closed aperçu → approbation → insertion simulée.

    État en mémoire seulement (anti-rejeu perdu au redémarrage :
    limite assumée du prototype). Contrôle-et-consommation atomiques
    sous verrou, concurrence intra-processus.
    """

    def __init__(self, max_registry: int = MAX_GATE_REGISTRY) -> None:
        _check_int(max_registry, "max_registry", 1, MAX_GATE_REGISTRY)
        self._max_registry = max_registry
        self._lock = threading.Lock()
        self._current_hash: Optional[str] = None
        self._receipts: dict[str, str] = {}
        self._approved_previews: set[str] = set()
        self._inserted: set[str] = set()

    def expect_storyboard(self, storyboard_hash: str) -> None:
        """Fixe/remplace le storyboard courant ; l'ancien aperçu
        devient périmé même non expiré (script/plans remplacés)."""
        if not isinstance(storyboard_hash, str) \
                or not _SHA256_HEX_RE.match(storyboard_hash):
            raise _refuse(
                "invalid_input",
                "storyboard_hash : sha256 hexadécimal requis.")
        with self._lock:
            self._current_hash = storyboard_hash

    def approve(self, storyboard: Storyboard, *, approval_id: str,
                approved_by: str, seen_preview_hash: Optional[str],
                now_s: int) -> ApprovedStoryboard:
        storyboard = _revalidate_storyboard(storyboard)
        _check_int(now_s, "now_s", 0, 2**53)
        if storyboard.preview is None:
            raise _refuse(
                "preview_absent",
                "storyboard sans aperçu : approbation refusée. Une "
                "planche couvrant chaque plan est obligatoire avant "
                "toute insertion timeline.")
        preview = storyboard.preview
        if not seen_preview_hash \
                or seen_preview_hash != preview.preview_hash:
            raise _refuse(
                "preview_hash_mismatch",
                "hash d'aperçu vu absent ou divergent : approbation "
                "refusée.")
        if now_s < preview.created_at_s:
            raise _refuse(
                "preview_not_yet_valid",
                "aperçu daté dans le futur : approbation refusée.")
        if now_s >= preview.expires_at_s:
            raise _refuse(
                "preview_expired",
                "aperçu expiré : rendre une nouvelle planche avant "
                "d'approuver.")
        receipt = ApprovalReceipt(
            approval_id=approval_id, approved_by=approved_by,
            approved_at_s=now_s,
            storyboard_hash=storyboard.storyboard_hash,
            preview_hash=preview.preview_hash)
        with self._lock:
            if self._current_hash is not None \
                    and self._current_hash != storyboard.storyboard_hash:
                raise _refuse(
                    "stale_storyboard",
                    "storyboard remplacé depuis le rendu de la "
                    "planche : re-rendre l'aperçu sur le storyboard "
                    "courant.")
            if approval_id in self._receipts \
                    or preview.preview_hash in self._approved_previews:
                raise _refuse(
                    "approval_replayed",
                    "approbation ou aperçu déjà consommé : rejeu refusé.")
            if len(self._receipts) >= self._max_registry:
                raise _refuse(
                    "gate_saturated",
                    "registre anti-rejeu plein : gate fermé, aucune "
                    "éviction qui rouvrirait le rejeu.")
            self._receipts[approval_id] = receipt.receipt_hash
            self._approved_previews.add(preview.preview_hash)
        return ApprovedStoryboard(storyboard=storyboard, receipt=receipt)

    def simulate_timeline_insert(
            self, approved: ApprovedStoryboard) -> TimelineInsertResult:
        if type(approved) is not ApprovedStoryboard:
            raise _refuse(
                "approval_required",
                "insertion refusée : un storyboard approuvé (aperçu "
                "vu + approbation) est obligatoire, jamais le "
                "storyboard brut.")
        try:
            checked = ApprovedStoryboard(
                storyboard=approved.storyboard, receipt=approved.receipt)
        except AttributeError as exc:
            raise _refuse(
                "invalid_input",
                f"storyboard approuvé forgé ou incomplet : {exc}.") from exc
        storyboard, receipt = checked.storyboard, checked.receipt
        with self._lock:
            if self._current_hash is not None \
                    and self._current_hash != storyboard.storyboard_hash:
                raise _refuse(
                    "stale_storyboard",
                    "storyboard remplacé depuis l'approbation : "
                    "insertion refusée.")
            if self._receipts.get(receipt.approval_id) \
                    != receipt.receipt_hash:
                raise _refuse(
                    "approval_unknown",
                    "reçu non émis par ce gate : insertion refusée.")
            if receipt.approval_id in self._inserted:
                raise _refuse(
                    "approval_replayed",
                    "approbation déjà insérée : usage unique, rejeu "
                    "refusé.")
            self._inserted.add(receipt.approval_id)

        operations = []
        cursor = Fraction(0)
        for shot in storyboard.shots:
            operations.append(TimelineOp(
                index=shot.index, shot_id=shot.shot_id,
                scene_id=shot.scene_id,
                timeline_start=Duration.from_fraction(cursor),
                duration=shot.duration, asset_ids=shot.asset_ids,
                camera=shot.camera, movement=shot.movement))
            cursor += shot.duration.fraction
        return TimelineInsertResult(
            storyboard_id=storyboard.storyboard_id,
            storyboard_hash=storyboard.storyboard_hash,
            receipt_hash=receipt.receipt_hash,
            total_duration=Duration.from_fraction(cursor),
            operations=tuple(operations), simulated=True)

"""Opérations de montage IA typées, branchées sur l'adaptateur Craft.

Zone : ``yourcut/mcp/craft_adapter*``. Ce module ne touche ni au registre
(``yourcut/core/rules.toml`` + ``semantic.toml``), ni au serveur MCP, ni à
``agent_loop``. Il fournit, pour les fonctionnalités prioritaires du
montage IA — transitions, keyframes, texte, vitesse, couleur/scopes,
ducking/sidechain — des opérations **typées et bornées** qui :

1. se valident à la construction (aucun champ libre, aucun chemin, aucun
   id de commande libre : les cibles sont des ids, les valeurs bornées
   d'après les schémas réels du moteur FilmCraft lus dans ses sources) ;
2. produisent un **aperçu** déterministe avant approbation
   (:meth:`preview` : résumé FR, appels prévus, valeurs calculées —
   frames d'une transition, échantillons d'une courbe, durée après
   vitesse, enveloppe de ducking, seuils de scopes —, écarts d'allowlist,
   hash canonique de l'aperçu) ;
3. se traduisent en :class:`~yourcut.core.semantic.CraftCall` **uniquement**
   via ``Registry.build_call`` (allowlist fermée, approbation du plan
   exigée pour les écritures), exécutables par
   :class:`~yourcut.mcp.craft_adapter.CraftAdapter` qui traduit ensuite
   les paramètres vers le schéma moteur.

Écarts honnêtes (``REGISTRY_GAPS``) : certaines commandes moteur réelles
ne sont pas encore dans l'allowlist du registre (zone registre, hors
périmètre ici). Pour celles-là, ``to_calls`` lève
:class:`OperationNotAllowlisted` avec l'entrée de registre exacte à
ajouter — jamais d'émission contournant l'allowlist, jamais de faux
succès. Si le registre est étendu plus tard avec les outils/commandes
proposés, les mêmes opérations se branchent sans modification (détection
dynamique via ``Registry.classify`` + ``build_call``).

Exécutable dès aujourd'hui avec le registre livré : courbes de keyframes
(``yourcut.effect_update``), texte de sous-titre
(``yourcut.captions_update``), étalonnage Lumetri section + paramètres
(``yourcut.color_update`` + ``yourcut.effect_update``), ducking par
keyframes de volume calculés localement (``yourcut.effect_update``),
insert/send/valeur de mixeur (``yourcut.audio_mix_update``).
En attente d'allowlist : transition typée par clip
(``sequence.applyVideoTransition``/``applyAudioTransition`` ; l'actuelle
``trim.applyDefaultTransition`` est sélection-dépendante côté moteur,
sans cible par id, donc non émise ici), vitesse
(``clip.speedDuration``), titre graphique (``graphics.newText``…),
scopes (``scopes.read``), ducking Essential Sound et sidechain
(``essentialSound.*``, ``mixer.setInsert`` + routage sidechain absent
des schémas moteur lus).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Optional, Sequence

from yourcut.core.semantic import CraftCall, Registry, SemanticError

__all__ = [
    "REGISTRY_GAPS", "LUMETRI_PARAMS", "LUMETRI_WHEELS",
    "LUMETRI_CURVES", "LUMETRI_CHOICES", "LUMETRI_BOOLS",
    "LUMETRI_COLORS", "validate_lumetri_value",
    "ColorOperation",
    "DuckingOperation",
    "EditPlan",
    "KeyframeCurveOperation",
    "KeyframePoint",
    "OperationError",
    "OperationNotAllowlisted",
    "Preview",
    "ScopesOperation",
    "SidechainOperation",
    "SpeedOperation",
    "TextOperation",
    "TransitionOperation",
    "ducking_envelope",
    "execute_plan",
    "interpret_scopes",
    "sample_curve",
]

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
_MAX_SECONDS = 24 * 3600.0
_MAX_TEXT = 2000
_MAX_POINTS = 512
_MAX_REGIONS = 256


class OperationError(ValueError):
    """Opération typée invalide. ``code`` stable, sans chemin."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class OperationNotAllowlisted(OperationError):
    """Commande moteur réelle mais absente de l'allowlist du registre.

    ``gap`` est l'entrée exacte proposée à la zone registre ; rien n'a
    été émis ni exécuté.
    """

    def __init__(self, message: str, gap: Mapping) -> None:
        super().__init__("not_allowlisted", message)
        self.gap = dict(gap)


def _fail(message: str) -> OperationError:
    return OperationError("bad_operation", message)


def _check_id(value: Any, name: str) -> str:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return str(value)
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _fail("%s: identifiant invalide (pas de chemin/espace): %r"
                    % (name, value))
    return value


def _num(value: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= float(value) <= hi:
        raise _fail("%s: nombre fini dans [%g, %g] requis, reçu %r"
                    % (name, lo, hi, value))
    return float(value)


def _choice(value: Any, name: str, allowed: Sequence[str]) -> str:
    if value not in allowed:
        raise _fail("%s: %r hors catalogue fermé %s"
                    % (name, value, sorted(allowed)))
    return str(value)


def _bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise _fail("%s: booléen requis, reçu %r" % (name, value))
    return value


@dataclass(frozen=True)
class Preview:
    """Aperçu avant approbation : ce qui serait émis, calculé, bloqué."""

    tool: str
    summary: str
    executable: bool
    planned_calls: tuple = ()
    computed: Mapping = field(default_factory=dict)
    gaps: tuple = ()
    warnings: tuple = ()

    @property
    def preview_hash(self) -> str:
        raw = json.dumps(self.to_public_dict(), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False)
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def to_public_dict(self) -> dict:
        return {
            "tool": self.tool,
            "summary": self.summary,
            "executable": self.executable,
            "planned_calls": [dict(c) for c in self.planned_calls],
            "computed": dict(self.computed),
            "gaps": [dict(g) for g in self.gaps],
            "warnings": list(self.warnings),
        }


# Entrées exactes proposées à la zone registre (rules.toml + semantic.toml).
# Données seulement : ce module ne les applique pas.
REGISTRY_GAPS: Mapping[str, Mapping] = {
    "transition_typed": {
        "tool": "yourcut.transition_set",
        "commands": [
            {"engine": "filmcraft", "id": "sequence.applyVideoTransition",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id", "transition", "duration_seconds",
                                "edge", "align", "reverse", "fps"],
             "required_params": ["clip_id", "transition",
                                 "duration_seconds", "edge"]},
            {"engine": "filmcraft", "id": "sequence.applyAudioTransition",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id", "transition", "duration_seconds",
                                "edge", "align", "reverse", "fps"],
             "required_params": ["clip_id", "transition",
                                 "duration_seconds", "edge"]},
        ],
        "note": "trim.applyDefaultTransition moteur = {} sélection-dépendant, "
                "aucune cible par id : ne pas l'émettre depuis l'IA.",
    },
    "clip_speed": {
        "tool": "yourcut.clip_speed",
        "commands": [
            {"engine": "filmcraft", "id": "clip.speedDuration",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id", "speed_percent", "reverse",
                                "ripple", "maintain_pitch", "interpolation"],
             "required_params": ["clip_id", "speed_percent"]},
        ],
        "note": "Moteur : {clips:[id], speed:percent, reverse, ripple, "
                "maintainPitch, interpolation}.",
    },
    "text_title": {
        "tool": "yourcut.text_add",
        "commands": [
            {"engine": "filmcraft", "id": "graphics.newText",
             "access": "write", "approval": "plan",
             "allowed_params": ["text", "start_seconds", "duration_seconds",
                                "track_index", "font_size", "position"],
             "required_params": ["text", "start_seconds",
                                 "duration_seconds"]},
            {"engine": "filmcraft", "id": "graphics.setText",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id", "text"],
             "required_params": ["clip_id", "text"]},
            {"engine": "filmcraft", "id": "graphics.set",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id", "props"],
             "required_params": ["clip_id", "props"]},
        ],
        "note": "props à borner par catalogue fermé côté registre "
                "(font/size/align/fill_color/position/scale/rotation/"
                "opacity), jamais de chemin de police.",
    },
    "scopes_read": {
        "tool": "yourcut.scopes_read",
        "commands": [
            {"engine": "filmcraft", "id": "scopes.read",
             "access": "read", "approval": "none",
             "allowed_params": ["at_seconds", "scopes", "color_space",
                                "columns", "peaks"],
             "required_params": ["at_seconds"]},
        ],
        "note": "Lecture seule, séquence active du projet (pas de "
                "sequence_id moteur) : l'aperçu doit le dire.",
    },
    "ducking_essential": {
        "tool": "yourcut.audio_ducking",
        "commands": [
            {"engine": "filmcraft", "id": "essentialSound.setType",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id", "audio_type"],
             "required_params": ["clip_id", "audio_type"]},
            {"engine": "filmcraft", "id": "essentialSound.set",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id", "values"],
             "required_params": ["clip_id", "values"]},
            {"engine": "filmcraft", "id": "essentialSound.generateDucking",
             "access": "write", "approval": "plan",
             "allowed_params": ["clip_id"],
             "required_params": ["clip_id"]},
        ],
        "note": "values à borner aux clés ducking.* ; en attendant, "
                "DuckingOperation calcule l'enveloppe et l'écrit en "
                "keyframes de volume allowlistés.",
    },
    "sidechain": {
        "tool": "yourcut.audio_mix_update",
        "commands": [
            {"engine": "filmcraft", "id": "mixer.setInsert",
             "access": "write", "approval": "plan",
             "allowed_params": ["track_id", "slot", "values"],
             "required_params": ["track_id", "slot", "values"]},
        ],
        "note": "Aucun paramètre de source sidechain trouvé dans les "
                "schémas moteur lus (compressor/dynamics sans routage "
                "externe exposé) : insert seul ne fait pas un sidechain.",
    },
}


def _gap_or_call(registry: Registry, gap_key: str, tool: str,
                 command_id: str, params: Mapping,
                 approved: bool) -> CraftCall:
    """Émet si le registre (éventuellement étendu) autorise, sinon écart typé."""
    if registry.classify("filmcraft", command_id) == "deny":
        raise OperationNotAllowlisted(
            "%s: commande %s absente de l'allowlist du registre ; "
            "aperçu disponible, aucune émission" % (tool, command_id),
            REGISTRY_GAPS[gap_key],
        )
    try:
        return registry.build_call(tool, "filmcraft", command_id,
                                   dict(params), approved=approved)
    except SemanticError as exc:
        if exc.code in ("unknown_tool", "not_allowlisted", "unknown_param",
                        "missing_target"):
            raise OperationNotAllowlisted(
                "%s: registre non étendu pour %s (%s)"
                % (tool, command_id, exc), REGISTRY_GAPS[gap_key],
            ) from None
        raise


def _planned(tool: str, command_id: str, params: Mapping) -> dict:
    return {"tool": tool, "engine": "filmcraft",
            "command_id": command_id, "caller_params": dict(params)}



# ---------------------------------------------------------------- transitions
VIDEO_TRANSITIONS = ("cross_dissolve", "dip_to_black", "dip_to_white",
                     "wipe", "slide", "push", "zoom", "zoom_blur")
AUDIO_TRANSITIONS = ("constant_power", "constant_gain", "exponential_fade")


@dataclass(frozen=True)
class TransitionOperation:
    """Transition typée sur le bord nommé d'un clip nommé.

    ``kind`` est un catalogue fermé lu dans le moteur ; ``duration_seconds``
    est convertie en frames dans l'aperçu (le moteur prend ``frames``).
    """

    clip_id: str
    kind: str = "cross_dissolve"
    edge: str = "out"
    duration_seconds: float = 0.5
    fps: float = 25.0
    align: str = "center"
    reverse: bool = False

    tool = "yourcut.transition_set"

    def __post_init__(self) -> None:
        object.__setattr__(self, "clip_id", _check_id(self.clip_id, "clip_id"))
        _choice(self.kind, "kind", VIDEO_TRANSITIONS + AUDIO_TRANSITIONS)
        _choice(self.edge, "edge", ("in", "out"))
        _choice(self.align, "align", ("center", "start", "end"))
        object.__setattr__(self, "duration_seconds",
                           _num(self.duration_seconds, "duration_seconds",
                                0.04, 10.0))
        object.__setattr__(self, "fps", _num(self.fps, "fps", 1.0, 240.0))
        _bool(self.reverse, "reverse")

    @property
    def is_audio(self) -> bool:
        return self.kind in AUDIO_TRANSITIONS

    @property
    def command_id(self) -> str:
        return ("sequence.applyAudioTransition" if self.is_audio
                else "sequence.applyVideoTransition")

    @property
    def frames(self) -> int:
        return max(1, int(round(self.duration_seconds * self.fps)))

    def _params(self) -> dict:
        return {"clip_id": self.clip_id, "transition": self.kind,
                "duration_seconds": self.duration_seconds,
                "edge": self.edge, "align": self.align,
                "reverse": self.reverse, "fps": self.fps}

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        executable = registry is not None and registry.classify(
            "filmcraft", self.command_id) != "deny"
        return Preview(
            tool=self.tool,
            summary="Transition %s %s du clip %s, %d frames (%.2f s à %g fps)"
                    % (self.kind, self.edge, self.clip_id, self.frames,
                       self.duration_seconds, self.fps),
            executable=executable,
            planned_calls=(_planned(self.tool, self.command_id,
                                    self._params()),),
            computed={"frames": self.frames, "is_audio": self.is_audio},
            gaps=() if executable else (REGISTRY_GAPS["transition_typed"],),
            warnings=() if executable else (
                "Non exécutable avec le registre actuel : "
                "trim.applyDefaultTransition est sélection-dépendante "
                "côté moteur, elle n'est pas émise.",),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        return (_gap_or_call(registry, "transition_typed", self.tool,
                             self.command_id, self._params(), approved),)


# ------------------------------------------------------------------ keyframes
INTERPOLATIONS = ("linear", "hold", "bezier", "autoBezier",
                  "continuousBezier", "easeIn", "easeOut")


@dataclass(frozen=True)
class KeyframePoint:
    """Point de courbe : temps **timeline** en secondes, valeur, interpolation
    du segment qui part de ce point."""

    at_seconds: float
    value: float
    interpolation: str = "linear"

    def __post_init__(self) -> None:
        object.__setattr__(self, "at_seconds",
                           _num(self.at_seconds, "at_seconds", 0.0,
                                _MAX_SECONDS))
        object.__setattr__(self, "value",
                           _num(self.value, "value", -1e6, 1e6))
        _choice(self.interpolation, "interpolation", INTERPOLATIONS)


def _ease(kind: str, t: float) -> float:
    if kind == "hold":
        return 0.0
    if kind == "easeIn":
        return t * t
    if kind == "easeOut":
        return 1.0 - (1.0 - t) * (1.0 - t)
    if kind in ("bezier", "autoBezier", "continuousBezier"):
        return t * t * (3.0 - 2.0 * t)  # smoothstep, approximation d'aperçu
    return t


def sample_curve(points: Sequence[KeyframePoint], at_seconds: float) -> float:
    """Valeur d'aperçu de la courbe à un temps (bornée aux extrémités)."""
    pts = sorted(points, key=lambda p: p.at_seconds)
    if not pts:
        raise _fail("courbe sans point")
    if at_seconds <= pts[0].at_seconds:
        return pts[0].value
    if at_seconds >= pts[-1].at_seconds:
        return pts[-1].value
    for a, b in zip(pts, pts[1:]):
        if a.at_seconds <= at_seconds <= b.at_seconds:
            span = b.at_seconds - a.at_seconds
            t = 0.0 if span == 0 else (at_seconds - a.at_seconds) / span
            return a.value + (b.value - a.value) * _ease(a.interpolation, t)
    return pts[-1].value  # pragma: no cover


@dataclass(frozen=True)
class KeyframeCurveOperation:
    """Courbe de keyframes d'un paramètre d'effet sur un clip nommé.

    Émission : un ``effects.addKeyframe`` allowlisté par point (traduit
    par l'adaptateur en ``effects.setParam`` ``keyframe:true``, temps
    timeline). L'interpolation non linéaire exige en plus
    ``effects.setInterpolation`` dont le moteur prend un temps **média** :
    elle n'est émise que si ``clip_start_seconds`` et
    ``source_in_seconds`` permettent la conversion
    ``média = timeline - début_clip + source_in`` ; sinon l'aperçu le
    signale et aucun appel d'interpolation n'est inventé.
    """

    clip_id: str
    effect_id: str
    param: str
    points: tuple
    clip_start_seconds: Optional[float] = None
    source_in_seconds: float = 0.0

    tool = "yourcut.effect_update"

    def __post_init__(self) -> None:
        object.__setattr__(self, "clip_id", _check_id(self.clip_id, "clip_id"))
        object.__setattr__(self, "effect_id",
                           _check_id(self.effect_id, "effect_id"))
        if not isinstance(self.param, str) \
                or not re.match(r"^[a-z][a-z0-9_]{0,63}$", self.param):
            raise _fail("param: nom de paramètre moteur invalide: %r"
                        % (self.param,))
        pts = tuple(self.points or ())
        if not 1 <= len(pts) <= _MAX_POINTS \
                or not all(isinstance(p, KeyframePoint) for p in pts):
            raise _fail("points: 1..%d KeyframePoint requis" % _MAX_POINTS)
        times = [p.at_seconds for p in pts]
        if times != sorted(times) or len(set(times)) != len(times):
            raise _fail("points: temps strictement croissants requis")
        object.__setattr__(self, "points", pts)
        if self.clip_start_seconds is not None:
            object.__setattr__(
                self, "clip_start_seconds",
                _num(self.clip_start_seconds, "clip_start_seconds", 0.0,
                     _MAX_SECONDS))
        object.__setattr__(self, "source_in_seconds",
                           _num(self.source_in_seconds, "source_in_seconds",
                                0.0, _MAX_SECONDS))

    def _media_seconds(self, point: KeyframePoint) -> Optional[float]:
        if self.clip_start_seconds is None:
            return None
        media = point.at_seconds - self.clip_start_seconds \
            + self.source_in_seconds
        return media if media >= 0 else None

    def _interp_points(self) -> list:
        return [p for p in self.points if p.interpolation != "linear"]

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        planned = [_planned(self.tool, "effects.addKeyframe", {
            "clip_id": self.clip_id, "effect_id": self.effect_id,
            "param": self.param, "at_seconds": p.at_seconds,
            "value": p.value}) for p in self.points]
        warnings = []
        for point in self._interp_points():
            media = self._media_seconds(point)
            if media is None:
                warnings.append(
                    "Interpolation %s à %.3f s non émise : conversion "
                    "timeline→média impossible sans clip_start_seconds "
                    "(le moteur prend mediaTime)." % (point.interpolation,
                                                      point.at_seconds))
            else:
                planned.append(_planned(self.tool,
                                        "effects.setInterpolation", {
                    "clip_id": self.clip_id, "effect_id": self.effect_id,
                    "param": self.param, "at_seconds": media,
                    "mode": point.interpolation}))
        samples = []
        for a, b in zip(self.points, self.points[1:]):
            mid = (a.at_seconds + b.at_seconds) / 2.0
            samples.append({"at_seconds": mid,
                            "value": sample_curve(self.points, mid)})
        return Preview(
            tool=self.tool,
            summary="Courbe %s.%s du clip %s : %d point(s) de %.3f s à %.3f s"
                    % (self.effect_id, self.param, self.clip_id,
                       len(self.points), self.points[0].at_seconds,
                       self.points[-1].at_seconds),
            executable=True,
            planned_calls=tuple(planned),
            computed={"point_count": len(self.points),
                      "midpoint_samples": samples},
            warnings=tuple(warnings),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        calls = [registry.build_call(
            self.tool, "filmcraft", "effects.addKeyframe",
            {"clip_id": self.clip_id, "effect_id": self.effect_id,
             "param": self.param, "at_seconds": p.at_seconds,
             "value": p.value}, approved=approved) for p in self.points]
        for point in self._interp_points():
            media = self._media_seconds(point)
            if media is not None:
                calls.append(registry.build_call(
                    self.tool, "filmcraft", "effects.setInterpolation",
                    {"clip_id": self.clip_id, "effect_id": self.effect_id,
                     "param": self.param, "at_seconds": media,
                     "mode": point.interpolation}, approved=approved))
        return tuple(calls)


# ---------------------------------------------------------------------- texte
@dataclass(frozen=True)
class TextOperation:
    """Texte typé : sous-titre (exécutable) ou titre graphique (écart).

    Le texte est une donnée, jamais une instruction : il transite en
    paramètre JSON d'un argv sans shell. Style borné (taille, couleur hex,
    alignement) ; pour un sous-titre, le style moteur est par piste
    (``captions.setStyle`` prend une piste, pas un caption_id malgré le
    nom du paramètre du registre) donc il n'est pas émis ici : l'aperçu
    le signale au lieu de styler la mauvaise cible.
    """

    text: str
    start_seconds: float
    end_seconds: float
    kind: str = "caption"
    track_id: str = "C1"
    font_size: Optional[float] = None
    color: Optional[str] = None
    align: str = "center"

    @property
    def tool(self) -> str:
        return "yourcut.captions_update" if self.kind == "caption" \
            else "yourcut.text_add"

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not self.text.strip() \
                or len(self.text) > _MAX_TEXT or "\x00" in self.text:
            raise _fail("text: 1..%d caractères non vides requis" % _MAX_TEXT)
        object.__setattr__(self, "start_seconds",
                           _num(self.start_seconds, "start_seconds", 0.0,
                                _MAX_SECONDS))
        object.__setattr__(self, "end_seconds",
                           _num(self.end_seconds, "end_seconds", 0.0,
                                _MAX_SECONDS))
        if self.end_seconds <= self.start_seconds:
            raise _fail("end_seconds doit suivre start_seconds")
        _choice(self.kind, "kind", ("caption", "title"))
        object.__setattr__(self, "track_id",
                           _check_id(self.track_id, "track_id"))
        if self.font_size is not None:
            object.__setattr__(self, "font_size",
                               _num(self.font_size, "font_size", 8.0, 400.0))
        if self.color is not None and not _HEX_RE.match(str(self.color)):
            raise _fail("color: #rrggbb[aa] requis, reçu %r" % (self.color,))
        _choice(self.align, "align", ("left", "center", "right"))

    @property
    def duration_seconds(self) -> float:
        return self.end_seconds - self.start_seconds

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        cps = len(self.text) / self.duration_seconds
        warnings = []
        if cps > 20.0:
            warnings.append("Lecture rapide : %.1f caractères/s (> 20), "
                            "allonger la durée ou raccourcir le texte." % cps)
        if self.kind == "caption" and (self.font_size or self.color):
            warnings.append(
                "Style non émis : captions.setStyle moteur style une "
                "piste entière, pas ce sous-titre ; appliquer le style "
                "de piste séparément en connaissance de cause.")
        if self.kind == "caption":
            planned = (_planned(self.tool, "captions.add", {
                "track_id": self.track_id,
                "start_seconds": self.start_seconds,
                "end_seconds": self.end_seconds, "text": self.text}),)
            gaps, executable = (), True
        else:
            planned = (_planned(self.tool, "graphics.newText", {
                "text": self.text, "start_seconds": self.start_seconds,
                "duration_seconds": self.duration_seconds}),)
            gaps, executable = (REGISTRY_GAPS["text_title"],), False
            if registry is not None and registry.classify(
                    "filmcraft", "graphics.newText") != "deny":
                gaps, executable = (), True
        return Preview(
            tool=self.tool,
            summary="%s %.2f–%.2f s : %r"
                    % ("Sous-titre" if self.kind == "caption" else "Titre",
                       self.start_seconds, self.end_seconds,
                       self.text[:60]),
            executable=executable,
            planned_calls=planned,
            computed={"duration_seconds": self.duration_seconds,
                      "chars": len(self.text),
                      "chars_per_second": round(cps, 2),
                      "lines": self.text.count("\n") + 1},
            gaps=gaps, warnings=tuple(warnings),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        if self.kind == "caption":
            return (registry.build_call(
                self.tool, "filmcraft", "captions.add",
                {"track_id": self.track_id,
                 "start_seconds": self.start_seconds,
                 "end_seconds": self.end_seconds, "text": self.text},
                approved=approved),)
        return (_gap_or_call(
            registry, "text_title", self.tool, "graphics.newText",
            {"text": self.text, "start_seconds": self.start_seconds,
             "duration_seconds": self.duration_seconds}, approved),)


# -------------------------------------------------------------------- vitesse
@dataclass(frozen=True)
class SpeedOperation:
    """Vitesse typée d'un clip nommé (+ rampe d'aperçu).

    ``speed_percent`` suit le moteur (100 = normal). La rampe
    ``ramp_points`` (temps source, vitesse %) sert à calculer la durée
    résultante par intégration trapézoïdale de ``1/vitesse`` dans
    l'aperçu ; aucun schéma moteur lu n'expose de rampe de vitesse par
    keyframes, donc une rampe non constante n'est pas émise (écart
    signalé), seule la vitesse constante l'est quand le registre
    autorisera ``clip.speedDuration``.
    """

    clip_id: str
    speed_percent: float = 100.0
    reverse: bool = False
    ripple: bool = False
    maintain_pitch: bool = True
    interpolation: str = "frameSampling"
    source_duration_seconds: Optional[float] = None
    ramp_points: tuple = ()

    tool = "yourcut.clip_speed"

    def __post_init__(self) -> None:
        object.__setattr__(self, "clip_id", _check_id(self.clip_id, "clip_id"))
        object.__setattr__(self, "speed_percent",
                           _num(self.speed_percent, "speed_percent",
                                1.0, 1000.0))
        _bool(self.reverse, "reverse")
        _bool(self.ripple, "ripple")
        _bool(self.maintain_pitch, "maintain_pitch")
        _choice(self.interpolation, "interpolation",
                ("frameSampling", "frameBlending", "opticalFlow"))
        if self.source_duration_seconds is not None:
            object.__setattr__(
                self, "source_duration_seconds",
                _num(self.source_duration_seconds,
                     "source_duration_seconds", 0.001, _MAX_SECONDS))
        ramp = tuple(self.ramp_points or ())
        if len(ramp) > _MAX_POINTS:
            raise _fail("ramp_points: %d max" % _MAX_POINTS)
        cleaned = []
        for item in ramp:
            try:
                at, speed = item
            except (TypeError, ValueError):
                raise _fail("ramp_points: couples (secondes, vitesse %)")
            cleaned.append((_num(at, "ramp at_seconds", 0.0, _MAX_SECONDS),
                            _num(speed, "ramp speed_percent", 1.0, 1000.0)))
        times = [at for at, _ in cleaned]
        if times != sorted(times) or len(set(times)) != len(times):
            raise _fail("ramp_points: temps strictement croissants requis")
        object.__setattr__(self, "ramp_points", tuple(cleaned))

    @property
    def has_ramp(self) -> bool:
        speeds = {s for _, s in self.ramp_points}
        return len(self.ramp_points) >= 2 and len(speeds) > 1

    def resulting_duration(self) -> Optional[float]:
        if self.source_duration_seconds is None:
            return None
        if not self.has_ramp:
            return self.source_duration_seconds * 100.0 / self.speed_percent
        total, pts = 0.0, list(self.ramp_points)
        if pts[0][0] > 0:
            total += pts[0][0] * 100.0 / pts[0][1]
        for (t0, s0), (t1, s1) in zip(pts, pts[1:]):
            total += (t1 - t0) * 100.0 * (1.0 / s0 + 1.0 / s1) / 2.0
        tail = self.source_duration_seconds - pts[-1][0]
        if tail > 0:
            total += tail * 100.0 / pts[-1][1]
        return total

    def _params(self) -> dict:
        return {"clip_id": self.clip_id,
                "speed_percent": self.speed_percent,
                "reverse": self.reverse, "ripple": self.ripple,
                "maintain_pitch": self.maintain_pitch,
                "interpolation": self.interpolation}

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        executable = registry is not None and registry.classify(
            "filmcraft", "clip.speedDuration") != "deny" \
            and not self.has_ramp
        warnings = []
        if self.has_ramp:
            warnings.append(
                "Rampe de vitesse : durée calculée en aperçu seulement, "
                "aucun schéma moteur lu ne l'expose en keyframes ; "
                "découper le clip et appliquer des vitesses constantes "
                "par segment, ou étendre le moteur.")
        if self.ripple:
            warnings.append("Ripple : les clips suivants se décalent, "
                            "vérifier les chevauchements après application.")
        return Preview(
            tool=self.tool,
            summary="Vitesse %g %% du clip %s%s"
                    % (self.speed_percent, self.clip_id,
                       " (inversé)" if self.reverse else ""),
            executable=executable,
            planned_calls=(_planned(self.tool, "clip.speedDuration",
                                    self._params()),),
            computed={"resulting_duration_seconds":
                      self.resulting_duration(),
                      "has_ramp": self.has_ramp},
            gaps=() if executable else (REGISTRY_GAPS["clip_speed"],),
            warnings=tuple(warnings),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        if self.has_ramp:
            raise OperationNotAllowlisted(
                "rampe de vitesse non émissible : aucun schéma moteur lu "
                "ne l'expose ; aperçu seul", REGISTRY_GAPS["clip_speed"])
        return (_gap_or_call(registry, "clip_speed", self.tool,
                             "clip.speedDuration", self._params(),
                             approved),)


# --------------------------------------------------------------- couleur/scopes
# Bornes lues dans la définition Lumetri du moteur (project/effect.rs).
# Catalogue complet lu dans effect.rs (63 params) sauf input_lut/look_lut
# (texte libre moteur : jamais un chemin IA, route lib:/builtin: séparée).
LUMETRI_PARAMS: Mapping[str, tuple] = {
    "temperature": (-100.0, 100.0), "tint": (-100.0, 100.0),
    "exposure": (-5.0, 5.0), "contrast": (-100.0, 100.0),
    "highlights": (-100.0, 100.0), "shadows": (-100.0, 100.0),
    "whites": (-100.0, 100.0), "blacks": (-100.0, 100.0),
    "saturation": (0.0, 200.0), "hdr_white": (100.0, 10000.0),
    "hdr_specular": (-100.0, 100.0),
    "look_intensity": (0.0, 200.0), "faded_film": (0.0, 100.0),
    "sharpen": (-100.0, 100.0), "vibrance": (-100.0, 100.0),
    "creative_sat": (0.0, 200.0), "curves_hdr_range": (100.0, 10000.0),
    "wheel_shadows_l": (-100.0, 100.0),
    "wheel_midtones_l": (-100.0, 100.0),
    "wheel_highlights_l": (-100.0, 100.0),
    # HSL Secondary moteur : pas de hsl_sat_max (absent d'effect.rs).
    "hsl_hue": (0.0, 360.0), "hsl_hue_range": (1.0, 180.0),
    "hsl_sat_min": (0.0, 100.0), "hsl_luma_min": (0.0, 100.0),
    "hsl_luma_max": (0.0, 100.0), "hsl_soft": (0.0, 100.0),
    "hsl_denoise": (0.0, 100.0), "hsl_blur": (0.0, 100.0),
    "hsl_clean_black": (0.0, 100.0), "hsl_clean_white": (0.0, 100.0),
    "hsl_matte_finesse": (-100.0, 100.0), "hsl_temp": (-100.0, 100.0),
    "hsl_tint": (-100.0, 100.0), "hsl_sat": (0.0, 200.0),
    "hsl_hue_shift": (-180.0, 180.0),
    "vignette_amount": (-5.0, 5.0), "vignette_midpoint": (0.0, 100.0),
    "vignette_roundness": (-100.0, 100.0),
    "vignette_feather": (0.0, 100.0),
}
LUMETRI_WHEELS = ("wheel_shadows", "wheel_midtones", "wheel_highlights")
LUMETRI_CURVES = ("curve_luma", "curve_red", "curve_green", "curve_blue",
                  "hue_vs_sat", "hue_vs_hue", "hue_vs_luma",
                  "luma_vs_sat", "sat_vs_sat")
LUMETRI_CHOICES: Mapping[str, tuple] = {
    "look": ("None", "Teal & Orange", "Warm Film", "Cool Blue",
             "Bleach Bypass", "Faded Matte", "Monochrome",
             "Golden Hour", "Night"),
    "hsl_show_mask": ("Off", "Color/Gray", "Color/Black", "White/Black"),
}
LUMETRI_BOOLS = ("basic_on", "creative_on", "curves_on", "wheels_on",
                 "hsl_on", "vignette_on")
LUMETRI_COLORS = ("shadow_tint", "highlight_tint")


def validate_lumetri_value(name: str, value: Any) -> Any:
    """Valide un paramètre Lumetri typé ; aucun clamp silencieux.

    Roues : [x, y] dans le disque unité (le moteur clamp la longueur,
    la couche typée refuse). Courbes : 2..32 points [x, y] 0..1, x
    strictement croissant. Couleurs : [r, g, b, a] 0..1.
    """
    if name in LUMETRI_PARAMS:
        lo, hi = LUMETRI_PARAMS[name]
        return _num(value, "values." + name, lo, hi)
    if name in LUMETRI_BOOLS:
        if not isinstance(value, bool):
            raise _fail("values.%s: booléen requis" % name)
        return value
    if name in LUMETRI_CHOICES:
        if value not in LUMETRI_CHOICES[name]:
            raise _fail("values.%s: hors %s" % (name, LUMETRI_CHOICES[name]))
        return value
    if name in LUMETRI_WHEELS:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise _fail("values.%s: [x, y] requis" % name)
        x = _num(value[0], "values.%s[0]" % name, -1.0, 1.0)
        y = _num(value[1], "values.%s[1]" % name, -1.0, 1.0)
        if x * x + y * y > 1.0:
            raise _fail("values.%s: hors disque unité" % name)
        return [x, y]
    if name in LUMETRI_CURVES:
        if not isinstance(value, (list, tuple)) or not 2 <= len(value) <= 32:
            raise _fail("values.%s: 2..32 points requis" % name)
        pts, prev = [], -1.0
        for i, pt in enumerate(value):
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise _fail("values.%s[%d]: [x, y] requis" % (name, i))
            x = _num(pt[0], "values.%s[%d][0]" % (name, i), 0.0, 1.0)
            y = _num(pt[1], "values.%s[%d][1]" % (name, i), 0.0, 1.0)
            if x <= prev:
                raise _fail("values.%s: x strictement croissant" % name)
            prev, pts = x, pts + [[x, y]]
        return pts
    if name in LUMETRI_COLORS:
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            raise _fail("values.%s: [r, g, b, a] requis" % name)
        return [_num(c, "values.%s[%d]" % (name, i), 0.0, 1.0)
                for i, c in enumerate(value)]
    raise _fail("values: paramètre Lumetri hors catalogue fermé: %r" % (name,))


LUMETRI_SECTIONS = ("basic", "creative", "curves", "wheels", "hsl",
                    "vignette")


@dataclass(frozen=True)
class ColorOperation:
    """Étalonnage Lumetri typé d'un clip nommé.

    Émission : ``lumetri.setSection`` (section activée) puis un
    ``effects.setParam`` par paramètre sur l'effet ``lumetri`` — le
    ``values`` du registre n'existe pas côté moteur et n'est jamais
    jeté en silence (l'adaptateur refuse toute autre forme).
    Précondition honnête : l'effet Lumetri doit exister sur le clip
    (``yourcut.effect_add`` effect_id=lumetri) ; l'aperçu le rappelle.

    Nom d'outil partagé, sémantiques distinctes (vague2 agent-09) :
    ``yourcut.color_update`` côté serveur MCP = effet ``color`` de
    la timeline locale (intensity + brightness/contrast/
    saturation_amount/temperature/tint/gamma en unités signées,
    rendu FFmpeg jobs_render) ; ici, même nom canonique dispatché
    vers le moteur FilmCraft (lumetri.setSection + effects.setParam,
    valeurs à l'échelle Lumetri -100..100). Le registre sémantique
    autorise ce dispatch par (outil, moteur, commande) : renommer
    ici casserait l'allowlist, donc la désambiguïsation est le
    moteur cible, jamais le seul nom.
    """

    clip_id: str
    values: Mapping
    section: str = "basic"

    tool = "yourcut.color_update"

    def __post_init__(self) -> None:
        object.__setattr__(self, "clip_id", _check_id(self.clip_id, "clip_id"))
        _choice(self.section, "section", LUMETRI_SECTIONS)
        if not isinstance(self.values, Mapping) or not self.values:
            raise _fail("values: objet non vide de paramètres Lumetri")
        cleaned = {name: validate_lumetri_value(name, value)
                   for name, value in self.values.items()}
        if ("hsl_luma_min" in cleaned and "hsl_luma_max" in cleaned
                and cleaned["hsl_luma_min"] > cleaned["hsl_luma_max"]):
            raise _fail("values: hsl_luma_min > hsl_luma_max")
        object.__setattr__(self, "values", MappingProxyType(cleaned))

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        planned = [_planned(self.tool, "lumetri.setSection", {
            "clip_id": self.clip_id, "section": self.section,
            "values": {"on": True}})]
        planned += [_planned("yourcut.effect_update", "effects.setParam", {
            "clip_id": self.clip_id, "effect_id": "lumetri",
            "param": name, "value": value})
            for name, value in sorted(self.values.items())]
        return Preview(
            tool=self.tool,
            summary="Étalonnage %s du clip %s : %s"
                    % (self.section, self.clip_id,
                       ", ".join("%s=%r" % kv
                                 for kv in sorted(self.values.items()))),
            executable=True,
            planned_calls=tuple(planned),
            computed={"param_count": len(self.values)},
            warnings=("Précondition : effet lumetri présent sur le clip "
                      "(yourcut.effect_add sinon), vérifiable par "
                      "yourcut.timeline_get.",),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        calls = [registry.build_call(
            self.tool, "filmcraft", "lumetri.setSection",
            {"clip_id": self.clip_id, "section": self.section,
             "values": {"on": True}}, approved=approved)]
        calls += [registry.build_call(
            "yourcut.effect_update", "filmcraft", "effects.setParam",
            {"clip_id": self.clip_id, "effect_id": "lumetri",
             "param": name, "value": value}, approved=approved)
            for name, value in sorted(self.values.items())]
        return tuple(calls)


SCOPE_KINDS = ("waveform", "parade", "histogram", "vectorscopeYuv",
               "vectorscopeHls")


@dataclass(frozen=True)
class ScopesOperation:
    """Lecture de scopes vidéo à un temps donné (lecture seule).

    Le moteur rend la **séquence active** au temps demandé et retourne
    des nombres (niveaux %, histogramme, pics vectorscope) :
    :func:`interpret_scopes` en tire des alertes bornées. Commande
    réelle mais hors allowlist actuelle : écart typé, aperçu disponible.
    """

    at_seconds: float
    scopes: tuple = SCOPE_KINDS
    color_space: str = "auto"
    columns: int = 8
    peaks: int = 8

    tool = "yourcut.scopes_read"

    def __post_init__(self) -> None:
        object.__setattr__(self, "at_seconds",
                           _num(self.at_seconds, "at_seconds", 0.0,
                                _MAX_SECONDS))
        scopes = tuple(self.scopes or ())
        if not scopes or any(s not in SCOPE_KINDS for s in scopes) \
                or len(set(scopes)) != len(scopes):
            raise _fail("scopes: sous-ensemble non vide de %s"
                        % (list(SCOPE_KINDS),))
        object.__setattr__(self, "scopes", scopes)
        _choice(self.color_space, "color_space",
                ("auto", "601", "709", "2100"))
        for name in ("columns", "peaks"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) \
                    or not 1 <= value <= 512:
                raise _fail("%s: entier dans [1, 512] requis" % name)

    def _params(self) -> dict:
        return {"at_seconds": self.at_seconds,
                "scopes": list(self.scopes),
                "color_space": self.color_space,
                "columns": self.columns, "peaks": self.peaks}

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        executable = registry is not None and registry.classify(
            "filmcraft", "scopes.read") != "deny"
        return Preview(
            tool=self.tool,
            summary="Scopes %s à %.3f s (séquence active)"
                    % (", ".join(self.scopes), self.at_seconds),
            executable=executable,
            planned_calls=(_planned(self.tool, "scopes.read",
                                    self._params()),),
            computed={"thresholds": {
                "highlight_clip_percent": 100.0,
                "shadow_crush_percent": 0.0,
                "broadcast_safe_max_percent": 100.0,
                "skin_tone_hint": "vectorscope: pics proches de la ligne "
                                  "des tons chair, saturation modérée",
            }},
            gaps=() if executable else (REGISTRY_GAPS["scopes_read"],),
            warnings=("Séquence active du projet uniquement : ouvrir la "
                      "bonne séquence avant lecture.",),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        return (_gap_or_call(registry, "scopes_read", self.tool,
                             "scopes.read", self._params(), approved),)


def interpret_scopes(result: Mapping) -> tuple:
    """Alertes bornées depuis un résultat ``scopes.read`` moteur.

    Ne lit que des nombres présents ; un champ absent ne produit aucune
    alerte inventée. Retourne des chaînes FR prêtes pour un rapport.
    """
    if not isinstance(result, Mapping):
        raise _fail("résultat scopes: objet requis")
    alerts = []
    hist = result.get("histogram")
    if isinstance(hist, Mapping):
        peak = hist.get("peakBin")
        if isinstance(peak, Mapping):
            for channel in ("r", "g", "b", "y"):
                value = peak.get(channel)
                if isinstance(value, (int, float)) \
                        and not isinstance(value, bool):
                    if value >= 255:
                        alerts.append(
                            "Histogramme : pic %s à %g/255, hautes "
                            "lumières possiblement écrêtées."
                            % (channel.upper(), value))
                    elif value <= 0:
                        alerts.append(
                            "Histogramme : pic %s à 0, noirs possiblement "
                            "bouchés." % channel.upper())
    wave = result.get("waveform")
    if isinstance(wave, Mapping):
        for key in ("maxPercent", "max_percent", "peakPercent"):
            value = wave.get(key)
            if isinstance(value, (int, float)) \
                    and not isinstance(value, bool) and value > 100.0:
                alerts.append("Waveform : maximum %.1f %% > 100 %%, "
                              "hors plage broadcast." % value)
        for key in ("minPercent", "min_percent"):
            value = wave.get(key)
            if isinstance(value, (int, float)) \
                    and not isinstance(value, bool) and value < 0.0:
                alerts.append("Waveform : minimum %.1f %% < 0 %%."
                              % value)
    if not alerts:
        alerts.append("Aucune alerte scopes sur les champs présents "
                      "(cela ne prouve pas un étalonnage correct).")
    return tuple(alerts)


# ------------------------------------------------------------- ducking/sidechain
def ducking_envelope(regions: Sequence, clip_start_seconds: float,
                     clip_end_seconds: float, base_db: float,
                     reduce_db: float, fade_seconds: float) -> tuple:
    """Enveloppe de ducking : points (temps timeline, niveau dB).

    Même sémantique que le moteur (``audio-dsp/ducking.rs``) : descente
    en ``fade`` avant chaque région de dialogue, niveau réduit pendant,
    remontée après ; régions chevauchantes ou proches fusionnées,
    tout est borné au clip, un bord de clip en pleine rampe reçoit la
    valeur de la rampe à ce bord. Régions hors clip ignorées.
    """
    start = _num(clip_start_seconds, "clip_start_seconds", 0.0, _MAX_SECONDS)
    end = _num(clip_end_seconds, "clip_end_seconds", 0.0, _MAX_SECONDS)
    if end <= start:
        raise _fail("clip_end_seconds doit suivre clip_start_seconds")
    base = _num(base_db, "base_db", -60.0, 15.0)
    reduce = abs(_num(reduce_db, "reduce_db", -60.0, 60.0))
    fade = _num(fade_seconds, "fade_seconds", 0.0, 10.0)
    ducked = max(-60.0, base - reduce)
    cleaned = []
    for item in regions or ():
        try:
            a, b = item
        except (TypeError, ValueError):
            raise _fail("regions: couples (début, fin) en secondes")
        a = _num(a, "region start", 0.0, _MAX_SECONDS)
        b = _num(b, "region end", 0.0, _MAX_SECONDS)
        if b <= a:
            raise _fail("region: fin doit suivre début")
        if b > start and a < end:
            cleaned.append((a, b))
    if len(cleaned) > _MAX_REGIONS:
        raise _fail("regions: %d max" % _MAX_REGIONS)
    cleaned.sort()
    merged: list = []
    for a, b in cleaned:
        if merged and a - fade <= merged[-1][1] + fade:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    points: list = []

    def push(t: float, level: float) -> None:
        t = min(max(t, start), end)
        level = round(min(max(level, -60.0), 15.0), 3)
        # Ne jamais fusionner deux points de même niveau : le second
        # borne le plateau ducké, sans lui la remontée partirait trop tôt.
        if points and abs(points[-1][0] - t) < 1e-9:
            points[-1] = (round(t, 6), level)
        else:
            points.append((round(t, 6), level))

    for a, b in merged:
        down_start, up_end = a - fade, b + fade
        if fade > 0 and down_start < start < a:
            push(start, base + (ducked - base)
                 * ((start - down_start) / fade))
        else:
            push(max(down_start, start), base if down_start >= start
                 else ducked)
        push(max(a, start), ducked)
        push(min(b, end), ducked)
        if fade > 0 and b < end < up_end:
            push(end, ducked + (base - ducked) * ((end - b) / fade))
        elif up_end <= end:
            push(up_end, base)
    return tuple(points)


@dataclass(frozen=True)
class DuckingOperation:
    """Ducking musique sous dialogue, exécutable dès aujourd'hui.

    L'enveloppe est calculée localement depuis les régions de dialogue
    fournies (détection = autre zone) et écrite en keyframes de volume
    (``volume.level``, dB) via ``yourcut.effect_update``. Le ducking
    Essential Sound du moteur reste un écart d'allowlist documenté.
    """

    music_clip_id: str
    dialogue_regions: tuple
    clip_start_seconds: float
    clip_end_seconds: float
    base_db: float = 0.0
    reduce_db: float = 12.0
    fade_seconds: float = 0.5

    tool = "yourcut.effect_update"

    def __post_init__(self) -> None:
        object.__setattr__(self, "music_clip_id",
                           _check_id(self.music_clip_id, "music_clip_id"))
        regions = tuple(self.dialogue_regions or ())
        if not regions:
            raise _fail("dialogue_regions: au moins une région requise")
        object.__setattr__(self, "dialogue_regions", regions)
        # Validation complète dès la construction (bornes, régions).
        ducking_envelope(regions, self.clip_start_seconds,
                         self.clip_end_seconds, self.base_db,
                         self.reduce_db, self.fade_seconds)

    @property
    def envelope(self) -> tuple:
        return ducking_envelope(self.dialogue_regions,
                                self.clip_start_seconds,
                                self.clip_end_seconds, self.base_db,
                                self.reduce_db, self.fade_seconds)

    def _curve(self) -> KeyframeCurveOperation:
        return KeyframeCurveOperation(
            clip_id=self.music_clip_id, effect_id="volume", param="level",
            points=tuple(KeyframePoint(at, level)
                         for at, level in self.envelope))

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        envelope = self.envelope
        curve_preview = self._curve().preview(registry)
        return Preview(
            tool=self.tool,
            summary="Ducking du clip musique %s : -%g dB sous %d région(s) "
                    "de dialogue, %d keyframes de volume"
                    % (self.music_clip_id, abs(self.reduce_db),
                       len(self.dialogue_regions), len(envelope)),
            executable=True,
            planned_calls=curve_preview.planned_calls,
            computed={"envelope": [{"at_seconds": t, "level_db": level}
                                   for t, level in envelope],
                      "ducked_db": max(-60.0, self.base_db
                                       - abs(self.reduce_db))},
            warnings=("Écrit des keyframes de volume ; les keyframes de "
                      "volume préexistants du clip ne sont pas effacés "
                      "(pas de commande d'effacement allowlistée).",),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        return self._curve().to_calls(registry, approved=approved)


@dataclass(frozen=True)
class SidechainOperation:
    """Sidechain typé (compresseur piloté par une piste source).

    Aperçu calculé (réduction de gain estimée) mais **non émissible**
    en l'état : ``mixer.setInsert`` n'est pas allowlisté et aucun
    schéma moteur lu n'expose de source sidechain. Émettre seulement
    l'insert compresseur serait un faux sidechain : refus typé.
    """

    track_id: str
    source_track_id: str
    threshold_db: float = -18.0
    ratio: float = 4.0
    attack_ms: float = 10.0
    release_ms: float = 200.0
    makeup_db: float = 0.0
    expected_source_peak_db: float = -6.0

    tool = "yourcut.audio_mix_update"

    def __post_init__(self) -> None:
        object.__setattr__(self, "track_id",
                           _check_id(self.track_id, "track_id"))
        object.__setattr__(self, "source_track_id",
                           _check_id(self.source_track_id, "source_track_id"))
        if self.track_id == self.source_track_id:
            raise _fail("sidechain: piste source = piste cible")
        object.__setattr__(self, "threshold_db",
                           _num(self.threshold_db, "threshold_db",
                                -60.0, 0.0))
        object.__setattr__(self, "ratio",
                           _num(self.ratio, "ratio", 1.0, 20.0))
        object.__setattr__(self, "attack_ms",
                           _num(self.attack_ms, "attack_ms", 0.1, 1000.0))
        object.__setattr__(self, "release_ms",
                           _num(self.release_ms, "release_ms", 1.0, 5000.0))
        object.__setattr__(self, "makeup_db",
                           _num(self.makeup_db, "makeup_db", -24.0, 24.0))
        object.__setattr__(self, "expected_source_peak_db",
                           _num(self.expected_source_peak_db,
                                "expected_source_peak_db", -60.0, 0.0))

    @property
    def estimated_gain_reduction_db(self) -> float:
        over = max(0.0, self.expected_source_peak_db - self.threshold_db)
        return round(over * (1.0 - 1.0 / self.ratio), 2)

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        return Preview(
            tool=self.tool,
            summary="Sidechain piste %s pilotée par %s : seuil %g dB, "
                    "ratio %g:1, réduction estimée %.2f dB"
                    % (self.track_id, self.source_track_id,
                       self.threshold_db, self.ratio,
                       self.estimated_gain_reduction_db),
            executable=False,
            planned_calls=(_planned(self.tool, "mixer.addInsert", {
                "track_id": self.track_id, "effect_id": "compressor"}),),
            computed={"estimated_gain_reduction_db":
                      self.estimated_gain_reduction_db},
            gaps=(REGISTRY_GAPS["sidechain"],),
            warnings=("Non émissible : mixer.setInsert hors allowlist et "
                      "aucune source sidechain dans les schémas moteur "
                      "lus ; alternative exécutable : DuckingOperation.",
                      ),
        )

    def to_calls(self, registry: Registry, *, approved: bool = False) -> tuple:
        raise OperationNotAllowlisted(
            "sidechain non émissible en l'état (voir aperçu) ; "
            "utiliser DuckingOperation pour l'effet audible",
            REGISTRY_GAPS["sidechain"])


# ------------------------------------------------------------------ plan complet
@dataclass(frozen=True)
class EditPlan:
    """Lot d'opérations typées : aperçu global, émission séparée.

    Les opérations exécutables et les écarts sont **séparés
    explicitement** : ``executable_calls`` ne contient que du allowlisté
    approuvé, ``gaps`` liste ce qui n'a pas été émis et pourquoi.
    Rien n'est appliqué en silence.
    """

    operations: tuple
    label: str = "montage IA"

    def __post_init__(self) -> None:
        ops = tuple(self.operations or ())
        if not ops:
            raise _fail("plan sans opération")
        for op in ops:
            if not hasattr(op, "preview") or not hasattr(op, "to_calls"):
                raise _fail("opération non typée dans le plan: %r" % (op,))
        object.__setattr__(self, "operations", ops)
        if not isinstance(self.label, str) or not self.label.strip() \
                or len(self.label) > 200:
            raise _fail("label de plan invalide")

    def previews(self, registry: Optional[Registry] = None) -> tuple:
        return tuple(op.preview(registry) for op in self.operations)

    def preview(self, registry: Optional[Registry] = None) -> Preview:
        previews = self.previews(registry)
        planned, gaps, warnings = [], [], []
        for item in previews:
            planned.extend(item.planned_calls)
            gaps.extend(item.gaps)
            warnings.extend(item.warnings)
        return Preview(
            tool="yourcut.plan_preview",
            summary="Plan %r : %d opération(s), %d appel(s) prévu(s), "
                    "%d écart(s) d'allowlist"
                    % (self.label, len(previews), len(planned), len(gaps)),
            executable=all(p.executable for p in previews),
            planned_calls=tuple(planned),
            computed={"operation_count": len(previews),
                      "executable_operations":
                          sum(1 for p in previews if p.executable)},
            gaps=tuple(gaps), warnings=tuple(warnings),
        )

    def executable_calls(self, registry: Registry, *,
                         approved: bool = False) -> tuple:
        """(appels allowlistés, écarts) — les écarts ne sont pas émis."""
        calls, gaps = [], []
        for op in self.operations:
            try:
                calls.extend(op.to_calls(registry, approved=approved))
            except OperationNotAllowlisted as exc:
                gaps.append({"tool": getattr(op, "tool", "?"),
                             "message": str(exc), "gap": exc.gap})
        return tuple(calls), tuple(gaps)


def execute_plan(adapter: Any, registry: Registry, plan: EditPlan, *,
                 approved: bool = False) -> dict:
    """Exécute la partie allowlistée d'un plan via l'adaptateur Craft.

    Retourne résultats publics + écarts non émis. Sans ``approved``,
    le registre refuse les écritures avant tout processus. Un échec
    moteur en cours de lot remonte tel quel (``completed`` porté par
    l'erreur de l'adaptateur), rien n'est masqué.
    """
    calls, gaps = plan.executable_calls(registry, approved=approved)
    results = adapter.execute_many(calls) if calls else ()
    return {
        "label": plan.label,
        "executed": [r.to_public_dict() for r in results],
        "not_emitted_gaps": list(gaps),
        "preview_hash": plan.preview(registry).preview_hash,
    }

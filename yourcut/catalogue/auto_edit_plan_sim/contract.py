"""Contrat simulé « plan auto-edit IA » — logique pure, aucun moteur.

Prototype catalogue YourCut : simule le contrat d'un plan de montage
automatique proposé par une IA, sans analyser de média, sans rendre
d'aperçu, sans appliquer quoi que ce soit à un projet réel et sans
réseau ni E/S. Bibliothèque standard seule, aucun horloge implicite
(les instants d'aperçu/approbation sont injectés par l'appelant).

Choix de contrat (simulation, à confirmer avant intégration réelle) :

- entrées = fixtures d'analyse déjà produites ailleurs (scènes,
  silences, sous-titres) ; le planificateur est déterministe : mêmes
  entrées, dans n'importe quel ordre, même plan, même ``plan_hash`` ;
- opérations **typées en liste fermée** (``keep_segment``,
  ``remove_silence``, ``add_caption``, ``insert_asset``) ; toute autre
  opération, ou toute clé supplémentaire (``command``, ``path``…),
  est refusée à la lecture d'un plan non fiable ;
- **aperçu + approbation obligatoires** : un plan naît sans aperçu et
  ne peut pas être approuvé ainsi ; l'aperçu est lié au ``plan_hash``
  exact, l'approbation exige le hash d'aperçu vu, et l'application
  simulée exige un reçu émis par le gate, à usage unique ;
- **budget durée cible** : la durée planifiée doit tenir dans
  ``cible ± tolérance`` ; le planificateur raccourcit de façon
  déterministe (scènes les moins importantes d'abord) ou refuse
  (``budget_unreachable``) plutôt que d'inventer du contenu ;
- **licence déclarée obligatoire** pour tout asset du périmètre, en
  liste fermée simulée ; aucune vérification juridique réelle ;
- diff lisible en français, qui ne peut pas être forgé par le texte
  d'un sous-titre (contrôles refusés, espaces normalisés à l'affichage).

Ce que ce prototype ne prouve pas : la qualité éditoriale du montage,
l'exactitude de l'analyse (scènes/silences/captions sont des
fixtures), le rendu d'aperçu, ni l'application par un moteur réel
(Craft/MLT/FFmpeg). Voir ``docs/catalogue/auto-edit-plan-sim.md``.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass, replace
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "VERSION",
    "ALLOWED_LICENCES",
    "OPERATION_KINDS",
    "PlanError",
    "Asset",
    "Scene",
    "Silence",
    "Caption",
    "AnalysisBundle",
    "Brief",
    "KeepSegment",
    "RemoveSilence",
    "AddCaption",
    "InsertAsset",
    "PreviewBinding",
    "AutoEditPlan",
    "ApprovalReceipt",
    "ApprovedPlan",
    "ApplyResult",
    "AutoEditGate",
    "build_plan",
    "attach_preview",
    "plan_to_dict",
    "plan_from_dict",
    "render_diff_fr",
    "MAX_DURATION_MS",
    "MAX_OPERATIONS",
]

VERSION = "yourcut.auto-edit-plan-sim/1"

# Liste fermée simulée des licences déclarées acceptées. Déclarée ne
# veut pas dire vérifiée : aucun registre n'est consulté ici.
ALLOWED_LICENCES = frozenset(
    {
        "CC0-1.0",
        "CC-BY-4.0",
        "CC-BY-SA-4.0",
        "MIT",
        "Apache-2.0",
        "propriete-utilisateur",
        "licence-commerciale-declaree",
    }
)

OPERATION_KINDS = frozenset(
    {"keep_segment", "remove_silence", "add_caption", "insert_asset"}
)

MAX_DURATION_MS = 24 * 60 * 60 * 1000
MAX_ASSETS = 64
MAX_SCENES = 1_000
MAX_SILENCES = 5_000
MAX_CAPTIONS = 5_000
MAX_OPERATIONS = 10_000
MAX_TEXT_CHARS = 500
MAX_PREVIEW_TTL_S = 3_600
MAX_GATE_REGISTRY = 10_000

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
_PREVIEW_REF = re.compile(r"^pv_[0-9a-f]{64}$")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_WARNING = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_:\-]{0,127}$")
_BIDI_CONTROLS = frozenset(
    "‪‫‬‭‮⁦⁧⁨⁩"
)


class PlanError(ValueError):
    """Refus typé du contrat ; ``code`` stable, message en français."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> PlanError:
    return PlanError(code, message)


def _check_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise _fail(
            "invalid_input",
            f"{field} doit être un identifiant opaque "
            "(lettres/chiffres/-/_ , 3 à 128 caractères), "
            "jamais un chemin ni une URL.",
        )
    return value


def _check_int(value: Any, field: str, minimum: int, maximum: int) -> int:
    # type() exact : True/1.0/"1000" ne sont pas des millisecondes.
    if type(value) is not int or not (minimum <= value <= maximum):
        raise _fail(
            "invalid_input",
            f"{field} doit être un entier entre {minimum} et {maximum}.",
        )
    return value


def _check_bool(value: Any, field: str) -> bool:
    if type(value) is not bool:
        raise _fail("invalid_input", f"{field} doit être un booléen.")
    return value


def _check_range(start: Any, end: Any, field: str) -> None:
    _check_int(start, f"{field}.start_ms", 0, MAX_DURATION_MS)
    _check_int(end, f"{field}.end_ms", 0, MAX_DURATION_MS)
    if end <= start:
        raise _fail(
            "invalid_input",
            f"{field} : la fin ({end} ms) doit dépasser le début ({start} ms).",
        )


def _check_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _fail("invalid_input", f"{field} doit être un texte non vide.")
    if len(value) > MAX_TEXT_CHARS:
        raise _fail(
            "invalid_input",
            f"{field} dépasse {MAX_TEXT_CHARS} caractères.",
        )
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value) or (
        _BIDI_CONTROLS & set(value)
    ):
        raise _fail(
            "invalid_input",
            f"{field} contient un caractère de contrôle interdit.",
        )
    return value


def _canonical_hash(domain: str, payload: Mapping[str, Any]) -> str:
    raw = json.dumps(
        {"domain": domain, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _check_licence(asset: "Asset") -> None:
    if asset.licence is None or (
        isinstance(asset.licence, str) and not asset.licence.strip()
    ):
        raise _fail(
            "licence_missing",
            f"Asset {asset.asset_id} sans licence déclarée : refusé. "
            "Déclarez une licence avant tout plan.",
        )
    if asset.licence not in ALLOWED_LICENCES:
        raise _fail(
            "licence_unknown",
            f"Licence « {asset.licence} » de l'asset {asset.asset_id} "
            "hors liste fermée simulée : refusée.",
        )


# ---------------------------------------------------------------- entrées


@dataclass(frozen=True)
class Asset:
    """Asset du périmètre. ``licence=None`` est représentable (état
    déclaré), mais tout plan le refuse : voir ``_check_licence``."""

    asset_id: str
    duration_ms: int
    licence: Optional[str] = None

    def __post_init__(self) -> None:
        _check_id(self.asset_id, "asset_id")
        _check_int(self.duration_ms, "duration_ms", 1, MAX_DURATION_MS)
        if self.licence is not None and (
            not isinstance(self.licence, str) or len(self.licence) > 64
        ):
            raise _fail(
                "invalid_input", "licence doit être une chaîne courte ou None."
            )


@dataclass(frozen=True)
class Scene:
    scene_id: str
    asset_id: str
    start_ms: int
    end_ms: int
    importance_permille: int = 500

    def __post_init__(self) -> None:
        _check_id(self.scene_id, "scene_id")
        _check_id(self.asset_id, "asset_id")
        _check_range(self.start_ms, self.end_ms, "scène")
        _check_int(self.importance_permille, "importance_permille", 0, 1000)

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass(frozen=True)
class Silence:
    asset_id: str
    start_ms: int
    end_ms: int

    def __post_init__(self) -> None:
        _check_id(self.asset_id, "asset_id")
        _check_range(self.start_ms, self.end_ms, "silence")

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass(frozen=True)
class Caption:
    caption_id: str
    asset_id: str
    start_ms: int
    end_ms: int
    text: str

    def __post_init__(self) -> None:
        _check_id(self.caption_id, "caption_id")
        _check_id(self.asset_id, "asset_id")
        _check_range(self.start_ms, self.end_ms, "sous-titre")
        _check_text(self.text, "texte du sous-titre")


@dataclass(frozen=True)
class AnalysisBundle:
    """Analyse d'entrée (fixtures) : assets + scènes/silences/captions."""

    assets: tuple[Asset, ...]
    scenes: tuple[Scene, ...]
    silences: tuple[Silence, ...] = ()
    captions: tuple[Caption, ...] = ()

    def __post_init__(self) -> None:
        for field, items, kind, cap in (
            ("assets", self.assets, Asset, MAX_ASSETS),
            ("scenes", self.scenes, Scene, MAX_SCENES),
            ("silences", self.silences, Silence, MAX_SILENCES),
            ("captions", self.captions, Caption, MAX_CAPTIONS),
        ):
            if type(items) is not tuple or len(items) > cap:
                raise _fail(
                    "invalid_input",
                    f"{field} doit être un tuple d'au plus {cap} éléments.",
                )
            if any(type(item) is not kind for item in items):
                raise _fail(
                    "invalid_input", f"{field} ne contient que des {kind.__name__}."
                )
        if not self.assets or not self.scenes:
            raise _fail(
                "invalid_input", "Il faut au moins un asset et une scène."
            )
        asset_ids = [a.asset_id for a in self.assets]
        if len(set(asset_ids)) != len(asset_ids):
            raise _fail("invalid_input", "asset_id en double dans le bundle.")
        for label, ids in (
            ("scene_id", [s.scene_id for s in self.scenes]),
            ("caption_id", [c.caption_id for c in self.captions]),
        ):
            if len(set(ids)) != len(ids):
                raise _fail("invalid_input", f"{label} en double dans le bundle.")
        by_id = {a.asset_id: a for a in self.assets}
        for item in (*self.scenes, *self.silences, *self.captions):
            asset = by_id.get(item.asset_id)
            if asset is None:
                raise _fail(
                    "invalid_input",
                    f"Référence à un asset inconnu : {item.asset_id}.",
                )
            if item.end_ms > asset.duration_ms:
                raise _fail(
                    "invalid_input",
                    f"Plage {item.start_ms}–{item.end_ms} ms hors de "
                    f"l'asset {item.asset_id} ({asset.duration_ms} ms).",
                )
        # Scènes et sous-titres ne se chevauchent pas sur un même asset
        # (se toucher est autorisé) ; les silences, eux, seront fusionnés.
        for label, items in (("scènes", self.scenes), ("sous-titres", self.captions)):
            ordered = sorted(items, key=lambda i: (i.asset_id, i.start_ms, i.end_ms))
            for prev, cur in zip(ordered, ordered[1:]):
                if prev.asset_id == cur.asset_id and cur.start_ms < prev.end_ms:
                    raise _fail(
                        "invalid_input",
                        f"{label} qui se chevauchent sur {cur.asset_id} : "
                        f"{prev.start_ms}–{prev.end_ms} et "
                        f"{cur.start_ms}–{cur.end_ms} ms.",
                    )


@dataclass(frozen=True)
class Brief:
    """Consigne de montage : budget durée cible + règles déterministes."""

    target_duration_ms: int
    tolerance_ms: int = 0
    remove_silences: bool = True
    add_captions: bool = True
    silence_threshold_ms: int = 800
    silence_padding_ms: int = 150
    min_cut_ms: int = 300
    min_segment_ms: int = 1_000
    min_caption_ms: int = 400

    def __post_init__(self) -> None:
        _check_int(self.target_duration_ms, "target_duration_ms", 1, MAX_DURATION_MS)
        _check_int(self.tolerance_ms, "tolerance_ms", 0, MAX_DURATION_MS)
        if self.tolerance_ms >= self.target_duration_ms:
            raise _fail(
                "invalid_input",
                "tolerance_ms doit rester inférieure à la durée cible.",
            )
        _check_bool(self.remove_silences, "remove_silences")
        _check_bool(self.add_captions, "add_captions")
        _check_int(self.silence_threshold_ms, "silence_threshold_ms", 0, MAX_DURATION_MS)
        _check_int(self.silence_padding_ms, "silence_padding_ms", 0, MAX_DURATION_MS)
        _check_int(self.min_cut_ms, "min_cut_ms", 1, MAX_DURATION_MS)
        _check_int(self.min_segment_ms, "min_segment_ms", 1, MAX_DURATION_MS)
        _check_int(self.min_caption_ms, "min_caption_ms", 1, MAX_DURATION_MS)

    @property
    def min_budget_ms(self) -> int:
        return self.target_duration_ms - self.tolerance_ms

    @property
    def max_budget_ms(self) -> int:
        return self.target_duration_ms + self.tolerance_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_duration_ms": self.target_duration_ms,
            "tolerance_ms": self.tolerance_ms,
            "remove_silences": self.remove_silences,
            "add_captions": self.add_captions,
            "silence_threshold_ms": self.silence_threshold_ms,
            "silence_padding_ms": self.silence_padding_ms,
            "min_cut_ms": self.min_cut_ms,
            "min_segment_ms": self.min_segment_ms,
            "min_caption_ms": self.min_caption_ms,
        }


# ------------------------------------------------------------- opérations
# Liste fermée : quatre types, aucun champ libre. Un plan dict qui
# propose autre chose (shell, chemin, URL, effet inconnu) est refusé.


@dataclass(frozen=True)
class KeepSegment:
    op_id: str
    asset_id: str
    scene_id: str
    source_start_ms: int
    source_end_ms: int
    timeline_start_ms: int
    importance_permille: int = 500
    kind: str = "keep_segment"

    def __post_init__(self) -> None:
        if self.kind != "keep_segment":
            raise _fail("unknown_operation", f"Opération inconnue : {self.kind!r}.")
        _check_id(self.op_id, "op_id")
        _check_id(self.asset_id, "asset_id")
        _check_id(self.scene_id, "scene_id")
        _check_range(self.source_start_ms, self.source_end_ms, "segment conservé")
        _check_int(self.timeline_start_ms, "timeline_start_ms", 0, MAX_DURATION_MS)
        _check_int(self.importance_permille, "importance_permille", 0, 1000)

    @property
    def duration_ms(self) -> int:
        return self.source_end_ms - self.source_start_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "op_id": self.op_id,
            "asset_id": self.asset_id,
            "scene_id": self.scene_id,
            "source_start_ms": self.source_start_ms,
            "source_end_ms": self.source_end_ms,
            "timeline_start_ms": self.timeline_start_ms,
            "importance_permille": self.importance_permille,
        }


@dataclass(frozen=True)
class RemoveSilence:
    op_id: str
    asset_id: str
    source_start_ms: int
    source_end_ms: int
    kind: str = "remove_silence"

    def __post_init__(self) -> None:
        if self.kind != "remove_silence":
            raise _fail("unknown_operation", f"Opération inconnue : {self.kind!r}.")
        _check_id(self.op_id, "op_id")
        _check_id(self.asset_id, "asset_id")
        _check_range(self.source_start_ms, self.source_end_ms, "silence retiré")

    @property
    def duration_ms(self) -> int:
        return self.source_end_ms - self.source_start_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "op_id": self.op_id,
            "asset_id": self.asset_id,
            "source_start_ms": self.source_start_ms,
            "source_end_ms": self.source_end_ms,
        }


@dataclass(frozen=True)
class AddCaption:
    op_id: str
    caption_id: str
    asset_id: str
    timeline_start_ms: int
    timeline_end_ms: int
    text: str
    kind: str = "add_caption"

    def __post_init__(self) -> None:
        if self.kind != "add_caption":
            raise _fail("unknown_operation", f"Opération inconnue : {self.kind!r}.")
        _check_id(self.op_id, "op_id")
        _check_id(self.caption_id, "caption_id")
        _check_id(self.asset_id, "asset_id")
        _check_range(self.timeline_start_ms, self.timeline_end_ms, "sous-titre planifié")
        _check_text(self.text, "texte du sous-titre")

    @property
    def duration_ms(self) -> int:
        return self.timeline_end_ms - self.timeline_start_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "op_id": self.op_id,
            "caption_id": self.caption_id,
            "asset_id": self.asset_id,
            "timeline_start_ms": self.timeline_start_ms,
            "timeline_end_ms": self.timeline_end_ms,
            "text": self.text,
        }


@dataclass(frozen=True)
class InsertAsset:
    """Insertion (plan B-roll…) : occupe la timeline, asset licencié exigé.
    Le planificateur n'en génère pas ; un plan proposé peut en contenir."""

    op_id: str
    asset_id: str
    timeline_start_ms: int
    source_start_ms: int
    duration_ms: int
    kind: str = "insert_asset"

    def __post_init__(self) -> None:
        if self.kind != "insert_asset":
            raise _fail("unknown_operation", f"Opération inconnue : {self.kind!r}.")
        _check_id(self.op_id, "op_id")
        _check_id(self.asset_id, "asset_id")
        _check_int(self.timeline_start_ms, "timeline_start_ms", 0, MAX_DURATION_MS)
        _check_int(self.source_start_ms, "source_start_ms", 0, MAX_DURATION_MS)
        _check_int(self.duration_ms, "duration_ms", 1, MAX_DURATION_MS)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "op_id": self.op_id,
            "asset_id": self.asset_id,
            "timeline_start_ms": self.timeline_start_ms,
            "source_start_ms": self.source_start_ms,
            "duration_ms": self.duration_ms,
        }


Operation = KeepSegment | RemoveSilence | AddCaption | InsertAsset
_OPERATION_TYPES = (KeepSegment, RemoveSilence, AddCaption, InsertAsset)


@dataclass(frozen=True)
class PreviewBinding:
    """Aperçu avant/après lié au hash exact du plan (références opaques
    adressées par contenu, comme ``preview_contract_sim`` ; aucun rendu
    n'est produit ici)."""

    preview_id: str
    plan_hash: str
    before_ref: str
    after_ref: str
    created_at_s: int
    expires_at_s: int

    def __post_init__(self) -> None:
        _check_id(self.preview_id, "preview_id")
        if not isinstance(self.plan_hash, str) or not _SHA256_HEX.match(self.plan_hash):
            raise _fail("invalid_input", "plan_hash doit être un sha256 hexadécimal.")
        for field, ref in (("before_ref", self.before_ref), ("after_ref", self.after_ref)):
            if not isinstance(ref, str) or not _PREVIEW_REF.match(ref):
                raise _fail(
                    "invalid_input",
                    f"{field} doit être une référence d'aperçu opaque pv_<sha256>.",
                )
        if self.before_ref == self.after_ref:
            raise _fail(
                "invalid_input",
                "Aperçu avant/après identique : aucun changement à juger.",
            )
        _check_int(self.created_at_s, "created_at_s", 0, 2**53)
        _check_int(self.expires_at_s, "expires_at_s", 0, 2**53)
        if not (0 < self.expires_at_s - self.created_at_s <= MAX_PREVIEW_TTL_S):
            raise _fail(
                "invalid_input",
                f"Durée de vie d'aperçu entre 1 et {MAX_PREVIEW_TTL_S} s exigée.",
            )

    @property
    def preview_hash(self) -> str:
        return _canonical_hash(
            "yourcut.auto-edit-plan-sim/preview/1",
            {
                "preview_id": self.preview_id,
                "plan_hash": self.plan_hash,
                "before_ref": self.before_ref,
                "after_ref": self.after_ref,
                "created_at_s": self.created_at_s,
                "expires_at_s": self.expires_at_s,
            },
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "preview_id": self.preview_id,
            "plan_hash": self.plan_hash,
            "before_ref": self.before_ref,
            "after_ref": self.after_ref,
            "created_at_s": self.created_at_s,
            "expires_at_s": self.expires_at_s,
            "preview_hash": self.preview_hash,
        }


@dataclass(frozen=True)
class AutoEditPlan:
    """Plan immuable. Le hash couvre tout le contenu sauf l'aperçu
    (sinon liaison circulaire) ; l'aperçu, s'il existe, doit porter
    ce hash exact."""

    input_digest: str
    analysed_duration_ms: int
    planned_duration_ms: int
    brief: Brief
    assets: tuple[Asset, ...]
    operations: tuple[Operation, ...]
    warnings: tuple[str, ...] = ()
    preview: Optional[PreviewBinding] = None

    def __post_init__(self) -> None:
        if not isinstance(self.input_digest, str) or not _SHA256_HEX.match(
            self.input_digest
        ):
            raise _fail("invalid_input", "input_digest doit être un sha256 hexadécimal.")
        _check_int(self.analysed_duration_ms, "analysed_duration_ms", 0, MAX_DURATION_MS)
        _check_int(self.planned_duration_ms, "planned_duration_ms", 1, MAX_DURATION_MS)
        if type(self.brief) is not Brief:
            raise _fail("invalid_input", "brief doit être un Brief.")
        if type(self.assets) is not tuple or not self.assets or len(self.assets) > MAX_ASSETS:
            raise _fail("invalid_input", "assets doit être un tuple non vide borné.")
        if any(type(a) is not Asset for a in self.assets):
            raise _fail("invalid_input", "assets ne contient que des Asset.")
        asset_ids = [a.asset_id for a in self.assets]
        if len(set(asset_ids)) != len(asset_ids):
            raise _fail("invalid_input", "asset_id en double dans le plan.")
        for asset in self.assets:
            _check_licence(asset)  # refus asset sans licence / inconnue
        if (
            type(self.operations) is not tuple
            or not self.operations
            or len(self.operations) > MAX_OPERATIONS
        ):
            raise _fail("invalid_input", "operations doit être un tuple non vide borné.")
        if any(type(op) not in _OPERATION_TYPES for op in self.operations):
            raise _fail(
                "unknown_operation",
                "Opération hors liste fermée "
                f"({', '.join(sorted(OPERATION_KINDS))}) : refusée.",
            )
        op_ids = [op.op_id for op in self.operations]
        if len(set(op_ids)) != len(op_ids):
            raise _fail("invalid_input", "op_id en double dans le plan.")
        if type(self.warnings) is not tuple or any(
            not isinstance(w, str) or not _WARNING.match(w) for w in self.warnings
        ):
            raise _fail("invalid_input", "warnings doit contenir des codes bornés.")
        if list(self.warnings) != sorted(set(self.warnings)):
            raise _fail("invalid_input", "warnings triés et sans doublon exigés.")
        if self.preview is not None:
            _revalidate_preview(self.preview)  # forgé sans __init__ inclus

        by_id = {a.asset_id: a for a in self.assets}
        occupants: list[tuple[int, int, str]] = []  # (début, fin, op_id)
        keeps: list[KeepSegment] = []
        for op in self.operations:
            asset = by_id.get(op.asset_id)
            if asset is None:
                raise _fail(
                    "invalid_input",
                    f"Opération {op.op_id} sur un asset absent du plan : {op.asset_id}.",
                )
            if isinstance(op, KeepSegment):
                if op.source_end_ms > asset.duration_ms:
                    raise _fail("invalid_input", f"{op.op_id} hors de l'asset source.")
                occupants.append(
                    (op.timeline_start_ms, op.timeline_start_ms + op.duration_ms, op.op_id)
                )
                keeps.append(op)
            elif isinstance(op, InsertAsset):
                if op.source_start_ms + op.duration_ms > asset.duration_ms:
                    raise _fail(
                        "invalid_input",
                        f"{op.op_id} insère hors de l'asset {op.asset_id} "
                        f"({op.source_start_ms}+{op.duration_ms} > "
                        f"{asset.duration_ms} ms).",
                    )
                occupants.append(
                    (op.timeline_start_ms, op.timeline_start_ms + op.duration_ms, op.op_id)
                )
            elif isinstance(op, RemoveSilence):
                if op.source_end_ms > asset.duration_ms:
                    raise _fail("invalid_input", f"{op.op_id} hors de l'asset source.")
            elif isinstance(op, AddCaption):
                if op.timeline_end_ms > self.planned_duration_ms:
                    raise _fail(
                        "invalid_input",
                        f"{op.op_id} dépasse la durée planifiée.",
                    )
        if not occupants:
            raise _fail("invalid_input", "Plan sans segment ni insertion : rien à monter.")
        # La timeline est pavée sans trou ni chevauchement, depuis 0.
        cursor = 0
        for start, end, op_id in sorted(occupants):
            if start != cursor:
                raise _fail(
                    "invalid_input",
                    f"Timeline non continue : {op_id} commence à {start} ms, "
                    f"attendu {cursor} ms (trou ou chevauchement).",
                )
            cursor = end
        if cursor != self.planned_duration_ms:
            raise _fail(
                "invalid_input",
                f"Durée planifiée déclarée {self.planned_duration_ms} ms, "
                f"segments totalisant {cursor} ms.",
            )
        if not (self.brief.min_budget_ms <= cursor <= self.brief.max_budget_ms):
            raise _fail(
                "budget_exceeded",
                f"Durée planifiée {cursor} ms hors budget "
                f"{self.brief.target_duration_ms} ± {self.brief.tolerance_ms} ms "
                f"({self.brief.min_budget_ms}–{self.brief.max_budget_ms} ms) : refusé.",
            )
        kept_total = sum(op.duration_ms for op in keeps)
        if self.analysed_duration_ms < kept_total:
            raise _fail(
                "invalid_input",
                f"Durée analysée {self.analysed_duration_ms} ms inférieure "
                f"aux segments conservés ({kept_total} ms) : incohérent.",
            )
        # Un silence « retiré » ne peut pas recouper un segment conservé.
        for op in self.operations:
            if isinstance(op, RemoveSilence):
                for keep in keeps:
                    if (
                        keep.asset_id == op.asset_id
                        and op.source_start_ms < keep.source_end_ms
                        and keep.source_start_ms < op.source_end_ms
                    ):
                        raise _fail(
                            "invalid_input",
                            f"{op.op_id} retire un silence qui recoupe "
                            f"le segment conservé {keep.op_id}.",
                        )
        # Sous-titres planifiés : pas de chevauchement sur la timeline.
        captions = sorted(
            (op for op in self.operations if isinstance(op, AddCaption)),
            key=lambda op: (op.timeline_start_ms, op.timeline_end_ms, op.op_id),
        )
        for prev, cur in zip(captions, captions[1:]):
            if cur.timeline_start_ms < prev.timeline_end_ms:
                raise _fail(
                    "invalid_input",
                    f"Sous-titres planifiés qui se chevauchent : "
                    f"{prev.op_id} et {cur.op_id}.",
                )
        if self.preview is not None and self.preview.plan_hash != self.plan_hash:
            raise _fail(
                "preview_hash_mismatch",
                "Aperçu lié à un autre plan (plan_hash divergent) : refusé. "
                "Rendez un nouvel aperçu pour ce plan exact.",
            )

    def _content_dict(self) -> dict[str, Any]:
        return {
            "version": VERSION,
            "input_digest": self.input_digest,
            "analysed_duration_ms": self.analysed_duration_ms,
            "planned_duration_ms": self.planned_duration_ms,
            "brief": self.brief.to_dict(),
            "assets": [
                {
                    "asset_id": a.asset_id,
                    "duration_ms": a.duration_ms,
                    "licence": a.licence,
                }
                for a in self.assets
            ],
            "operations": [op.to_dict() for op in self.operations],
            "warnings": list(self.warnings),
        }

    @property
    def plan_hash(self) -> str:
        return _canonical_hash("yourcut.auto-edit-plan-sim/plan/1", self._content_dict())

    @property
    def plan_id(self) -> str:
        return f"plan_{self.plan_hash[:16]}"

    def operations_of(self, kind: str) -> tuple[Operation, ...]:
        return tuple(op for op in self.operations if op.kind == kind)


def _revalidate_plan(plan: Any) -> AutoEditPlan:
    """Re-valide un plan possiblement forgé sans ``__init__``."""
    if type(plan) is not AutoEditPlan:
        raise _fail("invalid_input", "Un AutoEditPlan est exigé.")
    try:
        rebuilt = AutoEditPlan(
            input_digest=plan.input_digest,
            analysed_duration_ms=plan.analysed_duration_ms,
            planned_duration_ms=plan.planned_duration_ms,
            brief=plan.brief,
            assets=plan.assets,
            operations=plan.operations,
            warnings=plan.warnings,
            preview=plan.preview,
        )
    except AttributeError as exc:
        raise _fail("invalid_input", f"Plan forgé ou incomplet : {exc}.") from exc
    if rebuilt.plan_hash != plan.plan_hash:
        raise _fail("invalid_input", "Plan incohérent après re-validation.")
    return rebuilt


def _revalidate_preview(preview: Any) -> PreviewBinding:
    if type(preview) is not PreviewBinding:
        raise _fail("invalid_input", "Un PreviewBinding est exigé.")
    try:
        return PreviewBinding(
            preview_id=preview.preview_id,
            plan_hash=preview.plan_hash,
            before_ref=preview.before_ref,
            after_ref=preview.after_ref,
            created_at_s=preview.created_at_s,
            expires_at_s=preview.expires_at_s,
        )
    except AttributeError as exc:
        raise _fail("invalid_input", f"Aperçu forgé ou incomplet : {exc}.") from exc


def attach_preview(plan: AutoEditPlan, preview: PreviewBinding) -> AutoEditPlan:
    """Lie un aperçu au plan ; refuse un aperçu d'un autre plan."""
    plan = _revalidate_plan(plan)
    preview = _revalidate_preview(preview)
    if preview.plan_hash != plan.plan_hash:
        raise _fail(
            "preview_hash_mismatch",
            "Aperçu lié à un autre plan (plan_hash divergent) : refusé.",
        )
    return replace(plan, preview=preview)


# ----------------------------------------------------------- planificateur


@dataclass
class _Seg:
    asset_id: str
    scene_id: str
    start_ms: int
    end_ms: int
    importance_permille: int
    timeline_start_ms: int = 0

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


def _bundle_digest(bundle: AnalysisBundle, brief: Brief) -> str:
    payload = {
        "assets": sorted(
            (
                {
                    "asset_id": a.asset_id,
                    "duration_ms": a.duration_ms,
                    "licence": a.licence,
                }
                for a in bundle.assets
            ),
            key=lambda a: a["asset_id"],
        ),
        "scenes": sorted(
            (
                {
                    "scene_id": s.scene_id,
                    "asset_id": s.asset_id,
                    "start_ms": s.start_ms,
                    "end_ms": s.end_ms,
                    "importance_permille": s.importance_permille,
                }
                for s in bundle.scenes
            ),
            key=lambda s: (s["asset_id"], s["start_ms"], s["scene_id"]),
        ),
        "silences": sorted(
            (
                {"asset_id": s.asset_id, "start_ms": s.start_ms, "end_ms": s.end_ms}
                for s in bundle.silences
            ),
            key=lambda s: (s["asset_id"], s["start_ms"], s["end_ms"]),
        ),
        "captions": sorted(
            (
                {
                    "caption_id": c.caption_id,
                    "asset_id": c.asset_id,
                    "start_ms": c.start_ms,
                    "end_ms": c.end_ms,
                    "text": c.text,
                }
                for c in bundle.captions
            ),
            key=lambda c: (c["asset_id"], c["start_ms"], c["caption_id"]),
        ),
        "brief": brief.to_dict(),
    }
    return _canonical_hash("yourcut.auto-edit-plan-sim/input/1", payload)


def build_plan(bundle: AnalysisBundle, brief: Brief) -> AutoEditPlan:
    """Plan déterministe depuis scènes/silences/captions (fixtures).

    Règles, dans l'ordre : licence de chaque asset du périmètre ;
    scènes triées par (asset, début) ; silences ≥ seuil retirés en
    gardant ``silence_padding_ms`` de chaque côté ; segments trop
    courts écartés avec avertissement ; si la durée dépasse le budget,
    raccourcissement/retrait des segments les moins importants
    d'abord (à importance égale : le plus long, puis le plus tardif)
    en visant la cible exacte ; si la matière manque pour atteindre
    le budget minimal, refus — on n'invente pas de contenu.
    Le plan retourné n'a **pas** d'aperçu : approbation impossible
    avant ``attach_preview``.
    """
    if type(bundle) is not AnalysisBundle or type(brief) is not Brief:
        raise _fail("invalid_input", "AnalysisBundle et Brief exigés.")
    try:  # objets forgés sans __init__ : re-validation complète
        bundle = AnalysisBundle(
            assets=bundle.assets,
            scenes=bundle.scenes,
            silences=bundle.silences,
            captions=bundle.captions,
        )
        brief = Brief(**brief.to_dict())
    except AttributeError as exc:
        raise _fail("invalid_input", f"Entrée forgée ou incomplète : {exc}.") from exc
    for asset in bundle.assets:
        _check_licence(asset)

    warnings: list[str] = []
    scenes = sorted(
        bundle.scenes, key=lambda s: (s.asset_id, s.start_ms, s.end_ms, s.scene_id)
    )
    analysed = sum(s.duration_ms for s in scenes)

    # Silences fusionnés par asset (chevauchements d'analyse tolérés).
    merged: dict[str, list[list[int]]] = {}
    for silence in sorted(
        bundle.silences, key=lambda s: (s.asset_id, s.start_ms, s.end_ms)
    ):
        spans = merged.setdefault(silence.asset_id, [])
        if spans and silence.start_ms <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], silence.end_ms)
        else:
            spans.append([silence.start_ms, silence.end_ms])

    segments: list[_Seg] = []
    cuts: list[tuple[str, str, int, int]] = []  # asset, scène, début, fin
    for scene in scenes:
        scene_cuts: list[tuple[int, int]] = []
        if brief.remove_silences:
            for sil_start, sil_end in merged.get(scene.asset_id, []):
                if sil_end - sil_start < brief.silence_threshold_ms:
                    continue
                cut_start = max(scene.start_ms, sil_start + brief.silence_padding_ms)
                cut_end = min(scene.end_ms, sil_end - brief.silence_padding_ms)
                if cut_end - cut_start >= brief.min_cut_ms:
                    scene_cuts.append((cut_start, cut_end))
        cursor = scene.start_ms
        pieces: list[tuple[int, int]] = []
        for cut_start, cut_end in scene_cuts:
            if cut_start > cursor:
                pieces.append((cursor, cut_start))
            cursor = max(cursor, cut_end)
        if cursor < scene.end_ms:
            pieces.append((cursor, scene.end_ms))
        kept_any = False
        for start, end in pieces:
            if end - start < brief.min_segment_ms:
                warnings.append(
                    f"segment_ignore_trop_court:{scene.scene_id}:{start}-{end}"
                )
                continue
            segments.append(
                _Seg(scene.asset_id, scene.scene_id, start, end, scene.importance_permille)
            )
            kept_any = True
        if kept_any:
            cuts.extend(
                (scene.asset_id, scene.scene_id, start, end)
                for start, end in scene_cuts
            )
        elif scene_cuts:
            warnings.append(f"scene_sans_segment_conserve:{scene.scene_id}")

    total = sum(s.duration_ms for s in segments)
    if total < brief.min_budget_ms:
        raise _fail(
            "budget_unreachable",
            f"Matière conservée {total} ms, budget minimal "
            f"{brief.min_budget_ms} ms (cible {brief.target_duration_ms} "
            f"± {brief.tolerance_ms} ms) : refusé, aucun contenu inventé. "
            "Baissez la cible ou ajoutez des scènes.",
        )
    if total > brief.max_budget_ms:
        excess = total - brief.target_duration_ms
        candidates = sorted(
            segments,
            key=lambda s: (
                s.importance_permille,
                -s.duration_ms,
                -s.start_ms,
                s.asset_id,
                s.scene_id,
            ),
        )
        for seg in candidates:
            if excess <= 0:
                break
            if seg not in segments:
                continue
            current_total = sum(s.duration_ms for s in segments)
            if excess >= seg.duration_ms:
                if len(segments) == 1:
                    continue
                segments.remove(seg)
                excess -= seg.duration_ms
                warnings.append(f"segment_retire_budget:{seg.scene_id}:{seg.start_ms}")
            elif excess < seg.duration_ms - brief.min_segment_ms:
                seg.end_ms -= excess
                excess = 0
                warnings.append(f"segment_raccourci_budget:{seg.scene_id}")
            elif current_total - seg.duration_ms >= brief.min_budget_ms:
                # Raccourcir laisserait un segment trop court : retrait
                # entier, seulement s'il ne passe pas sous le budget.
                if len(segments) == 1:
                    continue
                segments.remove(seg)
                excess = current_total - seg.duration_ms - brief.target_duration_ms
                warnings.append(f"segment_retire_budget:{seg.scene_id}:{seg.start_ms}")
            # sinon : candidat intouchable, on essaie le suivant.
        total = sum(s.duration_ms for s in segments)
        if total > brief.max_budget_ms:
            raise _fail(
                "budget_unreachable",
                f"Impossible de tenir le budget {brief.target_duration_ms} "
                f"± {brief.tolerance_ms} ms sans segment trop court "
                f"(reste {total} ms) : refusé.",
            )
        if total < brief.min_budget_ms:  # défense, ne devrait pas arriver
            raise _fail(
                "budget_unreachable",
                f"Raccourcissement sous le budget minimal ({total} ms) : refusé.",
            )

    segments.sort(key=lambda s: (s.asset_id, s.start_ms, s.end_ms, s.scene_id))
    cursor = 0
    for seg in segments:
        seg.timeline_start_ms = cursor
        cursor += seg.duration_ms
    planned = cursor

    # Coupes seulement pour les scènes encore présentes dans le plan.
    present_scenes = {s.scene_id for s in segments}
    final_cuts = sorted(
        (c for c in cuts if c[1] in present_scenes),
        key=lambda c: (c[0], c[2], c[3], c[1]),
    )

    caption_ops: list[tuple[int, int, str, str, str]] = []
    if brief.add_captions:
        for caption in sorted(
            bundle.captions, key=lambda c: (c.asset_id, c.start_ms, c.caption_id)
        ):
            emitted = False
            overlapped = False
            for seg in segments:
                if seg.asset_id != caption.asset_id:
                    continue
                start = max(caption.start_ms, seg.start_ms)
                end = min(caption.end_ms, seg.end_ms)
                if end <= start:
                    continue
                overlapped = True
                if end - start < brief.min_caption_ms:
                    warnings.append(
                        f"sous_titre_ignore_trop_court:{caption.caption_id}"
                    )
                    continue
                timeline_start = seg.timeline_start_ms + (start - seg.start_ms)
                caption_ops.append(
                    (
                        timeline_start,
                        timeline_start + (end - start),
                        caption.caption_id,
                        caption.asset_id,
                        caption.text,
                    )
                )
                emitted = True
            if not emitted and not overlapped:
                warnings.append(f"sous_titre_hors_plan:{caption.caption_id}")
    caption_ops.sort(key=lambda c: (c[0], c[1], c[2]))
    # Multi-assets : deux sous-titres peuvent viser le même instant de
    # timeline ; le premier (ordre déterministe) gagne, l'autre est
    # écarté avec avertissement plutôt que de faire échouer le plan.
    filtered_captions: list[tuple[int, int, str, str, str]] = []
    last_caption_end = 0
    for entry in caption_ops:
        if entry[0] < last_caption_end:
            warnings.append(f"sous_titre_chevauchement_plan:{entry[2]}")
            continue
        filtered_captions.append(entry)
        last_caption_end = entry[1]
    caption_ops = filtered_captions

    operations: list[Operation] = []
    counter = 0

    def next_id() -> str:
        nonlocal counter
        counter += 1
        return f"op_{counter:04d}"

    for seg in segments:
        operations.append(
            KeepSegment(
                op_id=next_id(),
                asset_id=seg.asset_id,
                scene_id=seg.scene_id,
                source_start_ms=seg.start_ms,
                source_end_ms=seg.end_ms,
                timeline_start_ms=seg.timeline_start_ms,
                importance_permille=seg.importance_permille,
            )
        )
    for asset_id, _scene_id, start, end in final_cuts:
        operations.append(
            RemoveSilence(
                op_id=next_id(),
                asset_id=asset_id,
                source_start_ms=start,
                source_end_ms=end,
            )
        )
    for start, end, caption_id, asset_id, text in caption_ops:
        operations.append(
            AddCaption(
                op_id=next_id(),
                caption_id=caption_id,
                asset_id=asset_id,
                timeline_start_ms=start,
                timeline_end_ms=end,
                text=text,
            )
        )

    return AutoEditPlan(
        input_digest=_bundle_digest(bundle, brief),
        analysed_duration_ms=analysed,
        planned_duration_ms=planned,
        brief=brief,
        assets=tuple(sorted(bundle.assets, key=lambda a: a.asset_id)),
        operations=tuple(operations),
        warnings=tuple(sorted(set(warnings))),
        preview=None,
    )


# ------------------------------------------- approbation + application simulée


@dataclass(frozen=True)
class ApprovalReceipt:
    approval_id: str
    approved_by: str
    approved_at_s: int
    plan_hash: str
    preview_hash: str

    def __post_init__(self) -> None:
        _check_id(self.approval_id, "approval_id")
        _check_id(self.approved_by, "approved_by")
        _check_int(self.approved_at_s, "approved_at_s", 0, 2**53)
        for field, value in (
            ("plan_hash", self.plan_hash),
            ("preview_hash", self.preview_hash),
        ):
            if not isinstance(value, str) or not _SHA256_HEX.match(value):
                raise _fail("invalid_input", f"{field} doit être un sha256 hexadécimal.")

    @property
    def receipt_hash(self) -> str:
        return _canonical_hash(
            "yourcut.auto-edit-plan-sim/receipt/1",
            {
                "approval_id": self.approval_id,
                "approved_by": self.approved_by,
                "approved_at_s": self.approved_at_s,
                "plan_hash": self.plan_hash,
                "preview_hash": self.preview_hash,
            },
        )


@dataclass(frozen=True)
class ApprovedPlan:
    plan: AutoEditPlan
    receipt: ApprovalReceipt

    def __post_init__(self) -> None:
        plan = _revalidate_plan(self.plan)
        if type(self.receipt) is not ApprovalReceipt:
            raise _fail("invalid_input", "Un ApprovalReceipt est exigé.")
        # Re-valide le reçu (forgé sans __init__ possible).
        try:
            ApprovalReceipt(
                approval_id=self.receipt.approval_id,
                approved_by=self.receipt.approved_by,
                approved_at_s=self.receipt.approved_at_s,
                plan_hash=self.receipt.plan_hash,
                preview_hash=self.receipt.preview_hash,
            )
        except AttributeError as exc:
            raise _fail(
                "invalid_input", f"Reçu forgé ou incomplet : {exc}."
            ) from exc
        if plan.preview is None:
            raise _fail(
                "preview_absent",
                "Plan sans aperçu : approbation impossible. "
                "Attachez un aperçu lié au plan exact d'abord.",
            )
        if self.receipt.plan_hash != plan.plan_hash or (
            self.receipt.preview_hash != plan.preview.preview_hash
        ):
            raise _fail(
                "preview_hash_mismatch",
                "Reçu d'approbation lié à un autre plan ou aperçu : refusé.",
            )


@dataclass(frozen=True)
class ApplyResult:
    """Résumé d'application **simulée** : rien n'a été monté ni écrit."""

    plan_id: str
    plan_hash: str
    receipt_hash: str
    planned_duration_ms: int
    operation_counts: tuple[tuple[str, int], ...]
    simulated: bool = True


class AutoEditGate:
    """Gate fail-closed aperçu → approbation → application simulée.

    État en mémoire seulement (registre anti-rejeu perdu au
    redémarrage : limite assumée du prototype). Contrôle-et-
    consommation atomiques sous verrou, concurrence intra-processus.
    """

    def __init__(self, max_registry: int = MAX_GATE_REGISTRY) -> None:
        _check_int(max_registry, "max_registry", 1, MAX_GATE_REGISTRY)
        self._max_registry = max_registry
        self._lock = threading.Lock()
        self._receipts: dict[str, str] = {}  # approval_id -> receipt_hash
        self._approved_previews: set[str] = set()
        self._applied: set[str] = set()

    def approve(
        self,
        plan: AutoEditPlan,
        *,
        approval_id: str,
        approved_by: str,
        seen_preview_hash: Optional[str],
        now_s: int,
    ) -> ApprovedPlan:
        plan = _revalidate_plan(plan)
        _check_int(now_s, "now_s", 0, 2**53)
        if plan.preview is None:
            raise _fail(
                "preview_absent",
                "Plan sans aperçu : approbation refusée. "
                "Un aperçu avant/après lié au plan exact est obligatoire.",
            )
        preview = plan.preview
        if not seen_preview_hash or seen_preview_hash != preview.preview_hash:
            raise _fail(
                "preview_hash_mismatch",
                "Hash d'aperçu vu absent ou divergent : approbation refusée.",
            )
        if now_s < preview.created_at_s:
            raise _fail(
                "preview_not_yet_valid",
                "Aperçu daté dans le futur : approbation refusée.",
            )
        if now_s >= preview.expires_at_s:
            raise _fail(
                "preview_expired",
                "Aperçu expiré : rendez un nouvel aperçu avant d'approuver.",
            )
        receipt = ApprovalReceipt(
            approval_id=approval_id,
            approved_by=approved_by,
            approved_at_s=now_s,
            plan_hash=plan.plan_hash,
            preview_hash=preview.preview_hash,
        )
        with self._lock:
            if approval_id in self._receipts or (
                preview.preview_hash in self._approved_previews
            ):
                raise _fail(
                    "approval_replayed",
                    "Approbation ou aperçu déjà consommé : rejeu refusé.",
                )
            if len(self._receipts) >= self._max_registry:
                raise _fail(
                    "gate_saturated",
                    "Registre anti-rejeu plein : gate fermé, aucune "
                    "éviction qui rouvrirait le rejeu.",
                )
            self._receipts[approval_id] = receipt.receipt_hash
            self._approved_previews.add(preview.preview_hash)
        return ApprovedPlan(plan=plan, receipt=receipt)

    def simulate_apply(self, approved: ApprovedPlan) -> ApplyResult:
        if type(approved) is not ApprovedPlan:
            raise _fail(
                "approval_required",
                "Application refusée : un plan approuvé (aperçu vu + "
                "approbation) est obligatoire, jamais le plan brut.",
            )
        # Re-validation complète (objets forgés sans __init__ inclus).
        try:
            checked = ApprovedPlan(plan=approved.plan, receipt=approved.receipt)
        except AttributeError as exc:
            raise _fail(
                "invalid_input", f"Plan approuvé forgé ou incomplet : {exc}."
            ) from exc
        receipt = checked.receipt
        with self._lock:
            if self._receipts.get(receipt.approval_id) != receipt.receipt_hash:
                raise _fail(
                    "approval_unknown",
                    "Reçu non émis par ce gate : application refusée.",
                )
            if receipt.approval_id in self._applied:
                raise _fail(
                    "approval_replayed",
                    "Approbation déjà appliquée : usage unique, rejeu refusé.",
                )
            self._applied.add(receipt.approval_id)
        counts = tuple(
            (kind, len(checked.plan.operations_of(kind)))
            for kind in sorted(OPERATION_KINDS)
        )
        return ApplyResult(
            plan_id=checked.plan.plan_id,
            plan_hash=checked.plan.plan_hash,
            receipt_hash=receipt.receipt_hash,
            planned_duration_ms=checked.plan.planned_duration_ms,
            operation_counts=counts,
            simulated=True,
        )


# ------------------------------------------------------- forme dict non fiable

_BRIEF_KEYS = frozenset(Brief(target_duration_ms=1).to_dict())
_PLAN_KEYS = frozenset(
    {
        "version",
        "plan_hash",
        "input_digest",
        "analysed_duration_ms",
        "planned_duration_ms",
        "brief",
        "assets",
        "operations",
        "warnings",
        "preview",
    }
)
_OP_KEYS = {
    "keep_segment": frozenset(
        {
            "kind", "op_id", "asset_id", "scene_id", "source_start_ms",
            "source_end_ms", "timeline_start_ms", "importance_permille",
        }
    ),
    "remove_silence": frozenset(
        {"kind", "op_id", "asset_id", "source_start_ms", "source_end_ms"}
    ),
    "add_caption": frozenset(
        {
            "kind", "op_id", "caption_id", "asset_id", "timeline_start_ms",
            "timeline_end_ms", "text",
        }
    ),
    "insert_asset": frozenset(
        {
            "kind", "op_id", "asset_id", "timeline_start_ms",
            "source_start_ms", "duration_ms",
        }
    ),
}
_FORBIDDEN_KEYS = frozenset(
    {"path", "url", "command", "shell", "script", "data", "base64", "file"}
)


def plan_to_dict(plan: AutoEditPlan) -> dict[str, Any]:
    plan = _revalidate_plan(plan)
    payload = plan._content_dict()
    payload["plan_hash"] = plan.plan_hash
    payload["preview"] = plan.preview.to_dict() if plan.preview else None
    return payload


def _exact_keys(data: Mapping[str, Any], expected: frozenset, label: str) -> None:
    keys = set(data)
    forbidden = keys & _FORBIDDEN_KEYS
    if forbidden:
        raise _fail(
            "invalid_input",
            f"{label} : clé interdite {sorted(forbidden)} "
            "(aucun chemin, URL ni commande dans un plan).",
        )
    if keys != expected:
        raise _fail(
            "invalid_input",
            f"{label} : clés exactes exigées ; manquantes "
            f"{sorted(expected - keys)}, en trop {sorted(keys - expected)}.",
        )


def _operation_from_dict(data: Any) -> Operation:
    if not isinstance(data, Mapping):
        raise _fail("invalid_input", "Chaque opération doit être un objet.")
    kind = data.get("kind")
    if kind not in OPERATION_KINDS:
        raise _fail(
            "unknown_operation",
            f"Opération inconnue : {kind!r}. Liste fermée : "
            f"{', '.join(sorted(OPERATION_KINDS))}.",
        )
    _exact_keys(data, _OP_KEYS[kind], f"opération {kind}")
    fields = {k: v for k, v in data.items() if k != "kind"}
    cls = {
        "keep_segment": KeepSegment,
        "remove_silence": RemoveSilence,
        "add_caption": AddCaption,
        "insert_asset": InsertAsset,
    }[kind]
    return cls(**fields)


def plan_from_dict(data: Any) -> AutoEditPlan:
    """Lecture stricte d'un plan non fiable : clés exactes, opérations
    typées seulement, licences et budget re-vérifiés, hash re-dérivé."""
    if not isinstance(data, Mapping):
        raise _fail("invalid_input", "Un plan doit être un objet.")
    _exact_keys(data, _PLAN_KEYS, "plan")
    if data["version"] != VERSION:
        raise _fail("invalid_input", f"Version de plan inconnue : {data['version']!r}.")
    brief_data = data["brief"]
    if not isinstance(brief_data, Mapping):
        raise _fail("invalid_input", "brief doit être un objet.")
    _exact_keys(brief_data, _BRIEF_KEYS, "brief")
    brief = Brief(**dict(brief_data))
    assets_data = data["assets"]
    if not isinstance(assets_data, Sequence) or isinstance(assets_data, (str, bytes)):
        raise _fail("invalid_input", "assets doit être une liste.")
    assets = []
    for entry in assets_data:
        if not isinstance(entry, Mapping):
            raise _fail("invalid_input", "Chaque asset doit être un objet.")
        _exact_keys(entry, frozenset({"asset_id", "duration_ms", "licence"}), "asset")
        assets.append(Asset(**dict(entry)))
    operations_data = data["operations"]
    if not isinstance(operations_data, Sequence) or isinstance(
        operations_data, (str, bytes)
    ):
        raise _fail("invalid_input", "operations doit être une liste.")
    operations = tuple(_operation_from_dict(op) for op in operations_data)
    warnings_data = data["warnings"]
    if not isinstance(warnings_data, Sequence) or isinstance(
        warnings_data, (str, bytes)
    ):
        raise _fail("invalid_input", "warnings doit être une liste.")
    preview = None
    if data["preview"] is not None:
        preview_data = data["preview"]
        if not isinstance(preview_data, Mapping):
            raise _fail("invalid_input", "preview doit être un objet ou null.")
        _exact_keys(
            preview_data,
            frozenset(
                {
                    "preview_id", "plan_hash", "before_ref", "after_ref",
                    "created_at_s", "expires_at_s", "preview_hash",
                }
            ),
            "preview",
        )
        preview = PreviewBinding(
            **{k: v for k, v in preview_data.items() if k != "preview_hash"}
        )
        if preview_data["preview_hash"] != preview.preview_hash:
            raise _fail(
                "preview_hash_mismatch",
                "preview_hash déclaré divergent du hash re-dérivé : refusé.",
            )
    plan = AutoEditPlan(
        input_digest=data["input_digest"],
        analysed_duration_ms=data["analysed_duration_ms"],
        planned_duration_ms=data["planned_duration_ms"],
        brief=brief,
        assets=tuple(assets),
        operations=operations,
        warnings=tuple(warnings_data),
        preview=preview,
    )
    if data["plan_hash"] != plan.plan_hash:
        raise _fail(
            "plan_hash_mismatch",
            "plan_hash déclaré divergent du contenu : plan altéré, refusé.",
        )
    return plan


# ------------------------------------------------------------------ diff FR


def _timecode(ms: int) -> str:
    total_s, millis = divmod(ms, 1000)
    minutes, seconds = divmod(total_s, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"
    return f"{minutes:02d}:{seconds:02d}.{millis:03d}"


def _safe_text(text: str, limit: int = 80) -> str:
    # Espaces normalisés : un sous-titre ne peut pas forger une ligne du diff.
    collapsed = " ".join(text.split())
    if len(collapsed) > limit:
        collapsed = collapsed[: limit - 1].rstrip() + "…"
    return collapsed


def render_diff_fr(plan: AutoEditPlan) -> str:
    """Diff lisible en français, à montrer avant approbation."""
    plan = _revalidate_plan(plan)
    keeps = [op for op in plan.operations if isinstance(op, KeepSegment)]
    cuts = [op for op in plan.operations if isinstance(op, RemoveSilence)]
    captions = [op for op in plan.operations if isinstance(op, AddCaption)]
    inserts = [op for op in plan.operations if isinstance(op, InsertAsset)]
    cut_total = sum(op.duration_ms for op in cuts)
    kept_total = sum(op.duration_ms for op in keeps)
    insert_total = sum(op.duration_ms for op in inserts)
    removed_total = plan.analysed_duration_ms - kept_total
    lines = [
        f"Plan auto-edit IA (simulation) {plan.plan_id}",
        f"Durée analysée : {plan.analysed_duration_ms} ms → "
        f"durée planifiée : {plan.planned_duration_ms} ms",
        f"Budget cible : {plan.brief.target_duration_ms} ms "
        f"± {plan.brief.tolerance_ms} ms "
        f"({plan.brief.min_budget_ms}–{plan.brief.max_budget_ms} ms) : respecté",
        f"Retiré au total : {removed_total} ms, dont silences : {cut_total} ms"
        + (f" ; insertions : {insert_total} ms" if inserts else ""),
        "",
        f"Segments conservés ({len(keeps)}) :",
    ]
    for op in sorted(keeps, key=lambda o: o.timeline_start_ms):
        lines.append(
            f"  + [{op.op_id}] {op.asset_id} / {op.scene_id} "
            f"source {_timecode(op.source_start_ms)}–{_timecode(op.source_end_ms)} "
            f"→ timeline {_timecode(op.timeline_start_ms)} "
            f"({op.duration_ms} ms, importance {op.importance_permille}/1000)"
        )
    for op in sorted(inserts, key=lambda o: o.timeline_start_ms):
        lines.append(
            f"  + [{op.op_id}] insertion {op.asset_id} "
            f"à {_timecode(op.timeline_start_ms)} ({op.duration_ms} ms)"
        )
    lines.append(f"Silences retirés ({len(cuts)}, {cut_total} ms) :")
    for op in sorted(cuts, key=lambda o: (o.asset_id, o.source_start_ms)):
        lines.append(
            f"  - [{op.op_id}] {op.asset_id} "
            f"{_timecode(op.source_start_ms)}–{_timecode(op.source_end_ms)} "
            f"({op.duration_ms} ms)"
        )
    lines.append(f"Sous-titres ajoutés ({len(captions)}) :")
    for op in sorted(captions, key=lambda o: o.timeline_start_ms):
        lines.append(
            f"  + [{op.op_id}] {_timecode(op.timeline_start_ms)}–"
            f"{_timecode(op.timeline_end_ms)} « {_safe_text(op.text)} »"
        )
    if plan.warnings:
        lines.append(f"Avertissements ({len(plan.warnings)}) :")
        lines.extend(f"  ! {warning}" for warning in plan.warnings)
    lines.append("")
    if plan.preview is None:
        lines.append(
            "Aperçu : absent — approbation impossible tant qu'un aperçu "
            "avant/après lié à ce plan exact n'est pas attaché."
        )
    else:
        lines.append(
            f"Aperçu : présent ({plan.preview.preview_id}, "
            f"hash {plan.preview.preview_hash[:16]}…, "
            f"expire à {plan.preview.expires_at_s} s epoch)."
        )
    lines.append(
        "Approbation : requise avant toute application ; "
        "application simulée uniquement dans ce prototype."
    )
    return "\n".join(lines) + "\n"

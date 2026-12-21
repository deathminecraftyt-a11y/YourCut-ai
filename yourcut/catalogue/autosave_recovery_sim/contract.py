"""Contrat autosave / récupération crash projet — types et plans (pur).

Prototype de contrat pour YourCut AI by Quantum : aucune E/S dans ce
module, aucun branchement moteur/UI/MCP (le MCP reste la dernière
étape). La simulation fichier vit dans ``store.py`` et est confinée à
un répertoire temporaire.

Règles fail-closed, sans exception silencieuse :

- snapshots hashés : SHA-256 lié aux métadonnées (projet, génération,
  parent, horodatage logique, raison, taille) **et** au payload — un
  payload transplanté ou une métadonnée retouchée casse le hash ;
- génération monotone : strictement croissante, jamais réutilisée,
  même après crash, écriture partielle ou snapshot corrompu (la
  génération brûlée reste brûlée) ;
- récupération sans écrasement : jamais de retour arrière silencieux
  (candidat plus vieux que la dernière sauvegarde = obsolète, refus),
  jamais d'écrasement du projet courant ni d'une copie existante,
  confirmation explicite obligatoire ;
- bornes de rétention : nombre, octets et âge bornés et validés,
  aucun clamp silencieux ; le candidat de récupération (plus récente
  génération valide), la plus récente génération tout court et une
  génération épinglée ne sont jamais élagués — si les bornes sont
  alors impossibles, le plan le rapporte (``over_budget``) au lieu de
  détruire le candidat.
"""

from __future__ import annotations

import hashlib
import re
import struct
from dataclasses import dataclass
from typing import Any, Optional, Sequence

__all__ = [
    "HASH_RE",
    "MAX_AGE_S",
    "MAX_GENERATION",
    "MAX_INTERVAL_S",
    "MAX_MIN_KEEP",
    "MAX_PAYLOAD_BYTES",
    "MAX_SNAPSHOTS",
    "MAX_TOTAL_BYTES",
    "MIN_AGE_S",
    "MIN_INTERVAL_S",
    "MIN_TOTAL_BYTES",
    "PROJECT_ID_RE",
    "REASONS",
    "TARGET_NAME_RE",
    "AutosavePolicy",
    "AutosaveRecoveryError",
    "AutosaveDecision",
    "CandidateAssessment",
    "RecoveryPlan",
    "RetentionPlan",
    "RetentionPolicy",
    "SnapshotRecord",
    "compute_snapshot_hash",
    "plan_recovery",
    "plan_retention",
    "should_autosave",
    "validate_hash",
    "validate_project_id",
    "validate_target_name",
]

# Bornes du prototype pur : l'appelant réel découpera/compressera les
# projets plus gros hors prototype (voir doc, non vérifié).
MAX_PAYLOAD_BYTES = 8 * 1024 * 1024
# 12 chiffres : le nom de fichier snap-<génération:012d>.json doit
# rester relisible au scan, sinon la monotone se briserait en silence.
MAX_GENERATION = 999_999_999_999
MIN_INTERVAL_S = 5
MAX_INTERVAL_S = 3600
MAX_SNAPSHOTS = 100
MAX_MIN_KEEP = 10
MIN_TOTAL_BYTES = 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024
MIN_AGE_S = 60
MAX_AGE_S = 30 * 24 * 3600

PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
TARGET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
REASONS = frozenset({"autosave", "manuel", "avant_operation_risquee"})

_DOMAIN = b"yourcut.autosave.snapshot.v1\x00"


class AutosaveRecoveryError(Exception):
    """Erreur typée du contrat (code stable, message FR)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _err(code: str, message: str) -> AutosaveRecoveryError:
    return AutosaveRecoveryError(code, message)


def _check_int(name: str, value: Any, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _err("type_invalide", f"{name} doit être un entier")
    if not lo <= value <= hi:
        raise _err("hors_bornes", f"{name}={value} hors [{lo}, {hi}]")
    return value


def validate_project_id(value: Any) -> str:
    if not isinstance(value, str) or not PROJECT_ID_RE.match(value) or ".." in value:
        raise _err("project_id_invalide", "project_id invalide (jamais un chemin)")
    return value


def validate_target_name(value: Any) -> str:
    if not isinstance(value, str) or not TARGET_NAME_RE.match(value) or ".." in value:
        raise _err("cible_invalide", "nom de copie récupérée invalide (jamais un chemin)")
    return value


def validate_hash(value: Any) -> str:
    if not isinstance(value, str) or not HASH_RE.match(value):
        raise _err("hash_invalide", "hash SHA-256 hexadécimal minuscule requis")
    return value


def _validate_reason(value: Any) -> str:
    if value not in REASONS:
        raise _err("raison_invalide", f"raison inconnue : {value!r}")
    return value  # type: ignore[return-value]


def validate_payload(payload: Any) -> bytes:
    if isinstance(payload, (bytearray, memoryview)):
        payload = bytes(payload)
    if not isinstance(payload, bytes):
        raise _err("type_invalide", "payload doit être des octets (bytes)")
    if not 1 <= len(payload) <= MAX_PAYLOAD_BYTES:
        raise _err(
            "hors_bornes",
            f"payload de {len(payload)} octets hors [1, {MAX_PAYLOAD_BYTES}]",
        )
    return payload


def compute_snapshot_hash(
    project_id: str,
    generation: int,
    parent_generation: int,
    created_at_s: int,
    reason: str,
    payload: bytes,
) -> str:
    """SHA-256 canonique liant métadonnées et payload."""
    validate_project_id(project_id)
    _check_int("generation", generation, 1, MAX_GENERATION)
    _check_int("parent_generation", parent_generation, 0, MAX_GENERATION)
    if parent_generation >= generation:
        raise _err("generation_invalide", "parent_generation doit être < generation")
    _check_int("created_at_s", created_at_s, 0, MAX_GENERATION)
    _validate_reason(reason)
    payload = validate_payload(payload)
    h = hashlib.sha256()
    h.update(_DOMAIN)
    pid = project_id.encode("utf-8")
    h.update(struct.pack(">I", len(pid)))
    h.update(pid)
    h.update(struct.pack(">QQQ", generation, parent_generation, created_at_s))
    rsn = reason.encode("utf-8")
    h.update(struct.pack(">I", len(rsn)))
    h.update(rsn)
    h.update(struct.pack(">Q", len(payload)))
    h.update(payload)
    return h.hexdigest()


@dataclass(frozen=True)
class SnapshotRecord:
    project_id: str
    generation: int
    parent_generation: int
    created_at_s: int
    reason: str
    payload_sha256: str
    payload_size: int

    def __post_init__(self) -> None:
        validate_project_id(self.project_id)
        _check_int("generation", self.generation, 1, MAX_GENERATION)
        _check_int("parent_generation", self.parent_generation, 0, MAX_GENERATION)
        if self.parent_generation >= self.generation:
            raise _err("generation_invalide", "parent_generation doit être < generation")
        _check_int("created_at_s", self.created_at_s, 0, MAX_GENERATION)
        _validate_reason(self.reason)
        validate_hash(self.payload_sha256)
        _check_int("payload_size", self.payload_size, 1, MAX_PAYLOAD_BYTES)

    def verify_payload(self, payload: bytes) -> bool:
        payload = validate_payload(payload)
        if len(payload) != self.payload_size:
            return False
        expected = compute_snapshot_hash(
            self.project_id,
            self.generation,
            self.parent_generation,
            self.created_at_s,
            self.reason,
            payload,
        )
        return expected == self.payload_sha256


@dataclass(frozen=True)
class RetentionPolicy:
    """Bornes de rétention ; aucun clamp, toute valeur hors bornes refuse."""

    max_snapshots: int = 20
    max_total_bytes: int = 64 * 1024 * 1024
    max_age_s: Optional[int] = 7 * 24 * 3600
    min_keep: int = 3

    def __post_init__(self) -> None:
        _check_int("max_snapshots", self.max_snapshots, 1, MAX_SNAPSHOTS)
        _check_int("max_total_bytes", self.max_total_bytes, MIN_TOTAL_BYTES, MAX_TOTAL_BYTES)
        if self.max_age_s is not None:
            _check_int("max_age_s", self.max_age_s, MIN_AGE_S, MAX_AGE_S)
        _check_int("min_keep", self.min_keep, 1, MAX_MIN_KEEP)
        if self.min_keep > self.max_snapshots:
            raise _err("hors_bornes", "min_keep doit être <= max_snapshots")

    @classmethod
    def from_dict(cls, data: Any) -> "RetentionPolicy":
        if not isinstance(data, dict):
            raise _err("type_invalide", "politique de rétention : objet attendu")
        allowed = {"max_snapshots", "max_total_bytes", "max_age_s", "min_keep"}
        extra = set(data) - allowed
        if extra:
            raise _err("champ_inconnu", f"champs inconnus : {sorted(extra)}")
        return cls(**data)


@dataclass(frozen=True)
class AutosavePolicy:
    interval_s: int = 120
    retention: RetentionPolicy = RetentionPolicy()

    def __post_init__(self) -> None:
        _check_int("interval_s", self.interval_s, MIN_INTERVAL_S, MAX_INTERVAL_S)
        if not isinstance(self.retention, RetentionPolicy):
            raise _err("type_invalide", "retention doit être une RetentionPolicy")

    @classmethod
    def from_dict(cls, data: Any) -> "AutosavePolicy":
        if not isinstance(data, dict):
            raise _err("type_invalide", "politique autosave : objet attendu")
        extra = set(data) - {"interval_s", "retention"}
        if extra:
            raise _err("champ_inconnu", f"champs inconnus : {sorted(extra)}")
        kwargs: dict[str, Any] = {}
        if "interval_s" in data:
            kwargs["interval_s"] = data["interval_s"]
        if "retention" in data:
            kwargs["retention"] = RetentionPolicy.from_dict(data["retention"])
        return cls(**kwargs)


@dataclass(frozen=True)
class AutosaveDecision:
    due: bool
    reason: str  # propre | deja_capture | intervalle_non_ecoule | intervalle_ecoule | premier_autosave


def should_autosave(
    policy: AutosavePolicy,
    now_s: int,
    last_autosave_at_s: Optional[int],
    dirty_since_s: Optional[int],
) -> AutosaveDecision:
    """Décision pure de déclenchement ; horloge logique fournie par l'appelant."""
    if not isinstance(policy, AutosavePolicy):
        raise _err("type_invalide", "policy doit être une AutosavePolicy")
    _check_int("now_s", now_s, 0, MAX_GENERATION)
    for name, value in (
        ("last_autosave_at_s", last_autosave_at_s),
        ("dirty_since_s", dirty_since_s),
    ):
        if value is not None:
            _check_int(name, value, 0, MAX_GENERATION)
            if value > now_s:
                raise _err("horloge_non_monotone", f"{name} est dans le futur")
    if dirty_since_s is None:
        return AutosaveDecision(False, "propre")
    if last_autosave_at_s is None:
        return AutosaveDecision(True, "premier_autosave")
    if dirty_since_s <= last_autosave_at_s:
        # Modification déjà capturée par le dernier autosave : ne pas
        # redéclencher sous prétexte que l'intervalle est écoulé.
        return AutosaveDecision(False, "deja_capture")
    if now_s - last_autosave_at_s >= policy.interval_s:
        return AutosaveDecision(True, "intervalle_ecoule")
    return AutosaveDecision(False, "intervalle_non_ecoule")


@dataclass(frozen=True)
class CandidateAssessment:
    """Un snapshot vu au scan : valide (record) ou corrompu (code d'erreur).

    La génération vient du nom de fichier : elle reste connue — et donc
    brûlée — même si le contenu est illisible.
    """

    generation: int
    record: Optional[SnapshotRecord] = None
    error_code: Optional[str] = None

    def __post_init__(self) -> None:
        _check_int("generation", self.generation, 1, MAX_GENERATION)
        if (self.record is None) == (self.error_code is None):
            raise _err("candidat_invalide", "exactement un de record/error_code requis")
        if self.record is not None and self.record.generation != self.generation:
            raise _err("candidat_invalide", "génération record != génération candidat")

    @property
    def valid(self) -> bool:
        return self.record is not None


@dataclass(frozen=True)
class RecoveryPlan:
    status: str  # recuperable | a_jour | obsolete | conflit_generation | aucun_candidat_valide
    chosen_generation: Optional[int]
    chosen_hash: Optional[str]
    skipped_corrupt_generations: tuple[int, ...]
    gap_count: int
    requires_confirmation: bool
    overwrite_allowed: bool = False


def plan_recovery(
    candidates: Sequence[CandidateAssessment],
    last_saved_generation: int,
    last_saved_hash: Optional[str] = None,
) -> RecoveryPlan:
    """Choisit le candidat de récupération, sans jamais revenir en arrière.

    ``last_saved_generation`` = génération de la dernière sauvegarde
    explicite connue de l'appelant (0 si aucune). Un candidat valide
    plus récent est récupérable (confirmation requise) ; à génération
    égale et hash différent, c'est un conflit (fork/corruption), pas
    une récupération ; plus vieux, c'est obsolète.
    """
    _check_int("last_saved_generation", last_saved_generation, 0, MAX_GENERATION)
    if last_saved_hash is not None:
        validate_hash(last_saved_hash)
    seen: set[int] = set()
    for cand in candidates:
        if not isinstance(cand, CandidateAssessment):
            raise _err("type_invalide", "candidats CandidateAssessment requis")
        if cand.generation in seen:
            raise _err("doublon_generation", f"génération {cand.generation} en double")
        seen.add(cand.generation)
    corrupt = tuple(sorted(c.generation for c in candidates if not c.valid))
    valid = sorted(
        (c.record for c in candidates if c.record is not None),
        key=lambda r: r.generation,
    )
    if not valid:
        return RecoveryPlan("aucun_candidat_valide", None, None, corrupt, 0, False)
    newest = valid[-1]
    skipped_newer = tuple(g for g in corrupt if g > newest.generation)
    if last_saved_hash is not None and newest.payload_sha256 == last_saved_hash:
        return RecoveryPlan("a_jour", None, None, skipped_newer, 0, False)
    if newest.generation == last_saved_generation:
        return RecoveryPlan("conflit_generation", None, None, skipped_newer, 0, False)
    if newest.generation < last_saved_generation:
        return RecoveryPlan("obsolete", None, None, skipped_newer, 0, False)
    gap = newest.generation - last_saved_generation - 1
    return RecoveryPlan(
        "recuperable",
        newest.generation,
        newest.payload_sha256,
        skipped_newer,
        gap,
        True,
    )


@dataclass(frozen=True)
class RetentionPlan:
    keep_generations: tuple[int, ...]  # décroissant (plus récent d'abord)
    delete_generations: tuple[tuple[int, str], ...]  # (génération, raison)
    kept_bytes: int
    over_budget: bool


def plan_retention(
    records: Sequence[SnapshotRecord],
    policy: RetentionPolicy,
    now_s: int,
    pinned_generation: Optional[int] = None,
) -> RetentionPlan:
    """Plan d'élagage pur, déterministe, du plus récent au plus vieux.

    Protégés (jamais élagués) : la plus récente génération valide
    (candidat de récupération), ``pinned_generation`` (typiquement la
    dernière sauvegarde explicite) et les ``min_keep`` plus récents.
    Les autres sont élagués par âge, puis nombre, puis octets. Si les
    protégés dépassent à eux seuls les bornes, ``over_budget`` le dit
    au lieu de détruire un protégé.
    """
    if not isinstance(policy, RetentionPolicy):
        raise _err("type_invalide", "policy doit être une RetentionPolicy")
    _check_int("now_s", now_s, 0, MAX_GENERATION)
    if pinned_generation is not None:
        _check_int("pinned_generation", pinned_generation, 1, MAX_GENERATION)
    seen: set[int] = set()
    for rec in records:
        if not isinstance(rec, SnapshotRecord):
            raise _err("type_invalide", "records SnapshotRecord requis")
        if rec.generation in seen:
            raise _err("doublon_generation", f"génération {rec.generation} en double")
        seen.add(rec.generation)
        if rec.created_at_s > now_s:
            raise _err("horloge_non_monotone", "snapshot dans le futur")
    ordered = sorted(records, key=lambda r: r.generation, reverse=True)
    protected: set[int] = set()
    if ordered:
        protected.add(ordered[0].generation)
    if pinned_generation is not None and pinned_generation in seen:
        protected.add(pinned_generation)
    keep: list[int] = []
    delete: list[tuple[int, str]] = []
    kept_bytes = 0
    for index, rec in enumerate(ordered):
        if rec.generation in protected or index < policy.min_keep:
            keep.append(rec.generation)
            kept_bytes += rec.payload_size
            continue
        if policy.max_age_s is not None and now_s - rec.created_at_s > policy.max_age_s:
            delete.append((rec.generation, "age"))
        elif len(keep) >= policy.max_snapshots:
            delete.append((rec.generation, "nombre"))
        elif kept_bytes + rec.payload_size > policy.max_total_bytes:
            delete.append((rec.generation, "octets"))
        else:
            keep.append(rec.generation)
            kept_bytes += rec.payload_size
    over = len(keep) > policy.max_snapshots or kept_bytes > policy.max_total_bytes
    return RetentionPlan(tuple(keep), tuple(delete), kept_bytes, over)

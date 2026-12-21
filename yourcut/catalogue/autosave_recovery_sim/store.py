"""Simulation fichier autosave/récupération — répertoire temporaire seul.

Prototype non branché : le magasin refuse toute racine hors du
répertoire temporaire du système (``tempfile.gettempdir()``), refuse
les liens symboliques sur ses répertoires, n'écrase jamais un snapshot
ni une copie récupérée, et ne touche jamais au « projet courant »
(qui n'existe pas ici : la récupération produit une copie distincte
sous ``recovered/``).

Écriture d'un snapshot : fichier partiel ``.part-<génération>.tmp``
créé en ``O_EXCL``, ``fsync``, puis renommage vers
``snap-<génération:012d>.json`` seulement si la destination n'existe
pas, puis ``fsync`` du répertoire (POSIX). Un crash simulé laisse le
partiel en place : il est ignoré au scan, rapporté, et sa génération
reste brûlée (jamais réutilisée à la réouverture).

Verrou d'écrivain unique : ``flock`` non bloquant sur ``.lock``
(POSIX). ``simulate_crash()`` ferme le descripteur sans nettoyage,
comme la mort d'un processus libère un flock. Portabilité Windows et
durabilité face à une coupure d'alimentation : non vérifiées (doc).
"""

from __future__ import annotations

import base64
import binascii
import fcntl
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from .contract import (
    MAX_GENERATION,
    MAX_PAYLOAD_BYTES,
    AutosavePolicy,
    AutosaveRecoveryError,
    CandidateAssessment,
    RecoveryPlan,
    RetentionPlan,
    SnapshotRecord,
    compute_snapshot_hash,
    plan_recovery,
    plan_retention,
    validate_hash,
    validate_payload,
    validate_project_id,
    validate_target_name,
)

__all__ = [
    "AutosaveStore",
    "RecoveredCopy",
    "ScanReport",
    "assert_tmp_root",
]

_SCHEMA = "yourcut.autosave.snapshot.v1"
_SNAP_RE = re.compile(r"^snap-(\d{12})\.json$")
_PART_RE = re.compile(r"^\.part-(\d{12})\.tmp$")
_ENVELOPE_FIELDS = {
    "schema",
    "project_id",
    "generation",
    "parent_generation",
    "created_at_s",
    "reason",
    "payload_sha256",
    "payload_size",
    "payload_b64",
}
_MAX_ENVELOPE_BYTES = ((MAX_PAYLOAD_BYTES + 2) // 3) * 4 + 8192


def _err(code: str, message: str) -> AutosaveRecoveryError:
    return AutosaveRecoveryError(code, message)


def assert_tmp_root(root: Any) -> Path:
    """La simulation n'écrit que sous le répertoire temporaire système."""
    if not isinstance(root, (str, os.PathLike)):
        raise _err("type_invalide", "racine : chemin attendu")
    path = Path(root)
    if not path.is_absolute():
        raise _err("hors_tmp_refuse", "racine relative refusée (tmp absolu requis)")
    if path.is_symlink():
        raise _err("lien_symbolique_refuse", "racine en lien symbolique refusée")
    tmp = Path(tempfile.gettempdir()).resolve()
    resolved = path.resolve()
    if resolved == tmp or tmp not in resolved.parents:
        raise _err("hors_tmp_refuse", "simulation confinée au répertoire temporaire")
    return resolved


@dataclass(frozen=True)
class ScanReport:
    candidates: tuple[CandidateAssessment, ...]
    partial_generations: tuple[int, ...]  # écritures interrompues (crash)
    unknown_files: tuple[str, ...]
    max_generation_seen: int  # 0 si aucun ; borne basse de la monotone


@dataclass(frozen=True)
class RecoveredCopy:
    target_name: str
    generation: int
    payload_sha256: str
    payload_size: int


def _write_all(fd: int, data: bytes) -> None:
    """os.write peut écrire partiellement : boucler jusqu'au bout."""
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("écriture bloquée")
        view = view[written:]


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _parse_envelope(raw: bytes, project_id: str, filename_generation: int) -> SnapshotRecord:
    if len(raw) > _MAX_ENVELOPE_BYTES:
        raise _err("enveloppe_trop_grosse", "enveloppe snapshot trop grosse")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise _err("enveloppe_illisible", "enveloppe JSON illisible") from None
    if not isinstance(data, dict) or set(data) != _ENVELOPE_FIELDS:
        raise _err("enveloppe_champs_invalides", "champs d'enveloppe non exacts")
    if data["schema"] != _SCHEMA:
        raise _err("schema_inconnu", "schéma de snapshot inconnu")
    if data["project_id"] != project_id:
        raise _err("projet_different", "snapshot d'un autre projet")
    record = SnapshotRecord(
        project_id=data["project_id"],
        generation=data["generation"],
        parent_generation=data["parent_generation"],
        created_at_s=data["created_at_s"],
        reason=data["reason"],
        payload_sha256=data["payload_sha256"],
        payload_size=data["payload_size"],
    )
    if record.generation != filename_generation:
        raise _err("generation_nom_fichier", "génération != nom de fichier")
    payload = _decode_payload(data["payload_b64"])
    if not record.verify_payload(payload):
        raise _err("hash_mismatch", "hash snapshot != contenu")
    return record


def _decode_payload(value: Any) -> bytes:
    if not isinstance(value, str):
        raise _err("type_invalide", "payload_b64 doit être une chaîne")
    try:
        payload = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error):
        raise _err("payload_b64_invalide", "payload_b64 invalide") from None
    return validate_payload(payload)


def _scan_dir(snapshots_dir: Path, project_id: str) -> ScanReport:
    candidates: list[CandidateAssessment] = []
    partials: list[int] = []
    unknown: list[str] = []
    max_seen = 0
    if snapshots_dir.is_dir():
        for entry in sorted(snapshots_dir.iterdir(), key=lambda p: p.name):
            snap = _SNAP_RE.match(entry.name)
            part = _PART_RE.match(entry.name)
            if snap:
                generation = int(snap.group(1))
                max_seen = max(max_seen, generation)
                if entry.is_symlink() or not entry.is_file():
                    candidates.append(
                        CandidateAssessment(generation, error_code="lien_symbolique_refuse")
                    )
                    continue
                try:
                    if entry.stat().st_size > _MAX_ENVELOPE_BYTES:
                        raise _err("enveloppe_trop_grosse", "enveloppe trop grosse")
                    record = _parse_envelope(entry.read_bytes(), project_id, generation)
                    candidates.append(CandidateAssessment(generation, record=record))
                except AutosaveRecoveryError as exc:
                    candidates.append(
                        CandidateAssessment(generation, error_code=exc.code)
                    )
                except OSError:
                    candidates.append(
                        CandidateAssessment(generation, error_code="lecture_impossible")
                    )
            elif part:
                generation = int(part.group(1))
                max_seen = max(max_seen, generation)
                partials.append(generation)
            else:
                unknown.append(entry.name)
    candidates.sort(key=lambda c: c.generation)
    return ScanReport(
        tuple(candidates), tuple(sorted(partials)), tuple(sorted(unknown)), max_seen
    )


class AutosaveStore:
    """Magasin de snapshots simulé, écrivain unique, confiné à tmp."""

    def __init__(
        self,
        root: Any,
        project_id: str,
        policy: Optional[AutosavePolicy] = None,
    ) -> None:
        self._root = assert_tmp_root(root)
        self._project_id = validate_project_id(project_id)
        self._policy = policy if policy is not None else AutosavePolicy()
        if not isinstance(self._policy, AutosavePolicy):
            raise _err("type_invalide", "policy doit être une AutosavePolicy")
        self._project_dir = self._root / self._project_id
        self._snapshots_dir = self._project_dir / "snapshots"
        self._recovered_dir = self._project_dir / "recovered"
        for directory in (self._project_dir, self._snapshots_dir, self._recovered_dir):
            if directory.is_symlink():
                raise _err("lien_symbolique_refuse", f"lien symbolique refusé : {directory.name}")
            directory.mkdir(parents=True, exist_ok=True)
        self._lock_fd: Optional[int] = os.open(
            self._project_dir / ".lock", os.O_CREAT | os.O_RDWR, 0o600
        )
        try:
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self._lock_fd)
            self._lock_fd = None
            raise _err("verrou_occupe", "un autre écrivain tient le magasin") from None
        self._closed = False
        scan = self.scan()
        # Monotone après crash : repartir strictement au-dessus de tout
        # ce qui a été vu, y compris corrompu et partiel (brûlés).
        self._next_generation = scan.max_generation_seen + 1
        valid = [c.record for c in scan.candidates if c.record is not None]
        self._last_created_s: Optional[int] = (
            max(r.created_at_s for r in valid) if valid else None
        )
        self._last_issued_generation = scan.max_generation_seen

    # -- cycle de vie -------------------------------------------------
    def _require_open(self) -> None:
        if self._closed:
            raise _err("magasin_ferme", "magasin fermé ou crashé")

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            if self._lock_fd is not None:
                os.close(self._lock_fd)
                self._lock_fd = None

    def simulate_crash(self) -> None:
        """Mort du processus simulée : verrou libéré, aucun nettoyage."""
        self.close()

    def __enter__(self) -> "AutosaveStore":
        self._require_open()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @property
    def next_generation(self) -> int:
        return self._next_generation

    # -- scan / lecture ----------------------------------------------
    def scan(self) -> ScanReport:
        return _scan_dir(self._snapshots_dir, self._project_id)

    @classmethod
    def scan_root(cls, root: Any, project_id: str) -> ScanReport:
        """Diagnostic lecture seule après crash, sans prendre le verrou."""
        resolved = assert_tmp_root(root)
        pid = validate_project_id(project_id)
        return _scan_dir(resolved / pid / "snapshots", pid)

    def load_payload(self, generation: int) -> bytes:
        self._require_open()
        if isinstance(generation, bool) or not isinstance(generation, int):
            raise _err("type_invalide", "generation doit être un entier")
        if not 1 <= generation <= MAX_GENERATION:
            raise _err("hors_bornes", "generation hors bornes")
        path = self._snapshots_dir / f"snap-{generation:012d}.json"
        if path.is_symlink() or not path.is_file():
            raise _err("snapshot_introuvable", f"snapshot {generation} introuvable")
        if path.stat().st_size > _MAX_ENVELOPE_BYTES:
            raise _err("enveloppe_trop_grosse", "enveloppe trop grosse")
        raw = path.read_bytes()
        record = _parse_envelope(raw, self._project_id, generation)
        payload = _decode_payload(json.loads(raw.decode("utf-8"))["payload_b64"])
        if not record.verify_payload(payload):  # revérifié, jamais cru sur parole
            raise _err("hash_mismatch", "hash snapshot != contenu")
        return payload

    # -- écriture -----------------------------------------------------
    def snapshot(self, payload: Any, now_s: int, reason: str = "autosave") -> SnapshotRecord:
        self._require_open()
        payload = validate_payload(payload)
        if isinstance(now_s, bool) or not isinstance(now_s, int) or now_s < 0:
            raise _err("type_invalide", "now_s entier >= 0 requis")
        if self._last_created_s is not None and now_s < self._last_created_s:
            raise _err("horloge_non_monotone", "horloge logique en recul")
        generation = self._next_generation
        if generation > MAX_GENERATION:
            raise _err("generation_epuisee", "espace de générations épuisé")
        parent = self._last_issued_generation
        digest = compute_snapshot_hash(
            self._project_id, generation, parent, now_s, reason, payload
        )
        record = SnapshotRecord(
            project_id=self._project_id,
            generation=generation,
            parent_generation=parent,
            created_at_s=now_s,
            reason=reason,
            payload_sha256=digest,
            payload_size=len(payload),
        )
        envelope = json.dumps(
            {
                "schema": _SCHEMA,
                "project_id": self._project_id,
                "generation": generation,
                "parent_generation": parent,
                "created_at_s": now_s,
                "reason": reason,
                "payload_sha256": digest,
                "payload_size": len(payload),
                "payload_b64": base64.b64encode(payload).decode("ascii"),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        final = self._snapshots_dir / f"snap-{generation:012d}.json"
        part = self._snapshots_dir / f".part-{generation:012d}.tmp"
        # Dès la tentative d'écriture, la génération est brûlée : un
        # échec ne la rend jamais réutilisable.
        self._next_generation = generation + 1
        self._last_issued_generation = generation
        if final.exists() or final.is_symlink():
            raise _err("ecrasement_refuse", "snapshot déjà présent, jamais écrasé")
        fd = os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            _write_all(fd, envelope)
            os.fsync(fd)
        finally:
            os.close(fd)
        if final.exists() or final.is_symlink():
            raise _err("ecrasement_refuse", "snapshot apparu entre-temps, jamais écrasé")
        os.replace(part, final)
        _fsync_dir(self._snapshots_dir)
        self._last_created_s = now_s
        return record

    def simulate_partial_write(self, payload: Any, now_s: int) -> int:
        """Écrit un partiel tronqué puis « crashe » : génération brûlée."""
        self._require_open()
        payload = validate_payload(payload)
        generation = self._next_generation
        part = self._snapshots_dir / f".part-{generation:012d}.tmp"
        fd = os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            _write_all(fd, payload[: max(1, len(payload) // 2)])
            os.fsync(fd)
        finally:
            os.close(fd)
        self._next_generation = generation + 1
        self._last_issued_generation = generation
        self.simulate_crash()
        return generation

    # -- récupération -------------------------------------------------
    def recovery_plan(
        self, last_saved_generation: int, last_saved_hash: Optional[str] = None
    ) -> RecoveryPlan:
        return plan_recovery(self.scan().candidates, last_saved_generation, last_saved_hash)

    def recover(
        self,
        last_saved_generation: int,
        target_name: str,
        confirmed: bool,
        last_saved_hash: Optional[str] = None,
    ) -> RecoveredCopy:
        """Copie le candidat récupérable sous ``recovered/<target_name>``.

        Sans écrasement : confirmation explicite requise, cible
        existante refusée (création par ``os.link``, atomique), les
        snapshots et le projet courant ne sont jamais touchés.
        """
        self._require_open()
        if confirmed is not True:
            raise _err("confirmation_requise", "récupération non confirmée")
        target_name = validate_target_name(target_name)
        plan = self.recovery_plan(last_saved_generation, last_saved_hash)
        if plan.status != "recuperable" or plan.chosen_generation is None:
            raise _err(f"recuperation_{plan.status}", f"récupération impossible : {plan.status}")
        record = self._record_of(plan.chosen_generation)
        payload = self.load_payload(plan.chosen_generation)
        if plan.chosen_hash != record.payload_sha256 or not record.verify_payload(payload):
            raise _err("hash_mismatch", "candidat modifié entre plan et copie")
        target = self._recovered_dir / target_name
        if target.exists() or target.is_symlink():
            raise _err("ecrasement_refuse", "copie récupérée déjà présente, jamais écrasée")
        # Staging unique : un reste de crash ne bloque pas la reprise.
        fd, staging_name = tempfile.mkstemp(
            dir=self._recovered_dir, prefix=".staging-", suffix=".tmp"
        )
        staging = Path(staging_name)
        try:
            _write_all(fd, payload)
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(staging, target)  # échoue si la cible existe : aucun écrasement
        except FileExistsError:
            raise _err("ecrasement_refuse", "cible apparue entre-temps") from None
        finally:
            staging.unlink(missing_ok=True)
        _fsync_dir(self._recovered_dir)
        reread = target.read_bytes()
        if reread != payload:
            raise _err("copie_corrompue", "copie récupérée != payload vérifié")
        return RecoveredCopy(target_name, plan.chosen_generation, plan.chosen_hash, len(payload))

    def _record_of(self, generation: int) -> SnapshotRecord:
        for cand in self.scan().candidates:
            if cand.generation == generation and cand.record is not None:
                return cand.record
        raise _err("snapshot_introuvable", f"snapshot {generation} introuvable")




    # -- rétention ----------------------------------------------------
    def retention_plan(
        self, now_s: int, pinned_generation: Optional[int] = None
    ) -> RetentionPlan:
        records = [c.record for c in self.scan().candidates if c.record is not None]
        return plan_retention(records, self._policy.retention, now_s, pinned_generation)

    def apply_retention(
        self, now_s: int, pinned_generation: Optional[int] = None
    ) -> RetentionPlan:
        """Élague selon le plan ; les corrompus ne sont jamais supprimés
        automatiquement (diagnostic), seuls les valides du plan partent."""
        self._require_open()
        plan = self.retention_plan(now_s, pinned_generation)
        for generation, _reason in plan.delete_generations:
            path = self._snapshots_dir / f"snap-{generation:012d}.json"
            if path.is_symlink():
                raise _err("lien_symbolique_refuse", "élagage d'un lien symbolique refusé")
            path.unlink()
        if plan.delete_generations:
            _fsync_dir(self._snapshots_dir)
        return plan

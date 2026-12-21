"""Prototype pur « contrat export batch multi-formats IA » — simulation.

Contrat jugé avant tout encodage : un lot de routes d'export (plusieurs
formats/ratio d'un même projet ou de plusieurs) entre dans une file
**bornée**, de façon **atomique** (tout ou rien) et **idempotente**
(clé + empreinte du contenu), ordonnée par **priorité** avec vieillissement
anti-famine. Chaque route est jugée par le validateur existant
``export_route_sim.validate_route`` : route invalide ou build
``--enable-nonfree`` = refus du lot entier, aucun job créé.

Aucune E/S, aucun processus, aucune commande construite, aucun encodage :
``claim_next``/``complete`` modélisent le cycle de vie qu'un moteur réel
devrait honorer, ils ne rendent rien. État en mémoire, mono-thread
(prototype) : ni persistance, ni reprise après redémarrage, ni verrou.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from yourcut.catalogue.export_route_sim import validate_route

PRIORITIES = ("low", "normal", "high", "urgent")  # croissant
_RANK = {name: i for i, name in enumerate(PRIORITIES)}

MAX_CAPACITY = 256
MAX_ITEMS_PER_BATCH = 32
# Budget d'estimation (borne haute) des jobs actifs : politique de
# simulation, pas une décision produit. Évite 32 masters ProRes en file.
DEFAULT_ESTIMATE_BUDGET_BYTES = 500_000_000_000
DEFAULT_AGING_CLAIMS = 8  # +1 niveau de priorité effective / 8 claims subis

_ITEM_KEYS = frozenset({
    "idempotency_key", "project_id", "sequence_id", "output_label",
    "priority", "route",
})
# Chemins/commandes libres : refusés comme toute clé inconnue, nommés ici.
_FORBIDDEN_KEYS = frozenset({
    "path", "output_path", "command", "ffmpeg_args", "filter",
    "filter_complex",
})
_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,63}$")       # 8..64
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")             # 1..64

QUEUED, CLAIMED, DONE, FAILED, CANCELLED = (
    "queued", "claimed", "done", "failed", "cancelled")
_TERMINAL = frozenset({DONE, FAILED, CANCELLED})


@dataclass(frozen=True)
class Receipt:
    idempotency_key: str
    job_id: str
    status: str
    duplicate: bool  # True : rejeu idempotent, aucun nouveau job


@dataclass(frozen=True)
class BatchResult:
    ok: bool
    reasons: tuple          # codes stables, vide si ok
    receipts: tuple         # un par item soumis, vide si refus


@dataclass(frozen=True)
class JobView:
    job_id: str
    idempotency_key: str
    project_id: str
    sequence_id: str
    output_label: str
    priority: str
    status: str
    route: dict             # copie défensive
    size_estimate_bytes: tuple  # (bas, haut) du validateur, jamais un point


@dataclass
class _Job:
    job_id: str
    key: str
    fingerprint: str
    project_id: str
    sequence_id: str
    output_label: str
    priority: str
    route: dict
    estimate: tuple
    seq: int                # ordre d'arrivée (FIFO à priorité égale)
    enqueued_at_claim: int  # horloge logique pour le vieillissement
    status: str = QUEUED
    terminal_order: int = -1


def _canonical(value):
    """Normalise pour l'empreinte : 60 et 60.0 sont le même contenu."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    return value


def _fingerprint(item: dict) -> str:
    payload = {k: item[k] for k in sorted(_ITEM_KEYS - {"idempotency_key"})}
    blob = json.dumps(_canonical(payload), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _job_id(key: str, fingerprint: str) -> str:
    digest = hashlib.sha256(f"{key}\n{fingerprint}".encode()).hexdigest()
    return f"job-{digest[:16]}"


class BoundedBatchQueue:
    """File bornée de lots d'export. Refus = aucun effet (atomique)."""

    def __init__(self, capacity=64, max_items_per_batch=MAX_ITEMS_PER_BATCH,
                 estimate_budget_bytes=DEFAULT_ESTIMATE_BUDGET_BYTES,
                 aging_claims=DEFAULT_AGING_CLAIMS):
        for name, value, lo, hi in (
                ("capacity", capacity, 1, MAX_CAPACITY),
                ("max_items_per_batch", max_items_per_batch,
                 1, MAX_ITEMS_PER_BATCH),
                ("aging_claims", aging_claims, 1, 1000)):
            if not isinstance(value, int) or isinstance(value, bool) \
                    or not lo <= value <= hi:
                raise ValueError(f"{name} hors bornes [{lo}, {hi}]")
        if estimate_budget_bytes is not None and (
                not isinstance(estimate_budget_bytes, int)
                or isinstance(estimate_budget_bytes, bool)
                or estimate_budget_bytes <= 0):
            raise ValueError("estimate_budget_bytes doit être un entier > 0 "
                             "ou None")
        self.capacity = capacity
        self.max_items_per_batch = max_items_per_batch
        self.estimate_budget_bytes = estimate_budget_bytes
        self.aging_claims = aging_claims
        self._jobs: dict[str, _Job] = {}       # job_id -> job (actifs+historique)
        self._by_key: dict[str, str] = {}      # idempotency_key -> job_id
        self._next_seq = 0
        self._claims_total = 0
        self._terminal_counter = 0

    # ------------------------------------------------------------- interne
    def _active(self):
        return [j for j in self._jobs.values() if j.status not in _TERMINAL]

    def _validate_item(self, index, item, build, reasons):
        """Retourne (fingerprint, verdict) ou (None, None) si refusé."""
        tag = f"item[{index}]"
        if not isinstance(item, dict):
            reasons.append(f"{tag}:not_a_mapping")
            return None, None
        bad = False
        for key in sorted(set(item) - _ITEM_KEYS, key=repr):
            kind = "forbidden_key" if key in _FORBIDDEN_KEYS else "unknown_key"
            reasons.append(f"{tag}:{kind}:{key}")
            bad = True
        for key in sorted(_ITEM_KEYS - set(item)):
            reasons.append(f"{tag}:missing_key:{key}")
            bad = True
        if bad:
            return None, None
        key = item["idempotency_key"]
        if not isinstance(key, str) or not _KEY_RE.match(key):
            reasons.append(f"{tag}:idempotency_key_invalid")
            bad = True
        for name in ("project_id", "sequence_id", "output_label"):
            value = item[name]
            if not isinstance(value, str) or not _SLUG_RE.match(value):
                reasons.append(f"{tag}:{name}_invalid")
                bad = True
        if item["priority"] not in PRIORITIES:
            reasons.append(f"{tag}:priority_unknown:{item['priority']!r}")
            bad = True
        verdict = validate_route(item["route"], build)
        if not verdict.ok:
            # Route invalide / nonfree / licence : raisons du validateur,
            # préfixées, jamais reformulées ni masquées.
            reasons.extend(f"{tag}:route:{r}" for r in verdict.reasons)
            bad = True
        if bad:
            return None, None
        return _fingerprint(item), verdict

    def _evict_history(self):
        """Historique terminal borné à `capacity` : au-delà, le plus ancien
        sort — sa clé d'idempotence redevient utilisable (fenêtre bornée,
        documentée, pas une idempotence éternelle)."""
        terminal = sorted(
            (j for j in self._jobs.values() if j.status in _TERMINAL),
            key=lambda j: j.terminal_order)
        for job in terminal[:max(0, len(terminal) - self.capacity)]:
            del self._jobs[job.job_id]
            del self._by_key[job.key]

    # ------------------------------------------------------------------ API
    def submit_batch(self, items, build) -> BatchResult:
        """Soumet un lot atomiquement. Rejeu exact = reçu `duplicate`,
        sans nouveau job, même file pleine. Même clé, contenu différent
        = conflit. Tout refus laisse la file inchangée."""
        reasons: list[str] = []
        if not isinstance(items, (list, tuple)):
            return BatchResult(False, ("batch_not_a_list",), ())
        if not items:
            return BatchResult(False, ("batch_empty",), ())
        if len(items) > self.max_items_per_batch:
            return BatchResult(
                False,
                (f"batch_too_large:{len(items)}>{self.max_items_per_batch}",),
                ())

        prepared = []  # (item, fingerprint, verdict)
        for index, item in enumerate(items):
            fingerprint, verdict = self._validate_item(
                index, item, build, reasons)
            if fingerprint is not None:
                prepared.append((item, fingerprint, verdict))
        if reasons:
            return BatchResult(False, tuple(reasons), ())

        # Conflits d'idempotence (file + intra-lot) et collisions de sortie.
        seen_in_batch: dict[str, str] = {}
        labels_taken = {
            (j.project_id, j.sequence_id, j.output_label)
            for j in self._jobs.values()}
        new_jobs = []
        for index, (item, fingerprint, verdict) in enumerate(prepared):
            key = item["idempotency_key"]
            known_fp = seen_in_batch.get(key)
            if known_fp is None and key in self._by_key:
                known_fp = self._jobs[self._by_key[key]].fingerprint
            if known_fp is not None:
                if known_fp != fingerprint:
                    reasons.append(
                        f"item[{index}]:idempotency_conflict:{key}")
                continue  # rejeu exact : pas de nouveau job
            seen_in_batch[key] = fingerprint
            label = (item["project_id"], item["sequence_id"],
                     item["output_label"])
            if label in labels_taken:
                reasons.append(f"item[{index}]:output_label_collision:"
                               f"{'/'.join(label)}")
                continue
            labels_taken.add(label)
            new_jobs.append((item, fingerprint, verdict))
        if reasons:
            return BatchResult(False, tuple(reasons), ())

        # Bornes : capacité (actifs) et budget d'estimation borne haute.
        active = self._active()
        if len(active) + len(new_jobs) > self.capacity:
            return BatchResult(
                False,
                (f"queue_full:{len(active)}+{len(new_jobs)}>{self.capacity}",),
                ())
        if self.estimate_budget_bytes is not None:
            total = sum(j.estimate[1] for j in active) + sum(
                v.size_estimate_bytes[1] for _, _, v in new_jobs)
            if total > self.estimate_budget_bytes:
                return BatchResult(
                    False,
                    (f"estimate_budget_exceeded:{total}>"
                     f"{self.estimate_budget_bytes}",), ())

        # Commit du lot (seul point de mutation de submit_batch).
        created = {}
        for item, fingerprint, verdict in new_jobs:
            job = _Job(
                job_id=_job_id(item["idempotency_key"], fingerprint),
                key=item["idempotency_key"], fingerprint=fingerprint,
                project_id=item["project_id"],
                sequence_id=item["sequence_id"],
                output_label=item["output_label"],
                priority=item["priority"], route=dict(item["route"]),
                estimate=verdict.size_estimate_bytes,
                seq=self._next_seq, enqueued_at_claim=self._claims_total)
            self._next_seq += 1
            self._jobs[job.job_id] = job
            self._by_key[job.key] = job.job_id
            created[job.key] = job

        receipts, emitted = [], set()
        for item, fingerprint, _ in prepared:
            key = item["idempotency_key"]
            job = created.get(key) or self._jobs[self._by_key[key]]
            receipts.append(Receipt(key, job.job_id, job.status,
                                    duplicate=key in emitted
                                    or key not in created))
            emitted.add(key)
        return BatchResult(True, (), tuple(receipts))

    def _effective_rank(self, job: _Job) -> int:
        waited = self._claims_total - job.enqueued_at_claim
        return min(_RANK["urgent"],
                   _RANK[job.priority] + waited // self.aging_claims)

    def _ordered_queued(self):
        return sorted((j for j in self._jobs.values() if j.status == QUEUED),
                      key=lambda j: (-self._effective_rank(j), j.seq))

    def peek_order(self) -> tuple:
        """job_id des jobs en file, dans l'ordre de claim (sans muter)."""
        return tuple(j.job_id for j in self._ordered_queued())

    def claim_next(self):
        """Réserve le job prioritaire (FIFO à égalité, vieillissement
        inclus). Retourne un JobView ou None si file vide. N'encode rien."""
        ordered = self._ordered_queued()
        if not ordered:
            return None
        job = ordered[0]
        job.status = CLAIMED
        self._claims_total += 1
        return self._view(job)

    def _transition(self, job_id, allowed, new_status):
        job = self._jobs.get(job_id) if isinstance(job_id, str) else None
        if job is None:
            return f"unknown_job:{job_id!r}"
        if job.status not in allowed:
            return f"invalid_transition:{job.status}->{new_status}"
        job.status = new_status
        if new_status in _TERMINAL:
            job.terminal_order = self._terminal_counter
            self._terminal_counter += 1
            self._evict_history()
        return None

    def complete(self, job_id, success) -> tuple:
        """Issue rapportée par le moteur (simulée) : claimed -> done/failed.
        Retourne (ok, raisons)."""
        if not isinstance(success, bool):
            return False, (f"success_not_bool:{success!r}",)
        error = self._transition(job_id, {CLAIMED},
                                 DONE if success else FAILED)
        return (error is None), (() if error is None else (error,))

    def cancel(self, job_id) -> tuple:
        """queued -> cancelled. Un job claimed ne s'annule pas ici : le
        moteur doit d'abord le relâcher ou rapporter son issue."""
        error = self._transition(job_id, {QUEUED}, CANCELLED)
        return (error is None), (() if error is None else (error,))

    def release(self, job_id) -> tuple:
        """claimed -> queued (reprise après échec du worker), en gardant
        seq et horloge d'origine : pas de perte de place ni de priorité."""
        error = self._transition(job_id, {CLAIMED}, QUEUED)
        return (error is None), (() if error is None else (error,))

    def _view(self, job: _Job) -> JobView:
        return JobView(job.job_id, job.key, job.project_id, job.sequence_id,
                       job.output_label, job.priority, job.status,
                       dict(job.route), job.estimate)

    def get(self, job_id):
        job = self._jobs.get(job_id) if isinstance(job_id, str) else None
        return None if job is None else self._view(job)

    def snapshot(self) -> dict:
        counts = {s: 0 for s in (QUEUED, CLAIMED, DONE, FAILED, CANCELLED)}
        for job in self._jobs.values():
            counts[job.status] += 1
        return {"capacity": self.capacity, "counts": counts,
                "active": counts[QUEUED] + counts[CLAIMED],
                "retained": len(self._jobs),
                "queued_order": self.peek_order()}

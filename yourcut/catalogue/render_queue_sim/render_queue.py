"""Prototype pur « contrat file de rendu prioritaire » (catalogue 1320).

Logique pure, sans I/O, sans rendu réel, sans câblage produit ni MCP.
L'horloge est injectée (`now`, secondes, monotone non décroissante) pour
des tests déterministes. Un verrou protège l'état en processus ; la
concurrence multi-processus / durable n'est PAS prouvée ici (elle relèvera
d'un store CAS type jobs_idempotence_v2).

Contrat résumé :
- Priorité entière bornée [0, 9]. Toute valeur infinie, NaN, flottante,
  booléenne, textuelle ou hors bornes est refusée : pas de priorité
  infinie, pas de contournement par type.
- Aucun job sans approbation explicite (`approved is True` + identifiant
  d'approbation non vide). Un refus ne crée rien et ne brûle pas l'id.
- Équité anti-famine par vieillissement : priorité effective =
  min(9, base + attente // aging_interval_s), égalité départagée FIFO
  (numéro de séquence). Un job de base b atteint 9 au plus tard à
  enqueued_at + (9 - b) * aging_interval_s ; après ce point aucun job
  plus récent ne peut le dépasser. Les jobs déjà devant sont en nombre
  borné par la capacité.
- Un seul exécuteur : `claim` ne délivre un bail (jeton monotone, jamais
  réutilisé) que si aucun job n'est en cours. Terminer/échouer/
  acquitter exige le jeton courant exact ; un jeton périmé est refusé
  sans mutation.
- Annulation : immédiate si en file/en pause ; coopérative si en cours
  (demande puis acquittement de l'exécuteur, qui libère la place).
  Reprise (annulé/échoué/en pause) : nouvelle approbation exigée,
  nouvelle place en fin de file (le vieillissement repart de zéro :
  annuler/reprendre ne conserve pas son rang), tentatives bornées.
  Pause/reprise d'un rendu en cours = continuation de la même tentative,
  estimation restante réduite selon la progression acquittée.
- Estimation en intervalle [bas, haut] : attente = reste du job en cours
  + intervalles des jobs devant, dans l'ordre courant. Si le job en
  cours dépasse déjà son estimation haute, la borne haute vaut None
  (inconnue) plutôt qu'un chiffre inventé. L'estimation est un instantané :
  le vieillissement peut encore réordonner la file ensuite.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass

PRIORITY_MIN = 0
PRIORITY_MAX = 9
MAX_ESTIMATE_S = 7 * 24 * 3600.0  # 7 jours : au-delà, découper le rendu
MAX_ID_LEN = 128

QUEUED = "queued"
RUNNING = "running"
PAUSED = "paused"
SUCCEEDED = "succeeded"
FAILED = "failed"
CANCELLED = "cancelled"
_ACTIVE = (QUEUED, RUNNING, PAUSED)
_TERMINAL = (SUCCEEDED, FAILED, CANCELLED)


class QueueError(Exception):
    """Refus du contrat, avec code stable lisible par l'appelant."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class JobSnapshot:
    job_id: str
    state: str
    priority: int
    estimate_low_s: float
    estimate_high_s: float
    attempts: int
    seq: int
    enqueued_at: float
    cancel_requested: bool
    pause_requested: bool
    error_code: str | None


@dataclass(frozen=True)
class Lease:
    job_id: str
    token: int
    claimed_at: float
    attempt: int


@dataclass(frozen=True)
class Estimate:
    job_id: str
    position: int  # 0 = en cours ou prochain à partir
    ahead_job_ids: tuple[str, ...]
    wait_low_s: float
    wait_high_s: float | None  # None = borne haute inconnue (dépassement)
    finish_low_s: float
    finish_high_s: float | None
    running_overdue: bool


@dataclass
class _Job:
    job_id: str
    state: str
    priority: int
    estimate_low_s: float
    estimate_high_s: float
    attempts: int
    seq: int
    enqueued_at: float
    started_at: float | None = None
    cancel_requested: bool = False
    pause_requested: bool = False
    continuation: bool = False  # reprise après pause = même tentative
    error_code: str | None = None


def _check_id(value: object, field: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > MAX_ID_LEN
    ):
        raise QueueError("invalid_id", f"{field} doit être une chaîne non vide sans espaces de bord, ≤ {MAX_ID_LEN} caractères")
    return value


def _check_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise QueueError("invalid_number", f"{field} doit être un nombre")
    out = float(value)
    if not math.isfinite(out):
        raise QueueError("invalid_number", f"{field} doit être fini (ni infini ni NaN)")
    return out


def _check_priority(value: object) -> int:
    # bool est un sous-type de int : True ne doit pas valoir priorité 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise QueueError(
            "invalid_priority",
            "priorité refusée : entier borné exigé (infini, NaN, flottant, booléen et texte refusés)",
        )
    if not PRIORITY_MIN <= value <= PRIORITY_MAX:
        raise QueueError(
            "invalid_priority",
            f"priorité {value} hors bornes [{PRIORITY_MIN}, {PRIORITY_MAX}]",
        )
    return value


def _check_approval(approved: object, approval_id: object) -> str:
    if approved is not True:
        raise QueueError("approval_required", "job sans approbation explicite refusé, rien n'est créé")
    return _check_id(approval_id, "approval_id")


class RenderQueueSim:
    """File de rendu prioritaire simulée, un seul exécuteur."""

    def __init__(
        self,
        *,
        aging_interval_s: float = 60.0,
        max_active: int = 100,
        max_attempts: int = 3,
    ) -> None:
        aging = _check_number(aging_interval_s, "aging_interval_s")
        if not 0.001 <= aging <= 86400:
            raise QueueError("invalid_config", "aging_interval_s doit être dans [0.001, 86400]")
        if isinstance(max_active, bool) or not isinstance(max_active, int) or not 1 <= max_active <= 10000:
            raise QueueError("invalid_config", "max_active doit être un entier dans [1, 10000]")
        if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
            raise QueueError("invalid_config", "max_attempts doit être un entier dans [1, 10]")
        self._aging_interval_s = aging
        self._max_active = max_active
        self._max_attempts = max_attempts
        self._jobs: dict[str, _Job] = {}
        self._running_id: str | None = None
        self._running_token: int | None = None
        self._next_token = 1
        self._next_seq = 1
        self._last_now: float | None = None
        self._lock = threading.RLock()

    # -- interne ---------------------------------------------------------

    def _tick(self, now: object) -> float:
        # Vérifie sans engager : un refus ou une lecture datée dans le
        # futur ne doit pas empoisonner l'horloge des appels suivants.
        t = _check_number(now, "now")
        if self._last_now is not None and t < self._last_now:
            raise QueueError("clock_regression", "horloge non monotone refusée")
        return t

    def _commit_clock(self, t: float) -> None:
        self._last_now = t

    def _get(self, job_id: object) -> _Job:
        jid = _check_id(job_id, "job_id")
        job = self._jobs.get(jid)
        if job is None:
            raise QueueError("unknown_job", f"job inconnu : {jid}")
        return job

    @staticmethod
    def _snap(job: _Job) -> JobSnapshot:
        return JobSnapshot(
            job_id=job.job_id,
            state=job.state,
            priority=job.priority,
            estimate_low_s=job.estimate_low_s,
            estimate_high_s=job.estimate_high_s,
            attempts=job.attempts,
            seq=job.seq,
            enqueued_at=job.enqueued_at,
            cancel_requested=job.cancel_requested,
            pause_requested=job.pause_requested,
            error_code=job.error_code,
        )

    def _effective_priority(self, job: _Job, now: float) -> int:
        waited = max(0.0, now - job.enqueued_at)
        steps = waited / self._aging_interval_s
        if steps >= PRIORITY_MAX - job.priority:
            return PRIORITY_MAX
        return job.priority + int(steps)

    def _ordered_queued(self, now: float) -> list[_Job]:
        queued = [j for j in self._jobs.values() if j.state == QUEUED]
        queued.sort(key=lambda j: (-self._effective_priority(j, now), j.seq))
        return queued

    def _active_count(self) -> int:
        return sum(1 for j in self._jobs.values() if j.state in _ACTIVE)

    def _check_lease(self, job: _Job, token: object) -> None:
        if isinstance(token, bool) or not isinstance(token, int):
            raise QueueError("invalid_token", "jeton d'exécuteur entier exigé")
        if job.state != RUNNING or self._running_id != job.job_id or token != self._running_token:
            raise QueueError("stale_token", "jeton périmé ou job non en cours : aucune mutation")

    def _free_executor(self, job: _Job) -> None:
        job.started_at = None
        job.cancel_requested = False
        job.pause_requested = False
        self._running_id = None
        self._running_token = None

    # -- soumission ------------------------------------------------------

    def submit(
        self,
        job_id: str,
        *,
        priority: int,
        estimate_low_s: float,
        estimate_high_s: float,
        approved: bool,
        approval_id: str,
        now: float,
    ) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            jid = _check_id(job_id, "job_id")
            prio = _check_priority(priority)
            low = _check_number(estimate_low_s, "estimate_low_s")
            high = _check_number(estimate_high_s, "estimate_high_s")
            if not 0 < low <= high <= MAX_ESTIMATE_S:
                raise QueueError(
                    "invalid_estimate",
                    f"intervalle d'estimation refusé : 0 < bas ≤ haut ≤ {MAX_ESTIMATE_S:.0f} s exigé",
                )
            _check_approval(approved, approval_id)
            if jid in self._jobs:
                raise QueueError("duplicate_job", "job_id déjà connu (reprendre le job existant ou nouvel id)")
            if self._active_count() >= self._max_active:
                raise QueueError("queue_full", "capacité active atteinte : refus explicite, rien n'est créé")
            job = _Job(
                job_id=jid,
                state=QUEUED,
                priority=prio,
                estimate_low_s=low,
                estimate_high_s=high,
                attempts=0,
                seq=self._next_seq,
                enqueued_at=t,
            )
            self._next_seq += 1
            self._jobs[jid] = job
            self._commit_clock(t)
            return self._snap(job)

    # -- exécuteur unique ------------------------------------------------

    def claim(self, now: float) -> Lease | None:
        """Délivre le prochain job, ou None si occupé / file vide."""
        with self._lock:
            t = self._tick(now)
            if self._running_id is not None:
                return None
            ordered = self._ordered_queued(t)
            if not ordered:
                return None
            job = ordered[0]
            if not job.continuation:
                job.attempts += 1
            job.continuation = False
            job.state = RUNNING
            job.started_at = t
            job.error_code = None
            token = self._next_token
            self._next_token += 1
            self._running_id = job.job_id
            self._running_token = token
            self._commit_clock(t)
            return Lease(job_id=job.job_id, token=token, claimed_at=t, attempt=job.attempts)

    def complete(self, job_id: str, token: int, now: float) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            self._check_lease(job, token)
            # Un rendu réellement terminé gagne sur une demande d'annulation
            # non encore acquittée : l'état rapporté reste la vérité.
            job.state = SUCCEEDED
            self._free_executor(job)
            self._commit_clock(t)
            return self._snap(job)

    def fail(self, job_id: str, token: int, now: float, *, error_code: str) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            self._check_lease(job, token)
            job.error_code = _check_id(error_code, "error_code")
            job.state = FAILED
            self._free_executor(job)
            self._commit_clock(t)
            return self._snap(job)

    # -- annulation / pause / reprise ------------------------------------

    def request_cancel(self, job_id: str, now: float) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            if job.state in _TERMINAL:
                raise QueueError("invalid_transition", f"annulation impossible depuis l'état {job.state}")
            if job.state in (QUEUED, PAUSED):
                job.state = CANCELLED
                job.continuation = False
            else:  # RUNNING : coopérative, l'exécuteur acquitte
                job.cancel_requested = True
                job.pause_requested = False  # l'annulation prime sur la pause
            self._commit_clock(t)
            return self._snap(job)

    def ack_cancel(self, job_id: str, token: int, now: float) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            self._check_lease(job, token)
            if not job.cancel_requested:
                raise QueueError("invalid_transition", "acquittement d'annulation sans demande préalable refusé")
            job.state = CANCELLED
            job.continuation = False
            self._free_executor(job)
            self._commit_clock(t)
            return self._snap(job)

    def request_pause(self, job_id: str, now: float) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            if job.state != RUNNING:
                raise QueueError("invalid_transition", f"pause impossible depuis l'état {job.state}")
            if job.cancel_requested:
                raise QueueError("invalid_transition", "annulation déjà demandée : la pause est refusée")
            job.pause_requested = True
            self._commit_clock(t)
            return self._snap(job)

    def ack_pause(self, job_id: str, token: int, now: float, *, progress: float) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            self._check_lease(job, token)
            if not job.pause_requested:
                raise QueueError("invalid_transition", "acquittement de pause sans demande préalable refusé")
            p = _check_number(progress, "progress")
            if not 0 <= p < 1:
                raise QueueError("invalid_progress", "progress doit être dans [0, 1) ; 1 = terminé, pas en pause")
            remaining = 1.0 - p
            job.estimate_low_s = max(0.001, job.estimate_low_s * remaining)
            job.estimate_high_s = max(job.estimate_low_s, job.estimate_high_s * remaining)
            job.state = PAUSED
            job.continuation = True
            self._free_executor(job)
            self._commit_clock(t)
            return self._snap(job)

    def resume(
        self,
        job_id: str,
        *,
        approved: bool,
        approval_id: str,
        now: float,
    ) -> JobSnapshot:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            _check_approval(approved, approval_id)
            if job.state not in (CANCELLED, FAILED, PAUSED):
                raise QueueError("invalid_transition", f"reprise impossible depuis l'état {job.state}")
            if job.state != PAUSED and job.attempts >= self._max_attempts:
                raise QueueError("attempts_exhausted", "tentatives épuisées : reprise refusée, nouvel id requis")
            if job.state != PAUSED and self._active_count() >= self._max_active:
                raise QueueError("queue_full", "capacité active atteinte : reprise refusée, état inchangé")
            # Nouvelle place en fin de file, vieillissement reparti de zéro.
            job.state = QUEUED
            job.seq = self._next_seq
            self._next_seq += 1
            job.enqueued_at = t
            job.error_code = None
            job.cancel_requested = False
            job.pause_requested = False
            self._commit_clock(t)
            return self._snap(job)

    # -- lectures --------------------------------------------------------

    def snapshot(self, job_id: str) -> JobSnapshot:
        with self._lock:
            return self._snap(self._get(job_id))

    def order(self, now: float) -> tuple[str, ...]:
        """Ordre de départ courant des jobs en file (hors en cours/pause)."""
        with self._lock:
            t = self._tick(now)
            return tuple(j.job_id for j in self._ordered_queued(t))

    def estimate(self, job_id: str, now: float) -> Estimate:
        with self._lock:
            t = self._tick(now)
            job = self._get(job_id)
            if job.state not in (QUEUED, RUNNING):
                raise QueueError(
                    "invalid_transition",
                    f"estimation impossible depuis l'état {job.state} (reprendre d'abord)",
                )
            wait_low = 0.0
            wait_high: float | None = 0.0
            overdue = False
            ahead: list[str] = []

            running = self._jobs.get(self._running_id) if self._running_id else None
            if running is not None and running.job_id != job.job_id:
                elapsed = t - (running.started_at if running.started_at is not None else t)
                rem_low = max(0.0, running.estimate_low_s - elapsed)
                if elapsed > running.estimate_high_s:
                    overdue = True
                    wait_low += rem_low
                    wait_high = None
                else:
                    wait_low += rem_low
                    wait_high = (wait_high or 0.0) + max(0.0, running.estimate_high_s - elapsed)
                ahead.append(running.job_id)

            position = 0
            if job.state == QUEUED:
                ordered = self._ordered_queued(t)
                position = next(i for i, j in enumerate(ordered) if j.job_id == job.job_id)
                if running is not None:
                    position += 1
                for other in ordered:
                    if other.job_id == job.job_id:
                        break
                    wait_low += other.estimate_low_s
                    if wait_high is not None:
                        wait_high += other.estimate_high_s
                    ahead.append(other.job_id)
                own_low, own_high = job.estimate_low_s, job.estimate_high_s
            else:  # RUNNING : attente nulle, fin = reste estimé
                elapsed = t - (job.started_at if job.started_at is not None else t)
                own_low = max(0.0, job.estimate_low_s - elapsed)
                if elapsed > job.estimate_high_s:
                    overdue = True
                    own_high = None
                else:
                    own_high = max(0.0, job.estimate_high_s - elapsed)

            finish_low = wait_low + own_low
            finish_high = None if (wait_high is None or own_high is None) else wait_high + own_high
            return Estimate(
                job_id=job.job_id,
                position=position,
                ahead_job_ids=tuple(ahead),
                wait_low_s=wait_low,
                wait_high_s=wait_high,
                finish_low_s=finish_low,
                finish_high_s=finish_high,
                running_overdue=overdue,
            )

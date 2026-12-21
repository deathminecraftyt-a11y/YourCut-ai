"""Prototype — réconciliation opérateur authentifiée, SIMULÉ (non câblé).

Comble le « non prouvé » de ``claim_send_sim`` : sa ``reconcile()`` est
une assertion opérateur explicite SANS preuve. Ici, la seule sortie de
``send_uncertain`` exige, en logique pure et injectée :

1. un opérateur AUTHENTIFIÉ par un authentificateur injecté
   (credential opaque -> identité ; jamais stocké ni journalisé),
   autorisé (rôle ``publish_reconciler``, périmètre projet+plateforme),
   avec step-up (``mfa_verified``) et session non expirée ;
2. une PREUVE PLATEFORME structurée, liée au job (job_id, plateforme,
   clé de déduplication = request_hash), fraîche, non rejouée, et
   confirmée par un vérificateur injecté (retour exactement ``True``) :
   - ``confirmed_sent`` : ``publish_id`` vérifié sur la plateforme ;
   - ``confirmed_not_sent`` : absence prouvée (recherche exhaustive
     couvrant la fenêtre de la tentative, 0 résultat) ;
3. un DOUBLE CONTRÔLE pour ``confirmed_not_sent`` (le sens dangereux :
   il rouvre la route d'envoi) : proposition par un opérateur, puis
   confirmation par un SECOND opérateur distinct, chacun avec sa
   propre preuve d'absence, avant expiration de la proposition.

Jamais de renvoi automatique : ce module ne connaît aucun sender, ne
fait aucun réseau, et ``reconciled_not_sent`` rend seulement le job
``prepared`` avec ``next_action="manual_reapproval_required"`` — un
nouvel envoi repassera par le claim et une approbation fraîche.

Fail-closed partout : preuve ambiguë/incomplète/périmée/rejouée,
opérateur inconnu/non autorisé/sans step-up, vérificateur absent ou
en erreur, révision périmée -> refus codé, job inchangé
``send_uncertain``. Journal d'audit append-only chaîné par hash, sans
secret : ni credential, ni preuve brute, ni texte libre (raisons en
codes énumérés) ; seuls l'empreinte de l'opérateur, l'empreinte de la
preuve et le ``publish_id`` (public) y figurent.

Aucun câblage produit, aucune plateforme réelle, aucune auth Quantum
réelle : authentificateur, vérificateur de preuve et horloge sont
injectés ; en test, ce sont des doubles étiquetés.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_MAX_CREDENTIAL_CHARS = 4096
_ROLE = "publish_reconciler"
_SENT_STATUSES = frozenset({"published", "private", "unlisted", "scheduled"})
_REASON_CODES = frozenset({
    "platform_lookup", "platform_search", "support_ticket",
    "manual_console_check",
})
_EVIDENCE_KEYS = frozenset({
    "kind", "evidence_id", "job_id", "platform", "dedup_key",
    "checked_at", "publish_id", "platform_status", "published_at",
    "search_from", "search_to", "result_count", "search_exhaustive",
})
_IDENTITY_KEYS = frozenset({
    "operator_id", "roles", "projects", "platforms",
    "mfa_verified", "expires_at",
})


class ReconcileRefusal(Exception):
    """Refus fail-closed codé. Ni credential, ni preuve, ni message
    d'exception injecté ne figurent dans le message."""

    def __init__(self, code: str, stage: str):
        super().__init__(f"{stage}:{code}")
        self.code = code
        self.stage = stage


@dataclass(frozen=True)
class UncertainJob:
    """Instantané d'un job en ``send_uncertain`` (entrée de la sim)."""

    job_id: str
    project_id: str
    platform: str
    request_hash: str  # clé de déduplication fournisseur
    revision: int
    attempt_started_at: float
    uncertain_since: float


@dataclass(frozen=True)
class ReconcileResult:
    outcome: str  # reconciled_sent | not_sent_proposed | reconciled_not_sent
    job_id: str
    status: str  # sent | send_uncertain (proposition) | prepared
    revision: int
    publish_id: Optional[str]
    proposal_id: Optional[str]
    proposal_expires_at: Optional[float]
    next_action: str  # none | second_operator_confirmation
    #                   | manual_reapproval_required
    audit_seq: int
    trace: tuple[str, ...]


@dataclass
class _JobState:
    job: UncertainJob
    status: str = "send_uncertain"
    revision: int = 0
    publish_id: Optional[str] = None
    proposal: Optional[dict] = None

    def __post_init__(self):
        self.revision = self.job.revision


def _is_number(v: Any) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


class PublishReconcileSim:
    """Logique pure. Authentificateur, vérificateur et horloge injectés.

    - ``authenticator(credential) -> Mapping | None`` : identité
      opérateur (voir ``_IDENTITY_KEYS``) ou None. Exception = refus.
    - ``evidence_verifier(evidence, job) -> bool`` : confirmation
      plateforme ; seul ``True`` exact vaut preuve. Absent = refus.
    - ``clock() -> float`` : secondes epoch.
    """

    def __init__(self, *, authenticator: Optional[Callable] = None,
                 evidence_verifier: Optional[Callable] = None,
                 clock: Callable[[], float] = time.time,
                 proof_max_age_s: float = 900.0,
                 proposal_ttl_s: float = 600.0,
                 clock_skew_s: float = 60.0):
        if not (_is_number(proof_max_age_s) and proof_max_age_s > 0):
            raise ValueError("proof_max_age_s > 0 requis")
        if not (_is_number(proposal_ttl_s) and proposal_ttl_s > 0):
            raise ValueError("proposal_ttl_s > 0 requis")
        if not (_is_number(clock_skew_s) and clock_skew_s >= 0):
            raise ValueError("clock_skew_s >= 0 requis")
        self._authenticator = authenticator
        self._verifier = evidence_verifier
        self._clock = clock
        self._proof_max_age = float(proof_max_age_s)
        self._proposal_ttl = float(proposal_ttl_s)
        self._skew = float(clock_skew_s)
        self._lock = threading.RLock()
        self._jobs: dict[str, _JobState] = {}
        self._used_evidence: set[str] = set()
        self._audit: list[dict] = []

    # -- enregistrement (entrée simulation) ---------------------------------
    def register(self, job: UncertainJob) -> None:
        """Enregistre un job ``send_uncertain``. Aucune autre entrée."""
        if not isinstance(job, UncertainJob):
            raise ReconcileRefusal("invalid_argument", "register")
        for v in (job.job_id, job.project_id, job.platform):
            if not isinstance(v, str) or not _ID_RE.match(v):
                raise ReconcileRefusal("invalid_argument", "register")
        if not isinstance(job.request_hash, str) \
                or not _HASH_RE.match(job.request_hash):
            raise ReconcileRefusal("invalid_argument", "register")
        if not isinstance(job.revision, int) \
                or isinstance(job.revision, bool) or job.revision < 0:
            raise ReconcileRefusal("invalid_argument", "register")
        if not _is_number(job.attempt_started_at) \
                or not _is_number(job.uncertain_since) \
                or job.uncertain_since < job.attempt_started_at:
            raise ReconcileRefusal("invalid_argument", "register")
        with self._lock:
            if job.job_id in self._jobs:
                raise ReconcileRefusal("duplicate_job", "register")
            self._jobs[job.job_id] = _JobState(job=job)
            self._append_audit("registered", job.job_id, None, "ok", None)

    def status(self, job_id: str) -> dict:
        """Lecture d'état (simulation) : statut, révision, proposition."""
        with self._lock:
            st = self._jobs.get(job_id) if isinstance(job_id, str) else None
            if st is None:
                raise ReconcileRefusal("unknown_job", "status")
            self._expire_proposal(st)
            return {
                "job_id": st.job.job_id, "status": st.status,
                "revision": st.revision, "publish_id": st.publish_id,
                "pending_not_sent": st.proposal is not None,
            }

    def audit_journal(self) -> tuple[dict, ...]:
        """Copie du journal (sans secret) ; chaîne vérifiable."""
        with self._lock:
            return tuple(dict(e) for e in self._audit)

    def verify_audit_chain(self) -> bool:
        with self._lock:
            prev = "0" * 64
            for i, e in enumerate(self._audit):
                if e["seq"] != i or e["prev_hash"] != prev:
                    return False
                body = {k: e[k] for k in e if k != "entry_hash"}
                digest = hashlib.sha256(json.dumps(
                    body, sort_keys=True, separators=(",", ":"),
                ).encode("utf-8")).hexdigest()
                if digest != e["entry_hash"]:
                    return False
                prev = e["entry_hash"]
            return True

    # -- réconciliation ------------------------------------------------------
    def reconcile_sent(self, *, credential: Any, job_id: Any,
                       evidence: Any, expected_revision: Any,
                       reason_code: Any = "platform_lookup"
                       ) -> ReconcileResult:
        """send_uncertain -> sent : opérateur autorisé + publish_id
        vérifié. Une proposition non-envoyé en cours est annulée par
        la preuve d'envoi (plus forte), journalisée."""
        op = None
        with self._lock:
            try:
                op = self._authenticate(credential)
                st = self._job_for(op, job_id, "reconcile_sent")
                self._check_transition(st, expected_revision,
                                       "reconcile_sent")
                self._check_reason(reason_code, "reconcile_sent")
                ev = self._check_evidence(evidence, st, "confirmed_sent",
                                          "reconcile_sent")
            except ReconcileRefusal as r:
                self._audit_refusal("reconcile_sent", job_id, r, op)
                raise
            had_proposal = st.proposal is not None
            st.proposal = None
            st.status = "sent"
            st.publish_id = ev["publish_id"]
            st.revision += 1
            seq = self._append_audit(
                "reconciled_sent", st.job.job_id, op,
                "proposal_overridden" if had_proposal else "ok",
                ev["_hash"], publish_id=ev["publish_id"],
                reason_code=reason_code)
            return ReconcileResult(
                outcome="reconciled_sent", job_id=st.job.job_id,
                status="sent", revision=st.revision,
                publish_id=ev["publish_id"], proposal_id=None,
                proposal_expires_at=None, next_action="none",
                audit_seq=seq,
                trace=("job:send_uncertain", "operator:authenticated",
                       "proof:publish_id_verified", "job:sent"))

    def propose_not_sent(self, *, credential: Any, job_id: Any,
                         evidence: Any, expected_revision: Any,
                         reason_code: Any = "platform_search"
                         ) -> ReconcileResult:
        """Premier contrôle : propose « non-envoyé » avec preuve
        d'absence. Le job RESTE ``send_uncertain`` (aucun renvoi)."""
        op = None
        with self._lock:
            try:
                op = self._authenticate(credential)
                st = self._job_for(op, job_id, "propose_not_sent")
                self._check_transition(st, expected_revision,
                                       "propose_not_sent")
                self._check_reason(reason_code, "propose_not_sent")
                if st.proposal is not None:
                    raise ReconcileRefusal("proposal_already_pending",
                                           "propose_not_sent")
                ev = self._check_evidence(evidence, st,
                                          "confirmed_not_sent",
                                          "propose_not_sent")
            except ReconcileRefusal as r:
                self._audit_refusal("propose_not_sent", job_id, r, op)
                raise
            now = self._now()
            proposal_id = uuid.uuid4().hex
            st.proposal = {
                "proposal_id": proposal_id,
                "proposer_fp": _fingerprint(op["operator_id"]),
                "evidence_id": ev["evidence_id"],
                "created_at": now,
                "expires_at": now + self._proposal_ttl,
            }
            seq = self._append_audit(
                "not_sent_proposed", st.job.job_id, op, "ok", ev["_hash"],
                reason_code=reason_code)
            return ReconcileResult(
                outcome="not_sent_proposed", job_id=st.job.job_id,
                status="send_uncertain", revision=st.revision,
                publish_id=None, proposal_id=proposal_id,
                proposal_expires_at=st.proposal["expires_at"],
                next_action="second_operator_confirmation",
                audit_seq=seq,
                trace=("job:send_uncertain", "operator:authenticated",
                       "proof:absence_verified",
                       "double_control:awaiting_second_operator"))

    def confirm_not_sent(self, *, credential: Any, job_id: Any,
                         proposal_id: Any, evidence: Any,
                         expected_revision: Any,
                         reason_code: Any = "platform_search"
                         ) -> ReconcileResult:
        """Second contrôle : opérateur DISTINCT + sa propre preuve
        d'absence -> ``prepared``. Aucun renvoi : ré-approbation
        manuelle fraîche requise pour tout nouvel envoi."""
        op = None
        with self._lock:
            try:
                op = self._authenticate(credential)
                st = self._job_for(op, job_id, "confirm_not_sent")
                self._check_transition(st, expected_revision,
                                       "confirm_not_sent")
                self._check_reason(reason_code, "confirm_not_sent")
                prop = st.proposal
                if prop is None:
                    raise ReconcileRefusal("double_control_required",
                                           "confirm_not_sent")
                if not isinstance(proposal_id, str) \
                        or proposal_id != prop["proposal_id"]:
                    raise ReconcileRefusal("proposal_mismatch",
                                           "confirm_not_sent")
                if _fingerprint(op["operator_id"]) == prop["proposer_fp"]:
                    raise ReconcileRefusal("double_control_required",
                                           "confirm_not_sent")
                # La 2e preuve doit être postérieure à la proposition
                # (contrôle indépendant, pas une copie d'avant).
                if isinstance(evidence, Mapping) \
                        and _is_number(evidence.get("checked_at")) \
                        and float(evidence["checked_at"]) \
                        < prop["created_at"] - self._skew:
                    raise ReconcileRefusal("proof_ambiguous",
                                           "confirm_not_sent")
                ev = self._check_evidence(evidence, st,
                                          "confirmed_not_sent",
                                          "confirm_not_sent")
                if ev["evidence_id"] == prop["evidence_id"]:
                    raise ReconcileRefusal("proof_replay",
                                           "confirm_not_sent")
            except ReconcileRefusal as r:
                self._audit_refusal("confirm_not_sent", job_id, r, op)
                raise
            st.proposal = None
            st.status = "prepared"
            st.revision += 1
            seq = self._append_audit(
                "reconciled_not_sent", st.job.job_id, op, "ok",
                ev["_hash"], reason_code=reason_code)
            return ReconcileResult(
                outcome="reconciled_not_sent", job_id=st.job.job_id,
                status="prepared", revision=st.revision,
                publish_id=None, proposal_id=None,
                proposal_expires_at=None,
                next_action="manual_reapproval_required",
                audit_seq=seq,
                trace=("job:send_uncertain", "operator:authenticated",
                       "proof:absence_verified",
                       "double_control:second_operator", "job:prepared",
                       "resend:none"))

    def withdraw_proposal(self, *, credential: Any, job_id: Any
                          ) -> ReconcileResult:
        """Retire une proposition en cours (opérateur autorisé).
        Le job reste ``send_uncertain``."""
        op = None
        with self._lock:
            try:
                op = self._authenticate(credential)
                st = self._job_for(op, job_id, "withdraw_proposal")
                if st.status != "send_uncertain" or st.proposal is None:
                    raise ReconcileRefusal("invalid_transition",
                                           "withdraw_proposal")
            except ReconcileRefusal as r:
                self._audit_refusal("withdraw_proposal", job_id, r, op)
                raise
            st.proposal = None
            seq = self._append_audit("proposal_withdrawn", st.job.job_id,
                                     op, "ok", None)
            return ReconcileResult(
                outcome="proposal_withdrawn", job_id=st.job.job_id,
                status="send_uncertain", revision=st.revision,
                publish_id=None, proposal_id=None,
                proposal_expires_at=None,
                next_action="manual_reconciliation_required",
                audit_seq=seq, trace=("job:send_uncertain",
                                      "proposal:withdrawn"))

    # -- interne -------------------------------------------------------------
    def _now(self) -> float:
        now = self._clock()
        if not _is_number(now):
            raise ReconcileRefusal("clock_invalid", "internal")
        return float(now)

    def _authenticate(self, credential: Any) -> dict:
        stage = "authenticate"
        if self._authenticator is None:
            raise ReconcileRefusal("operator_unauthenticated", stage)
        if not isinstance(credential, str) or not credential \
                or len(credential) > _MAX_CREDENTIAL_CHARS:
            raise ReconcileRefusal("operator_unauthenticated", stage)
        try:
            identity = self._authenticator(credential)
        except Exception:
            raise ReconcileRefusal("operator_unauthenticated",
                                   stage) from None
        if not isinstance(identity, Mapping) \
                or set(identity) != _IDENTITY_KEYS:
            raise ReconcileRefusal("operator_unauthenticated", stage)
        op_id = identity["operator_id"]
        if not isinstance(op_id, str) or not _ID_RE.match(op_id):
            raise ReconcileRefusal("operator_unauthenticated", stage)
        for key in ("roles", "projects", "platforms"):
            v = identity[key]
            if not isinstance(v, (list, tuple)) or not all(
                    isinstance(x, str) and _ID_RE.match(x) for x in v):
                raise ReconcileRefusal("operator_unauthenticated", stage)
        if identity["mfa_verified"] is not True:
            raise ReconcileRefusal("operator_step_up_required", stage)
        if not _is_number(identity["expires_at"]):
            raise ReconcileRefusal("operator_unauthenticated", stage)
        if float(identity["expires_at"]) <= self._now():
            raise ReconcileRefusal("operator_session_expired", stage)
        if _ROLE not in identity["roles"]:
            raise ReconcileRefusal("operator_unauthorized", stage)
        return dict(identity)

    def _job_for(self, op: dict, job_id: Any, stage: str) -> _JobState:
        if not isinstance(job_id, str) or not _ID_RE.match(job_id):
            raise ReconcileRefusal("invalid_argument", stage)
        st = self._jobs.get(job_id)
        if st is None:
            raise ReconcileRefusal("unknown_job", stage)
        if st.job.project_id not in op["projects"] \
                or st.job.platform not in op["platforms"]:
            raise ReconcileRefusal("operator_unauthorized", stage)
        self._expire_proposal(st)
        return st

    def _expire_proposal(self, st: _JobState) -> None:
        if st.proposal is not None \
                and self._now() > st.proposal["expires_at"]:
            st.proposal = None
            self._append_audit("proposal_expired", st.job.job_id, None,
                               "expired", None)

    def _check_transition(self, st: _JobState, expected_revision: Any,
                          stage: str) -> None:
        if st.status != "send_uncertain":
            raise ReconcileRefusal("invalid_transition", stage)
        if not isinstance(expected_revision, int) \
                or isinstance(expected_revision, bool) \
                or expected_revision != st.revision:
            raise ReconcileRefusal("stale_revision", stage)

    @staticmethod
    def _check_reason(reason_code: Any, stage: str) -> None:
        if reason_code not in _REASON_CODES:
            raise ReconcileRefusal("invalid_argument", stage)

    def _check_evidence(self, evidence: Any, st: _JobState, kind: str,
                        stage: str) -> dict:
        """Validation structurelle stricte + vérificateur injecté.
        Tout écart = preuve ambiguë (fail-closed), rien n'est consommé
        sauf une preuve acceptée (anti-rejeu)."""
        def ambiguous() -> ReconcileRefusal:
            return ReconcileRefusal("proof_ambiguous", stage)

        if not isinstance(evidence, Mapping) \
                or not set(evidence) <= _EVIDENCE_KEYS:
            raise ambiguous()
        ev = dict(evidence)
        if ev.get("kind") != kind:
            raise ambiguous()
        for key in ("evidence_id", "job_id", "platform"):
            if not isinstance(ev.get(key), str) \
                    or not _ID_RE.match(ev[key]):
                raise ambiguous()
        if ev["job_id"] != st.job.job_id \
                or ev["platform"] != st.job.platform \
                or ev.get("dedup_key") != st.job.request_hash:
            raise ambiguous()
        if ev["evidence_id"] in self._used_evidence:
            raise ReconcileRefusal("proof_replay", stage)
        if not _is_number(ev.get("checked_at")):
            raise ambiguous()
        now = self._now()
        checked = float(ev["checked_at"])
        if checked > now + self._skew \
                or checked < st.job.uncertain_since - self._skew:
            raise ambiguous()
        if now - checked > self._proof_max_age:
            raise ReconcileRefusal("proof_stale", stage)
        if kind == "confirmed_sent":
            if set(ev) != {"kind", "evidence_id", "job_id", "platform",
                           "dedup_key", "checked_at", "publish_id",
                           "platform_status", "published_at"}:
                raise ambiguous()
            if not isinstance(ev["publish_id"], str) \
                    or not _ID_RE.match(ev["publish_id"]):
                raise ambiguous()
            if ev["platform_status"] not in _SENT_STATUSES:
                raise ambiguous()
            if not _is_number(ev["published_at"]) \
                    or float(ev["published_at"]) \
                    < st.job.attempt_started_at - self._skew \
                    or float(ev["published_at"]) > checked + self._skew:
                raise ambiguous()
        else:
            if set(ev) != {"kind", "evidence_id", "job_id", "platform",
                           "dedup_key", "checked_at", "search_from",
                           "search_to", "result_count",
                           "search_exhaustive"}:
                raise ambiguous()
            if ev["search_exhaustive"] is not True \
                    or ev["result_count"] != 0 \
                    or isinstance(ev["result_count"], bool):
                raise ambiguous()
            if not _is_number(ev["search_from"]) \
                    or not _is_number(ev["search_to"]) \
                    or float(ev["search_from"]) \
                    > st.job.attempt_started_at \
                    or float(ev["search_to"]) < st.job.uncertain_since \
                    or float(ev["search_to"]) > checked + self._skew:
                raise ambiguous()
        if self._verifier is None:
            raise ReconcileRefusal("proof_unverified", stage)
        try:
            verdict = self._verifier(dict(ev), st.job)
        except Exception:
            raise ambiguous() from None
        if verdict is not True:
            raise ReconcileRefusal("proof_unverified", stage)
        self._used_evidence.add(ev["evidence_id"])
        ev["_hash"] = hashlib.sha256(json.dumps(
            ev, sort_keys=True, separators=(",", ":"), default=str,
        ).encode("utf-8")).hexdigest()
        return ev

    # -- journal d'audit (sans secret, chaîné) -------------------------------
    def _append_audit(self, event: str, job_id: str,
                      op: Optional[dict], outcome: str,
                      evidence_hash: Optional[str], *,
                      publish_id: Optional[str] = None,
                      reason_code: Optional[str] = None) -> int:
        entry = {
            "seq": len(self._audit),
            "ts": self._now(),
            "event": event,
            "job_id": job_id,
            "operator_fp": (_fingerprint(op["operator_id"])
                            if op else None),
            "outcome": outcome,
            "evidence_hash": evidence_hash,
            "publish_id": publish_id,
            "reason_code": reason_code,
            "prev_hash": (self._audit[-1]["entry_hash"]
                          if self._audit else "0" * 64),
        }
        entry["entry_hash"] = hashlib.sha256(json.dumps(
            entry, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        self._audit.append(entry)
        return entry["seq"]

    def _audit_refusal(self, event: str, job_id: Any,
                       refusal: ReconcileRefusal,
                       op: Optional[dict] = None) -> None:
        # Refus journalisé sans credential ni preuve ; job_id seulement
        # s'il a une forme d'identifiant valide.
        safe_job = job_id if isinstance(job_id, str) \
            and _ID_RE.match(job_id) else "invalid"
        self._append_audit(event, safe_job, op,
                           f"refused:{refusal.code}", None)

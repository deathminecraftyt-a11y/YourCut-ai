"""Prototype — claim_send enchaîné à l'approbation, SIMULÉ (non câblé).

Prolonge ``approval_chain_sim`` (qui s'arrête à la création du job
``prepared``, mode publish) jusqu'à l'envoi, en mémoire/tmp uniquement :

    register(prepared, job)          ticket d'envoi émis par la simulation
    send(ticket, proof, current_state, sender)
      1. ticket connu du registre (sinon refus : pas de claim forgé/IDOR)
      2. pré-contrôle d'état : sent -> already_sent (aucun renvoi, preuve
         non brûlée) ; send_uncertain -> refus sans renvoi ; sending ->
         claim_in_progress ; autre état -> invalid_transition
      3. réévaluation policy sur l'état COURANT au claim : niveau ou
         binding_hash changé = refus, job intact, preuve non brûlée
      4. preuve FRAÎCHE au claim (plan/enhanced) : la preuve de création
         est déjà brûlée, sa réutilisation = approval_replay. Vérification
         de liaison exacte, consommation jti v2, verify_consumed.
         Niveau none : preuve interdite.
      5. jobs v2 claim_send CAS prepared|scheduled -> sending, avec
         approval_level_now / plan_approved_now DÉRIVÉS ici (réévaluation
         + preuve consommée), jamais un booléen fourni par l'appelant
      6. sender(request) appelé UNE fois, seulement après le claim
      7. issue : publish_id valide -> sent ; SendNotDeparted (échec prouvé
         avant départ) -> retour prepared ; SendUncertain, exception
         inconnue ou publish_id invalide -> send_uncertain, jamais de
         renvoi silencieux, réconciliation explicite seulement

Aucun mint ici : ce module ne signe rien, ne connaît aucune clé privée,
aucun issuer de test. La preuve arrive de l'extérieur ; en test, seul le
double étiqueté ``approval_verifier/tests/fixtures_test_only.py`` la
fabrique. Aucun câblage produit : rien dans ``yourcut/mcp`` ou
``yourcut/export`` n'importe ce package, et aucun envoi réseau réel
n'existe ici (``sender`` est injecté).

Décisions de simulation (à trancher au branchement, voir le document) :
- Preuve fraîche exigée au claim pour plan/enhanced, y compris depuis
  ``scheduled`` : la programmation ne contourne pas l'approbation
  d'envoi. Alternative future : fenêtre d'envoi pré-autorisée portée par
  les claims de la preuve de création.
- Le ticket est une capacité de simulation (registre mémoire, jeton
  opaque) : le store jobs v2 n'expose ni l'acteur ni la clé scopée du
  job, donc l'appartenance ticket<->job ne peut pas être revérifiée
  durablement ici. Au branchement : ``peek`` acteur/clé scopée dans le
  store, ou claim portant l'acteur vérifié contre la ligne du job.
- ``SendNotDeparted`` est une assertion de l'implémentation sender
  (échec prouvé avant tout départ, ex. validation locale) : la
  simulation ne peut pas la vérifier. Tout doute = send_uncertain.
- Crash pendant ``sender`` (BaseException non interceptée) : le job
  reste ``sending``, la réouverture du store le passe en
  ``send_uncertain`` (reprise jobs v2), aucun renvoi automatique.
"""
from __future__ import annotations

import copy
import math
import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

from ..approval_chain_sim.chain import SCOPE, PreparedApproval
from ..approval_policy.policy import PolicyRefusal, resolve
from ..approval_verifier.verifier import (
    ApprovalVerificationError, ExpectedBinding,
)
from ..jobs_idempotence_v2.store import (
    JobIdempotenceError, request_hash, scoped_key_hash,
)
from ..jti_store_v2.store import JtiError

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_MAX_PROOF_CHARS = 16 * 1024
_REGISTERABLE = frozenset(
    {"prepared", "scheduled", "sending", "send_uncertain", "sent"})


class ClaimRefusal(Exception):
    """Refus fail-closed codé, avec l'étape qui a refusé.

    Ni la preuve, ni le jti, ni le jeton de ticket, ni un message
    d'exception du sender ne figurent dans le message.
    """

    def __init__(self, code: str, stage: str, message: str = ""):
        super().__init__(f"{stage}:{code}" + (f" {message}" if message else ""))
        self.code = code
        self.stage = stage


class SendNotDeparted(Exception):
    """Le sender affirme : rien n'est parti (échec avant départ prouvé).

    Seule cette exception autorise le retour ``prepared`` et un nouvel
    envoi ultérieur. À ne lever que si le départ est impossible
    (validation locale, refus avant tout appel externe).
    """


class SendUncertain(Exception):
    """Le sender ne sait pas si l'envoi est parti : send_uncertain."""


@dataclass(frozen=True)
class SendTicket:
    """Capacité d'envoi émise par ``register`` (registre de simulation).

    Le jeton est opaque et n'apparaît ni dans les résultats ni dans les
    traces. Un ticket forgé ou altéré est refusé : le registre fait foi.
    """

    token: str
    job_id: str
    project_id: str
    actor_id: str
    tool: str
    level: str
    binding_hash: str
    request_hash: str
    scoped_key: str


@dataclass(frozen=True)
class SendRequest:
    """Ce que le sender reçoit : ni preuve, ni jti, ni jeton de ticket.

    ``job_id`` + ``request_hash`` servent de clé de déduplication côté
    fournisseur au branchement (idempotence externe).
    """

    job_id: str
    project_id: str
    tool: str
    level: str
    binding_hash: str
    request_hash: str
    arguments: dict


@dataclass(frozen=True)
class SendResult:
    outcome: str  # sent | already_sent | send_failed_before_departure
    #               | send_uncertain | scheduled | reconciled_sent
    #               | reconciled_not_sent
    job: dict
    level: str
    binding_hash: str
    jti_fingerprint: Optional[str]  # empreinte HMAC seulement, jamais le jti
    trace: tuple[str, ...]


@dataclass
class _TicketRecord:
    ticket: SendTicket
    prepared: PreparedApproval


class ClaimSendSim:
    """Simulation mémoire/tmp. Stores, vérificateur et horloge injectés.

    À brancher sur les MÊMES stores que ``ApprovalChainSim`` (jti déjà
    consommé à la création, job ``prepared``). ``verifier=None`` =
    fail-closed dès qu'un niveau plan/enhanced est requis au claim.
    """

    def __init__(self, *, verifier: Any, jti_store: Any, job_store: Any,
                 clock: Callable[[], float]):
        if verifier is not None and \
                getattr(verifier, "_jti_consumer", None) is not None:
            # G4 (lot A1) : verify() peut être rejoué ; la consommation
            # est une étape explicite unique, ici comme à la création.
            raise ClaimRefusal("verifier_jti_consumer_forbidden", "init")
        if not callable(clock):
            raise ClaimRefusal("invalid_argument", "init", "clock requise")
        self._verifier = verifier
        self._jti = jti_store
        self._jobs = job_store
        self._clock = clock
        self._lock = threading.RLock()
        self._tickets: dict[str, _TicketRecord] = {}
        self._by_job: dict[str, str] = {}  # job_id -> token

    # -- émission du ticket ------------------------------------------------
    def register(self, prepared: PreparedApproval, job: Any) -> SendTicket:
        """Émet (ou retrouve) le ticket d'un job prepared/scheduled/…

        Vérifie la cohérence demande figée <-> job (projet, outil,
        request_hash) avant d'émettre : un ticket ne peut pas pointer
        vers le job d'une autre requête.
        """
        if not isinstance(prepared, PreparedApproval) \
                or not isinstance(job, Mapping):
            raise ClaimRefusal("invalid_argument", "register",
                               "PreparedApproval et job requis")
        job_id = job.get("job_id")
        if not isinstance(job_id, str) or not _ID_RE.match(job_id):
            raise ClaimRefusal("invalid_argument", "register",
                               "job_id invalide")
        # Demande figée forgée : re-dériver les empreintes (comme la
        # chaîne), ne jamais faire confiance aux champs transportés.
        try:
            coherent = isinstance(prepared.plan, Mapping) \
                and isinstance(prepared.plan.get("plan_id"), str) \
                and isinstance(prepared.arguments, Mapping) \
                and request_hash(prepared.tool, dict(prepared.arguments)) \
                    == prepared.request_hash \
                and scoped_key_hash(prepared.project_id, prepared.tool,
                                    prepared.actor_id,
                                    prepared.idempotency_key) \
                    == prepared.scoped_key
        except Exception:
            coherent = False
        if not coherent:
            raise ClaimRefusal("invalid_argument", "register",
                               "demande figée incohérente")
        with self._lock:
            current = self._status(job_id, "register")
            if current["status"] not in _REGISTERABLE:
                raise ClaimRefusal(
                    "invalid_transition", "register",
                    f"job {current['status']} : pas de route d'envoi")
            if current["project_id"] != prepared.project_id \
                    or current["tool"] != prepared.tool \
                    or current["request_hash"] != prepared.request_hash:
                raise ClaimRefusal("invalid_argument", "register",
                                   "job étranger à la demande figée")
            known = self._by_job.get(job_id)
            if known is not None:
                record = self._tickets[known]
                if record.ticket.scoped_key != prepared.scoped_key:
                    raise ClaimRefusal("invalid_argument", "register",
                                       "job déjà lié à une autre demande")
                return record.ticket
            ticket = SendTicket(
                token=uuid.uuid4().hex, job_id=job_id,
                project_id=prepared.project_id, actor_id=prepared.actor_id,
                tool=prepared.tool, level=prepared.level,
                binding_hash=prepared.binding_hash,
                request_hash=prepared.request_hash,
                scoped_key=prepared.scoped_key)
            self._tickets[ticket.token] = _TicketRecord(ticket, prepared)
            self._by_job[job_id] = ticket.token
            return ticket

    # -- programmation -------------------------------------------------------
    def schedule(self, ticket: SendTicket) -> SendResult:
        """prepared -> scheduled. Le claim ultérieur réévalue quand même."""
        with self._lock:
            record = self._record(ticket, "schedule")
            current = self._status(record.ticket.job_id, "schedule")
            if current["status"] != "prepared":
                raise ClaimRefusal("invalid_transition", "schedule",
                                   f"depuis {current['status']} interdit")
            job = self._transition(record, current["revision"],
                                   "scheduled", stage="schedule")
            return self._result("scheduled", record, job, None,
                                ["job:scheduled"])

    # -- envoi : claim approuvé puis sender, une seule fois ------------------
    def send(self, ticket: SendTicket, *, proof: Any = None,
             current_state: Any, sender: Any,
             expected_revision: Any = None) -> SendResult:
        if not callable(sender):
            raise ClaimRefusal("invalid_argument", "send",
                               "sender callable requis")
        if not isinstance(current_state, Mapping):
            raise ClaimRefusal("invalid_argument", "send",
                               "current_state requis (réévaluation)")
        if expected_revision is not None and (
                isinstance(expected_revision, bool)
                or not isinstance(expected_revision, int)
                or expected_revision < 0):
            raise ClaimRefusal("invalid_argument", "send",
                               "expected_revision entier >= 0 requis")
        with self._lock:
            claimed = self._claim_locked(ticket, proof, current_state,
                                         expected_revision)
            if isinstance(claimed, SendResult):  # already_sent : aucun envoi
                return claimed
            record, claim_job, fingerprint, trace = claimed
        # Sender HORS verrou de simulation : le claim CAS (sending) est
        # le garde anti-double-envoi, pas le verrou. Un second send
        # concurrent voit sending/sent et refuse sans appeler le sender.
        request = SendRequest(
            job_id=record.ticket.job_id,
            project_id=record.ticket.project_id, tool=record.ticket.tool,
            level=record.ticket.level,
            binding_hash=record.ticket.binding_hash,
            request_hash=record.ticket.request_hash,
            arguments=copy.deepcopy(dict(record.prepared.arguments)))
        try:
            publish_id = sender(request)
        except SendNotDeparted:
            return self._finalize(record, claim_job, fingerprint, trace,
                                  outcome="send_failed_before_departure",
                                  new_status="prepared",
                                  error_code="send_failed_before_departure")
        except Exception:
            # SendUncertain ou inconnu : l'envoi a pu partir. Le message
            # d'exception n'est jamais propagé (secret possible).
            return self._finalize(record, claim_job, fingerprint, trace,
                                  outcome="send_uncertain",
                                  new_status="send_uncertain",
                                  error_code="send_uncertain")
        if not isinstance(publish_id, str) or not _ID_RE.match(publish_id):
            # Parti sans identifiant confirmable = incertain, pas un échec.
            return self._finalize(record, claim_job, fingerprint, trace,
                                  outcome="send_uncertain",
                                  new_status="send_uncertain",
                                  error_code="send_uncertain")
        return self._finalize(record, claim_job, fingerprint, trace,
                              outcome="sent", new_status="sent",
                              publish_id=publish_id)

    def _claim_locked(self, ticket: SendTicket, proof: Any,
                      current_state: Mapping,
                      expected_revision: Optional[int]):
        record = self._record(ticket, "claim")
        t = record.ticket
        p = record.prepared
        trace = [f"claim:level:{t.level}"]

        # Pré-contrôle d'état AVANT réévaluation/preuve : aucun refus
        # prévisible ne brûle la preuve fraîche, aucun renvoi depuis
        # sent/send_uncertain/sending.
        current = self._status(t.job_id, "claim_precheck")
        status = current["status"]
        if status == "sent":
            return self._result("already_sent", record, current, None,
                                trace + ["job:already_sent"])
        if status == "send_uncertain":
            raise ClaimRefusal("send_uncertain_no_resend", "claim_precheck",
                               "réconciliation explicite requise")
        if status == "sending":
            raise ClaimRefusal("claim_in_progress", "claim_precheck")
        if status not in ("prepared", "scheduled"):
            raise ClaimRefusal("invalid_transition", "claim_precheck",
                               f"depuis {status} interdit")
        if expected_revision is not None \
                and expected_revision != current["revision"]:
            raise ClaimRefusal("stale_state", "claim_precheck",
                               "révision périmée, rien envoyé")
        trace.append(f"job:{status}")

        # Réévaluation approbation AU CLAIM sur l'état courant : un état
        # changé depuis l'approbation de création refuse sans brûler la
        # preuve d'envoi et sans toucher au job.
        try:
            fresh = resolve(p.tool, p.arguments, current_state, p.plan)
        except PolicyRefusal as exc:
            raise ClaimRefusal(exc.code, "policy_reevaluation_at_claim") \
                from None
        if fresh.level != t.level:
            raise ClaimRefusal("level_changed_on_reevaluation",
                               "policy_reevaluation_at_claim")
        if fresh.binding_hash != t.binding_hash:
            raise ClaimRefusal("binding_hash_changed",
                               "policy_reevaluation_at_claim")
        trace.append("policy:reevaluated_at_claim")

        fingerprint = None
        if t.level == "none":
            if proof is not None:
                raise ClaimRefusal("proof_not_required_for_none_level",
                                   "proof")
        else:
            fingerprint = self._verify_and_consume(record, proof, trace)

        # Claim CAS : approval_level_now/plan_approved_now dérivés de la
        # réévaluation + preuve consommée, jamais de l'appelant. Si le
        # CAS perd une course inter-instance, la preuve reste brûlée :
        # direction sûre, nouvelle approbation requise.
        try:
            claim_job = self._jobs.claim_send(
                t.job_id, expected_revision=current["revision"],
                approval_level_now=fresh.level,
                plan_approved_now=fresh.level != "none")
        except JobIdempotenceError as exc:
            raise ClaimRefusal(exc.code, "claim") from None
        trace.append("job:claim_send:sending")
        return record, claim_job, fingerprint, trace

    def _verify_and_consume(self, record: _TicketRecord, proof: Any,
                            trace: list[str]) -> str:
        t = record.ticket
        p = record.prepared
        if not isinstance(proof, str) or not proof:
            raise ClaimRefusal("approval_proof_required", "proof")
        if len(proof) > _MAX_PROOF_CHARS:
            raise ClaimRefusal("approval_unverified", "proof",
                               "preuve trop volumineuse")
        if self._verifier is None:
            raise ClaimRefusal("approval_unverified", "proof",
                               "aucun vérificateur configuré")
        expected = ExpectedBinding(
            plan_id=p.plan_id, plan_hash=t.binding_hash,
            project_id=t.project_id, tool=t.tool,
            approval_level=t.level, actor_id=t.actor_id, scope=SCOPE)
        try:
            verified = self._verifier.verify(proof, expected)
        except ApprovalVerificationError as exc:
            raise ClaimRefusal(exc.code, "proof") from None
        trace.append("proof:verified_at_claim")

        raw_now = self._clock()
        if isinstance(raw_now, bool) \
                or not isinstance(raw_now, (int, float)) \
                or not math.isfinite(raw_now):
            raise ClaimRefusal("approval_unverified", "proof",
                               "horloge invalide")
        now = int(raw_now)
        claims = verified.claims
        if not isinstance(claims, Mapping) or not all(
                k in claims for k in ("sid", "iat", "exp")):
            raise ClaimRefusal("approval_unverified", "proof",
                               "claims incomplets")
        try:
            binding = self._jti.binding_fingerprint(
                scope=SCOPE, plan_id=p.plan_id, plan_hash=t.binding_hash,
                project_id=t.project_id, tool=t.tool,
                approval_level=t.level, actor_id=t.actor_id)
            receipt = self._jti.consume(
                verified.jti, scope=SCOPE, binding=binding,
                sub=verified.sub, sid=claims["sid"], iat=claims["iat"],
                exp=claims["exp"], now=now, signature_verified=True)
        except JtiError as exc:
            # Inclut approval_replay : preuve de création réutilisée ou
            # preuve d'envoi déjà consommée.
            raise ClaimRefusal(exc.code, "jti") from None
        trace.append("jti:consumed_at_claim")
        try:
            self._jti.verify_consumed(verified.jti, binding=binding, now=now)
        except JtiError as exc:
            raise ClaimRefusal(exc.code, "jti_verify") from None
        trace.append("jti:verified_consumed")
        return receipt.jti_fingerprint

    def _finalize(self, record: _TicketRecord, claim_job: dict,
                  fingerprint: Optional[str], trace: list[str], *,
                  outcome: str, new_status: str,
                  publish_id: Optional[str] = None,
                  error_code: Optional[str] = None) -> SendResult:
        with self._lock:
            job = self._transition(record, claim_job["revision"],
                                   new_status, stage="finalize",
                                   publish_id=publish_id,
                                   error_code=error_code)
            return self._result(outcome, record, job, fingerprint,
                                trace + [f"job:{new_status}"])

    # -- réconciliation explicite (seule sortie de send_uncertain) -----------
    def reconcile(self, ticket: SendTicket, *, outcome: Any,
                  publish_id: Any = None) -> SendResult:
        """send_uncertain -> sent (confirmé parti) ou prepared (confirmé
        non parti). Assertion opérateur explicite, jamais automatique ;
        au branchement, authentification + journal d'audit requis."""
        if outcome not in ("confirmed_sent", "confirmed_not_sent"):
            raise ClaimRefusal("invalid_argument", "reconcile",
                               "outcome confirmed_sent|confirmed_not_sent")
        if outcome == "confirmed_sent" and (
                not isinstance(publish_id, str)
                or not _ID_RE.match(publish_id)):
            raise ClaimRefusal("invalid_argument", "reconcile",
                               "publish_id confirmé requis")
        if outcome == "confirmed_not_sent" and publish_id is not None:
            raise ClaimRefusal("invalid_argument", "reconcile",
                               "publish_id interdit si non parti")
        with self._lock:
            record = self._record(ticket, "reconcile")
            current = self._status(record.ticket.job_id, "reconcile")
            if current["status"] != "send_uncertain":
                raise ClaimRefusal("invalid_transition", "reconcile",
                                   f"depuis {current['status']} interdit")
            if outcome == "confirmed_sent":
                job = self._transition(record, current["revision"], "sent",
                                       stage="reconcile",
                                       publish_id=publish_id)
                return self._result("reconciled_sent", record, job, None,
                                    ["job:send_uncertain",
                                     "reconcile:confirmed_sent", "job:sent"])
            job = self._transition(record, current["revision"], "prepared",
                                   stage="reconcile")
            return self._result("reconciled_not_sent", record, job, None,
                                ["job:send_uncertain",
                                 "reconcile:confirmed_not_sent",
                                 "job:prepared"])

    # -- interne ---------------------------------------------------------------
    def _record(self, ticket: Any, stage: str) -> _TicketRecord:
        if not isinstance(ticket, SendTicket):
            raise ClaimRefusal("invalid_argument", stage,
                               "SendTicket requis")
        record = self._tickets.get(ticket.token)
        if record is None or record.ticket != ticket:
            # Ticket forgé, altéré, ou émis par une autre simulation
            # (ex. avant redémarrage) : aucun claim, aucune sonde d'état.
            raise ClaimRefusal("unknown_send_ticket", stage)
        return record

    def _status(self, job_id: str, stage: str) -> dict:
        try:
            return self._jobs.status(job_id)
        except JobIdempotenceError as exc:
            raise ClaimRefusal(exc.code, stage) from None

    def _transition(self, record: _TicketRecord, revision: int,
                    new_status: str, *, stage: str,
                    publish_id: Optional[str] = None,
                    error_code: Optional[str] = None) -> dict:
        try:
            return self._jobs.transition(
                record.ticket.job_id, expected_revision=revision,
                new_status=new_status, publish_id=publish_id,
                error_code=error_code)
        except JobIdempotenceError as exc:
            raise ClaimRefusal(exc.code, stage) from None

    @staticmethod
    def _result(outcome: str, record: _TicketRecord, job: dict,
                fingerprint: Optional[str], trace: list[str]) -> SendResult:
        return SendResult(outcome=outcome, job=job,
                          level=record.ticket.level,
                          binding_hash=record.ticket.binding_hash,
                          jti_fingerprint=fingerprint, trace=tuple(trace))

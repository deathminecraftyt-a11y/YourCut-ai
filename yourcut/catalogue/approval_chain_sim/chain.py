"""Prototype — chaîne d'approbation intégrée SIMULÉE (non câblée).

Enchaîne, en mémoire/tmp uniquement, les prototypes catalogue existants :

    policy.resolve (niveau + binding_hash)
      -> rejeu idempotent connu (avant tout refus d'approbation, jobs v2 §6)
      -> réévaluation policy sur l'état COURANT (état changé = refus)
      -> vérification de la preuve Ed25519 (approval_verifier, injecté)
      -> consommation jti v2 (usage unique, durable si store durable)
      -> re-contrôle verify_consumed
      -> création du job idempotent v2 (plan_approved seulement ici)

Aucun mint ici : ce module ne signe rien, ne connaît aucune clé privée,
aucun issuer de test. La preuve arrive de l'extérieur ; en test, seul le
double étiqueté ``approval_verifier/tests/fixtures_test_only.py`` la
fabrique. Aucun câblage produit : rien dans ``yourcut/mcp`` ou
``yourcut/export`` n'importe ce package.

Décisions de simulation (à trancher au branchement, voir le document) :
- ``plan_hash`` des claims = ``binding_hash`` policy (lie outil + niveau
  + arguments + état + plan + version) : une preuve pour un autre hash
  est refusée par la liaison du vérificateur.
- Scope unique ``yourcut.mcp.write_path.approve`` même pour
  ``publish_create`` (approbation de plan) ; le scope publish séparé
  reste le lot B.
- ``jti_consumer`` du vérificateur interdit (plan lot A1, G4) : verify
  peut être rejoué, la consommation est une étape explicite unique.
- L'index de rejeu (clé scopée -> job) est en mémoire de la simulation :
  après redémarrage, un rejeu même preuve échoue fermé
  (``approval_replay``) au lieu de dupliquer ; une preuve fraîche sur la
  même clé retrouve le job existant via le store jobs. Le branchement
  réel exige un ``peek`` par clé scopée dans le store jobs.
- Brûler le jti AVANT créer le job : si la création échoue ensuite, la
  direction est sûre (nouvelle approbation requise), jamais un job sans
  approbation consommée. Les pré-contrôles job tournent avant la
  consommation pour ne pas brûler sur un refus prévisible.
"""
from __future__ import annotations

import copy
import math
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

from ..approval_policy.policy import Decision, PolicyRefusal, resolve
from ..approval_verifier.verifier import (
    ApprovalVerificationError, ExpectedBinding,
)
from ..jobs_idempotence_v2.store import (
    JobIdempotenceError, canonical_json, request_hash, scoped_key_hash,
)
from ..jti_store_v2.store import JtiError

SCOPE = "yourcut.mcp.write_path.approve"
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
# Miroir du pré-contrôle jobs v2 (champs chemin/secret au 1er niveau),
# appliqué AVANT consommation du jti.
_FORBIDDEN_PARAM_KEYS = frozenset(
    {"path", "paths", "absolute_path", "file_path", "url", "api_key",
     "token", "secret", "password", "credential"})
_MAX_PARAMS_BYTES = 64 * 1024
_MAX_PROOF_CHARS = 16 * 1024


class ChainRefusal(Exception):
    """Refus fail-closed codé, avec l'étape qui a refusé.

    Ni la preuve, ni le jti, ni un secret ne figurent dans le message.
    """

    def __init__(self, code: str, stage: str, message: str = ""):
        super().__init__(f"{stage}:{code}" + (f" {message}" if message else ""))
        self.code = code
        self.stage = stage


@dataclass(frozen=True)
class PreparedApproval:
    """Demande figée après résolution policy (avant preuve)."""

    decision: Decision
    project_id: str
    actor_id: str
    arguments: dict
    state: dict
    plan: dict
    idempotency_key: str
    mode: str
    request_hash: str
    scoped_key: str  # empreinte scopée, jamais la clé brute en journal

    @property
    def tool(self) -> str:
        return self.decision.tool

    @property
    def level(self) -> str:
        return self.decision.level

    @property
    def binding_hash(self) -> str:
        return self.decision.binding_hash

    @property
    def plan_id(self) -> str:
        return self.plan["plan_id"]


@dataclass(frozen=True)
class ChainResult:
    level: str
    binding_hash: str
    job: dict
    replayed: bool
    jti_fingerprint: Optional[str]  # empreinte HMAC seulement, jamais le jti
    trace: tuple[str, ...]


def _check_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise ChainRefusal("invalid_argument", "prepare",
                           f"{name} invalide")
    return value


class ApprovalChainSim:
    """Simulation mémoire/tmp. Stores et vérificateur injectés.

    ``verifier=None`` = fail-closed dès qu'un niveau plan/enhanced est
    requis (comportement production actuel sans lot C) ; le niveau
    ``none`` reste exécutable. ``clock`` injectée pour les tests.
    """

    def __init__(self, *, verifier: Any, jti_store: Any, job_store: Any,
                 clock: Callable[[], float]):
        if verifier is not None and \
                getattr(verifier, "_jti_consumer", None) is not None:
            # G4 : verify() peut être appelé deux fois ; consommer dans
            # verify brûlerait le jti avant l'exécution.
            raise ChainRefusal("verifier_jti_consumer_forbidden", "init")
        if not callable(clock):
            raise ChainRefusal("invalid_argument", "init", "clock requise")
        self._verifier = verifier
        self._jti = jti_store
        self._jobs = job_store
        self._clock = clock
        self._lock = threading.RLock()
        # scoped_key -> (request_hash, job_id) ; mémoire de simulation.
        self._replay_index: dict[str, tuple[str, str]] = {}

    # -- étape 1 : policy ------------------------------------------------
    def prepare(self, tool: Any, arguments: Any, state: Any, plan: Any,
                *, project_id: Any, actor_id: Any,
                idempotency_key: Any, mode: str = "job") -> PreparedApproval:
        project_id = _check_id("project_id", project_id)
        actor_id = _check_id("actor_id", actor_id)
        if not isinstance(idempotency_key, str) \
                or not 1 <= len(idempotency_key) <= 256:
            raise ChainRefusal("invalid_argument", "prepare",
                               "idempotency_key 1..256 requise")
        if mode not in ("job", "publish"):
            raise ChainRefusal("invalid_argument", "prepare", "mode job|publish")
        try:
            decision = resolve(tool, arguments, state, plan)
        except PolicyRefusal as exc:
            raise ChainRefusal(exc.code, "policy") from None
        # Copies profondes : muter les dicts de l'appelant après prepare
        # ne doit ni changer la demande figée ni son hash.
        args_c = copy.deepcopy(dict(arguments))
        return PreparedApproval(
            decision=decision, project_id=project_id, actor_id=actor_id,
            arguments=args_c, state=copy.deepcopy(dict(state)),
            plan=copy.deepcopy(dict(plan)),
            idempotency_key=idempotency_key, mode=mode,
            request_hash=request_hash(decision.tool, args_c),
            scoped_key=scoped_key_hash(project_id, decision.tool, actor_id,
                                       idempotency_key))

    # -- étapes 2..6 : rejeu, réévaluation, preuve, jti, job -------------
    def execute(self, prepared: PreparedApproval, *,
                proof: Any = None, current_state: Any) -> ChainResult:
        if not isinstance(prepared, PreparedApproval):
            raise ChainRefusal("invalid_argument", "execute",
                               "PreparedApproval requise")
        if not isinstance(current_state, Mapping):
            raise ChainRefusal("invalid_argument", "execute",
                               "current_state requis (réévaluation)")
        # PreparedApproval forgé à la main : re-dériver les empreintes,
        # ne jamais faire confiance aux champs transportés (IDOR rejeu).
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
            raise ChainRefusal("invalid_argument", "execute",
                               "demande figée incohérente")
        with self._lock:
            return self._execute_locked(prepared, proof, current_state)

    def run(self, tool: Any, arguments: Any, state: Any, plan: Any, *,
            proof: Any = None, current_state: Any = None,
            **prepare_kw: Any) -> ChainResult:
        prepared = self.prepare(tool, arguments, state, plan, **prepare_kw)
        return self.execute(
            prepared, proof=proof,
            current_state=state if current_state is None else current_state)

    def _execute_locked(self, p: PreparedApproval, proof: Any,
                        current_state: Mapping) -> ChainResult:
        trace = [f"policy:{p.level}"]

        # Rejeu/conflit AVANT refus d'approbation (jobs v2) : même clé
        # scopée + même requête = job existant, sans re-vérifier la
        # preuve ni re-consommer le jti ; requête différente = conflit,
        # preuve non brûlée. Le scope inclut projet+outil+acteur : un
        # autre acteur ne peut ni rejouer ni sonder.
        known = self._replay_index.get(p.scoped_key)
        if known is not None:
            known_hash, job_id = known
            if known_hash != p.request_hash:
                raise ChainRefusal("idempotency_conflict", "job_replay")
            try:
                job = dict(self._jobs.status(job_id), replayed=True)
            except JobIdempotenceError as exc:
                raise ChainRefusal(exc.code, "job_replay") from None
            return ChainResult(p.level, p.binding_hash, job, True, None,
                               tuple(trace + ["job:replayed"]))

        # Réévaluation sur l'état courant, AVANT preuve/jti : un état
        # changé refuse sans brûler le jti (la preuve reste liée à
        # l'ancien hash ; si l'état revient, elle redevient utilisable
        # dans sa fenêtre, sinon nouvelle approbation).
        try:
            fresh = resolve(p.tool, p.arguments, current_state, p.plan)
        except PolicyRefusal as exc:
            raise ChainRefusal(exc.code, "policy_reevaluation") from None
        if fresh.level != p.level:
            raise ChainRefusal("level_changed_on_reevaluation",
                               "policy_reevaluation")
        if fresh.binding_hash != p.binding_hash:
            raise ChainRefusal("binding_hash_changed", "policy_reevaluation")
        trace.append("policy:reevaluated")

        if p.level == "none":
            if proof is not None:
                raise ChainRefusal("proof_not_required_for_none_level",
                                   "proof")
            job = self._start_job(p, plan_approved=False, trace=trace)
            return ChainResult(p.level, p.binding_hash, job,
                               bool(job["replayed"]), None, tuple(trace))

        # Preuve obligatoire et vérifiée contre la liaison exacte.
        if not isinstance(proof, str) or not proof:
            raise ChainRefusal("approval_proof_required", "proof")
        if len(proof) > _MAX_PROOF_CHARS:
            raise ChainRefusal("approval_unverified", "proof",
                               "preuve trop volumineuse")
        if self._verifier is None:
            raise ChainRefusal("approval_unverified", "proof",
                               "aucun vérificateur configuré")
        expected = ExpectedBinding(
            plan_id=p.plan_id, plan_hash=p.binding_hash,
            project_id=p.project_id, tool=p.tool,
            approval_level=p.level, actor_id=p.actor_id, scope=SCOPE)
        try:
            verified = self._verifier.verify(proof, expected)
        except ApprovalVerificationError as exc:
            raise ChainRefusal(exc.code, "proof") from None
        trace.append("proof:verified")

        self._precheck_job_params(p)  # refus prévisible avant de brûler

        raw_now = self._clock()
        if isinstance(raw_now, bool) or not isinstance(raw_now, (int, float)) \
                or not math.isfinite(raw_now):
            raise ChainRefusal("approval_unverified", "proof",
                               "horloge invalide")
        now = int(raw_now)
        claims = verified.claims
        if not isinstance(claims, Mapping) or not all(
                k in claims for k in ("sid", "iat", "exp")):
            raise ChainRefusal("approval_unverified", "proof",
                               "claims incomplets")
        try:
            binding = self._jti.binding_fingerprint(
                scope=SCOPE, plan_id=p.plan_id, plan_hash=p.binding_hash,
                project_id=p.project_id, tool=p.tool,
                approval_level=p.level, actor_id=p.actor_id)
            receipt = self._jti.consume(
                verified.jti, scope=SCOPE, binding=binding,
                sub=verified.sub, sid=claims["sid"], iat=claims["iat"],
                exp=claims["exp"], now=now, signature_verified=True)
        except JtiError as exc:
            raise ChainRefusal(exc.code, "jti") from None
        trace.append("jti:consumed")

        # Re-contrôle avant création (révocation entre les deux, F6).
        try:
            self._jti.verify_consumed(verified.jti, binding=binding, now=now)
        except JtiError as exc:
            raise ChainRefusal(exc.code, "jti_verify") from None
        trace.append("jti:verified_consumed")

        job = self._start_job(p, plan_approved=True, trace=trace)
        return ChainResult(p.level, p.binding_hash, job,
                           bool(job["replayed"]),
                           receipt.jti_fingerprint, tuple(trace))

    def _precheck_job_params(self, p: PreparedApproval) -> None:
        if any(isinstance(k, str) and k.lower() in _FORBIDDEN_PARAM_KEYS
               for k in p.arguments):
            raise ChainRefusal("invalid_argument", "job_precheck",
                               "champ chemin/secret interdit")
        try:
            size = len(canonical_json(p.arguments))
        except (TypeError, ValueError):
            raise ChainRefusal("invalid_argument", "job_precheck",
                               "arguments non canoniques") from None
        if size > _MAX_PARAMS_BYTES:
            raise ChainRefusal("invalid_argument", "job_precheck",
                               "arguments trop volumineux")

    def _start_job(self, p: PreparedApproval, *, plan_approved: bool,
                   trace: list[str]) -> dict:
        try:
            job = self._jobs.start(
                project_id=p.project_id, tool=p.tool, actor_id=p.actor_id,
                idempotency_key=p.idempotency_key, params_clean=p.arguments,
                approval_level=p.level, plan_approved=plan_approved,
                mode=p.mode)
        except JobIdempotenceError as exc:
            # Après consommation jti, ce refus laisse le jti brûlé :
            # direction sûre, nouvelle approbation requise.
            raise ChainRefusal(exc.code, "job") from None
        self._replay_index[p.scoped_key] = (p.request_hash, job["job_id"])
        trace.append("job:replayed" if job["replayed"] else "job:created")
        return job

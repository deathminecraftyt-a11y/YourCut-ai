"""Simulation G4 — récupération d'un plan coincé après expiration de preuve.

Prototype isolé, aucun câblage produit, aucun mint : ce module ne fabrique
jamais de preuve. Il reçoit des preuves opaques et un vérificateur injecté
(pur : il ne consomme aucun nonce/jti, cf. G4 « jti non câblé », le burn
appartient à ce registre, comme le nonce appartient à WritePath).

Contexte (``plan-corrections-qa-a1.md`` §4/G4, revérifié sur l'arbre) :
``agent_loop._ingest_plan_approval`` ne ré-ingère que si
``wp.approval_status(plan_id) is None`` et ``write_path.apply`` re-vérifie
la preuve stockée (``exp`` inclus). Preuve expirée entre approbation et
apply, plan encore valide : apply refusé, redépôt d'une preuve fraîche
inutile, plan coincé jusqu'à sa propre expiration (borné, fail-closed,
mais contraire à « nouvelle assertion sur le même plan »).

Deux modèles côte à côte :

- ``LegacyPlanGate`` : reproduction du comportement actuel (coincé).
- ``PlanApprovalRecovery`` : option G4(a) — remplacement d'une approbation
  expirée (ou clé révoquée/rotée, même famille) par une preuve fraîche de
  binding identique, sans rejeu : le nonce supplanté reste brûlé, le
  nouveau n'est brûlé qu'après vérification réussie (non-burn sur refus,
  leçon G2), et l'apply reste idempotent (rejeu avant contrôle
  d'approbation, leçon ``jobs-idempotence-v2.md``).

Option G4(b) intégrée comme limite annoncée : quand le remplacement est
impossible (plan expiré, plafond atteint, approbateur différent, preuve
encore valide…), chaque refus porte un ``next_step_fr`` chiffré — jamais
un coincé silencieux. Le remplacement ne prolonge jamais le plan :
``exp`` de la preuve ≤ expiration du plan, TTL preuve ≤ 600 s,
plafond ``MAX_REPLACEMENTS`` remplacements par plan.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

MAX_PROOF_TTL_S = 600
MAX_REPLACEMENTS = 3

# Codes de rejet du vérificateur injecté (contrat, pas d'exception libre).
VERIFIER_REJECTIONS = ("expired", "key_revoked", "invalid")


class ProofRejected(Exception):
    """Rejet du vérificateur injecté : ``expired`` | ``key_revoked`` | ``invalid``."""

    def __init__(self, code: str) -> None:
        if code not in VERIFIER_REJECTIONS:
            code = "invalid"
        super().__init__(code)
        self.code = code


class SimError(Exception):
    """Refus codé, toujours accompagné de la limite/route annoncée en français."""

    def __init__(self, code: str, message_fr: str, next_step_fr: str,
                 **details: Any) -> None:
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr
        self.next_step_fr = next_step_fr
        self.details = details


# Vérificateur injecté : (preuve opaque, binding attendu, now) -> claims.
# Pur et sans effet de bord : aucun burn, aucune consommation de jti.
Verifier = Callable[[str, Mapping[str, Any], int], Mapping[str, Any]]

_BINDING_FIELDS = ("plan_id", "plan_hash", "project_id",
                   "approver_id", "approval_level", "tool")


@dataclass(frozen=True)
class PlanBinding:
    plan_id: str
    plan_hash: str
    project_id: str
    approver_id: str
    approval_level: str
    tool: Optional[str]
    plan_expires_at: int  # epoch s ; borne dure, jamais prolongée

    def as_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in _BINDING_FIELDS}


@dataclass
class _ApprovalRecord:
    proof: str  # mémoire seulement ; jamais journalisée
    nonce: str
    proof_exp: int
    generation: int
    ingested_at: int


def _validate_claims(claims: Mapping[str, Any], binding: PlanBinding,
                     now: int) -> tuple[str, int]:
    """Binding + fenêtre temporelle, revérifiés ici (défense en profondeur).

    Rend ``(nonce, exp)``. Lève ``SimError`` sans rien brûler : les claims
    d'une preuve refusée ne sont pas de confiance.
    """
    limit = (f"Limite : preuve liée au même plan/projet/approbateur/niveau/"
             f"outil, TTL ≤ {MAX_PROOF_TTL_S} s, expiration au plus tard à "
             f"celle du plan ({binding.plan_expires_at}).")
    if not isinstance(claims, Mapping):
        raise SimError("approval_unverified", "Claims illisibles : refus.", limit)
    for name in _BINDING_FIELDS:
        if claims.get(name) != getattr(binding, name):
            raise SimError(
                "approval_unverified",
                f"Preuve liée à un autre {name} : refus, rien consommé.",
                limit, field=name)
    nonce, iat, exp = claims.get("nonce"), claims.get("iat"), claims.get("exp")
    if (not isinstance(nonce, str) or not 8 <= len(nonce) <= 128
            or isinstance(iat, bool) or not isinstance(iat, int)
            or isinstance(exp, bool) or not isinstance(exp, int)):
        raise SimError("approval_unverified",
                       "Nonce ou fenêtre temporelle malformés : refus.", limit)
    if exp <= now:
        raise SimError(
            "approval_proof_expired",
            "Preuve déjà expirée à la présentation : refus, nonce non brûlé.",
            "Demander une nouvelle assertion sur le même plan avant "
            f"{binding.plan_expires_at} ; passé ce délai, nouveau plan.",
            proof_exp=exp, plan_expires_at=binding.plan_expires_at)
    if iat > now or exp - iat > MAX_PROOF_TTL_S or exp > binding.plan_expires_at:
        raise SimError(
            "approval_unverified",
            "Fenêtre de preuve hors bornes (TTL ou au-delà du plan) : refus.",
            limit, proof_exp=exp, plan_expires_at=binding.plan_expires_at)
    return nonce, exp


def _verify_new_proof(verifier: Verifier, proof: str, binding: PlanBinding,
                      now: int) -> tuple[str, int]:
    """Vérifie une preuve fraîche ; tout refus est sans burn (G2)."""
    try:
        claims = verifier(proof, binding.as_dict(), now)
    except ProofRejected as exc:
        if exc.code == "expired":
            raise SimError(
                "approval_proof_expired",
                "Preuve expirée selon le vérificateur : refus, nonce non brûlé.",
                "Demander une nouvelle assertion sur le même plan avant "
                f"{binding.plan_expires_at} ; passé ce délai, nouveau plan.",
                plan_expires_at=binding.plan_expires_at) from exc
        raise SimError(
            "approval_unverified",
            f"Preuve rejetée par le vérificateur ({exc.code}) : refus, "
            "nonce non brûlé.",
            "Présenter une preuve valide du même approbateur ; le plan "
            f"reste récupérable jusqu'à {binding.plan_expires_at}.",
            verifier_code=exc.code) from exc
    except Exception as exc:  # vérificateur en échec = fail-closed
        raise SimError(
            "approval_unverified",
            "Vérificateur indisponible : refus fail-closed, rien consommé.",
            "Réessayer la même preuve une fois le vérificateur rétabli ; "
            f"le plan reste récupérable jusqu'à {binding.plan_expires_at}.",
        ) from exc
    return _validate_claims(claims, binding, now)


class _Base:
    """État commun : plan, approbation courante, nonces brûlés, journal."""

    def __init__(self, binding: PlanBinding, verifier: Verifier, *,
                 burned_registry: Optional[dict[str, tuple[str, int]]] = None
                 ) -> None:
        self.binding = binding
        self._verifier = verifier
        self._lock = threading.RLock()
        self._record: Optional[_ApprovalRecord] = None
        # nonce -> (plan_id, génération) ; un nonce brûlé ne renaît jamais,
        # même supplanté, même présenté sur un autre plan.
        # Partageable entre plans : le set de nonces WritePath est global
        # à l'instance, pas par plan.
        self._burned = burned_registry if burned_registry is not None else {}
        self._journal: list[dict[str, Any]] = []
        self._consumed = False
        self._committed: dict[str, dict[str, Any]] = {}

    # -- lectures ------------------------------------------------------
    @property
    def journal(self) -> list[dict[str, Any]]:
        return [dict(event) for event in self._journal]

    def burned_nonces(self) -> frozenset[str]:
        return frozenset(self._burned)

    def approval_status(self) -> Optional[dict[str, Any]]:
        """Équivalent ``wp.approval_status`` : non-None dès l'ingestion."""
        if self._record is None:
            return None
        return {"plan_id": self.binding.plan_id,
                "nonce": self._record.nonce,
                "proof_exp": self._record.proof_exp,
                "generation": self._record.generation}

    # -- ingestion initiale ---------------------------------------------
    def approve_initial(self, proof: str, now: int) -> dict[str, Any]:
        with self._lock:
            self._check_plan_alive(now)
            if self._record is not None:
                raise SimError(
                    "approval_exists",
                    "Approbation déjà ingérée pour ce plan.",
                    self._limit_fr(now))
            nonce, exp = _verify_new_proof(
                self._verifier, proof, self.binding, now)
            self._check_nonce_fresh(nonce)
            self._record = _ApprovalRecord(proof, nonce, exp, 0, now)
            self._burned[nonce] = (self.binding.plan_id, 0)
            self._journal.append({
                "kind": "plan_approved", "plan_id": self.binding.plan_id,
                "nonce": nonce, "proof_exp": exp, "generation": 0, "at": now})
            return self.approval_status()  # type: ignore[return-value]

    # -- apply idempotent -------------------------------------------------
    def apply(self, now: int, *, idempotency_key: str,
              operations_hash: str) -> dict[str, Any]:
        """Rejeu avant approbation (jobs v2) ; refus sans rien consommer."""
        with self._lock:
            committed = self._committed.get(idempotency_key)
            if committed is not None:
                if committed["operations_hash"] != operations_hash:
                    raise SimError(
                        "idempotency_conflict",
                        "Même clé d'idempotence, opérations différentes.",
                        "Réutiliser la clé avec les mêmes opérations, ou "
                        "une nouvelle clé pour un nouvel apply.")
                result = dict(committed)
                result["replayed"] = True
                return result
            if self._consumed:
                raise SimError(
                    "plan_consumed", "Plan déjà appliqué.",
                    "Présenter un nouveau plan ; l'ancien ne se rejoue pas "
                    "sous une autre clé.")
            self._check_plan_alive(now)
            record = self._record
            if record is None:
                raise SimError(
                    "plan_not_approved", "Aucune approbation ingérée.",
                    "Obtenir l'approbation du plan exact, puis réappliquer "
                    "avec la même clé : le refus ne la brûle pas.")
            state = self._record_state(record, now)
            if state != "valid":
                # Rien consommé, clé d'idempotence intacte : le même apply
                # réussira après récupération (ou échouera annoncé).
                raise SimError(
                    "approval_proof_expired" if state == "expired"
                    else "approval_unverified",
                    f"Approbation ingérée inutilisable ({state}) : "
                    "apply refusé, rien modifié.",
                    self._limit_fr(now, state=state),
                    state=state, proof_exp=record.proof_exp,
                    plan_expires_at=self.binding.plan_expires_at)
            # Re-vérification authentifiée de la preuve stockée, comme
            # write_path.apply ; son nonce est déjà brûlé par elle-même,
            # ce n'est pas un rejeu (exemption du détenteur courant).
            _verify_new_proof(self._verifier, record.proof, self.binding, now)
            self._consumed = True
            result = {"plan_id": self.binding.plan_id,
                      "operations_hash": operations_hash,
                      "generation": record.generation,
                      "nonce": record.nonce, "replayed": False,
                      "applied_at": now}
            self._committed[idempotency_key] = dict(result)
            self._journal.append({
                "kind": "timeline_apply", "plan_id": self.binding.plan_id,
                "nonce": record.nonce, "generation": record.generation,
                "at": now})
            return result

    # -- internes ---------------------------------------------------------
    def _record_state(self, record: _ApprovalRecord, now: int) -> str:
        """valid | expired | key_revoked | invalid, sans effet de bord."""
        if now >= record.proof_exp:
            return "expired"
        try:
            claims = self._verifier(record.proof, self.binding.as_dict(), now)
            _validate_claims(claims, self.binding, now)
        except ProofRejected as exc:
            return exc.code  # expired | key_revoked | invalid
        except SimError:
            return "invalid"
        except Exception:
            return "invalid"
        return "valid"

    def _check_plan_alive(self, now: int) -> None:
        if now >= self.binding.plan_expires_at:
            raise SimError(
                "plan_expired", "Plan expiré : récupération impossible.",
                "Limite annoncée : le remplacement ne prolonge jamais le "
                "plan. Refaire un aperçu et obtenir une nouvelle "
                "approbation sur le nouveau plan.",
                plan_expires_at=self.binding.plan_expires_at)

    def _check_nonce_fresh(self, nonce: str) -> None:
        if nonce in self._burned:
            owner_plan, generation = self._burned[nonce]
            raise SimError(
                "approval_replay",
                "Nonce déjà brûlé (preuve supplantée ou déjà ingérée) : "
                "rejeu refusé.",
                "Demander une assertion fraîche avec un nouveau nonce ; "
                "une preuve supplantée ne redevient jamais valide.",
                burned_for_plan=owner_plan, burned_generation=generation)

    def _limit_fr(self, now: int, state: Optional[str] = None) -> str:
        return (f"Limite annoncée : plan récupérable jusqu'à "
                f"{self.binding.plan_expires_at} au plus tard "
                f"({max(0, self.binding.plan_expires_at - now)} s restantes), "
                f"plafond {MAX_REPLACEMENTS} remplacements ; passé ce "
                "délai, nouveau plan requis.")


class LegacyPlanGate(_Base):
    """Comportement actuel reproduit : redépôt ignoré dès qu'ingéré (G4)."""

    def redeposit_fresh_proof(self, proof: str, now: int) -> dict[str, Any]:
        """Équivalent inbox + ``_ingest_plan_approval`` : gate ``is None``."""
        with self._lock:
            if self.approval_status() is not None:
                # La preuve fraîche n'est même pas vérifiée : coincé.
                return {"ingested": False, "reason": "approval_already_present",
                        "status": self.approval_status()}
            status = self.approve_initial(proof, now)
            return {"ingested": True, "status": status}

    def diagnose(self, now: int) -> dict[str, Any]:
        record = self._record
        state = "none" if record is None else self._record_state(record, now)
        stuck = (record is not None and state != "valid"
                 and now < self.binding.plan_expires_at
                 and not self._consumed)
        return {"state": state, "stuck": stuck,
                "plan_expires_at": self.binding.plan_expires_at,
                "proof_exp": None if record is None else record.proof_exp}


class PlanApprovalRecovery(_Base):
    """G4(a) : remplacement de l'approbation expirée/révoquée, sans rejeu."""

    def __init__(self, binding: PlanBinding, verifier: Verifier,
                 *, max_replacements: int = MAX_REPLACEMENTS,
                 burned_registry: Optional[dict[str, tuple[str, int]]] = None
                 ) -> None:
        super().__init__(binding, verifier, burned_registry=burned_registry)
        if max_replacements < 0:
            raise ValueError("max_replacements >= 0")
        self._max_replacements = max_replacements
        self._replacements = 0

    def status(self, now: int) -> dict[str, Any]:
        with self._lock:
            record = self._record
            if self._consumed:
                state, recoverable = "consumed", False
            elif now >= self.binding.plan_expires_at:
                state, recoverable = "plan_expired", False
            elif record is None:
                state, recoverable = "pending_approval", True
            else:
                state = self._record_state(record, now)
                recoverable = state in ("expired", "key_revoked") \
                    and self._replacements < self._max_replacements
            return {
                "state": state,
                "recoverable": recoverable,
                "generation": None if record is None else record.generation,
                "proof_exp": None if record is None else record.proof_exp,
                "plan_expires_at": self.binding.plan_expires_at,
                "replacements_used": self._replacements,
                "replacements_remaining":
                    self._max_replacements - self._replacements,
                "next_step_fr": self._next_step_fr(now, state, recoverable),
            }

    def replace_expired(self, proof: str, now: int, *,
                        expected_generation: Optional[int] = None
                        ) -> dict[str, Any]:
        """Supplante l'approbation expirée/révoquée par une preuve fraîche.

        Ordre atomique (verrou + CAS de génération, leçon jobs v2) :
        plan vivant → état remplaçable → vérification de la nouvelle
        preuve → nonce frais → seulement alors burn du nouveau nonce et
        bascule. Tout refus laisse l'ancien enregistrement intact et le
        nonce présenté non brûlé. Le nonce supplanté, déjà brûlé à
        l'ingestion, le reste définitivement.
        """
        with self._lock:
            self._check_plan_alive(now)
            if self._consumed:
                raise SimError(
                    "plan_consumed", "Plan déjà appliqué : rien à remplacer.",
                    "Présenter un nouveau plan.")
            record = self._record
            if record is None:
                raise SimError(
                    "plan_not_approved",
                    "Aucune approbation à remplacer.",
                    "Ingérer d'abord l'approbation initiale du plan exact.")
            if (expected_generation is not None
                    and expected_generation != record.generation):
                raise SimError(
                    "stale_state",
                    "Génération périmée : un remplacement a déjà eu lieu.",
                    "Relire le statut ; la preuve présentée n'a pas été "
                    "brûlée et reste présentable si l'état le permet.",
                    current_generation=record.generation)
            state = self._record_state(record, now)
            if state == "valid":
                raise SimError(
                    "approval_still_valid",
                    "Approbation encore valide : remplacement refusé, "
                    "nonce présenté non brûlé.",
                    f"Appliquer avant {record.proof_exp}, ou attendre son "
                    "expiration puis remplacer. Limite : plan jusqu'à "
                    f"{self.binding.plan_expires_at}, plafond "
                    f"{self._max_replacements} remplacements.",
                    proof_exp=record.proof_exp)
            if state not in ("expired", "key_revoked"):
                raise SimError(
                    "approval_unverified",
                    f"Approbation ingérée invalide ({state}) : remplacement "
                    "refusé fail-closed.",
                    "Limite annoncée : une approbation invalide ne se "
                    "répare pas par remplacement. Révoquer et présenter "
                    "un nouveau plan.",
                    state=state)
            if self._replacements >= self._max_replacements:
                raise SimError(
                    "replacement_limit_reached",
                    "Plafond de remplacements atteint pour ce plan.",
                    f"Limite annoncée : {self._max_replacements} "
                    "remplacements maximum par plan, sans prolongation "
                    f"(plan jusqu'à {self.binding.plan_expires_at}). "
                    "Présenter un nouveau plan.",
                    replacements_used=self._replacements,
                    max_replacements=self._max_replacements)
            nonce, exp = _verify_new_proof(
                self._verifier, proof, self.binding, now)
            self._check_nonce_fresh(nonce)  # inclut le nonce supplanté
            old = record
            generation = old.generation + 1
            self._burned[nonce] = (self.binding.plan_id, generation)
            self._record = _ApprovalRecord(proof, nonce, exp, generation, now)
            self._replacements += 1
            self._journal.append({
                "kind": "plan_approval_supplanted",
                "plan_id": self.binding.plan_id,
                "reason": state,
                "old_nonce": old.nonce, "old_proof_exp": old.proof_exp,
                "new_nonce": nonce, "new_proof_exp": exp,
                "generation": generation, "at": now,
                "replacements_remaining":
                    self._max_replacements - self._replacements})
            status = self.approval_status()
            assert status is not None
            status["replaced_reason"] = state
            status["replacements_remaining"] = \
                self._max_replacements - self._replacements
            return status

    def _limit_fr(self, now: int, state: Optional[str] = None) -> str:
        # L'erreur d'apply annonce la route de récupération, pas seulement
        # la limite : nouvelle assertion avant l'échéance du plan.
        recoverable = state in ("expired", "key_revoked") \
            and self._replacements < self._max_replacements
        return self._next_step_fr(now, state or "expired", recoverable)

    def _next_step_fr(self, now: int, state: str, recoverable: bool) -> str:
        deadline = self.binding.plan_expires_at
        remaining = self._max_replacements - self._replacements
        if state == "valid":
            return (f"Appliquer avant l'expiration de la preuve ; limite : "
                    f"plan jusqu'à {deadline}, {remaining} remplacement(s) "
                    "restant(s) en cas d'expiration.")
        if recoverable:
            return (f"Preuve {state} : demander une nouvelle assertion du "
                    f"même approbateur sur le même plan et la redéposer "
                    f"avant {deadline} ({remaining} remplacement(s) "
                    "restant(s)), puis réappliquer avec la même clé "
                    "d'idempotence.")
        if state == "pending_approval":
            return f"Obtenir l'approbation du plan exact avant {deadline}."
        return (f"Limite annoncée : récupération impossible ({state}), "
                f"plafond {self._max_replacements} remplacements, plan "
                f"jusqu'à {deadline} sans prolongation. Présenter un "
                "nouveau plan.")

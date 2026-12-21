"""Prototype — contrat callback d'approbation publish (SIMULATION, non câblé).

Contexte (``docs/catalogue/plan-corrections-qa-a1.md`` §4 G2) : le
vérificateur production reçoit un *binding par appel* — callback à
3 arguments ``(claims, proof, binding)`` — alors que
``yourcut/export/publish.py`` (lot B, non touché) appelle son
``approval_verifier(claims, proof)`` à 2 arguments et rattrape **toute**
exception en ``False``. Partager le callback production avec publish
produit donc un ``TypeError`` avalé : fail-closed, mais refus silencieux
et piège de câblage. Ce module simule le contrat qui rend ce piège
explicite et testable, sans aucun câblage produit :

- **Binding complet et obligatoire** : plan/hash/projet/outil/niveau/
  acteur/approbateur, scope codé en dur (jamais fourni par l'appelant),
  ``v/iat/exp/jti`` contrôlés en interne. Binding absent, incomplet,
  surnuméraire ou mal typé = ``False`` propre, rien consommé.
- **Interdiction de partage publish** : le callback exige le binding
  (pas de valeur par défaut), donc l'appel publish historique à
  2 arguments lève ``TypeError`` — que le publish actuel convertit en
  ``False``. :func:`simulate_publish_call` rejoue exactement cette
  sémantique en surface le diagnostic (type d'erreur) que le produit
  avale, et :func:`check_publish_compatibility` refuse *avant* tout
  appel un callback incompatible ou déjà enregistré sur une autre
  surface/phase (:class:`CallbackRegistry` : une instance = une
  surface + une phase, jamais partagée).
- **TypeError fail-closed** : toute erreur interne (binding mal typé,
  claims non-hashables, vérificateur qui lève, retour non-``True``…)
  rend ``False`` ; seule l'erreur d'arité à l'appel (2 arguments au
  lieu de 3) propage ``TypeError``, comme en production, pour que
  l'appelant publish la convertisse en refus.
- **Phases approve/apply** : ``approve`` vérifie sans consommer (la
  revérification à l'apply doit passer) ; ``apply`` exige un approve
  préalable du même ``jti`` + même binding, consomme une seule fois
  (rejeu = ``False``), et revérifie l'expiration entre les deux phases.
  La comparaison claims présentés/vérifiés précède toute consommation :
  aucun refus ne brûle le ``jti`` (non-burn, P2 du plan §1). Elle est
  conservée ici — contrairement à la suppression envisagée G2.1 pour
  WritePath — parce que publish consomme le ``nonce`` des claims
  *présentés* après un ``True`` : l'égalité pré-consommation est ce qui
  lie ce nonce à la preuve vérifiée.

Aucun mint, aucune signature, aucun réseau : le vérificateur de preuve
est injecté (``verifier(proof, binding) -> claims vérifiés | None``,
lève ou rend ``None`` si invalide). Rien dans ``yourcut/export`` ni
``yourcut/mcp`` n'importe ce package.
"""
from __future__ import annotations

import inspect
import json
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

CONTRACT = "publish-callback/1"
# Scope codé en dur : l'appelant ne le fournit jamais (G2.1). Un binding
# ou des claims portant un autre scope sont refusés, pas négociés.
SCOPE = "yourcut.publish.approve"
PHASES = ("approve", "apply")
LEVELS = ("plan", "enhanced")
MAX_TTL_SECONDS = 600
CLOCK_SKEW_SECONDS = 60
_BINDING_KEYS = frozenset({
    "plan_id", "plan_hash", "project_id", "tool", "approval_level",
    "actor_id", "approver_id",
})
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


@dataclass(frozen=True)
class PublishBinding:
    """Liaison complète d'un appel : tout ce que la preuve doit couvrir."""

    plan_id: str
    plan_hash: str
    project_id: str
    tool: str
    approval_level: str
    actor_id: str
    approver_id: str

    def fingerprint(self) -> str:
        return json.dumps(
            {k: getattr(self, k) for k in sorted(_BINDING_KEYS)},
            sort_keys=True, separators=(",", ":"))


def _valid_binding(binding: Any) -> Optional[PublishBinding]:
    """Binding dict/dataclass -> PublishBinding validé, sinon None.

    Types vérifiés avant tout ``in``/comparaison : un ``scope=[]`` ou un
    niveau non-hashable rendent ``False`` propre, jamais ``TypeError``
    propagé depuis l'intérieur du callback (P3 du plan §1).
    """
    if isinstance(binding, PublishBinding):
        data = {k: getattr(binding, k) for k in _BINDING_KEYS}
    elif isinstance(binding, Mapping):
        if set(binding) != _BINDING_KEYS:  # manquant OU surnuméraire
            return None
        data = dict(binding)
    else:
        return None
    for key in ("plan_id", "project_id", "actor_id", "approver_id"):
        if not isinstance(data[key], str) or not _ID_RE.match(data[key]):
            return None
    if not isinstance(data["plan_hash"], str) \
            or not _HASH_RE.match(data["plan_hash"]):
        return None
    if not isinstance(data["tool"], str) or not _TOOL_RE.match(data["tool"]):
        return None
    if data["approval_level"] not in LEVELS \
            or not isinstance(data["approval_level"], str):
        return None
    return PublishBinding(**data)


def _claims_match_binding(claims: Any, binding: PublishBinding,
                          now: float) -> bool:
    """Claims vérifiés == binding complet + v/scope/exp/jti internes."""
    if not isinstance(claims, Mapping):
        return False
    expected = {
        "plan_id": binding.plan_id, "plan_hash": binding.plan_hash,
        "project_id": binding.project_id, "tool": binding.tool,
        "approval_level": binding.approval_level,
        "actor_id": binding.actor_id, "approver_id": binding.approver_id,
        "scope": SCOPE,
    }
    for key, value in expected.items():
        if claims.get(key) != value or not isinstance(claims.get(key), str):
            return False
    v, iat, exp, jti = (claims.get("v"), claims.get("iat"),
                        claims.get("exp"), claims.get("jti"))
    if type(v) is not int or v != 1:  # v=1.0 / True refusés (P3)
        return False
    if type(iat) is not int or type(exp) is not int:
        return False
    if not isinstance(jti, str) or not _ID_RE.match(jti):
        return False
    if exp - iat <= 0 or exp - iat > MAX_TTL_SECONDS:
        return False
    if iat > now + CLOCK_SKEW_SECONDS or exp <= now:
        return False
    return True


def _canonical(claims: Any) -> Optional[str]:
    try:
        return json.dumps(dict(claims), sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return None


class PublishCallbackSim:
    """Fabrique de callbacks par phase, état approve/apply partagé.

    Une instance de simulation = un plan de vie : les callbacks approve
    et apply qu'elle émet partagent le registre des ``jti`` approuvés/
    consommés (verrouillé), mais chaque callback est une instance
    distincte, étiquetée ``(surface, phase)``, non partageable.
    """

    def __init__(self, verifier: Callable[[Any, PublishBinding], Any],
                 *, clock: Callable[[], float]):
        if not callable(verifier) or not callable(clock):
            raise ValueError("verifier et clock callables requis")
        self._verifier = verifier
        self._clock = clock
        self._lock = threading.Lock()
        self._approved: dict[str, str] = {}   # jti -> fingerprint binding
        self._consumed: set[str] = set()

    def make_callback(self, phase: str) -> Callable[..., bool]:
        if phase not in PHASES:
            raise ValueError(f"phase inconnue : {phase!r}")
        sim = self

        def _callback(claims: Any, proof: Any, binding: Any) -> bool:
            # binding SANS défaut : l'appel publish 2-args lève TypeError
            # ici même (arité), avant tout corps — c'est l'interdiction
            # de partage, fail-closed côté publish qui avale en False.
            try:
                return sim._run(phase, claims, proof, binding)
            except Exception:
                return False

        _callback.__yourcut_contract__ = CONTRACT  # type: ignore[attr-defined]
        _callback.__yourcut_surface__ = "publish"  # type: ignore[attr-defined]
        _callback.__yourcut_phase__ = phase  # type: ignore[attr-defined]
        return _callback

    def _run(self, phase: str, claims: Any, proof: Any,
             binding: Any) -> bool:
        bound = _valid_binding(binding)
        if bound is None or not isinstance(proof, str) or not proof:
            return False
        verified = self._verifier(proof, bound)
        if verified is None:
            return False
        now = float(self._clock())
        if not _claims_match_binding(verified, bound, now):
            return False
        # Égalité présentés/vérifiés AVANT consommation : refus = non-burn.
        presented, checked = _canonical(claims), _canonical(verified)
        if presented is None or presented != checked:
            return False
        jti = verified["jti"]
        fingerprint = bound.fingerprint()
        with self._lock:
            if jti in self._consumed:
                return False
            if phase == "approve":
                prior = self._approved.get(jti)
                if prior is not None and prior != fingerprint:
                    return False
                self._approved[jti] = fingerprint
                return True
            # apply : approve préalable du même jti + même binding exigé,
            # consommation unique sous le même verrou (concurrence = 1 seul).
            if self._approved.get(jti) != fingerprint:
                return False
            self._consumed.add(jti)
            return True


@dataclass(frozen=True)
class PublishCallResult:
    ok: bool
    code: str            # "ok" | "approval_unverified"
    error_type: Optional[str]  # diagnostic que le publish réel avale


def simulate_publish_call(callback: Callable[..., bool], claims: Any,
                          proof: Any) -> PublishCallResult:
    """Rejoue l'appel historique publish à 2 arguments, sémantique exacte.

    Miroir de ``export/publish.py`` ``_verify_proof`` : ``ok =
    approval_verifier(claims, proof) is True``, toute exception -> refus.
    La simulation surface ``error_type`` (ex. ``"TypeError"`` quand on
    partage un callback 3-arguments) là où le produit reste silencieux :
    c'est le diagnostic de câblage à exiger avant le lot B.
    """
    try:
        ok = callback(claims, proof) is True
    except Exception as exc:  # noqa: BLE001 — miroir volontaire du produit
        return PublishCallResult(False, "approval_unverified",
                                 type(exc).__name__)
    return PublishCallResult(ok, "ok" if ok else "approval_unverified",
                             None)


def check_publish_compatibility(callback: Any) -> Optional[str]:
    """None si partageable avec publish 2-args, sinon code de refus.

    À appeler au câblage (avant tout appel réel) : un callback du contrat
    ``publish-callback/1`` exige le binding, il est donc **incompatible**
    avec le publish actuel — le brancher tel quel ne peut que refuser en
    silence. Le lot B devra faire passer le binding par publish, pas
    adapter le callback en le rendant optionnel.
    """
    if not callable(callback):
        return "callback_not_callable"
    if getattr(callback, "__yourcut_contract__", None) == CONTRACT:
        return "callback_requires_binding_not_publish_compatible"
    try:
        params = list(inspect.signature(callback).parameters.values())
    except (TypeError, ValueError):
        return "callback_signature_unreadable"
    required = [p for p in params
                if p.default is inspect.Parameter.empty
                and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    if len(required) > 2:
        return "callback_requires_binding_not_publish_compatible"
    return None


class CallbackRegistry:
    """Une instance de callback = une surface + une phase, jamais partagée.

    Enregistrer la même instance sous une seconde surface (publish vs
    write_path) ou une seconde phase (approve vs apply) est refusé :
    le partage est l'erreur de câblage G2, elle doit échouer au montage,
    pas en refus silencieux à l'exécution.
    """

    def __init__(self) -> None:
        self._seen: dict[int, tuple[str, str]] = {}
        self._lock = threading.Lock()

    def register(self, callback: Any, *, surface: str,
                 phase: str) -> Optional[str]:
        """None si enregistré, sinon code de refus (rien enregistré)."""
        if not callable(callback):
            return "callback_not_callable"
        if phase not in PHASES or not isinstance(surface, str) \
                or not surface:
            return "callback_registration_invalid"
        tagged_surface = getattr(callback, "__yourcut_surface__", None)
        tagged_phase = getattr(callback, "__yourcut_phase__", None)
        if tagged_surface is not None and tagged_surface != surface:
            return "callback_surface_mismatch"
        if tagged_phase is not None and tagged_phase != phase:
            return "callback_phase_mismatch"
        with self._lock:
            prior = self._seen.get(id(callback))
            if prior is not None and prior != (surface, phase):
                return "callback_already_shared"
            self._seen[id(callback)] = (surface, phase)
        return None

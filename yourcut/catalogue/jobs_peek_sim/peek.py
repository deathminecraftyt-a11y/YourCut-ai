"""Prototype — peek scopé du store jobs idempotence v2 (tmp, non câblé).

Cause racine visée (``approval-chain-sim.md``, limites) : la chaîne
d'approbation ne connaît le rejeu que par un index **mémoire**. Après
redémarrage (ou depuis un autre processus), elle ne peut pas savoir —
sans muter — si la clé scopée ``(projet, outil, acteur, clé)`` rejoue
ou conflicte **avant** de vérifier la preuve et de brûler le ``jti``.
Le store v2 n'offre que ``start()`` (création potentielle) et
``status(job_id)`` (non scopé par acteur). Résultat actuel : rejeu même
preuve = ``approval_replay`` fermé, preuve fraîche = ``jti`` brûlé
pour retrouver un job existant.

Ce prototype ajoute, hors du store v2 (zone exclusive, aucun câblage
produit), un ``peek`` **lecture seule** sur le même fichier SQLite tmp :

- **scopé** : la recherche exige projet + outil + acteur + clé scopée ;
  un autre acteur/projet/outil obtient un ``miss`` **indistinguable**
  d'une clé absente (même forme, aucun champ) — pas de sondage ;
- **sans mutation** : connexion ``mode=ro`` + ``query_only``, un seul
  ``SELECT`` indexé ; peek ne crée rien, ne brûle pas la clé, ne touche
  ni statut ni révision, ne crée pas le fichier s'il est absent ;
- **classification avant refus** : ``replay`` (même ``request_hash``),
  ``conflict`` (hash différent, aucun ``job_id`` divulgué) ou ``miss``.
  ``PeekGuardSim.start`` enchaîne : rejeu/conflit d'abord, refus
  d'approbation ensuite, consommation d'approbation (preuve/``jti``,
  callback injecté) **seulement** sur ``miss`` approuvé, puis
  ``JobStoreV2.start`` qui reste l'autorité finale ;
- **fail-closed** : store absent/illisible/schéma inconnu =
  ``job_peek_unavailable`` (ne pas procéder : ni brûler, ni créer) ;
  statut inconnu en base = ``job_store_corrupt`` (miroir v2). Une ligne
  dont les colonnes de scope ne correspondent pas à la demande est un
  ``miss`` (anti-sondage prime ; ``start`` reste l'autorité).

Limites assumées (voir ``docs/catalogue/jobs-peek-sim.md``) : le scope
ne vaut que par l'``actor_id`` fourni — l'appelant doit le tirer de la
session authentifiée, jamais du payload client, et vérifier
l'appartenance au projet en amont. Peek ne supprime pas la course
inter-processus (miss puis création concurrente) : il la rend sûre
(``start`` rejoue/conflicte, aucun doublon), au prix possible d'un
``jti`` brûlé dans cette fenêtre. Aucune garantie de temps constant.
Au branchement, ce ``peek`` doit vivre **dans** le store jobs (même
schéma, pas de couplage externe comme ici).
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional
from urllib.parse import quote

from ..jobs_idempotence_v2.store import (
    JobIdempotenceError, canonical_json, request_hash, scoped_key_hash)

__all__ = ["JobsPeekSim", "PeekGuardSim", "PeekResult"]

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_MAX_PARAMS_BYTES = 64 * 1024
_APPROVAL_LEVELS = ("none", "plan", "enhanced")
# Miroir des statuts v2 : un statut hors liste = store corrompu.
_STATUSES = frozenset({
    "queued", "running", "succeeded", "failed", "cancelled",
    "superseded", "prepared", "sending", "send_uncertain",
    "scheduled", "sent"})
# Miroir du pré-contrôle v2 (champs chemin/secret au 1er niveau).
_FORBIDDEN_PARAM_KEYS = frozenset(
    {"path", "paths", "absolute_path", "file_path", "url", "api_key",
     "token", "secret", "password", "credential"})
_COLUMNS = ("job_id, project_id, tool, status, revision, request_hash,"
            " output_asset_id, pair_hash, publish_id,"
            " replacement_job_id, error_code, tombstone")


def _invalid(message: str) -> JobIdempotenceError:
    # Messages sans valeur d'entrée : ni clé brute, ni params, ni acteur.
    return JobIdempotenceError("invalid_argument", message)


def _check_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _invalid(f"{name} : identifiant 1-128 [A-Za-z0-9_.:-] requis")
    return value


def _validate_scope(project_id: Any, tool: Any, actor_id: Any,
                    idempotency_key: Any) -> tuple[str, str, str, str]:
    project_id = _check_id("project_id", project_id)
    actor_id = _check_id("actor_id", actor_id)
    if not isinstance(tool, str) or not _TOOL_RE.match(tool):
        raise _invalid("tool : nom d'outil [a-z][a-z0-9_]* requis")
    if not isinstance(idempotency_key, str) \
            or not 1 <= len(idempotency_key) <= 256:
        raise _invalid("idempotency_key : chaîne de 1 à 256 requise")
    return project_id, tool, actor_id, idempotency_key


def _validate_params(tool: str, params_clean: Any) -> str:
    """Même contrat que ``start`` v2 ; renvoie le ``request_hash``."""
    if not isinstance(params_clean, Mapping):
        raise _invalid("params_clean : objet post-validation attendu")
    if any(isinstance(k, str) and k.lower() in _FORBIDDEN_PARAM_KEYS
           for k in params_clean):
        raise _invalid("params_clean : champ chemin/secret interdit")
    try:
        size = len(canonical_json(dict(params_clean)))
    except (TypeError, ValueError):
        raise _invalid("params_clean : JSON canonique requis") from None
    if size > _MAX_PARAMS_BYTES:
        raise _invalid("params_clean trop volumineux (> 64 Kio)")
    return request_hash(tool, params_clean)


@dataclass(frozen=True)
class PeekResult:
    """Issue du peek. ``job`` n'est présent que sur ``replay``.

    ``miss`` et ``conflict`` ne portent aucun ``job_id`` ni statut :
    un autre acteur ne distingue pas « clé d'autrui » de « clé absente »,
    et un conflit dans son propre scope ne divulgue rien de plus que
    le conflit lui-même (miroir du refus v2).
    """

    outcome: str  # "miss" | "replay" | "conflict"
    job: Optional[dict[str, Any]] = None

    @property
    def replayed(self) -> bool:
        return self.outcome == "replay"

    def to_dict(self) -> dict[str, Any]:
        return {"outcome": self.outcome,
                "job": dict(self.job) if self.job is not None else None}


class JobsPeekSim:
    """Peek lecture seule sur le fichier SQLite tmp d'un ``JobStoreV2``.

    Sans état partagé : une connexion ``mode=ro`` par appel, donc un
    instantané frais (redémarrage, autre instance/processus) et aucune
    écriture possible par cette route.
    """

    def __init__(self, path: Any) -> None:
        if not isinstance(path, (str, Path)) or not str(path) \
                or str(path) == ":memory:":
            raise _invalid("path : fichier SQLite du store jobs requis")
        self._path = Path(path)

    def peek(self, *, project_id: Any, tool: Any, actor_id: Any,
             idempotency_key: Any,
             params_clean: Any = None,
             request_hash_value: Any = None) -> PeekResult:
        """Classe la clé scopée sans muter : miss / replay / conflict.

        Fournir exactement un de ``params_clean`` (hash recalculé comme
        ``start``) ou ``request_hash_value`` (hash déjà calculé par
        l'appelant, ex. demande figée de la chaîne d'approbation).
        Aucun contrôle d'approbation ici : c'est précisément ce qui
        permet de décider rejeu/conflit **avant** tout refus.
        """
        project_id, tool, actor_id, idempotency_key = _validate_scope(
            project_id, tool, actor_id, idempotency_key)
        if (params_clean is None) == (request_hash_value is None):
            raise _invalid(
                "exactement un de params_clean / request_hash_value requis")
        if params_clean is not None:
            req = _validate_params(tool, params_clean)
        elif isinstance(request_hash_value, str) \
                and _HASH_RE.match(request_hash_value):
            req = request_hash_value
        else:
            raise _invalid("request_hash_value : sha256:<64 hex> requis")
        key = scoped_key_hash(project_id, tool, actor_id, idempotency_key)
        row = self._select(key, project_id, tool, actor_id)
        if row is None:
            return PeekResult("miss")
        if row["status"] not in _STATUSES:
            raise JobIdempotenceError(
                "job_store_corrupt",
                "Statut inconnu en store : fail-closed, rien décidé.")
        if row["request_hash"] != req:
            return PeekResult("conflict")
        return PeekResult("replay", {
            "job_id": row["job_id"], "project_id": row["project_id"],
            "tool": row["tool"], "status": row["status"],
            "revision": row["revision"],
            "request_hash": row["request_hash"],
            "output_asset_id": row["output_asset_id"],
            "pair_hash": row["pair_hash"], "publish_id": row["publish_id"],
            "replacement_job_id": row["replacement_job_id"],
            "error_code": row["error_code"],
            "tombstone": bool(row["tombstone"]),
            "replayed": True,
        })

    def _select(self, key: str, project_id: str, tool: str,
                actor_id: str) -> Optional[sqlite3.Row]:
        # Scope complet dans le WHERE : une ligne d'un autre
        # acteur/projet/outil (ou aux colonnes altérées) est un miss
        # indistinguable, jamais une fuite d'existence.
        uri = "file:" + quote(str(self._path.resolve())) + "?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=5.0)
            try:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA busy_timeout=5000")
                conn.execute("PRAGMA query_only=ON")
                return conn.execute(
                    f"SELECT {_COLUMNS} FROM jobs WHERE scoped_key=?"
                    " AND project_id=? AND tool=? AND actor_id=?",
                    (key, project_id, tool, actor_id)).fetchone()
            finally:
                conn.close()
        except sqlite3.Error:
            # Absent, illisible, schéma inconnu, verrouillé au-delà du
            # timeout : fail-closed. L'appelant ne doit ni brûler une
            # approbation ni créer sur un peek en échec.
            raise JobIdempotenceError(
                "job_peek_unavailable",
                "Peek jobs indisponible : fail-closed, rien décidé."
            ) from None


class PeekGuardSim:
    """Ordre de la chaîne simulé : peek → refus → consommation → start.

    ``consume_approval`` (injecté) représente vérification de preuve +
    consommation ``jti`` : il n'est appelé que sur ``miss`` avec niveau
    plan/enhanced approuvé. Rejeu, conflit et refus d'approbation le
    laissent intact — c'est le bénéfice du peek après redémarrage.
    ``job_store.start`` reste l'autorité finale (course concurrente :
    rejeu/conflit du store, aucun doublon).
    """

    def __init__(self, *, peek: JobsPeekSim, job_store: Any) -> None:
        self._peek = peek
        self._jobs = job_store

    def start(self, *, project_id: Any, tool: Any, actor_id: Any,
              idempotency_key: Any, params_clean: Any,
              approval_level: str = "none", plan_approved: bool = False,
              mode: str = "job",
              consume_approval: Optional[Callable[[], None]] = None
              ) -> dict[str, Any]:
        # Validation d'argument (miroir v2) avant peek ; le refus
        # d'approbation, lui, vient APRÈS rejeu/conflit.
        if approval_level not in _APPROVAL_LEVELS:
            raise _invalid("approval_level : none|plan|enhanced")
        if mode not in ("job", "publish"):
            raise _invalid("mode : job|publish")
        if consume_approval is not None and not callable(consume_approval):
            raise _invalid("consume_approval : callable ou None requis")
        result = self._peek.peek(
            project_id=project_id, tool=tool, actor_id=actor_id,
            idempotency_key=idempotency_key, params_clean=params_clean)
        if result.outcome == "replay":
            return dict(result.job or {})
        if result.outcome == "conflict":
            raise JobIdempotenceError(
                "idempotency_conflict",
                "Même clé scopée, requête différente : refusé avant "
                "toute approbation, rien relancé, rien brûlé.")
        # miss seulement : le refus d'approbation ne brûle pas la clé.
        if approval_level != "none" and plan_approved is not True:
            raise JobIdempotenceError(
                "plan_approval_required",
                "Approbation requise pour créer ; rien créé, clé intacte.")
        if approval_level != "none" and consume_approval is not None:
            consume_approval()
        return self._jobs.start(
            project_id=project_id, tool=tool, actor_id=actor_id,
            idempotency_key=idempotency_key, params_clean=params_clean,
            approval_level=approval_level, plan_approved=plan_approved,
            mode=mode)

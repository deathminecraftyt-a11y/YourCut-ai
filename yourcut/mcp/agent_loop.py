"""Boucle agent IA locale YourCut : plan → approbation humaine → apply.

Branche ``WritePath`` (plan/hash/idempotence/journal) sur le serveur
MCP local et sur les bundles ``*.yourcut/`` :

1. ``plan_preview`` réel : l'état documentaire est dérivé du bundle
   (première timeline, piste captions unique, effets mappables ;
   temps ticks → ms **exacts uniquement**, jamais arrondis), le plan
   est calculé à sec, et une demande d'approbation est déposée dans
   ``<root>/.yourcut-mcp/pending/<plan_id>.json``.
2. **Approbation humaine hors MCP, signée (P0-3)** : l'utilisateur
   approuve via la CLI locale ``python3 -m yourcut.mcp.approve
   --root <root> approve <plan_id> --hash <plan_hash exact>`` après
   affichage du contenu exact figé (ou une GUI embarquée appelant
   ``approve_plan(plan_id, expected_hash=...)`` avec le hash affiché), ce qui émet une **assertion Ed25519 signée par
   la clé appareil hors-ligne** (``yourcut.mcp.approval`` : graine
   hors racine en ``0600``, épingle publique seule dans la racine),
   liée au ``plan_hash`` exact, au niveau/outil/cible/acteur, courte,
   à ``jti`` unique consommé dans un registre durable anti-rejeu.
   Aucun outil MCP ne peut approuver ni signer ; un fichier
   d'approbation forgé, altéré, copié d'un autre appareil ou rejoué
   est refusé fail-closed à l'ingestion, et ``WritePath`` revérifie
   la signature sous l'épingle avant d'appliquer. Publication et
   clonage restent fermés : aucun scope d'assertion ne les couvre.
   L'identité d'approbation est dérivée de la session locale
   (``local_approver_id``), jamais un paramètre ni un défaut.
   Un verrou inter-processus par racine sérialise les processus, et
   un journal modifié par un autre processus force la reconstruction
   de l'état plutôt qu'une divergence silencieuse. Un agent disposant aussi d'un shell local
   est, par construction, l'utilisateur local : ce modèle protège
   contre l'auto-approbation via MCP, pas contre l'accès shell.
3. ``apply`` : vérifie le fichier d'approbation, l'enregistre dans
   ``WritePath``, applique (journalisé, idempotent), puis réécrit
   le bundle atomiquement (révision = révision du plan, champs
   inconnus préservés). Réessayer avant approbation ne consomme ni
   le plan ni la clé d'idempotence : c'est la boucle de l'agent.
4. Actions sans opérations de plan (undo/redo/snapshot/création de
   projet) passent par le même canal : premier appel = demande
   d'approbation déposée + refus typé ``approval_required`` portant
   ``approval_request_id`` ; après approbation CLI, réappel avec ce
   ``approval_request_id`` et la même clé d'idempotence = exécution
   unique, rejeu idempotent ensuite.
5. ``execute_craft_calls`` : appelant produit de ``CraftAdapter`` —
   gate signé ``craft_approval_gate(ident)`` toujours injecté, non
   remplaçable ; sans assertion valide, zéro processus Craft lancé.
   Le gate lie le **contenu exact** (tâche 3c) : les appels attendus
   sont dérivés des opérations du plan approuvé
   (``craft_plan_mapping``, hash des opérations dans la cible
   signée) et tout appel hors plan — autre commande, autre paramètre,
   paramètre serveur ajouté — est refusé ; le lot produit doit égaler
   exactement la séquence dérivée (ordre + multiplicité).

Divergence bundle/journal : si le bundle a été modifié hors de cette
boucle (révision ou état différents du journal), écriture refusée
``bundle_diverged`` plutôt qu'écrasement. Seul cas réparé
automatiquement : crash entre commit journal et réécriture bundle,
reconnu quand l'état du bundle égale le sommet undo/redo à
révision-1 — la réécriture est alors rejouée.

Limites assumées (refus honnêtes, jamais de donnée inventée) :
multi-timeline avec clips, plusieurs pistes captions avec cues,
effets non mappables au catalogue d'opérations, temps non alignés
sur la milliseconde, vitesse de clip illisible ou hors [1/8, 8]
(la vitesse rationnelle ``{num, den}`` est portée par l'état,
``clip.set_speed`` ; l'offset source d'un split la multiplie
exactement, refus si non entier en ms).
``source_in_ticks`` est porté de bout en bout (tâche 8b) : dérivé en
``source_in_ms`` exact, calculé par ``clip.split``, réécrit au merge
— le rendu ne rejoue plus le début du plan coupé.
"""

from __future__ import annotations

import copy
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import stat as _stat
import tempfile
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.core.audio_only import (
    is_audio_only_asset as _is_audio_only_asset,
    placement_violations as _audio_only_violations,
    track_role as _track_role)
from yourcut.core.bundle import create_bundle, document_hash
from yourcut.core.confinement import Confinement
from yourcut.core.journal import file_lock
from yourcut.core.operations import CATALOG as _OP_CATALOG  # noqa: F401
from yourcut.core.operations import EFFECT_KINDS as _CORE_EFFECT_KINDS
from yourcut.core.operations import (
    EFFECT_PARAM_ALIASES as _EFFECT_PARAM_ALIASES)
from yourcut.core.operations import (
    EFFECT_PARAM_SPECS as _EFFECT_PARAM_SPECS)
from yourcut.core.operations import (
    validate_effect_params as _validate_effect_params)
from yourcut.core.operations import (
    mask_value_from_milli as _mask_from_milli)
from yourcut.core.operations import (
    mask_value_to_milli as _mask_to_milli)
from yourcut.core.semantic import CraftCall, Registry, load_registry
from yourcut.mcp import approval as _approval
from yourcut.mcp.craft_adapter import CraftAdapter, CraftAdapterError
from yourcut.mcp.craft_plan_mapping import (
    CraftPlanMappingError,
    call_in_expected,
    expected_craft_calls,
    lot_matches_expected,
    operations_hash,
    operations_hash_matches,
)
from yourcut.mcp.write_path import (
    WritePath,
    WritePathError,
    project_state_for_plan,
)

__all__ = [
    "AgentLoop",
    "AgentLoopError",
    "ApprovalInbox",
    "ApprovalRequired",
    "INBOX_DIRNAME",
    "local_approver_id",
]

INBOX_DIRNAME = ".yourcut-mcp"
_TICKS_PER_MS = 254_016_000  # 254 016 000 000 ticks/s
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_PLAN_FILE_RE = re.compile(r"^[A-Za-z0-9_\-]{8,128}$")
# + text_center : présent dans des bundles existants (rendu local),
# non créable par opération (texte non modélisé) mais ne doit pas
# bloquer l'écriture du reste du projet.
_EFFECT_KINDS = _CORE_EFFECT_KINDS | {"text_center"}
# Transitions/titres/keyframes (2026-12-22) : mêmes enums fermés que
# core.operations / core.bundle ; le pont bundle <-> état les porte
# de bout en bout (sections transitions/texts, params.*.keyframes).
_TRANSITION_KINDS = frozenset({
    "cut", "crossfade", "fade_to_black", "fade_to_white", "dip_to_color",
    "wipe", "slide", "zoom"})
_DIRECTIONS = frozenset({"left", "right", "up", "down"})
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_KEYFRAME_PROPERTIES = frozenset({
    "opacity", "intensity", "scale", "x", "y", "rotation", "gain_db",
    "color", "mask"})  # 356 color_rgb<->"#RRGGBB" ; 357 mask_milli
_INTERPOLATIONS = frozenset({"linear", "hold", "bezier",
                             "ease_in", "ease_out", "ease_in_out"})
_TEXT_POSITIONS = frozenset({"center", "lower_third", "top"})
_TEXT_TEMPLATES = frozenset({
    "title-royal-center", "title-royal-chapter", "lower-third-royal-glass",
    "lower-third-royal-pill", "outro-royal-cta", "outro-royal-credits"})
_MAX_INBOX_BYTES = 1_048_576
_ACTION_TTL = timedelta(minutes=10)
_MAX_PENDING_REQUESTS = 64  # plafond demandes en attente (anti-DoS disque)
_APPROVAL_LEVELS = frozenset({"plan", "enhanced"})
# Publication/clonage fermés pour l'approbation clé appareil (P0-3).
# Fermés hors-ligne : publication plateforme réelle et clonage.
# Liste exacte (revue critic-loop 2026-12-22) : l'ancien test par
# sous-chaîne "publish" fermait aussi publish_metadata_generate
# (gabarit local, aucune plateforme) pourtant branché en approbation
# renforcée — il refusait donc toujours via le serveur réel.
# publish_list/publish_metric_get (lecture) et
# publish_metadata_generate (local) ne sont pas fermés ;
# publish_update/cancel le restent (envoi distant, step-up en
# ligne requis, voir yourcut.mcp.publish_tools). publish_create
# n'est ouvert hors-ligne que pour le PAQUET LOCAL P1-10 A :
# paramètres figés mode=package_local + delivery=manual_upload
# (posés par le serveur, jamais un argument MCP), aucun envoi.
# Toute autre forme de publish_create reste fermée.
_CLOSED_TOOLS = frozenset({
    "yourcut.voice_generate", "voice_generate",
    "yourcut.publish", "publish",
    "yourcut.publish_create", "publish_create",
    "yourcut.publish_update", "publish_update",
    "yourcut.publish_cancel", "publish_cancel",
    "yourcut.voice_clone", "voice_clone",
})


def _tool_closed(tool: Any) -> bool:
    return isinstance(tool, str) and (
        tool in _CLOSED_TOOLS or "clone" in tool
        or "clonage" in tool)


def _is_local_publish_package(tool: Any, params: Any) -> bool:
    """Paquet local P1-10 A exact, seul publish_create hors-ligne."""
    return tool in ("yourcut.publish_create", "publish_create") \
        and isinstance(params, Mapping) \
        and params.get("mode") == "package_local" \
        and params.get("delivery") == "manual_upload"


def _closed_for(tool: Any, params: Any = None) -> bool:
    return _tool_closed(tool) and not _is_local_publish_package(
        tool, params)


class AgentLoopError(Exception):
    """Refus typé de la boucle agent. ``code`` est le contrat stable."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra

    def to_payload(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, **self.extra}


class ApprovalRequired(AgentLoopError):
    """Demande déposée, approbation humaine en attente (boucle agent)."""


def _err(code: str, message: str, **extra: Any) -> AgentLoopError:
    return AgentLoopError(code, message, **extra)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def local_approver_id() -> str:
    """Identité d'approbation dérivée de la session locale, jamais
    d'un paramètre ni d'un défaut prévisible.

    ``user:<nom de session OS>`` ; si la session est illisible,
    refus fermé (``approval_refused``) plutôt qu'un ``user:local``
    devinable que n'importe quel acteur pourrait revendiquer.
    """
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    user = (user or "").strip()
    if not user or any(unicodedata.category(ch).startswith("C")
                       for ch in user):
        raise _err("approval_refused",
                   "Session locale illisible : approbation refusée "
                   "plutôt qu'identité par défaut.")
    return f"user:{user}"


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _hash(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical(value)).hexdigest()


def _atomic_write_json(path: Path, payload: Mapping[str, Any],
                       *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    data = (json.dumps(payload, ensure_ascii=False, indent=2,
                       sort_keys=True, allow_nan=False) + "\n"
            ).encode("utf-8")
    if exclusive:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        return
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _read_json_file(path: Path) -> Optional[dict[str, Any]]:
    """Lit un fichier de la boîte ; symlink/gros/illisible = refusé.

    ``O_NOFOLLOW`` + ``fstat`` sur le descripteur ouvert : pas de
    fenêtre TOCTOU entre le contrôle symlink et la lecture (un lien
    échangé après ``is_symlink()`` ne redirige pas la lecture hors
    de la racine). Fichier non régulier (FIFO, device) refusé aussi.
    """
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not _stat.S_ISREG(info.st_mode) \
                or info.st_size > _MAX_INBOX_BYTES:
            return None
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            raw = json.loads(handle.read().decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    finally:
        if fd >= 0:
            os.close(fd)
    return raw if isinstance(raw, dict) else None


# ---------------------------------------------------------------------------
# Boîte d'approbation locale (fichiers, jamais un outil MCP)
# ---------------------------------------------------------------------------

class ApprovalInbox:
    """Demandes/approbations locales sous ``<root>/.yourcut-mcp/``."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.base = self.root / INBOX_DIRNAME

    def _dir(self, name: str) -> Path:
        return self.base / name

    def _check_no_symlink_dirs(self, subdir: str | None = None) -> None:
        """Refuse une boîte dont un dossier est un lien symbolique.

        Sans ceci, un bundle partagé/copié contenant
        ``.yourcut-mcp/pending`` -> ailleurs ferait écrire, lire et
        même supprimer (purge des expirées) hors de la racine.
        """
        dirs = [self.base]
        if subdir is not None:
            dirs.append(self._dir(subdir))
        if any(d.is_symlink() for d in dirs):
            raise _err(
                "approval_refused",
                "Dossier d'approbation en lien symbolique : refusé "
                "(confinement de la racine).")

    def _path(self, subdir: str, ident: str) -> Path:
        if not _PLAN_FILE_RE.match(ident or ""):
            raise _err("invalid_argument", "identifiant de demande invalide")
        return self._dir(subdir) / f"{ident}.json"

    # -- demandes de plan ---------------------------------------------------

    def _purge_expired(self) -> None:
        """Demandes expirées (et leurs décisions) retirées du disque."""
        self._check_no_symlink_dirs("pending")
        pending_dir = self._dir("pending")
        if not pending_dir.is_dir():
            return
        now = _now()
        for path in pending_dir.glob("*.json"):
            record = _read_json_file(path)
            expires = record.get("expires_at") if record else None
            expired = record is None
            if isinstance(expires, str):
                try:
                    expired = now >= datetime.fromisoformat(expires)
                except ValueError:
                    expired = True
            elif record is not None:
                expired = True  # sans expiration lisible : pas approuvable
            if expired:
                self.consume(path.stem)

    def _check_capacity(self) -> None:
        self._purge_expired()
        pending_dir = self._dir("pending")
        count = len(list(pending_dir.glob("*.json"))) \
            if pending_dir.is_dir() else 0
        if count >= _MAX_PENDING_REQUESTS:
            raise _err("too_many_plans",
                       "Trop de demandes d'approbation en attente : "
                       "approuver/rejeter ou attendre l'expiration.")

    def deposit_plan(self, preview: Mapping[str, Any], *, actor_id: str,
                     operations: Any, summary: Optional[str]) -> None:
        self._check_no_symlink_dirs("pending")
        self._check_capacity()
        # Liaison contenu (3c) : le hash des opérations figées entre
        # dans la cible que l'assertion signera. Cible fournie sans
        # hash = complétée ; hash incohérent avec les opérations
        # déposées = dépôt refusé (jamais signé à l'aveugle).
        try:
            ops_hash = operations_hash(operations)
        except CraftPlanMappingError as exc:
            raise _err(exc.code, exc.message) from exc
        target = preview.get("target") or {
            "project_id": preview["project_id"],
            "base_revision": preview["base_revision"],
            "result_revision": preview["result_revision"],
        }
        if not isinstance(target, Mapping):
            raise _err("invalid_argument", "cible de plan invalide")
        target = dict(target)
        if target.get("operations_hash") not in (None, ops_hash):
            raise _err(
                "plan_hash_mismatch",
                "operations_hash de la cible différent des opérations "
                "déposées : dépôt refusé.")
        target["operations_hash"] = ops_hash
        record = {
            "kind": "plan",
            "plan_id": preview["plan_id"],
            "plan_hash": preview["plan_hash"],
            "project_id": preview["project_id"],
            "actor_id": actor_id,
            # Registre : niveau, outil d'origine et cible exacte sont
            # figés à la demande et recopiés dans l'approbation.
            "approval_level": preview.get("approval_level", "plan"),
            "tool": "yourcut.plan_preview",
            "target": target,
            "operations_hash": ops_hash,
            # Résumé IA hors hash : étiqueté non fiable, jamais preuve.
            "summary_fr": summary,
            "summary_trusted": False,
            "summary_in_plan_hash": False,
            "base_revision": preview["base_revision"],
            "result_revision": preview["result_revision"],
            "operations": operations,
            "diff": preview.get("diff"),
            "created_at": preview.get("created_at"),
            "expires_at": preview.get("expires_at"),
            "status": "pending",
        }
        _atomic_write_json(self._path("pending", preview["plan_id"]), record)

    def deposit_action(self, record: Mapping[str, Any]) -> None:
        self._check_no_symlink_dirs("pending")
        self._check_capacity()
        _atomic_write_json(
            self._path("pending", record["approval_request_id"]), record)

    # -- lecture côté serveur ------------------------------------------------

    def pending(self, ident: str) -> Optional[dict[str, Any]]:
        subdir = "pending"
        if self.base.is_symlink() or self._dir(subdir).is_symlink():
            return None
        return _read_json_file(self._path(subdir, ident))

    def approval(self, ident: str) -> Optional[dict[str, Any]]:
        subdir = "approvals"
        if self.base.is_symlink() or self._dir(subdir).is_symlink():
            return None
        return _read_json_file(self._path(subdir, ident))

    def rejection(self, ident: str) -> Optional[dict[str, Any]]:
        subdir = "rejections"
        if self.base.is_symlink() or self._dir(subdir).is_symlink():
            return None
        return _read_json_file(self._path(subdir, ident))

    def consume(self, ident: str) -> None:
        if self.base.is_symlink():
            return
        for subdir in ("pending", "approvals", "rejections"):
            if self._dir(subdir).is_symlink():
                continue
            try:
                self._path(subdir, ident).unlink()
            except OSError:
                pass

    # -- résultats d'actions (rejeu idempotent) ------------------------------

    def action_result(self, key_hash: str) -> Optional[dict[str, Any]]:
        if self.base.is_symlink() or self._dir("actions").is_symlink():
            return None
        return _read_json_file(self._dir("actions") / f"{key_hash}.json")

    def store_action_result(self, key_hash: str,
                            record: Mapping[str, Any]) -> None:
        self._check_no_symlink_dirs("actions")
        _atomic_write_json(self._dir("actions") / f"{key_hash}.json",
                           record)

    # -- côté humain (CLI/GUI uniquement) -------------------------------------

    def list_pending(self) -> list[dict[str, Any]]:
        pending_dir = self._dir("pending")
        if not pending_dir.is_dir():
            return []
        records = []
        for path in sorted(pending_dir.glob("*.json")):
            record = _read_json_file(path)
            if record is not None:
                record = dict(record)
                record["approved"] = self.approval(
                    path.stem) is not None
                record["rejected"] = self.rejection(
                    path.stem) is not None
                records.append(record)
        return records

    # -- assertion signée (P0-3) -------------------------------------------

    def jti_store(self) -> "_approval.DurableJtiStore":
        return _approval.DurableJtiStore(self.base)

    def verify_signed(self, approval: Mapping[str, Any],
                      record: Mapping[str, Any], ident: str) -> dict:
        """Claims vérifiés de l'assertion, ou ``AgentLoopError``.

        Vérification stricte sous l'épingle publique de la racine :
        signature Ed25519, scope, ``plan_hash`` exact, niveau/outil/
        cible/acteur/projet figés à la demande, approbateur = session
        locale épinglée, expiration. Les champs extérieurs du fichier
        doivent égaler les claims signés (toute altération refuse).
        Ne consomme pas le ``jti`` (point d'engagement de l'appelant).
        """
        kind = record.get("kind")
        if kind == "plan":
            scope = _approval.SCOPE_WRITE_PATH
            plan_hash = record.get("plan_hash")
        elif kind == "action":
            scope = _approval.SCOPE_ACTION
            plan_hash = record.get("action_hash")
        else:
            raise _err("plan_not_approved",
                       "Demande d'approbation de type inconnu : refusée.")
        if _closed_for(record.get("tool"), record.get("params")):
            raise _err("approval_scope_closed",
                       "Publication/clonage fermés pour l'approbation "
                       "hors-ligne : refusés.")
        expires = record.get("expires_at")
        try:
            deadline = datetime.fromisoformat(expires)
            if deadline.tzinfo is None:
                raise ValueError("sans fuseau")
        except (TypeError, ValueError):
            raise _err("plan_not_approved",
                       "Demande illisible (expiration) : refusée.") \
                from None
        try:
            pin = _approval.load_pin(self.base)
            claims = _approval.verify_assertion(
                approval.get("assertion"), pin, scope=scope,
                plan_id=ident, plan_hash=plan_hash,
                project_id=record.get("project_id"),
                tool=record.get("tool"),
                approval_level=record.get("approval_level"),
                actor_id=record.get("actor_id"),
                target=record.get("target"),
                approver_id=local_approver_id(), deadline=deadline)
        except _approval.ApprovalAssertionError as exc:
            code = exc.code if exc.code in (
                "approval_scope_closed", "approval_replay") \
                else "plan_not_approved"
            raise _err(code, exc.message) from exc
        outer = {
            "id": ident, "kind": kind,
            "plan_hash": record.get("plan_hash"),
            "action_hash": record.get("action_hash"),
            "project_id": claims["project_id"],
            "approval_level": claims["approval_level"],
            "tool": claims["tool"], "target": claims["target"],
            "actor_id": claims["actor_id"],
            "approver_id": claims["sub"],
            "jti": claims["jti"], "kid": claims["kid"],
        }
        if any(approval.get(field) != value
               for field, value in outer.items()):
            raise _err("plan_not_approved",
                       "Fichier d'approbation altéré par rapport à "
                       "l'assertion signée : refusé.")
        return claims

    def approve(self, ident: str, *,
                expected_hash: str) -> dict[str, Any]:
        """Approuve en signant avec la clé appareil (geste humain).

        ``expected_hash`` est le hash du contenu exact que l'humain
        a vu (CLI/GUI) : il doit égaler, en comparaison constante,
        le ``plan_hash``/``action_hash`` de la demande relue ici.
        Absent, mal formé ou différent = refus, rien n'est signé
        (anti-TOCTOU : une demande échangée entre l'affichage et la
        signature n'est jamais approuvée à l'aveugle).
        Aucun paramètre d'identité : ni CLI ni GUI ne peuvent déclarer
        un approbateur. Niveau/outil/cible/hash sont recopiés de la
        demande figée dans l'assertion signée, jamais fournis par
        l'approbateur. Première approbation : création de la clé
        appareil (hors racine) et épingle publique dans la racine ;
        clé/épingle incohérentes ou racine clonée d'un autre appareil
        = refus fail-closed, jamais d'écrasement.
        """
        self._check_no_symlink_dirs("approvals")
        approver_id = local_approver_id()
        record = self.pending(ident)
        if record is None:
            raise _err("plan_not_found",
                       "Demande inconnue ou déjà consommée.")
        if approver_id == record.get("actor_id"):
            raise _err("approval_refused",
                       "Auto-approbation refusée : l'approbateur doit "
                       "différer de l'acteur de la demande.")
        if record.get("approval_level") not in _APPROVAL_LEVELS:
            raise _err("approval_refused",
                       "Demande sans niveau d'approbation valide : "
                       "refusée.")
        if _closed_for(record.get("tool"), record.get("params")):
            raise _err("approval_scope_closed",
                       "Publication/clonage fermés pour l'approbation "
                       "hors-ligne : refusés.")
        kind = record.get("kind")
        if kind == "plan":
            scope, plan_hash = _approval.SCOPE_WRITE_PATH, \
                record.get("plan_hash")
        elif kind == "action":
            scope, plan_hash = _approval.SCOPE_ACTION, \
                record.get("action_hash")
        else:
            raise _err("approval_refused",
                       "Demande de type inconnu : refusée.")
        if not isinstance(expected_hash, str) \
                or not re.fullmatch(r"sha256:[0-9a-f]{64}",
                                    expected_hash) \
                or not isinstance(plan_hash, str) \
                or not hmac.compare_digest(expected_hash, plan_hash):
            raise _err("plan_hash_mismatch",
                       "Hash approuvé différent du contenu exact de "
                       "la demande : rien signé. Relire la demande "
                       "(show) et approuver son hash exact.")
        diff = record.get("diff")
        if isinstance(diff, dict) and diff.get("truncated"):
            raise _err("diff_truncated",
                       "Diff tronqué : approbation refusée, l'humain "
                       "ne voit pas tout le changement.")
        expires = record.get("expires_at")
        if not isinstance(expires, str):
            raise _err("invalid_argument",
                       "Demande illisible (expiration absente).")
        try:
            deadline = datetime.fromisoformat(expires)
            if deadline.tzinfo is None:
                raise ValueError("sans fuseau")
            if _now() >= deadline:
                raise _err("plan_expired",
                           "Demande expirée : refaire un aperçu.")
        except ValueError:
            raise _err("invalid_argument",
                       "Demande illisible (expiration).") from None
        existing = self.approval(ident)
        if existing is not None:
            # Double-clic humain : idempotent seulement si l'assertion
            # existante vérifie encore ; altérée/forgée = refus net,
            # jamais de réémission silencieuse par-dessus.
            self.verify_signed(existing, record, ident)
            return existing
        try:
            key = _approval.load_or_create_device_key()
            _approval.ensure_pin(self.base, key, approver_id)
            assertion, claims = _approval.sign_assertion(
                key, scope=scope, plan_id=ident, plan_hash=plan_hash,
                project_id=record.get("project_id"),
                tool=record.get("tool"),
                approval_level=record.get("approval_level"),
                actor_id=record.get("actor_id"),
                target=record.get("target"),
                approver_id=approver_id, expires_at=deadline)
        except _approval.ApprovalAssertionError as exc:
            raise _err(exc.code, exc.message) from exc
        approval = {
            "id": ident,
            "kind": kind,
            "plan_hash": record.get("plan_hash"),
            "action_hash": record.get("action_hash"),
            "project_id": record.get("project_id"),
            "approval_level": record.get("approval_level"),
            "tool": record.get("tool"),
            "target": record.get("target"),
            "actor_id": record.get("actor_id"),
            "approver_id": approver_id,
            "approved_at": _now().isoformat(),
            "expires_at": expires,
            "assertion": assertion,
            "jti": claims["jti"],
            "kid": claims["kid"],
            "alg": "ed25519",
        }
        _atomic_write_json(self._path("approvals", ident), approval)
        try:
            self._path("rejections", ident).unlink()
        except OSError:
            pass
        return approval

    def reject(self, ident: str) -> dict[str, Any]:
        self._check_no_symlink_dirs("rejections")
        approver_id = local_approver_id()
        record = self.pending(ident)
        if record is None:
            raise _err("plan_not_found",
                       "Demande inconnue ou déjà consommée.")
        rejection = {"id": ident, "approver_id": approver_id,
                     "approval_level": record.get("approval_level"),
                     "tool": record.get("tool"),
                     "target": record.get("target"),
                     "rejected_at": _now().isoformat()}
        _atomic_write_json(self._path("rejections", ident), rejection)
        try:
            self._path("approvals", ident).unlink()
        except OSError:
            pass
        return rejection


# ---------------------------------------------------------------------------
# Pont bundle <-> état documentaire
# ---------------------------------------------------------------------------

def _ticks_to_ms(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _err("write_not_available",
                   f"{where} : ticks entiers >= 0 requis pour écrire.")
    if value % _TICKS_PER_MS:
        raise _err(
            "write_not_available",
            f"{where} : temps non aligné sur la milliseconde ; "
            "écriture refusée plutôt qu'arrondie.")
    return value // _TICKS_PER_MS


def _check_state_id(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _err("write_not_available",
                   f"{where} : identifiant stable requis pour écrire.")
    return value


def _derive_speed(value: Any, clip_id: str) -> dict[str, int]:
    """Vitesse bundle → rationnel réduit ``{num, den}`` borné [1/8, 8].

    Formes acceptées : ``{num, den}`` entiers, nombre (lu en décimal
    exact via ``str`` : 0.1 = 1/10, jamais le flottant binaire).
    Tout le reste — illisible, dénominateur > 1000 après réduction,
    hors bornes du rendu — refuse l'écriture plutôt que d'arrondir.
    """
    ratio = None
    if isinstance(value, dict):
        num, den = value.get("num"), value.get("den")
        if all(isinstance(v, int) and not isinstance(v, bool)
               for v in (num, den)) and den:
            ratio = Fraction(num, den)
    elif isinstance(value, (int, float)) \
            and not isinstance(value, bool):
        try:
            ratio = Fraction(str(value))
        except (ValueError, ZeroDivisionError):
            ratio = None
    if ratio is None or not Fraction(1, 8) <= ratio <= 8 \
            or ratio.numerator > 1000 or ratio.denominator > 1000:
        raise _err(
            "write_not_available",
            f"clip {clip_id} : speed {value!r} illisible ou hors "
            "[1/8, 8] ; écriture refusée plutôt que vitesse fausse.")
    return {"num": ratio.numerator, "den": ratio.denominator}


def derive_state(doc: Mapping[str, Any]) -> dict[str, Any]:
    """État documentaire WritePath dérivé du bundle (ou refus honnête)."""
    timelines = [t for t in doc.get("timelines") or []
                 if isinstance(t, dict)]
    # Lot wave2-x02 : les timelines miroir des séquences du
    # projet (id = sequence_id) ne sont pas des timelines
    # éditables concurrentes ; leurs clips vivent dans
    # doc["sequences"], dérivés ci-dessous.
    _seq_ids = {e.get("id") for e in doc.get("sequences") or []
                if isinstance(e, dict)}
    clips: dict[str, Any] = {}
    for index, timeline in enumerate(timelines):
        entries = [c for c in timeline.get("clips") or []
                   if isinstance(c, dict)]
        if index > 0 and timeline.get("id") in _seq_ids:
            continue
        if index > 0 and entries:
            raise _err(
                "write_not_available",
                "Plusieurs timelines avec clips : écriture MCP non "
                "modélisée pour ce bundle.")
        if index > 0:
            continue
        for clip in entries:
            clip_id = _check_state_id(clip.get("id"), "clip")
            if clip_id in clips:
                raise _err("write_not_available",
                           f"clip dupliqué dans le bundle : {clip_id}")
            track = clip.get("track") or clip.get("track_id")
            asset = clip.get("asset") or clip.get("asset_id")
            clips[clip_id] = {
                "track_id": _check_state_id(track, f"clip {clip_id} piste"),
                "asset_id": _check_state_id(asset, f"clip {clip_id} asset"),
                "start_ms": _ticks_to_ms(
                    clip.get("start_ticks"), f"clip {clip_id} début"),
                "duration_ms": _ticks_to_ms(
                    clip.get("duration_ticks"), f"clip {clip_id} durée"),
                "source_in_ms": _ticks_to_ms(
                    clip.get("source_in_ticks", 0),
                    f"clip {clip_id} source_in"),
                "speed": _derive_speed(clip.get("speed", 1), clip_id),
                "gain_db": clip.get("gain_db", 0.0),
            }
            if isinstance(clips[clip_id]["gain_db"], bool) or not isinstance(
                    clips[clip_id]["gain_db"], (int, float)):
                raise _err("write_not_available",
                           f"clip {clip_id} : gain_db numérique requis.")
            if clips[clip_id]["duration_ms"] <= 0:
                raise _err("write_not_available",
                           f"clip {clip_id} : durée nulle.")
            # Verrou audio-only (P1-7) porté dans l'état : un
            # clip.move ultérieur vers V1 sera refusé par
            # l'invariant d'état final, même sans re-lire l'asset.
            _asset_entry = next(
                (a for a in doc.get("assets") or []
                 if isinstance(a, dict) and a.get("id") == asset), None)
            if _is_audio_only_asset(_asset_entry) \
                    or clip.get("audio_only") is True:
                clips[clip_id]["audio_only"] = True
            # Lot wave32 : pitch/tempo/cutaway bundle -> état.
            for _field in ("pitch_cents", "music_tempo_milli",
                           "music_bpm_milli", "music_target_bpm_milli",
                           "music_offset_ms", "role", "cutaway_of"):
                if _field in clip:
                    clips[clip_id][_field] = clip[_field]
            for flag in ("reversed", "selected"):
                if clip.get(flag) is True:
                    clips[clip_id][flag] = True
                elif flag in clip and not isinstance(clip[flag], bool):
                    raise _err("write_not_available",
                               f"clip {clip_id} : {flag} booléen requis.")
            if clip.get("linked_clip"):
                clips[clip_id]["linked_clip_id"] = _check_state_id(
                    clip["linked_clip"], f"clip {clip_id} liaison")
            if clip.get("nested_sequence_id"):
                clips[clip_id]["nested_sequence_id"] = \
                    _check_state_id(
                        clip["nested_sequence_id"],
                        f"clip {clip_id} séquence imbriquée")
            if "source_duration_ticks" in clip:
                # Borne média portée par le bundle (probe) : dérivée
                # exacte, refus si illisible plutôt que borne fausse.
                clips[clip_id]["source_duration_ms"] = _ticks_to_ms(
                    clip.get("source_duration_ticks"),
                    f"clip {clip_id} source_duration")
                if clips[clip_id]["source_duration_ms"] <= 0:
                    raise _err(
                        "write_not_available",
                        f"clip {clip_id} : source_duration nulle.")
            # Lot wave09 précomposition (322/323) : portée
            # bundle -> état, ids validés comme les autres.
            for _field in ("precomp_id", "precomp_parent_id"):
                if clip.get(_field) is not None:
                    clips[clip_id][_field] = _check_state_id(
                        clip.get(_field),
                        f"clip {clip_id} {_field}")
    tracks = [t for t in doc.get("captions") or [] if isinstance(t, dict)]
    with_cues = [t for t in tracks
                 if any(isinstance(c, dict) for c in t.get("cues") or [])]
    if len(with_cues) > 1:
        raise _err(
            "write_not_available",
            "Plusieurs pistes de sous-titres avec cues : écriture MCP "
            "non modélisée pour ce bundle.")
    captions: dict[str, Any] = {}
    if with_cues:
        for cue in with_cues[0].get("cues") or []:
            if not isinstance(cue, dict):
                continue
            cue_id = _check_state_id(cue.get("id"), "cue")
            text = cue.get("text")
            if not isinstance(text, str) or not text.strip():
                raise _err("write_not_available",
                           f"cue {cue_id} : texte requis pour écrire.")
            entry = {
                "start_ms": _ticks_to_ms(
                    cue.get("start_ticks"), f"cue {cue_id} début"),
                "end_ms": _ticks_to_ms(
                    cue.get("end_ticks"), f"cue {cue_id} fin"),
                "text": text,
            }
            # Style fermé (vague 12) bundle -> état ; la validation
            # d'état (core) refuse toute valeur hors catalogue.
            style = cue.get("style")
            if isinstance(style, dict):
                for field_name in ("font_family", "font_size_px",
                                   "text_color", "background_color",
                                   "position", "max_lines", "rewrap", "style_preset",
                                   "language", "caption_animation",
                                   "caption_dynamic", "caption_karaoke",
                                   "spell_issue_count",
                                   "linguistic_issue_count",
                                   "translation_unknown_count"):
                    if field_name in style:
                        entry[field_name] = style[field_name]
            captions[cue_id] = entry
    effects: dict[str, Any] = {}
    for entry in doc.get("effects") or []:
        if not isinstance(entry, dict):
            continue
        effect_id = _check_state_id(entry.get("id"), "effet")
        kind = entry.get("effect_kind") or entry.get("effect")
        if kind not in _EFFECT_KINDS:
            raise _err(
                "write_not_available",
                f"effet {effect_id} : kind {kind!r} hors catalogue "
                "d'opérations, écriture refusée plutôt que perte.")
        intensity = entry.get("intensity")
        if intensity is None and isinstance(entry.get("params"), dict):
            intensity = entry["params"].get("intensity")
        if isinstance(intensity, bool) \
                or not isinstance(intensity, (int, float)):
            raise _err("write_not_available",
                       f"effet {effect_id} : intensity numérique requise.")
        effect_state = {
            "clip_id": _check_state_id(
                entry.get("clip") or entry.get("clip_id"),
                f"effet {effect_id} clip"),
            "effect_kind": kind,
            "intensity": float(intensity),
        }
        # Paramètres fins (P0-4) : portés bundle <-> état, validés ;
        # invalides = écriture refusée plutôt que perte silencieuse.
        raw_params = entry.get("params") if isinstance(
            entry.get("params"), dict) else {}
        known = {f for spec in _EFFECT_PARAM_SPECS.values()
                 for f in spec} | {"preset"} \
            | set(_EFFECT_PARAM_ALIASES.get(kind, {}))
        fine = {k: v for k, v in raw_params.items()
                if k in known and not isinstance(v, dict)}
        if fine and kind != "text_center":
            try:
                effect_state["params"] = _validate_effect_params(
                    kind, fine)
            except ValueError as exc:
                raise _err(
                    "write_not_available",
                    f"effet {effect_id} : {exc}") from None
        frames = _derive_keyframes(entry, effect_id)
        if frames:
            effect_state["keyframes"] = frames
        # Vague 36 : ordre/activation bundle -> état.
        if "order" in entry:
            effect_state["order"] = entry["order"]
        if "enabled" in entry:
            effect_state["enabled"] = entry["enabled"]
        effects[effect_id] = effect_state
    state: dict[str, Any] = {"clips": clips, "captions": captions,
                             "effects": effects}
    # Vague 36 : préréglages d'effets du projet bundle -> état.
    presets: dict[str, Any] = {}
    for entry in doc.get("effect_presets") or []:
        if not isinstance(entry, dict):
            continue
        preset_id = _check_state_id(entry.get("id"), "préréglage")
        kind = entry.get("effect_kind") or entry.get("effect")
        if kind not in _EFFECT_KINDS:
            raise _err(
                "write_not_available",
                f"préréglage {preset_id} : kind {kind!r} hors "
                "catalogue, écriture refusée plutôt que perte.")
        intensity = entry.get("intensity")
        if isinstance(intensity, bool) or not isinstance(
                intensity, (int, float)):
            raise _err("write_not_available",
                       f"préréglage {preset_id} : intensity "
                       "numérique requise.")
        preset_state: dict[str, Any] = {
            "effect_kind": kind, "intensity": float(intensity)}
        raw_params = entry.get("params") if isinstance(
            entry.get("params"), dict) else {}
        known = {f for spec in _EFFECT_PARAM_SPECS.values()
                 for f in spec} | {"preset"} \
            | set(_EFFECT_PARAM_ALIASES.get(kind, {}))
        fine = {k: v for k, v in raw_params.items()
                if k in known and not isinstance(v, dict)}
        if fine and kind != "text_center":
            try:
                preset_state["params"] = _validate_effect_params(
                    kind, fine)
            except ValueError as exc:
                raise _err(
                    "write_not_available",
                    f"préréglage {preset_id} : {exc}") from None
        if "order" in entry:
            preset_state["order"] = entry["order"]
        if "enabled" in entry:
            preset_state["enabled"] = entry["enabled"]
        presets[preset_id] = preset_state
    if presets:
        state["effect_presets"] = presets
    transitions = _derive_transitions(doc)
    if transitions:
        state["transitions"] = transitions
    texts = _derive_texts(doc)
    if texts:
        state["texts"] = texts
    # Lot timeline ops : état des pistes, marqueurs, réglages
    # (magnétique/in-out/boucle/tête) portés par la 1re timeline.
    if timelines:
        tl = timelines[0]
        tracks_state = {}
        for entry in tl.get("tracks_state") or []:
            if not isinstance(entry, dict):
                raise _err("write_not_available",
                           "tracks_state illisible pour écrire.")
            tid = _check_state_id(entry.get("id"), "piste")
            track_entry = {
                "locked": bool(entry.get("locked", False)),
                "enabled": bool(entry.get("enabled", True)),
                "hidden": bool(entry.get("hidden", False))}
            # Lot wave2-x02 : piste spéciale (122-125) relue
            # telle quelle ; bornes en ticks dans le bundle.
            if entry.get("kind"):
                track_entry["kind"] = entry["kind"]
                track_entry["start_ms"] = _ticks_to_ms(
                    entry.get("start_ticks"),
                    f"piste {tid} début")
                track_entry["duration_ms"] = _ticks_to_ms(
                    entry.get("duration_ticks"),
                    f"piste {tid} durée")
                for key in ("target_track_id", "effect_kind",
                            "intensity", "shape", "radius",
                            "strength", "opacity"):
                    if key in entry:
                        track_entry[key] = entry[key]
            tracks_state[tid] = track_entry
        if tracks_state:
            state["tracks"] = tracks_state
        markers = {}
        for entry in tl.get("markers") or []:
            if not isinstance(entry, dict):
                raise _err("write_not_available",
                           "marqueur illisible pour écrire.")
            mid = _check_state_id(entry.get("id"), "marqueur")
            marker = {
                "at_ms": _ticks_to_ms(entry.get("at_ticks"),
                                      f"marqueur {mid} position"),
                "color": entry.get("color", "yellow"),
                "kind": entry.get("kind", "note")}
            if entry.get("comment"):
                marker["comment"] = entry["comment"]
            markers[mid] = marker
        if markers:
            state["markers"] = markers
        raw_settings = tl.get("timeline_settings")
        if isinstance(raw_settings, dict) and raw_settings:
            settings = {}
            for key in ("magnetic_enabled", "loop_enabled"):
                if key in raw_settings:
                    settings[key] = bool(raw_settings[key])
            if "snap_threshold_ms" in raw_settings:
                settings["snap_threshold_ms"] = int(
                    raw_settings["snap_threshold_ms"])
            for key in ("in_ms", "out_ms", "playhead_ms",
                        "loop_in_ms", "loop_out_ms"):
                ticks_key = key[:-3] + "_ticks"
                if ticks_key in raw_settings:
                    settings[key] = _ticks_to_ms(
                        raw_settings[ticks_key],
                        f"timeline_settings {key}")
            if settings:
                state["timeline_settings"] = {"main": settings}
    # Lot wave2-x02 : séquences du projet (131-133).
    sequences: dict[str, Any] = {}
    for entry in doc.get("sequences") or []:
        if not isinstance(entry, dict):
            raise _err("write_not_available",
                       "séquence illisible pour écrire.")
        sid = _check_state_id(entry.get("id"), "séquence")
        fps = entry.get("fps") or {}
        seq_clips: dict[str, Any] = {}
        for raw in entry.get("clips") or []:
            if not isinstance(raw, dict):
                raise _err("write_not_available",
                           f"séquence {sid} : clip illisible.")
            cid = _check_state_id(raw.get("id"),
                                  f"séquence {sid} clip")
            seq_clip = {
                "asset_id": _check_state_id(
                    raw.get("asset") or raw.get("asset_id"),
                    f"séquence {sid} clip {cid} asset"),
                "track_id": _check_state_id(
                    raw.get("track") or raw.get("track_id"),
                    f"séquence {sid} clip {cid} piste"),
                "start_ms": _ticks_to_ms(
                    raw.get("start_ticks"),
                    f"séquence {sid} clip {cid} début"),
                "duration_ms": _ticks_to_ms(
                    raw.get("duration_ticks"),
                    f"séquence {sid} clip {cid} durée")}
            if raw.get("nested_sequence_id"):
                seq_clip["nested_sequence_id"] = _check_state_id(
                    raw["nested_sequence_id"],
                    f"séquence {sid} clip {cid} imbriquée")
            seq_clips[cid] = seq_clip
        sequences[sid] = {
            "width": entry.get("width"),
            "height": entry.get("height"),
            "fps_num": fps.get("num", entry.get("fps_num")),
            "fps_den": fps.get("den", entry.get("fps_den")),
            "clips": seq_clips}
    if sequences:
        state["sequences"] = sequences
    return state


def _derive_keyframes(entry: Mapping[str, Any],
                      effect_id: str) -> dict[str, Any]:
    """params.<propriété>.keyframes[] bundle -> état keyframes.

    Toute forme illisible (propriété hors catalogue, value_milli
    absent, ticks non alignés ms, interpolation inconnue, doublon)
    refuse l'écriture plutôt que de perdre une image-clé en silence.
    """
    params = entry.get("params")
    if not isinstance(params, dict):
        return {}
    frames: dict[str, Any] = {}
    for prop, param in params.items():
        if not isinstance(param, dict) or "keyframes" not in param:
            continue
        if prop not in _KEYFRAME_PROPERTIES:
            raise _err(
                "write_not_available",
                f"effet {effect_id} : keyframes sur propriété {prop!r} "
                "hors catalogue, écriture refusée plutôt que perte.")
        raw = param["keyframes"]
        if not isinstance(raw, list):
            raise _err("write_not_available",
                       f"effet {effect_id} : keyframes {prop} liste "
                       "requise pour écrire.")
        for frame in raw:
            if prop == "mask":
                # Candidate 357 : mask_milli + mask_mode, jamais
                # value_milli ; forme illisible = refus, pas perte.
                if not isinstance(frame, dict) \
                        or "value_milli" in frame \
                        or frame.get("interpolation", "ease_in_out") \
                        not in _INTERPOLATIONS:
                    raise _err(
                        "write_not_available",
                        f"effet {effect_id} : keyframe mask illisible "
                        "(mask_milli + mask_mode requis).")
                milli = frame.get("mask_milli")
                encoded = {**milli, "mode": frame.get("mask_mode")} \
                    if isinstance(milli, dict) else None
                try:
                    value = _mask_from_milli(encoded)
                except ValueError as exc:
                    raise _err(
                        "write_not_available",
                        f"effet {effect_id} : keyframe mask "
                        f"illisible ({exc}).") from None
                at_ms = _ticks_to_ms(
                    frame.get("ticks"),
                    f"effet {effect_id} keyframe mask")
                key = f"mask@{at_ms}"
                if key in frames:
                    raise _err("write_not_available",
                               f"effet {effect_id} : keyframe "
                               f"dupliquée {key}.")
                frames[key] = {
                    "property": prop, "at_ms": at_ms, "value": value,
                    "interpolation": frame.get(
                        "interpolation", "ease_in_out")}
                continue
            if not isinstance(frame, dict) \
                    or "mask_milli" in frame or "mask_mode" in frame \
                    or frame.get("interpolation", "linear") \
                    not in _INTERPOLATIONS:
                raise _err(
                    "write_not_available",
                    f"effet {effect_id} : keyframe {prop} illisible "
                    "(interpolation fermée requise).")
            if prop == "color":
                rgb = frame.get("color_rgb")
                if "value_milli" in frame or not (
                        isinstance(rgb, list) and len(rgb) == 3
                        and all(isinstance(c, int)
                                and not isinstance(c, bool)
                                and 0 <= c <= 255 for c in rgb)):
                    raise _err(
                        "write_not_available",
                        f"effet {effect_id} : keyframe color illisible "
                        "(color_rgb [R,G,B] 0..255 requis, "
                        "value_milli interdit).")
                value = "#%02X%02X%02X" % tuple(rgb)
            elif isinstance(frame.get("value_milli"), bool) \
                    or not isinstance(frame.get("value_milli"), int) \
                    or "color_rgb" in frame:
                raise _err(
                    "write_not_available",
                    f"effet {effect_id} : keyframe {prop} illisible "
                    "(value_milli entier requis, color_rgb interdit).")
            else:
                value = frame["value_milli"] / 1000
            at_ms = _ticks_to_ms(
                frame.get("ticks"), f"effet {effect_id} keyframe {prop}")
            key = f"{prop}@{at_ms}"
            if key in frames:
                raise _err("write_not_available",
                           f"effet {effect_id} : keyframe dupliquée "
                           f"{key}.")
            frames[key] = {
                "property": prop, "at_ms": at_ms, "value": value,
                "interpolation": frame.get("interpolation", "linear")}
    return frames


def _derive_transitions(doc: Mapping[str, Any]) -> dict[str, Any]:
    transitions: dict[str, Any] = {}
    for entry in doc.get("transitions") or []:
        if not isinstance(entry, dict):
            raise _err("write_not_available",
                       "transition bundle illisible pour écrire.")
        tid = _check_state_id(entry.get("id"), "transition")
        if tid in transitions:
            raise _err("write_not_available",
                       f"transition dupliquée dans le bundle : {tid}")
        kind = entry.get("kind")
        if kind not in _TRANSITION_KINDS:
            raise _err("write_not_available",
                       f"transition {tid} : kind {kind!r} hors "
                       "catalogue, écriture refusée plutôt que perte.")
        state_entry = {
            "from_clip_id": _check_state_id(
                entry.get("from_clip"), f"transition {tid} from_clip"),
            "to_clip_id": _check_state_id(
                entry.get("to_clip"), f"transition {tid} to_clip"),
            "transition_kind": kind,
            "duration_ms": _ticks_to_ms(
                entry.get("duration_ticks"), f"transition {tid} durée"),
        }
        if "direction" in entry:
            if entry["direction"] not in _DIRECTIONS:
                raise _err("write_not_available",
                           f"transition {tid} : direction inconnue.")
            state_entry["direction"] = entry["direction"]
        if "color" in entry:
            if kind != "dip_to_color" or not isinstance(
                    entry["color"], str) \
                    or not _COLOR_RE.match(entry["color"]):
                raise _err("write_not_available",
                           f"transition {tid} : color #RRGGBB "
                           "réservée à dip_to_color.")
            state_entry["color"] = entry["color"].upper()
        transitions[tid] = state_entry
    return transitions


def _derive_texts(doc: Mapping[str, Any]) -> dict[str, Any]:
    texts: dict[str, Any] = {}
    for entry in doc.get("texts") or []:
        if not isinstance(entry, dict):
            raise _err("write_not_available",
                       "texte bundle illisible pour écrire.")
        text_id = _check_state_id(entry.get("id"), "texte")
        if text_id in texts:
            raise _err("write_not_available",
                       f"texte dupliqué dans le bundle : {text_id}")
        text = entry.get("text")
        position = entry.get("position", "center")
        if not isinstance(text, str) or not text.strip() \
                or position not in _TEXT_POSITIONS \
                or ("template" in entry
                    and entry["template"] not in _TEXT_TEMPLATES):
            raise _err("write_not_available",
                       f"texte {text_id} : texte/position/template "
                       "hors catalogue, écriture refusée plutôt "
                       "que perte.")
        state_entry = {
            "track_id": _check_state_id(
                entry.get("track"), f"texte {text_id} piste"),
            "start_ms": _ticks_to_ms(
                entry.get("start_ticks"), f"texte {text_id} début"),
            "end_ms": _ticks_to_ms(
                entry.get("end_ticks"), f"texte {text_id} fin"),
            "text": text, "position": position,
        }
        if "template" in entry:
            state_entry["template_id"] = entry["template"]
        # Texte mot par mot (P2-11) / pop sans fondu : round-trip
        # bundle -> état, valeur hors catalogue = écriture
        # refusée, pas de perte.
        if "reveal" in entry:
            if entry["reveal"] not in ("word_by_word", "pop"):
                raise _err("write_not_available",
                           f"texte {text_id} : reveal hors "
                           "catalogue, écriture refusée plutôt "
                           "que perte.")
            state_entry["reveal"] = entry["reveal"]
        for key in ("reveal_frames", "opacity", "pop_frames",
                    "pop_scale", "pop_overshoot", "pop_easing",
                    "letter_spacing_px", "text_align",
                    "text_color", "stroke_width_px",
                    "shadow_depth_px", "glow_strength",
                    "font_family", "font_size_px",
                    "font_weight", "line_spacing_px",
                    "text_gradient", "reflection_strength",
                    "language", "spell_issue_count",
                    "linguistic_issue_count",
                    "translation_unknown_count"):
            if key in entry:
                state_entry[key] = entry[key]
        texts[text_id] = state_entry
    return texts


def _check_audio_only_operations(doc: Mapping[str, Any],
                                 operations: Any) -> None:
    """Verrou de piste audio-only (P1-7) avant preview/apply.

    Croise les opérations du plan avec les assets du bundle : un
    asset ``audio_only`` (son seul, image interdite) ne peut être ni
    ajouté ni déplacé hors piste audio A1/A2…, même si le plan omet
    le flag ``audio_only`` de clip.add. Refus typé avant toute
    demande d'approbation / tout commit journal.
    """
    audio_only_assets = {
        a.get("id") for a in doc.get("assets") or []
        if isinstance(a, dict) and _is_audio_only_asset(a)}
    if not audio_only_assets or not isinstance(operations, list):
        return
    # État courant clip -> (asset, piste), puis simulation du lot.
    clips: dict[str, tuple[Any, Any]] = {}
    for timeline in doc.get("timelines") or []:
        if not isinstance(timeline, dict):
            continue
        for clip in timeline.get("clips") or []:
            if isinstance(clip, dict) and clip.get("id"):
                clips[clip["id"]] = (
                    clip.get("asset") or clip.get("asset_id"),
                    clip.get("track") or clip.get("track_id"))
    for operation in operations:
        if not isinstance(operation, dict):
            continue
        kind = operation.get("op") or operation.get("kind")
        params = operation.get("params") or {}
        if not isinstance(params, dict):
            continue
        if kind == "clip.add":
            clips[params.get("clip_id")] = (
                params.get("asset_id"), params.get("track_id"))
        elif kind == "clip.move" and params.get("clip_id") in clips:
            asset_id, _track = clips[params["clip_id"]]
            clips[params["clip_id"]] = (asset_id, params.get("track_id"))
        elif kind == "clip.split" and params.get("clip_id") in clips:
            clips[params.get("new_clip_id")] = clips[params["clip_id"]]
        elif kind == "clip.remove":
            clips.pop(params.get("clip_id"), None)
    for clip_id, (asset_id, track) in clips.items():
        if asset_id in audio_only_assets \
                and _track_role(track) != "audio":
            raise _err(
                "audio_only_track_locked",
                f"Clip {clip_id} : asset audio-only {asset_id} "
                f"(son seul, image interdite) sur piste {track!r} ; "
                "placement refusé, piste audio A1/A2… obligatoire.")


def _merge_state_into_doc(doc: dict[str, Any], state: Mapping[str, Any],
                          revision: int, label: str) -> dict[str, Any]:
    """Réécrit l'état dans le document, champs inconnus préservés."""
    out = copy.deepcopy(doc)
    clips = state["clips"]
    effects = state["effects"]
    timelines = [t for t in out.get("timelines") or []
                 if isinstance(t, dict)]
    if not timelines:
        timelines = [{"id": "tl_mcp", "name": "Timeline MCP",
                      "sequence_id": "mcp", "clips": []}]
        out["timelines"] = timelines
    existing = {c.get("id"): c for c in timelines[0].get("clips") or []
                if isinstance(c, dict)}
    merged_clips = []
    for clip_id in sorted(clips, key=lambda cid: (
            clips[cid]["track_id"], clips[cid]["start_ms"], cid)):
        clip = clips[clip_id]
        entry = copy.deepcopy(existing.get(clip_id) or {
            "id": clip_id, "source_in_ticks": 0, "speed": 1})
        entry.update({
            "id": clip_id,
            "track": clip["track_id"],
            "asset": clip["asset_id"],
            "start_ticks": clip["start_ms"] * _TICKS_PER_MS,
            "duration_ticks": clip["duration_ms"] * _TICKS_PER_MS,
            # Offset source porté par l'état (tâche 8b) : un clip né
            # d'un split démarre dans le média à la coupe, pas à 0.
            # Absence (état journalisé avant le champ) = 0.
            "source_in_ticks": clip.get("source_in_ms", 0) * _TICKS_PER_MS,
            # Vitesse rationnelle portée par l'état (absence legacy
            # = 1/1) ; le rendu la lit telle quelle.
            "speed": dict(clip.get("speed") or {"num": 1, "den": 1}),
            "gain_db": clip["gain_db"],
            # Vague 36 : ordre d'empilement (order, absent=500,
            # puis id) = ordre de rendu du clip.
            "effects": sorted(
                (eid for eid, e in effects.items()
                 if e["clip_id"] == clip_id),
                key=lambda eid: (
                    effects[eid].get("order", 500), eid)),
        })
        if "source_duration_ms" in clip:
            # Borne média réécrite en ticks ; absence dans l'état =
            # pas de borne, aucun résidu fantôme dans le bundle.
            entry["source_duration_ticks"] = (
                clip["source_duration_ms"] * _TICKS_PER_MS)
        else:
            entry.pop("source_duration_ticks", None)
        # Verrou audio-only du clip (vague 9, bug trouvé par
        # harnais) : sans réécriture dans le bundle, derive_state
        # perdait le flag (asset audio ordinaire sans flag import)
        # et toute écriture suivante refusait bundle_diverged.
        if clip.get("audio_only") is True:
            entry["audio_only"] = True
        else:
            entry.pop("audio_only", None)
        # Lot wave32 + wave09 : pitch/tempo/cutaway/précomp
        # état -> bundle, absence = aucun résidu fantôme.
        for _field in ("pitch_cents", "music_tempo_milli",
                       "music_bpm_milli", "music_target_bpm_milli",
                       "music_offset_ms", "role", "cutaway_of",
                       "precomp_id", "precomp_parent_id"):
            if clip.get(_field) not in (None, ""):
                entry[_field] = clip[_field]
            else:
                entry.pop(_field, None)
        for flag in ("reversed", "selected"):
            if clip.get(flag) is True:
                entry[flag] = True
            else:
                entry.pop(flag, None)
        if clip.get("linked_clip_id"):
            entry["linked_clip"] = clip["linked_clip_id"]
        else:
            entry.pop("linked_clip", None)
        if clip.get("nested_sequence_id"):
            entry["nested_sequence_id"] = \
                clip["nested_sequence_id"]
        else:
            entry.pop("nested_sequence_id", None)
        merged_clips.append(entry)
    timelines[0]["clips"] = merged_clips
    if state.get("tracks") or "tracks_state" in timelines[0]:
        def _track_out(tid, entry):
            out_entry = {"id": tid, **entry}
            if entry.get("kind"):
                out_entry["start_ticks"] = \
                    entry["start_ms"] * _TICKS_PER_MS
                out_entry["duration_ticks"] = \
                    entry["duration_ms"] * _TICKS_PER_MS
                out_entry.pop("start_ms", None)
                out_entry.pop("duration_ms", None)
            return out_entry
        timelines[0]["tracks_state"] = [
            _track_out(tid, state["tracks"][tid])
            for tid in sorted(state.get("tracks") or {})]
    if state.get("markers") or "markers" in timelines[0]:
        timelines[0]["markers"] = [
            {"id": mid,
             "at_ticks": m["at_ms"] * _TICKS_PER_MS,
             "color": m.get("color", "yellow"),
             "kind": m.get("kind", "note"),
             **({"comment": m["comment"]} if m.get("comment")
                else {})}
            for mid, m in sorted(
                (state.get("markers") or {}).items(),
                key=lambda item: (item[1]["at_ms"], item[0]))]
    settings = (state.get("timeline_settings") or {}).get("main")
    if settings or "timeline_settings" in timelines[0]:
        out_settings = {}
        for key in ("magnetic_enabled", "loop_enabled",
                    "snap_threshold_ms"):
            if settings and key in settings:
                out_settings[key] = settings[key]
        for key in ("in_ms", "out_ms", "playhead_ms",
                    "loop_in_ms", "loop_out_ms"):
            if settings and key in settings:
                out_settings[key[:-3] + "_ticks"] = (
                    settings[key] * _TICKS_PER_MS)
        timelines[0]["timeline_settings"] = out_settings

    # Lot wave2-x02 : séquences du projet + timeline miroir par
    # séquence (id = sequence_id, réglages propres) pour que
    # timeline_get/render timeline_id les lisent/rendent avec
    # les outils existants. Clips miroir préfixés (ids uniques).
    if state.get("sequences") or "sequences" in out:
        seqs = state.get("sequences") or {}
        out["sequences"] = [{
            "id": sid, "width": seq["width"],
            "height": seq["height"],
            "fps": {"num": seq["fps_num"],
                    "den": seq["fps_den"]},
            "clips": [{
                "id": cid, "track": c["track_id"],
                "asset": c["asset_id"],
                "start_ticks": c["start_ms"] * _TICKS_PER_MS,
                "source_in_ticks": 0,
                "duration_ticks":
                    c["duration_ms"] * _TICKS_PER_MS,
                "speed": 1, "effects": [], "gain_db": 0,
                **({"nested_sequence_id":
                    c["nested_sequence_id"]}
                   if c.get("nested_sequence_id") else {})}
                for cid, c in sorted(
                    seq["clips"].items(),
                    key=lambda kv: (kv[1]["start_ms"], kv[0]))]}
            for sid, seq in sorted(seqs.items())]
        mirrors = []
        for sid, seq in sorted(seqs.items()):
            mirrors.append({
                "id": sid, "name": f"Séquence {sid}",
                "sequence_id": sid,
                "settings": {
                    "width": seq["width"],
                    "height": seq["height"],
                    "fps": {"num": seq["fps_num"],
                            "den": seq["fps_den"]}},
                "clips": [{
                    "id": f"{sid}__{cid}",
                    "track": c["track_id"],
                    "asset": c["asset_id"],
                    "start_ticks":
                        c["start_ms"] * _TICKS_PER_MS,
                    "source_in_ticks": 0,
                    "duration_ticks":
                        c["duration_ms"] * _TICKS_PER_MS,
                    "speed": 1, "effects": [], "gain_db": 0,
                    **({"nested_sequence_id":
                        c["nested_sequence_id"]}
                       if c.get("nested_sequence_id")
                       else {})}
                    for cid, c in sorted(
                        seq["clips"].items(),
                        key=lambda kv: (kv[1]["start_ms"],
                                        kv[0]))]})
        out["timelines"] = [timelines[0]] + mirrors + [
            t for t in timelines[1:]
            if t.get("id") not in seqs]

    tracks = [t for t in out.get("captions") or [] if isinstance(t, dict)]
    track = next((t for t in tracks if t.get("cues")), None) \
        or (tracks[0] if tracks else None)
    if track is None:
        track = {"id": "cap_mcp", "language": "fr",
                 "name": "Sous-titres MCP", "cues": []}
        out["captions"] = [track]
    existing_cues = {c.get("id"): c for c in track.get("cues") or []
                     if isinstance(c, dict)}
    merged_cues = []
    for cue_id in sorted(state["captions"],
                         key=lambda cid: (state["captions"][cid]["start_ms"],
                                          cid)):
        cue = state["captions"][cue_id]
        entry = copy.deepcopy(existing_cues.get(cue_id) or {"id": cue_id})
        changed = (
            entry.get("start_ticks") != cue["start_ms"] * _TICKS_PER_MS
            or entry.get("end_ticks") != cue["end_ms"] * _TICKS_PER_MS
            or entry.get("text") != cue["text"])
        entry.update({
            "id": cue_id,
            "start_ticks": cue["start_ms"] * _TICKS_PER_MS,
            "end_ticks": cue["end_ms"] * _TICKS_PER_MS,
            "text": cue["text"],
        })
        # Style état -> bundle (vague 12) ; absent = retiré, aucun
        # résidu d'un ancien style.
        style = {field_name: cue[field_name]
                 for field_name in ("font_family", "font_size_px",
                                    "text_color", "background_color",
                                    "position", "max_lines", "rewrap", "style_preset",
                                    "language", "caption_animation",
                                    "caption_dynamic", "caption_karaoke",
                                    "spell_issue_count",
                                    "linguistic_issue_count",
                                    "translation_unknown_count")
                 if field_name in cue}
        if style:
            entry["style"] = style
        else:
            entry.pop("style", None)
        if changed:
            # Alignement mot à mot périmé : retiré plutôt que faux.
            entry.pop("words", None)
        merged_cues.append(entry)
    track["cues"] = merged_cues

    existing_fx = {e.get("id"): e for e in out.get("effects") or []
                   if isinstance(e, dict)}
    merged_fx = []
    for effect_id in sorted(effects):
        effect = effects[effect_id]
        entry = copy.deepcopy(existing_fx.get(effect_id) or {
            "id": effect_id, "engine": "yourcut", "params": {}})
        params = entry.get("params") if isinstance(
            entry.get("params"), dict) else {}
        params = {**params, "intensity": effect["intensity"]}
        # Paramètres fins de l'état -> bundle ; champs connus absents
        # de l'état retirés (pas de résidu d'un ancien kind/preset).
        # Alias legacy inclus : retirés du bundle quand le nom
        # canonique est écrit (sinon alias+canonique = ambigu).
        known = {f for spec in _EFFECT_PARAM_SPECS.values()
                 for f in spec} | {"preset"} | {
                     alias for aliases in
                     _EFFECT_PARAM_ALIASES.values() for alias in aliases}
        for field_name in known:
            if field_name in (effect.get("params") or {}):
                params[field_name] = effect["params"][field_name]
            elif not isinstance(params.get(field_name), dict):
                params.pop(field_name, None)
        # Keyframes état -> params.<propriété>.keyframes[] (ticks +
        # value_milli) ; les keyframes bundle d'une propriété que
        # l'état ne porte plus sont retirées (pas de résidu fantôme),
        # les autres params inconnus sont préservés.
        by_prop: dict[str, list[dict[str, Any]]] = {}
        for frame in (effect.get("keyframes") or {}).values():
            if frame["property"] == "color":
                hexv = frame["value"]
                encoded_frame = {
                    "ticks": frame["at_ms"] * _TICKS_PER_MS,
                    "color_rgb": [int(hexv[1:3], 16),
                                  int(hexv[3:5], 16),
                                  int(hexv[5:7], 16)],
                    "interpolation": frame.get(
                        "interpolation", "ease_in_out")}
            elif frame["property"] == "mask":
                encoded = _mask_to_milli(frame["value"])
                encoded_frame = {
                    "ticks": frame["at_ms"] * _TICKS_PER_MS,
                    "mask_milli": {k: v for k, v in encoded.items()
                                   if k != "mode"},
                    "mask_mode": encoded["mode"],
                    "interpolation": frame.get(
                        "interpolation", "ease_in_out")}
            else:
                encoded_frame = {
                    "ticks": frame["at_ms"] * _TICKS_PER_MS,
                    "value_milli": round(frame["value"] * 1000),
                    "interpolation": frame.get(
                        "interpolation", "linear")}
            by_prop.setdefault(frame["property"], []).append(
                encoded_frame)
        for prop in _KEYFRAME_PROPERTIES:
            param = params.get(prop)
            if prop in by_prop:
                base = dict(param) if isinstance(param, dict) else {}
                base["keyframes"] = sorted(
                    by_prop[prop], key=lambda f: f["ticks"])
                params[prop] = base
            elif isinstance(param, dict) and "keyframes" in param:
                base = {k: v for k, v in param.items()
                        if k != "keyframes"}
                if base:
                    params[prop] = base
                else:
                    params.pop(prop, None)
        entry.update({
            "id": effect_id,
            "clip": effect["clip_id"],
            "effect": effect["effect_kind"],
            "effect_kind": effect["effect_kind"],
            "intensity": effect["intensity"],
            "params": params,
        })
        for key in ("order", "enabled"):
            if key in effect:
                entry[key] = effect[key]
            else:
                entry.pop(key, None)
        entry.setdefault("engine", "yourcut")
        merged_fx.append(entry)
    out["effects"] = merged_fx
    # Vague 36 : préréglages d'effets état -> bundle.
    if state.get("effect_presets") or "effect_presets" in out:
        merged_presets = []
        for preset_id in sorted(state.get("effect_presets") or {}):
            preset = state["effect_presets"][preset_id]
            pentry: dict[str, Any] = {
                "id": preset_id,
                "effect_kind": preset["effect_kind"],
                "intensity": preset["intensity"]}
            if preset.get("params"):
                pentry["params"] = copy.deepcopy(preset["params"])
            for key in ("order", "enabled"):
                if key in preset:
                    pentry[key] = preset[key]
            merged_presets.append(pentry)
        out["effect_presets"] = merged_presets

    # Sections transitions/texts : écrites si l'état en porte ou si
    # le bundle en portait déjà (retrait du dernier = liste vide
    # explicite, jamais un résidu). Champs inconnus préservés par id.
    if state.get("transitions") or "transitions" in out:
        existing_tr = {e.get("id"): e
                       for e in out.get("transitions") or []
                       if isinstance(e, dict)}
        merged_tr = []
        for tid in sorted(state.get("transitions") or {}):
            tr = state["transitions"][tid]
            entry = copy.deepcopy(existing_tr.get(tid) or {"id": tid})
            entry.update({
                "id": tid, "from_clip": tr["from_clip_id"],
                "to_clip": tr["to_clip_id"],
                "kind": tr["transition_kind"],
                "duration_ticks": tr["duration_ms"] * _TICKS_PER_MS,
            })
            if "direction" in tr:
                entry["direction"] = tr["direction"]
            else:
                entry.pop("direction", None)
            if "color" in tr:
                entry["color"] = tr["color"]
            else:
                entry.pop("color", None)
            merged_tr.append(entry)
        out["transitions"] = merged_tr
    if state.get("texts") or "texts" in out:
        existing_txt = {e.get("id"): e for e in out.get("texts") or []
                        if isinstance(e, dict)}
        merged_txt = []
        for text_id in sorted(state.get("texts") or {},
                              key=lambda t: (
                                  state["texts"][t]["track_id"],
                                  state["texts"][t]["start_ms"], t)):
            txt = state["texts"][text_id]
            entry = copy.deepcopy(existing_txt.get(text_id)
                                  or {"id": text_id})
            entry.update({
                "id": text_id, "track": txt["track_id"],
                "start_ticks": txt["start_ms"] * _TICKS_PER_MS,
                "end_ticks": txt["end_ms"] * _TICKS_PER_MS,
                "text": txt["text"],
                "position": txt.get("position", "center"),
            })
            if "template_id" in txt:
                entry["template"] = txt["template_id"]
            else:
                entry.pop("template", None)
            for key in ("reveal", "reveal_frames", "opacity",
                        "pop_frames", "pop_scale", "pop_overshoot",
                        "pop_easing", "letter_spacing_px",
                        "text_align", "text_color",
                        "stroke_width_px", "shadow_depth_px",
                        "glow_strength", "font_family",
                        "font_size_px", "font_weight",
                        "line_spacing_px", "text_gradient",
                        "reflection_strength", "language",
                        "spell_issue_count",
                        "linguistic_issue_count",
                        "translation_unknown_count"):
                if key in txt:
                    entry[key] = txt[key]
                else:
                    entry.pop(key, None)
            merged_txt.append(entry)
        out["texts"] = merged_txt

    out["parent_revision_hash"] = document_hash(doc)
    out["revision"] = revision
    history = out.get("history") if isinstance(out.get("history"), dict) \
        else {}
    history.setdefault("journal_path", "history/journal.jsonl")
    history["head"] = f"rev_{revision}"
    operations = history.get("operations") \
        if isinstance(history.get("operations"), list) else []
    operations.append({
        "id": f"op_rev_{revision}",
        "revision_after": revision,
        "label": label,
        "created_at": _now().isoformat(),
    })
    history["operations"] = operations
    out["history"] = history
    # Dernier verrou audio-only (P1-7) avant écriture du bundle,
    # undo/redo inclus : jamais un asset son-seul hors piste audio.
    _violations = _audio_only_violations(out)
    if _violations:
        raise _err("audio_only_track_locked",
                   _violations[0]["detail_fr"])
    return out


# ---------------------------------------------------------------------------
# Boucle agent
# ---------------------------------------------------------------------------

class AgentLoop:
    """Pont serveur MCP local <-> WritePath + bundles + approbations."""

    def __init__(self, root: str | Path, *, actor_id: str):
        # Acteur explicite et distinct d'une identité humaine locale :
        # pas de défaut partagé « mcp-client » qu'un autre client
        # pourrait revendiquer pour récolter une approbation.
        if not isinstance(actor_id, str) or not actor_id.strip() \
                or actor_id.startswith("user:"):
            raise _err("invalid_argument",
                       "actor_id IA explicite requis (jamais user:*)")
        self.root = Path(root)
        self.actor_id = actor_id
        self.inbox = ApprovalInbox(self.root)
        self._lock = threading.RLock()
        self._write_paths: dict[str, WritePath] = {}
        self._journal_stamps: dict[str, Any] = {}

    def _approval_verifier(self, claims: Any, proof: Any) -> bool:
        try:
            pin = _approval.load_pin(self.inbox.base)
        except _approval.ApprovalAssertionError:
            return False
        return _approval.verify_token_signature(pin, proof)

    def _process_lock(self):
        """Un seul processus boucle agent par racine à la fois."""
        return file_lock(self.inbox.base / "loop.lock")

    def _note_stamps(self) -> None:
        for project_id, wp in self._write_paths.items():
            self._journal_stamps[project_id] = wp.journal_stamp()

    # -- découverte des bundles ---------------------------------------------

    def _bundle_dirs(self) -> list[Path]:
        if (self.root / "yourcut.json").is_file():
            return [self.root]
        if not self.root.is_dir():
            raise _err("yourcut_not_linked",
                       "Aucun bundle YourCut lié : racine introuvable.")
        dirs = [child for child in sorted(self.root.iterdir(),
                                          key=lambda p: p.name)
                if child.is_dir() and not child.is_symlink()
                and child.name != INBOX_DIRNAME
                and (child / "yourcut.json").is_file()]
        if not dirs:
            raise _err("yourcut_not_linked",
                       "Aucun projet YourCut lié dans la racine locale.")
        return dirs

    @staticmethod
    def _load_doc(bundle_dir: Path) -> dict[str, Any]:
        try:
            doc = json.loads(
                (bundle_dir / "yourcut.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise _err("invalid_bundle",
                       "Bundle illisible : yourcut.json invalide.") from None
        if not isinstance(doc, dict) \
                or doc.get("format") != "yourcut.project":
            raise _err("invalid_bundle",
                       "Bundle invalide : format yourcut.project attendu.")
        revision = doc.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, int) \
                or revision < 0:
            raise _err("invalid_bundle",
                       "Bundle invalide : revision entière >= 0 requise "
                       "pour écrire.")
        return doc

    def _find_bundle(self, project_id: str) -> tuple[Path, dict[str, Any]]:
        if not isinstance(project_id, str) or not _ID_RE.match(project_id):
            raise _err("invalid_argument",
                       "project_id : identifiant stable attendu")
        for bundle_dir in self._bundle_dirs():
            doc = self._load_doc(bundle_dir)
            found = doc.get("project_id")
            if not isinstance(found, str) or not _ID_RE.match(found):
                found = bundle_dir.name.removesuffix(".yourcut")
            if found == project_id:
                return bundle_dir, doc
        raise _err("project_not_found",
                   f"Projet introuvable : {project_id}.")

    # -- synchronisation journal <-> bundle -----------------------------------

    def _write_path(self, project_id: str) -> WritePath:
        wp = self._write_paths.get(project_id)
        if wp is not None and project_id in self._journal_stamps \
                and wp.journal_stamp() != self._journal_stamps[project_id]:
            # Un autre processus a écrit au journal : reconstruire
            # l'état plutôt que diverger (les plans en attente seront
            # réhydratés depuis .yourcut-mcp/pending/, P1-6).
            wp = None
            del self._write_paths[project_id]
        if wp is None:
            journal = self.inbox.base / "journals" / f"{project_id}.jsonl"
            try:
                # Vérificateur produit réel : assertion Ed25519 sous
                # l'épingle publique de la racine, chargée à chaque
                # appel (créée par le geste humain, possiblement
                # après ce processus) ; absente = refus fail-closed.
                # La graine privée n'est jamais lue ici.
                wp = WritePath(
                    journal,
                    approval_verifier=self._approval_verifier)
            except WritePathError as exc:
                raise _err(exc.code, exc.message) from exc
            self._write_paths[project_id] = wp
            self._journal_stamps[project_id] = wp.journal_stamp()
        return wp

    def _sync(self, project_id: str) -> tuple[Path, dict, WritePath]:
        """Enregistre/réconcilie le projet ; divergence = refus net."""
        bundle_dir, doc = self._find_bundle(project_id)
        wp = self._write_path(project_id)
        derived = derive_state(doc)
        if not wp.has_project(project_id):
            try:
                wp.register_project(project_id, derived,
                                    revision=doc["revision"])
            except WritePathError as exc:
                raise _err(exc.code, exc.message) from exc
            return bundle_dir, doc, wp
        current = wp.project_state(project_id)
        if current["poisoned"]:
            raise _err("outcome_unknown",
                       "Projet en état inconnu après échec de commit : "
                       "réconciliation requise avant d'écrire.")
        if doc["revision"] == current["revision"] and _hash(
                project_state_for_plan(derived)) == current["state_hash"]:
            return bundle_dir, doc, wp
        # Crash entre commit journal et réécriture bundle : reconnu si
        # le bundle porte exactement l'état d'avant (sommet undo/redo).
        if doc["revision"] == current["revision"] - 1:
            peek = wp.stack_peek(project_id)
            for previous in (peek["undo"], peek["redo"]):
                if previous is not None and _hash(
                        project_state_for_plan(previous)) == _hash(
                            project_state_for_plan(derived)):
                    self._write_back(bundle_dir, doc, wp, project_id,
                                     label="Réconciliation MCP")
                    return bundle_dir, self._load_doc(bundle_dir), wp
        raise _err(
            "bundle_diverged",
            "Le bundle a changé hors de la boucle MCP (révision "
            f"bundle {doc['revision']}, journal {current['revision']}) : "
            "écriture refusée plutôt qu'écrasement. Relire le projet "
            "et réconcilier manuellement.")

    def _write_back(self, bundle_dir: Path, doc: dict[str, Any],
                    wp: WritePath, project_id: str, *, label: str) -> None:
        current = wp.project_state(project_id)
        merged = _merge_state_into_doc(
            doc, current["state"], current["revision"], label)
        try:
            _atomic_write_json(bundle_dir / "yourcut.json", merged)
        except OSError as exc:
            raise _err(
                "outcome_unknown",
                "Commit journalisé mais réécriture du bundle échouée : "
                "résultat inconnu, la prochaine écriture tentera la "
                "réconciliation.") from exc

    # -- plan_preview / apply ---------------------------------------------------

    def plan_preview(self, project_id: str, expected_revision: int,
                     operations: Any,
                     summary: Optional[str] = None, *,
                     approval_level: str = "plan") -> dict[str, Any]:
        with self._lock, self._process_lock():
            try:
                return self._plan_preview_locked(
                    project_id, expected_revision, operations, summary,
                    approval_level)
            finally:
                self._note_stamps()

    def _plan_preview_locked(self, project_id, expected_revision,
                         operations, summary, approval_level):
        _bundle_dir, _doc, wp = self._sync(project_id)
        _check_audio_only_operations(_doc, operations)
        try:
            preview = wp.plan_preview(
                project_id, expected_revision, operations,
                actor_id=self.actor_id, summary=summary,
                approval_level=approval_level)
        except WritePathError as exc:
            raise _err(exc.code, exc.message) from exc
        self.inbox.deposit_plan(
            preview, actor_id=self.actor_id,
            operations=preview["operations"], summary=summary)
        preview = dict(preview)
        preview["approval"] = {
            "status": "pending_human_approval",
            "channel": "local_cli",
            "next_step_fr": (
                "Demander à l'utilisateur d'approuver ce plan exact "
                "dans YourCut ou via la CLI locale "
                "(python3 -m yourcut.mcp.approve --root "
                "<dossier-des-bundles> show "
                f"{preview['plan_id']} puis approve "
                f"{preview['plan_id']} --hash {preview['plan_hash']}), "
                "puis réappeler l'outil "
                "d'écriture avec plan_id, plan_hash, "
                "expected_revision et idempotency_key. Réessayer "
                "avant approbation ne consomme rien."),
        }
        return preview

    def apply_plan(self, project_id: str, plan_id: str, plan_hash: str,
                   expected_revision: int, operations: Any, *,
                   idempotency_key: str, label: str,
                   tool: Optional[str] = None,
                   approval_level: str = "plan") -> dict[str, Any]:
        with self._lock, self._process_lock():
            try:
                return self._apply_plan_locked(
                    project_id, plan_id, plan_hash, expected_revision,
                    operations, idempotency_key, label, tool,
                    approval_level)
            finally:
                self._note_stamps()

    def _apply_plan_locked(self, project_id, plan_id, plan_hash,
                       expected_revision, operations,
                       idempotency_key, label, tool, approval_level):
        bundle_dir, doc, wp = self._sync(project_id)
        _check_audio_only_operations(doc, operations)
        restore_error = None
        if not wp.is_pending_plan(plan_id):
            # P1-6 : plan créé par un autre processus (CLI one-shot) —
            # réhydraté depuis la demande déposée sur disque, hash
            # recalculé, avant ingestion de l'approbation signée.
            try:
                self._restore_pending_from_disk(
                    wp, plan_id, plan_hash, project_id,
                    approval_level=approval_level)
            except AgentLoopError as exc:
                restore_error = exc
        if wp.is_pending_plan(plan_id):
            self._ingest_plan_approval(
                wp, plan_id, plan_hash, project_id, tool=tool,
                approval_level=approval_level)
        try:
            result = wp.apply(
                project_id, plan_id, plan_hash, expected_revision,
                operations, idempotency_key=idempotency_key,
                actor_id=self.actor_id, tool=tool,
                approval_level=approval_level)
        except WritePathError as exc:
            # Restauration refusée (expiré, révision avancée, fichier
            # altéré) mais rejeu idempotent déjà commité : wp.apply
            # l'aurait renvoyé ci-dessus sans rien réexécuter. Ici le
            # refus précis de la restauration prime sur le générique.
            if restore_error is not None \
                    and exc.code == "plan_not_approved":
                raise restore_error from exc
            raise _err(exc.code, exc.message) from exc
        # Réécriture bundle (aussi en rejeu : répare un crash passé).
        fresh = self._load_doc(bundle_dir)
        current = wp.project_state(project_id)
        if fresh["revision"] != current["revision"] or _hash(
                project_state_for_plan(derive_state(fresh))) \
                != current["state_hash"]:
            self._write_back(bundle_dir, fresh, wp, project_id,
                             label=label)
        self.inbox.consume(plan_id)
        result = dict(result)
        result["bundle_revision"] = current["revision"]
        return result

    def _restore_pending_from_disk(self, wp: WritePath, plan_id: str,
                                   plan_hash: str, project_id: str, *,
                                   approval_level: str) -> bool:
        """Réhydrate le plan déposé dans ``.yourcut-mcp/pending/``.

        Registre figé revérifié avant restauration : type, id, hash,
        projet, acteur (= ce client), niveau, outil d'origine, cible
        exacte (dont ``operations_hash`` recalculé sur les opérations
        déposées), révisions, dates. La lecture disque refuse déjà
        symlinks (dossier ou fichier) et fichiers surdimensionnés
        (``ApprovalInbox.pending``/``_read_json_file``). Le hash du
        plan est ensuite recalculé par ``WritePath`` sur l'état
        courant : un fichier altéré après dépôt — avant ou après
        approbation — ne s'applique jamais. Aucune approbation n'est
        créée ici ; l'ingestion signée suit son cours normal.
        """
        record = self.inbox.pending(plan_id) \
            if isinstance(plan_id, str) \
            and _PLAN_FILE_RE.match(plan_id) else None
        if record is None:
            return False  # inconnu : wp.apply refusera/rejouera
        target = record.get("target")
        try:
            ops_hash = operations_hash(record.get("operations"))
        except CraftPlanMappingError:
            ops_hash = None
        if record.get("kind") != "plan" \
                or record.get("plan_id") != plan_id \
                or record.get("plan_hash") != plan_hash \
                or record.get("project_id") != project_id \
                or record.get("actor_id") != self.actor_id \
                or record.get("approval_level") != approval_level \
                or record.get("tool") != "yourcut.plan_preview" \
                or not isinstance(target, dict) \
                or target.get("project_id") != project_id \
                or target.get("base_revision") \
                != record.get("base_revision") \
                or target.get("result_revision") \
                != record.get("result_revision") \
                or ops_hash is None \
                or target.get("operations_hash") != ops_hash \
                or record.get("operations_hash") != ops_hash \
                or not isinstance(record.get("diff"), dict):
            raise _err(
                "plan_not_approved",
                "Plan persisté lié à un autre contenu/acteur/niveau/"
                "cible : refusé. Présenter un nouveau plan.")
        try:
            created_at = datetime.fromisoformat(record["created_at"])
            expires_at = datetime.fromisoformat(record["expires_at"])
            if created_at.tzinfo is None or expires_at.tzinfo is None:
                raise ValueError("sans fuseau")
        except (KeyError, TypeError, ValueError):
            raise _err(
                "plan_not_approved",
                "Plan persisté illisible (dates) : refusé.") from None
        try:
            return wp.restore_pending_plan(
                plan_id=plan_id, plan_hash=plan_hash,
                project_id=project_id,
                base_revision=record.get("base_revision"),
                result_revision=record.get("result_revision"),
                actor_id=self.actor_id,
                approval_level=approval_level,
                encoded_operations=record.get("operations"),
                created_at=created_at, expires_at=expires_at,
                expected_diff=record.get("diff"),
                summary=record.get("summary_fr"))
        except WritePathError as exc:
            raise _err(exc.code, exc.message) from exc

    def _ingest_plan_approval(self, wp: WritePath, plan_id: str,
                              plan_hash: str, project_id: str, *,
                              tool: Optional[str] = None,
                              approval_level: str = "plan") -> None:
        if self.inbox.rejection(plan_id) is not None:
            raise _err("plan_rejected",
                       "Plan rejeté par l'utilisateur : rien modifié. "
                       "Présenter un nouveau plan.")
        approval = self.inbox.approval(plan_id)
        if approval is None:
            return  # WritePath refusera plan_not_approved, sans consommer
        pending = self.inbox.pending(plan_id)
        # Registre complet revérifié : demande figée, niveau, outil
        # d'origine, cible, acteur, approbateur = session locale.
        if pending is None \
                or approval.get("plan_hash") != plan_hash \
                or pending.get("plan_hash") != plan_hash \
                or approval.get("project_id") != project_id \
                or pending.get("project_id") != project_id \
                or approval.get("approval_level") != approval_level \
                or pending.get("approval_level") != approval_level \
                or approval.get("tool") != "yourcut.plan_preview" \
                or pending.get("tool") != "yourcut.plan_preview" \
                or approval.get("target") != pending.get("target") \
                or not isinstance(pending.get("target"), dict) \
                or pending["target"].get("project_id") != project_id \
                or pending.get("actor_id") != self.actor_id \
                or approval.get("actor_id") != self.actor_id:
            raise _err("plan_not_approved",
                       "Approbation locale liée à un autre "
                       "plan/niveau/outil/cible : refusée.")
        diff = pending.get("diff")
        if isinstance(diff, dict) and diff.get("truncated"):
            raise _err("diff_truncated",
                       "Diff tronqué : approbation refusée.")
        approver = approval.get("approver_id")
        if approver != local_approver_id() \
                or approver == self.actor_id:
            raise _err("plan_not_approved",
                       "Approbateur différent de la session locale : "
                       "refusé.")
        if _tool_closed(tool):
            raise _err("approval_scope_closed",
                       "Publication/clonage fermés pour l'approbation "
                       "hors-ligne : refusés.")
        # Assertion signée strictement vérifiée (signature, hash,
        # scope, épingle appareil) avant tout enregistrement.
        claims = self.inbox.verify_signed(approval, pending, plan_id)
        status = wp.approval_status(plan_id)
        if status is not None and status.get("jti") == claims["jti"]:
            return  # déjà ingérée (retry) : jti déjà brûlé au journal
        if status is not None:
            raise _err("plan_not_approved",
                       "Plan déjà approuvé par une autre assertion : "
                       "refusé.")
        store = self.inbox.jti_store()
        try:
            if store.is_consumed(claims["jti"]):
                raise _err("approval_replay",
                           "Assertion déjà consommée : rejeu refusé "
                           "(anti-rejeu durable).")
        except _approval.ApprovalAssertionError as exc:
            raise _err(exc.code, exc.message) from exc
        if status is None:
            try:
                wp.approve(plan_id, plan_hash, approver_id=approver,
                           approval_level=approval_level, tool=tool,
                           proof=approval.get("assertion"))
            except WritePathError as exc:
                raise _err(exc.code, exc.message) from exc
        # Point d'engagement : jti brûlé durablement (le journal
        # WritePath le brûle aussi, restauré au redémarrage).
        try:
            first = store.consume(
                claims["jti"], exp=claims["exp"],
                scope=claims["scope"], plan_id=plan_id)
        except _approval.ApprovalAssertionError as exc:
            raise _err(exc.code, exc.message) from exc
        if not first:
            raise _err("approval_replay",
                       "Assertion déjà consommée : rejeu refusé "
                       "(anti-rejeu durable).")

    def current_state(self, project_id: str) -> dict[str, Any]:
        with self._lock, self._process_lock():
            try:
                _dir, _doc, wp = self._sync(project_id)
                return wp.project_state(project_id)
            finally:
                self._note_stamps()

    def is_pending_or_consumed(self, project_id: str,
                               plan_id: Any) -> bool:
        """Vrai si le plan est connu : mémoire ou demande disque (P1-6)."""
        with self._lock, self._process_lock():
            try:
                _dir, _doc, wp = self._sync(project_id)
            except AgentLoopError:
                return False
            finally:
                self._note_stamps()
            if wp.is_pending_plan(plan_id) \
                    or wp.is_consumed_plan(plan_id):
                return True
            record = self.inbox.pending(plan_id) \
                if isinstance(plan_id, str) \
                and _PLAN_FILE_RE.match(plan_id) else None
            return record is not None \
                and record.get("kind") == "plan" \
                and record.get("project_id") == project_id

    # -- actions approuvées sans plan (undo/redo/snapshot/création) -----------

    def execute_approved_action(
            self, action: str, params: Mapping[str, Any], *,
            approval_request_id: Optional[str],
            idempotency_key: str,
            executor: Callable[[], dict[str, Any]],
            tool: Optional[str] = None,
            approval_level: str = "plan") -> dict[str, Any]:
        """Demande → approbation humaine → exécution unique → rejeu.

        Premier appel sans ``approval_request_id`` : dépose la demande
        et lève ``ApprovalRequired``. Réappel approuvé : exécute.
        Même clé d'idempotence ensuite : résultat stocké renvoyé.
        """
        if approval_level not in _APPROVAL_LEVELS:
            raise _err("invalid_argument", "approval_level inconnu")
        tool = tool or f"yourcut.{action}"
        if _closed_for(tool, params) or _closed_for(action, params):
            raise _err("approval_scope_closed",
                       "Publication/clonage fermés pour l'approbation "
                       "hors-ligne : refusés.")
        target = {"project_id": params.get("project_id"),
                  "expected_revision": params.get("expected_revision")}
        fingerprint = _hash({"action": action, "tool": tool,
                             "approval_level": approval_level,
                             "target": target, "params": dict(params),
                             "actor_id": self.actor_id})
        key_hash = hashlib.sha256(
            f"{action}:{idempotency_key}".encode("utf-8")).hexdigest()
        with self._lock, self._process_lock():
            try:
                return self._execute_action_locked(
                    action, params, approval_request_id, idempotency_key,
                    executor, tool, approval_level, target, fingerprint,
                    key_hash)
            finally:
                self._note_stamps()

    def _execute_action_locked(self, action, params, approval_request_id,
                           idempotency_key, executor, tool,
                           approval_level, target, fingerprint,
                           key_hash):
        stored = self.inbox.action_result(key_hash)
        if stored is not None:
            if stored.get("fingerprint") != fingerprint:
                raise _err(
                    "idempotency_conflict",
                    "Même idempotency_key, requête différente : "
                    "refusé, rien réexécuté.")
            result = dict(stored["result"])
            result["replayed"] = True
            return result
        if approval_request_id:
            record = self.inbox.pending(approval_request_id)
            if record is None or record.get("kind") != "action" \
                    or record.get("action") != action \
                    or record.get("tool") != tool \
                    or record.get("approval_level") != approval_level \
                    or record.get("target") != target \
                    or record.get("actor_id") != self.actor_id \
                    or record.get("action_hash") != fingerprint:
                raise _err(
                    "approval_not_found",
                    "Demande d'approbation inconnue ou liée à une "
                    "autre action : refaire la demande sans "
                    "approval_request_id.")
            expires = record.get("expires_at")
            if isinstance(expires, str):
                try:
                    expired = _now() >= datetime.fromisoformat(expires)
                except ValueError:
                    expired = True
                if expired:
                    self.inbox.consume(approval_request_id)
                    raise _err("plan_expired",
                               "Demande d'approbation expirée : "
                               "refaire la demande.")
            if self.inbox.rejection(approval_request_id) is not None:
                self.inbox.consume(approval_request_id)
                raise _err("plan_rejected",
                           "Action rejetée par l'utilisateur : "
                           "rien modifié.")
            approval = self.inbox.approval(approval_request_id)
            if approval is None:
                raise ApprovalRequired(
                    "approval_required",
                    "Approbation humaine toujours en attente pour "
                    f"{action} ; rien modifié.",
                    approval_request_id=approval_request_id,
                    action=action)
            if approval.get("action_hash") != fingerprint \
                    or approval.get("tool") != tool \
                    or approval.get("approval_level") != approval_level \
                    or approval.get("target") != target \
                    or approval.get("actor_id") != self.actor_id \
                    or approval.get("approver_id") != local_approver_id() \
                    or approval.get("approver_id") == self.actor_id:
                raise _err("plan_not_approved",
                           "Approbation locale invalide pour cette "
                           "action/niveau/outil/cible : refusée.")
            # Assertion signée (scope action, hash d'action exact).
            claims = self.inbox.verify_signed(
                approval, record, approval_request_id)
            # Point d'engagement : jti brûlé durablement AVANT
            # l'exécution. Un crash/échec après ce point ne rend
            # jamais l'assertion rejouable (fail-closed) ; l'humain
            # ré-approuve une nouvelle demande. Le retry avec la
            # même clé d'idempotence renvoie le résultat stocké
            # ci-dessus, sans repasser ici.
            try:
                first = self.inbox.jti_store().consume(
                    claims["jti"], exp=claims["exp"],
                    scope=claims["scope"],
                    plan_id=approval_request_id)
            except _approval.ApprovalAssertionError as exc:
                raise _err(exc.code, exc.message) from exc
            if not first:
                raise _err("approval_replay",
                           "Assertion déjà consommée : rejeu "
                           "refusé (anti-rejeu durable).")
            request_id = approval_request_id
        else:
            request_id = "req_" + secrets.token_hex(12)
            expires = _now() + _ACTION_TTL
            self.inbox.deposit_action({
                "kind": "action",
                "approval_request_id": request_id,
                "action": action,
                "tool": tool,
                "approval_level": approval_level,
                "target": target,
                "action_hash": fingerprint,
                "project_id": params.get("project_id"),
                "actor_id": self.actor_id,
                "params": dict(params),
                "created_at": _now().isoformat(),
                "expires_at": expires.isoformat(),
                "status": "pending",
            })
            raise ApprovalRequired(
                "approval_required",
                f"Approbation humaine requise pour {action} : "
                "demande déposée localement, rien modifié. "
                "L'utilisateur approuve via YourCut ou la CLI "
                "locale (python3 -m yourcut.mcp.approve --root "
                f"<dossier-des-bundles> show {request_id} puis "
                f"approve {request_id} --hash {fingerprint}), "
                "puis réappeler avec approval_request_id et la "
                "même idempotency_key.",
                approval_request_id=request_id, action=action,
                expires_at=expires.isoformat())
        result = executor()
        result = dict(result)
        result.setdefault("replayed", False)
        self.inbox.store_action_result(key_hash, {
            "fingerprint": fingerprint, "action": action,
            "result": result, "stored_at": _now().isoformat(),
        })
        self.inbox.consume(request_id)
        return result

    # -- exécuteurs d'actions ---------------------------------------------------

    def undo(self, project_id: str, expected_revision: int,
             idempotency_key: Optional[str] = None) -> dict:
        return self._history_move("undo", project_id, expected_revision,
                                  idempotency_key)

    def redo(self, project_id: str, expected_revision: int,
             idempotency_key: Optional[str] = None) -> dict:
        return self._history_move("redo", project_id, expected_revision,
                                  idempotency_key)

    def _history_move(self, action: str, project_id: str,
                      expected_revision: int,
                      idempotency_key: Optional[str] = None) -> dict:
        with self._lock:
            bundle_dir, doc, wp = self._sync(project_id)
            # Rejeu idempotent d'abord : un retry après crash (journal
            # commité, bundle/réponse perdus) renvoie le résultat
            # stocké et répare le bundle, jamais un second undo.
            try:
                replay = wp.history_replay(
                    project_id, action, self.actor_id, idempotency_key)
            except WritePathError as exc:
                raise _err(exc.code, exc.message) from exc
            if replay is not None:
                current = wp.project_state(project_id)
                if doc["revision"] != current["revision"]:
                    self._write_back(bundle_dir, doc, wp, project_id,
                                     label=f"{action} MCP")
                replay["bundle_revision"] = replay["result_revision"]
                return replay
            current = wp.project_state(project_id)
            if expected_revision != current["revision"]:
                raise _err("revision_conflict",
                           "Révision de base périmée : relire le projet.")
            try:
                result = wp.undo(
                    project_id, actor_id=self.actor_id,
                    idempotency_key=idempotency_key) \
                    if action == "undo" else wp.redo(
                        project_id, actor_id=self.actor_id,
                        idempotency_key=idempotency_key)
            except WritePathError as exc:
                raise _err(exc.code, exc.message) from exc
            self._write_back(bundle_dir, doc, wp, project_id,
                             label=f"{action} MCP")
            result = dict(result)
            result["bundle_revision"] = result["result_revision"]
            return result

    def snapshot(self, project_id: str, label: str,
                 expected_revision: Optional[int] = None) -> dict:
        with self._lock:
            bundle_dir, doc, wp = self._sync(project_id)
            current = wp.project_state(project_id)
            if expected_revision is not None \
                    and expected_revision != current["revision"]:
                raise _err("revision_conflict",
                           "Révision de base périmée : relire le projet.")
            snapshot_id = f"{label}-rev{current['revision']}"
            target = bundle_dir / "history" / "snapshots" \
                / f"{snapshot_id}.json"
            record = {
                "snapshot_id": snapshot_id,
                "project_id": project_id,
                "revision": current["revision"],
                "state_hash": current["state_hash"],
                "created_at": _now().isoformat(),
                "document": doc,
            }
            try:
                _atomic_write_json(target, record, exclusive=True)
            except FileExistsError:
                # Rejeu idempotent : même label/révision/état = même
                # instantané renvoyé ; état différent = conflit honnête.
                existing = _read_json_file(target)
                if existing is not None \
                        and existing.get("project_id") == project_id \
                        and existing.get("revision") == current["revision"] \
                        and existing.get("state_hash") == current["state_hash"]:
                    replay = {key: existing[key] for key in (
                        "snapshot_id", "project_id", "revision",
                        "state_hash", "created_at")}
                    replay["replayed"] = True
                    return replay
                raise _err("snapshot_exists",
                           "Instantané déjà présent pour ce label et "
                           "cette révision, avec un autre état.") from None
            except OSError as exc:
                raise _err("snapshot_failed",
                           "Instantané non écrit (disque local).") from exc
            result = {key: record[key] for key in (
                "snapshot_id", "project_id", "revision", "state_hash",
                "created_at")}
            result["replayed"] = False
            return result

    def create_project(self, params: Mapping[str, Any],
                       idempotency_key: Optional[str] = None) -> dict:
        with self._lock:
            if (self.root / "yourcut.json").is_file():
                raise _err(
                    "write_not_available",
                    "La racine est déjà un bundle unique : création de "
                    "projet refusée ici.")
            if not self.root.is_dir():
                try:
                    self.root.mkdir(parents=True)
                except OSError as exc:
                    raise _err("yourcut_not_linked",
                               "Racine locale introuvable.") from exc
            name = params["name"]
            slug = unicodedata.normalize("NFKD", name).encode(
                "ascii", "ignore").decode("ascii").lower()
            slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")[:40] \
                or "projet"
            settings: dict[str, Any] = {}
            if params.get("width"):
                settings["width"] = params["width"]
            if params.get("height"):
                settings["height"] = params["height"]
            if params.get("fps_num"):
                settings["fps"] = {"num": params["fps_num"],
                                   "den": params.get("fps_den", 1)}
            if params.get("language"):
                settings["language"] = params["language"]
            # Dossier déterministe par clé d'idempotence : un retry
            # après crash (bundle créé, réponse perdue) retrouve le
            # même projet au lieu d'en créer un second.
            suffix = hashlib.sha256(
                f"create:{self.actor_id}:{idempotency_key}".encode()
            ).hexdigest()[:8] if idempotency_key \
                else secrets.token_hex(3)
            for _attempt in range(5):
                bundle_dir = self.root / f"{slug}-{suffix}.yourcut"
                if bundle_dir.exists():
                    if idempotency_key and \
                            (bundle_dir / "yourcut.json").is_file():
                        existing = self._load_doc(bundle_dir)
                        if existing.get("name") == name:
                            return {
                                "project_id": existing["project_id"],
                                "name": existing["name"],
                                "revision": existing["revision"],
                                "settings": existing["settings"],
                                "replayed": True,
                            }
                        raise _err(
                            "idempotency_conflict",
                            "Même idempotency_key, autre projet : refusé.")
                    suffix = secrets.token_hex(3)
                    continue
                try:
                    doc = create_bundle(bundle_dir, name,
                                        settings=settings or None)
                except Exception as exc:
                    raise _err(
                        "project_create_failed",
                        f"Création refusée par le noyau bundle "
                        f"({type(exc).__name__}).") from exc
                return {
                    "project_id": doc["project_id"],
                    "name": doc["name"],
                    "revision": doc["revision"],
                    "settings": doc["settings"],
                    "replayed": False,
                }
            raise _err("project_create_failed",
                       "Nom de dossier de projet indisponible.")

    # -- approbation embarquée (GUI locale, jamais MCP) ------------------------

    def _verified_expected_craft_calls(
            self, ident: str, registry: Registry):
        """(claims, appels attendus) du plan approuvé, ou refus typé.

        Chaîne complète, revérifiée à chaque usage : demande de type
        plan présente, non rejetée, assertion Ed25519 valide sous
        épingle (signature, plan_hash, niveau/outil/cible/acteur,
        expiration), hash des opérations recalculé égal à celui de
        la cible **signée** (contenu altéré après approbation =
        refus), puis dérivation déterministe des appels exacts via
        ``craft_plan_mapping``. Une approbation d'action (undo…)
        ne couvre aucun appel Craft : hors plan.
        """
        record = self.inbox.pending(ident)
        approval = self.inbox.approval(ident)
        if record is None or approval is None \
                or self.inbox.rejection(ident) is not None:
            raise _err("approval_required",
                       "Aucune approbation signée valide pour cette "
                       "demande : appel Craft refusé, rien lancé.")
        if record.get("kind") != "plan":
            raise _err("approval_required",
                       "Approbation d'action : elle ne couvre aucun "
                       "appel Craft (hors plan), rien lancé.")
        try:
            claims = self.inbox.verify_signed(approval, record, ident)
        except AgentLoopError as exc:
            raise _err("approval_required", exc.message) from exc
        target = claims.get("target")
        signed_hash = target.get("operations_hash") \
            if isinstance(target, Mapping) else None
        if not operations_hash_matches(record.get("operations"),
                                       signed_hash):
            raise _err(
                "plan_hash_mismatch",
                "Opérations du plan différentes du hash signé dans "
                "la cible approuvée (ou cible ancienne sans hash) : "
                "appel Craft hors plan refusé, rien lancé.")
        enhanced = claims["approval_level"] == "enhanced"
        operations = record.get("operations") or []
        if not enhanced and any(
                isinstance(item, Mapping)
                and item.get("op") in ("clip.remove", "caption.remove")
                for item in operations):
            raise _err(
                "enhanced_approval_required",
                "Le plan contient une suppression : approbation "
                "enhanced requise, rien lancé.")
        try:
            expected = expected_craft_calls(
                operations, registry, enhanced_approval=enhanced)
        except CraftPlanMappingError as exc:
            raise _err(exc.code, exc.message) from exc
        return claims, expected

    def craft_approval_gate(self, ident: str,
                            registry: Optional[Registry] = None):
        """Gate signé contenu-exact à injecter dans ``CraftAdapter``.

        Revérifie à chaque appel Craft l'assertion Ed25519 de la
        demande ``ident`` **et** que l'appel est exactement l'un des
        appels dérivés des opérations du plan approuvé (hash des
        opérations lié à la cible signée, voir
        :meth:`_verified_expected_craft_calls` et
        ``craft_plan_mapping``) : autre commande, autre paramètre,
        paramètre serveur ajouté, niveau supérieur au niveau
        approuvé = ``False`` (l'adaptateur refuse, fail-closed,
        zéro processus). Toute erreur = ``False``. Ne consomme pas
        le ``jti`` : la consommation unique reste au point
        d'engagement du plan, le gate est idempotent
        (pré-validation + exécution de ``execute_many``) ; la
        multiplicité exacte du lot est imposée par
        :meth:`execute_craft_calls`, chemin produit.
        ``registry`` doit être celui de l'adaptateur (défaut :
        registre livré) pour que les empreintes concordent.
        """
        if registry is None:
            try:
                registry = load_registry()
            except Exception:
                registry = None  # gate fermé en permanence

        def gate(call) -> bool:
            try:
                if registry is None:
                    return False
                claims, expected = self._verified_expected_craft_calls(
                    ident, registry)
                level = getattr(call, "approval", None)
                if level == "enhanced" \
                        and claims["approval_level"] != "enhanced":
                    return False
                if level not in ("plan", "enhanced"):
                    return False
                return call_in_expected(call, expected)
            except Exception:
                return False
        return gate

    # -- appelant produit CraftAdapter (gate signé toujours injecté) -----------

    def craft_adapter(
            self, ident: str, *, confinement: Confinement,
            binaries: Mapping[str, object],
            project_paths: Optional[Mapping[str, object]] = None,
            registry: Optional[Registry] = None,
            timeout_s: Optional[float] = None) -> CraftAdapter:
        """Construit l'adaptateur Craft produit pour la demande ``ident``.

        C'est l'appelant produit de :class:`CraftAdapter` : le gate
        d'approbation est **toujours** le gate contenu-exact
        ``craft_approval_gate(ident, registry)`` (assertion Ed25519
        et appel dérivé du plan revérifiés à chaque appel) — aucun
        paramètre ne permet de le retirer, le remplacer ou
        l'affaiblir, donc aucune auto-approbation par ce chemin.
        Sans approbation signée valide pour ``ident``, toute
        écriture (et tout appel ``plan``/``enhanced``) est refusée
        par l'adaptateur avant tout lancement de processus
        (fail-closed) ; seules les lectures ``none`` passent.

        ``confinement``, ``binaries`` et ``project_paths`` sont la
        configuration produit locale (racines confinées, CLI Craft
        installées, fichiers projet moteur) : explicites et
        obligatoires pour écrire, jamais devinés ni élargis ici.
        ``registry`` par défaut = registre sémantique livré
        (``load_registry``). Toute configuration invalide lève
        ``AgentLoopError`` typé, sans adaptateur utilisable.
        """
        if not isinstance(ident, str) or not _PLAN_FILE_RE.match(ident):
            raise _err("invalid_argument",
                       "identifiant de demande invalide")
        if not isinstance(confinement, Confinement):
            raise _err("invalid_argument",
                       "confinement produit requis (fail-closed)")
        if not isinstance(binaries, Mapping) or not binaries:
            raise _err("invalid_argument",
                       "binaires Craft produit requis (fail-closed)")
        if registry is None:
            try:
                registry = load_registry()
            except Exception as exc:
                raise _err(
                    "craft_config",
                    "Registre sémantique Craft illisible : "
                    f"{type(exc).__name__}.") from exc
        kwargs: dict[str, Any] = {}
        if timeout_s is not None:
            kwargs["timeout_s"] = timeout_s
        try:
            return CraftAdapter(
                registry, confinement, binaries, project_paths,
                approval_gate=self.craft_approval_gate(ident, registry),
                **kwargs)
        except CraftAdapterError as exc:
            raise _err(exc.code, str(exc)) from exc

    def execute_craft_calls(
            self, ident: str, calls: Any, *,
            confinement: Confinement,
            binaries: Mapping[str, object],
            project_paths: Optional[Mapping[str, object]] = None,
            registry: Optional[Registry] = None,
            timeout_s: Optional[float] = None) -> dict[str, Any]:
        """Exécute un lot d'appels Craft sous approbation signée ``ident``.

        Chemin produit unique vers les moteurs Craft : l'adaptateur
        est construit par :meth:`craft_adapter` (gate signé injecté,
        non remplaçable), puis ``execute_many`` pré-valide **tout**
        le lot — allowlist, descripteurs, gate — avant le premier
        processus : un appel forgé ou non approuvé rejette le lot
        entier, zéro lancement. Contenu exact (3c) : les appels
        d'écriture du lot doivent égaler **exactement** la séquence
        dérivée des opérations du plan approuvé (ordre et
        multiplicité ; sous-ensemble, doublon, réordonnancement ou
        appel hors plan = ``craft_call_out_of_plan``, zéro
        lancement) ; les lectures ``none`` restent libres. Un plan
        contenant une opération non mappable exactement est refusé
        ``craft_mapping_unavailable`` avant tout processus. Un échec moteur en cours de lot
        remonte en ``AgentLoopError`` portant ``completed`` (résultats
        publics déjà obtenus, rien masqué ni annulé en silence).

        Le ``jti`` n'est pas consommé ici : comme pour le gate, la
        consommation unique reste au point d'engagement du
        plan/action approuvé. Lot vide ou non typé = refus
        ``invalid_argument`` (jamais un succès silencieux).
        """
        if isinstance(calls, (str, bytes, Mapping)) \
                or not isinstance(calls, (list, tuple)) or not calls \
                or len(calls) > 512 \
                or any(not isinstance(call, CraftCall) for call in calls):
            raise _err(
                "invalid_argument",
                "lot Craft : 1 à 512 CraftCall typés requis")
        with self._lock:
            if registry is None:
                try:
                    registry = load_registry()
                except Exception as exc:
                    raise _err(
                        "craft_config",
                        "Registre sémantique Craft illisible : "
                        f"{type(exc).__name__}.") from exc
            # Construction d'abord : configuration produit invalide
            # refusée avant tout contrôle de contenu (rien lancé).
            adapter = self.craft_adapter(
                ident, confinement=confinement, binaries=binaries,
                project_paths=project_paths, registry=registry,
                timeout_s=timeout_s)
            writes = [call for call in calls
                      if call.access == "write"
                      or call.approval in ("plan", "enhanced")]
            if writes:
                # Égalité exacte du lot d'écriture avec le plan
                # approuvé, avant l'adaptateur (le gate revérifie
                # ensuite chaque appel : défense en profondeur).
                try:
                    claims, expected = \
                        self._verified_expected_craft_calls(
                            ident, registry)
                except AgentLoopError as exc:
                    raise _err(exc.code, exc.message,
                               completed=[]) from exc
                if claims["approval_level"] != "enhanced" and any(
                        call.approval == "enhanced"
                        for call in writes):
                    raise _err(
                        "enhanced_approval_required",
                        "Appel enhanced non couvert par "
                        "l'approbation plan : rien lancé.",
                        completed=[])
                if not lot_matches_expected(writes, expected):
                    raise _err(
                        "craft_call_out_of_plan",
                        "Lot d'écriture différent des appels dérivés "
                        "du plan approuvé (contenu, ordre ou "
                        "multiplicité) : refusé, rien lancé.",
                        completed=[])
            try:
                results = adapter.execute_many(tuple(calls))
            except CraftAdapterError as exc:
                raise _err(
                    exc.code, str(exc),
                    completed=[result.to_public_dict()
                               for result in exc.completed]) from exc
        return {
            "approval_request_id": ident,
            "executed": [result.to_public_dict() for result in results],
            "count": len(results),
        }

    def approve_plan(self, plan_id: str, *,
                     expected_hash: str) -> dict:
        """Approbation par l'interface humaine embarquée (pas un outil).

        Identité dérivée de la session locale, aucun paramètre
        d'identité. ``expected_hash`` = hash du plan exact affiché
        à l'humain dans la GUI ; différent de la demande = refus.
        """
        return self.inbox.approve(plan_id, expected_hash=expected_hash)

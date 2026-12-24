"""Service de connexion YourCut <-> MCP Quantum unique (backend local).

Chaîne complète, sans deuxième serveur à connecter par l'utilisateur :

1. L'IA se connecte au seul MCP ``https://quantum-mcp-nlox.vercel.app/mcp``
   (OAuth 2.1 + PKCE, un seul compte Quantum, une seule page d'auth,
   scopes ``quantum:yourcut:read|write`` préparés côté serveur).
2. ``yourcut.pairing_start`` (écriture, approbation explicite) émet un
   code d'appairage à usage unique ; l'utilisateur le tape dans YourCut.
3. Ici, ``pair()`` échange ce code (``relay.claim``) contre un
   ``device_id`` + jeton d'appareil ; le jeton va **uniquement** dans le
   coffre système (``system_vault``), le ``device_id`` (non secret) dans
   un petit fichier d'état 0600. Le code et le jeton ne sont jamais
   journalisés, affichés ni renvoyés à l'appelant.
4. ``poll_loop()`` récupère les commandes dispatchées par le MCP unique
   (polling sortant, aucun port entrant), les exécute via
   ``LocalExecutor`` sur le serveur local existant, poste le résultat.

Sécurité de l'exécution distante (fail-closed, tâche 12b 2026-12-21) :

- **Outils enregistrés sûrs** (table ``scopes.TOOL_SCOPES`` ;
  46 au 2026-12-21 : 24 lecture + 22 écriture) délégués au ``McpServer`` local, qui reste
  seul juge : scopes de session, schémas, garde brut, approbations.
  Le relais n'ajoute aucun contournement et n'approuve jamais rien.
- Écritures liées à un plan (``timeline_apply_operations``,
  ``clip_*``, ``effect_*``, ``audio_mix_update``, ``captions_update``,
  ``color_update``) : le serveur exige ``plan_id`` + ``plan_hash`` +
  ``expected_revision`` + ``idempotency_key`` d'un plan **approuvé
  localement hors MCP** (assertion signée tâche 3, hash exact, usage
  unique) ; sans cela refus typés ``plan_approval_required`` /
  ``plan_not_approved``. Le flux distant complet est donc :
  ``plan_preview`` (demande déposée sur l'appareil) → approbation
  humaine locale du plan exact → réémission de l'outil d'écriture.
- Actions à approbation (``project_create``, ``history_undo/redo``,
  ``project_snapshot``, et renforcées ``render_create`` /
  ``export_interchange``) : premier appel = demande déposée,
  refus typé ``approval_required`` portant ``approval_request_id``
  (préservé, assaini, par ``relay.py``) ; exécution seulement après
  approbation locale exacte et réémission avec cet id + même clé
  d'idempotence. ``transition_set``/``keyframe_set``/``text_update``
  (branchés 2026-12-22) suivent le flux plan ci-dessus ;
  ``asset_import``/``voice_generate`` suivent le flux renforcé
  (voix non provisionnée par l'hôte = refus typé
  ``write_not_available``, jamais de demande pour une action
  impossible).
- ``job_start``/``job_cancel`` : kinds sensibles (rendu) refusés sans
  approbation par le gestionnaire de jobs ; annuler n'en crée pas.
- Auto-approbation déclarée en paramètre (``approved``,
  ``approval_hash``…) refusée par le relais avant le serveur.
- ``plan_apply`` (ancien format du patch serveur préparé) : toujours
  refusé ``local_approval_required``, jamais traduit en silence ; le
  patch de déploiement dispatchera les outils réels ci-dessus.
- Canoniques du registre non alignés scopes/serveur (aucun au
  2026-12-21 après alignement tâche 6 ; mécanisme conservé) :
  refus typé ``tool_not_exposed``, pas
  annoncés en capacités. Tout le reste : ``unsupported_action`` ;
  brut (command_run/shell/ui_*) refusé par ``relay.py`` en amont.
- Pause locale (``pause()``/``resume()``, persistée) : le polling
  refuse ``relay_paused`` avant tout réseau ; ``unpair()`` oublie
  l'appareil localement (révocation serveur honnêtement non faite) ;
  ``revoke()`` (tâche 12c) demande la révocation serveur puis efface
  localement, sans jamais l'affirmer sans réponse serveur. Signal
  ``device_revoked`` au poll = terminal : effacement + arrêt.

État au 2026-12-22 (revérifié en lecture seule via le connecteur) :
le MCP live n'expose aucun outil ``yourcut.*``
(107 outils, guide v1.21.0, scopes effectifs sans yourcut) : l'appairage
réel échouera donc côté serveur jusqu'au déploiement final décidé par
Nlox. Ce module est la préparation locale testée, pas une promesse live.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.mcp import relay
from yourcut.mcp.registry import ENTREES
from yourcut.mcp.relay import RelayError
from yourcut.mcp.scopes import (
    SCOPE_READ,
    SCOPE_WRITE,
    TOOL_APPROVAL,
    TOOL_SCOPES,
)
from yourcut.mcp.system_vault import SystemVault, VaultError, default_vault

__all__ = [
    "MCP_URL",
    "LocalExecutor",
    "RelayService",
    "capability_table",
    "connection_status",
]

MCP_URL = "https://quantum-mcp-nlox.vercel.app/mcp"
_STATE_FILE = "quantum-connection.json"
_VAULT_ACCOUNT = "device-token"

# Enregistrés au registre gelé mais pas encore alignés scopes/serveur
# local : refusés tool_not_exposed (fail-closed), jamais exécutés par
# un chemin latéral qui contournerait la table des scopes (tâche 6).
_NOT_EXPOSED = frozenset(
    e.nom for e in ENTREES if e.registered) - frozenset(relay.CAPABILITIES)

# L'approbation ne se déclare pas : refusés avant le serveur local
# (qui les refuse aussi, défense en profondeur).
_SELF_APPROVAL_KEYS = frozenset({
    "approved", "approval", "approval_hash", "consent", "user_approved",
})

# Métadonnées d'erreur du serveur local relayables au MCP distant
# (assainies une seconde fois par relay._safe_error_details).
_DETAIL_KEYS = ("approval_request_id", "approval_level", "action",
                "missing_scope", "missing", "malformed")


def capability_table() -> list[dict]:
    """Capacités du relais avec scope + niveau d'approbation par outil."""
    return [{
        "action": action,
        "tool": "yourcut." + action,
        "scope": TOOL_SCOPES["yourcut." + action],
        "approval": TOOL_APPROVAL["yourcut." + action],
    } for action in relay.CAPABILITIES]


class LocalExecutor:
    """Exécute les actions du relais sur le McpServer local existant.

    ``server`` est un ``yourcut.mcp.server.McpServer`` (ou tout objet
    avec ``handle(message)`` compatible, pour les tests). L'initialize
    MCP est fait paresseusement au premier appel délégué, avec un nom
    de client stable (``yourcut-relay-quantum``) : l'acteur de session
    survit ainsi aux redémarrages, condition pour qu'une approbation
    locale déposée avant redémarrage reste réémissible après. Si le
    serveur était déjà initialisé, son acteur fait foi.
    Les erreurs d'outil deviennent des exceptions à ``code`` stable
    (+ détails d'approbation assainis), relayées par ``relay.poll_once``.
    """

    def __init__(self, server: Any):
        self._server = server
        self._seq = 0
        self._initialized = False

    def __call__(self, action: str, args: Mapping[str, Any]) -> dict:
        if action == "plan_apply":
            # Ancien format inventé : jamais traduit, jamais exécuté
            # (voir docstring du module). Rien n'est modifié.
            raise RelayError("local_approval_required")
        if not isinstance(action, str) or not isinstance(args, Mapping):
            raise RelayError("invalid_argument")
        tool = "yourcut." + action
        if tool not in TOOL_SCOPES:
            if action in _NOT_EXPOSED:
                raise RelayError("tool_not_exposed")
            raise RelayError("unsupported_action")
        if _SELF_APPROVAL_KEYS & set(args):
            raise RelayError("invalid_argument")
        return self._call_tool(tool, args)

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        if self._server is None:
            raise RelayError("backend_error")
        self._seq += 1
        # Réponse ignorée : succès, ou « déjà initialisé » si
        # l'interface locale avait ouvert la session avant le relais.
        self._server.handle({
            "jsonrpc": "2.0", "id": self._seq, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18",
                       "clientInfo": {"name": "yourcut-relay-quantum"}},
        })

    def _call_tool(self, name: str, args: Mapping[str, Any]) -> dict:
        self._ensure_initialized()
        self._seq += 1
        response = self._server.handle({
            "jsonrpc": "2.0", "id": self._seq, "method": "tools/call",
            "params": {"name": name, "arguments": dict(args)},
        })
        if not isinstance(response, dict):
            raise RelayError("backend_error")
        # Réponse locale malformée (result/error non-objet) : erreur
        # typée, jamais un AttributeError qui tuerait le cycle sans
        # résultat posté (commande empoisonnée re-pollée en boucle).
        result = response.get("result")
        if not isinstance(result, dict):
            raise RelayError("backend_error")
        payload = result.get("structuredContent")
        if not isinstance(payload, dict):
            raise RelayError("backend_error")
        if result.get("isError"):
            error = payload.get("error")
            if not isinstance(error, dict):
                error = {}
            code = error.get("code")
            details = {key: error[key] for key in _DETAIL_KEYS
                       if key in error}
            # Le niveau d'approbation de la table fait foi si le
            # serveur ne l'a pas nommé (refus de scope, schéma…).
            details.setdefault("approval_level", TOOL_APPROVAL[name])
            raise RelayError(
                code if isinstance(code, str) and code else "backend_error",
                details)
        return payload


class RelayService:
    """Appairage + polling du backend local YourCut.

    ``state_dir`` reçoit uniquement le ``device_id`` non secret.
    ``vault``/``claim_fn``/``poll_fn``/``sleep_fn`` sont injectables
    pour les tests (aucun réseau, aucun vrai trousseau en test).
    """

    # Cooldown entre tentatives de refresh du hash L2 : une salve de
    # commandes au hash étranger ne transforme pas l'appareil en
    # amplificateur vers l'endpoint subject-hash (bucket rate-limit
    # partagé par IP côté serveur). Première tentative immédiate ; une
    # rotation serveur se résorbe en ≤ 60 s + un poll.
    _REFRESH_COOLDOWN_S = 60.0

    def __init__(self, state_dir: str | Path, *,
                 vault: Optional[SystemVault] = None,
                 claim_fn: Callable[..., Mapping[str, Any]] = relay.claim,
                 revoke_fn: Callable[..., Mapping[str, Any]] = relay.revoke,
                 poll_fn: Callable[..., Mapping[str, Any]] = relay.poll_once,
                 subject_hash_fn: Callable[..., str] = relay.fetch_subject_hash,
                 sleep_fn: Callable[[float], None] = time.sleep,
                 monotonic_fn: Callable[[], float] = time.monotonic):
        self._dir = Path(state_dir)
        self._vault = vault or default_vault()
        self._claim = claim_fn
        self._revoke = revoke_fn
        self._poll = poll_fn
        self._subject_hash = subject_hash_fn
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._last_refresh_at: Optional[float] = None

    # -- état non secret ----------------------------------------------------

    @property
    def _state_path(self) -> Path:
        return self._dir / _STATE_FILE

    def _read_state(self) -> dict:
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            # État corrompu/pathologique = non appairé, pas un crash.
            return {}
        return data if isinstance(data, dict) else {}

    def _write_state(self, state: dict) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        tmp = self._state_path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, json.dumps(state).encode())
        finally:
            os.close(fd)
        os.replace(tmp, self._state_path)

    # -- liaison L2 (subject_hash) -------------------------------------------
    # Le hash est un HMAC opaque du compte propriétaire, pas un secret
    # d'authentification (l'empreinte 12 hex est déjà affichée côté
    # compte) : l'état 0600 suffit, le coffre reste réservé au jeton.
    # Jamais journalisé en complet, jamais rendu en complet par
    # status()/pair()/adopt_device() — empreinte 12 hex au plus.
    # pause()/resume() relisent et réécrivent l'état entier : la liaison
    # survit ; unpair()/revoke() effacent l'état : elle part avec.

    @staticmethod
    def _subject_status(state: dict) -> dict:
        subject_hash = state.get("subject_hash")
        if relay.valid_subject_hash(subject_hash):
            return {"subject_bound": True,
                    "subject_fingerprint": subject_hash[:12]}
        return {"subject_bound": False, "subject_fingerprint": None}

    def _bound_subject_hash(self) -> Optional[str]:
        subject_hash = self._read_state().get("subject_hash")
        return subject_hash if relay.valid_subject_hash(subject_hash) \
            else None

    def _refresh_subject_hash(self, device_id: str,
                              token: str) -> Optional[str]:
        """Re-lie l'appareil via l'endpoint authentifié, ou ``None``.

        Migration sans re-pairing (appareil appairé avant L2) et
        absorption d'une rotation du secret serveur : l'endpoint ne
        rend que le hash du propriétaire de *cet* appareil. Cooldown
        60 s entre tentatives (voir ``_REFRESH_COOLDOWN_S``). Persiste
        seulement si l'état désigne toujours le même appareil : un
        unpair/re-pair concurrent ne doit ni ressusciter un état effacé
        ni lier le mauvais appareil. Toute erreur vaut ``None`` (la
        porte refuse alors toute commande, lecture comprise ; une
        révocation réelle ressurgira au poll suivant, chemin terminal).
        """
        now = self._monotonic()
        if self._last_refresh_at is not None \
                and now - self._last_refresh_at < self._REFRESH_COOLDOWN_S:
            return None
        self._last_refresh_at = now
        try:
            subject_hash = self._subject_hash(device_id, token)
        except Exception:
            return None
        if not relay.valid_subject_hash(subject_hash):
            return None
        state = self._read_state()
        if state.get("device_id") != device_id:
            return None
        state["subject_hash"] = subject_hash
        state["subject_bound_at"] = int(time.time())
        self._write_state(state)
        return subject_hash

    # -- appairage ------------------------------------------------------------

    def pair(self, code: str, device_name: str = "YourCut local") -> dict:
        """Échange le code d'appairage ; jeton -> coffre système seul.

        Ne renvoie que ``{status, device_id, subject_bound,
        subject_fingerprint}`` : jamais le jeton, jamais le code, jamais
        le hash complet. Si le coffre est indisponible, on refuse
        **avant** l'appel réseau pour ne pas brûler le code à usage
        unique. Liaison L2 : le ``subject_hash`` renvoyé au claim, s'il
        est bien formé, est persisté dans l'état 0600 (HMAC opaque, pas
        un secret d'authentification ; le coffre reste réservé au
        jeton) ; absent/``null``/malformé, l'appareil est appairé
        **non lié** (commandes refusées ``subject_unbound``,
        lectures comprises, jusqu'au premier refresh) plutôt que de brûler le code sur un échec.
        """
        if self._vault.backend_name() is None:
            raise RelayError("vault_unavailable")
        if self.status()["paired"]:
            # Ré-appairer par-dessus laisserait l'ancien appareil
            # vivant côté serveur (orphelin, jeton encore valide).
            # Refus avant réseau : code non brûlé ; révoquer/désappairer
            # d'abord, explicitement.
            raise RelayError("already_paired")
        response = self._claim(code, device_name=device_name)
        if not isinstance(response, Mapping):
            raise RelayError("invalid_response")
        device_id = response.get("device_id")
        token = response.get("device_token")
        if (not isinstance(device_id, str) or not device_id
                or len(device_id) > 128
                or not isinstance(token, str) or not token):
            raise RelayError("invalid_response")
        try:
            self._vault.store(_VAULT_ACCOUNT, token)
        except VaultError as exc:
            raise RelayError(exc.code) from None
        state = {"device_id": device_id, "mcp_url": MCP_URL,
                 "paired_at": int(time.time()), "paused": False}
        subject_hash = response.get("subject_hash")
        if relay.valid_subject_hash(subject_hash):
            state["subject_hash"] = subject_hash
            state["subject_bound_at"] = int(time.time())
        self._write_state(state)
        return {"status": "paired", "device_id": device_id,
                **self._subject_status(state)}

    def adopt_device(self, device_id: str, token: str,
                     subject_hash: Optional[str] = None) -> dict:
        """Adopte un appareil déjà appairé (déploiement cloud).

        Cas d'usage : le disque d'un hébergeur gratuit est éphémère,
        l'état local disparaît à chaque redéploiement. La plateforme
        réinjecte alors ``device_id`` + jeton depuis ses secrets
        (variables d'environnement chiffrées de l'hébergeur, jamais
        le dépôt ni les journaux) et cette méthode réécrit l'état
        local exactement comme ``pair()``. Aucun appel réseau, aucun
        secret renvoyé ni journalisé. Refus si déjà appairé sur un
        autre appareil (même garde anti-orphelin que ``pair()``).
        ``subject_hash`` optionnel (liaison L2) : fourni mais malformé =
        refus ``invalid_device`` (fail-closed) ; absent = non lié
        jusqu'au premier refresh authentifié (commandes refusées,
        lectures comprises). Le cloud éphémère passe par ici et hérite
        donc de la porte.
        """
        if (not isinstance(device_id, str) or not device_id
                or len(device_id) > 128
                or not isinstance(token, str) or not token
                or any(ord(ch) < 0x20 for ch in token)
                or (subject_hash is not None
                    and not relay.valid_subject_hash(subject_hash))):
            raise RelayError("invalid_device")
        current = self.status()
        if current["paired"] and current["device_id"] != device_id:
            raise RelayError("already_paired")
        if self._vault.backend_name() is None:
            raise RelayError("vault_unavailable")
        try:
            self._vault.store(_VAULT_ACCOUNT, token)
        except VaultError as exc:
            raise RelayError(exc.code) from None
        state = {"device_id": device_id, "mcp_url": MCP_URL,
                 "paired_at": int(time.time()), "paused": False}
        if subject_hash is not None:
            state["subject_hash"] = subject_hash
            state["subject_bound_at"] = int(time.time())
        self._write_state(state)
        return {"status": "adopted", "device_id": device_id,
                **self._subject_status(state)}

    def unpair(self) -> dict:
        """Oublie l'appareil localement (coffre + état). Révocation
        serveur = outil MCP dédié quand il existera ; ici on ne prétend
        pas l'avoir faite."""
        removed = False
        try:
            removed = self._vault.delete(_VAULT_ACCOUNT)
        except VaultError as exc:
            raise RelayError(exc.code) from None
        try:
            self._state_path.unlink()
        except OSError:
            pass
        return {"status": "unpaired", "vault_entry_removed": removed,
                "server_revocation": "not_performed_local_only"}

    def _wipe_local(self) -> bool:
        removed = False
        try:
            removed = self._vault.delete(_VAULT_ACCOUNT)
        except VaultError as exc:
            raise RelayError(exc.code) from None
        try:
            self._state_path.unlink()
        except OSError:
            pass
        return removed

    def revoke(self, *, force_local: bool = False) -> dict:
        """Révocation serveur + effacement local (contrat tâche 12c).

        Succès serveur (ou déjà révoqué/inconnu côté serveur) :
        jeton effacé du coffre, état local supprimé. Serveur
        injoignable/autre erreur : **rien n'est effacé** et le retour
        dit honnêtement ``not_performed`` (réessayable), sauf
        ``force_local=True`` explicite — effacement local seul,
        révocation serveur toujours déclarée non faite. Jamais de
        « révoqué » affirmé sans réponse serveur.
        """
        state = self._read_state()
        device_id = state.get("device_id")
        token = None
        if isinstance(device_id, str) and device_id:
            try:
                token = self._vault.load(_VAULT_ACCOUNT)
            except VaultError as exc:
                raise RelayError(exc.code) from None
        if not token:
            removed = self._wipe_local()
            return {"status": "unpaired", "vault_entry_removed": removed,
                    "server_revocation": "not_performed_not_paired"}
        try:
            self._revoke(device_id, token)
            outcome = "performed"
        except RelayError as exc:
            if exc.code in ("device_revoked", "device_not_linked"):
                outcome = "already_revoked"
            elif force_local:
                removed = self._wipe_local()
                return {"status": "unpaired",
                        "vault_entry_removed": removed,
                        "server_revocation": "not_performed_local_only",
                        "server_error": exc.code}
            else:
                return {"status": "still_paired",
                        "vault_entry_removed": False,
                        "server_revocation": "not_performed",
                        "server_error": exc.code}
        removed = self._wipe_local()
        return {"status": "revoked", "vault_entry_removed": removed,
                "server_revocation": outcome}

    # -- pause locale -----------------------------------------------------------

    def pause(self) -> dict:
        """Met le relais en pause (persistée) : plus aucun polling,
        donc plus aucune commande distante exécutée, jusqu'à resume.
        L'appairage et le jeton au coffre sont conservés."""
        state = self._read_state()
        state["paused"] = True
        self._write_state(state)
        return {"status": "paused"}

    def resume(self) -> dict:
        state = self._read_state()
        state["paused"] = False
        self._write_state(state)
        return {"status": "resumed"}

    @property
    def paused(self) -> bool:
        return self._read_state().get("paused") is True

    def status(self) -> dict:
        """État de connexion sans aucun secret (affichable tel quel)."""
        state = self._read_state()
        device_id = state.get("device_id")
        backend = self._vault.backend_name()
        has_token = False
        if backend is not None and device_id:
            try:
                has_token = self._vault.load(_VAULT_ACCOUNT) is not None
            except VaultError:
                has_token = False
        return {
            "mcp_url": MCP_URL,
            "paired": bool(device_id and has_token),
            "device_id": device_id if isinstance(device_id, str) else None,
            "paused": state.get("paused") is True,
            # Jamais vérifié sans appel serveur : ne pas prétendre
            # « non révoqué » sur la seule foi de l'état local.
            "revocation": "not_checked",
            "vault_backend": backend,
            "token_in_vault": has_token,
            # Liaison L2 honnête : non lié = commandes refusées
            # subject_unbound jusqu'au premier refresh ; empreinte
            # 12 hex à rapprocher de yourcut.device_status, jamais le
            # hash complet.
            **self._subject_status(state),
            "scopes_prepared": [SCOPE_READ, SCOPE_WRITE],
            "capabilities": list(relay.CAPABILITIES),
            "capabilities_count": len(relay.CAPABILITIES),
        }

    # -- polling ----------------------------------------------------------------

    def poll_loop(self, execute: Callable[[str, Mapping[str, Any]], dict],
                  *, max_cycles: Optional[int] = None,
                  idle_delay_s: float = 2.0,
                  max_backoff_s: float = 60.0,
                  on_cycle: Optional[Callable[[dict], None]] = None) -> dict:
        """Boucle de polling sortant bornée/backoff, arrêt propre.

        ``max_cycles=None`` = jusqu'à interruption (usage réel) ; les
        tests passent une borne. Une erreur réseau ne tue pas la boucle :
        backoff exponentiel plafonné, compteur d'erreurs rapporté.
        Le jeton est relu du coffre à chaque cycle (rotation/révocation
        locale prises en compte) et n'est jamais journalisé.
        ``on_cycle`` (vague 10) est appelé après chaque cycle, erreurs
        comprises, avec les compteurs courants : c'est lui qui rend le
        heartbeat honnête pendant le régime normal (avant, le fichier
        n'était écrit qu'au retour de la boucle, donc jamais en ligne,
        et ``heartbeat_age_s`` restait nul/périmé). Une exception du
        callback ne tue jamais la boucle.
        """
        device_id = self._read_state().get("device_id")
        if not isinstance(device_id, str) or not device_id:
            raise RelayError("not_paired")
        cycles = done = failed = errors = 0
        backoff = idle_delay_s
        # F3 (cycle16) : dernier motif relay_warning allowlisté vu,
        # remonté à on_cycle (heartbeat) et au bilan — sans lui, un
        # pepper absent à file non vide ne laissait qu'un compteur
        # failed générique côté opérateur.
        last_warnings: list = []

        def _notify(last_status: str, warnings=()) -> None:
            if on_cycle is None:
                return
            payload = {"cycles": cycles, "done": done,
                       "failed": failed, "errors": errors,
                       "last_status": last_status}
            if warnings:
                payload["relay_warning"] = warnings[0]
                payload["relay_warnings"] = list(warnings)
            try:
                on_cycle(payload)
            except Exception:
                pass  # heartbeat best-effort, jamais fatal

        while max_cycles is None or cycles < max_cycles:
            if self.paused:
                # Pause locale : refus avant tout réseau, y compris
                # si elle a été posée pendant la boucle.
                raise RelayError("relay_paused")
            cycles += 1
            try:
                token = self._vault.load(_VAULT_ACCOUNT)
            except VaultError as exc:
                raise RelayError(exc.code) from None
            if not token:
                raise RelayError("not_paired")
            try:
                # Porte L2 : liaison relue à chaque cycle (migration /
                # rotation prises en compte), refresh authentifié
                # borné par cooldown. Aucun repli try/except TypeError :
                # un poll_fn incompatible doit échouer bruyamment en
                # test, pas retomber silencieusement sans porte.
                result = self._poll(
                    device_id, token, execute,
                    bound_subject_hash=self._bound_subject_hash(),
                    refresh_subject_hash=lambda: self._refresh_subject_hash(
                        device_id, token))
            except RelayError as exc:
                if exc.code in ("device_revoked", "device_not_linked"):
                    # Terminal (contrat 12c) : le jeton ne vaudra plus
                    # jamais ; effacer coffre+état et arrêter, au lieu
                    # de re-poller en backoff pour toujours.
                    self._wipe_local()
                    raise
                errors += 1
                _notify("error")
                self._sleep(backoff)
                backoff = min(backoff * 2, max_backoff_s)
                continue
            except Exception:
                # Réseau/serveur indisponible (dont MCP pas encore
                # déployé avec yourcut.*) : attendre, ne pas boucler sec.
                errors += 1
                _notify("error")
                self._sleep(backoff)
                backoff = min(backoff * 2, max_backoff_s)
                continue
            backoff = idle_delay_s
            status = result.get("status")
            if status == "done":
                done += 1
            elif status == "failed":
                failed += 1
            # Re-assainir : un poll_fn injecté ne peut pas injecter un
            # motif inventé dans le heartbeat/bilan.
            warnings = relay.sanitized_relay_warnings(
                result if isinstance(result, dict) else {})
            if warnings:
                last_warnings = warnings
            _notify(str(status or "idle"), warnings)
            if status not in ("done", "failed"):  # idle
                if max_cycles is None or cycles < max_cycles:
                    self._sleep(idle_delay_s)
        bilan = {"cycles": cycles, "done": done, "failed": failed,
                 "errors": errors}
        if last_warnings:
            bilan["relay_warning"] = last_warnings[0]
            bilan["relay_warnings"] = list(last_warnings)
        return bilan


def connection_status(state_dir: str | Path) -> dict:
    return RelayService(state_dir).status()

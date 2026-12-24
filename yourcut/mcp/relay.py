"""Backend local YourCut derrière le MCP Quantum UNIQUE.

Ce n'est PAS un serveur à connecter : l'utilisateur connecte seulement
https://quantum-mcp-nlox.vercel.app/mcp (une auth pour tout
l'écosystème). Ce relais local s'appaire au compte Quantum
(yourcut.pairing_start -> code), puis poll les commandes yourcut.*
dispatchées par le MCP unique, les exécute localement
(read_tools / write_path) et poste les résultats. Token appareil lu
depuis l'environnement, jamais journalisé.

Durcissement (revue T1c) : base HTTPS imposée (http seulement en
local), redirections refusées (urllib recopie l'en-tête Authorization
vers l'hôte de destination, y compris en http), réponses bornées et
validées, aucune exécution sans command_id corrélable, code d'erreur
assaini avant envoi. Porte L2 fail-closed (cycle11, durcie cycle12) :
``subject_hash``, ``granted_scopes`` et ``expires_at`` descendus par
le serveur sont contrôlés avant exécution (voir ``_l2_gate``) ;
absent, malformé ou faux = refus pour tout, lecture comprise (aucun
downgrade « legacy dégradé » : un champ retiré ou un refresh en échec
ne rouvre jamais une lecture).

Capacités : dérivées de la table des scopes
(``scopes.TOOL_SCOPES`` ; 92 outils au 2026-12-23 (L15 proxies +
L16 multicam + L18 Lottie, 85 -> 88 -> 90 -> 92) : 42 lecture +
50 écriture, canoniques
34/34, manifeste
``docs/mcp-quantum/manifeste.json`` régénéré et ``--check`` vert),
jamais recopiées à la main — un outil qui entre/sort de la table
entre/sort du relais dans le même lot. Aucun ``plan_apply``
inventé : l'écriture distante passe par les outils réels
(``plan_preview`` puis outil d'écriture avec plan approuvé
localement, ou ``approval_request_id``), voir ``relay_service``.
Les 17 candidats hors cœur ne sont **pas** annoncés : fail-closed
tant que l'alignement registre/scopes/serveur n'est pas cohérent.
Publication via relais = paquet local approuvé localement
(``publish_create``, aucun envoi) ou refus sans connecteur.
"""
from __future__ import annotations

import hmac
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key
from yourcut.mcp.scopes import (
    SCOPE_FULL,
    SCOPE_READ,
    SCOPE_WRITE,
    TOOL_SCOPES,
    has_scope,
)

# Actions dispatchables = outils enregistrés sûrs de la table des
# scopes, préfixe yourcut. retiré (format d'action du relais).
CAPABILITIES = [name.removeprefix("yourcut.") for name in TOOL_SCOPES]

_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ERROR_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class RelayError(Exception):
    """Refus typé du relais ; ``code`` stable, sans secret ni chemin.

    ``details`` (optionnel) porte uniquement les métadonnées
    d'approbation nécessaires au flux distant — ``approval_request_id``
    à réémettre après approbation locale, niveau, champs manquants —
    assainies par :func:`_safe_error_details` avant tout envoi.
    """

    def __init__(self, code, details=None):
        super().__init__(code)
        self.code = code
        self.details = details if isinstance(details, dict) else {}


def _validate_base(raw):
    """Base du MCP : https partout, http seulement en boucle locale.

    Refuse identifiants dans l'URL, query et fragment : le token
    appareil et le code d'appairage ne doivent partir qu'en TLS vers
    l'hôte configuré. La valeur refusée n'est jamais réaffichée.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise RelayError("invalid_base")
    base = raw.strip().rstrip("/")
    if any(ord(ch) < 0x20 or ch == " " for ch in base):
        raise RelayError("invalid_base")
    parts = urllib.parse.urlsplit(base)
    if (parts.username or parts.password or parts.query or parts.fragment
            or not parts.hostname):
        raise RelayError("invalid_base")
    if parts.scheme == "https":
        return base
    if parts.scheme == "http" and parts.hostname in _LOCAL_HOSTS:
        return base
    raise RelayError("invalid_base")


BASE = _validate_base(
    os.environ.get("YOURCUT_MCP_BASE", "https://quantum-mcp-nlox.vercel.app"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse toute redirection : l'API répond en direct ou échoue.

    Sans ceci, urllib suit 301/302/303 en recopiant Authorization
    (seuls Content-* sont retirés) vers n'importe quel hôte http(s),
    ce qui livrerait le token appareil à un tiers.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(
            req.full_url, code, "redirect_refused", headers, fp)


_DEFAULT_OPENER = urllib.request.build_opener(_NoRedirect())


def _check_text(value, max_len):
    return (isinstance(value, str) and bool(value.strip())
            and len(value) <= max_len
            and not any(ord(ch) < 0x20 for ch in value))


# Codes d'erreur serveur relayables tels quels (contrat tâche 12c,
# docs/plan-concret/tache-12c-revocation.md). Tout autre code/corps
# d'erreur HTTP devient ``http_error`` : jamais de message serveur,
# chemin ou secret recopié dans une exception locale/journal.
_SERVER_ERROR_CODES = frozenset({
    "device_revoked", "device_not_linked", "device_paused",
    "pairing_code_invalid", "pairing_code_expired",
    "pairing_code_used", "pairing_rate_limited",
    "unauthorized", "forbidden", "invalid_argument",
    "command_not_found", "command_expired",
    # L2 : pepper serveur absent — code typé relayé tel quel pour que
    # l'appareil reste honnêtement non lié (commandes refusées),
    # au lieu d'un http_error indiagnosticable.
    "subject_hash_unavailable",
})


def _http_error_code(exc):
    """Code typé d'une réponse HTTP d'erreur, corps borné + allowlist."""
    try:
        raw = exc.read(_MAX_RESPONSE_BYTES + 1)
        data = json.loads(raw.decode()) if len(raw) <= _MAX_RESPONSE_BYTES \
            else {}
    except Exception:
        data = {}
    code = None
    if isinstance(data, dict):
        error = data.get("error")
        code = error.get("code") if isinstance(error, dict) else data.get("code")
    if isinstance(code, str) and code in _SERVER_ERROR_CODES:
        return code
    if getattr(exc, "code", None) in (401, 403) and code is None:
        return "unauthorized"
    return "http_error"


def _post(path, payload, token=None, opener=None):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method="POST")
    open_fn = opener or _DEFAULT_OPENER.open
    try:
        with open_fn(req, timeout=30) as resp:
            raw = resp.read(_MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        # Réponse d'erreur du serveur (dont révocation 401/403/410) :
        # code typé assaini, jamais le corps brut.
        raise RelayError(_http_error_code(exc)) from None
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise RelayError("response_too_large")
    try:
        data = json.loads(raw.decode())
    except (ValueError, UnicodeDecodeError, RecursionError):
        # RecursionError : JSON pathologiquement imbriqué (dans la
        # borne de taille) — réponse invalide typée, pas un crash
        # qui laisserait la commande empoisonnée en tête de file.
        raise RelayError("invalid_response") from None
    if not isinstance(data, dict):
        raise RelayError("invalid_response")
    return data


def claim(code, device_name="YourCut local", opener=None):
    if not _check_text(code, 128) or not _check_text(device_name, 128):
        raise RelayError("invalid_argument")
    return _post("/yourcut/pair/claim",
                 {"code": code, "device_name": device_name,
                  "capabilities": CAPABILITIES}, opener=opener)


def revoke(device_id, token, opener=None):
    """Révocation serveur par l'appareil lui-même (contrat 12c).

    POST /yourcut/device/revoke authentifié par le jeton d'appareil :
    le serveur pose un tombstone, invalide le jeton, annule les
    commandes en file. Idempotent côté serveur : un appareil déjà
    révoqué/inconnu répond ``device_revoked``/``device_not_linked``
    typé, que l'appelant traite comme « déjà révoqué », pas un succès
    inventé. N'efface rien localement (voir RelayService.revoke).
    """
    if not _check_text(device_id, 128) or not _check_text(token, 4096):
        raise RelayError("invalid_argument")
    return _post("/yourcut/device/revoke", {"device_id": device_id},
                 token=token, opener=opener)


def _safe_error_code(exc):
    code = getattr(exc, "code", None)
    if isinstance(code, str) and _ERROR_CODE_RE.fullmatch(code):
        return code
    return "backend_error"


_ID_DETAIL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_SCOPE_DETAIL_RE = re.compile(r"^quantum:[a-z][a-z0-9_]*:(read|write)$")
_APPROVAL_LEVELS = frozenset({"none", "plan", "enhanced"})


def _safe_error_details(exc):
    """Métadonnées d'erreur postables : allowlist stricte, rien d'autre.

    Sans ``approval_request_id``, le flux d'écriture distante serait
    une impasse (demande déposée localement, jamais réémissible) ;
    avec un passage libre, un message/chemin local fuirait. On ne
    laisse donc passer que des identifiants/niveaux/champs bornés.
    """
    raw = getattr(exc, "details", None)
    if not isinstance(raw, dict):
        return {}
    safe = {}
    request_id = raw.get("approval_request_id")
    if isinstance(request_id, str) and _ID_DETAIL_RE.fullmatch(request_id):
        safe["approval_request_id"] = request_id
    level = raw.get("approval_level")
    # isinstance d'abord : un niveau non hashable (liste/dict d'une
    # erreur malformée) crasherait le test d'appartenance au frozenset.
    if isinstance(level, str) and level in _APPROVAL_LEVELS:
        safe["approval_level"] = level
    action = raw.get("action")
    if isinstance(action, str) and action in CAPABILITIES:
        safe["action"] = action
    scope = raw.get("missing_scope")
    if isinstance(scope, str) and _SCOPE_DETAIL_RE.fullmatch(scope):
        safe["missing_scope"] = scope
    for key in ("missing", "malformed"):
        values = raw.get(key)
        if isinstance(values, list) and len(values) <= 16 and all(
                isinstance(v, str) and _ERROR_CODE_RE.fullmatch(v)
                for v in values):
            safe[key] = list(values)
    return safe


# -- Porte L2 fail-closed côté appareil (cycle11, design agent-28 ;
# -- downgrade lecture fermé cycle12) ------------------------------------
#
# Principe : absent, malformé ou faux = refus pour tout, lecture
# comprise. Le serveur descend ``subject_hash`` (HMAC du compte
# propriétaire), ``granted_scopes`` et ``expires_at`` (secondes epoch,
# TTL 600 s) avec chaque commande ; aucune commande (lecture ou
# écriture, ``plan_preview`` classé écriture) n'est exécutée que si les
# trois champs sont présents, bien formés et concordants avec la
# liaison de l'appareil. Le cycle11 servait encore les lectures en
# « legacy dégradé » (champs absents, ou refresh en échec) : c'était un
# downgrade — retirer les champs, ou faire échouer le refresh,
# contournait sujet/scopes/expiration, y compris sur un appareil déjà
# lié. Legacy et commande forgée/corrompue étant indistinguables, les
# deux échouent fermé (même choix que le serveur cycle11). La migration
# d'un appairage antérieur à L2 reste possible sans re-pairing : le
# serveur descend le hash, le refresh authentifié lie l'appareil, puis
# la commande s'exécute ; refresh impossible = refus typé, jamais
# d'exécution non vérifiée. Prix assumé : serveur sans champs L2 ou
# pepper absent = lectures aussi refusées jusqu'à correction serveur.
# Aucun détail d'erreur ne contient le hash.

_SUBJECT_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
# Miroir de filterGrantedScopes serveur : seuls ces scopes descendent.
_GRANTABLE_SCOPES = frozenset({SCOPE_READ, SCOPE_WRITE, SCOPE_FULL})
# expires_at au-delà = commande forgée/corrompue. Fenêtre alignée
# sur le contrat serveur (cycle12 agent-20, défaut combiné agent-18
# §2) : TTL 600 s + grâce d'horloge explicite 60 s = plafond 660 s,
# au lieu des 3600 s qui laissaient passer un consentement d'1 h si
# le serveur régressait. La grâce couvre une horloge appareil en
# retard <= 60 s (expires_at paraît alors jusqu'à 660 s devant) ;
# prix assumé : consentement étendu de 60 s au plus dans ce cas.
# Aucune grâce sur l'expiration elle-même : expires_at <= now reste
# command_expired (exécuter après expiration serveur serait rejeté
# au résultat, effet fait mais statut failed).
_COMMAND_TTL_S = 600
_CLOCK_GRACE_S = 60
_MAX_EXPIRES_AHEAD_S = _COMMAND_TTL_S + _CLOCK_GRACE_S
# Motifs relay_warning serveur reconnus (F2, agent-18 §3.2) : tout
# autre motif descendu est ignoré, jamais recopié tel quel.
_RELAY_WARNINGS = frozenset({
    "subject_hash_unavailable", "device_subject_corrupt",
    "queue_corrupt_purged"})


def valid_subject_hash(value):
    """Vrai si ``value`` est un hash L2 bien formé (64 hex minuscules).

    ``fullmatch`` et non ``match`` (F2, cycle16) : le ``$`` Python
    matche aussi juste avant un newline final, donc ``match``
    acceptait 64 hex + ``\n`` (65 caractères). Une liaison
    non-canonique ainsi persistée refusait ensuite toutes les
    commandes ``subject_unbound`` (panne totale auto-infligée).
    Même correctif sur les autres regex de forme du relais
    (``_ERROR_CODE_RE``, ``_ID_DETAIL_RE``, ``_SCOPE_DETAIL_RE``).
    """
    return isinstance(value, str) and bool(_SUBJECT_HASH_RE.fullmatch(value))


def sanitized_relay_warnings(data):
    """Motifs ``relay_warning(s)`` allowlistés d'une réponse/retour.

    F3 (cycle16) : le motif nommé (pepper absent
    ``subject_hash_unavailable``, sujet/file corrompus) n'était
    surfacé qu'en idle ; à file non vide, le refus restait un
    ``subject_unbound`` générique indiagnosticable. Cette fonction
    est la seule extraction : allowlist stricte, dédupliquée,
    ``relay_warning`` singulier d'abord, scan borné (le serveur
    légitime en envoie au plus 3) — un motif inventé ou non-chaîne
    est jeté, jamais recopié.
    """
    if not isinstance(data, dict):
        return []
    warnings = []
    single = data.get("relay_warning")
    if isinstance(single, str) and single in _RELAY_WARNINGS:
        warnings.append(single)
    raw = data.get("relay_warnings")
    if isinstance(raw, list):
        for item in raw[:16]:
            if isinstance(item, str) and item in _RELAY_WARNINGS \
                    and item not in warnings:
                warnings.append(item)
                if len(warnings) == len(_RELAY_WARNINGS):
                    break
    return warnings


def fetch_subject_hash(device_id, token, opener=None):
    """Hash du compte propriétaire via POST /yourcut/device/subject-hash.

    Même base HTTPS imposée, mêmes redirections refusées, même Bearer
    que le poll. L'écho ``device_id`` et le format du hash sont validés,
    sinon ``invalid_response`` : une réponse d'un autre appareil ou
    malformée ne lie jamais rien.
    """
    if not _check_text(device_id, 128) or not _check_text(token, 4096):
        raise RelayError("invalid_argument")
    data = _post("/yourcut/device/subject-hash", {"device_id": device_id},
                 token=token, opener=opener)
    subject_hash = data.get("subject_hash")
    if data.get("device_id") != device_id \
            or not valid_subject_hash(subject_hash):
        raise RelayError("invalid_response")
    return subject_hash


def _l2_refusal(cmd, action, bound_subject_hash, now):
    """Refus L2 pur (sans réseau) : ``(code, details)`` ou ``None``.

    Ordre : ① expiration présente mais malformée/passée (évite un
    refresh réseau pour une commande déjà morte), ② sujet, ③
    ``expires_at`` absent, ④ scopes. Une commande sans aucun champ L2
    rend donc ``subject_unbound`` (le motif principal), pas
    ``invalid_command`` — lecture et écriture confondues (cycle12 :
    plus de lecture dégradée). ``bound_subject_hash`` malformé vaut
    non lié (état corrompu = tout fermé jusqu'au refresh).
    """
    required = TOOL_SCOPES["yourcut." + action]
    expires_at = cmd.get("expires_at")
    if expires_at is not None:
        # isfinite seulement sur float : math.isfinite(10**400) lève
        # OverflowError (conversion float) — un expires_at entier
        # énorme est malformé, pas un crash. La comparaison int/float
        # qui suit est exacte, sans conversion.
        if isinstance(expires_at, bool) \
                or not isinstance(expires_at, (int, float)) \
                or (isinstance(expires_at, float)
                    and not math.isfinite(expires_at)) \
                or expires_at > now + _MAX_EXPIRES_AHEAD_S:
            return "invalid_command", {"action": action,
                                        "malformed": ["expires_at"]}
        if expires_at <= now:
            return "command_expired", {"action": action}
    subject_hash = cmd.get("subject_hash")
    if not valid_subject_hash(subject_hash) \
            or not valid_subject_hash(bound_subject_hash) \
            or not hmac.compare_digest(subject_hash, bound_subject_hash):
        return "subject_unbound", {"action": action}
    if expires_at is None:
        return "invalid_command", {"action": action,
                                    "missing": ["expires_at"]}
    granted = cmd.get("granted_scopes")
    # Valider contre l'allowlist transportable avant has_scope : un
    # scope étranger/malformé y lèverait ScopeError au lieu d'un refus
    # typé propre. isinstance(str) d'abord : un élément non hashable
    # (liste/dict) crasherait le test d'appartenance au frozenset.
    # Strict (cycle12) : un élément malformé/étranger refuse toute la
    # commande, même à côté d'un scope valide — le serveur légitime
    # n'envoie que la forme canonique filtrée. Non-liste (chaîne, dict,
    # absent compris) = rien accordé ; set() borne le travail à
    # 3 valeurs malgré une liste de doublons énorme.
    if not isinstance(granted, list) or any(
            not isinstance(s, str) or s not in _GRANTABLE_SCOPES
            for s in granted) \
            or not has_scope(set(granted), required):
        return "insufficient_scope", {"action": action,
                                       "missing_scope": required}
    return None


def _l2_gate(cmd, action, bound_subject_hash, refresh_subject_hash, now_fn):
    """Porte L2 complète : refus pur + au plus un refresh authentifié.

    Sur ``subject_unbound`` avec hash commande bien formé (appareil non
    lié, ou rotation du secret serveur), ``refresh_subject_hash`` est
    appelé au plus une fois : il rend le hash du compte propriétaire de
    *cet* appareil (endpoint authentifié par le jeton, re-vérifié
    serveur), jamais celui d'un autre compte — un hash étranger ne
    matchera donc jamais le refresh. Pas de refresh si le hash commande
    est absent/malformé (serveur legacy/pepper absent : l'endpoint
    répondrait en boucle). Toute exception du refresh vaut ``None``.
    Refresh échoué = refus maintenu, lecture comprise (cycle12 : faire
    échouer le refresh ne doit pas valoir vérification — c'était le
    downgrade lecture) ; la commande suivante, après le cooldown du
    service, retentera la liaison.

    ``now_fn`` est ré-évalué après le refresh (F1, cycle16) : le
    refresh est un appel réseau (timeout 30 s), juger avec l'horloge
    figée d'avant laissait exécuter une commande expirée pendant le
    refresh. Le re-jugement complet couvre expiration et fenêtre
    +660 ; le refus initial ``invalid_command`` (+661) précède
    toujours tout refresh.
    """
    refusal = _l2_refusal(cmd, action, bound_subject_hash, now_fn())
    if refusal is None or refusal[0] != "subject_unbound":
        return refusal
    subject_hash = cmd.get("subject_hash")
    if not valid_subject_hash(subject_hash) \
            or refresh_subject_hash is None:
        return refusal
    try:
        refreshed = refresh_subject_hash()
    except Exception:
        refreshed = None
    if valid_subject_hash(refreshed):
        return _l2_refusal(cmd, action, refreshed, now_fn())
    # Refresh échoué après un appel réseau : re-juger à l'horloge
    # fraîche aussi (expiration pendant le refresh = command_expired
    # exact, pas subject_unbound périmé ; toujours fermé).
    return _l2_refusal(cmd, action, bound_subject_hash, now_fn())


def poll_once(device_id, token, execute, opener=None, *,
              bound_subject_hash=None, refresh_subject_hash=None,
              now_fn=time.time):
    """Un cycle: poll -> exécute au plus une commande -> poste résultat.

    Porte L2 (``_l2_gate``) après les gardes existantes et avant
    ``execute`` : chaque refus est posté en résultat typé
    (``subject_unbound`` / ``insufficient_scope`` / ``command_expired``
    / ``invalid_command``), rien n'est exécuté, pour que le serveur
    marque la commande ``failed`` au lieu d'un ``pending`` éternel.
    Paramètres keyword-only à défauts : les appelants existants restent
    compatibles, mais sans liaison (et sans refresh qui la crée)
    toutes les commandes sont refusées, lectures comprises.
    """
    if not _check_text(device_id, 128) or not _check_text(token, 4096):
        raise RelayError("invalid_argument")
    data = _post("/yourcut/device/poll", {"device_id": device_id,
                                          "capabilities": CAPABILITIES},
                 token=token, opener=opener)
    if data.get("revoked") is True or data.get("status") == "revoked":
        # Révocation signalée dans le corps (variante 200 du contrat) :
        # terminal, aucune commande — même présente — n'est exécutée.
        raise RelayError("device_revoked")
    warnings = sanitized_relay_warnings(data)
    cmd = data.get("command")
    if cmd is None:
        commands = data.get("commands")
        if commands is not None and not isinstance(commands, list):
            return {"status": "failed", "error": "invalid_command"}
        cmd = commands[0] if commands else None
        if cmd is None:
            # Idle non silencieux (agent-18 §3.2) : surfacer le motif
            # serveur allowlisté (sujet/file corrompus, pepper
            # absent) au lieu de le jeter — l'appelant distingue
            # « rien à faire » de « bloqué, réparation requise ».
            idle = {"status": "idle"}
            if warnings:
                idle["relay_warning"] = warnings[0]
                idle["relay_warnings"] = warnings
            return idle
    if not isinstance(cmd, dict):
        return {"status": "failed", "error": "invalid_command"}
    command_id = cmd.get("command_id") or cmd.get("id")
    if not _check_text(command_id, 128):
        # Sans id corrélable, exécuter (plan_apply !) puis ne pas
        # pouvoir poster le résultat exposerait à une réémission et
        # donc à une double exécution. On n'exécute rien.
        return {"status": "failed", "error": "invalid_command"}
    action = cmd.get("action")
    tool = cmd.get("tool")
    if not isinstance(action, str) or not action:
        action = tool.removeprefix("yourcut.") if isinstance(tool, str) else ""
    args = cmd.get("args") or {}
    # Garde allowlist (guard.py) : command_run/ui_*/shell et alias
    # refusés avant l'exécuteur, y compris via le champ tool quand
    # l'action paraît légitime (dispatch incohérent = refus).
    if is_raw_dispatch_name(action) or is_raw_dispatch_name(tool):
        result, ok = {"error": {"code": "raw_command_refused"}}, False
    elif isinstance(args, dict) and raw_argument_key(args) is not None:
        # Brut imbriqué refusé en priorité, même si l'action est par
        # ailleurs inconnue (ex. ancien plan_apply) : le code posté
        # nomme le vrai motif.
        result, ok = {"error": {"code": "raw_command_refused"}}, False
    elif tool is not None and tool != "yourcut." + action:
        # Cohérence tool↔action (cycle12) : un dispatch incohérent
        # (tool lecture / action écriture ou l'inverse, tool non-chaîne)
        # est malformé, jamais classé sur le champ le plus permissif.
        # L'exécuteur ne voit que ``action``, mais la classification
        # scope et l'audit serveur portent sur ``tool`` : les deux
        # doivent désigner le même outil.
        result, ok = {"error": {"code": "invalid_command",
                                "malformed": ["tool"]}}, False
    elif action not in CAPABILITIES:
        result, ok = {"error": {"code": "unsupported_action"}}, False
    elif not isinstance(args, dict):
        result, ok = {"error": {"code": "invalid_argument"}}, False
    elif (refusal := _l2_gate(cmd, action, bound_subject_hash,
                               refresh_subject_hash, now_fn)) is not None:
        code, details = refusal
        if warnings:
            # F3 : motif nommé allowlisté joint au refus posté (pepper
            # absent distingué d'un sujet étranger), jamais un motif
            # inventé — ``warnings`` sort de sanitized_relay_warnings.
            details = {**details, "relay_warning": warnings[0],
                       "relay_warnings": warnings}
        result, ok = {"error": {"code": code, **details}}, False
    else:
        try:
            result, ok = execute(action, args), True
        except Exception as exc:  # erreur typée, jamais de traceback/chemin
            result, ok = {"error": {"code": _safe_error_code(exc),
                                    **_safe_error_details(exc)}}, False
        else:
            # Un résultat non sérialisable/énorme empêcherait de poster
            # l'issue d'une action déjà exécutée : on poste une erreur
            # typée à la place plutôt que de planter sans résultat.
            try:
                if len(json.dumps(result).encode()) > _MAX_RESPONSE_BYTES:
                    raise ValueError("result_too_large")
            except (TypeError, ValueError, RecursionError):
                # RecursionError : résultat pathologiquement imbriqué.
                result, ok = {"error": {"code": "invalid_result"}}, False
    _post("/yourcut/device/result",
          {"device_id": device_id, "command_id": command_id,
           "ok": ok, "result": result}, token=token, opener=opener)
    outcome = {"status": "done" if ok else "failed", "action": action}
    if warnings:
        # F3 : l'opérateur local voit aussi le motif à file non vide
        # (retour poll_once -> poll_loop -> heartbeat), pas seulement
        # le résultat posté au serveur.
        outcome["relay_warning"] = warnings[0]
        outcome["relay_warnings"] = warnings
    return outcome

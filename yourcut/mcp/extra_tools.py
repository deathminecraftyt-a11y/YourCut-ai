"""Outils YourCut branchés le 2026-12-26 (audit MCP unique).

Contexte : Mahmoudi a demandé que chaque fonctionnalité YourCut soit
utilisable via le MCP unique Quantum. Les 17 candidats hors cœur
(collaboration, marketplace, plugins, système) étaient déclarés mais
absents du MCP, et plusieurs commandes CLI réelles (communauté locale,
stock libre, sources, dépôts d'assets, crédits/preuves) n'avaient aucun
outil. Ce module les branche pour de vrai, en local sur l'appareil :

- collaboration : magasin local par projet (membres, commentaires,
  liens de partage, verrous, revues) persisté dans la racine des
  bundles (``.yourcut-collab.json``, écriture atomique). Aucun backend
  cloud n'est inventé : un lien de partage est un identifiant + jeton
  local (hash seul stocké), sans URL publique tant qu'aucun serveur
  de partage n'existe — dit honnêtement dans le résultat.
- lectures système/marketplace/plugins/communauté/stock/sources :
  adaptateurs directs des services locaux existants.
- écritures : approbation renforcée (``approval_request_id`` +
  ``idempotency_key``), comme les autres écritures sensibles ; la
  validation métier complète a lieu AVANT le dépôt de la demande
  (``validate``), l'exécution après approbation humaine locale.

Chaque paramètre porte une description en français simple : c'est ce
que l'IA lit dans le MCP pour savoir quoi envoyer.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE

__all__ = ["EXTRA_TOOL_SPECS", "ExtraToolError", "call_extra",
           "validate_extra", "EXTRA_READ_TOOLS", "EXTRA_WRITE_TOOLS"]

_ID = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_LOCK = threading.Lock()
_ROLES = ("viewer", "commenter", "editor", "admin")
_ROLE_RANK = {r: i for i, r in enumerate(_ROLES)}
_PERMISSIONS = {"read": "viewer", "comment": "commenter",
                "edit": "editor", "admin": "admin"}


class ExtraToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _p(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


def _spec(name, description, scope, properties, required, *,
          read_only=False, destructive=False):
    return {
        "name": name, "description": description, "scope": scope,
        "annotations": {"readOnlyHint": read_only,
                        "destructiveHint": destructive,
                        "idempotentHint": True, "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": properties,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object", "additionalProperties": True},
    }


_PROJECT = _p(_ID, "Identifiant du projet YourCut (voir yourcut.project_list).")
_IDEM = _p({"type": "string", "minLength": 1, "maxLength": 256},
           "Clé unique de cette écriture : réutilise exactement la même "
           "en cas de réessai pour ne pas créer de doublon.")
_APPROVAL = _p({"type": "string", "minLength": 1, "maxLength": 128},
               "Identifiant de demande d'approbation reçu au premier "
               "appel ; réappelle avec les mêmes paramètres après "
               "approbation humaine dans YourCut.")
_REVISION = _p({"type": "integer", "minimum": 0},
               "Révision actuelle du projet (voir yourcut.project_get) ; "
               "si elle a changé, l'appel est refusé et il faut relire.")
_LIMIT = _p({"type": "integer", "minimum": 1, "maximum": 200,
             "default": 50}, "Nombre maximum de résultats renvoyés.")


def _write_props(extra: Mapping[str, Any]) -> dict:
    return {"project_id": _PROJECT, **extra,
            "expected_revision": _REVISION,
            "idempotency_key": _IDEM, "approval_request_id": _APPROVAL}


_WRITE_REQ = ["project_id", "expected_revision", "idempotency_key"]

EXTRA_TOOL_SPECS: list[dict[str, Any]] = [
    # --- collaboration (magasin local par projet) ---
    _spec("yourcut.collab_member_list",
          "Liste les membres collaborateurs du projet et leur rôle "
          "(viewer, commenter, editor, admin), magasin local de "
          "l'appareil.", SCOPE_READ,
          {"project_id": _PROJECT, "limit": _LIMIT},
          ["project_id"], read_only=True),
    _spec("yourcut.collab_member_update",
          "Ajoute ou modifie un membre collaborateur du projet, ou le "
          "retire (action=remove). Approbation renforcée sur "
          "l'appareil.", SCOPE_WRITE,
          _write_props({
              "member_id": _p(_ID, "Identifiant du membre (compte ou "
                                   "nom technique, sans espace)."),
              "action": _p({"type": "string",
                            "enum": ["upsert", "remove"]},
                           "upsert = ajouter ou changer le rôle ; "
                           "remove = retirer le membre."),
              "role": _p({"type": "string", "enum": list(_ROLES)},
                         "Rôle du membre : viewer lit, commenter "
                         "commente, editor modifie, admin gère."),
              "display_name": _p({"type": "string", "maxLength": 120},
                                 "Nom affiché du membre (optionnel)."),
          }), _WRITE_REQ + ["member_id", "action"]),
    _spec("yourcut.collab_permission_check",
          "Vérifie si un membre a le droit demandé sur le projet "
          "(read, comment, edit, admin) selon son rôle local.",
          SCOPE_READ,
          {"project_id": _PROJECT,
           "member_id": _p(_ID, "Identifiant du membre à vérifier."),
           "permission": _p({"type": "string",
                             "enum": list(_PERMISSIONS)},
                            "Droit demandé : read, comment, edit ou "
                            "admin.")},
          ["project_id", "member_id", "permission"], read_only=True),
    _spec("yourcut.comment_create",
          "Ajoute un commentaire de relecture au projet, éventuellement "
          "attaché à un clip ou un instant. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "author_id": _p(_ID, "Identifiant de l'auteur du "
                                   "commentaire."),
              "text": _p({"type": "string", "minLength": 1,
                          "maxLength": 4000},
                         "Texte du commentaire."),
              "target_type": _p({"type": "string",
                                 "enum": ["project", "clip",
                                          "timeline", "asset"]},
                                "À quoi le commentaire est attaché."),
              "target_id": _p(_ID, "Identifiant du clip/asset visé "
                                   "(optionnel)."),
              "at_ms": _p({"type": "integer", "minimum": 0,
                           "maximum": 86400000},
                          "Instant visé dans la timeline, en "
                          "millisecondes (optionnel)."),
          }), _WRITE_REQ + ["author_id", "text"]),
    _spec("yourcut.comment_list",
          "Liste les commentaires de relecture du projet, du plus "
          "récent au plus ancien.", SCOPE_READ,
          {"project_id": _PROJECT, "limit": _LIMIT,
           "resolved": _p({"type": "boolean"},
                          "true = seulement les résolus, false = "
                          "seulement les ouverts, absent = tous.")},
          ["project_id"], read_only=True),
    _spec("yourcut.comment_update",
          "Modifie un commentaire : nouveau texte et/ou marqué résolu "
          "ou rouvert. Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "comment_id": _p(_ID, "Identifiant du commentaire (voir "
                                    "yourcut.comment_list)."),
              "text": _p({"type": "string", "minLength": 1,
                          "maxLength": 4000},
                         "Nouveau texte (optionnel)."),
              "resolved": _p({"type": "boolean"},
                             "true = résolu, false = rouvert "
                             "(optionnel)."),
          }), _WRITE_REQ + ["comment_id"]),
    _spec("yourcut.share_link_create",
          "Crée un lien de partage local du projet (identifiant + "
          "jeton, hash seul stocké). Aucune URL publique : aucun "
          "serveur de partage n'existe encore, le résultat le dit. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "role": _p({"type": "string", "enum": list(_ROLES)},
                         "Rôle donné à qui possède le lien."),
              "label": _p({"type": "string", "maxLength": 120},
                          "Étiquette pour reconnaître ce lien "
                          "(optionnel)."),
              "expires_in_days": _p({"type": "integer", "minimum": 1,
                                     "maximum": 365},
                                    "Durée de validité en jours "
                                    "(défaut 30)."),
          }), _WRITE_REQ + ["role"]),
    _spec("yourcut.share_link_list",
          "Liste les liens de partage du projet (sans les jetons).",
          SCOPE_READ, {"project_id": _PROJECT, "limit": _LIMIT},
          ["project_id"], read_only=True),
    _spec("yourcut.share_link_revoke",
          "Révoque un lien de partage du projet : son jeton cesse "
          "aussitôt de valoir. Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "share_id": _p(_ID, "Identifiant du lien (voir "
                                  "yourcut.share_link_list)."),
          }), _WRITE_REQ + ["share_id"], destructive=True),
    _spec("yourcut.collab_lock_acquire",
          "Pose un verrou d'édition collaboratif sur le projet ou une "
          "partie (évite deux montages en même temps). Refusé si un "
          "autre détenteur a un verrou vivant. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "holder_id": _p(_ID, "Identifiant de celui qui prend le "
                                   "verrou."),
              "scope": _p({"type": "string", "maxLength": 64},
                          "Partie verrouillée : project, timeline, "
                          "audio… (défaut project)."),
              "ttl_s": _p({"type": "integer", "minimum": 30,
                           "maximum": 86400},
                          "Durée du verrou en secondes (défaut 3600)."),
          }), _WRITE_REQ + ["holder_id"]),
    _spec("yourcut.collab_lock_release",
          "Libère un verrou d'édition pris par holder_id. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "holder_id": _p(_ID, "Identifiant du détenteur du "
                                   "verrou."),
              "scope": _p({"type": "string", "maxLength": 64},
                          "Partie verrouillée (défaut project)."),
          }), _WRITE_REQ + ["holder_id"]),
    _spec("yourcut.collab_review_create",
          "Ouvre une demande de relecture du projet (titre + "
          "description) que d'autres membres décideront. Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({
              "author_id": _p(_ID, "Identifiant du demandeur."),
              "title": _p({"type": "string", "minLength": 1,
                           "maxLength": 200},
                          "Titre court de la demande de relecture."),
              "description": _p({"type": "string", "maxLength": 4000},
                                "Ce qu'il faut relire, en détail "
                                "(optionnel)."),
          }), _WRITE_REQ + ["author_id", "title"]),
    _spec("yourcut.collab_review_decide",
          "Décide une demande de relecture : approuver, demander des "
          "changements ou rejeter. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "review_id": _p(_ID, "Identifiant de la demande (créée "
                                   "par yourcut.collab_review_create)."),
              "decider_id": _p(_ID, "Identifiant de celui qui décide."),
              "decision": _p({"type": "string",
                              "enum": ["approve", "request_changes",
                                       "reject"]},
                             "Décision : approve, request_changes ou "
                             "reject."),
              "note": _p({"type": "string", "maxLength": 2000},
                         "Motif de la décision (optionnel)."),
          }), _WRITE_REQ + ["review_id", "decider_id", "decision"]),
    # --- marketplace / plugins / système / comptes ---
    _spec("yourcut.marketplace_item_list",
          "Liste les ajouts communautaires publiés dans le catalogue "
          "local (marketplace YourCut), filtrables par type et "
          "recherche.", SCOPE_READ,
          {"type": _p({"type": "string", "maxLength": 64},
                      "Type d'ajout à filtrer (optionnel)."),
           "query": _p({"type": "string", "maxLength": 200},
                       "Mot recherché dans le titre et la description "
                       "(optionnel)."),
           "limit": _LIMIT}, [], read_only=True),
    _spec("yourcut.plugin_list",
          "Liste les plugins YourCut connus de l'appareil : paquets "
          "déclarés et ajouts communautaires installés.", SCOPE_READ,
          {"limit": _LIMIT}, [], read_only=True),
    _spec("yourcut.system_capability_list",
          "Capacités réelles de l'appareil YourCut : outils branchés, "
          "moteurs présents (ffmpeg/ffprobe), version. Rien n'est "
          "promis qui ne soit mesuré.", SCOPE_READ, {}, [],
          read_only=True),
    _spec("yourcut.integration_account_list",
          "État honnête des comptes/intégrations connus de l'appareil "
          "(compte Quantum, connexion disponible ou non). Aucun "
          "secret, aucun e-mail.", SCOPE_READ, {}, [], read_only=True),
    # --- commandes CLI réelles sans outil jusqu'ici ---
    _spec("yourcut.community_item_list",
          "Liste les ajouts communautaires locaux publiés, avec leur "
          "état d'installation (commande CLI community list).",
          SCOPE_READ,
          {"type": _p({"type": "string", "maxLength": 64},
                      "Type d'ajout à filtrer (optionnel)."),
           "query": _p({"type": "string", "maxLength": 200},
                       "Mot recherché (optionnel)."),
           "limit": _LIMIT}, [], read_only=True),
    _spec("yourcut.community_item_get",
          "Détail d'un ajout communautaire local par son identifiant "
          "(commande CLI community show).", SCOPE_READ,
          {"item_id": _p(_ID, "Identifiant de l'ajout communautaire."),
           "version": _p({"type": "string", "maxLength": 32},
                         "Version précise (optionnel, défaut la plus "
                         "récente).")},
          ["item_id"], read_only=True),
    _spec("yourcut.asset_deposit_list",
          "Liste les fichiers déposés par l'utilisateur pour le projet "
          "(registre confiné), prêts pour yourcut.asset_import : "
          "asset_id, kind et sha256 exacts.", SCOPE_READ,
          {"project_id": _PROJECT}, ["project_id"], read_only=True),
    _spec("yourcut.asset_credit_get",
          "Bloc de crédits/attributions à publier pour le projet, "
          "généré depuis les preuves de licence des assets.",
          SCOPE_READ, {"project_id": _PROJECT}, ["project_id"],
          read_only=True),
    _spec("yourcut.asset_proof_get",
          "Dossier de preuve licence / Content ID du projet (ou d'un "
          "asset), en JSON et markdown.", SCOPE_READ,
          {"project_id": _PROJECT,
           "asset_id": _p(_ID, "Asset précis (optionnel, défaut tout "
                              "le projet).")},
          ["project_id"], read_only=True),
    _spec("yourcut.stock_search",
          "Cherche des médias libres de droits sans clé (Openverse, "
          "Wikimedia Commons) : vidéo, audio ou image, licence "
          "classée. Pixabay reste en pause.", SCOPE_READ,
          {"query": _p({"type": "string", "minLength": 1,
                        "maxLength": 200},
                       "Mots recherchés, ex. « ocean sunset »."),
           "kind": _p({"type": "string",
                       "enum": ["video", "audio", "image"]},
                      "Type de média cherché."),
           "limit": _p({"type": "integer", "minimum": 1, "maximum": 50,
                        "default": 10},
                       "Nombre de résultats par source."),
           "allow_ccby": _p({"type": "boolean"},
                            "Accepter les licences CC BY (crédit "
                            "obligatoire). Défaut false."),
           "allow_sa": _p({"type": "boolean"},
                          "Accepter les licences CC BY-SA (partage à "
                          "l'identique). Défaut false.")},
          ["query", "kind"], read_only=True),
    _spec("yourcut.stock_import_create",
          "Importe un média libre trouvé par yourcut.stock_search : "
          "licence revérifiée à la source, téléchargement borné, "
          "dépôt dans le registre confiné avec preuve. Ensuite "
          "yourcut.asset_import l'enregistre dans le projet. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "source": _p({"type": "string",
                            "enum": ["openverse", "wikimedia"]},
                           "Source du résultat de recherche."),
              "source_id": _p({"type": "string", "minLength": 1,
                               "maxLength": 512},
                              "Identifiant du média chez la source "
                              "(donné par yourcut.stock_search)."),
              "kind": _p({"type": "string",
                          "enum": ["video", "audio", "image"]},
                         "Type de média importé."),
              "allow_ccby": _p({"type": "boolean"},
                               "Accepter CC BY (crédit obligatoire)."),
              "allow_sa": _p({"type": "boolean"},
                             "Accepter CC BY-SA."),
          }), _WRITE_REQ + ["source", "source_id", "kind"]),
    _spec("yourcut.source_catalog_list",
          "Catalogue typé des sources libres de droits (clips, "
          "musique, SFX) : statut réel de chacune, licence, accès. "
          "Lecture seule.", SCOPE_READ,
          {"kind": _p({"type": "string", "maxLength": 32},
                      "Filtrer par type de média (optionnel)."),
           "status": _p({"type": "string", "maxLength": 32},
                        "Filtrer par statut, ex. active (optionnel)."),
           "usable_only": _p({"type": "boolean"},
                             "true = seulement les sources utilisables "
                             "tout de suite.")},
          [], read_only=True),
]

EXTRA_READ_TOOLS = tuple(s["name"] for s in EXTRA_TOOL_SPECS
                         if s["scope"] == SCOPE_READ)
EXTRA_WRITE_TOOLS = tuple(s["name"] for s in EXTRA_TOOL_SPECS
                          if s["scope"] == SCOPE_WRITE)
_BY_NAME = {s["name"]: s for s in EXTRA_TOOL_SPECS}
_COLLAB_TOOLS = frozenset(
    s["name"] for s in EXTRA_TOOL_SPECS
    if s["name"].split(".")[1].startswith(("collab_", "comment_",
                                          "share_link_")))


# ---------------------------------------------------------------------------
# Magasin collaboration local
# ---------------------------------------------------------------------------

def _store_path(root: Path) -> Path:
    return Path(root) / ".yourcut-collab.json"


def _load_store(root: Path) -> dict:
    path = _store_path(root)
    if not path.is_file():
        return {"projects": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ExtraToolError(
            "collab_store_corrupt",
            "Magasin collaboration illisible sur l'appareil ; rien "
            "n'a été modifié.") from None
    if not isinstance(data, dict) or not isinstance(
            data.get("projects"), dict):
        raise ExtraToolError("collab_store_corrupt",
                             "Magasin collaboration invalide.")
    return data


def _save_store(root: Path, data: dict) -> None:
    path = _store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def _project_entry(store: dict, project_id: str) -> dict:
    return store["projects"].setdefault(project_id, {
        "members": {}, "comments": [], "share_links": [],
        "locks": {}, "reviews": []})


def _require_project(root: Path, project_id: str) -> None:
    """Le projet doit exister comme bundle local (pas d'orphelin)."""
    root = Path(root)
    candidates = [root] if (root / "yourcut.json").is_file() else [
        c for c in sorted(root.iterdir())
        if c.is_dir() and (c / "yourcut.json").is_file()
    ] if root.is_dir() else []
    for bundle in candidates:
        try:
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("project_id") == project_id or \
                bundle.name == project_id:
            return
    raise ExtraToolError(
        "project_not_found",
        f"Projet introuvable sur l'appareil : {project_id}. "
        "Voir yourcut.project_list.")


def _now() -> int:
    return int(time.time())


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


# ---------------------------------------------------------------------------
# Validation métier (avant toute demande d'approbation)
# ---------------------------------------------------------------------------

def validate_extra(root: Path, name: str, args: Mapping[str, Any]) -> dict:
    """Valide complètement ; retourne les paramètres figés à exécuter."""
    spec = _BY_NAME.get(name)
    if spec is None:
        raise ExtraToolError("unknown_tool", f"Outil inconnu : {name}")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        raise ExtraToolError(
            "invalid_argument",
            f"Paramètre(s) non autorisé(s) pour {name} : "
            + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            raise ExtraToolError(
                "invalid_argument",
                f"Paramètre requis manquant pour {name} : {req}")
    clean = {k: v for k, v in args.items()
             if k != "approval_request_id"}
    if name in _COLLAB_TOOLS or name in (
            "yourcut.asset_deposit_list", "yourcut.asset_credit_get",
            "yourcut.asset_proof_get", "yourcut.stock_import_create"):
        _require_project(Path(root), str(args["project_id"]))
    if name == "yourcut.collab_member_update":
        if args["action"] == "upsert" and not args.get("role"):
            raise ExtraToolError(
                "invalid_argument",
                "role requis pour action=upsert (viewer, commenter, "
                "editor ou admin).")
    if name == "yourcut.comment_update" and \
            args.get("text") is None and args.get("resolved") is None:
        raise ExtraToolError(
            "invalid_argument",
            "Rien à modifier : donne text et/ou resolved.")
    return clean


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def call_extra(root: Path, name: str, args: Mapping[str, Any]) -> dict:
    root = Path(root)
    handler = _HANDLERS.get(name)
    if handler is None:
        raise ExtraToolError("unknown_tool", f"Outil inconnu : {name}")
    return handler(root, dict(args))


def _collab(root: Path, args: dict, fn) -> dict:
    with _LOCK:
        store = _load_store(root)
        entry = _project_entry(store, args["project_id"])
        result, mutated = fn(entry)
        if mutated:
            _save_store(root, store)
        return result


def _member_list(root, args):
    def fn(entry):
        members = [{"member_id": mid, **m}
                   for mid, m in sorted(entry["members"].items())]
        limit = int(args.get("limit") or 50)
        return {"project_id": args["project_id"],
                "members": members[:limit], "total": len(members)}, False
    return _collab(root, args, fn)


def _member_update(root, args):
    def fn(entry):
        mid = args["member_id"]
        if args["action"] == "remove":
            existed = entry["members"].pop(mid, None) is not None
            return {"project_id": args["project_id"], "member_id": mid,
                    "removed": existed}, existed
        member = {"role": args["role"],
                  "display_name": args.get("display_name"),
                  "updated_at": _now()}
        entry["members"][mid] = member
        return {"project_id": args["project_id"], "member_id": mid,
                **member}, True
    return _collab(root, args, fn)


def _permission_check(root, args):
    def fn(entry):
        member = entry["members"].get(args["member_id"])
        role = member["role"] if member else None
        needed = _PERMISSIONS[args["permission"]]
        allowed = role is not None and \
            _ROLE_RANK[role] >= _ROLE_RANK[needed]
        return {"project_id": args["project_id"],
                "member_id": args["member_id"], "role": role,
                "permission": args["permission"],
                "allowed": allowed}, False
    return _collab(root, args, fn)


def _comment_create(root, args):
    def fn(entry):
        comment = {
            "comment_id": _new_id("comment"),
            "author_id": args["author_id"], "text": args["text"],
            "target_type": args.get("target_type") or "project",
            "target_id": args.get("target_id"),
            "at_ms": args.get("at_ms"), "resolved": False,
            "created_at": _now(), "updated_at": _now()}
        entry["comments"].append(comment)
        return {"project_id": args["project_id"], **comment}, True
    return _collab(root, args, fn)


def _comment_list(root, args):
    def fn(entry):
        items = list(reversed(entry["comments"]))
        if args.get("resolved") is not None:
            items = [c for c in items
                     if c["resolved"] is bool(args["resolved"])]
        limit = int(args.get("limit") or 50)
        return {"project_id": args["project_id"],
                "comments": items[:limit], "total": len(items)}, False
    return _collab(root, args, fn)


def _comment_update(root, args):
    def fn(entry):
        for comment in entry["comments"]:
            if comment["comment_id"] == args["comment_id"]:
                if args.get("text") is not None:
                    comment["text"] = args["text"]
                if args.get("resolved") is not None:
                    comment["resolved"] = bool(args["resolved"])
                comment["updated_at"] = _now()
                return {"project_id": args["project_id"],
                        **comment}, True
        raise ExtraToolError(
            "comment_not_found",
            f"Commentaire introuvable : {args['comment_id']}")
    return _collab(root, args, fn)


def _share_create(root, args):
    token = secrets.token_urlsafe(24)

    def fn(entry):
        share = {
            "share_id": _new_id("share"), "role": args["role"],
            "label": args.get("label"),
            "token_sha256": hashlib.sha256(
                token.encode()).hexdigest(),
            "created_at": _now(),
            "expires_at": _now() + int(
                args.get("expires_in_days") or 30) * 86400,
            "revoked": False}
        entry["share_links"].append(share)
        return {"project_id": args["project_id"],
                "share_id": share["share_id"], "role": share["role"],
                "label": share["label"],
                "expires_at": share["expires_at"],
                "token": token, "public_url": None,
                "note_fr": "Lien local seulement : aucun serveur de "
                           "partage public n'existe encore, donc pas "
                           "d'URL. Le jeton n'est montré qu'ici, seul "
                           "son hash est stocké."}, True
    return _collab(root, args, fn)


def _share_list(root, args):
    def fn(entry):
        items = [{k: v for k, v in s.items() if k != "token_sha256"}
                 for s in reversed(entry["share_links"])]
        limit = int(args.get("limit") or 50)
        return {"project_id": args["project_id"],
                "share_links": items[:limit],
                "total": len(items)}, False
    return _collab(root, args, fn)


def _share_revoke(root, args):
    def fn(entry):
        for share in entry["share_links"]:
            if share["share_id"] == args["share_id"]:
                share["revoked"] = True
                return {"project_id": args["project_id"],
                        "share_id": share["share_id"],
                        "revoked": True}, True
        raise ExtraToolError(
            "share_link_not_found",
            f"Lien de partage introuvable : {args['share_id']}")
    return _collab(root, args, fn)


def _lock_acquire(root, args):
    scope = args.get("scope") or "project"

    def fn(entry):
        current = entry["locks"].get(scope)
        if current and current["expires_at"] > _now() and \
                current["holder_id"] != args["holder_id"]:
            raise ExtraToolError(
                "lock_held",
                f"Verrou « {scope} » déjà tenu par "
                f"{current['holder_id']} jusqu'à "
                f"{current['expires_at']} (epoch).")
        lock = {"holder_id": args["holder_id"], "scope": scope,
                "acquired_at": _now(),
                "expires_at": _now() + int(args.get("ttl_s") or 3600)}
        entry["locks"][scope] = lock
        return {"project_id": args["project_id"], **lock}, True
    return _collab(root, args, fn)


def _lock_release(root, args):
    scope = args.get("scope") or "project"

    def fn(entry):
        current = entry["locks"].get(scope)
        if not current:
            return {"project_id": args["project_id"], "scope": scope,
                    "released": False,
                    "note_fr": "Aucun verrou sur cette partie."}, False
        if current["holder_id"] != args["holder_id"]:
            raise ExtraToolError(
                "lock_held",
                f"Verrou « {scope} » tenu par "
                f"{current['holder_id']}, pas par "
                f"{args['holder_id']} : libération refusée.")
        del entry["locks"][scope]
        return {"project_id": args["project_id"], "scope": scope,
                "released": True}, True
    return _collab(root, args, fn)


def _review_create(root, args):
    def fn(entry):
        review = {"review_id": _new_id("review"),
                  "author_id": args["author_id"],
                  "title": args["title"],
                  "description": args.get("description"),
                  "status": "pending", "decision": None,
                  "decider_id": None, "note": None,
                  "created_at": _now(), "decided_at": None}
        entry["reviews"].append(review)
        return {"project_id": args["project_id"], **review}, True
    return _collab(root, args, fn)


def _review_decide(root, args):
    def fn(entry):
        for review in entry["reviews"]:
            if review["review_id"] == args["review_id"]:
                if review["status"] != "pending":
                    raise ExtraToolError(
                        "review_already_decided",
                        f"Relecture déjà décidée : "
                        f"{review['decision']} par "
                        f"{review['decider_id']}.")
                review.update(status="decided",
                              decision=args["decision"],
                              decider_id=args["decider_id"],
                              note=args.get("note"),
                              decided_at=_now())
                return {"project_id": args["project_id"],
                        **review}, True
        raise ExtraToolError(
            "review_not_found",
            f"Demande de relecture introuvable : {args['review_id']}")
    return _collab(root, args, fn)


def _catalogue(root: Path):
    from yourcut.community import Catalogue
    return Catalogue(root)


def _marketplace_list(root, args):
    items = _catalogue(root).parcourir(type_=args.get("type"),
                                       recherche=args.get("query"))
    limit = int(args.get("limit") or 50)
    return {"items": items[:limit], "total": len(items),
            "note_fr": "Catalogue local de l'appareil ; la "
                       "publication publique passe par le compte "
                       "Quantum."}


def _community_list(root, args):
    cat = _catalogue(root)
    items = cat.parcourir(type_=args.get("type"),
                          recherche=args.get("query"))
    installed = set(cat.installes())
    for item in items:
        item["installed"] = item.get("id") in installed
    limit = int(args.get("limit") or 50)
    return {"items": items[:limit], "total": len(items)}


def _community_get(root, args):
    from yourcut.community import Refus
    try:
        item = _catalogue(root).obtenir(args["item_id"],
                                        version=args.get("version"))
    except Refus as exc:
        raise ExtraToolError(getattr(exc, "code", "introuvable"),
                             str(exc)) from None
    return {"item": item}


def _plugin_list(root, args):
    packages = []
    index = Path(__file__).resolve().parents[2] / "plugins" / "index.json"
    if index.is_file():
        try:
            packages = json.loads(index.read_text(
                encoding="utf-8")).get("packages") or []
        except (OSError, ValueError):
            packages = []
    installed_map = _catalogue(root).installes()
    installed = [{"id": k, **v} for k, v in sorted(installed_map.items())]
    limit = int(args.get("limit") or 50)
    return {"packages": packages[:limit],
            "community_installed": installed[:limit],
            "total": len(packages) + len(installed)}


def _system_capabilities(root, args):
    from yourcut.mcp.scopes import TOOL_SCOPES
    return {
        "service": "yourcut",
        "tools_wired": len(TOOL_SCOPES),
        "tools": sorted(TOOL_SCOPES),
        "python": sys.version.split()[0],
        "engines": {
            "ffmpeg": shutil.which("ffmpeg") is not None,
            "ffprobe": shutil.which("ffprobe") is not None,
        },
        "note_fr": "Capacités mesurées sur cet appareil ; un moteur "
                   "absent est dit absent, jamais promis.",
    }


def _integration_accounts(root, args):
    from yourcut.connexion.accueil import (ENV_OAUTH_CLIENT_ID,
                                           AccueilNatif)
    vue = AccueilNatif.premier_lancement().vue_accueil()
    configured = bool(os.environ.get(ENV_OAUTH_CLIENT_ID, "").strip())
    return {"accounts": [{
        "service": "quantum", "oauth_configured": configured,
        "connection_available": configured,
        "local_without_account": True,
        "note_fr": ("Connexion au compte Quantum disponible."
                    if configured else
                    "Client OAuth pas encore pré-enregistré : "
                    "continuer sans compte en local fonctionne."),
    }], "welcome": {k: v for k, v in vue.items()
                    if k not in ("email", "prefill_email")}}


def _deposit_list(root, args):
    from yourcut.mcp.asset_import import AssetImportError, list_deposited
    try:
        assets = list_deposited(root, args["project_id"])
    except AssetImportError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None
    return {"project_id": args["project_id"], "assets": assets,
            "total": len(assets)}


def _credit_get(root, args):
    from yourcut.mcp.asset_import import AssetImportError, project_credits
    try:
        return project_credits(root, args["project_id"])
    except AssetImportError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None


def _proof_get(root, args):
    from yourcut.mcp.asset_import import AssetImportError, project_proof
    try:
        return project_proof(root, args["project_id"],
                             asset_id=args.get("asset_id"))
    except AssetImportError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None


def _stock_search(root, args):
    from yourcut.stock.clients import StockError
    from yourcut.stock.service import search_stock
    try:
        return search_stock(args["query"], args["kind"],
                            n=int(args.get("limit") or 10),
                            allow_ccby=bool(args.get("allow_ccby")),
                            allow_sa=bool(args.get("allow_sa")))
    except StockError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None


def _stock_import(root, args):
    from yourcut.stock.clients import StockError
    from yourcut.stock.service import import_stock
    try:
        return import_stock(root, args["project_id"],
                            source=args["source"],
                            source_id=args["source_id"],
                            kind=args["kind"],
                            allow_ccby=bool(args.get("allow_ccby")),
                            allow_sa=bool(args.get("allow_sa")))
    except StockError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None


def _source_catalog(root, args):
    from yourcut.stock_sources.catalogue import list_sources
    try:
        return list_sources(kind=args.get("kind"),
                            status=args.get("status"),
                            usable_only=bool(args.get("usable_only")))
    except ValueError as exc:
        raise ExtraToolError("invalid_argument", str(exc)) from None


_HANDLERS = {
    "yourcut.collab_member_list": _member_list,
    "yourcut.collab_member_update": _member_update,
    "yourcut.collab_permission_check": _permission_check,
    "yourcut.comment_create": _comment_create,
    "yourcut.comment_list": _comment_list,
    "yourcut.comment_update": _comment_update,
    "yourcut.share_link_create": _share_create,
    "yourcut.share_link_list": _share_list,
    "yourcut.share_link_revoke": _share_revoke,
    "yourcut.collab_lock_acquire": _lock_acquire,
    "yourcut.collab_lock_release": _lock_release,
    "yourcut.collab_review_create": _review_create,
    "yourcut.collab_review_decide": _review_decide,
    "yourcut.marketplace_item_list": _marketplace_list,
    "yourcut.plugin_list": _plugin_list,
    "yourcut.system_capability_list": _system_capabilities,
    "yourcut.integration_account_list": _integration_accounts,
    "yourcut.community_item_list": _community_list,
    "yourcut.community_item_get": _community_get,
    "yourcut.asset_deposit_list": _deposit_list,
    "yourcut.asset_credit_get": _credit_get,
    "yourcut.asset_proof_get": _proof_get,
    "yourcut.stock_search": _stock_search,
    "yourcut.stock_import_create": _stock_import,
    "yourcut.source_catalog_list": _source_catalog,
}

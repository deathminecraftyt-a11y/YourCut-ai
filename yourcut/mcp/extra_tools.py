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
import platform
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE

__all__ = ["EXTRA_TOOL_SPECS", "ExtraToolError", "call_extra",
           "validate_extra", "EXTRA_READ_TOOLS", "EXTRA_WRITE_TOOLS",
           "project_lock_state"]

_ID = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_LOCK = threading.Lock()
_ROLES = ("viewer", "commenter", "editor", "admin")
_ROLE_RANK = {r: i for i, r in enumerate(_ROLES)}
_PERMISSIONS = {"read": "viewer", "comment": "commenter",
                "edit": "editor", "admin": "admin"}
# Lot21 automatisation (IDs 1002,1014,1016-1018,1020,1025) :
# actions typées en liste blanche, jamais de commande libre.
_AUTO_ACTIONS = ("yourcut.asset_probe", "yourcut.media_organize",
                 "yourcut.project_snapshot", "yourcut.render_create",
                 "yourcut.asset_import",
                 # 1015 (wave2-z13) : automatisation de la
                 # publication LOCALE (paquet publish_create,
                 # approbation requise, published=false).
                 "yourcut.publish_create")
_AUTO_EVENTS = ("asset_imported", "export_done", "schedule",
                "project_opened", "transcription_done")
_AUTO_TOOLS = frozenset({
    "yourcut.shortcuts_validate", "yourcut.automation_organize_plan",
    "yourcut.automation_backup_policy",
    "yourcut.automation_recurring_create",
    "yourcut.automation_trigger_create",
    "yourcut.automation_workflow_validate",
    "yourcut.automation_log_list"})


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
          "(viewer, commenter, editor, admin), plus les espaces de "
          "travail communs (958) et leurs membres ; workspace_id "
          "filtre sur un espace. Magasin local de l'appareil.",
          SCOPE_READ,
          {"project_id": _PROJECT, "limit": _LIMIT,
           "workspace_id": _p(_ID, "Espace de travail commun à "
                                   "filtrer (optionnel)."),
           "include_permissions": _p(
               {"type": "boolean"},
               "true = matrice des permissions par projet (969) : "
               "droits read/comment/edit/admin de chaque membre "
               "selon son rôle, plus metier_permissions "
               "937/938/939 (optionnel)."),
           "include_invitations": _p(
               {"type": "boolean"},
               "true = invitations collaborateurs (932) sans "
               "jeton ni hash, statut pending/accepted/declined/"
               "expired (optionnel).")},
          ["project_id"], read_only=True),
    _spec("yourcut.collab_member_update",
          "Ajoute ou modifie un membre collaborateur du projet, le "
          "retire (action=remove), ou gère les invitations (932 : "
          "invite crée une invitation locale jeton hash seul "
          "usage unique, sent=false aucun envoi ; invite_accept/"
          "invite_decline avec invite_token). metier "
          "monteur/coloriste/ingenieur_son (937/938/939). "
          "Approbation renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({
              "member_id": _p(_ID, "Identifiant du membre (compte ou "
                                   "nom technique, sans espace)."),
              "action": _p({"type": "string",
                            "enum": ["upsert", "remove", "invite",
                                     "invite_accept",
                                     "invite_decline"]},
                           "upsert = ajouter ou changer le rôle ; "
                           "remove = retirer ; invite/invite_accept/"
                           "invite_decline = invitations (932)."),
              "role": _p({"type": "string", "enum": list(_ROLES)},
                         "Rôle du membre : viewer lit, commenter "
                         "commente, editor modifie, admin gère "
                         "(admin non invitable, 932)."),
              "metier": _p({"type": "string",
                            "enum": ["monteur", "coloriste",
                                     "ingenieur_son", "editeur",
                                     "lecteur",
                                     "administrateur"]},
                           "Métier collaborateur (937 monteur, "
                           "938 coloriste, 939 ingénieur du son ; "
                           "optionnel)."),
              "email": _p({"type": "string", "maxLength": 254},
                          "Email de l'invité (action=invite, "
                          "932 ; aucun envoi, sent=false)."),
              "invite_token": _p({"type": "string",
                                  "minLength": 1,
                                  "maxLength": 256},
                                 "Jeton d'invitation à usage "
                                 "unique (invite_accept/decline, "
                                 "932 ; hash seul stocké)."),
              "expires_in_days": _p({"type": "integer",
                                     "minimum": 1,
                                     "maximum": 30},
                                    "Validité de l'invitation "
                                    "en jours (défaut 7, 932)."),
              "display_name": _p({"type": "string", "maxLength": 120},
                                 "Nom affiché du membre (optionnel)."),
              "workspace_id": _p(_ID, "Espace de travail commun "
                                      "(958) : upsert y ajoute le "
                                      "membre (espace créé s'il "
                                      "n'existe pas), remove l'en "
                                      "retire sans le supprimer du "
                                      "projet (optionnel)."),
              "workspace_name": _p({"type": "string",
                                    "maxLength": 120},
                                   "Nom de l'espace commun à sa "
                                   "création (optionnel)."),
          }), _WRITE_REQ + ["member_id", "action"]),
    _spec("yourcut.collab_permission_check",
          "Accès sécurisé (968) : vérifie si un membre a le droit "
          "demandé (read, comment, edit, admin) selon son rôle "
          "local, son appartenance à un espace commun "
          "(workspace_id) et/ou un jeton de lien de partage "
          "(share_token, comparé par hash, expiration et "
          "révocation vérifiées).", SCOPE_READ,
          {"project_id": _PROJECT,
           "member_id": _p(_ID, "Identifiant du membre à vérifier."),
           "permission": _p({"type": "string",
                             "enum": list(_PERMISSIONS)},
                            "Droit demandé : read, comment, edit ou "
                            "admin."),
           "workspace_id": _p(_ID, "Espace commun dont vérifier "
                                   "l'appartenance (optionnel)."),
           "share_token": _p({"type": "string", "minLength": 1,
                              "maxLength": 256},
                             "Jeton d'un lien de partage à "
                             "vérifier (optionnel, jamais stocké "
                             "en clair)."),
           "metier_permission": _p(
               {"type": "string",
                "enum": ["project.read", "project.write",
                         "timeline.edit", "media.import",
                         "color.edit", "audio.edit",
                         "comment.create", "comment.resolve",
                         "export.create", "members.manage"]},
               "Droit métier à vérifier (937 monteur="
               "timeline.edit, 938 coloriste=color.edit, 939 "
               "ingénieur du son=audio.edit ; fail-closed, "
               "optionnel).")},
          ["project_id", "member_id", "permission"], read_only=True),
    _spec("yourcut.comment_create",
          "Ajoute un commentaire de relecture au projet, ou une note "
          "de production (kind=production_note, id 37 : catégorie + "
          "priorité, persistée, relisible via comment_list "
          "kind=production_note), éventuellement attaché à un clip "
          "ou un instant. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "author_id": _p(_ID, "Identifiant de l'auteur du "
                                   "commentaire."),
              "text": _p({"type": "string", "minLength": 1,
                          "maxLength": 4000},
                         "Texte du commentaire ou de la note."),
              "kind": _p({"type": "string",
                          "enum": ["comment", "production_note",
                                   "idea", "script", "storyboard",
                                   "character", "location",
                                   "resource", "task", "checklist",
                                   "cost", "ai_credit"]},
                         "comment = relecture (défaut) ; "
                         "production_note = note ; lot 39 : idea "
                         "idées, script, storyboard, character "
                         "personnages, location lieux, resource "
                         "ressources, task tâches, checklist, "
                         "cost coûts, ai_credit crédits IA "
                         "(fields typés selon kind)."),
              "fields": _p({"type": "object"},
                           "Champs typés production selon kind, "
                           "ex. task {assignee,due}, checklist "
                           "{items:[{label,done}]}, storyboard "
                           "{shots:[{description,duration_s}]}, "
                           "cost {amount,currency}, ai_credit "
                           "{provider,credits}."),
              "status": _p({"type": "string",
                            "enum": ["a_faire", "en_cours",
                                     "fait", "bloque", "annule"]},
                           "Statut tâche/checklist."),
              "category": _p({"type": "string", "maxLength": 64},
                             "Catégorie de la note de production, "
                             "ex. tournage, son, livraison "
                             "(optionnel)."),
              "priority": _p({"type": "string",
                              "enum": ["basse", "normale", "haute"]},
                             "Priorité de la note de production "
                             "(défaut normale)."),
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
              "discussion_title": _p({"type": "string",
                                      "minLength": 1,
                                      "maxLength": 200},
                                     "Ouvre une discussion "
                                     "interne (960) avec ce titre ; "
                                     "le commentaire en est le "
                                     "premier message (optionnel)."),
              "thread_id": _p(_ID, "Discussion existante où "
                                   "poster (960, optionnel)."),
              "workspace_id": _p(_ID, "Espace commun de la "
                                      "discussion (optionnel)."),
              "annotation": _p({"type": "object"},
                               "Annotation sur l'image (944) : "
                               "{x,y,w,h} normalisés 0..1, "
                               "rectangle entièrement dans "
                               "l'image, target_type clip/asset "
                               "requis (optionnel)."),
          }), _WRITE_REQ + ["author_id", "text"]),
    _spec("yourcut.comment_list",
          "Tableau collaboratif du projet. view=comments (défaut) : "
          "commentaires. view=discussions (960), tasks (961, "
          "member_id filtre l'assigné, status filtre l'état), "
          "deadlines (964, délais triés + retards), progress "
          "(963, avancement global et par assigné), notifications "
          "(959, member_id requis, unread_only), validations "
          "(966, historique append-only), reviews (965), "
          "workspaces (958), contributions (947 historique), "
          "authors (948 identification), versions (955), "
          "shares (956/957), conflicts (954). kind filtre aussi les notes de "
          "production (lot 39).", SCOPE_READ,
          {"project_id": _PROJECT, "limit": _LIMIT,
           "resolved": _p({"type": "boolean"},
                          "true = seulement les résolus, false = "
                          "seulement les ouverts, absent = tous."),
           "view": _p({"type": "string",
                       "enum": ["comments", "discussions", "tasks",
                                "deadlines", "progress",
                                "notifications", "validations",
                                "reviews", "workspaces",
                                "contributions", "authors",
                                "versions", "shares",
                                "conflicts", "annotations"]},
                      "Vue du tableau collaboratif (défaut "
                      "comments)."),
           "member_id": _p(_ID, "Membre concerné : assigné pour "
                                "tasks, destinataire pour "
                                "notifications (optionnel sauf "
                                "notifications)."),
           "workspace_id": _p(_ID, "Filtrer sur un espace commun "
                                   "(optionnel)."),
           "status": _p({"type": "string",
                         "enum": ["todo", "in_progress", "blocked",
                                  "done", "pending", "decided"]},
                        "Filtrer tâches/revues par état "
                        "(optionnel)."),
           "unread_only": _p({"type": "boolean"},
                             "Notifications non lues seulement "
                             "(optionnel)."),
           "kind": _p({"type": "string",
                       "enum": ["comment", "production_note",
                                "idea", "script", "storyboard",
                                "character", "location",
                                "resource", "task", "checklist",
                                "cost", "ai_credit"]},
                      "Filtrer par kind (absent = relecture + "
                      "notes ; kinds lot 39 = board production "
                      "avec totaux coûts/crédits/tâches).")},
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
              "notification_id": _p(_ID, "Notification à marquer "
                                         "lue/non lue (959) au lieu "
                                         "d'un commentaire "
                                         "(optionnel)."),
              "read": _p({"type": "boolean"},
                         "État lu de la notification (défaut "
                         "true)."),
              "fields": _p({"type": "object"},
                           "Champs production fusionnés "
                           "(lot 39)."),
              "status": _p({"type": "string",
                            "enum": ["a_faire", "en_cours",
                                     "fait", "bloque", "annule"]},
                           "Statut tâche/checklist (lot 39)."),
          }), _WRITE_REQ),
    _spec("yourcut.share_link_create",
          "Partage de projet local (931) : lien identifiant + "
          "jeton (hash seul stocké), include_bundle_manifest=true "
          "ajoute le manifeste mesuré du bundle (fichiers, bytes, "
          "sha256, quarantaine à l'import). Aucune URL publique, "
          "sent=false : aucun serveur de partage, le résultat le "
          "dit. Approbation renforcée.", SCOPE_WRITE,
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
              "include_bundle_manifest": _p(
                  {"type": "boolean"},
                  "true = manifeste du bundle mesuré pour le "
                  "partage du projet (931, optionnel)."),
          }), _WRITE_REQ + ["role"]),
    _spec("yourcut.share_link_list",
          "Liste les liens de partage du projet (sans les jetons), "
          "avec statut mesuré active|expired|revoked et "
          "remaining_seconds (1076 contrôle des liens, 1077 "
          "expiration). Avec share_id + token : verdict de contrôle "
          "d'accès {allowed, reason: ok|expired|revoked|"
          "token_mismatch|not_found, role} — le jeton présenté "
          "n'est ni stocké ni journalisé, seul son hash est comparé. "
          "Expiration mesurée à l'horloge serveur seulement : "
          "aucun instant de référence n'est accepté de l'appelant "
          "(un lien expiré ne peut pas paraître actif). "
          "Partage local seulement : aucune URL publique.",
          SCOPE_READ, {"project_id": _PROJECT, "limit": _LIMIT,
                       "share_id": _p(
                           _ID, "Identifiant du lien à contrôler "
                                "(avec token, optionnel)."),
                       "token": _p(
                           {"type": "string", "maxLength": 256},
                           "Jeton du lien présenté pour le "
                           "contrôle d'accès (avec share_id, "
                           "optionnel ; jamais stocké).")},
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
          "autre détenteur a un verrou vivant. persistent=true + "
          "scope=project = verrouillage du projet (id 34) : sans "
          "expiration, persisté, et le serveur refuse alors toute "
          "écriture MCP du projet par un autre détenteur "
          "(project_locked) jusqu'à collab_lock_release. "
          "Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "holder_id": _p(_ID, "Identifiant de celui qui prend le "
                                   "verrou."),
              "scope": _p({"type": "string", "maxLength": 64},
                          "Partie verrouillée : project, timeline, "
                          "audio… (défaut project)."),
              "ttl_s": _p({"type": "integer", "minimum": 30,
                           "maximum": 86400},
                          "Durée du verrou en secondes (défaut 3600 ; "
                          "ignoré si persistent=true)."),
              "persistent": _p({"type": "boolean"},
                               "true = verrou projet sans expiration "
                               "(scope=project exigé)."),
              "reason": _p({"type": "string", "maxLength": 500},
                           "Raison du verrouillage (optionnel, "
                           "relisible)."),
              "target_type": _p(
                  {"type": "string",
                   "enum": ["clip", "track", "sequence",
                            "project"]},
                  "Verrou typé wave2-x12 : clip (949), track "
                  "piste (950), sequence (951) ou project ; "
                  "avec target_id, remplace scope."),
              "target_id": _p(_ID, "Clip, piste ou séquence "
                                   "(timeline) à verrouiller, "
                                   "vérifié dans le projet."),
          }), _WRITE_REQ + ["holder_id"]),
    _spec("yourcut.collab_lock_release",
          "Libère un verrou d'édition pris par holder_id. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "holder_id": _p(_ID, "Identifiant du détenteur du "
                                   "verrou."),
              "scope": _p({"type": "string", "maxLength": 64},
                          "Partie verrouillée (défaut project)."),
              "target_type": _p(
                  {"type": "string",
                   "enum": ["clip", "track", "sequence",
                            "project"]},
                  "Type du verrou typé à libérer (949-951)."),
              "target_id": _p(_ID, "Clip, piste ou séquence du "
                                   "verrou typé à libérer."),
          }), _WRITE_REQ + ["holder_id"]),
    _spec("yourcut.collab_review_create",
          "Ouvre une demande de révision collaborative (965, "
          "kind=review, défaut) ou une tâche (961, kind=task) "
          "attribuable à un membre (962, assignee_id vérifié) "
          "avec délai (964, due_at epoch). L'assigné/relecteurs "
          "reçoivent une notification locale (959). Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({
              "author_id": _p(_ID, "Identifiant du demandeur."),
              "title": _p({"type": "string", "minLength": 1,
                           "maxLength": 200},
                          "Titre court de la revue ou de la "
                          "tâche."),
              "description": _p({"type": "string", "maxLength": 4000},
                                "Ce qu'il faut relire/faire, en "
                                "détail (optionnel)."),
              "kind": _p({"type": "string",
                          "enum": ["review", "task",
                                   "qa_correction", "conflict",
                                   "shared_version",
                                   "media_share",
                                   "library_share"]},
                         "review = révision collaborative "
                         "(défaut) ; task = tâche ; conflict = "
                         "conflit à résoudre (954, field + "
                         "local_value/remote_value) ; "
                         "shared_version = version partagée "
                         "(955) ; media_share = partage de média "
                         "(956, target_id=asset) ; library_share "
                         "= partage de bibliothèque (957) ; "
                         "qa_correction = correction importante "
                         "issue du QC (lot26), validation humaine "
                         "obligatoire avant application."),
              "severity": _p({"type": "string",
                              "enum": ["minor", "major"]},
                             "Gravité (major = validation humaine "
                             "obligatoire, défaut minor)."),
              "correction": _p({"type": "string", "maxLength": 4000},
                               "Correction proposée, figée dans la "
                               "demande (optionnel)."),
              "assignee_id": _p(_ID, "Membre assigné à la tâche "
                                     "(962, doit être membre du "
                                     "projet, optionnel)."),
              "reviewers": _p({"type": "array", "maxItems": 32,
                               "items": {"type": "string"}},
                              "Relecteurs demandés pour une "
                              "révision (optionnel)."),
              "due_at": _p({"type": "integer", "minimum": 0},
                           "Délai en secondes epoch UTC (964, "
                           "optionnel)."),
              "priority": _p({"type": "string",
                              "enum": ["low", "normal", "high"]},
                             "Priorité de la tâche (optionnel)."),
              "workspace_id": _p(_ID, "Espace commun concerné "
                                      "(optionnel)."),
              "target_id": _p(_ID, "media_share : asset du "
                                   "projet ; library_share : "
                                   "bibliothèque (optionnel "
                                   "sinon)."),
              "recipient_ids": _p(
                  {"type": "array", "maxItems": 32,
                   "items": {"type": "string"}},
                  "Membres destinataires du partage 956/957 "
                  "(vérifiés membres du projet)."),
              "role": _p({"type": "string",
                          "enum": list(_ROLES)},
                         "Rôle donné aux destinataires du "
                         "partage (défaut viewer)."),
              "item_ids": _p(
                  {"type": "array", "maxItems": 100,
                   "items": {"type": "string"}},
                  "Éléments de la bibliothèque partagée (957)."),
              "field": _p({"type": "string", "maxLength": 200},
                          "Champ en conflit (954), ex. "
                          "clip_1.title."),
              "local_value": _p({"type": "string",
                                 "maxLength": 2000},
                                "Valeur locale du conflit (954)."),
              "remote_value": _p({"type": "string",
                                  "maxLength": 2000},
                                 "Valeur distante du conflit "
                                 "(954)."),
          }), _WRITE_REQ + ["author_id", "title"]),
    _spec("yourcut.collab_review_decide",
          "action=decide (défaut) : décide une révision "
          "(approve/request_changes/reject), consignée dans "
          "l'historique des validations (966) + notification "
          "(959). action=task_update : avance une tâche (963 "
          "status/progress_percent), la réattribue (962 "
          "assignee_id) ou change son délai (964 due_at). "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "action": _p({"type": "string",
                            "enum": ["decide", "task_update",
                                     "resolve_conflict"]},
                           "decide = décision de révision ; "
                           "task_update = mise à jour de tâche ; "
                           "resolve_conflict = résolution de "
                           "conflit (954)."),
              "review_id": _p(_ID, "Identifiant de la demande (créée "
                                   "par yourcut.collab_review_create)."),
              "task_id": _p(_ID, "Identifiant de la tâche à mettre "
                                 "à jour (action=task_update)."),
              "decider_id": _p(_ID, "Identifiant de celui qui "
                                    "décide ou met à jour."),
              "decision": _p({"type": "string",
                              "enum": ["approve", "request_changes",
                                       "reject"]},
                             "Décision : approve, request_changes ou "
                             "reject."),
              "note": _p({"type": "string", "maxLength": 2000},
                         "Motif de la décision (optionnel)."),
              "status": _p({"type": "string",
                            "enum": ["todo", "in_progress",
                                     "blocked", "done"]},
                           "Nouvel état de la tâche (963)."),
              "progress_percent": _p({"type": "integer",
                                      "minimum": 0,
                                      "maximum": 100},
                                     "Avancement de la tâche en "
                                     "pourcent (963)."),
              "assignee_id": _p(_ID, "Nouvel assigné de la tâche "
                                     "(962, membre vérifié)."),
              "due_at": _p({"type": "integer", "minimum": 0},
                           "Nouveau délai epoch UTC (964)."),
              "conflict_id": _p(_ID, "Conflit à résoudre (954, "
                                     "créé par kind=conflict)."),
              "strategy": _p(
                  {"type": "string",
                   "enum": ["mine", "theirs", "manual"]},
                  "mine = valeur locale, theirs = distante, "
                  "manual = resolved_value (954)."),
              "resolved_value": _p(
                  {"type": "string", "maxLength": 2000},
                  "Valeur retenue si strategy=manual (954)."),
          }), _WRITE_REQ + ["decider_id"]),
    # --- marketplace / plugins / système / comptes ---
    _spec("yourcut.marketplace_item_list",
          "Liste les ajouts communautaires publiés dans le catalogue "
          "local (marketplace YourCut), filtrables par type et "
          "recherche ; type=modele = marketplace de templates "
          "(lot 39 id 1320, état installed, installation via "
          "template_montage_create marketplace_item_id).",
          SCOPE_READ,
          {"type": _p({"type": "string", "maxLength": 64},
                      "Type d'ajout à filtrer (optionnel)."),
           "query": _p({"type": "string", "maxLength": 200},
                       "Mot recherché dans le titre et la description "
                       "(optionnel)."),
           "limit": _LIMIT}, [], read_only=True),
    _spec("yourcut.plugin_list",
          "Liste les plugins YourCut connus de l'appareil : paquets "
          "déclarés et ajouts communautaires installés. Lot wave41 "
          "(290 plugins tiers, 291 VST vidéo/extensions compatibles) : "
          "compatibilité déclarée, .aex/.vst binaires refusés en "
          "processus, état mesuré de l'hôte séparé sandboxé natif "
          "(non promouvable tant qu'il est absent). Lot wave2-z14 "
          "(62/290/291) : project_id liste les plugins déclaratifs "
          "importés du projet (asset_import kind=plugin, manifeste "
          "yourcut.declarative-plugin/1 validé fermé) et "
          "declarative_run exécute localement un effet fermé borné "
          "du manifeste importé sur input_pixels/input_samples "
          "fournis, sortie + mesures relues ; jamais de code tiers "
          "ni de binaire .vst/.vst3/.aex/.ofx chargé, le natif "
          "VST/OpenFX reste non promouvable.", SCOPE_READ,
          {"limit": _LIMIT,
           "project_id": _p(_ID, "Projet dont lister les plugins "
                            "déclaratifs importés (z14, optionnel ; "
                            "requis avec declarative_run)."),
           "declarative_run": _p(
               {"type": "object"},
               "Exécution déclarative mesurée (z14) : {asset_id du "
               "plugin importé, effect_id déclaré, input_pixels "
               "[[r,g,b] entiers 0..255] 1..4096 (effet visual) ou "
               "input_samples nombres -1..1, 1..16384 (effet "
               "audio), params bornés optionnels du catalogue "
               "fermé invert/brightness_contrast/saturation/"
               "posterize/gain/soft_clip/lowpass} ; clé inconnue "
               "ou hors bornes refusé invalid_argument."),
           "manifest": _p(
               {"type": "object", "additionalProperties": True},
               "Manifeste plugin déclaratif à valider (1021/1022, "
               "wave2-y03) : id/name/version/origin/licence/kind="
               "declarative/capabilities ; binaire refusé, rien "
               "n'est chargé ni exécuté.")},
          [], read_only=True),
    _spec("yourcut.system_capability_list",
          "Capacités réelles de l'appareil YourCut : outils branchés, "
          "moteurs présents (ffmpeg/ffprobe), version, "
          "external_engines du lot wave41 (moteur séparé présent "
          "ou non, promouvable ou refus typé) et "
          "encoding_engines du lot wave47. "
          "include_hardware=true ajoute la détection matérielle "
          "réelle de cette machine (cartes d'acquisition/caméras "
          "via nœuds vidéo, micros/interfaces via cartes audio, "
          "GPU NVIDIA/Intel par sonde d'encodage NVENC/QSV réelle, "
          "architecture ARM64 ou non). Détecté ne veut pas dire "
          "compatible prouvé : aucun matériel n'est inventé, "
          "l'absence détectée ne prouve rien sur une autre machine. "
          "include_separate_engines=true ajoute l'état réel des "
          "moteurs séparés wave42 (IDs 532-536, 557, 559, 560, "
          "569, 570, 608) : code présent, provisionné, détecté ou "
          "absent, jamais promouvable sur simple détection. "
          "Lot wave44 moteur_separe (647/648/653/663/686/736/737/"
          "757/758/759/762) mesuré : moteur absent = refus typé "
          "engine_unavailable non promouvable, 686 branché via "
          "effect_add stabilize_advanced si vidstab présent. "
          "Rien n'est promis qui ne soit mesuré. "
          "Options mesurées sur la vraie machine : include_perf "
          "= surveillance CPU (991), GPU (992, null honnête si "
          "absent) et RAM (993) ; probe_hardware_encoders = "
          "encodage matériel (975) testé par micro-encodage "
          "ffmpeg réel ; include_gpu_wave6 = lot wave6 GPU "
          "(767/857/859/992/1107/1109/1110/556/802) : détection "
          "réelle des encodeurs matériels ffmpeg de cette "
          "machine par micro-encodages exécutés (listé != "
          "utilisable), appareils DRM/nvidia-smi, surveillance "
          "GPU, repli libx264 mesuré, portes licence AAX/Dolby "
          "fermées, aucun ID promu sans preuve ici ; "
          "project_id = état de reprise après "
          "plantage (1000) du bundle.",
          SCOPE_READ,
          {"include_hardware": _p(
              {"type": "boolean", "default": False},
              "true = sonder le matériel réel de cette machine "
              "(peut prendre quelques secondes, sonde GPU)."),
           "include_separate_engines": _p(
              {"type": "boolean", "default": False},
              "true = rapport wave42 des moteurs séparés "
              "(stems, whisper, locuteurs, doublage)."),
          "include_perf": _p({"type": "boolean"},
                              "Mesurer CPU/GPU/RAM maintenant "
                              "(991-993, optionnel)."),
           "sample_ms": _p({"type": "integer", "minimum": 50,
                            "maximum": 2000},
                           "Fenêtre d'échantillonnage CPU en ms "
                           "(défaut 200)."),
           "probe_hardware_encoders": _p(
               {"type": "boolean"},
               "Tester réellement nvenc/qsv/vaapi/videotoolbox/"
               "amf par un micro-encodage (975, optionnel)."),
           "encode_encoder": _p(
               {"type": "string",
                "enum": ["h264_nvenc", "hevc_nvenc", "h264_qsv",
                         "h264_vaapi", "h264_videotoolbox",
                         "h264_amf"]},
               "Encodeur matériel à tester par micro-encodage "
               "réel mesuré fps/durée (975, optionnel)."),
           "encode_fallback": _p(
               {"type": "string", "enum": ["software"]},
               "software = si le matériel échoue, encoder "
               "réellement en libx264 mesuré, hardware_used="
               "false dit tel quel (975, optionnel)."),
           "perf_samples": _p(
               {"type": "integer", "minimum": 1, "maximum": 5},
               "Nombre d'échantillons de surveillance GPU "
               "(992, avec include_perf ; série + moyenne/max, "
               "null honnête sans GPU)."),
           "project_id": _p(_ID, "Projet dont diagnostiquer la "
                                 "reprise après plantage (1000, "
                                 "optionnel)."),
           "include_storage": _p(
               {"type": "boolean"},
               "Sonder le stockage de la racine YourCut : montage "
               "réseau/NAS réel ou local, écriture atomique "
               "mesurée (1105/1106, optionnel)."),
           "include_gpu_amd": _p(
               {"type": "boolean"},
               "Détecter un GPU AMD réel et tester VAAPI/AMF "
               "(1108, optionnel)."),
           "include_gpu_wave6": _p(
               {"type": "boolean", "default": False},
               "Lot wave6 GPU (767/857/859/992/1107/1109/"
               "1110/556/802) : sonder pour de vrai les "
               "encodeurs matériels ffmpeg de cette machine "
               "(nvenc/qsv/videotoolbox/vaapi/amf, micro-"
               "encodages réels), appareils GPU, surveillance, "
               "repli logiciel mesuré, licences AAX/Dolby "
               "fermées (optionnel, quelques secondes)."),
           "include_moteur_separe": _p(
               {"type": "boolean"},
               "Sonder les moteurs séparés MATRICE 763-766 "
               "(Blender), 771-773 (H.264/HEVC/AV1), 797/798/800 "
               "(OGG/Opus/AC-3), 831 (MP4) : statut promouvable "
               "ou refus typé non promouvable selon le moteur "
               "local réel (lot wave45, optionnel)."),
           "include_disk": _p(
               {"type": "boolean"},
               "Surveillance disque (995, wave2-x13) : total/"
               "utilisé/libre du volume de la racine YourCut, "
               "taille réelle de la racine, alerte seuils."),
           "include_network": _p(
               {"type": "boolean"},
               "Surveillance réseau (996, wave2-x13) : compteurs "
               "OS par interface et débit mesuré sur sample_ms, "
               "aucun trafic généré, aucune IP exposée."),
           "include_local_fallbacks": _p(
               {"type": "boolean"},
               "Fallbacks locaux wave2-y03 (IDs moteur_separe/"
               "materiel_cloud_licence >= 900) : benchmarks "
               "logiciels mesurés, présence/équipe/liens locaux, "
               "provenance non signée, refus typés honnêtes ; "
               "project_id recommandé."),
           "include_compat_wave2_x16": _p(
               {"type": "boolean"},
               "Mesurer les compatibilités 1092-1104 (lot "
               "wave2-x16) : assets PWA/CSS/JS relus, nœuds "
               "matériels comptés en lecture seule ; aucun "
               "appareil réel testé, rien de promouvable "
               "(optionnel)."),
           "compat_input": _p(
               {"type": "object"},
               "Entrées bornées des mappings 1097-1100 : "
               "{stylus:{pointer_type,pressure,tilt_x,tilt_y}, "
               "control:{kind:jog|shuttle|button,delta_frames|"
               "action whitelistée}, keymap:[{key,action}], "
               "screens:[{id,w,h,primary}]} ; hors bornes = "
               "refus invalid_argument (optionnel)."),
           "include_compat_wave6": _p(
               {"type": "boolean"},
               "Compatibilités wave6 1097-1100/1105/1106/1108 : "
               "détection lecture seule comptée, mappings "
               "bornés, classification réseau/NAS sans "
               "connexion, simulation confinée mesurée "
               "seulement sur opt-in explicite "
               "simulate_network=true (défaut false, aucune "
               "écriture), détection GPU AMD réelle ; rien de "
               "promouvable sans appareil/réseau/GPU réel "
               "mesuré (optionnel)."),
           "compat_wave6_input": _p(
               {"type": "object"},
               "Entrées bornées wave6 : {stylus_samples:"
               "[{pointer_type,pressure,tilt_x,tilt_y,x,y}], "
               "control_events:[{kind:jog|shuttle|button,...}], "
               "start_frame, keymap:[{key,action}], "
               "key_presses:[touches], screens:[{id,w,h,scale,"
               "primary}], storage_paths:[chemins classés "
               "jamais échoés ni connectés], gpu_vendor_ids:"
               "[0xNNNN], simulate_network:bool (défaut false, "
               "simulation/écriture seulement si true "
               "explicite)} ; hors bornes = refus "
               "invalid_argument (optionnel)."),
           "include_device_compat_wave6": _p(
               {"type": "boolean"},
               "Mesurer les compatibilités appareils wave6 "
               "(1089, 1090, 1092-1096, 1101-1104) : hôte réel, "
               "packaging Windows/macOS/Android relu, PWA/"
               "breakpoints/handlers mesurés, nœuds matériels "
               "comptés en lecture seule ; aucun appareil réel "
               "testé, gain +0, rien de promouvable "
               "(optionnel)."),
           "device_compat_input": _p(
               {"type": "object"},
               "Profil d'écran déclaré wave6, borné : "
               "{platform_hint:windows|macos|android|ipados|"
               "linux|unknown, viewport:{width,height 240.."
               "7680,pointer:coarse|fine|none,hover:hover|"
               "none,touch_points 0..20}} classé contre les "
               "breakpoints mesurés ; déclaré, jamais une "
               "mesure d'appareil ; hors bornes = refus "
               "invalid_argument (optionnel).")},
          [], read_only=True),
    _spec("yourcut.integration_account_list",
          "État honnête des comptes/intégrations connus de l'appareil "
          "(compte Quantum, connexion disponible ou non). Aucun "
          "secret, aucun e-mail. Lot26 : provider_check=voice/"
          "transcription/publication/collaboration/ai_generation "
          "(1303, générateurs locaux déterministes) ajoute l'état "
          "local réel du fournisseur (moteur local provisionné ou "
          "non, externe non branché dit tel quel, aucun envoi). "
          "Lot wave2-z15 (1057) : provider_check=two_factor = "
          "auto-test TOTP local RFC 6238 sur vecteurs publics de "
          "test (aucun secret utilisateur généré/accepté/stocké) "
          "+ statut 2FA compte inconnu sans compte, enrôlement "
          "par l'utilisateur seul hors IA. Lot wave3-lot11 "
          "(901) : provider_check=oauth = état OAuth plateforme "
          "honnête (aucun compte connecté) + oauth_intention "
          "PKCE S256 validée localement, aucun navigateur "
          "ouvert, aucun jeton stocké. Wave6 901/902/903 : "
          "oauth_mock {action start/authorize/exchange/accounts/"
          "revoke} = flux MOCK local confiné seulement "
          "(code+PKCE, jeton hashé, comptes/chaînes mock), "
          "aucun vrai compte, connected=false, non promu.",
          SCOPE_READ,
          {"provider_check": _p(
              {"type": "string",
               "enum": ["voice", "transcription", "publication",
                        "collaboration", "ai_generation",
                        "two_factor", "oauth"]},
              "Famille de fournisseur à vérifier localement "
              "(optionnel)."),
           "oauth_intention": _p(
               {"type": "object",
                "additionalProperties": False,
                "properties": {
                    "platform": {"type": "string",
                                 "maxLength": 32},
                    "redirect_uri": {"type": "string",
                                     "maxLength": 512},
                    "state": {"type": "string",
                              "maxLength": 256},
                    "code_challenge": {"type": "string",
                                       "maxLength": 128}}},
               "901 : intention OAuth à valider localement "
               "{platform, redirect_uri HTTPS, state >=16, "
               "code_challenge PKCE S256} ; aucun appel réseau, "
               "state jamais réémis en clair."),
           "oauth_mock": _p(
               {"type": "object", "additionalProperties": False,
                "properties": {
                    "action": {"type": "string", "enum": [
                        "start", "authorize", "exchange",
                        "accounts", "revoke"]},
                    "platform": {"type": "string",
                                 "maxLength": 80},
                    "account_label": {"type": "string",
                                      "maxLength": 80},
                    "channel_id": {"type": "string",
                                   "maxLength": 80},
                    "channel_label": {"type": "string",
                                      "maxLength": 80},
                    "code": {"type": "string", "maxLength": 128},
                    "code_verifier": {"type": "string",
                                      "maxLength": 128},
                    "state": {"type": "string", "maxLength": 128},
                    "code_challenge": {"type": "string",
                                       "maxLength": 128},
                    "scopes": {"type": "array", "maxItems": 8,
                               "items": {"type": "string",
                                         "enum": ["read",
                                                  "upload",
                                                  "manage"]}}},
                "required": ["action"]},
               "Wave6 901-903 : flux OAuth MOCK local confiné, "
               "aucun vrai compte ni réseau.")},
          [], read_only=True),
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
          "asset_id, kind et sha256 exacts. preview (104, lot "
          "wave2-z01) : prévisualisation avant import — miniature "
          "mesurée (77) + métadonnées mesurées (79, EXIF liste "
          "blanche sans GPS) du fichier déposé confiné, sans "
          "importer ; indisponible typé si non-image.", SCOPE_READ,
          {"project_id": _PROJECT,
           "preview": _p(
               {"type": "object", "additionalProperties": False,
                "properties": {
                    "thumbnail": {"type": "boolean", "default": True},
                    "thumbnail_max_px": {"type": "integer",
                                         "minimum": 16,
                                         "maximum": 256,
                                         "default": 128},
                    "metadata": {"type": "boolean", "default": True}}},
               "104 : prévisualisation avant import (objet fermé, "
               "hors bornes refusé invalid_argument).")},
          ["project_id"], read_only=True),
    _spec("yourcut.asset_credit_get",
          "Bloc de crédits/attributions à publier pour le projet, "
          "généré depuis les preuves de licence des assets.",
          SCOPE_READ, {"project_id": _PROJECT}, ["project_id"],
          read_only=True),
    _spec("yourcut.asset_proof_get",
          "Dossier de preuve licence / Content ID du projet (ou d'un "
          "asset), en JSON et markdown. Lot26 : rights_check ajoute "
          "le registre des licences, le contrôle des droits "
          "d'utilisation et la porte d'autorisation de publication "
          "(purpose/commercial/territoire/langue/date) sur les "
          "assets du projet, bloqueurs explicites, aucun envoi.",
          SCOPE_READ,
          {"project_id": _PROJECT,
           "asset_id": _p(_ID, "Asset précis (optionnel, défaut tout "
                              "le projet)."),
           "rights_check": _p(
               {"type": "object", "properties": {
                   "purpose": {"type": "string",
                               "enum": ["publication", "export",
                                        "internal"]},
                   "commercial": {"type": "boolean"},
                   "territory": {"type": "string", "maxLength": 8},
                   "language": {"type": "string", "maxLength": 8},
                   "at_date": {"type": "string", "maxLength": 10},
                   "require_licence": {"type": "boolean"}},
                "additionalProperties": False},
               "Contrôle droits/autorisation (optionnel) : usage "
               "visé, commercial ou non, territoire (ex. BE, "
               "worldwide), langue, date ISO d'évaluation.")},
          ["project_id"], read_only=True),
    _spec("yourcut.stock_search",
          "Cherche des médias libres de droits sans clé (Openverse, "
          "Wikimedia Commons) : vidéo, audio ou image, licence "
          "classée ; source=local_library = banque locale "
          "vidéo/image/audio déjà sur l'appareil (1307/1308, "
          "aucun réseau, droits non revendiqués). "
          "Pixabay reste en pause. Lot wave32 (542) : "
          "kind=sfx|ambiance|music = bibliothèque de sons LOCALE "
          "(sons synthétisés sur l'appareil, aucun réseau, "
          "licence local-generated), importables par "
          "stock_import_create source=local_library.", SCOPE_READ,
          {"query": _p({"type": "string", "maxLength": 200},
                       "Mots recherchés (vide = parcourir la "
                       "bibliothèque source=library)."),
           "kind": _p({"type": "string",
                       "enum": ["video", "audio", "image",
                                "sfx", "ambiance", "music",
                                "musique", "sound_fx", "fx", "clip",
                                "voix"]},
                      "Type de média cherché ; sfx/ambiance/"
                      "music = bibliothèque de sons locale."),
           "limit": _p({"type": "integer", "minimum": 1, "maximum": 50,
                        "default": 10},
                       "Nombre de résultats par source."),
           "allow_ccby": _p({"type": "boolean"},
                            "Accepter les licences CC BY (crédit "
                            "obligatoire). Défaut false."),
           "allow_sa": _p({"type": "boolean"},
                          "Accepter les licences CC BY-SA (partage à "
                          "l'identique). Défaut false."),
           "source": _p({"type": "string",
                         "enum": ["auto", "local_library",
                                  "library"]},
                        "auto (défaut), local_library (banque "
                        "locale appareil), ou library : "
                        "bibliothèque YourCut unifiée "
                        "musique/SFX/sound FX/FX/clips "
                        "(publique par défaut ; private=true = "
                        "section privée nous seulement, exclue "
                        "par défaut, jamais app publique)."),
           "private": _p({"type": "boolean"},
                         "true = section privée bibliothèque "
                         "(licence inconnue, redistribution "
                         "interdite), seulement si le manifeste "
                         "privé est sur l'appareil. Défaut false : "
                         "exclue."),
           "category": _p({"type": "string", "maxLength": 80},
                          "Filtre catégorie bibliothèque (optionnel)."),
           "licence": _p({"type": "string", "maxLength": 80},
                         "Filtre licence, ex. CC0 (optionnel)."),
           "usage_amv": _p({"type": "string", "maxLength": 80},
                           "Filtre usage AMV (optionnel)."),
           "orientation": _p({"type": "string",
                              "enum": ["vertical", "horizontal"]},
                             "Orientation clips (optionnel)."),
           "project_id": _p(_ID,
                            "Projet à limiter pour "
                            "source=local_library (optionnel).")},
          ["query", "kind"], read_only=True),
    _spec("yourcut.stock_import_create",
          "Importe un média libre trouvé par yourcut.stock_search : "
          "licence revérifiée à la source, téléchargement borné, "
          "dépôt dans le registre confiné avec preuve. Ensuite "
          "yourcut.asset_import l'enregistre dans le projet. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "source": _p({"type": "string",
                            "enum": ["openverse", "wikimedia",
                                     "local_library"]},
                           "Source du résultat de recherche ; "
                           "local_library = bibliothèque de "
                           "sons locale (542), WAV synthétisé "
                           "et déposé, kind=audio."),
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
    # --- lot21 automatisation (magasin local par projet) ---
    _spec("yourcut.shortcuts_validate",
          "Valide des raccourcis personnalisés (conflits entre eux et "
          "avec les réservés) ; si aucun conflit, les persiste pour "
          "le projet. Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "bindings": _p({"type": "array", "minItems": 1,
                              "maxItems": 100, "items": {
                                  "type": "object", "properties": {
                                      "command_id": _ID,
                                      "shortcut": {"type": "string",
                                                   "maxLength": 64}},
                                  "required": ["command_id",
                                               "shortcut"],
                                  "additionalProperties": False}},
                             "Liste {command_id, shortcut}, ex. "
                             "Ctrl+Shift+E."),
              "reserved": _p({"type": "array", "maxItems": 100,
                              "items": {"type": "string",
                                        "maxLength": 64}},
                             "Raccourcis réservés interdits "
                             "(optionnel)."),
          }), _WRITE_REQ + ["bindings"]),
    _spec("yourcut.automation_organize_plan",
          "Plan d'organisation automatique des médias du projet : "
          "dossier cible type/mois par asset réel du bundle, "
          "persisté et journalisé. N'applique aucun déplacement "
          "(yourcut.media_organize reste l'application approuvée). "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "asset_ids": _p({"type": "array", "maxItems": 200,
                               "items": _ID},
                              "Assets précis (optionnel, défaut "
                              "tous les assets du projet)."),
              "apply": _p({"type": "boolean"},
                          "true = appliquer le classement "
                          "(1014, wave2-x13) : dossier écrit "
                          "dans le bundle, révision +1."),
          }), _WRITE_REQ),
    _spec("yourcut.automation_backup_policy",
          "Politique de sauvegarde automatique du projet : intervalle "
          "+ rétention calculée sur les snapshots fournis (garder/"
          "candidats suppression), persistée et journalisée. Ne "
          "supprime rien. Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "interval_s": _p({"type": "integer", "minimum": 60,
                                "maximum": 604800},
                               "Intervalle entre sauvegardes, en "
                               "secondes."),
              "keep_last": _p({"type": "integer", "minimum": 0,
                               "maximum": 100},
                              "Snapshots récents à garder (défaut 5)."),
              "keep_named": _p({"type": "boolean"},
                               "Garder aussi les snapshots nommés "
                               "(défaut true)."),
              "snapshots": _p({"type": "array", "maxItems": 200,
                               "items": {"type": "object",
                                         "properties": {
                                             "snapshot_id": _ID,
                                             "created_at": {
                                                 "type": "integer"},
                                             "named": {
                                                 "type": "boolean"}},
                                         "required": ["snapshot_id",
                                                      "created_at"],
                                         "additionalProperties": False}},
                              "Snapshots connus pour calculer la "
                              "rétention (optionnel)."),
              "run_now": _p({"type": "boolean"},
                            "true = exécuter la sauvegarde "
                            "maintenant (1016, wave2-x13) : "
                            "snapshot réel du bundle sur "
                            "disque, aucune suppression."),
          }), _WRITE_REQ + ["interval_s"]),
    _spec("yourcut.automation_recurring_create",
          "Crée une tâche répétitive typée (action en liste blanche) "
          "avec ses prochaines occurrences, persistée et "
          "journalisée. L'exécution reste soumise à approbation. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "name": _p({"type": "string", "minLength": 1,
                          "maxLength": 120},
                         "Nom de la tâche répétitive."),
              "action": _p({"type": "string",
                            "enum": list(_AUTO_ACTIONS)},
                           "Outil YourCut à répéter (liste blanche)."),
              "interval_s": _p({"type": "integer", "minimum": 60,
                                "maximum": 2592000},
                               "Intervalle entre occurrences, en "
                               "secondes."),
              "start_epoch": _p({"type": "integer", "minimum": 0},
                                "Départ epoch (optionnel, défaut "
                                "maintenant)."),
              "evaluate_at": _p({"type": "integer",
                                 "minimum": 0},
                                "Instant d'évaluation epoch "
                                "(1017, wave2-x13, optionnel)."),
              "execute_due": _p({"type": "boolean"},
                                "true = exécuter l'action sûre "
                                "si due à evaluate_at et "
                                "avancer les occurrences."),
          }), _WRITE_REQ + ["name", "action", "interval_s"]),
    _spec("yourcut.automation_trigger_create",
          "Crée un déclencheur d'événement typé vers une action en "
          "liste blanche, persisté et journalisé ; sample_event "
          "optionnel évalue la correspondance tout de suite. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "event": _p({"type": "string",
                           "enum": list(_AUTO_EVENTS)},
                          "Événement déclencheur."),
              "action": _p({"type": "string",
                            "enum": list(_AUTO_ACTIONS)},
                           "Outil YourCut proposé au déclenchement."),
              "conditions": _p({"type": "object",
                                "additionalProperties": {
                                    "type": ["string", "integer",
                                             "boolean"]}},
                               "Conditions d'égalité sur l'événement "
                               "(optionnel)."),
              "sample_event": _p({"type": "object",
                                  "additionalProperties": True},
                                 "Événement d'exemple à tester "
                                 "(optionnel)."),
              "execute_on_match": _p(
                  {"type": "boolean"},
                  "true = exécuter l'action sûre si "
                  "sample_event correspond (1018, wave2-x13)."),
          }), _WRITE_REQ + ["event", "action"]),
    _spec("yourcut.automation_workflow_validate",
          "Valide un workflow personnalisé (étapes typées en liste "
          "blanche, dépendances, cycle refusé) ; si valide, le "
          "persiste avec son ordre d'exécution et le journalise ; "
          "kind macro/rule/recipe/python + execute (wave2-x13, "
          "wave6 1004 script Python sandboxé bubblewrap). "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "name": _p({"type": "string", "minLength": 1,
                          "maxLength": 120},
                         "Nom du workflow."),
              "steps": _p({"type": "array", "minItems": 1,
                           "maxItems": 50, "items": {
                               "type": "object", "properties": {
                                   "step_id": _ID,
                                   "action": {"type": "string",
                                              "enum": list(
                                                  _AUTO_ACTIONS)},
                                   "depends_on": {
                                       "type": "array",
                                       "maxItems": 50,
                                       "items": _ID}},
                               "required": ["step_id", "action"],
                               "additionalProperties": False}},
                          "Étapes {step_id, action, depends_on?} "
                          "(requis sauf kind=recipe)."),
              "kind": _p({"type": "string",
                          "enum": ["workflow", "macro", "rule",
                                   "recipe", "python"]},
                         "workflow (1020), macro (1001), rule "
                         "événement->action (1003), recipe "
                         "Python typée ou python = script Python "
                         "réellement exécuté confiné bubblewrap "
                         "(1004, wave6)."),
              "execute": _p({"type": "boolean"},
                            "true = exécuter les étapes sûres "
                            "en ordre après validation."),
              "event": _p({"type": "string",
                           "enum": list(_AUTO_EVENTS)},
                          "kind=rule : événement déclencheur."),
              "conditions": _p({"type": "object",
                                "additionalProperties": {
                                    "type": ["string", "integer",
                                             "boolean"]}},
                               "kind=rule : conditions "
                               "d'égalité (optionnel)."),
              "sample_event": _p({"type": "object",
                                  "additionalProperties": True},
                                 "kind=rule : événement à "
                                 "évaluer (optionnel)."),
              "script_text": _p({"type": "string",
                                 "maxLength": 16000},
                                "kind=recipe : recette Python "
                                "snapshot()/organize()/probe() "
                                "convertie en étapes typées, "
                                "jamais exécutée comme code. "
                                "kind=python : script Python "
                                "exécuté confiné (bubblewrap, "
                                "aucun réseau, /work seul, "
                                "input.json contexte projet, "
                                "output.json résultat), wave6."),
              "timeout_s": _p({"type": "integer", "minimum": 1,
                               "maximum": 10},
                              "kind=python : délai dur en "
                              "secondes (défaut 5)."),
              "script_language": _p(
                  {"type": "string",
                   "enum": ["py", "js", "jsx", "json"]},
                  "Langage de la recette (1005/1024, wave2-y03) : "
                  "py défaut, js/jsx/json convertis en étapes "
                  "typées fermées, aucun script exécuté."),
          }), _WRITE_REQ + ["name"]),
    _spec("yourcut.automation_log_list",
          "Journal d'exécution des automatisations du projet : "
          "entrées persistées, filtre outil/statut et résumé.",
          SCOPE_READ,
          {"project_id": _PROJECT, "limit": _LIMIT,
           "tool": _p({"type": "string", "maxLength": 80},
                      "Filtrer par outil, ex. "
                      "yourcut.automation_trigger_create "
                      "(optionnel)."),
           "status": _p({"type": "string",
                         "enum": ["committed", "aborted"]},
                        "Filtrer par statut (optionnel).")},
          ["project_id"], read_only=True),
    # --- lot 12 texte/couleur/audio (420,479,480,482,484,491) ---
    _spec("yourcut.text_preset_save",
          "Préréglages texte personnalisés (420) : action=save copie le "
          "style d'un titre existant (text_id) sous preset_id, "
          "action=apply pose ce style sur un titre (existant, ou créé "
          "avec text+track_id+start_ms+end_ms), action=delete retire. "
          "Persisté dans le bundle, relu par yourcut.text_preset_list, "
          "rendu par le moteur de titres. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "action": _p({"type": "string",
                            "enum": ["save", "apply", "delete"]},
                           "save = enregistrer, apply = appliquer, "
                           "delete = retirer."),
              "preset_id": _p(_ID, "Identifiant du préréglage texte."),
              "name": _p({"type": "string", "maxLength": 120},
                         "Nom lisible du préréglage (save)."),
              "text_id": _p(_ID, "Titre source (save) ou titre cible "
                                 "(apply)."),
              "text": _p({"type": "string", "minLength": 1,
                          "maxLength": 500},
                         "Texte du titre à créer (apply, si text_id "
                         "n'existe pas encore)."),
              "track_id": _p(_ID, "Piste du titre à créer (apply)."),
              "start_ms": _p({"type": "integer", "minimum": 0,
                              "maximum": 86400000},
                             "Début du titre à créer, ms (apply)."),
              "end_ms": _p({"type": "integer", "minimum": 1,
                            "maximum": 86400000},
                           "Fin du titre à créer, ms (apply)."),
          }), _WRITE_REQ + ["action", "preset_id"]),
    _spec("yourcut.text_preset_list",
          "Liste les préréglages texte personnalisés du projet (420) "
          "avec leur style complet.", SCOPE_READ,
          {"project_id": _PROJECT, "limit": _LIMIT},
          ["project_id"], read_only=True),
    _spec("yourcut.color_correction_track",
          "Suivi de correction colorimétrique (479) : power-window "
          "circulaire éclaircie/saturée dont le centre suit une "
          "trajectoire linéaire (x/y début -> fin, 0..1) entre "
          "start_ms et end_ms, posée sur l'effet couleur du clip et "
          "rendue par le moteur. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "clip_id": _p(_ID, "Clip corrigé."),
              "effect_id": _p(_ID, "Effet couleur cible (créé s'il "
                                   "n'existe pas)."),
              "x_start": _p({"type": "number", "minimum": 0,
                             "maximum": 1},
                            "Centre X au début (0=gauche, 1=droite)."),
              "y_start": _p({"type": "number", "minimum": 0,
                             "maximum": 1},
                            "Centre Y au début (0=haut, 1=bas)."),
              "x_end": _p({"type": "number", "minimum": 0,
                           "maximum": 1}, "Centre X à la fin."),
              "y_end": _p({"type": "number", "minimum": 0,
                           "maximum": 1}, "Centre Y à la fin."),
              "radius": _p({"type": "number", "minimum": 0.01,
                            "maximum": 1},
                           "Rayon relatif au petit côté (défaut 0.25)."),
              "strength": _p({"type": "number", "minimum": 0.01,
                              "maximum": 1},
                             "Force de la correction (défaut 0.8)."),
              "start_ms": _p({"type": "integer", "minimum": 0,
                              "maximum": 86400000},
                             "Début du suivi, ms dans le clip."),
              "end_ms": _p({"type": "integer", "minimum": 1,
                            "maximum": 86400000},
                           "Fin du suivi, ms dans le clip."),
          }), _WRITE_REQ + ["clip_id", "effect_id", "x_start",
                           "y_start", "x_end", "y_end",
                           "start_ms", "end_ms"]),
    _spec("yourcut.color_grade_versions",
          "Versions d'étalonnage (480) : action=create photographie "
          "les effets couleur actuels du clip sous version_id "
          "(snapshot immuable + sha256), action=restore les repose "
          "exactement. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "action": _p({"type": "string",
                            "enum": ["create", "restore"]},
                           "create = nouvelle version, restore = "
                           "restaurer."),
              "clip_id": _p(_ID, "Clip étalonné."),
              "version_id": _p(_ID, "Identifiant de la version."),
              "label": _p({"type": "string", "maxLength": 120},
                          "Nom lisible de la version (create)."),
          }), _WRITE_REQ + ["action", "clip_id", "version_id"]),
    _spec("yourcut.color_grade_version_list",
          "Liste les versions d'étalonnage du projet (480), "
          "filtrables par clip, avec sha256 et nombre d'effets.",
          SCOPE_READ,
          {"project_id": _PROJECT,
           "clip_id": _p(_ID, "Clip précis (optionnel)."),
           "limit": _LIMIT},
          ["project_id"], read_only=True),
    _spec("yourcut.audio_voice_record",
          "Enregistrement vocal (482) : pose une prise WAV sur une "
          "piste audio (asset + clip persistés, QA niveau mesurée). "
          "source=microphone exige un vrai micro sur l'appareil et "
          "refuse honnêtement s'il est absent ; source=synthetic "
          "génère une voix de synthèse de test étiquetée comme telle "
          "(pipeline prouvé, pas une vraie voix) ; "
          "source=imported (lot wave3-lot03) pose une prise réelle "
          "déjà importée (asset_id audio, ex. enregistrée sur la "
          "tablette) : silence tête/queue mesuré et rogné "
          "(seuil -45 dBFS), QA crête/RMS, duration_ms = plafond "
          "de durée source acceptée. Wave6 482 borné : "
          "punch_in_ms/punch_out_ms (fenêtre de prise), fade_ms, "
          "normalize_rms_dbfs (gain mesuré, crête plafonnée "
          "-1 dBFS) depuis la source fournie, pas un micro réel. "
          "Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "source": _p({"type": "string",
                            "enum": ["synthetic", "microphone",
                                     "imported"]},
                           "synthetic = prise de test générée, "
                           "microphone = micro réel de l'appareil, "
                           "imported = prise réelle importée "
                           "(asset_id)."),
              "asset_id": _p(_ID, "Prise audio importée "
                                  "(source=imported)."),
              "duration_ms": _p({"type": "integer", "minimum": 100,
                                 "maximum": 60000},
                                "Durée de la prise, ms (plafond "
                                "source si imported)."),
              "at_ms": _p({"type": "integer", "minimum": 0,
                           "maximum": 86400000},
                          "Position de pose dans la timeline, ms "
                          "(défaut 0)."),
              "track_id": _p(_ID, "Piste audio cible (défaut A1)."),
              "frequency_hz": _p({"type": "number", "minimum": 60,
                                  "maximum": 400},
                                 "Fréquence fondamentale de la voix "
                                 "synthétique (défaut 140)."),
              "punch_in_ms": _p({"type": "integer", "minimum": 0,
                                 "maximum": 60000},
                                "Wave6 : début fenêtre punch "
                                "dans la prise rognée, ms."),
              "punch_out_ms": _p({"type": "integer", "minimum": 1,
                                  "maximum": 60000},
                                 "Wave6 : fin fenêtre punch, ms "
                                 "(> punch_in_ms)."),
              "fade_ms": _p({"type": "integer", "minimum": 0,
                             "maximum": 1000},
                            "Wave6 : fondu entrée/sortie, ms."),
              "normalize_rms_dbfs": _p(
                  {"type": "number", "minimum": -40,
                   "maximum": -6},
                  "Wave6 : RMS cible dBFS (gain mesuré, "
                  "crête <= -1 dBFS)."),
          }), _WRITE_REQ + ["source", "duration_ms"]),
    _spec("yourcut.audio_multitrack_record",
          "Enregistrement multipiste (484) : plusieurs pistes armées "
          "enregistrées simultanément (même départ, prises WAV "
          "séparées posées en clips, dérive mesurée). "
          "source=microphone refuse honnêtement sans entrées réelles "
          "sur l'appareil ; source=synthetic prouve le pipeline ; "
          "source=imported (lot wave3-lot03) pose des prises "
          "réelles importées par piste (tracks[].asset_id), "
          "silence de tête rogné par piste, dérive mesurée. "
          "Wave6 484 borné : tracks[].gain_db/pan/offset_ms + "
          "mixdown=true = mix stéréo réel des sources fournies "
          "(asset+clip MIX, crête/RMS/clipping mesurés), pas des "
          "entrées micro simultanées. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "source": _p({"type": "string",
                            "enum": ["synthetic", "microphone",
                                     "imported"]},
                           "synthetic = entrées de test générées, "
                           "microphone = entrées réelles, "
                           "imported = prises importées par "
                           "piste."),
              "duration_ms": _p({"type": "integer", "minimum": 100,
                                 "maximum": 60000},
                                "Durée commune des prises, ms."),
              "at_ms": _p({"type": "integer", "minimum": 0,
                           "maximum": 86400000},
                          "Position de pose commune, ms (défaut 0)."),
              "tracks": _p({"type": "array", "minItems": 2,
                            "maxItems": 8,
                            "items": {"type": "object",
                                      "properties": {
                                          "track_id": _ID,
                                          "asset_id": _ID,
                                          "frequency_hz": {
                                              "type": "number",
                                              "minimum": 40,
                                              "maximum": 2000},
                                          "gain_db": {
                                              "type": "number",
                                              "minimum": -24,
                                              "maximum": 12},
                                          "pan": {
                                              "type": "number",
                                              "minimum": -1,
                                              "maximum": 1},
                                          "offset_ms": {
                                              "type": "integer",
                                              "minimum": 0,
                                              "maximum": 60000}},
                                      "required": ["track_id"],
                                      "additionalProperties": False}},
                           "Pistes armées : track_id + fréquence de "
                           "test optionnelle, 2 à 8 pistes."),
              "mixdown": _p({"type": "boolean"},
                            "Wave6 : mix stéréo des pistes "
                            "importées (gain/pan/offset)."),
          }), _WRITE_REQ + ["source", "duration_ms", "tracks"]),
    _spec("yourcut.audio_video_sync",
          "Synchronisation audio-vidéo (491) : mesure le décalage "
          "réel entre la piste audio d'un média vidéo et un média "
          "audio par corrélation d'enveloppes, persiste la mesure, "
          "et si apply=true déplace le clip audio pour compenser. "
          "Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "video_asset_id": _p(_ID, "Média vidéo de référence "
                                       "(sa piste audio sert de "
                                       "référence)."),
              "audio_asset_id": _p(_ID, "Média audio à synchroniser."),
              "audio_clip_id": _p(_ID, "Clip audio à déplacer si "
                                       "apply=true."),
              "apply": _p({"type": "boolean"},
                          "true = compenser le décalage sur le clip "
                          "audio ; false/absent = mesurer seulement."),
              "max_offset_ms": _p({"type": "integer", "minimum": 100,
                                   "maximum": 10000},
                                  "Décalage maximal cherché, ms "
                                  "(défaut 2000)."),
          }), _WRITE_REQ + ["video_asset_id", "audio_asset_id"]),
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
    entry = store["projects"].setdefault(project_id, {
        "members": {}, "comments": [], "share_links": [],
        "locks": {}, "reviews": []})
    # Lot wave27 (958-966) : clés ajoutées sans casser les magasins
    # existants (migration paresseuse, aucune donnée perdue).
    for key, default in (("workspaces", {}), ("tasks", []),
                         ("discussions", []), ("notifications", []),
                         ("validation_history", []),
                         # wave2-x12 (954-957) migration paresseuse.
                         ("conflicts", []), ("shared_versions", []),
                         ("shared_media", []),
                         ("shared_libraries", []),
                         # wave3-lot12 (932) invitations.
                         ("invitations", [])):
        if not isinstance(entry.get(key), type(default)):
            entry[key] = default
    return entry


def _notify(entry: dict, member_id, kind: str, text: str,
            ref_id=None) -> None:
    """Notification locale persistée (959) ; jamais de push inventé."""
    if not member_id:
        return
    entry["notifications"].append({
        "notification_id": _new_id("notif"), "member_id": member_id,
        "kind": kind, "text": text, "ref_id": ref_id,
        "read": False, "created_at": _now()})


def _workspace_view(entry: dict, workspace_id: str) -> dict:
    ws = entry["workspaces"].get(workspace_id) or {}
    return {"workspace_id": workspace_id,
            "name": ws.get("name") or workspace_id,
            "member_ids": sorted(ws.get("member_ids") or []),
            "created_at": ws.get("created_at")}


def _require_member(entry: dict, member_id) -> None:
    if member_id and entry["members"] and \
            member_id not in entry["members"]:
        raise ExtraToolError(
            "assignee_not_member",
            f"{member_id} n'est pas membre du projet : l'ajouter "
            "d'abord via yourcut.collab_member_update.")


def _task_view(task: dict) -> dict:
    due = task.get("due_at")
    overdue = bool(due and task.get("status") != "done"
                   and due < _now())
    return {**task, "overdue": overdue,
            "due_in_s": (due - _now()) if due else None}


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



# --- Lot wave2-x12 : 947-951, 954-957, 969 (aucun nouvel outil) ---

def _lock_scope(args) -> str:
    """Scope effectif : verrou typé clip/track/sequence (949-951)
    prioritaire sur le scope libre historique."""
    target_type, target_id = (args.get("target_type"),
                              args.get("target_id"))
    if target_type and target_type != "project":
        return f"{target_type}:{target_id}"
    if target_type == "project":
        return "project"
    return args.get("scope") or "project"


def _x12_bundle_doc(root: Path, project_id: str) -> dict:
    _bundle, doc = _find_bundle_local(Path(root), project_id)
    if doc is None:
        raise ExtraToolError(
            "project_not_found",
            f"Projet introuvable sur l'appareil : {project_id}.")
    return doc


def _validate_lock_target(root: Path, args) -> None:
    target_type, target_id = (args.get("target_type"),
                              args.get("target_id"))
    if target_type is None and target_id is None:
        return
    if target_type not in ("clip", "track", "sequence",
                           "project") or (
            target_type != "project" and not target_id):
        raise ExtraToolError(
            "invalid_argument",
            "target_type clip/track/sequence exige target_id "
            "(949-951).")
    if target_type == "project":
        return
    doc = _x12_bundle_doc(root, str(args["project_id"]))
    timelines = [t for t in doc.get("timelines") or []
                 if isinstance(t, dict)]
    if target_type == "sequence":
        found = any(t.get("id") == target_id for t in timelines)
    elif target_type == "clip":
        found = any(c.get("id") == target_id
                    for t in timelines
                    for c in t.get("clips") or []
                    if isinstance(c, dict))
    else:  # track
        found = any(c.get("track") == target_id
                    for t in timelines
                    for c in t.get("clips") or []
                    if isinstance(c, dict))
    if not found:
        raise ExtraToolError(
            "lock_target_not_found",
            f"{target_type} introuvable dans le projet : "
            f"{target_id} (verrou refusé, rien posé).")


def _validate_wave2x12_create(root: Path, args) -> None:
    kind = args["kind"]
    if kind == "conflict" and not args.get("field"):
        raise ExtraToolError(
            "invalid_argument",
            "field requis pour kind=conflict (954).")
    if kind in ("media_share", "library_share"):
        if not args.get("target_id"):
            raise ExtraToolError(
                "invalid_argument",
                f"target_id requis pour kind={kind} (956/957).")
        recipients = args.get("recipient_ids") or []
        if not recipients or not all(
                isinstance(r, str) and r for r in recipients):
            raise ExtraToolError(
                "invalid_argument",
                "recipient_ids : au moins un membre destinataire "
                "(956/957).")
        if args.get("role") not in (None, *_ROLES):
            raise ExtraToolError(
                "invalid_argument",
                "role : viewer, commenter, editor ou admin.")
        store = _load_store(Path(root))
        entry = _project_entry(store, str(args["project_id"]))
        for recipient in recipients:
            _require_member(entry, recipient)
    if kind == "media_share":
        doc = _x12_bundle_doc(root, str(args["project_id"]))
        if not any(a.get("id") == args["target_id"]
                   for a in doc.get("assets") or []
                   if isinstance(a, dict)):
            raise ExtraToolError(
                "asset_not_found",
                f"Média introuvable dans le projet : "
                f"{args['target_id']} (partage refusé).")


def _contributions(entry: dict) -> list:
    """947 : historique unifié, chaque entrée porte son auteur."""
    items = []
    for c in entry["comments"]:
        items.append({"kind": c.get("kind") or "comment",
                      "id": c.get("comment_id"),
                      "author_id": c.get("author_id"),
                      "title": (c.get("text") or "")[:120],
                      "created_at": c.get("created_at")})
    for r in entry["reviews"]:
        items.append({"kind": "review", "id": r.get("review_id"),
                      "author_id": r.get("author_id"),
                      "title": r.get("title"),
                      "created_at": r.get("created_at")})
    for t in entry["tasks"]:
        items.append({"kind": "task", "id": t.get("task_id"),
                      "author_id": t.get("author_id"),
                      "title": t.get("title"),
                      "created_at": t.get("created_at")})
    for v in entry["validation_history"]:
        items.append({"kind": "validation",
                      "id": v.get("validation_id"),
                      "author_id": v.get("decider_id"),
                      "title": v.get("title"),
                      "created_at": v.get("decided_at")})
    for key, kind, id_key in (
            ("shared_versions", "shared_version", "version_id"),
            ("shared_media", "media_share", "share_id"),
            ("shared_libraries", "library_share", "share_id"),
            ("conflicts", "conflict", "conflict_id")):
        for item in entry.get(key) or []:
            items.append({"kind": kind, "id": item.get(id_key),
                          "author_id": item.get("author_id"),
                          "title": item.get("title"),
                          "created_at": item.get("created_at")})
    items.sort(key=lambda i: i.get("created_at") or 0,
               reverse=True)
    return items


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
    if name in _WAVE12_TOOLS:
        return _validate_wave12(Path(root), name, args)
    clean = {k: v for k, v in args.items()
             if k != "approval_request_id"}
    if name in _COLLAB_TOOLS or name in _AUTO_TOOLS or name in (
            "yourcut.asset_deposit_list", "yourcut.asset_credit_get",
            "yourcut.asset_proof_get", "yourcut.stock_import_create"):
        _require_project(Path(root), str(args["project_id"]))
    if name in _AUTO_TOOLS:
        _validate_automation(name, args)
    if name == "yourcut.collab_member_update":
        if args["action"] == "upsert" and not args.get("role"):
            raise ExtraToolError(
                "invalid_argument",
                "role requis pour action=upsert (viewer, commenter, "
                "editor ou admin).")
        # wave3-lot12 (932/937-939) validation avant approbation.
        from yourcut.mcp.wave3_lot12 import (
            Lot12Error, METIERS, validate_email)
        if args.get("metier") is not None and \
                args["metier"] not in METIERS:
            raise ExtraToolError(
                "invalid_argument",
                "metier : monteur, coloriste, ingenieur_son, "
                "editeur, lecteur ou administrateur (937-939).")
        if args["action"] == "invite":
            if not args.get("role") or args["role"] == "admin":
                raise ExtraToolError(
                    "invalid_argument",
                    "role invitable requis : viewer, commenter "
                    "ou editor (admin = propriétaire, 932).")
            try:
                clean["email"] = validate_email(args.get("email"))
            except Lot12Error as exc:
                raise ExtraToolError(
                    exc.code, exc.message_fr) from None
            days = args.get("expires_in_days") or 7
            if isinstance(days, bool) or not isinstance(
                    days, int) or not 1 <= days <= 30:
                raise ExtraToolError(
                    "invalid_argument",
                    "expires_in_days 1..30 (932).")
        if args["action"] in ("invite_accept", "invite_decline"):
            if not args.get("invite_token"):
                raise ExtraToolError(
                    "invalid_argument",
                    "invite_token requis (932).")
            _check_invite_token(Path(root), args)
    if name == "yourcut.system_capability_list":
        for flag in ("include_hardware",
                     "include_separate_engines",
                     "include_compat_wave2_x16",
                     "include_compat_wave6",
                     "include_device_compat_wave6"):
            if flag in args and not isinstance(args[flag], bool):
                raise ExtraToolError(
                    "invalid_argument",
                    f"{flag} : booléen attendu.")
        if args.get("compat_input") is not None:
            from yourcut.mcp.compat_wave2_x16 import (
                compat_wave2_x16_report)
            try:
                compat_wave2_x16_report(args["compat_input"])
            except ValueError as exc:
                raise ExtraToolError(
                    "invalid_argument", str(exc)) from None
        if args.get("compat_wave6_input") is not None:
            from yourcut.mcp.compat_wave6 import (
                validate_compat_wave6_input)
            try:
                validate_compat_wave6_input(
                    args["compat_wave6_input"])
            except ValueError as exc:
                raise ExtraToolError(
                    "invalid_argument", str(exc)) from None
        if args.get("device_compat_input") is not None:
            from yourcut.mcp.device_compat_wave6 import (
                device_compat_wave6_report)
            try:
                device_compat_wave6_report(
                    args["device_compat_input"])
            except ValueError as exc:
                raise ExtraToolError(
                    "invalid_argument", str(exc)) from None
    if name == "yourcut.asset_deposit_list" and \
            args.get("preview") is not None:
        from yourcut.core.media_preview import validate_media_preview
        try:
            validate_media_preview(args["preview"], name="preview")
        except ValueError as exc:
            raise ExtraToolError("invalid_argument", str(exc)) from None
    if name == "yourcut.asset_proof_get" and \
            args.get("rights_check") is not None:
        _validate_rights_check(args["rights_check"])
    if name == "yourcut.comment_update":
        if args.get("notification_id"):
            pass  # marquage lu/non lu (959)
        elif not args.get("comment_id"):
            raise ExtraToolError(
                "invalid_argument",
                "Donne comment_id (commentaire) ou "
                "notification_id (notification à marquer lue).")
        elif all(args.get(k) is None for k in (
                "text", "resolved", "fields", "status")):
            raise ExtraToolError(
                "invalid_argument",
                "Rien à modifier : donne text, resolved, fields "
                "et/ou status.")
    if name == "yourcut.collab_review_decide":
        if (args.get("action") or "decide") == "resolve_conflict":
            if not args.get("conflict_id") or \
                    args.get("strategy") not in (
                        "mine", "theirs", "manual"):
                raise ExtraToolError(
                    "invalid_argument",
                    "conflict_id et strategy mine/theirs/manual "
                    "requis pour action=resolve_conflict (954).")
            if args["strategy"] == "manual" and not args.get(
                    "resolved_value"):
                raise ExtraToolError(
                    "invalid_argument",
                    "resolved_value requis si strategy=manual.")
        elif (args.get("action") or "decide") == "task_update":
            if not args.get("task_id"):
                raise ExtraToolError(
                    "invalid_argument",
                    "task_id requis pour action=task_update.")
            if all(args.get(k) is None for k in (
                    "status", "progress_percent", "assignee_id",
                    "due_at")):
                raise ExtraToolError(
                    "invalid_argument",
                    "Rien à mettre à jour : donne status, "
                    "progress_percent, assignee_id et/ou due_at.")
        elif not args.get("review_id") or not args.get("decision"):
            raise ExtraToolError(
                "invalid_argument",
                "review_id et decision requis pour "
                "action=decide.")
    if name == "yourcut.comment_list" and \
            args.get("view") == "notifications" and \
            not args.get("member_id"):
        raise ExtraToolError(
            "invalid_argument",
            "member_id requis pour view=notifications (959).")
    if name == "yourcut.system_capability_list" and \
            args.get("project_id"):
        _require_project(Path(root), str(args["project_id"]))
    if name == "yourcut.comment_create":
        if args.get("kind") not in (None, "comment",
                                    "production_note", "idea",
                                    "script", "storyboard",
                                    "character", "location",
                                    "resource", "task",
                                    "checklist", "cost",
                                    "ai_credit"):
            raise ExtraToolError(
                "invalid_argument",
                "kind : comment, production_note ou kind "
                "production lot 39.")
        if args.get("priority") not in (None, "basse", "normale",
                                        "haute"):
            raise ExtraToolError(
                "invalid_argument",
                "priority : basse, normale ou haute.")
        if args.get("annotation") is not None:  # 944
            from yourcut.mcp.wave3_lot12 import (
                Lot12Error, validate_annotation)
            try:
                clean["annotation"] = validate_annotation(
                    args["annotation"],
                    args.get("target_type"))
            except Lot12Error as exc:
                raise ExtraToolError(
                    exc.code, exc.message_fr) from None
            if not args.get("target_id"):
                raise ExtraToolError(
                    "invalid_argument",
                    "annotation image : target_id clip/asset "
                    "requis (944).")
    if name == "yourcut.comment_list" and args.get("kind") not in (
            None, "comment", "production_note", "idea", "script",
            "storyboard", "character", "location", "resource",
            "task", "checklist", "cost", "ai_credit"):
        raise ExtraToolError(
            "invalid_argument",
            "kind : comment, production_note ou kind production "
            "lot 39.")
    if name in ("yourcut.collab_lock_acquire",
                "yourcut.collab_lock_release"):
        _validate_lock_target(Path(root), args)
    if name == "yourcut.collab_review_create" and \
            args.get("kind") in ("conflict", "shared_version",
                                 "media_share", "library_share"):
        _validate_wave2x12_create(Path(root), args)
    if name == "yourcut.share_link_create":
        # B4/1077 : refus avant approbation, pour que ni la valeur
        # brute ni une durée invalide ne soient déposées/stockées.
        days = args.get("expires_in_days")
        if days is not None and (not isinstance(days, int)
                                 or isinstance(days, bool)
                                 or not 1 <= days <= 365):
            raise ExtraToolError(
                "invalid_argument",
                "expires_in_days : entier 1..365 requis (1077).")
        from yourcut.mcp.access_security_wave5 import (
            contains_raw_secret)
        if contains_raw_secret(args.get("label")):
            raise ExtraToolError(
                "invalid_argument",
                "label : valeur de secret refusée "
                "(jamais en clair).")
    if name == "yourcut.collab_lock_acquire":
        if args.get("persistent") is not None and not isinstance(
                args["persistent"], bool):
            raise ExtraToolError(
                "invalid_argument", "persistent : booléen requis.")
        if args.get("persistent") and \
                _lock_scope(args) != "project":
            raise ExtraToolError(
                "invalid_argument",
                "persistent=true exige scope=project (verrouillage "
                "du projet entier).")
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


def _invite_view(invite: dict) -> dict:
    status = invite.get("status") or "pending"
    if status == "pending" and \
            invite.get("expires_at", 0) <= _now():
        status = "expired"
    return {k: v for k, v in invite.items()
            if k != "token_sha256"} | {"status": status}


def _find_invite(entry: dict, member_id, token):
    digest = hashlib.sha256(
        str(token or "").encode()).hexdigest()
    return next((i for i in entry.get("invitations") or []
                 if i.get("member_id") == member_id
                 and i.get("token_sha256") == digest), None)


def _check_invite_token(root: Path, args) -> None:
    """932 : jeton vérifié AVANT approbation (hash seul,
    usage unique, expiration) — refus typé, rien consommé."""
    store = _load_store(Path(root))
    entry = _project_entry(store, str(args["project_id"]))
    invite = _find_invite(entry, args["member_id"],
                          args.get("invite_token"))
    if invite is None:
        raise ExtraToolError(
            "invite_token_invalid",
            "Jeton d'invitation inconnu pour ce membre (932).")
    view = _invite_view(invite)
    if view["status"] != "pending":
        raise ExtraToolError(
            "invite_not_pending",
            f"Invitation déjà {view['status']} : jeton à "
            "usage unique refusé (932).")


def _member_list(root, args):
    def fn(entry):
        members = [{"member_id": mid, **m}
                   for mid, m in sorted(entry["members"].items())]
        workspaces = [_workspace_view(entry, wid)
                      for wid in sorted(entry["workspaces"])]
        if args.get("workspace_id"):
            ws = _workspace_view(entry, args["workspace_id"])
            members = [m for m in members
                       if m["member_id"] in ws["member_ids"]]
            workspaces = [ws] if args["workspace_id"] in \
                entry["workspaces"] else []
        if args.get("include_permissions"):  # 969 + 937-939
            from yourcut.mcp.wave3_lot12 import (
                metier_permissions)
            for member in members:
                rank = _ROLE_RANK.get(member.get("role"), -1)
                member["permissions"] = [
                    perm for perm, needed in _PERMISSIONS.items()
                    if rank >= _ROLE_RANK[needed]]
                member["metier_permissions"] = \
                    metier_permissions(member.get("metier"))
        limit = int(args.get("limit") or 50)
        result = {"project_id": args["project_id"],
                  "members": members[:limit],
                  "total": len(members),
                  "workspaces": workspaces,
                  "locks": entry.get("locks", {})}
        if args.get("include_invitations"):  # 932
            result["invitations"] = [
                _invite_view(i) for i in reversed(
                    entry.get("invitations") or [])][:limit]
            result["note_fr"] = (
                "Invitations locales persistées, aucun envoi "
                "email/serveur (sent=false) ; jetons jamais "
                "listés, hash seul stocké.")
        return result, False
    return _collab(root, args, fn)


def _member_update(root, args):
    def fn(entry):
        mid = args["member_id"]
        wid = args.get("workspace_id")
        if args["action"] == "invite":  # 932
            token = secrets.token_urlsafe(24)
            invite = {
                "invite_id": _new_id("invite"),
                "member_id": mid, "email": args["email"],
                "role": args["role"],
                "metier": args.get("metier"),
                "status": "pending", "sent": False,
                "token_sha256": hashlib.sha256(
                    token.encode()).hexdigest(),
                "created_at": _now(),
                "expires_at": _now() + int(
                    args.get("expires_in_days") or 7) * 86400}
            entry["invitations"].append(invite)
            return {"project_id": args["project_id"],
                    **_invite_view(invite),
                    "invite_token": token,
                    "note_fr": "Invitation locale créée, "
                               "AUCUN envoi (sent=false) : "
                               "transmettre le jeton soi-même ; "
                               "seul son hash est stocké, usage "
                               "unique."}, True
        if args["action"] in ("invite_accept",
                              "invite_decline"):  # 932
            invite = _find_invite(entry, mid,
                                  args.get("invite_token"))
            if invite is None or _invite_view(
                    invite)["status"] != "pending":
                raise ExtraToolError(
                    "invite_not_pending",
                    "Invitation inconnue, expirée ou déjà "
                    "utilisée (932).")
            accepted = args["action"] == "invite_accept"
            invite["status"] = "accepted" if accepted \
                else "declined"
            invite["decided_at"] = _now()
            result = {"project_id": args["project_id"],
                      **_invite_view(invite)}
            if accepted:
                member = {"role": invite["role"],
                          "metier": invite.get("metier"),
                          "display_name": args.get(
                              "display_name"),
                          "updated_at": _now()}
                entry["members"][mid] = member
                result.update(member)
            return result, True
        if args["action"] == "remove":
            if wid:  # quitter l'espace seulement (958)
                ws = entry["workspaces"].get(wid)
                left = bool(ws and mid in (ws.get("member_ids")
                                           or []))
                if left:
                    ws["member_ids"].remove(mid)
                return {"project_id": args["project_id"],
                        "member_id": mid, "workspace_id": wid,
                        "left_workspace": left}, left
            existed = entry["members"].pop(mid, None) is not None
            for ws in entry["workspaces"].values():
                if mid in (ws.get("member_ids") or []):
                    ws["member_ids"].remove(mid)
            return {"project_id": args["project_id"], "member_id": mid,
                    "removed": existed}, existed
        previous = entry["members"].get(mid) or {}
        member = {"role": args["role"],
                  # 937-939 : métier posé ou conservé.
                  "metier": args.get("metier")
                  or previous.get("metier"),
                  "display_name": args.get("display_name"),
                  "updated_at": _now()}
        entry["members"][mid] = member
        result = {"project_id": args["project_id"],
                  "member_id": mid, **member}
        if wid:  # rejoindre/créer l'espace commun (958)
            ws = entry["workspaces"].setdefault(wid, {
                "name": args.get("workspace_name") or wid,
                "member_ids": [], "created_at": _now()})
            if args.get("workspace_name"):
                ws["name"] = args["workspace_name"]
            if mid not in ws["member_ids"]:
                ws["member_ids"].append(mid)
            result["workspace"] = _workspace_view(entry, wid)
        return result, True
    return _collab(root, args, fn)


def _permission_check(root, args):
    def fn(entry):
        member = entry["members"].get(args["member_id"])
        role = member["role"] if member else None
        needed = _PERMISSIONS[args["permission"]]
        member_allowed = role is not None and \
            _ROLE_RANK[role] >= _ROLE_RANK[needed]
        result = {"project_id": args["project_id"],
                  "member_id": args["member_id"], "role": role,
                  "permission": args["permission"],
                  "member_allowed": member_allowed}
        allowed = member_allowed
        if args.get("workspace_id"):  # 958/968
            ws = entry["workspaces"].get(args["workspace_id"])
            in_ws = bool(ws and args["member_id"] in
                         (ws.get("member_ids") or []))
            result["workspace_id"] = args["workspace_id"]
            result["workspace_member"] = in_ws
            allowed = allowed and in_ws
        if args.get("share_token"):  # 968 : hash, expiry, révocation
            digest = hashlib.sha256(
                str(args["share_token"]).encode()).hexdigest()
            share = next((s for s in entry["share_links"]
                          if s.get("token_sha256") == digest), None)
            if share is None:
                link = {"valid": False, "reason": "token_unknown"}
            elif share.get("revoked"):
                link = {"valid": False, "reason": "revoked",
                        "share_id": share["share_id"]}
            elif share.get("expires_at", 0) <= _now():
                link = {"valid": False, "reason": "expired",
                        "share_id": share["share_id"]}
            else:
                link = {"valid": True, "share_id": share["share_id"],
                        "role": share["role"],
                        "expires_at": share["expires_at"]}
            result["share_link"] = link
            link_allowed = bool(link["valid"] and
                                _ROLE_RANK[link["role"]] >=
                                _ROLE_RANK[needed])
            result["share_link_allowed"] = link_allowed
            allowed = allowed or link_allowed
        if args.get("metier_permission"):  # 937/938/939
            from yourcut.mcp.wave3_lot12 import metier_can
            metier = (member or {}).get("metier")
            result["metier"] = metier
            result["metier_permission"] = \
                args["metier_permission"]
            result["metier_allowed"] = metier_can(
                metier, args["metier_permission"])
        result["allowed"] = allowed
        return result, False
    return _collab(root, args, fn)


def _comment_create(root, args):
    def fn(entry):
        thread = None
        if args.get("thread_id"):  # 960 : poster dans une discussion
            thread = next((d for d in entry["discussions"]
                           if d["thread_id"] == args["thread_id"]),
                          None)
            if thread is None:
                raise ExtraToolError(
                    "discussion_not_found",
                    f"Discussion introuvable : {args['thread_id']}")
        elif args.get("discussion_title"):  # 960 : ouvrir
            thread = {"thread_id": _new_id("thread"),
                      "title": args["discussion_title"],
                      "workspace_id": args.get("workspace_id"),
                      "created_by": args["author_id"],
                      "participants": [args["author_id"]],
                      "created_at": _now(), "last_at": _now()}
            entry["discussions"].append(thread)
        comment = {
            "comment_id": _new_id("comment"),
            "kind": args.get("kind") or "comment",
            "category": args.get("category"),
            "priority": args.get("priority") or "normale",
            "author_id": args["author_id"], "text": args["text"],
            "target_type": args.get("target_type") or "project",
            "target_id": args.get("target_id"),
            "at_ms": args.get("at_ms"), "resolved": False,
            # 944 : annotation image validée avant approbation.
            "annotation": args.get("annotation"),
            "thread_id": thread["thread_id"] if thread else None,
            "workspace_id": args.get("workspace_id") or
            (thread or {}).get("workspace_id"),
            "created_at": _now(), "updated_at": _now()}
        entry["comments"].append(comment)
        if thread is not None:
            thread["last_at"] = _now()
            for participant in list(thread["participants"]):
                if participant != args["author_id"]:
                    _notify(entry, participant, "discussion",
                            f"Nouveau message dans « "
                            f"{thread['title']} »",
                            thread["thread_id"])
            if args["author_id"] not in thread["participants"]:
                thread["participants"].append(args["author_id"])
        return {"project_id": args["project_id"], **comment,
                "discussion": thread}, True
    return _collab(root, args, fn)


def _comment_list(root, args):
    view = args.get("view") or "comments"
    limit = int(args.get("limit") or 50)

    def fn(entry):
        base = {"project_id": args["project_id"], "view": view}
        wid = args.get("workspace_id")
        if view == "comments":
            items = list(reversed(entry["comments"]))
            if args.get("resolved") is not None:
                items = [c for c in items
                         if c["resolved"] is bool(args["resolved"])]
            if wid:
                items = [c for c in items
                         if c.get("workspace_id") == wid]
            if args.get("kind") is not None:
                items = [c for c in items
                         if c.get("kind", "comment")
                         == args["kind"]]
            return {**base, "comments": items[:limit],
                    "total": len(items)}, False
        if view == "annotations":  # 944
            items = [c for c in reversed(entry["comments"])
                     if c.get("annotation")]
            if args.get("resolved") is not None:
                items = [c for c in items
                         if c["resolved"] is bool(
                             args["resolved"])]
            return {**base, "items": items[:limit],
                    "total": len(items),
                    "note_fr": "Annotations sur l'image "
                               "(rectangle normalisé) "
                               "persistées localement."}, False
        if view == "workspaces":  # 958
            items = [_workspace_view(entry, w)
                     for w in sorted(entry["workspaces"])]
            return {**base, "items": items[:limit],
                    "total": len(items)}, False
        if view == "discussions":  # 960
            items = []
            for thread in reversed(entry["discussions"]):
                if wid and thread.get("workspace_id") != wid:
                    continue
                msgs = [c for c in entry["comments"]
                        if c.get("thread_id") ==
                        thread["thread_id"]]
                items.append({**thread,
                              "message_count": len(msgs),
                              "messages": msgs[-limit:]})
            return {**base, "items": items[:limit],
                    "total": len(items)}, False
        if view in ("tasks", "deadlines", "progress"):
            tasks = [_task_view(t) for t in entry["tasks"]
                     if not wid or t.get("workspace_id") == wid]
            if view == "progress":  # 963
                done = [t for t in tasks if t["status"] == "done"]
                by_assignee = {}
                for task in tasks:
                    bucket = by_assignee.setdefault(
                        task.get("assignee_id") or "non_assigné",
                        {"total": 0, "done": 0, "overdue": 0})
                    bucket["total"] += 1
                    bucket["done"] += task["status"] == "done"
                    bucket["overdue"] += bool(task["overdue"])
                return {**base, "total": len(tasks),
                        "done": len(done),
                        "percent_done": round(
                            100 * len(done) / len(tasks), 1)
                        if tasks else 0.0,
                        "average_progress_percent": round(
                            sum(t.get("progress_percent") or 0
                                for t in tasks) / len(tasks), 1)
                        if tasks else 0.0,
                        "overdue": sum(bool(t["overdue"])
                                       for t in tasks),
                        "by_assignee": by_assignee,
                        "by_status": {
                            s: sum(t["status"] == s for t in tasks)
                            for s in ("todo", "in_progress",
                                      "blocked", "done")}}, False
            if args.get("member_id"):
                tasks = [t for t in tasks
                         if t.get("assignee_id") ==
                         args["member_id"]]
            if args.get("status"):
                tasks = [t for t in tasks
                         if t["status"] == args["status"]]
            if view == "deadlines":  # 964 : triés, retards d'abord
                dated = [t for t in tasks if t.get("due_at")]
                dated.sort(key=lambda t: t["due_at"])
                reviews = [{**r, "kind": "review",
                            "overdue": bool(
                                r.get("due_at") and
                                r["status"] == "pending" and
                                r["due_at"] < _now()),
                            "due_in_s": (r["due_at"] - _now())
                            if r.get("due_at") else None}
                           for r in entry["reviews"]
                           if r.get("due_at")]
                items = sorted(dated + reviews,
                               key=lambda t: t["due_at"])
                return {**base, "items": items[:limit],
                        "total": len(items),
                        "overdue": sum(bool(i["overdue"])
                                       for i in items)}, False
            return {**base, "items": tasks[:limit],
                    "total": len(tasks)}, False
        if view == "notifications":  # 959
            items = [n for n in reversed(entry["notifications"])
                     if n["member_id"] == args["member_id"]]
            if args.get("unread_only"):
                items = [n for n in items if not n["read"]]
            return {**base, "items": items[:limit],
                    "total": len(items),
                    "unread": sum(not n["read"] for n in items),
                    "note_fr": "Notifications locales persistées "
                               "sur l'appareil ; aucun push/email "
                               "sans serveur Quantum."}, False
        if view == "contributions":  # 947
            items = _contributions(entry)
            if args.get("member_id"):
                items = [i for i in items
                         if i["author_id"] == args["member_id"]]
            return {**base, "items": items[:limit],
                    "total": len(items),
                    "note_fr": "Historique local du magasin "
                               "collaboration de l'appareil ; "
                               "pas de sync multi-comptes."}, False
        if view == "authors":  # 948
            counts, last = {}, {}
            for item in _contributions(entry):
                author = item["author_id"]
                if not author:
                    continue
                counts[author] = counts.get(author, 0) + 1
                last[author] = max(last.get(author) or 0,
                                   item.get("created_at") or 0)
            items = []
            for author in sorted(set(counts)
                                 | set(entry["members"])):
                member = entry["members"].get(author) or {}
                items.append({
                    "author_id": author,
                    "display_name": member.get("display_name"),
                    "role": member.get("role"),
                    "contributions": counts.get(author, 0),
                    "last_activity_at": last.get(author)})
            items.sort(key=lambda a: -a["contributions"])
            return {**base, "items": items[:limit],
                    "total": len(items)}, False
        if view == "versions":  # 955
            items = list(reversed(entry["shared_versions"]))
            return {**base, "items": items[:limit],
                    "total": len(items)}, False
        if view == "shares":  # 956/957
            items = sorted(
                list(entry["shared_media"])
                + list(entry["shared_libraries"]),
                key=lambda i: i.get("created_at") or 0,
                reverse=True)
            return {**base, "items": items[:limit],
                    "total": len(items),
                    "note_fr": "Partages locaux persistés "
                               "(droits par membre) ; aucun "
                               "transfert serveur sans backend "
                               "Quantum."}, False
        if view == "conflicts":  # 954
            items = list(reversed(entry["conflicts"]))
            if args.get("status"):
                items = [i for i in items
                         if i["status"] == args["status"]]
            return {**base, "items": items[:limit],
                    "total": len(items)}, False
        if view == "validations":  # 966 append-only
            items = list(reversed(entry["validation_history"]))
            return {**base, "items": items[:limit],
                    "total": len(items)}, False
        # reviews (965)
        items = list(reversed(entry["reviews"]))
        if args.get("status"):
            items = [r for r in items
                     if r["status"] == args["status"]]
        if wid:
            items = [r for r in items
                     if r.get("workspace_id") == wid]
        return {**base, "items": items[:limit],
                "total": len(items)}, False
    return _collab(root, args, fn)


def _comment_update(root, args):
    def fn(entry):
        if args.get("notification_id"):  # 959 marquer lu/non lu
            for notif in entry["notifications"]:
                if notif["notification_id"] == \
                        args["notification_id"]:
                    notif["read"] = bool(args.get("read", True))
                    return {"project_id": args["project_id"],
                            **notif}, True
            raise ExtraToolError(
                "notification_not_found",
                "Notification introuvable : "
                f"{args['notification_id']}")
        for comment in entry["comments"]:
            if comment["comment_id"] == args.get("comment_id"):
                if args.get("text") is not None:
                    comment["text"] = args["text"]
                if args.get("resolved") is not None:
                    comment["resolved"] = bool(args["resolved"])
                comment["updated_at"] = _now()
                return {"project_id": args["project_id"],
                        **comment}, True
        raise ExtraToolError(
            "comment_not_found",
            f"Commentaire introuvable : {args.get('comment_id')}")
    return _collab(root, args, fn)


def _share_create(root, args):
    # 1076/1077 wave6 : durée validée côté serveur (0 ne devient
    # plus 30 en silence, perpétuel impossible) et étiquette sans
    # valeur de secret en clair (1071).
    days = args.get("expires_in_days")
    if days is not None and (not isinstance(days, int)
                             or isinstance(days, bool)
                             or not 1 <= days <= 365):
        raise ExtraToolError(
            "invalid_argument",
            "expires_in_days : entier 1..365 requis (1077).")
    from yourcut.mcp.access_security_wave5 import (
        contains_raw_secret, mask_secret_text)
    if contains_raw_secret(args.get("label")):
        raise ExtraToolError(
            "invalid_argument",
            "label : valeur de secret refusée (jamais en clair).")
    token = secrets.token_urlsafe(24)
    manifest = None
    if args.get("include_bundle_manifest"):  # 931
        from yourcut.mcp.wave3_lot12 import (
            Lot12Error, bundle_manifest)
        bundle, _doc = _find_bundle_local(
            Path(root), str(args["project_id"]))
        if bundle is None:
            raise ExtraToolError(
                "project_not_found",
                f"Projet introuvable : {args['project_id']}.")
        try:
            manifest = bundle_manifest(bundle)
        except Lot12Error as exc:
            raise ExtraToolError(
                exc.code, exc.message_fr) from None

    def fn(entry):
        share = {
            "share_id": _new_id("share"), "role": args["role"],
            "label": args.get("label"),
            "token_sha256": hashlib.sha256(
                token.encode()).hexdigest(),
            "created_at": _now(),
            "expires_at": _now() + int(
                args.get("expires_in_days")
                if args.get("expires_in_days") is not None
                else 30) * 86400,
            "revoked": False, "sent": False,
            "bundle_manifest": manifest}
        entry["share_links"].append(share)
        result = {"project_id": args["project_id"],
                  "share_id": share["share_id"],
                  "role": share["role"],
                  "label": mask_secret_text(share["label"]),
                  "expires_at": share["expires_at"],
                  "token": token, "public_url": None,
                  "sent": False,
                  "note_fr": "Partage local seulement : aucun "
                             "serveur public, pas d'URL, rien "
                             "envoyé (sent=false). Le jeton "
                             "n'est montré qu'ici, seul son "
                             "hash est stocké."}
        if manifest is not None:
            result["bundle_manifest"] = manifest
        return result, True
    return _collab(root, args, fn)


def _share_list(root, args):
    # 1076/1077 : statut d'expiration mesuré + verdict jeton.
    # B3 (wave6) : horloge serveur seule — un now_epoch fourni par
    # l'appelant est refusé (aussi hors schéma MCP, en défense),
    # sinon un lien expiré pouvait paraître actif.
    if "now_epoch" in args:
        raise ExtraToolError(
            "invalid_argument",
            "now_epoch refusé : l'expiration est mesurée à "
            "l'horloge serveur seulement (1076/1077).")
    import hmac as _hmac
    from yourcut.mcp.access_security_wave5 import mask_secret_text

    def fn(entry):
        now = _now()
        items = []
        for s in reversed(entry["share_links"]):
            item = {k: v for k, v in s.items()
                    if k != "token_sha256"}
            # B4 : label hérité d'allure secret jamais réémis brut.
            item["label"] = mask_secret_text(item.get("label"))
            expires = int(s.get("expires_at") or 0)
            item["status"] = ("revoked" if s.get("revoked")
                              else "expired" if expires <= now
                              else "active")
            item["remaining_seconds"] = max(0, expires - now)
            items.append(item)
        limit = int(args.get("limit") or 50)
        counts = {status: sum(1 for i in items
                               if i["status"] == status)
                  for status in ("active", "expired", "revoked")}
        result = {"project_id": args["project_id"],
                  "feature_ids": [1076, 1077],
                  "share_links": items[:limit],
                  "total": len(items), "counts": counts,
                  "public_url": None, "sent": False}
        share_id = args.get("share_id")
        if share_id:
            share = next((s for s in entry["share_links"]
                          if s["share_id"] == share_id), None)
            token = args.get("token") or ""
            if share is None:
                verdict = {"allowed": False, "reason": "not_found",
                           "role": None}
            elif share.get("revoked"):
                verdict = {"allowed": False, "reason": "revoked",
                           "role": share["role"]}
            elif int(share.get("expires_at") or 0) <= now:
                verdict = {"allowed": False, "reason": "expired",
                           "role": share["role"]}
            elif not _hmac.compare_digest(
                    hashlib.sha256(token.encode()).hexdigest(),
                    share["token_sha256"]):
                verdict = {"allowed": False,
                           "reason": "token_mismatch",
                           "role": share["role"]}
            else:
                verdict = {"allowed": True, "reason": "ok",
                           "role": share["role"]}
            result["verdict"] = verdict
        return result, False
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
    scope = _lock_scope(args)  # 949-951 verrous typés

    def fn(entry):
        current = entry["locks"].get(scope)
        persistent = bool(args.get("persistent"))
        alive = current and (current.get("persistent")
                             or current["expires_at"] > _now())
        if alive and current["holder_id"] != args["holder_id"]:
            raise ExtraToolError(
                "lock_held",
                f"Verrou « {scope} » déjà tenu par "
                f"{current['holder_id']}"
                + (" (verrou projet persistant)."
                   if current.get("persistent") else
                   f" jusqu'à {current['expires_at']} (epoch)."))
        lock = {"holder_id": args["holder_id"], "scope": scope,
                "target_type": args.get("target_type"),
                "target_id": args.get("target_id"),
                "acquired_at": _now(),
                "persistent": persistent,
                "reason": args.get("reason"),
                "expires_at": (None if persistent else
                               _now() + int(args.get("ttl_s")
                                            or 3600))}
        entry["locks"][scope] = lock
        return {"project_id": args["project_id"], **lock}, True
    return _collab(root, args, fn)


def _lock_release(root, args):
    scope = _lock_scope(args)  # 949-951 verrous typés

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


def _review_create(root, args):  # + wave2-x12 kinds 954-957
    def fn(entry):
        kind = args.get("kind") or "review"
        severity = args.get("severity") or (
            "major" if kind == "qa_correction" else "minor")
        if kind in ("conflict", "shared_version", "media_share",
                    "library_share"):  # wave2-x12 954-957
            base = {"kind": kind, "author_id": args["author_id"],
                    "title": args["title"],
                    "description": args.get("description"),
                    "created_at": _now()}
            if kind == "conflict":  # 954
                item = {**base, "conflict_id": _new_id("conflict"),
                        "field": args.get("field"),
                        "local_value": args.get("local_value"),
                        "remote_value": args.get("remote_value"),
                        "status": "open", "strategy": None,
                        "resolved_value": None,
                        "resolved_by": None, "resolved_at": None}
                entry["conflicts"].append(item)
            elif kind == "shared_version":  # 955
                item = {**base, "version_id": _new_id("version"),
                        "revision": args.get("expected_revision"),
                        "status": "shared"}
                entry["shared_versions"].append(item)
            else:  # 956 media / 957 bibliothèque
                item = {**base, "share_id": _new_id("share"),
                        "target_id": args.get("target_id"),
                        "item_ids": list(args.get("item_ids")
                                         or []),
                        "recipient_ids": list(
                            args.get("recipient_ids") or []),
                        "role": args.get("role") or "viewer",
                        "status": "shared_local"}
                entry["shared_media" if kind == "media_share"
                      else "shared_libraries"].append(item)
                for recipient in item["recipient_ids"]:
                    if recipient != args["author_id"]:
                        _notify(entry, recipient, kind,
                                f"Partage : « {args['title']} »",
                                item["share_id"])
            return {"project_id": args["project_id"], **item,
                    "note_fr": "Persisté dans le magasin local "
                               "de l'appareil ; sync/transfert "
                               "serveur non branchés."}, True
        if (args.get("kind") or "review") == "task":  # 961/962/964
            _require_member(entry, args.get("assignee_id"))
            task = {"task_id": _new_id("task"),
                    "title": args["title"],
                    "description": args.get("description"),
                    "author_id": args["author_id"],
                    "assignee_id": args.get("assignee_id"),
                    "status": "todo", "progress_percent": 0,
                    "priority": args.get("priority") or "normal",
                    "due_at": args.get("due_at"),
                    "workspace_id": args.get("workspace_id"),
                    "created_at": _now(), "updated_at": _now(),
                    "completed_at": None}
            entry["tasks"].append(task)
            if task["assignee_id"] and \
                    task["assignee_id"] != args["author_id"]:
                _notify(entry, task["assignee_id"], "task_assigned",
                        f"Tâche assignée : « {task['title']} »",
                        task["task_id"])
            return {"project_id": args["project_id"],
                    "kind": "task", **_task_view(task)}, True
        reviewers = [str(r) for r in (args.get("reviewers") or [])]
        for reviewer in reviewers:
            _require_member(entry, reviewer)
        review = {"review_id": _new_id("review"),
                  "author_id": args["author_id"],
                  "title": args["title"], "kind": kind,
                  "severity": severity,
                  "correction": args.get("correction"),
                  # 1258 : correction importante = rien ne s'applique
                  # avant décision humaine approuvée hors MCP.
                  "human_validation_required": severity == "major",
                  "applied": False,
                  "description": args.get("description"),
                  "reviewers": reviewers,
                  "due_at": args.get("due_at"),
                  "workspace_id": args.get("workspace_id"),
                  "status": "pending", "decision": None,
                  "decider_id": None, "note": None,
                  "created_at": _now(), "decided_at": None}
        entry["reviews"].append(review)
        for reviewer in reviewers:
            if reviewer != args["author_id"]:
                _notify(entry, reviewer, "review_requested",
                        f"Révision demandée : « {review['title']} »",
                        review["review_id"])
        return {"project_id": args["project_id"], "kind": "review",
                **review}, True
    return _collab(root, args, fn)


def _review_decide(root, args):
    def fn(entry):
        if (args.get("action") or "decide") == \
                "resolve_conflict":  # 954
            for conflict in entry["conflicts"]:
                if conflict["conflict_id"] != args["conflict_id"]:
                    continue
                if conflict["status"] != "open":
                    raise ExtraToolError(
                        "conflict_already_resolved",
                        "Conflit déjà résolu par "
                        f"{conflict.get('resolved_by')}.")
                strategy = args["strategy"]
                conflict.update(
                    status="resolved", strategy=strategy,
                    resolved_value=(
                        conflict.get("local_value")
                        if strategy == "mine" else
                        conflict.get("remote_value")
                        if strategy == "theirs" else
                        args.get("resolved_value")),
                    resolved_by=args["decider_id"],
                    resolved_at=_now())
                entry["validation_history"].append({
                    "validation_id": _new_id("validation"),
                    "review_id": conflict["conflict_id"],
                    "title": conflict["title"],
                    "author_id": conflict["author_id"],
                    "decider_id": args["decider_id"],
                    "decision": f"conflict_{strategy}",
                    "note": args.get("note"),
                    "workspace_id": None,
                    "decided_at": conflict["resolved_at"]})
                if conflict["author_id"] != args["decider_id"]:
                    _notify(entry, conflict["author_id"],
                            "conflict_resolved",
                            f"Conflit « {conflict['title']} » "
                            "résolu.", conflict["conflict_id"])
                return {"project_id": args["project_id"],
                        **conflict}, True
            raise ExtraToolError(
                "conflict_not_found",
                f"Conflit introuvable : {args['conflict_id']}")
        if (args.get("action") or "decide") == "task_update":
            for task in entry["tasks"]:  # 962/963/964
                if task["task_id"] != args["task_id"]:
                    continue
                _require_member(entry, args.get("assignee_id"))
                previous_assignee = task.get("assignee_id")
                if args.get("status") is not None:
                    task["status"] = args["status"]
                    if args["status"] == "done":
                        task["progress_percent"] = 100
                        task["completed_at"] = _now()
                    elif task.get("completed_at"):
                        task["completed_at"] = None
                if args.get("progress_percent") is not None:
                    task["progress_percent"] = int(
                        args["progress_percent"])
                    if task["progress_percent"] == 100 and \
                            task["status"] != "done":
                        task["status"] = "done"
                        task["completed_at"] = _now()
                if args.get("assignee_id") is not None:
                    task["assignee_id"] = args["assignee_id"]
                    if args["assignee_id"] != previous_assignee:
                        _notify(entry, args["assignee_id"],
                                "task_assigned",
                                f"Tâche réassignée : « "
                                f"{task['title']} »",
                                task["task_id"])
                if args.get("due_at") is not None:
                    task["due_at"] = int(args["due_at"])
                task["updated_at"] = _now()
                if task["status"] == "done" and \
                        task["author_id"] != args["decider_id"]:
                    _notify(entry, task["author_id"], "task_done",
                            f"Tâche terminée : « {task['title']} »",
                            task["task_id"])
                return {"project_id": args["project_id"],
                        "kind": "task", **_task_view(task)}, True
            raise ExtraToolError(
                "task_not_found",
                f"Tâche introuvable : {args['task_id']}")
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
                # 966 : historique append-only, jamais réécrit.
                entry["validation_history"].append({
                    "validation_id": _new_id("validation"),
                    "review_id": review["review_id"],
                    "title": review["title"],
                    "author_id": review["author_id"],
                    "decider_id": args["decider_id"],
                    "decision": args["decision"],
                    "note": args.get("note"),
                    "workspace_id": review.get("workspace_id"),
                    "decided_at": review["decided_at"]})
                if review["author_id"] != args["decider_id"]:
                    _notify(entry, review["author_id"],
                            "review_decided",
                            f"Révision « {review['title']} » : "
                            f"{args['decision']}",
                            review["review_id"])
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
    from yourcut.mcp.external_engines import detect
    result = {"packages": packages[:limit],
              "community_installed": installed[:limit],
              "total": len(packages) + len(installed),
              # Lot wave41 (290/291) : natif seulement via hôte
              # séparé sandboxé présent+prouvé, absent = non promu.
              "external_engines": [detect(290), detect(291)],
              "note_fr": "Aucun plugin tiers binaire n'est chargé "
                         "ni exécuté (.aex/.vst/.vst3/.ofx refusés) ; "
                         "lot wave2-z14 : seuls les effets "
                         "déclaratifs fermés d'un manifeste importé "
                         "validé s'exécutent localement, mesurés."}
    # Lot wave2-z14 (62/290/291) : plugins déclaratifs du projet +
    # exécution fermée mesurée, manifeste relu confiné + hash vérifié.
    run = args.get("declarative_run")
    project_id = args.get("project_id")
    if run is not None and not project_id:
        raise ExtraToolError(
            "invalid_argument",
            "declarative_run exige project_id (plugin importé du "
            "projet via asset_import kind=plugin).")
    if project_id:
        from yourcut.mcp.declarative_plugin_host_z14 import (
            DeclarativePluginError, manifest_summary, run_effect)
        from yourcut.mcp.registry_tools import (
            CanonicalToolError, _find_bundle, _resolve_asset)
        try:
            bundle, doc = _find_bundle(Path(root), project_id)
        except CanonicalToolError as exc:
            raise ExtraToolError(exc.code, exc.message_fr) from None
        project_plugins = []
        manifests = {}
        for entry in doc.get("assets") or []:
            if not isinstance(entry, dict) or entry.get(
                    "kind") != "plugin":
                continue
            try:
                _asset, _rel, stored = _resolve_asset(
                    bundle, doc, entry.get("id"), ("plugin",))
                manifest_doc = json.loads(stored.read_text(
                    encoding="utf-8"))
                summary = manifest_summary(manifest_doc)
            except (CanonicalToolError, OSError, ValueError,
                    DeclarativePluginError) as exc:
                raise ExtraToolError(
                    "invalid_argument",
                    f"Plugin importé {entry.get('id')} illisible "
                    f"ou invalide : {exc}") from None
            manifests[entry["id"]] = manifest_doc
            project_plugins.append(
                {"asset_id": entry["id"], **summary})
        result["project_plugins"] = project_plugins[:limit]
        if run is not None:
            if not isinstance(run, dict) or run.get(
                    "asset_id") not in manifests:
                raise ExtraToolError(
                    "invalid_argument",
                    "declarative_run.asset_id : plugin déclaratif "
                    "importé du projet requis (voir "
                    "project_plugins).")
            try:
                result["declarative_run"] = run_effect(
                    manifests[run["asset_id"]], run)
            except DeclarativePluginError as exc:
                raise ExtraToolError(
                    "invalid_argument", str(exc)) from None
    if args.get("manifest") is not None:  # 1021/1022 wave2-y03
        from yourcut.mcp.wave2_y03 import validate_plugin_manifest
        result["manifest_validation"] = validate_plugin_manifest(
            args["manifest"])
    return result


def _hardware_report() -> dict:
    """Détection réelle, lecture seule, de CETTE machine (lot wave23).

    1101 cartes d'acquisition / 1102 caméras pro : nœuds vidéo
    Linux (/dev/video*, nom sysfs) — un nœud ne dit pas si c'est
    une carte HDMI/SDI, une caméra pro ou une webcam, donc
    classification honnête ``detected_unclassified`` et
    compatibilité jamais déclarée prouvée sans capture réelle.
    1103 micros USB / 1104 interfaces audio : cartes ALSA
    (/proc/asound/cards) — même limite, micro USB et interface
    multi-entrées ne se distinguent pas de façon fiable ici.
    1107 NVIDIA / 1109 Intel : sonde d'encodage réelle NVENC/QSV
    (encoder_report, 3 frames) ; listé par ffmpeg != utilisable.
    1110 ARM64 : architecture du processus en cours seulement.
    Aucun numéro de série, aucun chemin d'appareil exposé.
    """
    system = platform.system()
    machine = platform.machine()
    is_arm64 = machine.lower() in ("aarch64", "arm64")
    video_nodes, audio_cards = [], []
    detection = "linux_sysfs" if system == "Linux" else "unavailable"
    if system == "Linux":
        for node in sorted(Path("/dev").glob("video[0-9]*")):
            name = None
            sysfs = Path("/sys/class/video4linux") / node.name / "name"
            try:
                name = sysfs.read_text(encoding="utf-8").strip()[:120] \
                    or None
            except OSError:
                name = None
            video_nodes.append({"node": node.name, "name": name})
        try:
            cards = Path("/proc/asound/cards").read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            cards = ""
        for line in cards.splitlines():
            # " 0 [PCH            ]: HDA-Intel - ..." (nom court seul)
            match = re.match(r"\s*\d+\s+\[([^\]]+)\]:\s*(.*)", line)
            if match:
                label = (match.group(1).strip() + " " +
                         match.group(2).strip())[:160]
                audio_cards.append({
                    "name": label,
                    "usb": "usb" in label.lower()})
    def _capture_status(found):
        if detection == "unavailable":
            return "detection_unavailable"
        return "detected_unclassified" if found \
            else "none_detected_on_this_machine"
    gpu = {"nvidia": {"status": "not_proven", "encoders": []},
           "intel": {"status": "not_proven", "encoders": []}}
    if shutil.which("ffmpeg"):
        try:
            # Sonde des seuls encodeurs matériels NVENC/QSV :
            # encoder_report sonderait aussi le logiciel (lent,
            # hors sujet ici) ; listé != utilisable, d'où la sonde.
            from yourcut.engines.ffmpeg.encoders import (
                available_encoders, probe_usable)
            listed = available_encoders()
            rows = []
            for name in ("h264_nvenc", "hevc_nvenc", "av1_nvenc",
                         "h264_qsv", "hevc_qsv", "av1_qsv"):
                if name in listed:
                    usable, reason = probe_usable(name)
                else:
                    usable, reason = False, \
                        "non listé par ffmpeg -encoders"
                rows.append({"encoder": name, "hardware": True,
                             "listed": name in listed,
                             "usable": bool(usable),
                             "reason": "" if usable else reason})
            report = {"families": {"hardware": rows}}
            for rows in report["families"].values():
                for row in rows:
                    vendor = ("nvidia" if row["encoder"].endswith(
                        "_nvenc") else "intel" if row["encoder"].endswith(
                        "_qsv") else None)
                    if vendor:
                        gpu[vendor]["encoders"].append(row)
                        if row["usable"]:
                            gpu[vendor]["status"] = "encode_proven"
        except Exception as exc:  # sonde impossible = dit, pas inventé
            for vendor in gpu.values():
                vendor["status"] = "probe_unavailable"
                vendor["reason"] = type(exc).__name__
    else:
        for vendor in gpu.values():
            vendor["status"] = "probe_unavailable"
            vendor["reason"] = "ffmpeg absent"
    return {
        "machine": {"system": system, "architecture": machine,
                    "is_arm64": is_arm64,
                    "arm64_status": ("running_on_arm64" if is_arm64
                                     else "not_arm64_machine"),
                    "note_fr": "Architecture du processus en cours ; "
                               "ne prouve ni ne réfute la "
                               "compatibilité ARM64 d'autres "
                               "machines ou paquets."},
        "capture_video": {
            "ids": [1101, 1102], "detection": detection,
            "status": _capture_status(video_nodes),
            "devices": video_nodes[:32],
            "compatibility_proven": False,
            "note_fr": "Un nœud vidéo détecté ne distingue pas "
                       "carte d'acquisition, caméra pro et webcam "
                       "et ne prouve ni capture, ni latence, ni "
                       "synchro : preuve = capture réelle."},
        "capture_audio": {
            "ids": [1103, 1104], "detection": detection,
            "status": _capture_status(audio_cards),
            "devices": audio_cards[:32],
            "compatibility_proven": False,
            "note_fr": "Une carte audio détectée ne distingue pas "
                       "micro USB et interface multi-entrées et ne "
                       "prouve ni enregistrement, ni canaux, ni "
                       "latence : preuve = enregistrement réel."},
        "gpu": {"ids": {"nvidia": 1107, "intel": 1109}, **gpu,
                "note_fr": "encode_proven seulement si la sonde "
                           "NVENC/QSV a réellement encodé ; "
                           "not_proven ne veut pas dire GPU absent."},
    }
def _proc_cpu_times() -> dict:
    """Temps CPU /proc/stat (jiffies) : total + par cœur, ou {}."""
    out = {}
    try:
        for line in Path("/proc/stat").read_text().splitlines():
            parts = line.split()
            if parts and re.fullmatch(r"cpu\d*", parts[0]):
                out[parts[0]] = [int(v) for v in parts[1:9]]
    except (OSError, ValueError):
        return {}
    return out


def _cpu_percent(before: list, after: list):
    total_b, total_a = sum(before), sum(after)
    idle_b = before[3] + (before[4] if len(before) > 4 else 0)
    idle_a = after[3] + (after[4] if len(after) > 4 else 0)
    delta = total_a - total_b
    if delta <= 0:
        return None
    return round(100.0 * (1 - (idle_a - idle_b) / delta), 1)


def _perf_snapshot(sample_ms: int) -> dict:
    """991-993 : mesures réelles machine, GPU null honnête si absent."""
    sample_ms = max(50, min(2000, int(sample_ms or 200)))
    before = _proc_cpu_times()
    proc_before = time.process_time()
    time.sleep(sample_ms / 1000.0)
    after = _proc_cpu_times()
    cpu = {"cores_logical": os.cpu_count(),
           "sample_ms": sample_ms,
           "load_average": [round(v, 2) for v in os.getloadavg()]
           if hasattr(os, "getloadavg") else None,
           "process_cpu_s_in_sample": round(
               time.process_time() - proc_before, 4)}
    if before.get("cpu") and after.get("cpu"):
        cpu["utilization_percent"] = _cpu_percent(
            before["cpu"], after["cpu"])
        cpu["per_core_percent"] = [
            _cpu_percent(before[name], after[name])
            for name in sorted(after, key=lambda n: (
                len(n), n)) if name != "cpu" and name in before]
        cpu["source"] = "/proc/stat (2 échantillons)"
    else:  # plateforme sans /proc : dit, pas inventé
        cpu["utilization_percent"] = None
        cpu["source"] = None
    mem = {}
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, rest = line.partition(":")
            fields = rest.split()
            if fields and fields[0].isdigit():
                info[key] = int(fields[0]) * 1024
        if info.get("MemTotal"):
            mem = {"total_bytes": info["MemTotal"],
                   "available_bytes": info.get("MemAvailable"),
                   "free_bytes": info.get("MemFree"),
                   "used_percent": round(100.0 * (
                       1 - info.get("MemAvailable", 0) /
                       info["MemTotal"]), 1),
                   "swap_total_bytes": info.get("SwapTotal"),
                   "swap_free_bytes": info.get("SwapFree"),
                   "source": "/proc/meminfo"}
    except OSError:
        mem = {"total_bytes": None, "source": None}
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                mem["process_rss_bytes"] = \
                    int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        mem["process_rss_bytes"] = None
    gpu = {"available": False, "utilization_percent": None,
           "devices": [],
           "reason_fr": "Aucun GPU mesurable sur cette machine "
                        "(ni nvidia-smi, ni /sys/class/drm avec "
                        "gpu_busy_percent) : null, pas d'estimation."}
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            proc = subprocess.run(
                [smi, "--query-gpu=name,utilization.gpu,"
                 "memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5)
            devices = []
            for line in proc.stdout.splitlines():
                fields = [f.strip() for f in line.split(",")]
                if len(fields) == 4:
                    devices.append({
                        "name": fields[0],
                        "utilization_percent": float(fields[1]),
                        "memory_used_mib": float(fields[2]),
                        "memory_total_mib": float(fields[3])})
            if devices:
                gpu = {"available": True,
                       "utilization_percent":
                           devices[0]["utilization_percent"],
                       "devices": devices, "source": "nvidia-smi"}
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
    if not gpu["available"]:
        for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
            busy = card / "device" / "gpu_busy_percent"
            try:
                percent = float(busy.read_text().strip())
            except (OSError, ValueError):
                continue
            gpu = {"available": True,
                   "utilization_percent": percent,
                   "devices": [{"name": card.name,
                                "utilization_percent": percent}],
                   "source": str(busy)}
            break
    return {"cpu": cpu, "gpu": gpu, "ram": mem,
            "measured_at": _now()}


_HW_ENCODERS = ("h264_nvenc", "hevc_nvenc", "h264_qsv",
                "h264_vaapi", "h264_videotoolbox", "h264_amf")


def _hardware_encoders() -> dict:
    """975 : listés par ffmpeg ET testés par micro-encodage réel."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ffmpeg": False, "encoders": [],
                "note_fr": "ffmpeg absent : encodage matériel "
                           "impossible sur cet appareil."}
    try:
        listing = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        listing = ""
    results = []
    for name in _HW_ENCODERS:
        listed = bool(re.search(rf"\b{re.escape(name)}\b", listing))
        entry = {"encoder": name, "listed_by_ffmpeg": listed,
                 "works": False, "detail": None}
        if listed:
            cmd = [ffmpeg, "-hide_banner", "-nostdin", "-v",
                   "error", "-f", "lavfi", "-i",
                   "testsrc=size=128x72:rate=5:duration=0.6"]
            if name.endswith("_vaapi"):
                cmd = [ffmpeg, "-hide_banner", "-nostdin", "-v",
                       "error", "-vaapi_device",
                       "/dev/dri/renderD128", "-f", "lavfi", "-i",
                       "testsrc=size=128x72:rate=5:duration=0.6",
                       "-vf", "format=nv12,hwupload"]
            elif name.endswith("_qsv"):
                cmd += ["-vf", "format=nv12"]
            cmd += ["-c:v", name, "-f", "null", "-"]
            try:
                proc = subprocess.run(cmd, capture_output=True,
                                      text=True, timeout=8)
                entry["works"] = proc.returncode == 0
                if not entry["works"]:
                    tail = [ln for ln in
                            proc.stderr.strip().splitlines() if ln]
                    entry["detail"] = tail[-1][:200] if tail \
                        else f"code {proc.returncode}"
            except (OSError, subprocess.TimeoutExpired) as exc:
                entry["detail"] = f"sonde échouée : {exc}"[:200]
        results.append(entry)
    return {"ffmpeg": True, "encoders": results,
            "any_working": any(e["works"] for e in results),
            "note_fr": "works=true seulement si le micro-encodage "
                       "réel (3 images testsrc) a réussi sur cette "
                       "machine ; listed sans works = compilé dans "
                       "ffmpeg mais matériel/pilote absent."}


def _find_bundle_local(root: Path, project_id: str):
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
            return bundle, doc
    return None, None


def _recovery_status(root: Path, project_id: str) -> dict:
    """1000 : diagnostic de reprise après plantage, lecture seule."""
    bundle, doc = _find_bundle_local(root, project_id)
    if bundle is None:
        raise ExtraToolError(
            "project_not_found",
            f"Projet introuvable sur l'appareil : {project_id}.")
    now = _now()
    leftovers = []
    for base in (bundle, Path(root)):
        for path in sorted(set(base.glob("*.tmp")) |
                           set(base.glob(".*.tmp"))):
            try:
                stat = path.stat()
            except OSError:
                continue
            leftovers.append({
                "name": path.name, "size_bytes": stat.st_size,
                "age_s": max(0, now - int(stat.st_mtime)),
                "in_bundle": base == bundle})
    snapshots = []
    snap_dir = bundle / "history" / "snapshots"
    if snap_dir.is_dir():
        for path in sorted(snap_dir.glob("*.json")):
            try:
                record = json.loads(path.read_text(
                    encoding="utf-8"))
                snapshots.append({
                    "snapshot_id": record.get("snapshot_id")
                    or path.stem,
                    "revision": record.get("revision"),
                    "readable": True})
            except (OSError, ValueError):
                snapshots.append({"snapshot_id": path.stem,
                                  "revision": None,
                                  "readable": False})
    journal = {"present": False, "records": None, "valid": None}
    journal_path = bundle / "history" / "journal.jsonl"
    if journal_path.is_file():
        journal["present"] = True
        try:
            from yourcut.core.journal import Journal
            journal["records"] = len(Journal(journal_path).records())
            journal["valid"] = True
        except Exception as exc:  # chaîne cassée = dit, pas réparé
            journal["valid"] = False
            journal["error"] = type(exc).__name__
    pending = 0
    pending_dir = Path(root) / ".yourcut-mcp" / "pending"
    if pending_dir.is_dir() and not pending_dir.is_symlink():
        pending = len(list(pending_dir.glob("*.json")))
    expired_locks = []
    try:
        store = _load_store(Path(root))
        entry = (store["projects"].get(project_id) or {})
        expired_locks = [scope for scope, lock in
                         (entry.get("locks") or {}).items()
                         if lock.get("expires_at", 0) <= now]
    except ExtraToolError:
        pass
    actions = []
    if leftovers:
        actions.append(
            "Fichiers .tmp orphelins = écriture interrompue "
            "(plantage) : le document principal est intact, les "
            ".tmp peuvent être supprimés sans perte.")
    if snapshots:
        actions.append(
            "Snapshots restaurables présents (history/snapshots) "
            "via yourcut.project_snapshot/historique.")
    if journal["valid"] is False:
        actions.append(
            "Journal chaîné illisible : ne pas écrire avant "
            "diagnostic, restaurer depuis un snapshot.")
    if expired_locks:
        actions.append(
            "Verrous collaboratifs expirés : reprenables par "
            "yourcut.collab_lock_acquire.")
    if pending:
        actions.append(
            "Demandes d'approbation en attente : les décider ou "
            "les laisser expirer, rien ne s'exécute seul.")
    if not actions:
        actions.append("Aucune trace de plantage : reprise propre.")
    return {"project_id": project_id,
            "document_readable": doc is not None,
            "revision": (doc or {}).get("revision"),
            "interrupted_writes": leftovers,
            "snapshots": snapshots, "journal": journal,
            "pending_approvals": pending,
            "expired_locks": expired_locks,
            "recoverable": doc is not None and
            journal["valid"] is not False,
            "actions_fr": actions}


# ---------------------------------------------------------------------------
# Lot wave38 : stockage réseau/NAS (1105/1106), GPU AMD (1108)
# ---------------------------------------------------------------------------

_NETWORK_FSTYPES = {
    "nfs", "nfs4", "cifs", "smb3", "smbfs", "afp", "afs",
    "fuse.sshfs", "fuse.rclone", "davfs", "9p", "ceph", "glusterfs"}


def _mount_for(path: Path) -> dict:
    """Montage réel contenant path (/proc/mounts), source expurgée."""
    target = str(Path(path).resolve())
    best = None
    try:
        lines = Path("/proc/mounts").read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        fields = line.split()
        if len(fields) < 3:
            continue
        source, mountpoint, fstype = fields[0], fields[1], fields[2]
        mountpoint = mountpoint.replace("\\040", " ")
        if target == mountpoint or target.startswith(
                mountpoint.rstrip("/") + "/"):
            if best is None or len(mountpoint) > len(
                    best["mountpoint"]):
                # Jamais d'identifiant : on ne renvoie ni source
                # brute ni options (peuvent contenir un compte).
                best = {"mountpoint": mountpoint, "fstype": fstype,
                        "source_kind": (
                            "reseau" if fstype in _NETWORK_FSTYPES
                            or ":/" in source
                            or source.startswith("//")
                            else "local")}
    return best or {"mountpoint": None, "fstype": None,
                    "source_kind": "inconnu"}


def _storage_probe(root: Path) -> dict:
    """1105/1106 : compatibilité disque réseau/NAS, mesurée.

    YourCut n'embarque aucun client SMB/NFS et n'accepte aucun
    identifiant : un NAS/disque réseau s'utilise monté par l'OS,
    puis les mêmes opérations fichier que le local (écriture
    atomique tmp+rename, fsync, relecture) sont mesurées ici sur
    la racine réelle. Si le montage est réseau, il est dit réseau ;
    sinon, aucun NAS n'est inventé.
    """
    root = Path(root)
    mount = _mount_for(root)
    is_network = mount["fstype"] in _NETWORK_FSTYPES or \
        mount["source_kind"] == "reseau"
    probe = {"writable": False, "atomic_rename": False,
             "fsync": False, "readback_ok": False,
             "write_ms": None, "bytes": 0}
    payload = (b"yourcut-storage-probe\n" * 4096)[:65536]
    tmp = root / ".yourcut-storage-probe.tmp"
    final = root / ".yourcut-storage-probe.bin"
    started = time.perf_counter()
    try:
        root.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        probe["fsync"] = True
        os.replace(tmp, final)
        probe["atomic_rename"] = True
        probe["readback_ok"] = final.read_bytes() == payload
        probe["writable"] = True
        probe["bytes"] = len(payload)
    except OSError as exc:
        probe["error"] = type(exc).__name__
    finally:
        probe["write_ms"] = round(
            (time.perf_counter() - started) * 1000, 3)
        for path in (tmp, final):
            try:
                path.unlink()
            except OSError:
                pass
    try:
        stat = os.statvfs(root)
        capacity = {"total_bytes": stat.f_blocks * stat.f_frsize,
                    "free_bytes": stat.f_bavail * stat.f_frsize,
                    "readonly": bool(stat.f_flag & os.ST_RDONLY)}
    except (OSError, AttributeError):
        capacity = {"total_bytes": None, "free_bytes": None,
                    "readonly": None}
    return {
        "root_mount": mount,
        "network_disk_detected": is_network,
        "nas_detected": bool(is_network and mount["fstype"] in (
            "nfs", "nfs4", "cifs", "smb3", "smbfs", "afp")),
        "capacity": capacity,
        "probe": probe,
        "supported_via_os_mount": ["SMB/CIFS", "NFS", "AFP",
                                   "WebDAV", "SSHFS"],
        "credentials_accepted": False,
        "note_fr": (
            "Montage réseau réel détecté : les opérations "
            "mesurées ci-dessus passent par ce partage."
            if is_network else
            "Aucun disque réseau/NAS monté sur cette racine "
            "(stockage local mesuré) : monter le partage dans "
            "l'OS puis pointer YourCut dessus ; aucun client "
            "SMB/NFS intégré, aucun identifiant demandé ni "
            "journalisé, reprise après coupure = écritures "
            "atomiques tmp+rename vérifiées par la sonde.")}


def _gpu_amd() -> dict:
    """1108 : GPU AMD réel (/sys) + VAAPI/AMF testés, sinon repli."""
    devices = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        device = card / "device"
        try:
            vendor = (device / "vendor").read_text().strip()
        except OSError:
            continue
        if vendor.lower() != "0x1002":  # AMD/ATI
            continue
        entry = {"card": card.name, "vendor_id": vendor,
                 "device_id": None, "driver": None,
                 "gpu_busy_percent": None}
        for key, filename in (("device_id", "device"),):
            try:
                entry[key] = (device / filename).read_text().strip()
            except OSError:
                pass
        try:
            entry["driver"] = (device / "driver").resolve().name
        except OSError:
            pass
        try:
            entry["gpu_busy_percent"] = float(
                (device / "gpu_busy_percent").read_text().strip())
        except (OSError, ValueError):
            pass
        devices.append(entry)
    render_nodes = sorted(
        str(p) for p in Path("/dev/dri").glob("renderD*")) \
        if Path("/dev/dri").is_dir() else []
    encoders = []
    hw = _hardware_encoders()
    for entry in hw.get("encoders") or []:
        if entry["encoder"].endswith(("_vaapi", "_amf")):
            encoders.append(entry)
    amd_works = bool(devices) and any(
        e["works"] for e in encoders)
    return {
        "amd_gpu_detected": bool(devices),
        "devices": devices,
        "render_nodes_present": bool(render_nodes),
        "encoders": encoders,
        "hardware_encoding_works": amd_works,
        "fallback": (None if amd_works else
                     "logiciel (libx264) : aucun encodage AMD "
                     "mesuré fonctionnel sur cette machine"),
        "note_fr": (
            "GPU AMD détecté et encodeur matériel testé OK."
            if amd_works else
            "Aucun GPU AMD utilisable mesuré ici (détection "
            "/sys/class/drm vendeur 0x1002 + micro-encodages "
            "VAAPI/AMF réels) : YourCut retombe en logiciel, "
            "jamais un GPU AMD simulé. Sur machine AMD, VAAPI "
            "(Linux) / AMF (Windows) sont les chemins testés.")}


def _system_capabilities(root, args):
    from yourcut.mcp.moteur_separe_wave44 import (
        moteur_separe_status)
    from yourcut.mcp.moteur_separe_wave50 import (
        moteur_separe_wave50_status)
    from yourcut.mcp.encoding_engines import (
        capabilities as encoding_capabilities)
    from yourcut.mcp.external_engines import capabilities
    from yourcut.mcp.scopes import TOOL_SCOPES
    result = {
        "service": "yourcut",
        "tools_wired": len(TOOL_SCOPES),
        "tools": sorted(TOOL_SCOPES),
        "python": sys.version.split()[0],
        "engines": {
            "ffmpeg": shutil.which("ffmpeg") is not None,
            "ffprobe": shutil.which("ffprobe") is not None,
        },
        # Lot wave44 : IDs moteur_separe mesurés sur l'appareil,
        # refus typés engine_unavailable non promouvables si le
        # moteur séparé est absent (aucun nouvel outil).
        "moteur_separe_wave44": moteur_separe_status(),
        # Lot wave50 : même règle, IDs 910/925/1005/1011-1013/
        # 1021/1022/1024/1145/1146 (aucun nouvel outil).
        "moteur_separe_wave50": moteur_separe_wave50_status(),
        # Lot wave41 : état mesuré des moteurs séparés, refus
        # typé non promouvable quand le moteur est absent.
        "external_engines": capabilities(),
        # Lot wave47 : encodage ffmpeg CPU mesuré, GPU non
        # promouvable (voir encoding_engines).
        "encoding_engines": encoding_capabilities(),
        "note_fr": "Capacités mesurées sur cet appareil ; un moteur "
                   "absent est dit absent, jamais promis.",
    }
    if args.get("include_hardware"):
        result["hardware"] = _hardware_report()
    if args.get("include_separate_engines"):
        from yourcut.mcp.wave42_engines import capability_report
        result["separate_engines"] = capability_report()
    if args.get("include_perf"):  # 991/992/993
        samples = args.get("perf_samples") or 1
        if isinstance(samples, bool) or not isinstance(
                samples, int) or not 1 <= samples <= 5:
            raise ExtraToolError(
                "invalid_argument",
                "perf_samples 1..5 (992).")
        perf = _perf_snapshot(args.get("sample_ms") or 200)
        if samples > 1 or args.get("perf_samples"):
            # 992 : série mesurée, null honnête sans GPU.
            values = [perf["gpu"].get("utilization_percent")]
            for _ in range(samples - 1):
                snap = _perf_snapshot(50)
                values.append(
                    snap["gpu"].get("utilization_percent"))
            measured = [v for v in values
                        if isinstance(v, (int, float))]
            perf["gpu_series"] = {
                "samples": samples,
                "utilization_percent": values,
                "avg_percent": round(
                    sum(measured) / len(measured), 1)
                if measured else None,
                "max_percent": max(measured)
                if measured else None,
                "source": perf["gpu"].get("source"),
                "note_fr": "Série mesurée sur cette machine ; "
                           "null = aucun GPU mesurable, pas "
                           "d'estimation."}
        result["perf"] = perf
    if args.get("probe_hardware_encoders"):  # 975
        result["hardware_encoding"] = _hardware_encoders()
    if args.get("encode_encoder"):  # 975 lot12
        from yourcut.mcp.wave3_lot12 import (
            Lot12Error, encode_test)
        try:
            result["encode_test"] = encode_test(
                args["encode_encoder"],
                args.get("encode_fallback"))
        except Lot12Error as exc:
            raise ExtraToolError(
                exc.code, exc.message_fr) from None
    if args.get("project_id"):  # 1000
        result["recovery"] = _recovery_status(
            Path(root), str(args["project_id"]))
    if args.get("include_storage"):  # 1105/1106
        result["storage"] = _storage_probe(Path(root))
    if args.get("include_gpu_amd"):  # 1108
        result["gpu_amd"] = _gpu_amd()
    if args.get("include_gpu_wave6"):  # wave6 GPU
        from yourcut.mcp.gpu_wave6 import gpu_wave6_report
        perf_gpu = (result.get("perf") or {}).get("gpu") \
            if args.get("include_perf") else \
            _perf_snapshot(50)["gpu"]
        result["gpu_wave6"] = gpu_wave6_report(
            perf_gpu=perf_gpu)
    if args.get("include_disk"):  # 995 wave2-x13
        from yourcut.mcp.wave2_x13 import disk_status
        result["disk"] = disk_status(Path(root))
    if args.get("include_network"):  # 996 wave2-x13
        from yourcut.mcp.wave2_x13 import network_status
        result["network"] = network_status(
            args.get("sample_ms") or 200)
    if args.get("include_moteur_separe"):  # lot wave45
        from yourcut.mcp.moteur_separe_ops import (
            moteur_separe_report)
        result["moteur_separe"] = moteur_separe_report()
    if args.get("include_local_fallbacks"):  # wave2-y03 IDs >= 900
        from yourcut.mcp.wave2_y03 import local_fallbacks
        result["local_fallbacks"] = local_fallbacks(
            Path(root), args.get("project_id"))
    if args.get("include_compat_wave2_x16"):  # lot wave2-x16
        from yourcut.mcp.compat_wave2_x16 import (
            compat_wave2_x16_report)
        result["compat_wave2_x16"] = compat_wave2_x16_report(
            args.get("compat_input"))
    if args.get("include_compat_wave6"):  # lot wave6 compat
        from yourcut.mcp.compat_wave6 import compat_wave6_report
        result["compat_wave6"] = compat_wave6_report(
            Path(root), args.get("compat_wave6_input"),
            storage_real=_storage_probe(Path(root)),
            gpu_amd_real=_gpu_amd())
    if args.get("include_device_compat_wave6"):
        # lot wave6 DEVICE-COMPAT 1089-1104 (sélection), +0
        from yourcut.mcp.device_compat_wave6 import (
            device_compat_wave6_report)
        result["device_compat_wave6"] = \
            device_compat_wave6_report(
                args.get("device_compat_input"))
    return result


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
                    if k not in ("email", "prefill_email")},
        **({"provider_check": _provider_check(
            root, args["provider_check"], args)}
           if args.get("provider_check") else {})}


def _deposit_list(root, args):
    from yourcut.mcp.asset_import import AssetImportError, list_deposited
    try:
        assets = list_deposited(root, args["project_id"])
    except AssetImportError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None
    # Lot26 (1321) : préflight Lottie observable en lecture —
    # métadonnées relues du fichier déposé confiné, sans moteur.
    for asset in assets:
        if asset.get("kind") != "lottie":
            continue
        try:
            from yourcut.core.assets import AssetRegistry
            from yourcut.mcp.agent_loop import INBOX_DIRNAME
            from yourcut.mcp.lottie_tools import lottie_metadata
            registry = AssetRegistry(
                Path(root) / INBOX_DIRNAME / "asset-registry")
            source = registry.resolve_for_engine(
                asset["asset_id"], project_id=args["project_id"])
            asset["lottie_metadata"] = lottie_metadata(
                source.read_bytes(), asset.get("format") or "")
            asset["lottie_engine_required_for_import"] = True
        except Exception as exc:  # préflight dit, jamais inventé
            asset["lottie_metadata"] = None
            asset["lottie_preflight_error"] = type(exc).__name__
    result = {"project_id": args["project_id"], "assets": assets,
              "total": len(assets)}
    # Lot wave2-z01 (104) : prévisualisation avant import, mesurée
    # sur le fichier déposé confiné, sans rien importer.
    if args.get("preview") is not None:
        from yourcut.core.assets import AssetRegistry
        from yourcut.core.media_preview import (
            measure_image_preview, unavailable_preview,
            validate_media_preview)
        from yourcut.mcp.agent_loop import INBOX_DIRNAME
        options = validate_media_preview(args["preview"],
                                         name="preview")
        registry = AssetRegistry(
            Path(root) / INBOX_DIRNAME / "asset-registry")
        for asset in assets:
            measured = None
            if asset.get("kind") == "image":
                try:
                    source = registry.resolve_for_engine(
                        asset["asset_id"],
                        project_id=args["project_id"])
                    measured = measure_image_preview(source, options)
                except Exception:
                    measured = None
            if measured is None:
                measured = unavailable_preview(
                    "not_locally_decodable_image",
                    thumbnail=options["thumbnail"],
                    metadata=options["metadata"])
            asset["preview"] = {
                "id_matrice": 104, "lot": "wave2-z01",
                "imported": False, "ready_for_import": True,
                **measured,
                "limite_fr": "Prévisualisation mesurée du fichier "
                             "déposé confiné ; rien n'est importé "
                             "par cet appel, miniature image "
                             "seulement (aucun décodage vidéo)."}
        result["preview"] = {"lot": "wave2-z01", "ids": [104, 77, 79],
                             "options": options}
    return result


def _credit_get(root, args):
    from yourcut.mcp.asset_import import AssetImportError, project_credits
    try:
        return project_credits(root, args["project_id"])
    except AssetImportError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None


def _proof_get(root, args):
    from yourcut.mcp.asset_import import AssetImportError, project_proof
    try:
        result = project_proof(root, args["project_id"],
                               asset_id=args.get("asset_id"))
    except AssetImportError as exc:
        raise ExtraToolError(exc.code, exc.message_fr) from None
    if args.get("rights_check") is not None:
        result = {**result, **_rights_gate(root, args)}
    return result



# --- lot26 droits / fournisseurs -------------------------------------------

def _validate_rights_check(rc):
    if not isinstance(rc, dict):
        _bad("rights_check : objet requis.")
    unknown = sorted(set(rc) - {"purpose", "commercial", "territory",
                                "language", "at_date",
                                "require_licence"})
    if unknown:
        _bad("rights_check champs inconnus : " + ", ".join(unknown))
    if rc.get("purpose", "publication") not in (
            "publication", "export", "internal"):
        _bad("rights_check.purpose : publication/export/internal.")
    for key in ("commercial", "require_licence"):
        if key in rc and not isinstance(rc[key], bool):
            _bad(f"rights_check.{key} : booléen requis.")
    for key in ("territory", "language"):
        if key in rc and (not isinstance(rc[key], str)
                          or not re.fullmatch(r"[A-Za-z-]{2,8}",
                                              rc[key])):
            _bad(f"rights_check.{key} : code court requis.")
    if "at_date" in rc:
        try:
            time.strptime(rc["at_date"], "%Y-%m-%d")
        except (ValueError, TypeError):
            _bad("rights_check.at_date : date ISO AAAA-MM-JJ requise.")


def _rights_gate(root, args):
    """1285/1286/1287 : registre licences + droits + autorisation.

    Source réelle : assets du bundle (rights de preuve §2 +
    licence_policy structurée optionnelle {expires_at, territories,
    commercial_allowed, purposes, languages, derivative_allowed}).
    Sans politique structurée, les risques licence connus
    (NC/ND/SA/restricted via core.rights.risk_flags) bloquent
    l'usage commercial/dérivé ; licence absente bloque si
    require_licence (défaut vrai en publication). Aucun envoi.
    """
    from yourcut.core.rights import risk_flags
    rc = args["rights_check"]
    purpose = rc.get("purpose") or "publication"
    commercial = bool(rc.get("commercial"))
    territory = (rc.get("territory") or "worldwide").upper()
    language = (rc.get("language") or "").lower() or None
    at_date = rc.get("at_date") or time.strftime("%Y-%m-%d")
    require = rc.get("require_licence")
    if require is None:
        require = purpose == "publication"
    doc = _bundle_doc_only(root, args["project_id"])
    assets = [a for a in doc.get("assets") or []
              if isinstance(a, dict)]
    if args.get("asset_id"):
        assets = [a for a in assets if a.get("id") == args["asset_id"]]
    registry, blockers, warnings = [], [], []
    for asset in assets:
        rights = asset.get("rights") or {}
        policy = asset.get("licence_policy") or {}
        licence = rights.get("licence") or asset.get("licence")
        flags = risk_flags(rights) if rights else []
        entry = {"asset_id": asset.get("id"),
                 "kind": asset.get("kind"), "licence": licence,
                 "source": rights.get("source"),
                 "author": rights.get("author"),
                 "attribution_required": bool(
                     rights.get("attribution_required")),
                 "expires_at": policy.get("expires_at"),
                 "territories": policy.get("territories"),
                 "commercial_allowed": policy.get(
                     "commercial_allowed"),
                 "risk_flags": flags}
        registry.append(entry)

        def block(code, detail):
            blockers.append({"asset_id": asset.get("id"),
                             "code": code, "detail_fr": detail})

        if require and not licence:
            block("licence_missing",
                  "Aucune licence enregistrée pour cet asset.")
        if policy.get("expires_at") and \
                str(policy["expires_at"]) < at_date:
            block("licence_expired",
                  f"Licence expirée le {policy['expires_at']} "
                  f"(évaluée au {at_date}).")
        elif policy.get("expires_at"):
            warnings.append({"asset_id": asset.get("id"),
                             "code": "licence_expiry_known",
                             "detail_fr": "Expiration "
                             f"{policy['expires_at']}."})
        territories = policy.get("territories")
        if territories and territory not in (
                [str(t).upper() for t in territories]
                + ["WORLDWIDE"]) and "WORLDWIDE" not in [
                    str(t).upper() for t in territories]:
            block("territory_not_allowed",
                  f"Territoire {territory} hors licence "
                  f"{territories}.")
        purposes = policy.get("purposes")
        if purposes and purpose not in purposes:
            block("purpose_not_allowed",
                  f"Usage {purpose} hors licence {purposes}.")
        languages = policy.get("languages")
        if languages and language and language not in [
                str(x).lower() for x in languages]:
            block("language_not_allowed",
                  f"Langue {language} hors licence {languages}.")
        if commercial:
            if policy.get("commercial_allowed") is False:
                block("commercial_not_allowed",
                      "Usage commercial interdit par la licence.")
            elif "non_commercial" in flags:
                block("commercial_not_allowed",
                      "Licence non commerciale (NC).")
        if purpose in ("publication", "export") and \
                policy.get("derivative_allowed") is False:
            block("derivative_not_allowed",
                  "Œuvre dérivée interdite par la licence.")
        elif purpose in ("publication", "export") and \
                "no_derivatives" in flags:
            block("derivative_not_allowed",
                  "Licence sans dérivés (ND).")
        if "attribution_missing" in flags:
            block("attribution_missing",
                  "Attribution exigée sans crédit enregistré.")
        if "share_alike" in flags or "restricted" in flags:
            warnings.append({"asset_id": asset.get("id"),
                             "code": "licence_risk",
                             "detail_fr": f"Risques licence : "
                                          f"{flags}."})
    return {
        "licence_registry": registry,
        "usage_rights": {"purpose": purpose,
                         "commercial": commercial,
                         "territory": territory,
                         "language": language, "at_date": at_date,
                         "allowed": not blockers,
                         "blockers": blockers, "warnings": warnings},
        "publication_authorization": {
            "authorized": not blockers,
            "requires_human_approval": True,
            "blockers": blockers,
            "note_fr": "Porte locale avant publication : "
                       "authorized=false bloque ; même autorisée, "
                       "la publication réelle exige l'approbation "
                       "humaine liée au hash (publish_create) et "
                       "aucun envoi n'est fait ici."}}


def _provider_check(root, family, args=None):
    """1304/1305/1310/1312 : état local honnête, aucun appel externe."""
    if family == "oauth":  # 901 wave3-lot11 + wave6 mock
        if (args or {}).get("oauth_mock") is not None:
            from yourcut.mcp.voix_ae_wave6 import (
                VoixAeError, oauth_mock_flow, validate_oauth_mock)
            try:
                clean = validate_oauth_mock(args["oauth_mock"])
                return oauth_mock_flow(Path(root), clean)
            except VoixAeError as exc:
                raise ExtraToolError(
                    exc.code, exc.message_fr) from None
        from yourcut.mcp.publish_local_wave3_lot11 import (
            Lot11Error, oauth_check)
        try:
            return oauth_check(
                (args or {}).get("oauth_intention"))
        except Lot11Error as exc:
            raise ExtraToolError(
                exc.code, exc.message_fr) from None
    if family == "two_factor":  # 1057 wave2-z15
        from yourcut.mcp.local_fallback_z15 import totp_self_test
        return totp_self_test()
    if family == "voice":
        model_dir = os.environ.get("YOURCUT_KOKORO_MODEL_DIR", "")
        local = bool(model_dir and Path(model_dir).is_dir())
        return {"family": family, "local_engine": "kokoro",
                "local_provisioned": local,
                "external_provider_connected": False,
                "external_call_made": False,
                "note_fr": "Voix locale Kokoro "
                           + ("provisionnée." if local else
                              "non provisionnée sur cet appareil "
                              "(YOURCUT_KOKORO_MODEL_DIR absent).")
                           + " Aucun fournisseur voix externe "
                             "branché (BYOK non configuré) ; "
                             "clonage seulement sous consentement "
                             "signé local."}
    if family == "transcription":
        model_dir = os.environ.get("YOURCUT_CAPTIONS_MODEL_DIR", "")
        local = bool(model_dir and Path(model_dir).is_dir())
        return {"family": family, "local_engine": "faster-whisper",
                "local_provisioned": local,
                "external_provider_connected": False,
                "external_call_made": False,
                "note_fr": "Transcription locale faster-whisper "
                           + ("provisionnée." if local else
                              "non provisionnée sur cet appareil "
                              "(YOURCUT_CAPTIONS_MODEL_DIR absent).")
                           + " Aucun fournisseur externe branché ; "
                             "aucun audio envoyé."}
    if family == "publication":
        return {"family": family, "local_package_available": True,
                "external_provider_connected": False,
                "external_call_made": False,
                "platforms_connected": [],
                "note_fr": "Publication : paquet local approuvé "
                           "seulement (publish_create, "
                           "published=false) ; aucune plateforme "
                           "connectée, aucun compte contacté."}
    if family == "ai_generation":
        # 1303 (wave2-z13) : générateurs locaux déterministes
        # existants (ai_local_lot33 via publish_metadata_generate),
        # aucun générateur externe branché, aucun envoi.
        from yourcut.mcp.ai_local_lot33 import OPERATIONS
        generators = [{
            "operation": name,
            "matrix_id": spec.get("matrix_id"),
            "algorithm": spec.get("algorithm"),
            "tool": "yourcut.publish_metadata_generate",
            "cloud": False, "llm": False,
        } for name, spec in sorted(OPERATIONS.items())]
        return {"family": family,
                "local_generators": generators,
                "local_generators_total": len(generators),
                "external_provider_connected": False,
                "external_call_made": False,
                "note_fr": "Générateurs IA : algorithmes locaux "
                           "déterministes étiquetés (aucun LLM, "
                           "aucun cloud) via "
                           "publish_metadata_generate "
                           "ai_operation. Aucun générateur "
                           "externe branché, aucun compte, "
                           "aucun envoi."}
    return {"family": family, "local_store": True,
            "external_provider_connected": False,
            "external_call_made": False,
            "note_fr": "Collaboration : magasin local par projet "
                       "(membres/commentaires/revues/liens locaux "
                       "sans URL publique) ; aucun outil externe "
                       "branché."}

def _publish_automation_flags(action):
    """1015 (wave2-z13) : honnêteté publication automatisée."""
    if action != "yourcut.publish_create":
        return {}
    return {"network_used": False, "published": False,
            "note_fr": "Automatisation de publication locale : "
                       "à l'échéance, préparation d'un paquet "
                       "local publish_create soumise à "
                       "approbation humaine ; aucune plateforme "
                       "contactée, published=false, téléversement "
                       "manuel par l'utilisateur."}


def _local_bank_search(root, args):
    """1307/1308 (wave2-z13) : banque vidéo/image/audio LOCALE.

    Cherche les assets déjà sur l'appareil (bundles des projets),
    par nom/id, sans réseau ni compte. Les droits ne sont pas
    revendiqués : l'utilisateur reste responsable des droits
    des médias de son appareil."""
    import hashlib as _hashlib
    import unicodedata as _ud

    def fold(text):
        return "".join(c for c in _ud.normalize(
            "NFKD", str(text or "").lower())
            if not _ud.combining(c))

    root = Path(root)
    kind = args["kind"]
    wanted = {"video": "video", "image": "image",
              "audio": "audio", "music": "audio"}.get(kind, kind)
    needle = fold(args["query"]).split()
    candidates = [root] if (root / "yourcut.json").is_file() else [
        c for c in sorted(root.iterdir())
        if c.is_dir() and (c / "yourcut.json").is_file()
    ] if root.is_dir() else []
    results = []
    for bundle in candidates:
        try:
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if args.get("project_id") and \
                doc.get("project_id") != args["project_id"]:
            continue
        for asset in doc.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            if asset.get("kind") != wanted:
                continue
            haystack = fold(f"{asset.get('id')} "
                            f"{asset.get('name')}")
            if needle and not all(part in haystack
                                  for part in needle):
                continue
            size = 0
            sha = asset.get("sha256")
            for rel in asset.get("paths") or []:
                path = bundle / str(rel)
                if path.is_file() and not path.is_symlink():
                    data = path.read_bytes()
                    size = len(data)
                    sha = _hashlib.sha256(data).hexdigest()
                    break
            results.append({
                "source_id": asset.get("id"),
                "name": asset.get("name"),
                "kind": wanted,
                "project_id": doc.get("project_id"),
                "source": "local_library",
                "bytes": size, "sha256": sha,
                "licence": "local-device",
                "licence_detail_fr": "Média déjà sur "
                    "l'appareil : droits non vérifiés par "
                    "YourCut, à vérifier par l'utilisateur "
                    "avant publication."})
    limit = int(args.get("limit") or 10)
    return {"query": args["query"], "kind": kind,
            "source": "local_library",
            "results": results[:limit], "total": len(results),
            "errors": [], "network_used": False,
            "account_required": False,
            "note_fr": "Banque locale : médias déjà sur "
                       "l'appareil seulement, aucun réseau, "
                       "aucun compte ; ce n'est pas une banque "
                       "distante."}


def _stock_search(root, args):
    if args.get("source") == "library" or args.get("private"):
        from yourcut.library import LibraryError, search_library
        try:
            return search_library(
                args.get("query") or "", kind=args.get("kind"),
                category=args.get("category"),
                licence=args.get("licence"),
                usage_amv=args.get("usage_amv"),
                orientation=args.get("orientation"),
                private=bool(args.get("private")),
                limit=int(args.get("limit") or 20))
        except LibraryError as exc:
            raise ExtraToolError(exc.code, exc.message_fr) from None
    if args.get("source") == "local_library" and \
            args["kind"] in ("video", "image", "audio"):
        return _local_bank_search(root, args)
    if args["kind"] in ("sfx", "ambiance", "music"):
        from yourcut.core.wave32 import search_sounds
        results = search_sounds(
            args["query"], kind=args["kind"])[
            :int(args.get("limit") or 10)]
        return {"query": args["query"], "kind": args["kind"],
                "source": "local_library", "results": results,
                "total": len(results), "errors": [],
                "network_used": False,
                "account_required": False}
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
    if args.get("source") == "local_library":
        # Lot wave32 (542) : synthèse locale du son choisi,
        # dépôt confiné réel (probe/décodage), puis asset_import.
        import tempfile
        from yourcut.core.wave32 import (
            SOUND_LIBRARY, synthesize_sound)
        entry = next((e for e in SOUND_LIBRARY
                      if e["id"] == args["source_id"]), None)
        if entry is None:
            raise ExtraToolError(
                "sound_not_found",
                f"Son local inconnu : {args['source_id']} "
                "(voir stock_search kind=sfx/ambiance/music).")
        if args["kind"] != "audio":
            raise ExtraToolError(
                "invalid_argument",
                "local_library : kind=audio requis.")
        from yourcut.mcp.asset_import import (
            AssetImportError, deposit)
        data = synthesize_sound(entry)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                wav_path = Path(tmp) / f"{entry['id']}.wav"
                wav_path.write_bytes(data)
                deposited = deposit(
                    root, args["project_id"], wav_path,
                    kind="audio")
        except AssetImportError as exc:
            raise ExtraToolError(exc.code, exc.message_fr) from None
        return {"source": "local_library",
                "sound_id": entry["id"], "name": entry["name"],
                "licence": "local-generated",
                "duration_s": entry["duration_s"],
                "asset_id": deposited["asset_id"],
                "sha256": deposited["sha256"],
                "kind": "audio",
                "next_fr": "Enregistrer dans le projet via "
                           "yourcut.asset_import approuvé."}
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


# --- lot21 automatisation : magasin + logique typée -------------------------

def _bad(message):
    raise ExtraToolError("invalid_argument", message)


def _validate_automation(name, args):
    if name == "yourcut.shortcuts_validate":
        bindings = args.get("bindings")
        if not isinstance(bindings, list) or not 1 <= len(bindings) <= 100:
            _bad("bindings : liste de 1 à 100 raccourcis.")
        for b in bindings:
            if not isinstance(b, dict) or set(b) != {"command_id",
                                                     "shortcut"}:
                _bad("Chaque binding = {command_id, shortcut}.")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}",
                                str(b["command_id"])):
                _bad(f"command_id invalide : {b['command_id']!r}")
            if not isinstance(b["shortcut"], str) or \
                    not b["shortcut"].strip() or len(b["shortcut"]) > 64:
                _bad("shortcut : chaîne courte non vide.")
        reserved = args.get("reserved") or []
        if not isinstance(reserved, list) or not all(
                isinstance(r, str) and r.strip() for r in reserved):
            _bad("reserved : liste de raccourcis réservés.")
    elif name == "yourcut.automation_organize_plan":
        ids = args.get("asset_ids")
        if ids is not None and (not isinstance(ids, list) or not all(
                isinstance(i, str) and i for i in ids)):
            _bad("asset_ids : liste d'identifiants.")
    elif name == "yourcut.automation_backup_policy":
        if not isinstance(args.get("interval_s"), int) or isinstance(
                args.get("interval_s"), bool) or not (
                60 <= args["interval_s"] <= 604800):
            _bad("interval_s : 60 à 604800 secondes.")
        for s in args.get("snapshots") or []:
            if not isinstance(s, dict) or not s.get("snapshot_id") or \
                    not isinstance(s.get("created_at"), int):
                _bad("snapshots : {snapshot_id, created_at, named?}.")
    elif name == "yourcut.automation_recurring_create":
        if args.get("action") not in _AUTO_ACTIONS:
            _bad(f"action hors liste blanche : {args.get('action')!r}")
        if not isinstance(args.get("interval_s"), int) or not (
                60 <= args["interval_s"] <= 2592000):
            _bad("interval_s : 60 à 2592000 secondes.")
    elif name == "yourcut.automation_trigger_create":
        if args.get("event") not in _AUTO_EVENTS:
            _bad(f"event inconnu : {args.get('event')!r}")
        if args.get("action") not in _AUTO_ACTIONS:
            _bad(f"action hors liste blanche : {args.get('action')!r}")
        cond = args.get("conditions") or {}
        if not isinstance(cond, dict) or not all(
                isinstance(v, (str, int, bool)) for v in cond.values()):
            _bad("conditions : valeurs simples seulement.")
    elif name == "yourcut.automation_workflow_validate":
        kind = args.get("kind") or "workflow"
        if kind not in ("workflow", "macro", "rule", "recipe",
                        "python"):
            _bad("kind : workflow, macro, rule, recipe ou python.")
        if kind == "python":
            from yourcut.mcp.wave6_python_sandbox import (
                PythonSandboxError, validate_python_script)
            try:
                validate_python_script(args.get("script_text") or "")
            except PythonSandboxError as exc:
                _bad(exc.message_fr)
            timeout = args.get("timeout_s", 5)
            if not isinstance(timeout, int) or isinstance(
                    timeout, bool) or not 1 <= timeout <= 10:
                _bad("timeout_s : entier 1 à 10 requis.")
            return
        if kind == "recipe":
            from yourcut.mcp.wave2_x13 import RecipeError
            from yourcut.mcp.wave2_y03 import parse_external_script
            try:
                parse_external_script(
                    args.get("script_text") or "",
                    args.get("script_language") or "py")
            except RecipeError as exc:
                _bad(str(exc))
            return
        if kind == "rule" and args.get("event") not in _AUTO_EVENTS:
            _bad(f"event inconnu : {args.get('event')!r}")
        steps = args.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 50:
            _bad("steps : liste de 1 à 50 étapes.")
        for s in steps:
            if not isinstance(s, dict) or not s.get("step_id") or \
                    s.get("action") not in _AUTO_ACTIONS:
                _bad("Chaque étape = {step_id, action en liste "
                     "blanche, depends_on?}.")
            deps = s.get("depends_on") or []
            if not isinstance(deps, list) or not all(
                    isinstance(d, str) for d in deps):
                _bad("depends_on : liste de step_id.")


def _auto_store_path(root):
    return Path(root) / ".yourcut-automation.json"


def _auto(root, args, fn):
    with _LOCK:
        path = _auto_store_path(root)
        store = {"projects": {}}
        if path.is_file():
            try:
                store = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise ExtraToolError(
                    "automation_store_corrupt",
                    "Magasin automatisation illisible ; rien modifié."
                ) from None
            if not isinstance(store.get("projects"), dict):
                raise ExtraToolError("automation_store_corrupt",
                                     "Magasin automatisation invalide.")
        entry = store["projects"].setdefault(args["project_id"], {
            "shortcuts": [], "organize_plans": [], "backup_policy": None,
            "recurring": [], "triggers": [], "workflows": [], "log": []})
        result = fn(entry)
        tmp = path.with_suffix(".tmp")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, path)
        return result


def _auto_log(entry, tool, status, detail):
    entry["log"].append({
        "seq": len(entry["log"]) + 1, "tool": tool, "status": status,
        "at": _now(), "detail": detail})


# ---------------------------------------------------------------------------
# Lot 12 texte/couleur/audio (420, 479, 480, 482, 484, 491)
# Persistance dans le bundle du projet (yourcut.json, révision +1,
# historique), jamais un magasin séparé : préréglages texte, suivi de
# correction (params rendus par effect_render), versions d'étalonnage,
# prises d'enregistrement (WAV sous media/recordings/, asset + clip),
# mesures de synchronisation A/V. Micro absent = refus honnête.
# ---------------------------------------------------------------------------

_TICKS_PER_MS = 254_016_000_000 // 1000
_TEXT_STYLE_FIELDS = (
    "position", "template", "reveal", "reveal_frames", "opacity",
    "pop_frames", "pop_scale", "pop_overshoot", "pop_easing",
    "letter_spacing_px", "text_align", "text_color",
    "stroke_width_px", "shadow_depth_px", "glow_strength",
    "font_family", "font_size_px", "font_weight", "line_spacing_px",
    "text_gradient", "reflection_strength")
_WAVE12_WRITE_TOOLS = frozenset({
    "yourcut.text_preset_save", "yourcut.color_correction_track",
    "yourcut.color_grade_versions", "yourcut.audio_voice_record",
    "yourcut.audio_multitrack_record", "yourcut.audio_video_sync"})
_WAVE12_TOOLS = _WAVE12_WRITE_TOOLS | {
    "yourcut.text_preset_list", "yourcut.color_grade_version_list"}


def _find_bundle(root, project_id):
    """(dossier bundle, doc) du projet, aucun chemin exposé.
    Intégration wave08/w12 : un seul corps, deux vues."""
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
            return bundle, doc
    raise ExtraToolError(
        "project_not_found",
        f"Projet introuvable sur l'appareil : {project_id}. "
        "Vérifie project_id via yourcut.project_list.")


def _bundle_doc(root: Path, project_id: str):
    return _find_bundle(root, project_id)


def _bundle_doc_only(root, project_id):
    return _find_bundle(root, project_id)[1]


def _shortcuts_validate(root, args):
    norm = lambda s: "+".join(p.strip().lower()
                               for p in s.split("+") if p.strip())

    def fn(entry):
        seen = {norm(r): "<reserved>"
                for r in args.get("reserved") or []}
        conflicts = []
        for b in args["bindings"]:
            key = norm(b["shortcut"])
            if key in seen:
                conflicts.append({"shortcut": key, "commands": [
                    seen[key], b["command_id"]]})
            else:
                seen[key] = b["command_id"]
        ok = not conflicts
        if ok:
            entry["shortcuts"] = [
                {"command_id": b["command_id"],
                 "shortcut": norm(b["shortcut"])}
                for b in args["bindings"]]
        _auto_log(entry, "yourcut.shortcuts_validate",
                  "committed" if ok else "aborted",
                  {"bindings": len(args["bindings"]),
                   "conflicts": len(conflicts)})
        return {"project_id": args["project_id"], "ok": ok,
                "conflicts": conflicts, "persisted": ok,
                "shortcuts": entry["shortcuts"]}
    return _auto(root, args, fn)


def _organize_plan(root, args):
    doc = _bundle_doc_only(root, args["project_id"])
    wanted = set(args["asset_ids"]) if args.get("asset_ids") else None
    plan = []
    for asset in doc.get("assets") or []:
        aid = asset.get("id") or asset.get("asset_id")
        if not aid or (wanted is not None and aid not in wanted):
            continue
        kind = re.sub(r"[^a-z0-9_-]", "",
                      str(asset.get("kind", "autre")).lower()) or "autre"
        month = str(asset.get("created_month", "sans-date"))
        if not re.fullmatch(r"(\d{4}-\d{2}|sans-date)", month):
            month = "sans-date"
        target = f"{kind}/{month}"
        current = (asset.get("organization") or {}).get("folder")
        plan.append({"asset_id": aid, "target_folder": target,
                     "current_folder": current,
                     "needs_move": current != target})
    plan.sort(key=lambda p: (p["target_folder"], p["asset_id"]))

    def fn(entry):
        record = {"plan_id": _new_id("organize"), "created_at": _now(),
                  "plan": plan, "applied": False, "moved": 0}
        if args.get("apply"):  # 1014 wave2-x13 : classement réel
            from yourcut.mcp.wave2_x13 import apply_organize
            result = apply_organize(root, args["project_id"], plan)
            record["applied"] = bool(result.get("executed"))
            record["moved"] = result.get("moved", 0)
            record["revision"] = result.get("revision")
        entry["organize_plans"].append(record)
        _auto_log(entry, "yourcut.automation_organize_plan",
                  "committed", {"plan_id": record["plan_id"],
                                "assets": len(plan),
                                "applied": record["applied"],
                                "moved": record["moved"]})
        return {"project_id": args["project_id"], **record,
                "note_fr": "Classement appliqué dans le bundle."
                if record["applied"] else
                "Plan persisté, aucun déplacement appliqué : "
                "apply=true ou yourcut.media_organize."}
    return _auto(root, args, fn)


def _backup_policy(root, args):
    keep_last = int(args.get("keep_last", 5))
    keep_named = args.get("keep_named", True)
    ordered = sorted(args.get("snapshots") or [],
                     key=lambda s: s["created_at"], reverse=True)
    keep, drop = [], []
    for i, s in enumerate(ordered):
        (keep if i < keep_last or (keep_named and s.get("named"))
         else drop).append(s["snapshot_id"])

    def fn(entry):
        policy = {"interval_s": args["interval_s"],
                  "keep_last": keep_last, "keep_named": bool(keep_named),
                  "retention": {"keep": keep, "drop_candidates": drop,
                                "approval_required": bool(drop)},
                  "updated_at": _now()}
        backup = {"executed": False}
        if args.get("run_now"):  # 1016 wave2-x13 : snapshot réel
            from yourcut.mcp.wave2_x13 import create_snapshot
            backup = create_snapshot(root, args["project_id"],
                                     label="backup")
            policy["last_backup_at"] = backup.get("at")
            policy["last_snapshot_id"] = backup.get("snapshot_id")
        entry["backup_policy"] = policy
        _auto_log(entry, "yourcut.automation_backup_policy",
                  "committed", {"interval_s": policy["interval_s"],
                                "drop_candidates": len(drop),
                                "backup_executed":
                                    backup.get("executed", False)})
        return {"project_id": args["project_id"], **policy,
                "backup": backup,
                "note_fr": "Sauvegarde exécutée (snapshot sur "
                           "disque) ; aucune suppression effectuée."
                if backup.get("executed") else
                "Politique persistée ; aucune suppression "
                "effectuée."}
    return _auto(root, args, fn)


def _recurring_create(root, args):
    start = int(args.get("start_epoch") or _now())

    def fn(entry):
        task = {"recurring_id": _new_id("recurring"),
                "name": args["name"], "action": args["action"],
                "interval_s": args["interval_s"], "start_epoch": start,
                "next_runs": [start + args["interval_s"] * (i + 1)
                              for i in range(3)],
                "approval_required_before_run": True,
                "created_at": _now()}
        execution = {"executed": False, "due": False}
        evaluate_at = args.get("evaluate_at")
        if args.get("execute_due") and isinstance(
                evaluate_at, int):  # 1017 wave2-x13
            due = start + args["interval_s"] <= evaluate_at
            execution["due"] = due
            if due:
                from yourcut.mcp.wave2_x13 import (
                    execute_safe_action)
                execution = {**execute_safe_action(
                    root, args["project_id"], args["action"]),
                    "due": True, "evaluated_at": evaluate_at}
                # Avancer au-delà de evaluate_at (pas de rafale).
                nxt = start + args["interval_s"] * (
                    (evaluate_at - start) // args["interval_s"] + 1)
                task["next_runs"] = [nxt + args["interval_s"] * i
                                     for i in range(3)]
                task["last_run_at"] = evaluate_at
        entry["recurring"].append(task)
        _auto_log(entry, "yourcut.automation_recurring_create",
                  "committed", {"recurring_id": task["recurring_id"],
                                "executed":
                                    execution.get("executed",
                                                  False)})
        return {"project_id": args["project_id"], **task,
                "execution": execution,
                **_publish_automation_flags(args["action"])}
    return _auto(root, args, fn)


def _trigger_create(root, args):
    conditions = args.get("conditions") or {}
    sample = args.get("sample_event")
    matched = None
    if isinstance(sample, dict):
        matched = sample.get("type") == args["event"] and all(
            sample.get(k) == v for k, v in conditions.items())

    def fn(entry):
        trigger = {"trigger_id": _new_id("trigger"),
                   "event": args["event"], "action": args["action"],
                   "conditions": conditions,
                   "approval_required_before_run": True,
                   "created_at": _now()}
        execution = {"executed": False}
        if args.get("execute_on_match") and matched:
            from yourcut.mcp.wave2_x13 import execute_safe_action
            execution = execute_safe_action(
                root, args["project_id"], args["action"])
        entry["triggers"].append(trigger)
        _auto_log(entry, "yourcut.automation_trigger_create",
                  "committed", {"trigger_id": trigger["trigger_id"],
                                "sample_matched": matched,
                                "executed":
                                    execution.get("executed",
                                                  False)})
        return {"project_id": args["project_id"], **trigger,
                "sample_matched": matched,
                "execution": execution,
                **_publish_automation_flags(args["action"])}
    return _auto(root, args, fn)


def _workflow_validate(root, args):
    # wave2-x13 : kind workflow (1020), macro (1001), rule (1003),
    # recipe Python typée (1004) ; execute = étapes sûres en ordre.
    kind = args.get("kind") or "workflow"
    converted = None
    python_result = None
    if kind == "python":
        # Wave6 1004 : exécution réelle confinée bubblewrap.
        from yourcut.mcp.wave6_python_sandbox import (
            PythonSandboxError, run_python_script,
            validate_python_script)
        script_info = validate_python_script(
            args.get("script_text") or "")
        steps = []
        if args.get("execute"):
            bundle, doc = _find_bundle_local(
                Path(root), args["project_id"])
            context = {"project_id": args["project_id"],
                       "revision": (doc or {}).get("revision"),
                       "name": (doc or {}).get("name"),
                       "assets": [{"id": a.get("id"),
                                   "kind": a.get("kind"),
                                   "format": a.get("format")}
                                  for a in (doc or {}).get(
                                      "assets") or []
                                  if isinstance(a, dict)][:200]}
            try:
                python_result = run_python_script(
                    args["script_text"], context,
                    timeout_s=args.get("timeout_s", 5))
            except PythonSandboxError as exc:
                raise ExtraToolError(exc.code,
                                     exc.message_fr) from None
        else:
            python_result = {"executed": False,
                             "script": script_info}
    elif kind == "recipe":
        from yourcut.mcp.wave2_y03 import parse_external_script
        steps = parse_external_script(
            args.get("script_text") or "",
            args.get("script_language") or "py")
        converted = len(steps)
    else:
        steps = args.get("steps") or []
    ids = [s["step_id"] for s in steps]
    errors = []
    if len(set(ids)) != len(ids):
        errors.append("step_id en double")
    known = set(ids)
    for s in steps:
        unknown = sorted(set(s.get("depends_on") or []) - known)
        if unknown:
            errors.append(f"dépendances inconnues: {unknown}")
    order, done, pending = [], set(), list(steps)
    while pending and not errors:
        ready = sorted([s for s in pending
                        if set(s.get("depends_on") or []) <= done],
                       key=lambda s: s["step_id"])
        if not ready:
            errors.append("cycle dans le workflow")
            break
        for s in ready:
            order.append(s["step_id"])
            done.add(s["step_id"])
            pending.remove(s)
    matched = None
    if kind == "rule":
        sample = args.get("sample_event")
        conditions = args.get("conditions") or {}
        matched = isinstance(sample, dict) and \
            sample.get("type") == args.get("event") and all(
                sample.get(k) == v
                for k, v in conditions.items())

    def fn(entry):
        valid = not errors
        workflow_id = None
        execution = {"executed": False, "steps": []}
        if valid:
            workflow_id = _new_id(kind)
            entry["workflows"].append({
                "workflow_id": workflow_id, "name": args["name"],
                "kind": kind, "steps": steps, "order": order,
                "event": args.get("event"),
                "conditions": args.get("conditions") or {},
                "python": ({"script_sha256":
                            python_result["script"]["sha256"],
                            "executed":
                            python_result.get("executed", False),
                            "exit_code":
                            python_result.get("exit_code")}
                           if kind == "python" else None),
                "created_at": _now()})
            if args.get("execute") and matched is not False:
                from yourcut.mcp.wave2_x13 import (
                    execute_safe_action)
                by_id = {s["step_id"]: s for s in steps}
                for step_id in order:
                    result = execute_safe_action(
                        root, args["project_id"],
                        by_id[step_id]["action"])
                    execution["steps"].append(
                        {"step_id": step_id,
                         "action": by_id[step_id]["action"],
                         **result})
                execution["executed"] = bool(
                    execution["steps"]) and all(
                    e.get("executed")
                    for e in execution["steps"])
        _auto_log(entry, "yourcut.automation_workflow_validate",
                  "committed" if valid else "aborted",
                  {"workflow_id": workflow_id, "kind": kind,
                   "errors": errors,
                   "executed": execution["executed"]})
        return {"project_id": args["project_id"], "valid": valid,
                "kind": kind, "errors": errors,
                "order": order if valid else [],
                "workflow_id": workflow_id, "persisted": valid,
                "matched": matched,
                "converted_steps": converted,
                "python": python_result if kind == "python"
                else None,
                "execution": execution}
    return _auto(root, args, fn)


def _automation_log_list(root, args):
    def fn(entry):
        items = list(entry["log"])
        if args.get("tool"):
            items = [e for e in items if e["tool"] == args["tool"]]
        if args.get("status"):
            items = [e for e in items if e["status"] == args["status"]]
        limit = int(args.get("limit") or 50)
        by_status, by_tool = {}, {}
        for e in entry["log"]:
            by_status[e["status"]] = by_status.get(e["status"], 0) + 1
            by_tool[e["tool"]] = by_tool.get(e["tool"], 0) + 1
        return {"project_id": args["project_id"],
                "entries": items[-limit:], "total": len(items),
                "summary": {"total": len(entry["log"]),
                            "by_status": by_status,
                            "by_tool": dict(sorted(by_tool.items()))}}
    return _auto(root, args, fn)


def _save_bundle_doc(bundle: Path, doc: dict, label: str) -> int:
    revision = doc.get("revision")
    new_revision = revision + 1 if isinstance(revision, int) \
        and not isinstance(revision, bool) else revision
    doc["revision"] = new_revision
    history = doc.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_wave12_{new_revision}",
            "revision_after": new_revision, "label": label,
            "created_at": _now()})
    path = bundle / "yourcut.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)
    return new_revision


def _wave12_mutate(root, args, label, fn):
    """Écriture bundle sous verrou, révision revérifiée à l'exécution."""
    with _LOCK:
        bundle, doc = _bundle_doc(Path(root), args["project_id"])
        if args.get("expected_revision") != doc.get("revision"):
            raise ExtraToolError(
                "revision_conflict",
                "Le projet a changé depuis la demande : relis "
                "(yourcut.project_get) puis réessaie.")
        result = fn(bundle, doc)
        result["revision"] = _save_bundle_doc(bundle, doc, label)
        result.setdefault("project_id", args["project_id"])
        return result


def _clips(doc):
    out = []
    for timeline in doc.get("timelines") or []:
        if isinstance(timeline, dict):
            out.extend(c for c in timeline.get("clips") or []
                       if isinstance(c, dict))
    return out


def _find_clip(doc, clip_id):
    clip = next((c for c in _clips(doc) if c.get("id") == clip_id),
                None)
    if clip is None:
        raise ExtraToolError("clip_not_found",
                             f"Clip introuvable : {clip_id}.")
    return clip


def _find_asset(doc, asset_id):
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict) and a.get("id") == asset_id),
                 None)
    if asset is None:
        raise ExtraToolError("asset_not_found",
                             f"Média introuvable : {asset_id}.")
    return asset


def _num(args, key, lo, hi, default=None):
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not lo <= float(value) <= hi:
        raise ExtraToolError(
            "invalid_argument",
            f"{key} : nombre entre {lo} et {hi} requis.")
    return float(value)


def _int(args, key, lo, hi, default=None):
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise ExtraToolError(
            "invalid_argument",
            f"{key} : entier entre {lo} et {hi} requis.")
    return value


def _microphone_available() -> bool:
    snd = Path("/dev/snd")
    return snd.is_dir() and any(
        p.name.startswith("pcmC") and p.name.endswith("c")
        for p in snd.iterdir())


def _require_microphone(source: str) -> None:
    if source == "microphone" and not _microphone_available():
        raise ExtraToolError(
            "microphone_unavailable",
            "Aucun microphone réel détecté sur cet appareil "
            "(/dev/snd absent ou sans entrée capture) : "
            "enregistrement refusé, rien n'a été inventé. "
            "source=synthetic prouve le pipeline avec une prise "
            "de test étiquetée.")


def _validate_wave12(root: Path, name: str, args: Mapping) -> dict:
    """Validation métier complète avant demande d'approbation."""
    bundle, doc = _bundle_doc(Path(root), str(args["project_id"]))
    if name in _WAVE12_WRITE_TOOLS and \
            args.get("expected_revision") != doc.get("revision"):
        raise ExtraToolError(
            "revision_conflict",
            f"Révision attendue {args.get('expected_revision')}, "
            f"révision actuelle {doc.get('revision')} : relis le "
            "projet (yourcut.project_get) puis réessaie.")
    if name == "yourcut.text_preset_save":
        if args["action"] == "save":
            if not args.get("text_id"):
                raise ExtraToolError(
                    "invalid_argument",
                    "text_id requis pour action=save (titre source).")
            if not any(isinstance(t, dict)
                       and t.get("id") == args["text_id"]
                       for t in doc.get("texts") or []):
                raise ExtraToolError(
                    "text_not_found",
                    f"Titre introuvable : {args['text_id']}.")
        elif args["action"] in ("apply", "delete"):
            if not any(isinstance(p, dict)
                       and p.get("id") == args["preset_id"]
                       for p in doc.get("text_presets") or []):
                raise ExtraToolError(
                    "preset_not_found",
                    f"Préréglage texte introuvable : "
                    f"{args['preset_id']} (voir "
                    "yourcut.text_preset_list).")
            if args["action"] == "apply":
                if not args.get("text_id"):
                    raise ExtraToolError(
                        "invalid_argument",
                        "text_id requis pour action=apply (titre "
                        "cible, créé si text+track_id+start_ms+"
                        "end_ms sont fournis).")
                exists = any(isinstance(t, dict)
                             and t.get("id") == args["text_id"]
                             for t in doc.get("texts") or [])
                if not exists:
                    if not (args.get("text") and args.get("track_id")
                            and args.get("start_ms") is not None
                            and args.get("end_ms") is not None):
                        raise ExtraToolError(
                            "invalid_argument",
                            "Titre cible absent : donne text, "
                            "track_id, start_ms et end_ms pour le "
                            "créer avec le style du préréglage.")
                    if _int(args, "end_ms", 1, 86400000) <= _int(
                            args, "start_ms", 0, 86400000):
                        raise ExtraToolError(
                            "invalid_argument",
                            "end_ms doit dépasser start_ms.")
    elif name == "yourcut.color_correction_track":
        _find_clip(doc, args["clip_id"])
        for key in ("x_start", "y_start", "x_end", "y_end"):
            _num(args, key, 0, 1)
        _num(args, "radius", 0.01, 1, 0.25)
        _num(args, "strength", 0.01, 1, 0.8)
        if _int(args, "end_ms", 1, 86400000) <= _int(
                args, "start_ms", 0, 86400000):
            raise ExtraToolError(
                "invalid_argument", "end_ms doit dépasser start_ms.")
    elif name == "yourcut.color_grade_versions":
        _find_clip(doc, args["clip_id"])
        if args["action"] == "restore" and not any(
                isinstance(v, dict)
                and v.get("id") == args["version_id"]
                and v.get("clip_id") == args["clip_id"]
                for v in doc.get("color_grade_versions") or []):
            raise ExtraToolError(
                "version_not_found",
                f"Version d'étalonnage introuvable pour ce clip : "
                f"{args['version_id']} (voir "
                "yourcut.color_grade_version_list).")
    elif name in ("yourcut.audio_voice_record",
                  "yourcut.audio_multitrack_record"):
        _require_microphone(args["source"])
        _int(args, "duration_ms", 100, 60000)
        _int(args, "at_ms", 0, 86400000, 0)
        if name == "yourcut.audio_voice_record":
            _num(args, "frequency_hz", 60, 400, 140)
            _int(args, "punch_in_ms", 0, 60000, 0)
            _int(args, "punch_out_ms", 1, 60000, 60000)
            _int(args, "fade_ms", 0, 1000, 0)
            if args.get("normalize_rms_dbfs") is not None:
                _num(args, "normalize_rms_dbfs", -40, -6)
            if int(args.get("punch_out_ms") or 60000) <= int(
                    args.get("punch_in_ms") or 0):
                raise ExtraToolError(
                    "invalid_argument",
                    "punch_out_ms doit dépasser punch_in_ms.")
            if args["source"] == "imported":
                if not args.get("asset_id"):
                    raise ExtraToolError(
                        "invalid_argument",
                        "asset_id requis pour source=imported "
                        "(prise réelle déjà importée).")
                asset = _find_asset(doc, args["asset_id"])
                if asset.get("kind") not in ("audio", "video"):
                    raise ExtraToolError(
                        "asset_kind_mismatch",
                        "La prise importée doit être un asset "
                        "audio (ou vidéo avec piste audio).")
                _asset_file(bundle, asset)
        else:
            tracks = args.get("tracks")
            if not isinstance(tracks, list) \
                    or not 2 <= len(tracks) <= 8:
                raise ExtraToolError(
                    "invalid_argument",
                    "tracks : 2 à 8 pistes armées requises.")
            seen = set()
            for track in tracks:
                if not isinstance(track, dict) \
                        or not isinstance(track.get("track_id"), str) \
                        or not re.match(
                            r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$",
                            track["track_id"]):
                    raise ExtraToolError(
                        "invalid_argument",
                        "tracks[].track_id : identifiant requis.")
                if track["track_id"] in seen:
                    raise ExtraToolError(
                        "invalid_argument",
                        f"Piste armée en double : {track['track_id']}.")
                seen.add(track["track_id"])
                if "frequency_hz" in track:
                    _num(track, "frequency_hz", 40, 2000)
                if "gain_db" in track:
                    _num(track, "gain_db", -24, 12)
                if "pan" in track:
                    _num(track, "pan", -1, 1)
                if "offset_ms" in track:
                    _int(track, "offset_ms", 0, 60000)
                if args["source"] == "imported":
                    if not track.get("asset_id"):
                        raise ExtraToolError(
                            "invalid_argument",
                            "tracks[].asset_id requis pour "
                            "source=imported (une prise réelle "
                            "par piste).")
                    asset = _find_asset(doc, track["asset_id"])
                    if asset.get("kind") not in ("audio", "video"):
                        raise ExtraToolError(
                            "asset_kind_mismatch",
                            "Chaque prise multipiste importée "
                            "doit être un asset audio.")
                    _asset_file(bundle, asset)
    elif name == "yourcut.audio_video_sync":
        _find_asset(doc, args["video_asset_id"])
        _find_asset(doc, args["audio_asset_id"])
        _int(args, "max_offset_ms", 100, 10000, 2000)
        if args.get("apply"):
            if not args.get("audio_clip_id"):
                raise ExtraToolError(
                    "invalid_argument",
                    "audio_clip_id requis quand apply=true.")
            _find_clip(doc, args["audio_clip_id"])
    return {k: v for k, v in args.items()
            if k != "approval_request_id"}


# --- 420 préréglages texte -------------------------------------------------

def _text_preset_save(root, args):
    def fn(bundle, doc):
        presets = doc.setdefault("text_presets", [])
        if not isinstance(presets, list):
            raise ExtraToolError("bundle_invalid",
                                 "Section text_presets illisible.")
        preset_id = args["preset_id"]
        existing = next((p for p in presets if isinstance(p, dict)
                         and p.get("id") == preset_id), None)
        if args["action"] == "delete":
            presets[:] = [p for p in presets
                          if not (isinstance(p, dict)
                                  and p.get("id") == preset_id)]
            return {"preset_id": preset_id, "deleted": True}
        if args["action"] == "save":
            source = next(t for t in doc.get("texts") or []
                          if isinstance(t, dict)
                          and t.get("id") == args["text_id"])
            style = {k: source[k] for k in _TEXT_STYLE_FIELDS
                     if k in source}
            style.setdefault("position", "center")
            entry = {"id": preset_id,
                     "name": args.get("name") or preset_id,
                     "style": style, "source_text_id": args["text_id"],
                     "updated_at": _now()}
            if existing is not None:
                existing.update(entry)
            else:
                presets.append(entry)
            return {"preset": entry}
        # apply
        style = dict(existing.get("style") or {})
        texts = doc.setdefault("texts", [])
        target = next((t for t in texts if isinstance(t, dict)
                       and t.get("id") == args["text_id"]), None)
        created = target is None
        if created:
            target = {"id": args["text_id"], "track": args["track_id"],
                      "start_ticks": args["start_ms"] * _TICKS_PER_MS,
                      "end_ticks": args["end_ms"] * _TICKS_PER_MS,
                      "text": args["text"]}
            texts.append(target)
        for key in _TEXT_STYLE_FIELDS:
            if key in style:
                target[key] = style[key]
            elif key != "position":
                target.pop(key, None)
        target.setdefault("position", "center")
        return {"preset_id": preset_id, "text": target,
                "created": created,
                "message_fr": "Style du préréglage posé sur le "
                              "titre ; rendu par le moteur de titres."}
    return _wave12_mutate(root, args, "Préréglage texte 420", fn)


def _text_preset_list(root, args):
    _bundle, doc = _bundle_doc(Path(root), args["project_id"])
    presets = [p for p in doc.get("text_presets") or []
               if isinstance(p, dict)]
    limit = int(args.get("limit") or 50)
    return {"project_id": args["project_id"],
            "presets": presets[:limit], "total": len(presets)}


# --- 479 suivi de correction ----------------------------------------------

def _color_correction_track(root, args):
    params = {
        "track_correction_strength": _num(args, "strength", 0.01, 1,
                                          0.8),
        "track_correction_radius": _num(args, "radius", 0.01, 1,
                                        0.25),
        "track_correction_x_start": float(args["x_start"]),
        "track_correction_y_start": float(args["y_start"]),
        "track_correction_x_end": float(args["x_end"]),
        "track_correction_y_end": float(args["y_end"]),
        "track_correction_start_ms": int(args["start_ms"]),
        "track_correction_end_ms": int(args["end_ms"]),
    }

    def fn(bundle, doc):
        clip = _find_clip(doc, args["clip_id"])
        effects = doc.setdefault("effects", [])
        effect = next((e for e in effects if isinstance(e, dict)
                       and e.get("id") == args["effect_id"]), None)
        created = effect is None
        if created:
            effect = {"id": args["effect_id"], "clip": args["clip_id"],
                      "effect": "color", "effect_kind": "color",
                      "intensity": 0.5, "params": {},
                      "engine": "yourcut"}
            effects.append(effect)
        elif (effect.get("effect_kind") or effect.get("effect")) \
                != "color" or effect.get("clip") != args["clip_id"]:
            raise ExtraToolError(
                "effect_conflict",
                "effect_id existe déjà pour un autre clip ou un "
                "autre type d'effet.")
        merged = dict(effect.get("params") or {})
        merged.update(params)
        effect["params"] = merged
        clip_effects = clip.get("effects")
        if isinstance(clip_effects, list) and all(
                isinstance(e, str) for e in clip_effects) \
                and args["effect_id"] not in clip_effects:
            clip_effects.append(args["effect_id"])
        record = {"effect_id": args["effect_id"],
                  "clip_id": args["clip_id"], "params": params,
                  "updated_at": _now()}
        tracks = doc.setdefault("color_correction_tracks", [])
        tracks[:] = [t for t in tracks if not (
            isinstance(t, dict)
            and t.get("effect_id") == args["effect_id"])]
        tracks.append(record)
        return {"track": record, "effect_created": created,
                "message_fr": "Correction suivie posée : centre "
                              "interpolé au rendu entre début et fin."}
    return _wave12_mutate(root, args, "Suivi correction 479", fn)


# --- 480 versions d'étalonnage ---------------------------------------------

def _grade_effects(doc, clip_id):
    import copy as _copy
    return [_copy.deepcopy(e) for e in doc.get("effects") or []
            if isinstance(e, dict) and e.get("clip") == clip_id
            and (e.get("effect_kind") or e.get("effect")) == "color"]


def _color_grade_versions(root, args):
    def fn(bundle, doc):
        clip = _find_clip(doc, args["clip_id"])
        versions = doc.setdefault("color_grade_versions", [])
        if args["action"] == "create":
            snapshot = _grade_effects(doc, args["clip_id"])
            digest = hashlib.sha256(json.dumps(
                snapshot, sort_keys=True,
                ensure_ascii=False).encode()).hexdigest()
            entry = {"id": args["version_id"],
                     "clip_id": args["clip_id"],
                     "label": args.get("label") or args["version_id"],
                     "created_at": _now(), "sha256": digest,
                     "effects": snapshot}
            versions[:] = [v for v in versions if not (
                isinstance(v, dict)
                and v.get("id") == args["version_id"]
                and v.get("clip_id") == args["clip_id"])]
            versions.append(entry)
            return {"version": {k: v for k, v in entry.items()
                                if k != "effects"},
                    "effects_count": len(snapshot)}
        entry = next(v for v in versions if isinstance(v, dict)
                     and v.get("id") == args["version_id"]
                     and v.get("clip_id") == args["clip_id"])
        import copy as _copy
        restored = _copy.deepcopy(entry.get("effects") or [])
        doc["effects"] = [e for e in doc.get("effects") or []
                          if not (isinstance(e, dict)
                                  and e.get("clip") == args["clip_id"]
                                  and (e.get("effect_kind")
                                       or e.get("effect"))
                                  == "color")] + restored
        clip_effects = clip.get("effects")
        if isinstance(clip_effects, list) and all(
                isinstance(e, str) for e in clip_effects):
            kept = [e for e in clip_effects if e not in {
                x.get("id") for x in restored}]
            clip["effects"] = kept + [x["id"] for x in restored
                                      if x.get("id")]
        return {"version_id": args["version_id"],
                "clip_id": args["clip_id"],
                "sha256": entry.get("sha256"),
                "effects_count": len(restored),
                "message_fr": "Étalonnage restauré exactement "
                              "depuis la version."}
    return _wave12_mutate(root, args, "Version étalonnage 480", fn)


def _color_grade_version_list(root, args):
    _bundle, doc = _bundle_doc(Path(root), args["project_id"])
    versions = [{**{k: v for k, v in entry.items() if k != "effects"},
                 "effects_count": len(entry.get("effects") or [])}
                for entry in doc.get("color_grade_versions") or []
                if isinstance(entry, dict)
                and (not args.get("clip_id")
                     or entry.get("clip_id") == args["clip_id"])]
    limit = int(args.get("limit") or 50)
    return {"project_id": args["project_id"],
            "versions": versions[:limit], "total": len(versions)}


# --- 482/484 enregistrement -------------------------------------------------

def _write_take_wav(path: Path, duration_ms: int, frequency: float,
                    voice: bool) -> dict:
    """Prise synthétique étiquetée : WAV PCM 48 kHz mono + QA niveau."""
    import math
    import struct
    import wave as _wave
    rate = 48000
    frames = int(rate * duration_ms / 1000)
    samples = []
    for i in range(frames):
        t = i / rate
        envelope = min(1.0, i / (rate * 0.02),
                       (frames - i) / (rate * 0.02))
        if voice:
            # Formants grossiers + modulation syllabique : audible
            # comme une voix de test, jamais présentée comme réelle.
            syllable = 0.55 + 0.45 * math.sin(2 * math.pi * 3.7 * t)
            value = (math.sin(2 * math.pi * frequency * t)
                     + 0.5 * math.sin(2 * math.pi * frequency * 2 * t)
                     + 0.25 * math.sin(
                         2 * math.pi * frequency * 3.01 * t)) / 1.75
            value *= syllable
        else:
            value = (math.sin(2 * math.pi * frequency * t)
                     + 0.3 * math.sin(
                         2 * math.pi * frequency * 2 * t)) / 1.3
        samples.append(max(-1.0, min(1.0, 0.7 * envelope * value)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with _wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(
            struct.pack("<h", int(s * 32767)) for s in samples))
    peak = max((abs(s) for s in samples), default=0.0)
    rms = math.sqrt(sum(s * s for s in samples) / len(samples)) \
        if samples else 0.0
    return {"duration_ms": duration_ms, "sample_rate": rate,
            "channels": 1, "codec": "pcm_s16le",
            "peak_dbfs": round(20 * math.log10(peak), 2)
            if peak else None,
            "rms_dbfs": round(20 * math.log10(rms), 2) if rms else None}


def _place_take(bundle, doc, *, track_id, at_ms, duration_ms,
                frequency, voice, label):
    take_id = _new_id("take")
    rel = f"media/recordings/{take_id}.wav"
    probe = _write_take_wav(bundle / rel, duration_ms, frequency,
                            voice)
    asset_id = _new_id("asset")
    doc.setdefault("assets", []).append({
        "id": asset_id, "kind": "audio", "name": label,
        "sha256": hashlib.sha256(
            (bundle / rel).read_bytes()).hexdigest(),
        "paths": [rel], "probe": probe})
    clip_id = _new_id("clip")
    timelines = doc.get("timelines") or []
    if not timelines or not isinstance(timelines[0], dict):
        raise ExtraToolError("timeline_not_found",
                             "Aucune timeline pour poser la prise.")
    timelines[0].setdefault("clips", []).append({
        "id": clip_id, "track": track_id, "asset": asset_id,
        "start_ticks": at_ms * _TICKS_PER_MS, "source_in_ticks": 0,
        "duration_ticks": duration_ms * _TICKS_PER_MS,
        "speed": 1, "effects": [], "gain_db": 0})
    return {"take_id": take_id, "asset_id": asset_id,
            "clip_id": clip_id, "track_id": track_id,
            "at_ms": at_ms, **probe}


def _place_imported_take(bundle, doc, *, track_id, at_ms,
                         asset_id, max_duration_ms, label,
                         punch_in_ms=0, punch_out_ms=None,
                         fade_ms=0, normalize_rms_dbfs=None):
    """Prise réelle importée (482/484 wave3-lot03) : décode en
    WAV 48 kHz mono, rogne le silence tête/queue mesuré
    (seuil -45 dBFS), QA crête/RMS, pose asset + clip."""
    import math
    import struct
    import wave as _wave
    asset = _find_asset(doc, asset_id)
    source = _asset_file(bundle, asset)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ExtraToolError(
            "engine_unavailable",
            "ffmpeg absent : prise importée non décodable, "
            "rien n'a été estimé.")
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-nostdin",
         "-protocol_whitelist", "file", "-i", str(source),
         "-map", "0:a:0", "-ac", "1", "-ar", "48000",
         "-f", "s16le", "-"],
        capture_output=True, timeout=120)
    if proc.returncode != 0 or len(proc.stdout) < 9600:
        raise ExtraToolError(
            "audio_unreadable",
            "Prise importée sans piste audio lisible ou trop "
            "courte (< 100 ms).")
    raw = struct.unpack(f"<{len(proc.stdout) // 2}h",
                        proc.stdout[:len(proc.stdout) // 2 * 2])
    rate = 48000
    source_ms = int(round(len(raw) * 1000 / rate))
    if source_ms > max_duration_ms + 100:
        raise ExtraToolError(
            "invalid_argument",
            f"Prise importée de {source_ms} ms au-delà du "
            f"plafond duration_ms={max_duration_ms}.")
    threshold = int(32768 * 10 ** (-45 / 20))
    first = next((i for i, v in enumerate(raw)
                  if abs(v) > threshold), None)
    last = next((i for i in range(len(raw) - 1, -1, -1)
                 if abs(raw[i]) > threshold), None)
    if first is None or last is None or last <= first:
        raise ExtraToolError(
            "audio_unreadable",
            "Prise importée silencieuse (rien au-dessus de "
            "-45 dBFS) : refusée, rien posé.")
    trimmed = list(raw[first:last + 1])
    # Wave6 482 : fenêtre punch + fondu + normalisation mesurés.
    punch_start = int(punch_in_ms * rate / 1000)
    punch_end = (int(punch_out_ms * rate / 1000)
                 if punch_out_ms else len(trimmed))
    if punch_start >= len(trimmed) or punch_end <= punch_start:
        raise ExtraToolError(
            "invalid_argument",
            "Fenêtre punch hors de la prise rognée "
            f"({len(trimmed) * 1000 // rate} ms).")
    trimmed = trimmed[punch_start:min(punch_end, len(trimmed))]
    gain_db_applied = 0.0
    if normalize_rms_dbfs is not None and trimmed:
        rms0 = math.sqrt(sum((v / 32768.0) ** 2
                             for v in trimmed) / len(trimmed))
        peak0 = max(abs(v) for v in trimmed) / 32768.0
        if rms0 > 0:
            gain = 10 ** ((float(normalize_rms_dbfs)
                           - 20 * math.log10(rms0)) / 20)
            gain = min(gain, (10 ** (-1 / 20)) / peak0
                       if peak0 else gain)
            gain_db_applied = round(20 * math.log10(gain), 2)
            trimmed = [max(-32767, min(32767, int(v * gain)))
                       for v in trimmed]
    fade_n = int(fade_ms * rate / 1000)
    if fade_n > 0:
        for i in range(min(fade_n, len(trimmed) // 2)):
            r = i / fade_n
            trimmed[i] = int(trimmed[i] * r)
            trimmed[-1 - i] = int(trimmed[-1 - i] * r)
    take_id = _new_id("take")
    rel = f"media/recordings/{take_id}.wav"
    path = bundle / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with _wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(struct.pack(f"<{len(trimmed)}h", *trimmed))
    peak = max(abs(v) for v in trimmed) / 32768.0
    rms = math.sqrt(sum((v / 32768.0) ** 2 for v in trimmed)
                    / len(trimmed))
    duration_ms = int(round(len(trimmed) * 1000 / rate))
    probe = {"duration_ms": duration_ms, "sample_rate": rate,
             "channels": 1, "codec": "pcm_s16le",
             "peak_dbfs": round(20 * math.log10(peak), 2),
             "rms_dbfs": round(20 * math.log10(rms), 2),
             "source_duration_ms": source_ms,
             "trimmed_head_ms": int(round(first * 1000 / rate)),
             "trimmed_tail_ms": int(round(
                 (len(raw) - last - 1) * 1000 / rate)),
             "silence_threshold_dbfs": -45,
             "source_asset_id": asset_id,
             "punch_in_ms": punch_in_ms,
             "punch_out_ms": punch_out_ms,
             "fade_ms": fade_ms,
             "normalize_rms_dbfs": normalize_rms_dbfs,
             "gain_db_applied": gain_db_applied,
             "matrix_id": 482, "matrix_promotable": True,
             "limite_fr": "482 borné : enregistrement depuis "
                          "source fournie (punch/fondu/"
                          "normalisation mesurés), pas un "
                          "micro réel de cet appareil."}
    new_asset_id = _new_id("asset")
    doc.setdefault("assets", []).append({
        "id": new_asset_id, "kind": "audio", "name": label,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "paths": [rel], "probe": probe})
    timelines = doc.get("timelines") or []
    if not timelines or not isinstance(timelines[0], dict):
        raise ExtraToolError("timeline_not_found",
                             "Aucune timeline pour poser la prise.")
    clip_id = _new_id("clip")
    timelines[0].setdefault("clips", []).append({
        "id": clip_id, "track": track_id, "asset": new_asset_id,
        "start_ticks": at_ms * _TICKS_PER_MS,
        "source_in_ticks": 0,
        "duration_ticks": duration_ms * _TICKS_PER_MS,
        "speed": 1, "effects": [], "gain_db": 0})
    return {"take_id": take_id, "asset_id": new_asset_id,
            "clip_id": clip_id, "track_id": track_id,
            "at_ms": at_ms, **probe}


def _mixdown_takes(bundle, doc, takes, tracks, at_ms):
    """Wave6 484 : mix stéréo réel gain/pan/offset, mesuré."""
    import math
    import struct
    import wave as _wave
    rate = 48000
    by_track = {t["track_id"]: t for t in takes}
    layers = []
    total = 0
    for track in tracks:
        take = by_track[track["track_id"]]
        asset = _find_asset(doc, take["asset_id"])
        path = _asset_file(bundle, asset)
        with _wave.open(str(path), "rb") as w:
            raw = w.readframes(w.getnframes())
        samples = [v / 32768.0 for v in struct.unpack(
            f"<{len(raw) // 2}h", raw[:len(raw) // 2 * 2])]
        offset = int(track.get("offset_ms") or 0) * rate // 1000
        gain = 10 ** (float(track.get("gain_db") or 0) / 20)
        pan = float(track.get("pan") or 0)
        left = gain * math.cos((pan + 1) * math.pi / 4)
        right = gain * math.sin((pan + 1) * math.pi / 4)
        layers.append((offset, samples, left, right,
                       track["track_id"]))
        total = max(total, offset + len(samples))
    mix_l = [0.0] * total
    mix_r = [0.0] * total
    for offset, samples, left, right, _tid in layers:
        for i, v in enumerate(samples):
            mix_l[offset + i] += v * left
            mix_r[offset + i] += v * right
    peak = max([abs(v) for v in mix_l + mix_r] or [0.0])
    clipped = sum(1 for v in mix_l + mix_r if abs(v) > 1.0)
    scale = (10 ** (-1 / 20)) / peak if peak > 10 ** (-1 / 20) \
        else 1.0
    frames = []
    for l, r in zip(mix_l, mix_r):
        frames.append(struct.pack(
            "<hh", int(max(-1, min(1, l * scale)) * 32767),
            int(max(-1, min(1, r * scale)) * 32767)))
    take_id = _new_id("mix")
    rel = f"media/recordings/{take_id}.wav"
    path = bundle / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with _wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(frames))
    rms = math.sqrt(sum((v * scale) ** 2
                        for v in mix_l + mix_r)
                    / max(1, len(mix_l) * 2))
    duration_ms = int(round(total * 1000 / rate))
    probe = {"duration_ms": duration_ms, "sample_rate": rate,
             "channels": 2, "codec": "pcm_s16le",
             "peak_dbfs": round(20 * math.log10(peak * scale), 2)
             if peak else None,
             "rms_dbfs": round(20 * math.log10(rms), 2)
             if rms else None,
             "clipped_samples_before_scale": clipped,
             "scale_applied": round(scale, 4),
             "tracks": [{"track_id": t["track_id"],
                         "gain_db": t.get("gain_db") or 0,
                         "pan": t.get("pan") or 0,
                         "offset_ms": t.get("offset_ms") or 0}
                        for t in tracks]}
    asset_id = _new_id("asset")
    doc.setdefault("assets", []).append({
        "id": asset_id, "kind": "audio", "name": "Mix multipiste",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "paths": [rel], "probe": probe})
    clip_id = _new_id("clip")
    doc["timelines"][0].setdefault("clips", []).append({
        "id": clip_id, "track": "MIX", "asset": asset_id,
        "start_ticks": at_ms * _TICKS_PER_MS,
        "source_in_ticks": 0,
        "duration_ticks": duration_ms * _TICKS_PER_MS,
        "speed": 1, "effects": [], "gain_db": 0})
    return {"asset_id": asset_id, "clip_id": clip_id,
            "track_id": "MIX", **probe}


def _audio_voice_record(root, args):
    _require_microphone(args["source"])

    def fn(bundle, doc):
        if args["source"] == "imported":
            take = _place_imported_take(
                bundle, doc,
                track_id=args.get("track_id") or "A1",
                at_ms=int(args.get("at_ms") or 0),
                asset_id=args["asset_id"],
                max_duration_ms=int(args["duration_ms"]),
                label="Prise vocale importée",
                punch_in_ms=int(args.get("punch_in_ms") or 0),
                punch_out_ms=args.get("punch_out_ms"),
                fade_ms=int(args.get("fade_ms") or 0),
                normalize_rms_dbfs=args.get(
                    "normalize_rms_dbfs"))
            record = {"kind": "voice", "source": "imported",
                      "synthetic": False, "created_at": _now(),
                      **take}
            doc.setdefault("audio_recordings", []).append(record)
            return {"recording": record,
                    "note_fr": "Prise réelle importée posée : "
                               "silence tête/queue rogné et "
                               "mesuré, QA crête/RMS ; le micro "
                               "de cet appareil n'a pas été "
                               "utilisé."}
        take = _place_take(
            bundle, doc, track_id=args.get("track_id") or "A1",
            at_ms=int(args.get("at_ms") or 0),
            duration_ms=int(args["duration_ms"]),
            frequency=_num(args, "frequency_hz", 60, 400, 140),
            voice=True, label="Prise vocale synthétique (test)")
        record = {"kind": "voice", "source": args["source"],
                  "synthetic": True, "created_at": _now(), **take}
        doc.setdefault("audio_recordings", []).append(record)
        return {"recording": record,
                "note_fr": "Prise synthétique étiquetée : pipeline "
                           "d'enregistrement prouvé (WAV, asset, "
                           "clip, QA), pas une vraie voix micro."}
    return _wave12_mutate(root, args, "Enregistrement vocal 482", fn)


def _audio_multitrack_record(root, args):
    _require_microphone(args["source"])

    def fn(bundle, doc):
        if args["source"] == "imported":
            takes = [_place_imported_take(
                bundle, doc, track_id=track["track_id"],
                at_ms=int(args.get("at_ms") or 0),
                asset_id=track["asset_id"],
                max_duration_ms=int(args["duration_ms"]),
                label=f"Prise multipiste importée "
                      f"{track['track_id']}")
                for track in args["tracks"]]
            durations = {t["duration_ms"] for t in takes}
            record = {"kind": "multitrack", "source": "imported",
                      "synthetic": False, "created_at": _now(),
                      "takes": takes,
                      "drift_ms": (max(durations)
                                   - min(durations))
                      if durations else 0,
                      "matrix_id": 484,
                      "matrix_promotable": True,
                      "limite_fr": "484 borné : multipiste "
                                   "depuis sources fournies "
                                   "(gain/pan/offset/mixdown "
                                   "mesurés), pas des entrées "
                                   "micro simultanées."}
            if args.get("mixdown"):
                record["mixdown"] = _mixdown_takes(
                    bundle, doc, takes, args["tracks"],
                    int(args.get("at_ms") or 0))
            doc.setdefault("audio_recordings", []).append(record)
            return {"recording": record,
                    "note_fr": "Prises réelles importées posées "
                               "au même départ, silence de tête "
                               "rogné par piste, dérive mesurée ; "
                               "pas des entrées micro simultanées "
                               "de cet appareil."}
        takes = []
        for index, track in enumerate(args["tracks"]):
            takes.append(_place_take(
                bundle, doc, track_id=track["track_id"],
                at_ms=int(args.get("at_ms") or 0),
                duration_ms=int(args["duration_ms"]),
                frequency=float(track.get("frequency_hz")
                                or (220 * (index + 1))),
                voice=False,
                label=f"Prise multipiste synthétique "
                      f"{track['track_id']}"))
        durations = {t["duration_ms"] for t in takes}
        record = {"kind": "multitrack", "source": args["source"],
                  "synthetic": True, "created_at": _now(),
                  "takes": takes,
                  "drift_ms": (max(durations) - min(durations))
                  if durations else 0}
        doc.setdefault("audio_recordings", []).append(record)
        return {"recording": record,
                "note_fr": "Entrées synthétiques simultanées "
                           "étiquetées : pipeline multipiste prouvé, "
                           "pas des entrées micro réelles."}
    return _wave12_mutate(root, args,
                          "Enregistrement multipiste 484", fn)


# --- 491 synchronisation audio-vidéo ----------------------------------------

def _asset_file(bundle: Path, asset: dict) -> Path:
    for rel in asset.get("paths") or []:
        if isinstance(rel, str) and ".." not in Path(rel).parts:
            candidate = (bundle / rel).resolve()
            if candidate.is_file() and str(candidate).startswith(
                    str(bundle.resolve())):
                return candidate
    raise ExtraToolError(
        "asset_file_missing",
        f"Fichier du média introuvable dans le bundle : "
        f"{asset.get('id')}.")


def _envelope(path: Path) -> list:
    import math
    import struct
    import subprocess
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ExtraToolError(
            "engine_unavailable",
            "ffmpeg absent sur cet appareil : synchronisation "
            "impossible, rien n'a été estimé.")
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(path), "-map", "0:a:0",
         "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
        capture_output=True, timeout=120)
    if proc.returncode != 0 or len(proc.stdout) < 1600:
        raise ExtraToolError(
            "audio_unreadable",
            "Piste audio illisible ou trop courte pour mesurer la "
            "synchronisation.")
    raw = struct.unpack(f"<{len(proc.stdout) // 2}h",
                        proc.stdout[:len(proc.stdout) // 2 * 2])
    window = 80  # 10 ms à 8 kHz
    env = []
    for start in range(0, len(raw) - window + 1, window):
        chunk = raw[start:start + window]
        env.append(math.sqrt(sum(v * v for v in chunk) / window))
    mean = sum(env) / len(env)
    return [v - mean for v in env]


def _measure_offset_ms(video_env, audio_env, max_offset_ms):
    """Lag (ms) tel que audio[t] ≈ vidéo[t-lag], corrélation normée."""
    import math
    max_lag = max_offset_ms // 10
    # Normalisation sur l'énergie totale (pas le recouvrement) :
    # sinon un petit recouvrement de silence gagne à tort.
    den = math.sqrt(sum(v * v for v in video_env)
                    * sum(a * a for a in audio_env))
    best_lag, best_score = 0, None
    for lag in range(-max_lag, max_lag + 1):
        pairs = [(video_env[i], audio_env[i + lag])
                 for i in range(len(video_env))
                 if 0 <= i + lag < len(audio_env)]
        if len(pairs) < 20:
            continue
        num = sum(a * b for a, b in pairs)
        score = num / den if den else 0.0
        if best_score is None or score > best_score:
            best_lag, best_score = lag, score
    return best_lag * 10, round(best_score or 0.0, 4)


def _audio_video_sync(root, args):
    bundle, doc = _bundle_doc(Path(root), args["project_id"])
    video = _find_asset(doc, args["video_asset_id"])
    audio = _find_asset(doc, args["audio_asset_id"])
    offset_ms, score = _measure_offset_ms(
        _envelope(_asset_file(bundle, video)),
        _envelope(_asset_file(bundle, audio)),
        int(args.get("max_offset_ms") or 2000))

    def fn(_bundle, doc2):
        applied_shift_ms = 0
        if args.get("apply"):
            clip = _find_clip(doc2, args["audio_clip_id"])
            start_ms = int(clip.get("start_ticks") or 0) \
                // _TICKS_PER_MS
            new_start = max(0, start_ms - offset_ms)
            applied_shift_ms = new_start - start_ms
            clip["start_ticks"] = new_start * _TICKS_PER_MS
        record = {"video_asset_id": args["video_asset_id"],
                  "audio_asset_id": args["audio_asset_id"],
                  "audio_clip_id": args.get("audio_clip_id"),
                  "offset_ms": offset_ms, "correlation": score,
                  "applied": bool(args.get("apply")),
                  "applied_shift_ms": applied_shift_ms,
                  "created_at": _now()}
        doc2.setdefault("audio_video_syncs", []).append(record)
        return {"sync": record,
                "message_fr": "Décalage mesuré par corrélation "
                              "d'enveloppes (pas de 10 ms) ; "
                              "offset_ms > 0 = audio en retard sur "
                              "la vidéo."}
    return _wave12_mutate(root, args, "Sync audio-vidéo 491", fn)
def project_lock_state(root: Path, project_id: str) -> Optional[dict]:
    """Verrou projet persistant vivant (id 34), ou None.

    Lecture seule du magasin collaboration ; un magasin absent ou
    illisible ne bloque rien ici (les écritures collab signaleront
    la corruption), jamais d'invention de verrou.
    """
    try:
        store = _load_store(Path(root))
    except ExtraToolError:
        return None
    entry = store["projects"].get(project_id) or {}
    lock = (entry.get("locks") or {}).get("project")
    if isinstance(lock, dict) and lock.get("persistent") \
            and lock.get("holder_id"):
        return dict(lock)
    return None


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
    "yourcut.shortcuts_validate": _shortcuts_validate,
    "yourcut.automation_organize_plan": _organize_plan,
    "yourcut.automation_backup_policy": _backup_policy,
    "yourcut.automation_recurring_create": _recurring_create,
    "yourcut.automation_trigger_create": _trigger_create,
    "yourcut.automation_workflow_validate": _workflow_validate,
    "yourcut.automation_log_list": _automation_log_list,
    "yourcut.text_preset_save": _text_preset_save,
    "yourcut.text_preset_list": _text_preset_list,
    "yourcut.color_correction_track": _color_correction_track,
    "yourcut.color_grade_versions": _color_grade_versions,
    "yourcut.color_grade_version_list": _color_grade_version_list,
    "yourcut.audio_voice_record": _audio_voice_record,
    "yourcut.audio_multitrack_record": _audio_multitrack_record,
    "yourcut.audio_video_sync": _audio_video_sync,
}

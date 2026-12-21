"""Simulation mémoire du recâblage ``agent_loop`` — approbation signée.

Prototype catalogue uniquement, conforme aux plans
``docs/catalogue/plan-agent-loop-approbation.md`` (lots A1+A2) et
``docs/catalogue/plan-lot-a1-verificateur.md`` (portes G1/G2/G4, options
recommandées T1 + callback à binding). Voir
``docs/catalogue/agent-loop-approval-sim.md``.

Nature et limites, non négociables :

- **Mémoire seulement, aucune E/S** : pas de fichier, pas de réseau, pas
  d'horloge système par défaut imposée (horloge injectée), aucun bundle,
  aucun journal disque. Le contenu d'un ``--proof-file`` est fourni en
  texte par l'appelant ; la simulation ne lit aucun chemin.
- **Aucun code produit modifié ni importé** : ``yourcut.mcp.*`` n'est pas
  importé. Seul le vérificateur prototype catalogue
  (``yourcut.catalogue.approval_verifier``) est réutilisé, et uniquement
  comme objet injecté par l'appelant — la simulation ne construit aucun
  vérificateur de production et ne fetch aucun JWKS.
- **Aucune émission ici** : ce module ne signe rien, ne connaît aucune
  clé, aucun secret, aucun approbateur déclaratif de session locale.
  L'approbateur n'est jamais un paramètre : l'identité vient des claims
  signés, vérifiés par le vérificateur injecté. Émettre une preuve de
  test appartient aux tests seuls (fixture étiquetée du prototype).
- **Fail-closed** : sans vérificateur injecté (défaut ``None``, état
  actuel du produit), aperçu/dépôt/lecture fonctionnent, tout apply et
  toute action sans plan refusent ``approval_unverified``, rien n'est
  exécuté ni consommé.

Ce que la simulation modélise du recâblage cible :

1. Injection ``main -> McpServer -> AgentLoop -> WritePath`` (défaut
   ``None`` partout), jamais de clé partagée sur ce chemin.
2. Inbox : dépôt de preuve opaque via le canal humain simulé
   ``approve <id> --proof-file <texte>`` ; champs d'affichage dérivés des
   claims décodés, étiquetés **non vérifiés** ; dépôt idempotent à preuve
   égale, remplacement atomique par une assertion fraîche.
3. Plan : ingestion signée (registre figé revérifié, pré-filtre
   acteur/``sub``), vérification à l'ingestion **et** revérification à
   l'apply (expiration couvrant l'apply), nonce consommé une fois,
   plan à usage unique, rejet local déclaratif (lot B pour le signé).
4. Actions sans plan (lot A2) : undo/redo/snapshot/création liés par
   ``approval_request_id`` (= ``plan_id`` des claims) et ``action_hash``
   (= ``plan_hash``), exécutées seulement après vérification, rejeu
   idempotent par clé sans ré-exécution.
5. Ids conditionnels 135-139/585 : la simulation seule ne les
   re-prouve jamais (voir :func:`evaluer_ids_conditionnels`).

Hypothèses des portes non tranchées, prises telles que recommandées par
le plan lot A1 : G1=T1 (``claims.tool == "yourcut.plan_preview"``, outil
de la demande figée ; l'outil d'écriture de l'apply n'est qu'une
étiquette de journal), G2 (binding construit par demande, pas figé à la
construction), G4 (pas de consommateur ``jti`` câblé : la preuve est
vérifiée deux fois, l'anti-rejeu est le nonce mémoire de la simulation).
"""
from __future__ import annotations

import base64
import hashlib
import inspect
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from yourcut.catalogue.approval_verifier.verifier import (
    ApprovalVerificationError,
    ExpectedBinding,
)

__all__ = [
    "ACTIONS_SANS_PLAN",
    "IDS_CONDITIONNELS",
    "MAX_PROOF_FILE_BYTES",
    "OUTIL_DEMANDE_PLAN",
    "SCOPE_WRITE",
    "AgentLoopSim",
    "Demande",
    "ErreurSimulation",
    "McpServerSim",
    "ResultatIds",
    "analyser_proof_file",
    "construire_chaine",
    "evaluer_ids_conditionnels",
    "simuler_ids_conditionnels",
]

SCOPE_WRITE = "yourcut.mcp.write_path.approve"
# G1/T1 : seul outil connu de l'émetteur au moment de signer.
OUTIL_DEMANDE_PLAN = "yourcut.plan_preview"
MAX_PROOF_FILE_BYTES = 16_384
_NIVEAUX = frozenset({"plan", "enhanced"})
ACTIONS_SANS_PLAN = frozenset({"undo", "redo", "snapshot", "create_project"})

# Ids « garder » conditionnels (plan-correction-statuts §6) : maintien
# conditionné au recâblage réel puis à la suite test_agent_loop au vert.
# Outils lus dans docs/catalogue/agents/agent-016.json (135-139) et
# agent-067.json (585) le 2026-12-21.
IDS_CONDITIONNELS: dict[int, dict[str, str]] = {
    135: {"ai_tool": "yourcut.clip_move", "nom": "Déplacer les clips."},
    136: {"ai_tool": "yourcut.clip_split", "nom": "Couper les clips."},
    137: {"ai_tool": "yourcut.clip_split", "nom": "Diviser les clips."},
    138: {"ai_tool": "yourcut.clip_trim", "nom": "Rogner les clips."},
    139: {"ai_tool": "yourcut.clip_trim", "nom": "Raccourcir les clips."},
    585: {"ai_tool": "yourcut.captions_update",
          "nom": "Contrôle de la durée d'affichage."},
}


class ErreurSimulation(Exception):
    """Refus simulé, avec le code que le produit renverrait."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _err(code: str, message: str) -> ErreurSimulation:
    return ErreurSimulation(code, message)


def analyser_proof_file(texte: Any) -> str:
    """Contenu simulé d'un ``--proof-file`` -> preuve opaque, ou refus.

    La CLI cible lit le fichier hors bande et dépose son contenu sans
    rien émettre ni connaître de clé (plan §5.5). Ici l'appelant fournit
    le texte : un seul jeton ``b64url.b64url``, taille bornée, blanc de
    bord toléré (saut de ligne final), tout le reste refusé honnêtement.
    """
    if texte is None:
        raise _err(
            "approval_proof_required",
            "approbation d'un plan/action sans --proof-file refusée : "
            "assertion signée obtenue via la connexion Quantum requise "
            "(émission réelle = lot C, inexistant à ce jour)")
    if not isinstance(texte, str):
        raise _err("approval_unverified", "proof-file illisible : refus")
    if len(texte.encode("utf-8")) > MAX_PROOF_FILE_BYTES:
        raise _err("approval_unverified", "proof-file trop grand : refus")
    proof = texte.strip()
    if not proof or any(c.isspace() for c in proof) \
            or proof.count(".") != 1:
        raise _err("approval_unverified",
                   "proof-file illisible (un seul jeton attendu) : refus")
    body, sig = proof.split(".", 1)
    if not body or not sig:
        raise _err("approval_unverified", "proof-file illisible : refus")
    return proof


def _decoder_claims_non_verifies(proof: str) -> dict:
    """Claims décodés pour affichage/pré-filtre, **non vérifiés**.

    Même posture que le plan A1.4/G4 : décoder ne prouve rien, la
    vérification réelle a lieu à l'ingestion via le vérificateur
    injecté (la signature couvre ces claims).
    """
    try:
        body = proof.split(".", 1)[0]
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        claims = json.loads(raw.decode("utf-8"))
    except Exception:
        raise _err("approval_unverified",
                   "preuve illisible : rien déposé") from None
    if not isinstance(claims, dict):
        raise _err("approval_unverified", "preuve illisible : rien déposé")
    return claims


@dataclass(frozen=True)
class Demande:
    """Demande figée déposée dans l'inbox simulée (plan ou action)."""

    kind: str                      # "plan" | "action"
    ident: str                     # plan_id | approval_request_id
    hash_fige: str                 # plan_hash | action_hash
    project_id: Optional[str]
    actor_id: str
    approval_level: str
    tool: str                      # outil de la demande figée (G1/T1)
    target: Mapping[str, Any]
    expires_at: int                # epoch, borne de la demande
    action: Optional[str] = None
    diff_truncated: bool = False
    summary_fr: Optional[str] = None   # résumé IA, hors hash, non fiable

    def binding(self) -> ExpectedBinding:
        """Liaison attendue des claims signés (G2 : par demande)."""
        return ExpectedBinding(
            plan_id=self.ident, plan_hash=self.hash_fige,
            project_id=self.project_id or "", tool=self.tool,
            approval_level=self.approval_level, actor_id=self.actor_id,
            scope=SCOPE_WRITE)

    def resume(self) -> dict:
        return {
            "kind": self.kind, "id": self.ident, "hash": self.hash_fige,
            "project_id": self.project_id, "actor_id": self.actor_id,
            "approval_level": self.approval_level, "tool": self.tool,
            "target": dict(self.target), "expires_at": self.expires_at,
            "action": self.action, "diff_truncated": self.diff_truncated,
            "summary_fr": self.summary_fr, "summary_trusted": False,
        }


@dataclass
class _Depot:
    """Preuve déposée dans l'inbox : opaque + affichage non vérifié."""

    proof: str
    affichage_non_verifie: dict


class _WritePathSim:
    """Équivalent mémoire du WritePath durci, côté vérification seule.

    Reçoit le vérificateur injecté (ou ``None`` = fail-closed actuel).
    Deux vérifications par apply réussi : ingestion puis apply.
    Anti-rejeu : nonces consommés en mémoire (G4, magasin durable lot B).
    """

    def __init__(self, approval_verifier: Any = None) -> None:
        self.approval_verifier = approval_verifier
        self.nonces_consommes: set[str] = set()
        self.verifications = 0
        self.journal: list[dict] = []

    def verifier(self, demande: Demande, proof: str) -> dict:
        """Vérifie la preuve contre la demande figée, ou refuse.

        Retourne l'identité journalisable (``sub``, ``kid``, ``jti``,
        empreinte de ``sid``) — jamais la preuve ni le ``sid``.
        """
        if self.approval_verifier is None:
            raise _err(
                "approval_unverified",
                "aucun vérificateur d'approbation configuré : refus "
                "(fail-closed, aperçu/lecture restent disponibles)")
        claims = _decoder_claims_non_verifies(proof)
        binding = demande.binding()
        self.verifications += 1
        verifier = self.approval_verifier
        try:
            if hasattr(verifier, "verify"):
                # Vérificateur prototype catalogue (ou sa promotion A1.2).
                verified = verifier.verify(proof, binding)
                identite = {
                    "sub": verified.sub, "kid": verified.kid,
                    "jti": verified.jti, "auth_time": verified.auth_time,
                    "exp": verified.exp, "sid_sha256": verified.sid_sha256,
                }
                claims_signes = dict(verified.claims)
            elif callable(verifier):
                # Callback G2 : (claims, proof, binding) ; l'ancien
                # contrat (claims, proof) reste accepté en simulation.
                if len(inspect.signature(verifier).parameters) >= 3:
                    ok = verifier(claims, proof, binding) is True
                else:
                    ok = verifier(claims, proof) is True
                if not ok:
                    raise _err("approval_unverified",
                               "preuve refusée par le vérificateur injecté")
                # Le callback booléen ne dispense pas des liaisons
                # registre : elles sont revérifiées ici, comme WritePath.
                for nom, attendu in (
                        ("plan_id", demande.ident),
                        ("plan_hash", demande.hash_fige),
                        ("project_id", demande.project_id or ""),
                        ("tool", demande.tool),
                        ("approval_level", demande.approval_level),
                        ("actor_id", demande.actor_id),
                        ("scope", SCOPE_WRITE)):
                    if claims.get(nom) != attendu:
                        raise _err(
                            "approval_unverified",
                            f"liaison {nom} différente de la demande : refus")
                if claims.get("sub") in (demande.actor_id,
                                         "user:" + demande.actor_id):
                    raise _err("approval_self_approval",
                               "auto-approbation refusée")
                sid = claims.get("sid")
                identite = {
                    "sub": claims.get("sub"), "kid": claims.get("kid"),
                    "jti": claims.get("jti") or claims.get("nonce"),
                    "auth_time": claims.get("auth_time"),
                    "exp": claims.get("exp"),
                    "sid_sha256": hashlib.sha256(
                        str(sid).encode()).hexdigest() if sid else None,
                }
                claims_signes = claims
            else:
                raise _err("approval_unverified",
                           "vérificateur injecté inutilisable : refus")
        except ErreurSimulation:
            raise
        except ApprovalVerificationError as exc:
            raise _err(exc.code, str(exc)) from None
        except Exception:
            raise _err("approval_unverified",
                       "vérification en échec : refus fail-closed") from None
        # Cohérences minimales communes, quel que soit le vérificateur :
        # approbateur = user:sub, expiration de la preuve dans la demande.
        sub = identite.get("sub")
        if not isinstance(sub, str) or not sub \
                or claims_signes.get("approver_id") != "user:" + sub:
            raise _err("approval_unverified",
                       "approver_id != user:sub : refus")
        exp = identite.get("exp")
        if not isinstance(exp, int) or isinstance(exp, bool) \
                or exp > demande.expires_at:
            raise _err("approval_unverified",
                       "expiration de preuve hors demande figée : refus")
        return identite

    def consommer_nonce(self, jti: Any) -> None:
        if not isinstance(jti, str) or not 8 <= len(jti) <= 128:
            raise _err("approval_unverified", "nonce/jti invalide : refus")
        if jti in self.nonces_consommes:
            raise _err("approval_replay",
                       "nonce d'approbation déjà utilisé : rejeu refusé")
        self.nonces_consommes.add(jti)


class AgentLoopSim:
    """Recâblage simulé : inbox + ingestion signée + apply/actions.

    ``approval_verifier=None`` (défaut) reproduit l'état produit actuel :
    dépôt/lecture OK, apply/action refusés fail-closed. Injecter un
    vérificateur (prototype catalogue en test) simule le lot A1+A2.
    ``clock`` injectée : epoch secondes, mutable côté test pour simuler
    l'expiration entre approbation et apply.
    """

    def __init__(self, *, actor_id: str, approval_verifier: Any = None,
                 clock: Callable[[], float] = lambda: 0.0) -> None:
        if not isinstance(actor_id, str) or not actor_id.strip() \
                or actor_id.startswith("user:"):
            raise _err("invalid_argument",
                       "actor_id IA explicite requis (jamais user:*)")
        self.actor_id = actor_id
        self._clock = clock
        self._wp = _WritePathSim(approval_verifier)
        self._pending: dict[str, Demande] = {}
        self._depots: dict[str, _Depot] = {}
        self._rejets: dict[str, dict] = {}
        self._approuvees: dict[str, dict] = {}   # ident -> identité vérifiée
        self._consommees: set[str] = set()
        self._resultats_actions: dict[str, dict] = {}
        self.executions: list[str] = []          # effets simulés appliqués

    # -- accès lecture (disponibles sans vérificateur) ---------------------

    @property
    def write_path(self) -> _WritePathSim:
        return self._wp

    @property
    def journal(self) -> list[dict]:
        return [dict(e) for e in self._wp.journal]

    def list_pending(self) -> list[dict]:
        out = []
        for ident in sorted(self._pending):
            rec = self._pending[ident].resume()
            rec["approved_deposited"] = ident in self._depots
            rec["rejected"] = ident in self._rejets
            out.append(rec)
        return out

    def pending(self, ident: str) -> Optional[dict]:
        demande = self._pending.get(ident)
        return demande.resume() if demande else None

    # -- dépôt des demandes (aperçu / action) ------------------------------

    def _deposer(self, demande: Demande) -> dict:
        if demande.approval_level not in _NIVEAUX:
            raise _err("invalid_argument", "approval_level inconnu")
        if not isinstance(demande.project_id, str) \
                or not demande.project_id:
            # Le vérificateur exige un claim project_id non vide : même
            # create_project doit figer l'id du projet à créer (A2).
            raise _err("invalid_argument",
                       "project_id figé non vide requis (create_project : "
                       "id du projet à créer)")
        if demande.ident in self._pending \
                or demande.ident in self._consommees:
            raise _err("invalid_argument",
                       "identifiant de demande déjà utilisé")
        if self._clock() >= demande.expires_at:
            raise _err("plan_expired", "demande déjà expirée au dépôt")
        self._pending[demande.ident] = demande
        rec = demande.resume()
        rec["approval"] = {
            "status": "pending_human_approval",
            "channel": "proof_file",
            "next_step_fr": (
                "Obtenir une assertion signée pour cette demande exacte "
                "via la connexion Quantum, la déposer par "
                f"approve {demande.ident} --proof-file <fichier>, puis "
                "réappeler l'outil d'écriture. Sans preuve signée, "
                "rien ne sera appliqué."),
        }
        return rec

    def deposit_plan(self, *, plan_id: str, plan_hash: str,
                     project_id: str, expires_at: int,
                     approval_level: str = "plan",
                     target: Optional[Mapping[str, Any]] = None,
                     diff_truncated: bool = False,
                     summary_fr: Optional[str] = None) -> dict:
        """Aperçu figé déposé ; outil de demande = plan_preview (G1/T1)."""
        return self._deposer(Demande(
            kind="plan", ident=plan_id, hash_fige=plan_hash,
            project_id=project_id, actor_id=self.actor_id,
            approval_level=approval_level, tool=OUTIL_DEMANDE_PLAN,
            target=dict(target or {"project_id": project_id}),
            expires_at=expires_at, diff_truncated=diff_truncated,
            summary_fr=summary_fr))

    def deposit_action(self, *, action: str, approval_request_id: str,
                       action_hash: str, project_id: Optional[str],
                       expires_at: int, approval_level: str = "plan",
                       tool: Optional[str] = None,
                       target: Optional[Mapping[str, Any]] = None) -> dict:
        """Demande d'action sans plan (A2) : undo/redo/snapshot/création."""
        if action not in ACTIONS_SANS_PLAN:
            raise _err("invalid_argument", f"action sans plan inconnue : "
                                           f"{action}")
        return self._deposer(Demande(
            kind="action", ident=approval_request_id,
            hash_fige=action_hash, project_id=project_id,
            actor_id=self.actor_id, approval_level=approval_level,
            tool=tool or f"yourcut.{action}",
            target=dict(target or {"project_id": project_id}),
            expires_at=expires_at, action=action))

    # -- canal humain simulé (CLI/GUI, hors MCP) ---------------------------

    def approve_via_proof_file(self, ident: str, *,
                               proof_file_text: Any = None,
                               **interdits: Any) -> dict:
        """``approve <id> --proof-file <texte>`` simulé, mémoire seule.

        Aucun paramètre d'identité : ``approver_id``/``sub``/… en
        argument = refus explicite. Sans proof-file : refus honnête.
        Le dépôt ne vérifie rien (affichage étiqueté non vérifié) ;
        l'ingestion tranche.
        """
        if interdits:
            raise _err(
                "invalid_argument",
                "l'approbateur n'est jamais un paramètre : identité "
                "issue des claims signés uniquement "
                f"(reçu : {', '.join(sorted(interdits))})")
        demande = self._pending.get(ident)
        if demande is None:
            raise _err("plan_not_found",
                       "demande inconnue ou déjà consommée")
        proof = analyser_proof_file(proof_file_text)
        if demande.diff_truncated:
            raise _err("diff_truncated",
                       "diff tronqué : approbation refusée, l'humain ne "
                       "voit pas tout le changement")
        if self._clock() >= demande.expires_at:
            raise _err("plan_expired", "demande expirée : refaire un aperçu")
        claims = _decoder_claims_non_verifies(proof)
        affichage = {
            "approver_id": claims.get("approver_id"),
            "sub": claims.get("sub"),
            "exp": claims.get("exp"),
            "verified": False,
            "label_fr": "claims décodés, NON vérifiés à ce stade",
        }
        existing = self._depots.get(ident)
        if existing is not None and existing.proof == proof:
            return {"id": ident, "kind": demande.kind,
                    "deposited": True, "idempotent": True,
                    "display_unverified": dict(affichage)}
        # Assertion fraîche : remplacement atomique (ex. après expiration
        # de la précédente), rejet local effacé comme dans l'inbox cible.
        self._depots[ident] = _Depot(proof=proof,
                                     affichage_non_verifie=affichage)
        self._rejets.pop(ident, None)
        return {"id": ident, "kind": demande.kind, "deposited": True,
                "idempotent": False, "display_unverified": affichage}

    # Alias au contrat cible GUI/CLI du plan §5.5.
    approve_plan = approve_via_proof_file

    def reject(self, ident: str) -> dict:
        """Rejet local déclaratif (lot A) : déni ciblé, aucune écriture."""
        demande = self._pending.get(ident)
        if demande is None:
            raise _err("plan_not_found",
                       "demande inconnue ou déjà consommée")
        self._rejets[ident] = {"id": ident, "kind": demande.kind,
                               "signed": False}
        self._depots.pop(ident, None)
        return dict(self._rejets[ident])

    # -- ingestion + apply ---------------------------------------------------

    def _ingest(self, demande: Demande) -> dict:
        """Vérifie la preuve déposée contre le registre figé.

        Retourne l'identité vérifiée. Rien n'est consommé si la
        vérification échoue (plan/action restent en attente).
        """
        if demande.ident in self._rejets:
            raise _err("plan_rejected",
                       "demande rejetée par l'utilisateur : rien modifié")
        depot = self._depots.get(demande.ident)
        if depot is None:
            raise _err("plan_not_approved",
                       "aucune preuve déposée : rien modifié, rien "
                       "consommé (déposer via --proof-file)")
        if self._clock() >= demande.expires_at:
            raise _err("plan_expired", "demande expirée : refaire un aperçu")
        if demande.diff_truncated:
            raise _err("diff_truncated", "diff tronqué : refus")
        # Pré-filtre sur claims non vérifiés (G4) : acteur et
        # auto-approbation évidents ; la signature tranche ensuite.
        claims = _decoder_claims_non_verifies(depot.proof)
        if claims.get("actor_id") != self.actor_id \
                or demande.actor_id != self.actor_id:
            raise _err("approval_unverified",
                       "preuve liée à un autre acteur : refus")
        sub = claims.get("sub")
        if sub == self.actor_id or claims.get("approver_id") == self.actor_id:
            raise _err("approval_self_approval",
                       "auto-approbation refusée")
        identite = self._wp.verifier(demande, depot.proof)
        # Nonce consommé à l'ingestion seulement si cette preuve n'a pas
        # déjà été ingérée pour cette demande (assertion fraîche après
        # expiration à l'apply : nouveau jti exigé, jamais prolongation).
        deja = self._approuvees.get(demande.ident)
        if deja is None or deja.get("jti") != identite.get("jti"):
            self._wp.consommer_nonce(identite.get("jti"))
            self._approuvees[demande.ident] = identite
            self._wp.journal.append({
                "kind": "plan_approved" if demande.kind == "plan"
                        else "action_approved",
                "id": demande.ident, "hash": demande.hash_fige,
                "project_id": demande.project_id,
                "approver_id": "user:" + str(identite["sub"]),
                "sub": identite["sub"], "kid": identite["kid"],
                "jti": identite["jti"],
                "sid_sha256": identite["sid_sha256"],
                "approval_level": demande.approval_level,
                "tool": demande.tool,
                "proof_expires_at": identite["exp"],
            })
        return identite

    def _consommer(self, ident: str) -> None:
        self._pending.pop(ident, None)
        self._depots.pop(ident, None)
        self._rejets.pop(ident, None)
        self._approuvees.pop(ident, None)
        self._consommees.add(ident)

    def apply_plan(self, plan_id: str, plan_hash: str, *,
                   tool: Optional[str] = None,
                   approval_level: str = "plan",
                   effet: Optional[str] = None) -> dict:
        """Apply simulé : ingestion signée + revérification, ou refus.

        ``tool`` = outil d'écriture appelant (étiquette journal, G1/T1) ;
        la liaison signée porte sur l'outil de la demande figée.
        """
        demande = self._pending.get(plan_id)
        if demande is None or demande.kind != "plan":
            raise _err("plan_not_found",
                       "plan inconnu ou déjà consommé : preuve non "
                       "rejouable")
        if plan_hash != demande.hash_fige:
            raise _err("plan_hash_mismatch",
                       "hash différent du plan présenté : rien appliqué")
        if approval_level != demande.approval_level:
            raise _err("plan_not_approved",
                       "niveau différent de la demande figée : refus")
        identite = self._ingest(demande)
        # Revérification à l'apply : l'expiration doit couvrir l'apply,
        # pas seulement l'approbation (cause racine, plan §1.1). Un
        # échec ici ne consomme pas le plan : assertion fraîche possible.
        depot = self._depots[plan_id]
        try:
            identite_apply = self._wp.verifier(demande, depot.proof)
        except ErreurSimulation as exc:
            raise _err("plan_not_approved",
                       f"revérification à l'apply refusée ({exc.code}) : "
                       "rien modifié, déposer une assertion fraîche") \
                from None
        if identite_apply.get("jti") != identite.get("jti"):
            raise _err("plan_not_approved",
                       "preuve changée entre ingestion et apply : refus")
        self._consommer(plan_id)
        effet = effet or f"apply:{plan_id}"
        self.executions.append(effet)
        self._wp.journal.append({
            "kind": "plan_applied", "id": plan_id, "hash": plan_hash,
            "project_id": demande.project_id,
            "approver_id": "user:" + str(identite["sub"]),
            "write_tool_label": tool, "effet": effet,
        })
        return {"applied": True, "plan_id": plan_id,
                "approver_id": "user:" + str(identite["sub"]),
                "effet": effet, "replayed": False}

    def execute_action(self, approval_request_id: str, *,
                       idempotency_key: str,
                       executor: Optional[Callable[[], dict]] = None
                       ) -> dict:
        """Action sans plan signée (A2) : vérifiée, unique, rejouable.

        Sans preuve ou preuve forgée : refus, ``executor`` jamais appelé.
        Même ``idempotency_key`` ensuite : résultat stocké, sans
        ré-exécution ni revérification (comportement cible existant).
        """
        cle = hashlib.sha256(
            f"action:{idempotency_key}".encode()).hexdigest()
        if cle in self._resultats_actions:
            stocke = self._resultats_actions[cle]
            if stocke["approval_request_id"] != approval_request_id:
                raise _err("idempotency_conflict",
                           "même idempotency_key, autre demande : refus")
            resultat = dict(stocke["result"])
            resultat["replayed"] = True
            return resultat
        demande = self._pending.get(approval_request_id)
        if demande is None or demande.kind != "action":
            raise _err("approval_not_found",
                       "demande d'action inconnue ou déjà consommée")
        identite = self._ingest(demande)
        # Même double vérification que le plan : expiration à l'exécution.
        depot = self._depots[approval_request_id]
        try:
            self._wp.verifier(demande, depot.proof)
        except ErreurSimulation as exc:
            raise _err("plan_not_approved",
                       f"revérification à l'exécution refusée "
                       f"({exc.code}) : rien exécuté") from None
        resultat = dict(executor()) if executor is not None else {
            "action": demande.action, "project_id": demande.project_id}
        resultat.setdefault("replayed", False)
        resultat["approver_id"] = "user:" + str(identite["sub"])
        self.executions.append(f"action:{demande.action}:{demande.ident}")
        self._resultats_actions[cle] = {
            "approval_request_id": approval_request_id,
            "result": dict(resultat)}
        self._consommer(approval_request_id)
        return resultat

    def resume(self) -> dict:
        """État JSON-sérialisable, sans preuve ni sid (journal inclus)."""
        return {
            "actor_id": self.actor_id,
            "verifier_injected": self._wp.approval_verifier is not None,
            "pending": self.list_pending(),
            "executions": list(self.executions),
            "verifications": self._wp.verifications,
            "nonces_consommes": sorted(self._wp.nonces_consommes),
            "journal": self.journal,
        }


class McpServerSim:
    """Maillon ``McpServer`` de l'injection simulée (plan §5.2).

    Aucun outil MCP n'expose approve ni le dépôt de preuve : seuls
    l'aperçu, la lecture et l'apply passent par ici ; l'approbation
    reste le canal humain (``approve_via_proof_file`` de la boucle,
    hors MCP dans le produit).
    """

    def __init__(self, *, actor_id: str, approval_verifier: Any = None,
                 clock: Callable[[], float] = lambda: 0.0) -> None:
        self.actor_id = actor_id
        self._approval_verifier = approval_verifier
        self._clock = clock
        self._loop: Optional[AgentLoopSim] = None

    @property
    def agent_loop(self) -> AgentLoopSim:
        if self._loop is None:
            self._loop = AgentLoopSim(
                actor_id=self.actor_id,
                approval_verifier=self._approval_verifier,
                clock=self._clock)
        return self._loop


def construire_chaine(*, actor_id: str, approval_verifier: Any = None,
                      clock: Callable[[], float] = lambda: 0.0
                      ) -> McpServerSim:
    """``main()`` simulé : construit et injecte, ou fail-closed.

    Défaut ``None`` = état produit actuel (aucun point d'injection,
    lot C inexistant) : démarrage lecture/aperçu, apply refusé.
    En production cible, ``main`` construirait le vérificateur épinglé
    (JWKS paresseux) ; la simulation ne fetch rien et n'en construit
    aucun : l'appelant injecte, ou pas.
    """
    return McpServerSim(actor_id=actor_id,
                        approval_verifier=approval_verifier, clock=clock)


@dataclass(frozen=True)
class ResultatIds:
    """Verdict ids conditionnels : jamais re-prouvés par la simulation."""

    statut: str                    # "conditionnel_non_reprouve" | ...
    ids: tuple
    detail: Mapping[int, Mapping[str, Any]] = field(default_factory=dict)
    totaux_si_retrogrades: Mapping[str, int] = field(default_factory=dict)

    def resume(self) -> dict:
        return {"statut": self.statut, "ids": list(self.ids),
                "detail": {str(k): dict(v) for k, v in self.detail.items()},
                "totaux_si_retrogrades": dict(self.totaux_si_retrogrades)}


def evaluer_ids_conditionnels(*, simulation_ok: bool,
                              suite_agent_loop_verte: bool = False,
                              emission_quantum_reelle: bool = False
                              ) -> ResultatIds:
    """Ids 135-139/585 : ce qu'il faudrait pour lever le conditionnel.

    Règle du plan-correction §6 / plan agent-loop §8 : re-preuve
    seulement après recâblage réel (A1+A2) **et** suite
    ``test_agent_loop`` au vert sur arbre stabilisé ; l'émission Quantum
    réelle (lot C) distingue en outre « prouvé par double étiqueté » de
    « prouvé en production ». Une simulation verte, seule, ne change
    aucun statut : les 6 ids restent conditionnels, risque 16 -> 10
    prouvées IA si le recâblage n'aboutit pas.
    """
    detail = {i: {**meta, "statut": "disponible_prouvee_ia (conditionnel)"}
              for i, meta in IDS_CONDITIONNELS.items()}
    if simulation_ok and suite_agent_loop_verte and emission_quantum_reelle:
        statut = "reprouvable_en_production"
    elif simulation_ok and suite_agent_loop_verte:
        statut = "reprouvable_par_double_etiquete_pas_en_production"
    else:
        statut = "conditionnel_non_reprouve"
    return ResultatIds(
        statut=statut, ids=tuple(sorted(IDS_CONDITIONNELS)), detail=detail,
        totaux_si_retrogrades={"disponible_prouvee_ia": 10,
                               "si_maintenus": 16})


def simuler_ids_conditionnels(
        fournisseur_preuve: Callable[[Demande], str], *,
        approval_verifier: Any, actor_id: str = "agent-sim",
        clock: Callable[[], float] = lambda: 0.0,
        project_id: str = "proj-sim", expires_at: int = 0) -> dict:
    """Scénario plan->proof-file->apply par id conditionnel, en mémoire.

    ``fournisseur_preuve(demande_figee) -> texte proof-file`` : dans le
    produit ce serait l'assertion Quantum déposée par l'humain ; en test,
    la fixture étiquetée. La simulation n'émet rien. Chaque id est
    exercé via son outil d'écriture, liaison signée sur la demande
    figée (G1/T1). Le résultat reste un scénario simulé : voir
    :func:`evaluer_ids_conditionnels` pour le statut, inchangé.
    """
    loop = AgentLoopSim(actor_id=actor_id,
                        approval_verifier=approval_verifier, clock=clock)
    resultats: dict[int, dict] = {}
    for ident_id, meta in sorted(IDS_CONDITIONNELS.items()):
        plan_id = f"plan-id-{ident_id}"
        loop.deposit_plan(plan_id=plan_id, plan_hash=f"hash-id-{ident_id}",
                          project_id=project_id, expires_at=expires_at)
        demande = loop._pending[plan_id]
        try:
            loop.approve_via_proof_file(
                plan_id, proof_file_text=fournisseur_preuve(demande))
            out = loop.apply_plan(plan_id, demande.hash_fige,
                                  tool=meta["ai_tool"],
                                  effet=f"id-{ident_id}:{meta['ai_tool']}")
            resultats[ident_id] = {"ok": True, **meta, **out}
        except ErreurSimulation as exc:
            resultats[ident_id] = {"ok": False, **meta,
                                   "code": exc.code, "message": exc.message}
    ok = all(r["ok"] for r in resultats.values())
    return {
        "simulation_ok": ok,
        "resultats": resultats,
        "executions": list(loop.executions),
        "verifications": loop.write_path.verifications,
        "ids": evaluer_ids_conditionnels(simulation_ok=ok).resume(),
    }

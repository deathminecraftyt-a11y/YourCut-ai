# Prototype — réconciliation opérateur authentifiée (simulé)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/publish_reconcile_sim/` (`reconcile.py`,
`__init__.py`, `tests/test_reconcile.py`). **Logique pure, aucun
câblage produit, aucun commit/push** : grep vérifié, 0 référence à
`publish_reconcile_sim` hors de sa zone. Comble le « non prouvé » de
`claim-send-sim.md` : sa `reconcile()` explicite n'exigeait aucune
preuve (« Réconciliation sans preuve dans la simulation… Au
branchement : authentification opérateur + journal d'audit »). Ici,
cette authentification, cette preuve et ce journal sont modélisés —
toujours en simulation, injectés, sans plateforme ni auth réelles.
Publication IA : préparation seulement ; MCP en dernier, inchangé.

## Contrat simulé (la seule sortie de `send_uncertain`)

```
register(UncertainJob)      job_id, projet, plateforme, request_hash
                            (clé de déduplication), révision,
                            attempt_started_at, uncertain_since
reconcile_sent(credential, job_id, evidence, expected_revision)
  1. authentificateur injecté : credential opaque -> identité stricte
     (operator_id, roles, projects, platforms, mfa_verified,
     expires_at) ; absent/inconnu/en erreur/malformé -> refus
  2. autorisation : rôle publish_reconciler + projet ET plateforme du
     job dans le périmètre, step-up mfa_verified, session non expirée
  3. état send_uncertain + révision attendue exacte (sinon
     invalid_transition / stale_revision)
  4. preuve confirmed_sent stricte : clés exactes, liée job/plateforme/
     dedup_key=request_hash, publish_id valide, platform_status dans
     {published, private, unlisted, scheduled}, published_at >=
     tentative, checked_at frais (<= 900 s, après l'incertitude),
     evidence_id jamais rejoué, vérificateur injecté == True exact
  -> sent (révision+1) ; une proposition non-envoyé en cours est
     annulée par la preuve d'envoi (journalisée proposal_overridden)
propose_not_sent(...)       1er contrôle : preuve confirmed_not_sent
                            (recherche exhaustive, result_count=0,
                            fenêtre couvrant tentative->incertitude)
                            -> job TOUJOURS send_uncertain, proposition
                            avec expiration (600 s)
confirm_not_sent(credential, job_id, proposal_id, evidence, ...)
                            2e contrôle : opérateur DISTINCT du
                            proposant + SA propre preuve d'absence,
                            postérieure à la proposition
                            -> prepared, next_action=
                            manual_reapproval_required
withdraw_proposal(...)      retire la proposition, reste incertain
```

**Jamais de renvoi automatique** : le module ne connaît aucun sender,
ne fait aucun réseau (garde par test sur la source). `prepared` après
double contrôle ne déclenche rien : tout nouvel envoi repasse par le
claim et une approbation fraîche. **Fail-closed** : preuve ambiguë
(clé inconnue/manquante, liaison fausse, statut inconnu, fenêtre
incomplète, résultat non nul, dates incohérentes), périmée, rejouée,
non confirmée par le vérificateur (absent, `False`, truthy non-`True`,
exception), opérateur non authentifié/non autorisé/sans step-up/
session expirée -> refus codé `ReconcileRefusal(code, stage)`, job
inchangé, preuve non consommée (sauf preuve acceptée, anti-rejeu).
L'authentification précède toute sonde d'état (pas d'IDOR) ; les
messages d'exception injectés ne sont jamais propagés.

**Journal d'audit sans secret**, append-only, chaîné par hash
(`verify_audit_chain()`, altération détectée par test) : seq, ts,
événement, job_id, empreinte opérateur (SHA-256 tronquée, jamais
l'`operator_id`), outcome (y compris `refused:<code>`), empreinte de
la preuve (jamais la preuve brute), `publish_id` (public), raison en
code énuméré (texte libre refusé). Ni credential, ni preuve, ni
secret dans le journal ni dans les refus (canari testé).

**Concurrence** : verrou par instance autour de chaque transition ;
8 threads `reconcile_sent` = exactement 1 gagnant, 7 refus
(`invalid_transition`/`stale_revision`), révision +1 une seule fois ;
course propose/sent = `sent` au final dans tous les ordres.

## Décisions de simulation (à trancher au branchement)

- **Double contrôle seulement pour « non-envoyé »** : c'est le sens
  dangereux (il rouvre la route d'envoi, risque de doublon public).
  `confirmed_sent` à un seul opérateur + `publish_id` vérifié suffit :
  il ferme la route. Alternative à arbitrer : double contrôle partout.
- **Preuve = structure locale + vérificateur injecté** : la simulation
  valide la forme, la liaison, la fraîcheur et l'anti-rejeu ; la
  vérité plateforme (le `publish_id` existe, la recherche est
  réellement exhaustive) appartient au vérificateur injecté. Au
  branchement : lookup/recherche par plateforme sur la clé de
  déduplication `job_id`/`request_hash`, classification des statuts.
- **Authentificateur injecté** : identité et périmètres arrivent de
  l'extérieur ; au branchement, auth Quantum réelle (session, step-up
  réel, révocation), jamais un credential accepté tel quel.
- **Empreinte opérateur non salée** (SHA-256 tronquée) : pseudonyme
  faible si les `operator_id` sont devinables ; au branchement, HMAC
  avec clé serveur, journal durable append-only hors processus.
- **État mémoire, verrou par processus** : proposition, preuves
  consommées et journal ne survivent pas au redémarrage ; au
  branchement, persistance transactionnelle avec la transition du job
  (même commit que le store jobs) et CAS multi-processus.
- Authentificateur et vérificateur appelés sous verrou : acceptable en
  simulation, à sortir du verrou (avec re-vérification CAS) si les
  appels réels sont lents.

## Preuve (sorties exactes, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.publish_reconcile_sim.tests.test_reconcile
# Ran 20 tests in 0.096s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.claim_send_sim.tests.test_claim
# Ran 20 tests in 2.328s — OK   (non-régression, lecture seule)
```

20 tests : `sent` avec preuve vérifiée (révision, trace, chaîne
d'audit) ; double contrôle complet (proposition = toujours
`send_uncertain`, confirmation par 2e opérateur -> `prepared`,
`resend:none`) ; preuve d'envoi annulant une proposition ; retrait de
proposition ; opérateurs refusés (absent, inconnu, exception canari,
sans rôle, hors périmètre, sans step-up, session expirée, identité
malformée — vérificateur jamais sondé) ; preuves ambiguës (15 cas
sent, 6 cas absence) ; preuve périmée/non vérifiée (vérificateur
absent/`False`/truthy/exception) sans consommation ; rejeu d'`evidence_id`
refusé ; double contrôle exigé (sans proposition, même opérateur,
`proposal_id` forgé, double proposition) ; 2e preuve antérieure à la
proposition refusée ; proposition expirée journalisée ; transitions/
révision/job inconnu/raison libre refusés ; `register` strict ; audit
sans secret (canari, credentials, `operator_id` absents) et chaîne
intacte/altération détectée ; concurrence 8 threads (1 gagnant) et
course propose/sent ; garde source (aucun sender/réseau/câblage).

## Non prouvé / limites

- **Plateformes réelles non vérifiées** : aucun lookup/recherche
  YouTube ou autre, aucune sémantique réelle de statut, d'exhaustivité
  de recherche ni de clé de déduplication fournisseur.
- **Auth Quantum non vérifiée** : aucun authentificateur réel, ni
  session, step-up, périmètres ou révocation réels ; les doubles de
  test ne prouvent que le contrat d'interface.
- Aucun câblage : ni `claim_send_sim.reconcile()` remplacée, ni store
  jobs, ni `agent_loop`/`publish`, ni MCP (dernier, inchangé) ; la
  production reste sans route de réconciliation tant que ce prototype
  n'est pas branché et prouvé sur surfaces réelles.
- Durabilité/multi-processus, HMAC d'audit, appels injectés hors
  verrou : voir décisions de simulation ci-dessus.

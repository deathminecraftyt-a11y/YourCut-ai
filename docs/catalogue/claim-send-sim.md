# Prototype — claim_send enchaîné à l'approbation (simulé)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/claim_send_sim/` (`claim.py`, `__init__.py`,
`tests/test_claim.py`). **Simulation mémoire/tmp, aucun câblage produit,
aucun commit/push** : grep vérifié, 0 référence à `claim_send_sim` hors
de sa zone. Prolonge `approval-chain-sim.md` (qui s'arrête à la
création du job `prepared`, mode publish ; son « non prouvé » nommait
ce chaînon) avec `jobs-idempotence-v2.md` (`prepared → sending → sent`,
claim CAS, `send_uncertain`) et `approval-policy-prototype.md`
(réévaluation, hash liant). Skill : `vibe-coding-security-audit`
(autorisation par ressource/IDOR, validation serveur, aucun secret
journalisé — ni preuve, ni jti, ni jeton de ticket, ni message
d'exception du sender dans les résultats/traces).

**Aucun mint, aucun envoi réel** : `claim.py` ne signe rien, n'importe
ni la fixture ni une clé privée (garde par test sur la source). Les
preuves (création et envoi) arrivent de l'extérieur ; en test, seul le
double étiqueté `approval_verifier/tests/fixtures_test_only.py` les
fabrique, et le sender est un double compteur injecté. Vérificateur,
magasin `jti` et magasin jobs sont injectés — les mêmes instances que
la chaîne, sur fichiers tmp.

## Ordre du claim (le contrat prouvé)

```
register(prepared, job)   ticket émis après cohérence demande<->job
                          (projet, outil, request_hash ; empreintes
                          re-dérivées, demande forgée refusée)
schedule(ticket)          prepared -> scheduled (optionnel)
send(ticket, proof, current_state, sender, expected_revision?)
  1. ticket connu du registre, non altéré (sinon unknown_send_ticket :
     aucun claim forgé, aucune sonde d'état — IDOR)
  2. pré-contrôle d'état, avant toute preuve :
       sent           -> already_sent (aucun renvoi, preuve non brûlée)
       send_uncertain -> send_uncertain_no_resend
       sending        -> claim_in_progress
       autre          -> invalid_transition
       expected_revision périmée -> stale_state (preuve non brûlée)
  3. réévaluation policy sur current_state AU CLAIM
       niveau changé -> level_changed_on_reevaluation
       hash changé   -> binding_hash_changed   (job intact, jti intact)
  4. niveau none : preuve interdite ; plan/enhanced : preuve FRAÎCHE
     obligatoire, vérificateur absent -> approval_unverified,
     jti_consumer interdit à l'init (G4), liaison exacte vérifiée
     (plan, binding_hash, projet, outil, niveau, acteur, scope)
  5. jti v2 consume(signature_verified=True) puis verify_consumed
     (réutiliser la preuve de création = approval_replay)
  6. jobs v2 claim_send CAS prepared|scheduled -> sending, avec
     approval_level_now / plan_approved_now DÉRIVÉS des étapes 3-5,
     jamais un booléen fourni par l'appelant
  7. sender(request) appelé UNE fois, après le claim, hors verrou
     (request sans preuve/jti/jeton ; job_id + request_hash = clé de
     déduplication fournisseur au branchement)
  8. issue : publish_id valide -> sent
             SendNotDeparted   -> retour prepared (échec avant départ)
             SendUncertain / exception inconnue / publish_id invalide
                               -> send_uncertain, aucun renvoi
reconcile(ticket, confirmed_sent+publish_id | confirmed_not_sent)
                          seule sortie de send_uncertain, explicite
```

Résultat : `outcome` (`sent`, `already_sent`,
`send_failed_before_departure`, `send_uncertain`, `scheduled`,
`reconciled_sent`, `reconciled_not_sent`), job, niveau, `binding_hash`,
empreinte HMAC du `jti` d'envoi, trace d'étapes. Tout refus est un
`ClaimRefusal(code, stage)` fail-closed ; codes des prototypes
préservés (`approval_replay`, `approval_step_up_required`,
`binding_hash_changed`, `stale_state`, `invalid_transition`, …).

## Décisions de simulation (à trancher au branchement)

- **Preuve fraîche au claim** pour `plan`/`enhanced`, y compris depuis
  `scheduled` : la programmation ne contourne pas l'approbation
  d'envoi, et la preuve de création (déjà brûlée) ne peut pas servir
  deux fois. Alternative future à arbitrer : fenêtre d'envoi
  pré-autorisée portée par les claims de la preuve de création, pour
  les envois programmés sans humain présent.
- **Ticket = capacité de simulation** (registre mémoire, jeton opaque,
  dédupliqué par job). Le store jobs v2 n'expose ni l'acteur ni la clé
  scopée du job : l'appartenance ticket↔job n'est donc pas
  revérifiable durablement ici, et après redémarrage il faut
  ré-enregistrer (l'ancien ticket est refusé). Au branchement : `peek`
  acteur/clé scopée dans le store, ou claim portant l'acteur vérifié
  contre la ligne du job — même manque que le `peek` de rejeu noté
  dans `approval-chain-sim.md`.
- **`SendNotDeparted` est une assertion du sender** (échec prouvé
  avant tout départ, ex. validation locale) : la simulation ne peut
  pas la vérifier, elle fait confiance au contrat. Tout le reste —
  timeout, exception inconnue, réponse sans `publish_id` valide — est
  `send_uncertain`. Au branchement : idempotence côté fournisseur
  (`job_id`/`request_hash`) et classification des erreurs par
  plateforme.
- **Retour `prepared` même depuis `scheduled`** après échec avant
  départ : la programmation est à refaire explicitement, pas de
  reprogrammation silencieuse. La preuve du claim échoué reste brûlée :
  chaque tentative d'envoi consomme une approbation fraîche.
- **Crash pendant le sender** : `BaseException` non interceptée, job
  laissé `sending` ; réouverture du store → `send_uncertain` (reprise
  jobs v2), renvoi refusé, réconciliation explicite seulement.
- **Réconciliation sans preuve** dans la simulation : assertion
  opérateur explicite (`confirmed_sent` exige le `publish_id`
  confirmé). Au branchement : authentification opérateur + journal
  d'audit avant de rouvrir la route d'envoi.
- Course inter-instance : le CAS du store garantit un seul sender ;
  le perdant peut avoir brûlé sa preuve d'envoi avant de perdre le CAS
  (direction sûre, nouvelle approbation).

## Preuve (sorties exactes, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.claim_send_sim.tests.test_claim
# Ran 20 tests in 2.484s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_chain_sim.tests.test_chain \
  yourcut.catalogue.approval_policy.tests.test_policy \
  yourcut.catalogue.jobs_idempotence_v2.test_store \
  yourcut.catalogue.jti_store_v2.test_store \
  yourcut.catalogue.jti_store_v2.test_durable \
  yourcut.catalogue.approval_verifier.tests.test_verifier
# Ran 133 tests in 3.237s — OK   (non-régression)
```

20 tests, sender compteur à chaque fois (appels exacts assertés) :
chaîne complète brouillon privé `plan` jusqu'à `sent` (trace exacte,
aucune preuve/jeton dans résultat ni requête sender) ; `enhanced`
public, step-up manquant refusé sans brûler puis même jti renforcé
accepté ; preuve de création réutilisée au claim = `approval_replay`
sans envoi ; `none` sans preuve et preuve refusée ; état changé même
niveau (`binding_hash_changed`) et escalade de niveau au claim
(`publish_update` devenu public), preuve d'envoi intacte et réutilisée
avec succès sur l'état d'origine ; preuve absente et vérificateur
absent fail-closed ; révision attendue périmée refusée avant brûlage ;
ticket forgé/altéré/d'une autre simulation refusé (`unknown_send_ticket`),
register d'un job étranger refusé ; échec avant départ → retour
`prepared` + `error_code`, preuve brûlée (rejeu refusé), nouvel envoi
avec preuve fraîche → `sent` ; `send_uncertain` (explicite, exception
inconnue au message canari jamais propagé, `publish_id` invalide) sans
aucun renvoi (compteur figé), réconciliation `confirmed_not_sent` →
`prepared` puis envoi réussi, `confirmed_sent` → `sent` ; gardes de
réconciliation ; retry après `sent` = `already_sent` sans renvoi ni
brûlage (preuve réutilisée sur un autre job) ; crash sender
(`KeyboardInterrupt`) → `sending`, redémarrage stores tmp →
`send_uncertain`, ancien ticket refusé, ré-enregistrement, renvoi
refusé, réconciliation puis envoi ; `scheduled` (programmé privé =
`enhanced`) claim réévalué, échec avant départ → `prepared`,
reprogrammation explicite → `sent` ; concurrence 8 threads même
ticket et 2 instances même fichier store = exactement 1 appel sender,
1 `sent` ; garde source (aucun mint/fixture/import produit).

## Non prouvé / limites

- Aucun câblage : ni `agent_loop`/`write_path`/`publish`, ni sender
  plateforme réel, ni émission Quantum réelle (lot C, JWKS réel), ni
  scopes produit ; la production reste fail-closed sans vérificateur.
- Approbation d'envoi programmée sans humain : non modélisée (preuve
  fraîche exigée, voir décisions) ; fenêtre pré-autorisée = lot à
  arbitrer.
- Ticket mémoire et verrou par processus : la durabilité
  ticket↔acteur exige le `peek` store jobs (acteur/clé scopée) au
  branchement ; multi-processus réel non testé (2 instances même
  processus), crash pendant `COMMIT` délégué à SQLite WAL.
- Honnêteté du sender (`SendNotDeparted`) et provenance de
  `current_state`/`actor_id` non forgeables : lots identité,
  consentement et intégrations plateforme, inchangés.

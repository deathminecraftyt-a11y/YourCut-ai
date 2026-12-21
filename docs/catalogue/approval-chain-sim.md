# Prototype — Chaîne d'approbation intégrée simulée

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/approval_chain_sim/` (`chain.py`, `__init__.py`,
`tests/test_chain.py`). **Simulation mémoire/tmp, aucun câblage produit,
aucun commit/push** : grep vérifié, 0 import de `approval_chain_sim`
hors de sa zone. Sources : `approval-policy-prototype.md` (niveaux,
hash liant), `plan-lot-a1-verificateur.md` (G1 liaison outil, G4
`jti_consumer` interdit), `jti-store-v2.md` (consommation durable),
`jobs-idempotence-v2.md` (rejeu avant refus, clé scopée). Skill :
`vibe-coding-security-audit` (autorisation par ressource/IDOR,
validation serveur, bornes avant coût, aucun secret journalisé).

**Aucun mint hors tests** : `chain.py` ne signe rien, n'importe ni la
fixture ni une clé privée (garde par test sur la source). La preuve
arrive de l'extérieur ; en test, seul le double étiqueté
`approval_verifier/tests/fixtures_test_only.py` la fabrique (seed
publique, issuer réservé). Vérificateur, magasin `jti` et magasin jobs
sont injectés ; les tests utilisent `DurableJtiStore` + `JobStoreV2`
sur fichiers tmp.

## Ordre de la chaîne (le contrat prouvé)

```
prepare(tool, arguments, state, plan, project, actor, idempotency_key)
  1. policy.resolve -> niveau none|plan|enhanced + binding_hash
     (refus policy = ChainRefusal stage=policy, rien d'autre ne tourne)
execute(prepared, proof, current_state)   [verrou de simulation]
  2. rejeu connu : même clé scopée (projet+outil+acteur+clé)
       même request_hash -> job existant, replayed=True
         (avant preuve/état : sémantique jobs v2, même acteur scopé)
       request_hash différent -> idempotency_conflict, preuve non brûlée
  3. réévaluation policy sur current_state
       niveau changé -> level_changed_on_reevaluation
       hash changé   -> binding_hash_changed        (jti NON brûlé)
  4. niveau none : preuve interdite (proof_not_required_for_none_level),
     job créé sans preuve ; plan/enhanced : preuve obligatoire
     (approval_proof_required), vérificateur absent -> approval_unverified
  5. verifier.verify(proof, ExpectedBinding{plan_id,
       plan_hash = binding_hash policy, project_id, tool,
       approval_level, actor_id, scope write_path.approve})
  6. pré-contrôle job (champs chemin/secret, taille) avant de brûler
  7. jti v2 consume(signature_verified=True) puis verify_consumed
  8. jobs v2 start(plan_approved=True seulement ici) -> queued/prepared
```

Résultat : niveau, `binding_hash`, job, `replayed`, empreinte HMAC du
`jti` (jamais le `jti` ni la preuve), trace d'étapes. Tout refus est un
`ChainRefusal(code, stage)` fail-closed ; les codes des prototypes sont
préservés (`approval_unverified`, `approval_expired`,
`approval_step_up_required`, `approval_self_approval`,
`approval_replay`, `jti_revoked`, `idempotency_conflict`, codes policy).

## Décisions de simulation (à trancher au branchement)

- **`plan_hash` des claims = `binding_hash` policy** : la preuve lie
  outil + niveau + arguments + état + plan + version de politique. Un
  hash différent, un autre projet/acteur/outil/niveau/plan = refus de
  liaison du vérificateur, `jti` non brûlé (retry valide prouvé).
- **Scope unique** `yourcut.mcp.write_path.approve`, même pour
  `publish_create` (approbation de plan) ; le scope
  `export.publish.approve` séparé reste le lot B. Liaison `tool` =
  outil policy concret (analogue G1 à confirmer côté produit).
- **`jti_consumer` interdit** à l'initialisation
  (`verifier_jti_consumer_forbidden`, G4) : `verify` peut être rejoué,
  la consommation est l'étape 7, unique et explicite.
- **Rejeu après redémarrage** : l'index clé scopée → job est en mémoire
  de simulation. Nouvelle chaîne sur les mêmes stores tmp : même preuve
  = `approval_replay` fermé (aucun doublon), preuve fraîche même clé =
  job existant retrouvé via le store jobs (`replayed=True`, `jti`
  brûlé). Le branchement réel exige un `peek` par clé scopée dans le
  store jobs pour rejouer avant consommation après redémarrage.
- **Brûler avant créer** : si `start` échoue après consommation, le
  `jti` reste brûlé (direction sûre, nouvelle approbation) ; les refus
  prévisibles (params interdits/trop gros) sont pré-contrôlés à
  l'étape 6 pour ne pas brûler.
- **Demande figée re-dérivée** : `execute` recalcule `request_hash` et
  clé scopée ; un `PreparedApproval` forgé (ex. clé scopée d'autrui)
  est refusé `invalid_argument`. Preuve bornée à 16 Kio, horloge
  injectée validée, copies profondes à `prepare`.

## Preuve (sorties exactes, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_chain_sim.tests.test_chain
# Ran 26 tests in 2.180s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_policy.tests.test_policy \
  yourcut.catalogue.jti_store_v2.test_store \
  yourcut.catalogue.jti_store_v2.test_durable \
  yourcut.catalogue.jobs_idempotence_v2.test_store \
  yourcut.catalogue.approval_verifier.tests.test_verifier
# Ran 107 tests in 2.281s — OK   (30 + 28 + 39 + 10, non-régression)
```

26 tests : chaîne complète `plan` (brouillon privé) et `enhanced`
(public + step-up), `none` sans preuve et preuve refusée, mode
`publish` → `prepared` ; refus policy (inconnu, joker, consentement) ;
preuve absente/forgée/hash différent/cross-projet-acteur-outil-niveau-
plan/auto-approbation/expirée/step-up manquant, chacun sans brûler le
`jti` ni la clé job (retry valide prouvé) ; vérificateur absent
fail-closed, `jti_consumer` interdit ; état changé même niveau
(`binding_hash_changed`) et escalade de niveau
(`level_changed_on_reevaluation`), `jti` intact ; mutation appelant
après `prepare` sans effet ; rejeu même clé+preuve = même job (aussi
sans preuve, état changé), conflit même clé autre requête preuve
intacte, rejeu `jti` autre clé = `approval_replay` sans second job,
tombstone révoqué = `jti_revoked`, pré-contrôle job sans brûler ;
concurrence 8 threads même clé = 1 créé + 7 rejeux même job, même
preuve clés différentes = 1 succès + 7 `approval_replay` ;
redémarrage simulé (stores tmp rouverts) fail-closed puis job retrouvé ;
autre acteur ne peut ni rejouer ni sonder ; demande forgée et preuve
géante refusées ; garde source (aucun mint/fixture/import produit).

## Non prouvé / limites

- Aucun câblage : ni `agent_loop`/`write_path`/`publish`, ni émission
  Quantum réelle (lot C, JWKS réel), ni scopes produit ; la production
  reste fail-closed sans vérificateur, comme avant ce prototype.
- `claim_send` (réévaluation à l'envoi `prepared → sending`) non
  enchaîné : la chaîne s'arrête à la création du job.
- Index de rejeu mémoire et verrou par processus : deux processus sur
  les mêmes stores restent sûrs (jti durable + unicité jobs) mais un
  rejeu inter-processus échoue fermé au lieu de renvoyer le job —
  `peek` scopé à ajouter au store jobs au branchement.
- Identité/consentement en amont (qui fournit `actor_id`, état,
  appartenance de façon non forgeable) : lots identité/consentement,
  inchangés. Coût Ed25519 Python pur : 1 vérification par exécution
  non rejouée (suite complète 26 tests ≈ 2,2 s, mint de test inclus).

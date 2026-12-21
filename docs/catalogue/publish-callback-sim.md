# Prototype contrat callback publish — approbation (simulation)

Date : 2026-12-21. Sources : `plan-corrections-qa-a1.md` §4 G2
(binding par appel, interdiction de partage publish, `TypeError`
fail-closed) et §1 (non-burn `jti`, types `v=1.0`/`scope` non-hashable),
`approval-policy-prototype.md` (niveaux `plan`/`enhanced`, publish
public/programmé = renforcée). Code relu : `export/publish.py`
`_verify_proof` (appel 2 arguments, toute exception → `False`),
`approval_verifier_v2` `as_write_path_callback` (phases approve/apply).
Skill : `root-cause-debugger` — reproduction du piège, cause racine,
contrat, preuve.

**Prototype catalogue, logique pure, non câblé** : aucun fichier produit
touché, aucun mint, aucune signature, aucun réseau, aucun commit/push.
Grep vérifié : 0 import de `publish_callback_sim` hors de sa zone.

## Reproduction / cause racine

Le vérificateur production reçoit un binding par appel : callback
`(claims, proof, binding)`. Publish (lot B) appelle
`approval_verifier(claims, proof)` et rattrape toute exception en
`False`. Partager le callback production avec publish lève donc
`TypeError` (arité), avalé en refus silencieux : fail-closed, mais
impossible à diagnostiquer au câblage et tentant à « corriger » en
rendant le binding optionnel — ce qui rouvrirait un callback figé
résiduel (G2.2 : retirer, pas adapter). La simulation rend les trois
propriétés explicites et testées : binding obligatoire et complet,
partage interdit dès le montage, `TypeError` converti en refus propre
avec diagnostic.

## Livré (zone exclusive)

- `yourcut/catalogue/publish_callback_sim/callback.py`
- `yourcut/catalogue/publish_callback_sim/__init__.py`
- `yourcut/catalogue/publish_callback_sim/tests/test_callback.py` — 14 tests
- ce document

## Contrat simulé (`publish-callback/1`)

`PublishCallbackSim(verifier, clock).make_callback(phase)` émet un
callback `(claims, proof, binding) -> bool`, binding **sans valeur par
défaut**. Le vérificateur de preuve est injecté
(`verifier(proof, binding) -> claims vérifiés | None`, lève si invalide) ;
la simulation ne signe rien.

- **Binding complet** : `plan_id`, `plan_hash` (SHA-256 hex),
  `project_id`, `tool`, `approval_level` ∈ `plan|enhanced`, `actor_id`,
  `approver_id` — exactement ces clés, types validés avant toute
  comparaison. Scope `yourcut.publish.approve` codé en dur, jamais
  fourni par l'appelant (un binding portant `scope` est surnuméraire,
  refusé). `v` (`type(v) is int`, `1.0`/`True` refusés), `iat`/`exp`
  (TTL ≤ 600 s, skew 60 s, horloge injectée unique) et `jti` contrôlés
  en interne contre les claims vérifiés.
- **Interdiction de partage publish** : l'appel historique publish à
  2 arguments lève `TypeError` avant tout corps de callback.
  `simulate_publish_call` rejoue la sémantique exacte du produit
  (`is True`, toute exception → `approval_unverified`) en surfaçant
  `error_type="TypeError"` — le diagnostic que le produit avale.
  `check_publish_compatibility` refuse au montage tout callback exigeant
  un binding ; `CallbackRegistry` refuse d'enregistrer la même instance
  sur une seconde surface ou phase (une instance = une surface + une
  phase). Le lot B devra faire passer le binding **par** publish, pas
  rendre le binding optionnel côté callback.
- **TypeError fail-closed** : toute erreur interne (binding mal typé ou
  non-hashable, claims non sérialisables, vérificateur qui lève, retour
  non-`True`) rend `False`, rien consommé. Seule l'erreur d'arité
  propage `TypeError`, comme en production, pour conversion en refus
  par l'appelant.
- **Phases approve/apply** : `approve` vérifie sans consommer
  (idempotent) ; `apply` exige un approve préalable du même `jti` +
  même binding, consomme une seule fois sous verrou (8 apply
  concurrents → 1 passe), revérifie l'expiration entre phases (preuve
  expirée entre approve et apply = refus, cf. G4). Rejeu après apply,
  approve après apply, apply sans approve : refusés sans burn.
  L'égalité claims présentés/vérifiés est vérifiée **avant**
  consommation (non-burn prouvé : claims altérés refusés, puis la même
  preuve légitime passe). Elle est conservée ici — là où G2.1 envisage
  sa suppression pour WritePath — parce que publish consomme le
  `nonce` des claims *présentés* après un `True` : c'est elle qui lie
  ce nonce à la preuve vérifiée.

## Preuves

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.publish_callback_sim.tests.test_callback -v
# Ran 14 tests in 0.017s — OK
grep -rn "publish_callback_sim" yourcut/ --include='*.py' \
  | grep -v "catalogue/publish_callback_sim"   # attendu : 0 (vérifié)
```

Couvert : approve→apply→rejeu refusé, apply sans approve non brûlé,
expiration entre phases, concurrence apply (1/8), chaque champ du
binding lié individuellement, binding incomplet/surnuméraire/mal typé
(dont niveau liste non-hashable, `actor_id` absent), scope étranger/
liste, `v=1.0`/`True`, TTL/skew/`jti` invalides, claims présentés
altérés sans burn, preuve forgée et types absurdes fail-closed, appel
publish 2-arguments → `TypeError` → refus diagnostiqué sans
consommation, compatibilité publish refusée au montage, ancien contrat
2-arguments toujours fonctionnel en simulation, registre anti-partage
surface/phase.

## Non vérifié / décisions restantes (lot B)

- Aucun câblage : `export/publish.py` garde son contrat 2 arguments et
  son HMAC/`mint_approval_proof` jusqu'au lot B ; brancher ce callback
  tel quel y refuserait tout, en silence — c'est le piège démontré, pas
  un branchement prêt.
- L'état approve/apply est en mémoire de simulation : après
  redémarrage, un apply sans approve rejoué échoue fermé ; le magasin
  durable `jti`/nonce (et son articulation avec le nonce journalisé de
  publish) reste le lot d'intégration.
- Mapping `jti` (claims vérificateur) ↔ `nonce` (claims publish
  actuels) et scope publish définitif : à trancher au lot B ; ici scope
  unique codé en dur et `jti` exigé.
- Émission réelle des preuves (issuer Quantum, JWKS) inexistante :
  vérificateur injecté, double de test étiqueté dans les tests.

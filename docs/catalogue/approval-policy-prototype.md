# Prototype résolveur de politique d'approbation

Date : 2026-12-21. Sources : `qa-plan-corrections-qa-qa-bde.md` §5
(résolveur — le §4 cité dans la tâche porte sur les discriminants, lus
aussi), `plan-agent-loop-approbation.md` (niveaux `plan`/`enhanced`,
aucun mint côté agent), `synthese-integration-v2.md` (critère commun :
envoi externe, visibilité publique ou destruction = renforcée).
Skill : `vibe-coding-security-audit` (autorisation par ressource/IDOR,
validation serveur, quotas avant appel coûteux, aucun secret journalisé).

**Prototype catalogue, logique pure, non câblé** : aucun fichier produit
touché, aucun mint, aucune signature, aucun réseau, aucun commit/push.
Grep vérifié : 0 import de `approval_policy` hors de sa zone.

## Livré (zone exclusive)

- `yourcut/catalogue/approval_policy/policy.py`
- `yourcut/catalogue/approval_policy/__init__.py`
- `yourcut/catalogue/approval_policy/tests/test_policy.py` — 30 tests
- ce document

## Contrat

`resolve(tool, arguments, state, plan) -> Decision | PolicyRefusal(code)`.
Niveau ∈ `none | plan | enhanced`, fonction de l'outil **et** des
arguments **et** de l'état cible. Tout inconnu/incomplet/ambigu est
refusé, jamais rétrogradé (fail-closed).

- **Registre de code versionné** (`POLICIES`, `POLICY_VERSION =
  "approval-policy/1"`, 16 noms concrets) + `validate_registry()` :
  échec si déclaré (JSON) sans implémentation, implémenté sans
  déclaration, version divergente, ou nom à joker — des deux côtés.
- **Hash liant** : SHA-256, préfixe de domaine
  `yourcut.approval_policy.v1\n`, JSON canonique trié de
  `{policy_version, tool, level, arguments, state, plan}`. Deux états
  différents au même niveau → deux hash différents ; une approbation ne
  vaut que pour ce hash. Clés type secret (`token`, `api_key`…), types
  non JSON, NaN/infini : refusés avant hash.
- **Réévaluation atomique simulée** : `SimulatedRevisionStore`
  (verrou + révision monotone). `execute_if_unchanged` réévalue sur
  l'état courant, compare révision + niveau + hash, puis transitionne,
  le tout sous le même verrou — la fenêtre réévaluation→envoi de la
  QA §5.3 est fermée **dans la simulation**. Refus = aucune mutation ;
  transition qui lève = aucune mutation. Ce n'est pas le magasin réel :
  le CAS durable (révision en base/fichier) reste un lot d'intégration.

## Cas classés (dont les non-classés QA §5.4, tranchés fail-closed)

| Outil | Règle |
|---|---|
| `publish_create` brouillon privé, sans programmation | `plan` |
| `publish_create` privé **programmé** | `enhanced` (exposition future déjà décidée) |
| `publish_create` `unlisted`/`public` ; visibilité absente | `enhanced` ; refus |
| `publish_update` métadonnées brouillon privé | `plan` |
| `publish_update` transition → public/unlisted/programmé, ou déjà exposé | `enhanced` |
| `publish_update` état courant/révision inconnus | refus |
| `publish_cancel`, `project_archive_restore` | `enhanced` |
| `thumbnail_generate`, `publish_metadata_generate` modèle local installé, coût 0 | `plan` |
| idem modèle externe **ou téléchargé à la volée** (= externe) | `enhanced` si fournisseur consenti **et** coût connu ≤ plafond ; sinon refus (`provider_not_consented`, `cost_unknown`, `cost_over_cap`) |
| `job_priority_set` son job, projet courant, membre | `plan` |
| idem autre propriétaire/projet mais membre | `enhanced` |
| idem non-membre du projet du job, ou appartenance inconnue | refus |
| `qa_file_check` `asset_id` du projet, empreinte conforme, taille bornée (≤ 8 Gio prototype) | `none` |
| idem chemin/URL brut, asset remplacé (empreinte divergente), autre projet, taille inconnue/trop grande | refus |
| `template_apply` définition interne sans référence externe | `plan` |
| idem définition embarquant source externe/URL/références | `enhanced` si consenti, sinon refus ; définition inconnue = refus (l'appel seul ne classe pas) |
| `automation_rule_create` | niveau = max des actions énumérées ; action inconnue/joker = refus |
| `automation_rule_list/check`, `publish_list`, `template_list`, `project_archive_list` | `none` |
| `project_archive_create` interne / externe | `plan` / `enhanced` |
| `automation_rule_*`, `project_archive_*`, tout joker, tout nom non énuméré (ex. `automation_rule_delete`) | refus — seuls les 16 noms concrets existent |

## Preuves

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_policy.tests.test_policy -v
# Ran 30 tests in 0.049s — OK
```

Couvert : brouillon privé/programmé/unlisted/public, transitions
`publish_update`, état inconnu refusé ; consentement/coût (téléchargé à
la volée ≠ local, coût inconnu/dépassé/négatif refusés) ; appartenance
(membre/non-membre/inconnue) ; `qa_file_check` (chemin brut, asset
remplacé) ; template source externe dans la définition ; jokers et noms
non énumérés refusés, registre déclaré/implémenté divergent refusé ;
hash : même niveau + état différent = hash différent, plan lié,
déterminisme, secret/NaN/bytes refusés ; atomicité simulée : transition
concurrente en public bloquée sans mutation, hash divergent à révision
forcée détecté, échec de transition sans mutation, 8 exécutions
concurrentes → exactement 1 passe, 7 refusées.

## Non vérifié / décisions restantes

- Aucun câblage : ni `scopes.py`/`TOOL_APPROVAL`, ni `write_path`, ni
  vérificateur Ed25519 — l'inscription scope doit suivre le branchement
  (QA §5.5), pas le précéder.
- Le CAS réel (magasin durable, inter-processus) n'existe pas ; seule la
  simulation en mémoire prouve le contrat.
- Seuils prototype à trancher : plafond de coût par défaut (ici : aucun,
  plafond explicite exigé), borne parseur QA 8 Gio, sandbox du parseur.
- Modèle d'appartenance réel (mono-utilisateur local actuel) : le
  prototype exige `actor_id`/`actor_project_ids` explicites dans l'état ;
  qui les fournit de façon non forgeable = lot identité.
- Source du consentement fournisseur/template : booléen d'état ici ;
  provenance signée/journalisée = lot consentement.
- Les 16 noms sont un sous-ensemble discriminé, pas l'exhaustivité du
  registre complet.

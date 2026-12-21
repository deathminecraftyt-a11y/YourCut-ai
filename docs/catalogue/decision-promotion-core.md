# Décision à trancher par Nlox — promotion des prototypes canoniques vers core/qa/mcp, ou import depuis le catalogue ?

- Préparé le **2026-12-21 ~16:55 CET**, lecture seule, aucun commit/push/MCP.
- **Aucune option n'est décidée ici.** La recommandation du §6 est un avis
  argumenté ; le choix, l'ordre et le sort des sources appartiennent à Nlox.
- Sources : `cartographie-prototypes-integration.md` (16:52–16:53 CET, canoniques
  par famille), `MATRICE-1320.md` (23 prouvées IA / 850 codées non prouvées /
  316 à créer / 79 moteur séparé / 52 matériel-cloud-licence),
  `decisions-nlox-v3.md` (P0-1 sauvegarde, P0-7 gel des noms — non tranchés).
- Déjà décidé, non redemandé : `yourcut.*` dans le MCP Quantum unique en toute
  dernière étape ; aucun achat ; style bleu royal translucide.

## 1. État mesuré (arbre en mouvement, à recompter avant d'agir)

| Mesure (16:55 CET) | Valeur |
|---|---:|
| Dossiers prototypes `yourcut/catalogue/` | **370** (365 à 16:53 : +5 en 2 min) |
| Fichiers `.py` / `test_*.py` sous `yourcut/catalogue/` | 1 267 / 372 |
| Taille `yourcut/catalogue/` | 23 Mo (core 1,7 Mo, qa 136 Ko, mcp 1,2 Mo) |
| Imports de `yourcut.catalogue` depuis le code réel | **0** |
| Fichiers suivis par git : `yourcut/catalogue/` | **0** (tout est non suivi) |
| Fichiers suivis par git : `yourcut/core` / `qa` / `mcp` | 30 / 11 / 16 |
| Dernier commit | `1709a71` (2026-12-21 14:18 CET) ; 266 entrées `git status` |

Trois faits qui cadrent la décision :

1. **Rien du catalogue n'est branché.** Les 372 fichiers de tests prouvent de la
   logique pure en isolation ; la matrice reste à 23/1 320 prouvées IA tant
   qu'aucun prototype n'a d'appelant réel + test bout en bout.
2. **Le catalogue n'existe pas pour git, la CI ni le packaging.** Un import
   commité depuis `yourcut/core|qa|mcp` vers `yourcut.catalogue.*` casserait
   au premier checkout CI (`.github/workflows/ci-yourcut.yml` ne lance que
   `yourcut.core.test_catalog`, `test_migrations`, `yourcut.mcp.test_scopes`)
   et ne serait pas livré dans les installeurs. Il faudrait donc, même en
   option B, d'abord commiter le catalogue entier ou le sous-ensemble importé
   (décision P0-1, non tranchée).
3. **Les cibles existent déjà.** `core/catalog.py` (1 189 l.), `core/journal.py`,
   `core/idempotence.py` (587 l.), `mcp/approve.py` (107 l.), `mcp/guard.py`,
   `mcp/agent_loop.py` (1 260 l.), `qa/analyze.py` + `runner.py` : promouvoir =
   fusionner dans ces modules, pas créer des modules parallèles.

## 2. Périmètre : les canoniques concernés (cartographie §4)

| Canonique (lignes `.py` mesurées) | Cible réelle | Note |
|---|---|---|
| `approval_verifier_v2` (2 117) + policy/scopes en données | `mcp/approve.py`, `guard.py`, `agent_loop.py` | verrou des écritures IA ; câblage agent_loop = reste connu |
| `jti_store_v2` (1 821) + `connexion_revocation_sim` | `connexion/`, `quantum_connection/` | hors core/qa/mcp : anti-rejeu, local seulement |
| `ai_tool_mapping_v2` (1 487) + `ai_tool_golden96` | `core/catalog.py` | dépend du gel des noms P0-7 |
| `spec_normalizer_v2` (1 403), `effect_catalogue_v2` (2 561) | `core/catalog.py`, `catalogues/` JSON | fixtures à ne pas embarquer telles quelles |
| Socle QC commun (aucun des 24 `*_qc_sim` seul) | `qa/` (`analyze.py`, `runner.py`) | contrat unique mesure → seuil → verdict, règles par lots |
| `audio_analyze_sim` + `loudness_dynamics_qc_sim` | `qa/` | même socle ; loudness existe en ×3 |
| `ci_gate_v2` (1 301), `notices_collecteur` (725) | CI / `scripts/` | outillage, pas du produit : ne pas mettre dans core |
| `jobs_idempotence_v2` (1 049) | `core/idempotence.py` existant | fusion, pas doublon |
| `transcription_contract_sim` (807) + captions burnin/translate | `captions/` | hors core/qa/mcp |
| `export_route_sim` + `batch_export_sim` | `export/` existant | hors core/qa/mcp |
| `agent_001`…`agent_150` (150 dossiers) | aucune | réservoir des 850 non prouvées, à geler en bloc |

Exceptions avant tout gel de v1 : `normalisation_imports` (v1 1 431 l. > v2
1 040) et `registre_outils` (v1 1 038 > v2 999) exigent un diff de contenu —
la v2 n'y est peut-être pas un sur-ensemble.

## 3. Les options

### Option A — Promotion physique complète (fusion dans core/qa/mcp et cibles §2)

Chaque canonique est adapté et fusionné dans son module cible, ses tests
déplacés avec lui, un test bout en bout prouve l'appelant réel, puis la source
catalogue est gelée (suppression seulement sur décision explicite séparée).

- **Pour** : une seule source de vérité, suivie par git, couverte par la CI et
  le packaging ; revue de sécurité possible sur le code qui compte
  (approbation, anti-rejeu) ; la matrice peut passer des lignes en
  « prouvée IA » sur preuve réelle ; fin des doublons v1/v2 et des familles
  éclatées (8 prototypes d'approbation, 24 QC sans socle, loudness ×3).
- **Contre** : le plus lent et le plus gros diff ; adaptation réelle (fixtures,
  imports croisés entre prototypes — ex. `alias_outils` importe
  `registre_outils`, `jti_store_v2` référence la v1), pas un copier-coller ;
  risque de casser une logique testée en la fusionnant ; nommage figé trop tôt
  si P0-7 n'est pas tranché avant ; 150 `agent_NNN` et les `_sim` spéculatifs
  n'ont pas de cible : « complète » ne peut concerner que les canoniques §2.
- **Réversibilité** : faible une fois fusionné (c'est le but), d'où lots petits.

### Option B — Import direct depuis `yourcut.catalogue.*` (sans déplacer)

Le code réel importe les prototypes tels quels ; le catalogue devient une
bibliothèque du produit.

- **Pour** : le plus rapide à brancher ; tests des prototypes intacts ;
  réversible en retirant l'import ; aucun risque de casse par fusion.
- **Contre** : dépendance produit → prototype, inversée et durable — chaque
  import ancre le catalogue (370 dossiers, 23 Mo, fixtures et tests inclus)
  dans le produit livré ou exige un tri d'embarquement ; **cassé dès le commit
  tant que le catalogue n'est pas suivi par git** (§1, fait 2) : il faut
  commiter tout ou partie des 1 267 fichiers non revus, y compris doublons et
  spéculatifs ; surface de sécurité (approbation, jti) hébergée dans la zone
  la moins relue ; les doublons v1/v2 et les 150 `agent_NNN` restent
  importables par accident ; le nom « catalogue » devient mensonger pour du
  code produit ; la CI rapide actuelle ne couvrirait pas ces imports sans
  l'étendre.
- **Réversibilité** : bonne au début, décroissante à chaque nouvel import.

### Option C — Hybride par famille (promotion sélective + import interdit)

Promouvoir (option A) uniquement les canoniques §2, famille par famille dans
l'ordre cartographie §5 — approbation d'abord, socle QC, mapping, packaging,
connexion locale, texte/captions, génération média en dernier — et interdire
tout import `yourcut.catalogue` depuis le code réel (contrôle mécanique :
le compteur d'imports externes doit rester à 0, vérifiable par grep en CI).
Le reste du catalogue est gelé comme réservoir, sans nouveaux prototypes,
plans ni QA de plans.

- **Pour** : le bénéfice de A là où il compte (sécurité, QC, mapping) sans
  payer la promotion des spéculatifs ; chaque lot est prouvable et réversible
  avant le suivant ; le gel arrête la croissance (370 dossiers et ça monte) ;
  compatible avec P0-1/P0-7 tranchés en parallèle.
- **Contre** : deux régimes coexistent un temps (produit + réservoir gelé) ;
  exige une discipline de gel tenue par tous les agents ; le réservoir non
  suivi par git reste exposé à une perte de VM tant que P0-1 n'est pas tranché.
- **Réversibilité** : par lot, élevée.

### Option D — Statu quo gelé (aucune intégration maintenant)

On gèle le catalogue tel quel, on ne branche rien, on finit d'abord
sauvegarde (P0-1), gel des noms (P0-7) et les restes connus (câblage
approbation agent_loop sur le code existant, compilation Craft, rendu MLT).

- **Pour** : zéro risque d'intégration, zéro diff ; les décisions bloquantes
  sont prises avant de figer du code.
- **Contre** : la matrice reste à 23/1 320 prouvées ; les 850 « codées non
  prouvées » vieillissent sans appelant et divergent du produit réel ; risque
  de perte totale du catalogue (0 fichier suivi) si la VM est remplacée ;
  la boucle documentaire reprend si le gel n'est pas tenu.

## 4. Conséquences comparées

| Critère | A promotion | B import | C hybride | D statu quo |
|---|---|---|---|---|
| Délai avant 1re preuve bout en bout | moyen (1 famille) | court, mais après commit catalogue | moyen (1 famille) | aucun |
| Git / CI / packaging | natif | cassé sans commiter 1 267 fichiers non revus | natif par lot | inchangé, catalogue hors git |
| Taille livrée | modules fusionnés seuls | jusqu'à 23 Mo + fixtures/tests si non trié | modules fusionnés seuls | inchangée |
| Sécurité (approbation, jti) | code revu dans `mcp/` | code prototype en production | revu, famille n°1 | verrou actuel inchangé |
| Doublons v1/v2, familles éclatées | résolus par fusion | conservés, importables | résolus par famille traitée | conservés |
| Risque de casse | fusion (mitigé par tests déplacés + e2e) | faible au branchement, dette ensuite | fusion, borné par lot | nul |
| Réversibilité | faible | décroissante | par lot | totale |
| Effet matrice 1320 | lignes prouvables par lot | prouvables aussi, sur base fragile | prouvables par lot | reste 23 prouvées |
| Dépend de P0-1 / P0-7 | P0-7 avant mapping | P0-1 avant tout commit d'import | les deux en parallèle | les tranche d'abord |

Invariant dans toutes les options : aucune exposition MCP `yourcut.*` avant
la toute dernière étape (décision déjà prise) ; l'intégration reste locale.

## 5. Garde-fous quelle que soit l'option (proposés, à valider)

1. Un lot = une famille = un import réel ou une fusion + un test bout en bout ;
   preuve de fin : la ligne matrice correspondante change de statut sur
   exécution réelle, pas sur un nouveau document.
2. Diff de contenu obligatoire avant gel des v1 `normalisation_imports` et
   `registre_outils` ; aucune suppression de source sans décision explicite.
3. Fixtures et tests des prototypes ne partent pas dans le produit livré ;
   seuls le code fusionné et ses tests déplacés y entrent.
4. Familles sécurité (approbation, jti) : revue dédiée avant branchement —
   promouvoir n'est pas prouver, la logique pure ne dit rien du comportement
   avec de vrais jetons, de la concurrence et des redémarrages.
5. Gel documentaire immédiat : plus de `plan-*` / `qa-plan-*` /
   `plan-corrections-*` / `synthese-*` / `checkpoint-*` sur le catalogue
   (60 documents de méta-revue déjà, cartographie §1).

## 6. Recommandation (avis, pas décision)

**Option C**, dans l'ordre approbation → socle QC → mapping → packaging →
connexion → captions, parce qu'elle est la seule qui donne des preuves bout
en bout sans commiter 1 267 fichiers non revus (B) ni payer la promotion des
prototypes spéculatifs (A complète) ni laisser 850 fonctionnalités vieillir
hors git (D). Si Nlox veut d'abord sécuriser l'existant, D puis C est
cohérent — à condition que le gel de D soit réel et daté, sinon D devient
l'option par défaut pendant que le catalogue grossit (+5 dossiers en 2 min
mesurés pendant cette préparation).

## 7. Réponse copiable pour Nlox

```text
Promotion prototypes : A / B / C / D
Ordre des familles : approbation, QC, mapping, packaging, connexion, captions (ou autre)
Sources catalogue après promotion : gelées / supprimées au cas par cas
Import yourcut.catalogue depuis le code réel : interdit / toléré temporairement
```

## 8. Limites (passe critique)

- Aucun test exécuté, aucun code lu en profondeur : « canonique » vient de la
  cartographie par noms et tailles ; un `_v2` peut ne pas couvrir sa v1
  (2 cas signalés §2, d'autres possibles non détectés par les noms).
- Les lignes de code citées sont un indice de taille, pas de qualité ni de
  couverture réelle ; les 372 fichiers de tests n'ont pas été relus.
- Arbre en mouvement : 370 dossiers à 16:55 CET contre 365 à 16:53 ; tout
  total ici est déjà périmé et doit être recompté avant le premier lot.
- L'effort par famille n'est pas chiffré en heures : il dépend des imports
  croisés réels entre prototypes, non cartographiés au-delà d'exemples.
- Rien n'a été modifié hors ce fichier ; aucun commit, push ni MCP.

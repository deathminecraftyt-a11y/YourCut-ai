# Décision à trancher — gel des prototypes en place vs archivage physique

- Date : **2026-12-21 ~16:55 CET**. Statut : **fiche de décision, rien n'est
  exécuté ni décidé**. La décision appartient à Nlox ; ce document prépare
  les options, leurs conséquences et une recommandation argumentée.
- Périmètre de cette tâche : **ce seul fichier**. Aucun prototype déplacé,
  renommé, marqué ou supprimé ; aucun commit, push ni action MCP.
- Sources : `plan-archivage-prototypes.md` (16:54 CET, phases 0–4, manifeste,
  rollback) et `cartographie-prototypes-integration.md` (271 lignes). Cette
  fiche ne les remplace pas : elle isole **la** question binaire à trancher.

## 1. Faits mesurés (16:55 CET, lecture seule, arbre en mouvement)

| Mesure | Valeur |
|---|---:|
| Dossiers prototypes `yourcut/catalogue/` (1er niveau) | 369 (dont `agent_001`…`agent_150`) |
| Fichiers `.py` / `test_*.py` sous `yourcut/catalogue/` | 1 266 / 371 |
| Documents `docs/catalogue/*.md` (1er niveau) | 355 |
| Taille disque | `yourcut/catalogue/` 23 Mo, `docs/catalogue/` 6,4 Mo |
| Imports `yourcut.catalogue` depuis le code réel (hors catalogue) | **0** |
| Imports internes prototype → prototype (`yourcut.catalogue` dans le catalogue) | **483 occurrences** |
| Références chemin catalogue dans `.github/`, `scripts/` | 0 |
| Fichiers suivis par git dans `docs/catalogue/` + `yourcut/catalogue/` | **0** (arbres entiers non suivis, `??`) |
| Fichiers `git status --porcelain` (dépôt entier) | 266 |
| Dernier commit | `1709a71` |
| Dossier d'archive existant | aucun (`archive/`, `docs/archive/`, `_archive/`) |

Trois faits portent la décision :

1. **0 import externe** : geler ou déplacer un prototype ne casse aucun
   appelant produit connu. Le risque de rupture est uniquement interne
   (483 imports entre prototypes, collecte des 371 `test_*.py`, liens `.md`).
2. **0 fichier suivi par git** dans les deux arbres catalogue : un
   « archivage physique » aujourd'hui serait un simple `mv`, **sans
   historique git à préserver** (`git mv` impossible sur du non-suivi) et
   sans rollback propre tant que le checkpoint/sauvegarde (P0-1) n'est pas
   fait. Déplacer avant de sauvegarder, c'est risquer de perdre la trace
   de ce qui a bougé.
3. **Arbre en mouvement** : 368 → 369 dossiers et 338 → 355 `.md` entre
   16:54 et 16:55 CET (agents en parallèle). Tout déplacement physique
   pendant que d'autres agents écrivent dans ces arbres crée des conflits
   de chemins ; un gel déclaratif, lui, tolère l'ajout (ligne « non classé »
   au manifeste).

## 2. Les options

### Option A — Gel en place (déclaratif, aucun déplacement)

Un manifeste unique (`manifeste-gel-prototypes.json`, généré par script,
voir plan §5) classe chaque dossier/document : `canonique`, `gele`,
`reservoir` (+ raison, remplaçant, cible d'intégration, `sha256_arbre`).
Règle associée : aucun nouveau prototype dans une famille gelée, aucun
nouveau document de méta-revue ; le travail va au canonique ou au module
réel cible.

- **Avantages** : réversible en une ligne du manifeste ; zéro risque de
  rupture (rien ne bouge, les 483 imports internes restent valides) ;
  faisable immédiatement malgré l'arbre sale et les agents en cours ;
  le `sha256_arbre` détecte toute modification d'un gelé.
- **Inconvénients** : les 369 dossiers restent visibles dans l'arborescence
  (recherche/IDE polluées, collecte de tests inchangée : 371 fichiers) ;
  le gel peut être ignoré sans garde-fou (contrôle CI anti-nouveau-dossier
  absent du manifeste, à décider séparément) ; dette d'encombrement
  reportée, pas résolue.
- **Coût** : génération + classement du manifeste (script, pas à la main),
  validation du principe. Aucun commit de déplacement.

### Option B — Archivage physique immédiat (déplacement hors chemin actif)

Déplacer les prototypes gelés vers `archive/prototypes-catalogue/<famille>/`
(hors package importable) et les documents vers `archive/docs-catalogue/`,
par lots d'une famille, manifeste mis à jour (`statut: archive`,
`chemin_origine` conservé).

- **Avantages** : arborescence active lisible d'un coup ; collecte de tests
  et recherche ne voient plus les archivés ; signal physique fort « ce
  n'est plus un chantier » que les agents ne peuvent pas ignorer.
- **Inconvénients, aujourd'hui rédhibitoires** : arbres catalogue **non
  suivis par git** → pas d'historique, pas de `git revert` par lot,
  rollback ambigu au milieu de 266 fichiers en attente ; agents en train
  d'écrire dans ces chemins → déplacements en conflit ; 483 imports
  internes à vérifier lot par lot avant chaque déplacement ; si le
  classement par noms est faux pour un dossier (2 paires v1/v2 déjà
  signalées plus grosses en v1 : `normalisation_imports`,
  `registre_outils`), l'erreur devient physique au lieu d'être une ligne
  à corriger.
- **Coût** : élevé et risqué maintenant ; faible et propre **après**
  checkpoint commité + manifeste validé + arbre au calme.

### Option C — Hybride séquencé : A maintenant, B conditionnel (recommandée)

1. **Maintenant** : gel déclaratif en place (option A), manifeste généré,
   2 diffs conditionnels v1/v2 tranchés, règle anti-nouveau-prototype.
2. **Ensuite** : intégration des canoniques dans les modules réels
   (approbation, socle QC, mapping outils, packaging, connexion locale) ;
   chaque intégration prouvée fait passer sa source en gelé « absorbé ».
3. **Archivage physique seulement si** une gêne est **mesurée** (collecte
   de tests trop lente, recherche polluée au point de gêner, taille du
   dépôt après commit) **et** les préconditions du plan §6 phase 3 sont
   réunies : arbre git propre ou checkpoint commité, manifeste à jour avec
   `sha256_arbre`, grep des références internes par lot, un commit par lot.

- **Avantages** : bénéfice immédiat du gel (arrêt de la prolifération)
  sans aucun des risques de B aujourd'hui ; B reste possible plus tard,
  dans des conditions où il est propre et réversible ; la gêne réelle,
  si elle existe, sera prouvée par une mesure, pas supposée.
- **Inconvénients** : deux étapes au lieu d'une ; l'encombrement visible
  persiste entre-temps ; exige de tenir le manifeste à jour pendant les
  intégrations (sinon l'étape 3 repart d'un classement périmé).

### Hors options

- **Suppression** : écartée. Les prototypes gelés sont la trace des choix
  écartés et le réservoir d'extraction (`agent_001`…`agent_150`) ; ne
  s'envisagerait, famille par famille, qu'après archivage + intégration
  prouvée + décision explicite de Nlox (plan §6 phase 4).
- **Renommage en `_gele_*` / bandeau dans chaque fichier** : écarté
  (casse imports internes et historique pour zéro gain, plan §6 phase 2).

## 3. Comparaison

| Critère | A — Gel en place | B — Archivage immédiat | C — Hybride séquencé |
|---|---|---|---|
| Réversibilité | 1 ligne de manifeste | ambiguë (non suivi git) | A puis B propre |
| Risque de rupture | nul (rien ne bouge) | élevé (483 imports, agents actifs) | nul puis maîtrisé par lot |
| Faisable aujourd'hui | oui | non, sans checkpoint préalable | oui (étape 1) |
| Lisibilité de l'arbre | inchangée (369 dossiers) | immédiate | différée, si gêne mesurée |
| Collecte de tests | inchangée (371 fichiers) | allégée tout de suite | allégée seulement si mesuré nécessaire |
| Signal anti-prolifération | déclaratif (garde-fou CI à décider) | physique, fort | déclaratif, puis physique si besoin |
| Erreur de classement | ligne à corriger | déplacement à défaire | ligne à corriger |

## 4. Recommandation (à valider ou rejeter par Nlox)

**Option C**, pour une raison factuelle simple : les deux arbres catalogue
sont aujourd'hui **entièrement non suivis par git** et en cours d'écriture
par des agents parallèles. L'archivage physique immédiat (B) cumulerait
les trois risques — pas d'historique, pas de rollback propre, conflits de
chemins — pour un bénéfice (lisibilité) qui n'est pas encore mesuré comme
une gêne. Le gel en place (A) obtient l'essentiel tout de suite : arrêter
la prolifération et désigner un canonique par fonction. B redevient une
bonne option plus tard, après le checkpoint P0-1 et si une gêne mesurée le
justifie.

Ce n'est **pas** une décision prise : si Nlox préfère la lisibilité
immédiate et accepte de faire d'abord le checkpoint puis l'archivage par
lots, l'option B séquencée après sauvegarde est défendable. Si Nlox veut
ne jamais archiver physiquement (tout garder en place, manifeste seul),
l'option A pure suffit aussi.

## 5. Questions à Nlox (réponses copiables)

```
Gel prototypes : C (gel en place maintenant, archivage plus tard si gêne mesurée)
```

```
Gel prototypes : A (gel en place, jamais d'archivage physique)
```

```
Gel prototypes : B après checkpoint (archivage physique par lots, destination archive/ à la racine)
```

Questions secondaires, indépendantes du choix A/B/C :

1. Réservoir `agent_001`…`agent_150` + 150 JSON `docs/catalogue/agents/` :
   gel en bloc confirmé ?
2. Garde-fou CI refusant tout nouveau dossier `yourcut/catalogue/` absent
   du manifeste : oui/non, à partir de quand ?
3. Les 2 diffs conditionnels (`normalisation_imports`, `registre_outils`) :
   avant ou pendant la génération du manifeste, et par qui ?

## 6. Passe critique (critic-loop) — limites de cette fiche

- **Compteurs périmés dès la lecture** : l'arbre bouge pendant la rédaction
  (+1 dossier, +17 `.md` en une minute). Les chiffres §1 prouvent des
  ordres de grandeur et les faits structurants (0 import externe, 0 suivi
  git), pas un inventaire figé. Le manifeste devra être généré par script
  au moment du gel.
- **Classement par noms hérité** : cette fiche reprend les familles et les
  2 paires v1/v2 suspectes de la cartographie sans relire le contenu des
  369 dossiers ; d'autres doublons ou v1 plus riches peuvent exister sans
  signal. C'est un argument de plus pour la réversibilité de A/C avant B.
- **Gêne non mesurée** : ni le temps de collecte des 371 `test_*.py`, ni
  la pollution de recherche n'ont été mesurés ici. Si la collecte s'avère
  déjà très lente, l'argument « B plus tard » s'affaiblit et B après
  checkpoint devient plus urgent — mesure à faire avant de trancher B.
- **Imports internes comptés, pas analysés** : 483 occurrences de
  `yourcut.catalogue` dans le catalogue, sans distinguer import réel,
  chaîne ou commentaire, ni cartographier quel prototype dépend de quel
  autre. Indispensable avant tout lot de déplacement, inutile pour A.
- **Aucun test exécuté** : « canonique » reste un statut d'intention, pas
  une preuve de qualité ; un canonique peut échouer à l'intégration,
  d'où le dégel prévu plutôt qu'une suppression.
- **Cette fiche est elle-même un document de plus** (355 `.md` mesurés) :
  elle n'a de valeur que si elle débouche sur un choix A/B/C consigné au
  manifeste, pas sur une `qa-decision-*` ou une synthèse de plus.
- Non vérifié : contenu des prototypes, liens `.md` exhaustifs, temps de
  collecte de tests, comportement IDE/recherche de Nlox, avis de Nlox.

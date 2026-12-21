# Synthèse de la vague de consolidation — YourCut AI by Quantum

Date : 2026-12-21 (~16:54 CET). Zone exclusive de cette tâche : ce
fichier. **Aucune décision n'est prise ni supposée ici** : aucun
commit, push, branchement, MCP ou Short n'a été fait ou autorisé par
cette synthèse. Skills appliqués : `evidence-based-completion`,
`critic-loop`.

Sources relues intégralement (toutes présentes, toutes non suivies
par git au moment de la lecture) :

| Source | Lignes | Rôle |
|---|---:|---|
| `brief-decisions-executif.md` | 252 | 5 décisions bloquantes pour Nlox, ordre après décision |
| `cartographie-prototypes-integration.md` | 271 | anti-doublons, canoniques proposés par famille, ordre d'intégration |
| `integration-gate-sim.md` | 98 | porte fail-closed en logique pure (état déclaré) |
| `checklist-application-catalogue.md` | 313 | ordre d'exécution gel → … → commit par lots, preuves et rollbacks |
| `plan-gel-ecritures.md` | 254 | gel des écritures : périmètre, fenêtre, manifeste, sortie, reprise |
| `plan-gel-noms-outils.md` | 288 | gel des noms P0-7 : canoniques A–D, séquence compteur, alias |

Avertissement d'auto-référence (critic-loop) : le brief (§4) et la
cartographie (§2.5, §5.1) recommandent d'arrêter les synthèses/QA sur
documents non gelés. Ce fichier est donc un point de consolidation
demandé, pas le début d'une boucle : il ne doit engendrer ni
`qa-synthese-*`, ni `plan-corrections-*`, ni v2. La suite utile est
une décision, pas un document de plus.

## 1. État

### Mesuré à l'instant (lecture seule, 2026-12-21 ~16:54 CET)

- HEAD git : `1709a719e73b`, inchangé — conforme aux sources.
- Dossiers `yourcut/catalogue/` (1er niveau) : **369** ; `.md` racine
  `docs/catalogue/` : **347**. L'arbre bougeait encore pendant cette
  synthèse : la cartographie comptait 365 dossiers / 329 `.md` à
  16:53 CET, le brief 239 / 194 à 16:33 CET. **Aucun total de ce
  fichier ni des sources ne vaut inventaire** ; tout compteur est à
  recompter sur arbre gelé.
- Imports de `yourcut.catalogue` hors de `yourcut/catalogue/` :
  **0 fichier** (grep relu à l'instant, conforme cartographie §1).
  Aucun prototype catalogue n'est branché au produit.

### Rapporté par les sources, non re-prouvé ici

- Catalogue classé : 150/150 rapports agents, matrice 1 320
  fonctionnalités (brief §1, cartographie §1).
- Prototypes = logique pure non commitée, non branchée ; export IA
  non branché (`render_create` en `_NOT_WIRED`, 0 route d'export sur
  7 `ready` — brief §1).
- Compteur IA : 23 annoncées → 16 provisoires dont 6 à re-prouver si
  P0-9 = A ; `test_agent_loop` rapporté à 3 échecs
  `approval_unverified` sur 12 (brief, checklist étape 5).
- Porte d'intégration : 27 tests unitaires OK en logique pure sur
  état **déclaré** (integration-gate-sim) ; plan de gel des noms :
  54 tests registre+alias OK (plan-gel-noms §8). Ce sont des indices
  sur la logique, pas des preuves produit : la porte juge une
  déclaration, pas sa vérité.
- Doublons cartographiés par noms : 11 paires v1/v2, 8 prototypes
  d'approbation pour une fonction, 24 `*_qc_sim` sans socle commun,
  loudness × 3, notices × 3, queue × 3, cloture × 3, publish × 3
  (cartographie §3–§4). Canoniques **proposés**, pas validés :
  `approval_verifier_v2`, `ai_tool_mapping_v2` + golden96,
  `spec_normalizer_v2`, `effect_catalogue_v2`, `ci_gate_v2`,
  `jti_store_v2`, socle QC unique dans `yourcut/qa/` ; `agent_001`…
  `agent_150` = réservoir à geler en bloc, pas 150 modules.
- Risque de perte ouvert : travail local non sauvegardé dans git ;
  un manifeste vérifie une copie, il ne la reconstruit pas (brief
  §1, plan-gel-écritures §0, checklist étape 2).

### Non prouvé / non fait (toutes sources concordantes)

Aucun binaire release, installeur, serveur MCP, `tools/list` réel,
rendu, voix ou appareil réel exercé ; aucune notice de licence
prouvée dans un artefact livré ; aucun gel effectif ; aucun outil
enregistré ; aucune des décisions ci-dessous tranchée.

## 2. Blocage

Le blocage n'est plus un manque de prototypes : c'est, dans l'ordre
des sources, **des décisions, puis un gel, puis une sauvegarde**.

1. **5 décisions prioritaires en attente de Nlox** (brief §2, ordre
   des sources P0-1 → P0-7 → P0-9 → P0-2 → P0-3 ; 15 autres
   décisions restent en attente avant leur lot, non annulées) :
   - P0-1 sauvegarde du travail local (A recommandé : commits
     découpés + push vérifié, scan secrets, égalité manifeste =
     stagé, ignorés classés, restauration en projection) ;
   - P0-7 registre canonique + gel des noms + définition du
     compteur (voir tension §4 : la formule du « 72 » n'est pas
     unique entre sources) ;
   - P0-9 compteur IA honnête (A : 16 provisoires dont 6 à
     re-prouver ; B strict : 9–11) ;
   - P0-2 fermeture des portes d'exécution Craft ;
   - P0-3 approbation signée unique + bornes du mode hors-ligne.
   Sans décision, défaut fail-closed partout : rien d'enregistré,
   rien de promis, lecture/prototype seulement — et le risque de
   perte reste entier.
2. **Décisions secondaires déjà identifiées** (checklist) : P1-8
   (captures PNG hors dépôt ou git-lfs, avant tout commit docs),
   micro-décisions d'étape 6 (alias `animation_2d/3d`,
   `bitrate_mode` id 856, 1 320 vs 96 lignes, `__init__`
   `agent_045`), suivi git ou non des deux dossiers catalogue
   (sans lui, les lots 2–5 de la checklist n'existent pas).
3. **Arbre en mouvement** : +6 dossiers en ~1 minute pendant la
   cartographie, encore en croissance à 16:54 CET. Sans gel
   (plan-gel-écritures : annonce T−30, drainage, accusés d'arrêt,
   manifeste contre-vérifié, stabilité à ≥ 15 min, plafond dur),
   aucune mesure, aucun manifeste, aucune sauvegarde n'est fiable.
4. **Branchement nul** : 0 import réel. Chaque nouveau prototype,
   nom d'outil (~1 157 noms proposés pour un cœur de ~72) ou
   document de méta-revue creuse l'écart arbre/git sans rapprocher
   le produit (brief §4, cartographie §5).

Ordre d'exécution convergent après décisions (brief §3, checklist,
porte, plan de gel) : gel → sauvegarde P0-1 (push vérifié = sortie
d'étape 0) → clôture des statuts P0-9 / renommages / queue →
normalisation `ai_tool`/`spec` → imports → tests réels → CI →
commits par lots nominatifs (jamais `git add -A`) → sécurité
P0-2/P0-3 → branchement par lots avec bout en bout réel →
release prouvée sur artefacts et appareils → `yourcut.*` dans le
MCP Quantum **unique, toute dernière étape technique** → Short
officiel après. La porte d'intégration encode le même ordre en
fail-closed : aucun saut, `declare` sans preuve = bloqué,
incohérence d'ordre = tout refusé.

## 3. Ce que les sources interdisent de lancer maintenant

Nouveaux prototypes en logique pure ; boucles QA/synthèses sur
documents non gelés ; nouveaux noms d'outils ; comptages statiques
de tests présentés comme preuve ; enregistrement d'outils avant la
sortie d'étape 0 ; MCP avant la fin ; Short avant le MCP prouvé ;
distribution avant notices dans l'artefact réel. Seul travail utile
avant les décisions : lecture et préparation du gel/sauvegarde.

## 4. Tensions entre sources — non tranchées ici

1. **Deux « 72 » différents.** Brief/checklist (P0-7 = A) : cœur 72
   exact = 38 + A–D 12 + E **19** + normalisation 1 + H 2,
   collaboration et I/K hors cœur. Plan-gel-noms (§5, basé sur
   `decisions-nlox-v2`, donc antérieur au brief v3) : 50 (38 + A–D
   12) + E **20** + 2 outils système/intégration = 72, puis 85 si
   collaboration opt-in (P1-9). Le brief signale déjà « trois
   définitions du 72 », E = 19 ou 20, noms hérités gelés 7 vs 15
   (plan-gel-noms §9.1 confirme l'écart 7/15). **Aucun total ne doit
   être annoncé sans sa formule, et P0-7 doit choisir la formule** —
   cette synthèse ne la choisit pas.
2. **P0-1 vs checklist.** P0-1 = A exige commits + push dès la
   sauvegarde ; la checklist place les commits en étape 10 et
   signale elle-même la tension (étape 2) : si A strict est
   confirmé, le lot 1 remonte en étape 2. À marquer au gel, pas à
   décider seul.
3. **Place de l'approbation agent_loop.** Cartographie §5 :
   approbation d'abord (verrou des écritures IA). Porte
   d'intégration : `agent_loop_approbation` après branchement,
   tests et notices. Brief §3 : sécurité (P0-2/P0-3) avant
   branchement, avec porte écrite « aucun lot supposant
   l'approbation authentifiée avant `test_agent_loop` vert ». Les
   trois sont compatibles si « approbation d'abord » vaut pour le
   branchement et non pour les prérequis documentaires, mais
   l'ordre fin reste à fixer à l'intégration.
4. **La porte elle-même est à geler selon la cartographie**
   (§4.6 : `integration_gate` parmi les règles de revue, pas un
   module produit). Elle sert de garde-fou déclaratif en attendant
   de vraies preuves branchées (hash, CI, appareil), pas de
   composant à intégrer tel quel.
5. **Canoniques par noms seulement** (cartographie §6) : aucun diff
   de contenu ; `normalisation_imports` et `registre_outils` ont
   une v1 plus grosse que la v2 — diff obligatoire avant de geler
   la v1. « Archiver » = geler, jamais supprimer sans décision de
   Nlox.
6. **Règle `restore` non appliquée** : le plan de gel des noms
   propose « `_restore` = archives seulement », mais le prototype
   registre accepte encore `audio_dialogue_restore` et
   `ui_layout_restore` (mesuré, §4/§8). La présenter comme en
   vigueur serait faux ; correction + tests hors zone, après
   approbation P0-7. Idem `publish_metric_get` au singulier :
   propagation dans les sources du pluriel encore à faire.

## 5. Prochaine action unique recommandée

**Présenter à Nlox les 5 décisions du brief et attendre sa réponse**
(format proposé par le brief §5 : `P0-1 A, P0-7 A, P0-9 A, P0-2 A,
P0-3 A`, lettres modifiables), en précisant dans P0-7 la formule du
compteur à choisir (tension §4.1). Rien d'autre ne démarre avant :
ni gel effectif (le plan de gel exige l'ordre de Nlox avec heure
nommée, ou un ordre explicite de gel conservatoire), ni sauvegarde,
ni nouveau prototype/document/nom dans le catalogue. C'est la seule
action qui débloque toutes les autres sans inventer une décision ;
toute autre « prochaine étape » technique suppose une réponse qui
n'existe pas encore.

## Limites de cette synthèse

- Lecture documentaire des 6 sources ci-dessus, plus trois mesures
  lecture seule à ~16:54 CET (HEAD, compteurs de dossiers/`.md`,
  grep d'imports). Aucun code lu en profondeur, aucun test exécuté,
  aucun binaire, serveur, média ou appareil exercé pour ce fichier.
- Tous les compteurs sont périssables (arbre en mouvement prouvé) ;
  les chiffres cités gardent la date de leur source.
- Les recommandations « A », canoniques, durées de gel (T−30, 1 h,
  plafond 4 h) et paliers compteur sont des propositions des
  sources, pas des décisions de Nlox.
- Aucun autre fichier modifié ; aucun commit/push/MCP.

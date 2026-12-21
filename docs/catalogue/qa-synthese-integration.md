# QA critique — `synthese-integration.md` (critic-loop, lecture seule)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier. Aucune
modification de la synthèse, aucun commit. Sources croisées :
`integration-a.md` … `integration-f.md`, `integration-g-securite.md`,
`decisions-nlox-v2.md`, `synthese-p0-p1.md`, en-têtes de
`plan-registre-outils.md` (compteurs/noms seulement).

## Verdict

**Conditionnel — utilisable comme carte d'ordre global, pas encore comme
plan d'exécution.** Couverture A–G complète et fidèle, dépendances
structurantes cohérentes avec `decisions-nlox-v2.md`, mais 4 incohérences
d'ordre/compteur à corriger et des chantiers entiers sans vague
propriétaire (captions/voix bout en bout, IA média, collaboration,
marketplace) que la synthèse cite sans les placer. Aucun de ces points
n'exige de refaire la synthèse : ce sont des corrections ciblées.

## 1. Ce qui est vérifié correct (passes exactitude + cohérence)

- **7/7 vagues présentes**, périmètres et plages d'ids exacts (B 432–475,
  C 500/521–531/537/551–553, E 193 ids, F 85 ids 1026–1110, D 308 effets,
  G lots G0–G7). Le suffixe `-securite` de G et la péremption de
  `synthese-p0-p1.md` sur `p1-licence.md` (présent sur disque) sont
  correctement signalés.
- **Decisions-v2 fidèlement rapportées** : 20 décisions (9 P0 + 11 P1),
  recommandation A partout, résumés P0-1→P0-9 et P1-1→P1-11 conformes.
  Correspondances G correctes : D1+D2 = P0-2, D5 = P0-4, D3/D4 ≈ P0-3
  (+ P0-8), D7 déjà décidé (MCP Quantum unique en dernier).
- **Ordre structurant cohérent avec les sources** : sauvegarde/gel
  d'abord, portes G avant branchements, A avant D (D §5.4 : keyframes A
  avant params `ec.*`, un seul shim d'état), socle jobs C0/E1 avant
  C2/C3/E4/templates, B1 comme instrument de preuve de B2/B3, E6 licence
  bloquant distribution et non développement, preuves sur binaires
  release pour G4/G5. Le verdict commun « plans, rien de branché bout en
  bout » n'est contredit par aucun document A–G.
- **Écarts déjà signalés par la synthèse elle-même** (à son crédit) :
  compteurs A 38→40 vs C 38→41 incompatibles tels quels (séquence réelle
  50 avant E/F), B §4 « 4 nouveaux outils » vs 5 définis en B §2/§3.

## 2. Incohérences à corriger (par gravité)

1. **G4 placé avant G2a, alors que G §1 fait dépendre les mutants
   G4b/c/d de G2a.** L'étape 1 enchaîne G4a→G4e→G5, l'étape 2 seulement
   G2. C'est vrai **si** P0-2 = A (retrait complet des MCP Craft, mutants
   sans objet, G §11 D2) — mais la synthèse ne conditionne pas l'ordre à
   cette hypothèse ; si Nlox choisit B (profil restreint), l'ordre est
   faux. De même, G2a « sans attendre le serveur » reste bloqué dans sa
   forme finale par D3/P0-3, non dit à l'étape 2. Correction : G1 + G4a
   en parallèle, G2a avant fermeture des mutants, hypothèse A explicite.
2. **B1 « dès l'étape 0/1 » contredit l'étape 0 elle-même** (« geler les
   noms avant codage », P0-9 « avant d'ajouter le moindre outil ») :
   enregistrer `scope_read` avant le gel P0-7/P0-9 réintroduit le compteur
   faux que l'étape 0 veut éviter. Même tension pour F1–F4/F6 « dès
   l'étape 1 » avant le push P0-1 : préciser prototype/lecture vs
   écriture dans l'arbre non sauvegardé. (Constat au passage :
   `synthese-integration.md` est elle-même non suivie par git au moment
   de cette QA — P0-1 n'est pas théorique.)
3. **E5 avant E4 : inversion silencieuse.** `integration-e.md` déclare
   « ordre = dépendances, pas préférence » avec E4 publication avant E5
   multi-versions ; la synthèse inverse sans justification. E5 ne dépend
   techniquement que de E1/E3, l'inversion est défendable — mais elle
   doit être dite, d'autant que les déclencheurs automatisés d'E5
   touchent la règle d'approbation d'E4. De plus, **E7 (branchement
   local de `render_create` + preuve bout en bout) n'est placé ni à
   l'étape 6 ni à l'étape 7** : risque de sauter la preuve locale avant
   le MCP Quantum, alors que E7 l'exige explicitement.
4. **Compteur E/F non réconcilié, compatibilité V2 non démontrée.** La
   synthèse annonce E = « 7 + 3 » (publication + QA) et conclut à la
   compatibilité avec la cible ~72 ; or P0-7 compte aussi **export +9
   net** autour de `render_create`, collaboration 13, et F ajoute au
   moins `share_link_create`. 50 + 9 + 7 + 3 = 69 avant F/collaboration :
   la cible ~72 suppose donc des arbitrages `ui_only`/opt-in que la
   synthèse ne fait pas. Le §4.3 sous-estime aussi les noms exposés au
   renommage : `audio_ducking` (aucun verbe final) et `template_catalog`
   (nom nouveau, ne bénéficie pas du gel des hérités type
   `effect_catalog`) violent la convention P0-7 autant que
   `color_match_shots`/`audio_meters_read`.
5. **Contradiction inter-vagues non signalée : `asset_import`.** B §3 le
   dit « confiné existant » (flux LUT B2), C §1.2 le dit « lui-même non
   branché ». La synthèse en fait une dépendance (§3) sans trancher ni
   attribuer son branchement à une vague. C'est exactement le type
   d'écart qu'une synthèse doit attraper (comme elle l'a fait pour B4).
6. **Ambiguïté de preuve 311 tests.** §1 : « 311 tests purs relancés
   verts par cette synthèse » (référent = `synthese-p0-p1.md`) vs §6/§7
   « aucun test relancé » par cette tâche. Reformuler pour ne pas
   laisser croire à une re-vérification. Manque aussi le critère de
   sortie mesurable de P0-9/P0-3 : `test_agent_loop` 3 échecs
   `approval_unverified`, ids 135–139/585 à re-prouver.
7. **Ordre interne étape 0** : P0-9 (renommages `project_open`→
   `project_get`, `media_missing_report`→`qa_report`) dépend du registre
   P0-7 (arbitrage qa/qc, gel des noms) mais est listé avant lui, sans
   dépendance notée. Les 4 arbitrages inclus dans P0-7 ne sont pas
   énumérés.
8. **Dépendances F5 incomplètes** : §3 ne lie F5 live qu'à P0-8 ; il faut
   aussi G2b (serveur) et P1-4 (cloud/liens) pour `share_link_create`.
   Le §4 conditionne ce dernier à « P1-4/P1-9 » sans expliquer pourquoi
   la collaboration (P1-9) bloquerait un lien partagé. **G6** : première
   passe à l'étape 0, mais sa fin (après G5, réalignement final) n'est
   placée nulle part.

## 3. Trous de couverture (le plus important)

- **Chantiers sans vague propriétaire** : captions + voix bout en bout,
  transcription, IA média (étapes 5–6 de `synthese-p0-p1.md`) sont cités
  comme consommateurs du socle jobs (étape 4) mais **aucun lot A–G ne les
  branche**. Idem **P1-9 collaboration** et **P1-11 marketplace** :
  seulement « pas d'outils tant que non tranché » (§4.4), aucun lot
  `ui_only` à construire. **P1-8** (binaires git, patch orphelin
  `mcp-quantum-yourcut-staged.patch`) listé sans étape — alors que ce
  patch touche précisément le branchement final. **D6** (texte juridique
  du consentement, bloque l'usage réel de G3) absent de l'étape 3 ; le
  renvoi decisions-v2 vers P0-6 n'est pas explicité. Actions licence
  « sans décision » (copie NOTICE/LICENSE-MIT craft-libs, etc.) absentes.
- **Route `qa_check(kind=loudness)` absente** : P1-2/decisions-v2 en font
  la voie de branchement de la normalisation (528) et du LUFS (553) ;
  ni la vague C ni le tableau d'outils §4 ne la mentionnent.
- **Résiduels hors périmètre non inventoriés** : B exclut 449–451, 454,
  460–466, 472–473, 475 ; D diffère P2/P3, GPU, plugins/OpenFX, nodal ;
  E diffère des formats propriétaires ; A ne couvre que des ids
  partiels. Sans tableau « reste honnête par vague », le tableau §1
  donne une impression de couverture complète des ids qui est fausse.
  (À l'inverse, la partition F1–F8 des 85 ids, prouvée par script dans
  F, méritait d'être reprise comme modèle.)
- **Pas de critères de sortie par étape globale, ni propriétaires, ni
  plan B** : §6 donne des règles de preuve génériques, mais aucune étape
  0–7 n'a de condition de passage vérifiable ; si le serveur Quantum
  (G2b) n'existe pas, le repli clé d'appareil de P0-3 option A n'est pas
  placé dans l'ordre alors que c'est lui qui évite un produit fermé.
  Migrations de données (ré-attestation voix, store jobs, shim bundle)
  mentionnées éparses, jamais comme lots avec rollback.
- **Détail** : `pair_hash` « optionnel » pour B3 (§3) vs convention §4
  « approbation sur le hash exact » et P0-3 (assertion portant
  `pair_hash` selon le geste) : préciser quand l'optionnel est acceptable.

## 4. Question critic-loop : qu'est-ce qui échoue chez Nlox ?

Le chemin le plus probable n'est pas technique mais d'ordonnancement :
coder B1/F1–F4 tôt dans un arbre non poussé (perte au prochain
remplacement de VM), fermer G4 avant G2a puis découvrir les mutants non
approuvables, et annoncer « A–G couvert » alors que captions/voix/IA
média — les fonctions visibles d'un Short — n'ont aucun lot. Les
corrections 1–3 et le tableau des résiduels ferment ces trois risques.

## 5. Non vérifié par cette QA (explicite)

Lecture documentaire croisée uniquement : aucun code relu ligne à ligne,
aucun test relancé, aucun binaire/serveur/appareil exercé.
`plan-registre-outils.md` seulement sondé sur compteurs/noms ;
`p1-licence.md`, `qa-prouvees-ia.md` et les documents P0/P1 individuels
non relus (rapportés via decisions-v2/synthese-p0-p1). Les compteurs git
et d'outils bougent en parallèle : re-vérifier au début de chaque lot
(G0), comme la synthèse le prescrit déjà.

# Synthèse intégration v2 — ordre corrigé, lots propriétaires, critères de sortie

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
`synthese-integration.md` (v1) n'est pas modifiée ; aucun commit.
Cette v2 corrige les 8 incohérences de `qa-synthese-integration.md` et
place les chantiers que la v1 citait sans vague propriétaire :
captions/voix/transcription, IA média, collaboration, marketplace,
route `qa_check(kind=loudness)`, critères de sortie par étape et
plan B si le serveur Quantum (G2b) n'existe pas.

Sources relues pour cette v2 : `qa-synthese-integration.md`,
`synthese-integration.md`, `integration-a.md` … `integration-f.md`,
`integration-g-securite.md`, `decisions-nlox-v2.md`,
`synthese-p0-p1.md`, `p0-captions-voix.md`, `p1-ia-media.md`,
`p1-audio.md` (transcription), `plan-registre-outils.md`
(compteurs, familles, `qa_check`, arbitrages §9).

Règle inchangée, décidée par Nlox : **`yourcut.*` dans le MCP Quantum
unique = toute dernière étape**, jamais un second MCP. Tout ce qui
suit est du branchement **local** prouvé avant cette étape.

## 0. Hypothèses explicites (la v1 les taisait)

- **Hypothèse de base = recommandations A de `decisions-nlox-v2.md`**
  (20 décisions : 9 P0 + 11 P1). En particulier P0-2 = A : helper
  privé hors PATH + MCP Craft **retirés** du livré (= G D1+D2). C'est
  sous cette hypothèse, et elle seule, que les mutants G4b/c/d sont
  « sans objet » (G §11 D2).
- **Branche B explicite** : si Nlox choisit P0-2 = B (profil Craft
  restreint conservé), l'ordre de l'étape 1 change : G2a doit être
  **fermé et prouvé avant** la fermeture des mutants G4b/c/d, car un
  mutant conservé n'est approuvable que par l'approbation authentifiée
  de G2a. Aucun mutant ne se ferme « en attendant ».
- De même, P0-3 = A (assertion unique + hors-ligne clé d'appareil
  limité au local) est l'hypothèse du plan B §3 ; P0-3 = B (tout
  refusé hors-ligne) supprime le plan B et rend G2b bloquant total.

## 1. Carte de correction des 8 incohérences QA

| # QA | Correction dans cette v2 | Où |
|---|---|---|
| 1. G4 avant G2a, hypothèse A tue ; G2a forme finale bloquée par D3/P0-3 non dit | G1 + G4a + G2a en parallèle ; fermeture des mutants G4b/c/d **après** G2a, sauf retrait complet P0-2=A prouvé sur binaires ; branche B écrite ; D3/P0-3 nommé bloquant de la forme finale de G2a | §0, étape 1 |
| 2. B1 « dès l'étape 0/1 » et F1–F4/F6 « dès l'étape 1 » contre gel des noms et arbre non poussé | Avant la sortie d'étape 0 : **lecture/prototype seulement**, aucun enregistrement d'outil, aucune écriture dans l'arbre non sauvegardé. B1 et F1–F4/F6 ne codent qu'après P0-1 (push) + gel P0-7/P0-9 | étape 0, règle R0 |
| 3. E5 avant E4 inversion silencieuse ; E7 non placé | Ordre source restauré **E4 publication avant E5 multi-versions**, justification écrite ; variante E5 anticipée bornée ; **E7 local placé en fin d'étape 6**, avant l'étape 7 | étape 6 |
| 4. Compteur E/F non réconcilié, compatibilité ~72 non démontrée ; noms exposés sous-estimés | Arithmétique complète et conclusion honnête : **~72 n'est pas la somme des vagues** ; deux budgets séparés (cœur V2 / opt-in), arbitrages `ui_only` nommés ; `audio_ducking` et `template_catalog` ajoutés aux noms exposés | §5 |
| 5. `asset_import` : « confiné existant » (B) vs « non branché » (C) | Tranché : **réputé non branché** (C §1.2 fait foi tant qu'aucune preuve contraire) ; branchement attribué au lot socle assets de l'étape 4, avant B2 et C0 | étape 4 |
| 6. Ambiguïté « 311 tests relancés » ; critère de sortie P0-9/P0-3 absent | Reformulé : 311 tests purs relancés par `synthese-p0-p1.md`, **aucun test relancé par la v1 ni par cette v2** ; critère mesurable ajouté (`test_agent_loop` vert, ids 135–139/585 re-prouvés) | §2, étapes 0/2 |
| 7. Étape 0 : P0-9 avant P0-7 alors qu'il en dépend ; 4 arbitrages P0-7 non énumérés | Ordre interne corrigé : P0-1 → **P0-7 (4 arbitrages énumérés)** → P0-9 → G0/G6 | étape 0 |
| 8. F5 live lié au seul P0-8 ; `share_link_create` conditionné à « P1-4/P1-9 » sans explication ; fin de G6 non placée | F5 live exige P0-8 **+ G2b + P1-4** ; rôle exact de P1-9 expliqué (politique, pas technique) ; **G6 se termine après G5** (étape 1) avec réalignement final re-vérifié à l'étape 7 | étapes 1, 6, §4 |

## 2. Preuves : ce qui a été relancé, par qui (correction QA 6)

- **311 tests purs verts** (184 P0 + 127 P1) : relancés par
  `synthese-p0-p1.md` pour sa propre rédaction. Ni la v1 ni cette v2
  n'ont relancé le moindre test, binaire, serveur ou appareil :
  synthèses documentaires uniquement.
- `test_agent_loop` : 12 tests, **3 échecs `approval_unverified`**
  mesurés par `decisions-nlox-v2.md` (fail-closed). C'est le critère
  de sortie mesurable de P0-3/P0-9 : la suite repasse au vert sur
  arbre stabilisé **et** les ids **135–139 et 585** sont re-prouvés
  (tests directs ajoutés pour 135/138/139), sinon ils sont
  rétrogradés à leur tour. Aucune étape qui suppose l'approbation
  authentifiée ne se déclare fermée avant ce vert.

## 3. Ordre global corrigé (étapes 0–7)

Chaque étape a un **critère de sortie vérifiable** et un
**propriétaire** (rôle, pas personne : coordinateur = intégration et
compteurs ; propriétaire de zone = un seul agent par zone de fichiers
à la fois). Une étape ne « passe » pas sur intention : son critère
est la condition d'entrée de la suivante, sauf parallélismes nommés.

### Étape 0 — Sauvegarde, registre, gel (bloque tout codage)

**Règle R0 (correction QA 2)** : avant la sortie de cette étape,
lecture et prototype hors arbre seulement. Aucun outil enregistré
(pas même `scope_read` en lecture seule : l'enregistrement modifie
`scopes.py`/le compteur), aucune écriture dans l'arbre non poussé.
B1, F1–F4, F6 attendent donc la sortie d'étape 0 pour coder ; leur
conception peut avancer en lecture.

Ordre interne corrigé (QA 7) :

1. **P0-1** : commits découpés + push du travail local (compteurs à
   régénérer au moment de l'acte, ils bougent ; la v1 et cette v2
   elles-mêmes ne sont pas suivies par git à leur rédaction — P0-1
   n'est pas théorique). Inclut l'examen **P1-8** avant le commit
   docs : captures hors dépôt (manifeste + SHA), `.ico` avec le
   packaging, et le patch orphelin
   `docs/mcp-quantum-yourcut-staged.patch` **examiné puis appliqué
   ou supprimé, jamais committé tel quel** — il touche le
   branchement final, il ne doit pas survivre jusqu'à l'étape 7.
2. **P0-7** : valider le registre canonique et ses **4 arbitrages**,
   énumérés : (1) `qa` gagne contre `qc` (alias déprécié partout) ;
   (2) plafond dur 120 / cible maturité ~103 acceptés ; (3) les 7
   noms hérités sans verbe final (`qa_report`, `render_status`,
   `effect_catalog`…) **gelés**, sémantique resserrée, pas renommés ;
   (4) presets **immuables** (`preset_create`/`preset_delete`,
   modifier = créer une version, pas d'`update`). Gel des noms A–K
   contre le registre (§5) et contrôle anti-doublon matrice en place
   avant tout nouvel enregistrement.
3. **P0-9** (dépend de P0-7, QA 7) : 7 rétrogradations + 2
   renommages (`project_open`→`project_get`,
   `media_missing_report`→`qa_report` — ce dernier suppose
   l'arbitrage qa/qc et le gel `qa_report` de P0-7), compteur
   23 → 16 `disponible_prouvee_ia`, tests directs 135/138/139/819
   ajoutés. Les ids 135–139/585 restent « à re-prouver » jusqu'au
   vert `test_agent_loop` (§2), pas comptés comme acquis.
4. **G0 + G6 première passe** : baseline de tests datée, zones
   réservées, docs bornées à la garantie réelle (canal MCP unique).
5. **Actions licence sans décision** (dès P0-6/P0-9 tranchés, trou
   QA §3) : copie NOTICE + LICENSE-MIT craft-libs dans
   `LICENSES/craft/` (hash vérifiés), choix permissif
   `r-efi`/`self_cell` documenté, `ai_tool` fantômes des ids 2 et 74
   renommés, manifeste régénéré juste avant toute copie.

**Sortie d'étape 0** : push vérifié sur le remote (pas seulement
commit local) ; registre gelé avec les 4 arbitrages consignés ;
compteur matrice à 16 ; baseline G0 écrite. Propriétaire :
coordinateur.

### Étape 1 — Portes d'exécution (G), ordre corrigé (QA 1 et 8)

Parallèle dès G0, zones disjointes : **G1** confinement processus,
**G4a** allowlist + gate commun Craft, **G2a** vérification
d'approbation côté YourCut, **G6** première passe (déjà lancée).

- **Fermeture des mutants G4b/c/d : après G2a prouvé**, sauf si
  P0-2 = A est prouvé sur binaires release (`tools/list` sans MCP
  Craft ni mutant : les mutants sont alors sans objet et G4b/c/d se
  ferment sur cette preuve, pas sur l'intention). Si P0-2 = B,
  aucun raccourci : G2a d'abord, mutants ensuite (§0).
- **G2a forme finale bloquée par D3/P0-3** (dit explicitement, QA 1) :
  le vérificateur et le double d'émission de test peuvent avancer
  « sans attendre le serveur », mais le mode local hors-ligne
  (clé d'appareil étiquetée vs refus) décide de la forme finale.
  Le double d'émission ne part jamais dans un artefact livré (G5).
- Puis **G4e** (canal GUI/long jobs/bridge), **G5** isolation
  packaging + manifeste CI, et **fin de G6 après G5** (QA 8) :
  réalignement documentaire final sur l'état prouvé par app. G6
  sera re-vérifié à l'étape 7, pas rouvert sans motif.
- Preuves sur **binaires release**, pas sur tests purs (G4/G5).

**Sortie d'étape 1** : `tools/list` des 3 binaires release sans
brut ni mutant libre (ou mutants approuvés via G2a si branche B) ;
manifeste packaging conforme en CI ; G6 réaligné. Propriétaires :
un par app Craft + coordinateur pour G5/G6.

### Étape 2 — Identité et approbation unique (G2b + plan B)

- **G2b** émission serveur Quantum + JWKS + step-up : chemin
  critique externe, à lancer dès P0-3/P0-8 tranchées. **P0-3** :
  une seule assertion signée (`plan_hash` + `pair_hash` /
  `output_sha256` selon le geste, §6), un seul magasin `jti`
  durable. **P0-8** : client OAuth officiel pré-enregistré.
- **Plan B si G2b n'existe pas** (trou QA §3, placé ici) : repli
  P0-3 option A — clé d'appareil au coffre OS, `sub` =
  `device:<empreinte>` étiqueté comme tel, **local uniquement** ;
  publish et approbation renforcée **refusés hors-ligne** ; jamais
  un nom de session OS présenté comme identité authentifiée. Le
  produit reste utilisable en local au lieu d'être fermé, mais :
  identité compte de G3 non prouvée, F5 live impossible,
  collaboration/liens partagés impossibles, MCP Quantum impossible.
  Bascule plan B → G2b : dès que l'émission serveur est prouvée de
  bout en bout (émission → apply → publish sur le vrai serveur, pas
  le double), les assertions device cessent d'être émises pour les
  gestes couverts par le serveur ; les `jti` device déjà consommés
  restent dans le magasin unique (pas de second anti-rejeu).
- F1–F4/F6 codent en parallèle depuis la sortie d'étape 0 (zones
  disjointes) ; F5 se prépare, son activation live attend l'étape 6.

**Sortie d'étape 2** : `test_agent_loop` vert + ids 135–139/585
re-prouvés (§2) ; 16 cas oracle G2 verts contre le vrai code ;
**soit** G2b prouvé sur serveur réel, **soit** plan B prouvé avec
ses refus hors-ligne démontrés et l'étiquetage device visible.
Propriétaire : coordinateur + propriétaire connexion.

### Étape 3 — Consentement voix v3 (G3 + D6)

- **P0-4** : v3 seul + ré-attestation des voix existantes, gate
  captions alignée v3 (y compris l'empreinte audio unique : le
  SHA-256 brut côté captions et l'empreinte du lot voix convergent
  en une seule définition), révocations fraîches. Aucun clonage
  branché avant. Kokoro (sans clonage) avance sans attendre (§7 H2).
- **D6 placé** (trou QA §3) : le texte juridique du consentement
  (déclaration, RGPD/droit à la voix) bloque **l'usage réel** de
  G3, pas son code ; renvoi decisions-v2 → P0-6 explicité : la
  validation juridique se fait dans le programme licence/juridique
  de P0-6, avant tout clonage réel, même si le code G3 est prouvé.
- Migration ré-attestation = lot avec rollback (§8, M1).

**Sortie d'étape 3** : 27 cas G3 verts contre `engines/voice` ;
v1/v2 refusés partout y compris gate captions ; D6 validé ou
clonage réel explicitement maintenu fermé. Propriétaire : voix.

### Étape 4 — Socle jobs, aperçus, assets (prérequis transverse)

- Store de jobs persistant unique (remplace le `JobManager`
  mémoire), lien **plan approuvé → job** (C0, réutilisé par E1, H,
  I), aperçus avant/après réels liés au plan (`pair_hash`, §6),
  annulation coopérative (`cancel_event` dans `run_bounded` ou
  limite documentée).
- **Lot socle assets — propriétaire de `asset_import`** (QA 5) :
  brancher le pont bundle ↔ moteurs (registre `asset_id → chemin
  confiné` construit depuis le bundle via
  `AssetRegistry.resolve_for_engine`, hash revérifié ; sortie moteur
  réenregistrée comme asset avec provenance `derived_from`, jamais
  de chemin exposé). Tant que ce lot n'est pas prouvé,
  `asset_import` est **non branché** (C §1.2) et le flux LUT de B2
  est une hypothèse de conception, pas un existant. Ce lot bloque
  B2, C2/C3, H (burn-in), I (B-roll/fond/upscale).
- Migration du store jobs = lot avec rollback (§8, M2).

**Sortie d'étape 4** : tuer le serveur en plein job, redémarrer,
reprise ou échec propre prouvés ; idempotence durable (même clé =
même job après redémarrage) ; asset d'un autre projet refusé,
sortie réenregistrée relue avec hash concordant. Propriétaire :
socle (un seul, C0/E1/H/I consommateurs).

### Étape 5 — Branchements fonctionnels A, B, C, D, H

Ordre interne contraint, parallélismes par zones disjointes :

1. **Vague A d'abord** (après P1-1) : transitions/keyframes/texte/
   vitesse ; pose le shim d'état (`transitions`/`texts`, migration
   M3 §8) et l'encodage sans flottant des keyframes dont D dépend
   (D §5.4). Rendu visuel FilmCraft non prouvé = dit tel quel.
2. **Vague B** : B0 réconcilier `color_update` (changement cassant
   de schéma et de hash de plan, migration M4 §8) → B1 `scope_read`
   (**après sortie d'étape 0 seulement**, R0 ; lecture seule,
   instrument de preuve de B2/B3) → B2 LUT confiné (après socle
   assets étape 4) → B3 match → B4 clôture, compteur B corrigé :
   **5 nouveaux outils** (3 read dont `lut_compare`, 2 write), pas
   les « 4 » de B §4 — ou retrait explicite de `lut_compare` par le
   coordinateur, pas les deux à la fois.
3. **Vague C** : C0 (étape 4) → C1 meters → C2 ducking → C3
   restauration (après P1-2). **Route loudness placée** (trou QA
   §3) : mesure LUFS (553) et normalisation (528) se branchent par
   **`qa_check(kind=loudness)`** pour la mesure (P0-7/P1-2 :
   `qa_report` resserré ne mesure rien) et un **outil d'écriture
   borné** pour la normalisation, nom à geler à l'étape 0 (§5) ;
   les deux ids restent `codee_non_prouvee` jusqu'à preuve bout en
   bout sur cette route. C4 différé (lane SoundCraft, meters temps
   réel, stems 532–536, débreath/résonances 522/525).
4. **Vague D après A** : catalogue 308 généré + classification
   P1/P2/P3 publiée (compte exact = livrable, pas estimation) →
   `effect_catalog` filtré → pile/params typés → pont clip→comp
   hôte + rendu templates. Preuve de sortie = rendu réel (10 effets
   de référence, 6 templates 16:9/9:16), pas le catalogue.
5. **Lot H — captions/voix/transcription** (§7), en parallèle de
   A–D dès l'étape 4 close (zones disjointes), H3 seulement après
   l'étape 3.

**Sortie d'étape 5** : par vague, bout en bout MCP réel (plan →
approbation → apply/job → relecture → undo exact, idempotence
rejouée, refus typés) ; compteurs d'outils recomptés à chaque
atterrissage (§5). Propriétaires : un par vague, écritures
sérialisées sur les fichiers partagés (`server.py`, `scopes.py`,
`semantic.toml`, `rules.toml`, `core/operations.py`,
`core/bundle.py`).

### Étape 6 — Export/QA/publication (E), IA média (I), collab/marketplace UI (J/K), natif (F7/F8)

Ordre E restauré (QA 3) — **`integration-e.md` déclare « ordre =
dépendances, pas préférence », la v2 le suit** :

- **E0** après P0-5 (CRF) : 7 routes `ready`, un export réel par
  route (fichier + ffprobe + QA + manifeste SHA). Aucune route
  `ready` aujourd'hui (7/7 `blocked`).
- **E1** jobs persistants (étape 4) → **E2** formats par famille →
  **E3** QA avant/après (la porte ; `qa_check`/`qa_file_check`
  avec `blocking` en politique, corrections réversibles 1254,
  validation humaine 1258 sur `pair_hash`) → **E4 publication**
  (gardes d'abord, plateformes ensuite, paquet préparé d'abord
  P1-10, rien publié sans approbation sur le SHA exact) → **E5
  multi-versions**. Justification : les déclencheurs automatisés
  d'E5 (fin de rendu, dossier surveillé) préparent des plans dont
  la publication relève des gardes E4 ; inverser E5/E4, comme la
  v1, risquait une automatisation sans porte. Variante anticipée
  bornée, si le coordinateur la veut : E5 limité à la génération
  multi-ratios/langues **locale sans publication** après E1/E3,
  déclencheurs et publication seulement après E4 — à consigner,
  pas silencieuse.
- **E6** FFmpeg/licences (P0-6) : bloquant **distribution**, pas
  développement local ; fermé avant tout installeur public.
- **E7 local placé ici** (QA 3) : brancher `render_create` +
  `job_status`/`job_cancel` dans le MCP **local** et prouver bout
  en bout (plan → aperçu → approbation → rendu → QA → manifeste)
  **avant** l'étape 7. Sans E7, l'étape 7 déploierait dans le MCP
  Quantum un export jamais prouvé localement — exactement ce que
  E7 interdit.
- **Lot I — IA média** (§7) après licences vérifiées, un moteur par
  fonction.
- **Lots J/K — collaboration et marketplace `ui_only`** (§7) :
  construits en interface, aucun outil MCP d'écriture tant que
  P1-9/P1-11 = A.
- **F5 live** seulement ici, et seulement si **P0-8 + G2b + P1-4**
  (QA 8, §4) ; sinon bouton désactivé assumé, plan B en vigueur.
- **F7/F8** natif et matériel : machines/appareils réels,
  P1-5/P1-6/P1-7 ; ne bloquent pas F1–F6.

**Sortie d'étape 6** : 7 routes E0 prouvées par export réel ; E7
local bout en bout vert ; E6 fermé ou distribution explicitement
maintenue fermée. Propriétaires : E, I, J/K, F séparés.

### Étape 7 — Preuves finales, puis MCP Quantum unique (G7)

Rejouer oracles et suites, boucle complète réelle (preview →
approbation serveur → apply/publish → rendu borné → consentement si
voix), audit 27 points, binaires release re-vérifiés, G6
re-vérifié, appareil réel de Nlox. Le patch P1-8 a été réglé à
l'étape 0 : rien d'orphelin ne touche ce branchement. **Seulement
ensuite** : `yourcut.*` dans le MCP Quantum unique et retest live.
Aucune annonce publique de la garantie d'approbation avant (D7).
Si G2b n'existe toujours pas, l'étape 7 ne peut pas se fermer :
le produit reste en plan B local, dit tel quel, pas d'annonce.

**Sortie d'étape 7** : preuves archivées datées + retest live du
MCP Quantum unique. Propriétaire : coordinateur.

## 4. Dépendances corrigées (extraits qui changent vs v1)

| Dépendance | Sens | Source |
|---|---|---|
| P0-7 (registre + 4 arbitrages) | bloque P0-9 (renommages) et tout enregistrement d'outil, y compris lecture seule B1 | QA 2, 7 |
| P0-1 (push vérifié) | bloque tout codage dans l'arbre, F1–F4/F6 compris ; avant : lecture/prototype | QA 2 |
| G2a prouvé | bloque la fermeture des mutants G4b/c/d, sauf retrait P0-2=A prouvé sur binaires | G §1, QA 1 |
| D3/P0-3 | bloque la forme finale de G2a (mode local), pas son vérificateur | G §11, QA 1 |
| G2b absent | plan B clé d'appareil (local, publish refusé) ; bloque G3 identité, F5 live, J, étape 7 | P0-3 A, QA §3 |
| Socle assets (`asset_import` branché, étape 4) | bloque B2 LUT, C2/C3, H burn-in, I | C §1.2, QA 5 |
| `qa_check(kind=loudness)` | route unique de mesure LUFS 553 ; normalisation 528 = écriture bornée séparée | P0-7, P1-2, QA §3 |
| E4 gardes publication | bloquent les déclencheurs automatisés E5 | E §4, QA 3 |
| E7 local prouvé | bloque l'étape 7 (MCP Quantum) | E §4 E7, QA 3 |
| F5 live | exige P0-8 **+ G2b + P1-4** (hébergement des liens) | F §6, QA 8 |
| `share_link_create` (MCP) | exige P1-4 (hébergement) + G2b + P0-8 ; **P1-9 n'est pas un bloquant technique** : c'est la décision de politique qui dit si la famille collaboration entre dans le MCP (opt-in) ou reste `ui_only`. Si P1-9 = A, l'outil n'existe pas côté MCP, le lien se crée en UI (lot J) ; si P1-9 = B un jour, il entre en groupe opt-in avec `share_link_list`/`share_link_revoke` et expiration obligatoire | QA 8 |
| D6 juridique (via P0-6) | bloque l'usage réel du clonage G3/H3, pas leur code | G §11, QA §3 |
| Licence moteur vérifiée et datée | bloque tout téléchargement/embarquement IA média (I), fonction par fonction | p1-ia-media |
| G6 fin | après G5 (étape 1), re-vérifié étape 7 | G §8, QA 8 |

## 5. Compteurs d'outils réconciliés (QA 4) — ~72 n'est pas une somme

Arithmétique des plans, base 38 outils actuels gelés :

| Ajout | Delta | Cumul |
|---|---:|---:|
| A (`text_update`, `clip_speed_set`) | +2 | 40 |
| B (5 réels, §étape 5) | +5 | 45 |
| C (`audio_meters_read`, ducking, restauration) | +3 | 48 |
| D (`template_*`, §noms) | +2 | 50 |
| Export/rendu/jobs autour de `render_create` (P0-7) | +9 net | 59 |
| Publication (P0-7) | +7 | 66 |
| QA (`qa_check`, `qa_file_check`, `qa_catalog_list`) | +3 | **69** |
| Normalisation bornée (528), si outil nouveau | +1 | 70 |
| F `share_link_create` (+ `list`/`revoke` si MCP) | +1 à +3 | 71–73 |
| Collaboration (P0-7) | +13 | 84–86 |
| Marketplace/plugins, captions/voix, IA média | non comptés ci-dessus | > 86 |

Conclusions honnêtes, contraires à la compatibilité annoncée en v1 :

- **La cible V2 ~72 du registre** (38 + export 9 + publication 7 +
  collaboration 13 + QA 3 = 70, ~72 avec marge) décrit les familles
  de la tranche 91–150 ; elle **ne contient pas** A–D (+12). Les
  additionner donne 69 avant F, collaboration, marketplace,
  captions/voix et IA média : la cible ~72 suppose donc des
  arbitrages que la v1 ne faisait pas. Ils sont faits ici :
- **Budget cœur V2 ≤ ~72** = profil par défaut exposé : 38 + A–D
  (12) + export/QA (12) + publication paquet préparé (7) + F liens
  si MCP (≤3) ≈ 69–72. Collaboration (13), marketplace et
  installation de plugins sont **hors cœur** : `ui_only` d'abord
  (P1-9/P1-11 = A), groupes opt-in éventuels comptés dans le
  plafond dur 120 et la cible maturité ~103, jamais dans le cœur.
  Captions/voix/transcription (H) et IA média (I) doivent tenir
  dans le budget maturité « audio/captions/voix/… +15 » du registre
  (dont C consomme déjà 3) : chaque outil H/I nouveau se justifie
  contre ce budget à l'étape 0, sinon il fusionne (arguments) ou
  passe `ui_only`/opt-in.
- **Plafond dur 120** compte la surface totale, opt-in inclus
  (registre §4). Tout ajout au-delà exige fusion ou retrait dans la
  même proposition. Chaque vague recompte le compteur réel du
  serveur à son atterrissage ; aucun delta de plan ne fait foi.
- Écart registre ~103 (§4) vs ~102 (§9.2) : à corriger dans le plan
  à l'étape 0, une seule cible écrite partout.

**Noms exposés au renommage** (convention
`yourcut.<objet>[_<qualificatif>]_<verbe>`, verbe fermé, `_plan`
banni ; les 7 hérités gelés de P0-7 arbitrage 3 ne bénéficient qu'à
eux-mêmes) — à geler à l'étape 0, aucun enregistré avant :

- `audio_ducking` : **aucun verbe final** (QA 4) — candidat à geler
  type `audio_duck_apply` ou équivalent du registre.
- `template_catalog` : nom nouveau, **ne bénéficie pas du gel**
  d'`effect_catalog` (QA 4) — le registre prévoit déjà
  `template_list`/`template_apply` : s'y aligner ou justifier.
- `color_match_shots` (verbe + nom pluriel), `audio_meters_read`
  (pluriel), `scope_read` (objet ambigu scopes vidéo/autorisation,
  risque noté par B §6), `lut_compare` si conservé.
- Normalisation bornée et outils H/I/J/K : noms proposés au gel,
  pas inventés au branchement.

## 6. `pair_hash` : quand l'optionnel est acceptable (détail QA §3)

Convention : approbation sur le hash exact du geste. `pair_hash`
(aperçu avant/après) fait partie de l'assertion signée **quand
l'approbation repose sur un diff visuel** : B3 match, E3
corrections 1254/1258, E4 publication (aperçu du contenu exact),
rendu templates D, I fond/upscale/B-roll inséré, H burn-in
(captions gravées visibles). Il est **optionnel seulement** quand la
preuve est numérique et déjà dans le plan : paramètres bornés
couverts par `plan_hash` + mesure avant/après enregistrée
(`scope_read` B1/B2, meters/loudness C, `qa_check` chiffré) — et
l'option est alors consignée dans le plan, pas implicite. Jamais
optionnel pour publish (`output_sha256` obligatoire) ni pour un
geste dont l'effet n'est ni mesuré ni montré.

## 7. Lots propriétaires des chantiers sans vague (trou QA §3)

### Lot H — Captions, voix, transcription (propriétaire : captions/voix)

Contrat existant : `p0-captions-voix.md` (job
`yourcut.p0-captions-voix/1`, runner 12 étapes, gates consentement/
zone sûre/LUFS, 26 tests purs) + transcription `p1-audio.md` §3
(contrat fail-closed, cues/SRT/VTT ; SoundCraft = coquille
`{enabled, language}` aujourd'hui, faster-whisper réel côté
captions). Rien n'est branché bout en bout.

- **H1 Transcription + captions sans synthèse** (après étape 4) :
  adaptateur faster-whisper derrière le contrat transcription,
  `captions_generate` (nom registre) à côté de
  `captions_get`/`captions_update` existants, alignement script
  (ratio ≥ 0,55), chunk 2-3 mots, zone sûre Shorts (centre 71,5 %,
  encre ≤ 68 % au pic du pop, zéro warning/chevauchement), ASS
  échappé, burn-in FFmpeg confiné (G1 + socle assets). Preuve :
  média réel FR, captions gravées visibles, QA zone sûre zéro
  warning ; timings estimés ≠ transcription, dit si repli.
- **H2 Voix Kokoro** (sans clonage, dès étape 4, sans attendre
  G3) : catalogue fermé de voix, clonage structurellement refusé
  (`cloning_forbidden`), `ai_disclosure: true` obligatoire,
  QA voix −16 LUFS ±1 / TP ≤ −1 dBTP fail-closed, mix final
  −14 LUFS ±1 (ducking + loudnorm 2 passes mesuré), mesure via
  `qa_check(kind=loudness)`. Preuve : synthèse réelle + écoute
  humaine + mesures, pas les 26 tests purs.
- **H3 Clonage Pocket** (après étape 3 **et** D6 validé) : gate
  consentement **v3** alignée (le contrat captions actuel n'accepte
  que v2 : mise à jour = partie du lot, empreinte unique),
  vérification cryptographique par `engines/voice/consent.py`
  avant synthèse, zéro audio et aucun repli silencieux si refus.
  Preuve : clonage réel consenti + refus prouvés (expiré, révoqué,
  hors portée langue/finalité/commercial).

### Lot I — IA média (propriétaire : IA média, après E3/E7 local ou en parallèle borné)

Contrat existant : `p1-ia-media.md` (4 fonctions, moteurs séparés,
code/poids = 2 licences, cloud BYOK + consentement par job,
provenance obligatoire, 26 tests purs, **toutes licences
`licence_verified=False` ⇒ exécution bloquée par design**).

- **I0 Licences d'abord** : revérifier chaque licence sur source
  officielle, dater, `licence_verified=True` moteur par moteur —
  **un seul moteur par fonction d'abord** (suggestion du contrat :
  Argos ou OPUS-MT fr↔en, Pexels, rembg, Real-ESRGAN). NLLB écarté
  par défaut (poids CC-BY-NC, vidéos monétisées). Aucun moteur
  embarqué/téléchargé avant I0 pour ce moteur (P0-6).
- **I1 Traduction captions** (après H1 : consomme l'asset captions,
  mêmes ids/timecodes rendus, > 25 car/s signalé), **I2 B-roll**
  (`licence_record` avant insertion, attributions CC-BY à
  l'export), **I3 Fond IA** (remove/replace/generate, seed
  obligatoire), **I4 Upscale** (×1,5/×2/×4 bornés). Exécuteurs en
  processus séparé (patron captions/engines), approbation sur
  `job_hash` exact, aperçu avant/après (`pair_hash`, §6) avant
  application timeline, sortie en `asset_id` + provenance.
- Preuve par fonction : un vrai média, licences affichées UI au
  téléchargement et à l'export. Sans I0, le lot reste un contrat.

### Lot J — Collaboration `ui_only` (propriétaire : interface/connexion)

P1-9 = A : **construire l'interface, pas les 13 outils MCP**.
Présence, commentaires, rôles, verrous, revues et liens partagés en
UI d'abord (F5 préparé) ; aucun `collab_*`/`comment_*`/
`share_link_*` enregistré côté MCP. Le lien partagé UI exige quand
même hébergement tranché (P1-4) + sessions réelles (G2b/P0-8) pour
être live ; en plan B, collaboration = locale/désactivée assumée.
Groupe opt-in MCP seulement après identité + approbation signée +
cloud tranchés, scope renforcé rôles/liens, compté hors cœur (§5).
Preuve J : parcours UI 2 appareils, révocation = accès refusé sans
oracle, projets locaux intacts après révocation.

### Lot K — Marketplace/plugins `ui_only` (propriétaire : interface/licences)

P1-11 = A : lecture possible (`marketplace_item_list`/`plugin_list`
si gelés à l'étape 0), **installation par l'humain en UI
uniquement** ; aucun `marketplace_item_install`/`plugin_install`
côté IA avant modèle de confiance plugins (signature, sandbox,
licences vérifiées P0-6). Le lot construit : catalogue UI,
affichage licences/restrictions, installation humaine vérifiée
(hash/signature), désinstallation propre. Preuve K : plugin/template
réel installé par UI, refus d'un artefact non signé démontré.

## 8. Migrations avec rollback (trou QA §3)

| Lot | Migration | Rollback |
|---|---|---|
| M1 (étape 3) | Ré-attestation voix v2→v3, gate captions alignée, empreinte unique | v2 reste refusée pour tout nouveau clonage ; voix non ré-attestées = clonage fermé, Kokoro inchangé ; pas de retour v2 silencieux |
| M2 (étape 4) | Store jobs persistant remplace `JobManager` mémoire, anti-rejeu `jti` durable | Jobs en cours drainés ou échoués proprement avant bascule ; ancien magasin lu en lecture seule le temps de la preuve de reprise |
| M3 (étape 5 A/D) | Shim bundle `transitions`/`texts`, keyframes sans flottant, un seul shim A+D | Aller-retour champs inconnus prouvé ; bundle ancien relu sans perte ou refus typé, jamais conversion silencieuse |
| M4 (étape 5 B0) | Schéma `color_update` étendu, hash de plan | Ancien `intensity` accepté ou migré explicitement ; plans déjà approuvés : re-approbation si hash change, pas d'exécution d'un plan différent |
| M5 (étape 0) | Renommages registre/P0-9, alias ancien→canonique jamais exposés MCP | Alias audités dans le catalogue ; un alias sans usage après réécriture est supprimé, pas conservé « au cas où » |

## 9. Reste honnête par vague (trou QA §3)

Le tableau des périmètres ne vaut pas couverture complète des ids.
Résiduels explicites, à ne pas promettre :

| Vague | Hors périmètre / différé |
|---|---|
| A | Ids partiels seulement (192, 200, 288–289, 344–356, 375–377/386–388 partiels) ; rendu visuel FilmCraft des 4 domaines non prouvé |
| B | 449, 450–451, 454, 460–466, 472–473, 475 hors vague ; export LUT par chemin libre refusé |
| C | C4 : lane SoundCraft, meters temps réel, stems 532–536, 522/525 ; qualité perceptuelle réelle non prouvée |
| D | P2 différé en bloc (référence/analyse), P3 partiel déclaré, GPU 293, plugins/OpenFX 290–291, nodal 327, packs pro 292, fidélité pixel vs After Effects |
| E | ProRes RAW 775, CineForm 778, MPEG-4 Part 2 780, Dolby Atmos 802 non promis ; formats propriétaires et plateformes au-delà de YouTube/TikTok/Reels à décider |
| F | Partition F1–F8 des 85 ids prouvée par script (7/12/12/7/9/16/7/15) — modèle à reprendre ; F7/F8 sans matériel réel = non prouvés |
| G | Canal GUI/API bibliothèque peuvent révéler des surfaces (G4e) ; `melt` réel, Windows/macOS réels à prouver |
| H | Qualité transcription FR réelle, écoute voix, rendu pop captions : QA humaine/appareil, hors logique pure |
| I | Toute fonction sans I0 ; moteurs supplémentaires par fonction après le premier prouvé |
| J/K | Opt-in MCP collaboration et installation IA : hors surface tant que P1-9/P1-11 = A |

## 10. Critic-loop — qu'est-ce qui échoue chez Nlox ?

Passe adversariale sur cette v2 (exactitude, cas limites, sécurité,
cohérence) :

- **Le risque d'ordonnancement de la QA est fermé** : plus de codage
  B1/F dans un arbre non poussé (R0), plus de G4 fermé avant G2a
  sans hypothèse écrite (§0/étape 1), plus de « A–G couvert » sans
  lot pour captions/voix/IA média (H/I propriétaires, étapes 5/6).
- **Risque restant n°1 : G2b n'existe pas.** Le plan B rend le
  produit local utilisable, mais l'étape 7 et toute annonce restent
  fermées. Si le serveur Quantum est loin, le dire tôt à Nlox avec
  ce que le plan B donne et ne donne pas (§étape 2), pas découvrir
  le blocage à l'étape 7.
- **Risque n°2 : le compteur cœur ~72 tient seulement si J/K
  restent `ui_only` et H/I tiennent dans +15.** Chaque « petit outil
  en plus » doit passer le gel et le recompte, sinon on ré-émet les
  doublons que P0-7 existe pour empêcher.
- **Risque n°3 : preuves sur surface réelle.** Binaires release
  (G4/G5), export réel par route (E0), média réel (H/I), appareil
  réel (F4/F7/F8, étape 7) : aucun critère de sortie ci-dessus ne
  se satisfait en tests purs. Un lot « vert » sans sa surface est
  un lot non fermé, à écrire comme tel.
- Cas limites vérifiés dans l'ordre : P0-2 = B (§0), P0-3 = B (pas
  de plan B), E5 anticipé borné (étape 6), consentement expiré/
  révoqué (H3), licence NC sur vidéo monétisée (I0), révocation
  session (J), artefact non signé (K).

## 11. Non vérifié par cette v2 (explicite)

Lecture documentaire croisée uniquement : aucun code relu ligne à
ligne, aucun test relancé (les 311 sont ceux de `synthese-p0-p1.md`,
§2), aucun binaire/serveur/média/appareil exercé. Les compteurs git
et d'outils bougent en parallèle : re-vérifier au début de chaque
lot (G0), comme les sources le prescrivent. Les noms candidats du
§5 sont des propositions à geler à l'étape 0, pas des noms
enregistrés. Aucune décision P0/P1 n'est prise par ce document :
recommandations A supposées, branches B écrites là où l'ordre en
dépend.

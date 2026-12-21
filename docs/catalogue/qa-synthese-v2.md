# QA critique — `synthese-integration-v2.md` (critic-loop, lecture croisée)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
Aucune modification de `synthese-integration-v2.md`, aucun commit.
Sources croisées : `qa-synthese-integration.md` (les 8 incohérences et
les trous de son §3), `synthese-integration-v2.md`,
`decisions-nlox-v2.md` (20 décisions, recommandation A partout).
Lecture documentaire uniquement : aucun code relu ligne à ligne,
aucun test, binaire, serveur, média ou appareil exercé. Les
documents A–G, H/I sources (`p0-captions-voix.md`, `p1-ia-media.md`)
et `plan-registre-outils.md` n'ont pas été relus ici : leurs chiffres
sont rapportés via la v2 et decisions-v2, pas re-prouvés.

## Verdict

**Conditionnel renforcé — utilisable comme plan d'exécution sous
l'hypothèse « tout en A », après 5 corrections ciblées (§5).**
Les 8 incohérences QA sont toutes traitées, 5 fermées, 3 fermées
partiellement (2, 4, 8) ; les chantiers sans propriétaire de la
v1 ont des lots H/I/J/K, chaque étape 0–7 a un critère de sortie
et un propriétaire, et le plan B G2b est placé. Ce qui reste n'est
pas un refaire : ce sont des contradictions internes à la v2
(R0 contre « dès G0 »), un désaccord de comptabilité avec
decisions-v2 (définition de la cible ~72, P1-4 = A), et des
critères de sortie d'étapes 5/6 qui ne couvrent pas tous leurs lots.

## 1. Les 8 incohérences QA, une par une

| # | État | Preuve dans la v2 | Réserve |
|---|---|---|---|
| 1. G4 avant G2a, hypothèse A tue | **Fermée** | §0 hypothèse P0-2 = A explicite + branche B écrite ; étape 1 : G1/G4a/G2a en parallèle, fermeture G4b/c/d après G2a prouvé, sauf retrait P0-2 = A prouvé sur binaires release ; D3/P0-3 nommé bloquant de la forme finale de G2a | Sortie d'étape 1 à durcir (§3) |
| 2. B1/F1–F4 avant gel et push | **Partielle** | Règle R0 étape 0 : lecture/prototype seulement avant la sortie, aucun outil enregistré, B1 et F1–F4/F6 codent après P0-1 + gel P0-7/P0-9 | R0 se contredit dans la v2 même (§2.1) |
| 3. E5 avant E4, E7 non placé | **Fermée** | Étape 6 : ordre source restauré E4 avant E5 avec justification (déclencheurs E5 sous les gardes E4), variante anticipée bornée et à consigner ; E7 local en fin d'étape 6, bloquant l'étape 7 (§4) | Ambiguïté publish P1-10 (§2.4) |
| 4. Compteur E/F, ~72, noms exposés | **Partielle** | Arithmétique exacte et honnête : 38 + A–D 12 = 50, + export 9 + publication 7 + QA 3 = 69 avant F/collaboration ; `audio_ducking` et `template_catalog` ajoutés aux noms à geler ; écart ~103/~102 signalé | Formule du budget cœur incomplète et cible ~72 redéfinie sans l'accord que decisions-v2 suppose (§2.2) |
| 5. `asset_import` B contre C | **Fermée** | Tranché fail-closed : réputé non branché (C §1.2) tant qu'aucune preuve contraire ; lot socle assets propriétaire à l'étape 4, avant B2/C2/C3/H/I ; critère de sortie avec refus inter-projets et hash | Migration des projets existants vers le registre `asset_id` absente des lots M1–M5 (§3) |
| 6. « 311 tests relancés », critère P0-9/P0-3 | **Fermée** | §2 : 311 = 184 + 127 relancés par `synthese-p0-p1.md`, aucun test relancé par la v1 ni la v2 ; critère mesurable : `test_agent_loop` vert (3 échecs `approval_unverified` actuels) + ids 135–139/585 re-prouvés, en sortie d'étape 2 | Compteur 16 de l'étape 0 provisoire (§2.5) |
| 7. P0-9 avant P0-7, 4 arbitrages | **Fermée** | Étape 0 : P0-1 → P0-7 → P0-9 → G0/G6 ; les 4 arbitrages énumérés et conformes à decisions-v2 P0-7 (qa/qc, plafond 120/~103, 7 noms gelés, presets immuables) | Deuxième push implicite non écrit (§2.1) |
| 8. F5/`share_link_create`/G6 | **Partielle** | F5 live exige P0-8 + G2b + P1-4 ; rôle de P1-9 expliqué (politique `ui_only`/opt-in, pas bloquant technique) ; fin de G6 après G5 (étape 1), re-vérifiée étape 7 | Sous l'hypothèse de base, P1-4 = A ferme F5 au lieu de le conditionner (§2.3) |

## 2. Réserves détaillées (passes cohérence + exactitude)

### 2.1 R0 contre l'étape 1 « dès G0 » et les écritures de l'étape 0

R0 dit : avant la sortie d'étape 0, « aucune écriture dans l'arbre
non poussé ». Or (a) l'étape 1 démarre « parallèle dès G0 », et G0
est le point 4 **de** l'étape 0, avant sa sortie : G1/G4a/G2a
coderaient donc sous R0, ou R0 a une exception non écrite ;
(b) l'étape 0 elle-même écrit (registre P0-7, renommages P0-9,
copies licence point 5) **après** le push P0-1 : la sortie
« push vérifié sur le remote » suppose donc un second push
couvrant P0-7/P0-9/licences, jamais écrit. Correction : R0
s'applique au codage fonctionnel hors lots de l'étape 0 ; G1/G4a/
G2a en conception jusqu'à la sortie (ou exception nommée) ;
sortie d'étape 0 = push final vérifié incluant les points 2–5.

### 2.2 Compteur : formule cœur incomplète, cible ~72 redéfinie

L'arithmétique du tableau §5 est exacte, mais la formule du
budget cœur (38 + A–D 12 + export/QA 12 + publication 7 + F ≤ 3
≈ 69–72) omet l'outil de normalisation bornée (+1, ligne propre
du tableau : cœur réel 70–73), les lectures K
(`marketplace_item_list`/`plugin_list` si gelées à l'étape 0) et
au moins `captions_generate` côté H, relégués dans le « +15 »
maturité dont C consomme déjà 3 sans que le solde soit tenu.
Surtout, decisions-v2 compte la collaboration **dans** les ~72
(P0-7 : 38 + 9 + 7 + 13 + 3 = 70 ; P1-9 : « 13 des ~72 outils
V2 »), alors que la v2 met la collaboration hors cœur et A–D
dedans : le total reste ~72 par coïncidence, la définition
change. C'est défendable, mais c'est un arbitrage à valider
explicitement (coordinateur/Nlox), sinon deux définitions de
« V2 ~72 » coexistent. Idem B = 5 outils « ou retrait de
`lut_compare` » : le §5 compte 5, le retrait doit recompter.

### 2.3 P1-4 = A ferme F5, `share_link_create` et le live du lot J

Decisions-v2 P1-4 recommandation A = « pas de cloud pour
l'instant, local d'abord ». La v2, qui suppose tout en A, traite
P1-4 comme une condition à remplir (« F5 live seulement si
P0-8 + G2b + P1-4 »). Sous l'hypothèse de base, la conclusion
correcte est plus forte : F5 live, le lien partagé (UI lot J
compris) et `share_link_create` sont **fermés par décision**,
rouverts seulement si Nlox choisit P1-4 = B (fournisseur,
hébergement, coût). Même famille : la v2 n'écrit de branche B
que pour P0-2/P0-3 ; un choix B sur P0-5 (Mbps), P1-9, P1-10 ou
P1-11 invalide le lot concerné sans que ce soit dit. À écrire :
tout non-A hors P0-2/P0-3 = replan du lot touché avant codage.

### 2.4 Publication : P1-10 = A contre « apply/publish » de l'étape 7

P1-10 = A : préparation du paquet d'abord, envoi par
l'utilisateur, envoi direct renforcé seulement après preuve sur
comptes réels + approbation signée. La v2 le dit à l'étape 6
(E4), mais l'étape 7 rejoue « preview → approbation serveur →
apply/publish → rendu borné » sans préciser si ce publish est
le paquet préparé ou l'envoi direct. Si c'est l'envoi direct, il
entre sans son critère propre (comptes réels, `output_sha256`,
approbation renforcée) ; la sortie d'étape 6 ne l'exige pas,
celle de l'étape 7 non plus. Trancher dans le texte.

### 2.5 Compteur 16 provisoire, oracle G2 non sourcé ici

Sortie d'étape 0 : « compteur matrice à 16 », alors que les ids
135–139/585 inclus dans ces 16 restent « à re-prouver » jusqu'au
vert `test_agent_loop` (étape 2) et seront rétrogradés sinon
(decisions-v2 P0-9). Écrire « 16 provisoires, dont 6 à
re-prouver » pour ne pas ré-émettre le sur-comptage que P0-9
corrige. Les « 16 cas oracle G2 » et « 27 cas G3 » des sorties
d'étapes 2/3 ne figurent pas dans decisions-v2 : rapportés des
documents G, non re-vérifiés par cette QA.

## 3. Trous QA §3 : fermés, et ce qui reste

- **Lots propriétaires H/I/J/K : fermé.** H1 transcription/
  captions, H2 Kokoro sans attendre G3, H3 clonage après étape 3
  + D6 ; I0 licences d'abord, un moteur par fonction, NLLB écarté
  par défaut ; J/K `ui_only` construits en interface, preuves
  nommées (révocation sans oracle, artefact non signé refusé).
  Réserve : H2 et la vague C mesurent via
  `qa_check(kind=loudness)`, mais l'outil `qa_check` lui-même
  n'apparaît qu'en E3 (étape 6) : qui l'implémente, et avant
  l'étape 5 ? La route loudness est placée, son propriétaire
  d'implémentation ne l'est pas.
- **Route `qa_check(kind=loudness)` : placée** (étape 5 vague C,
  mesure 553 par `qa_check`, normalisation 528 en écriture bornée
  séparée, statuts `codee_non_prouvee` jusqu'à preuve) — réserve
  propriétaire ci-dessus, et nom de l'outil de normalisation à
  proposer au gel, pas seulement « à geler ».
- **P1-8 et D6 : placés** (patch orphelin réglé à l'étape 0,
  jamais committé tel quel ; D6 bloque l'usage réel du clonage,
  renvoi P0-4 → P0-6 de decisions-v2 explicité). Réserve : sortie
  d'étape 3 disjonctive (« D6 validé **ou** clonage maintenu
  fermé ») et valideur juridique non nommé : l'étape peut passer
  sans D6, H3 reste alors fermé — acceptable si écrit comme
  état, pas comme fermeture.
- **Actions licence sans décision : placées** (étape 0 point 5,
  conformes à decisions-v2). Le reste du programme P0-6
  (FFmpeg épinglé, `cargo deny`, stage nfpm, listing d'artefacts)
  est en E6 étape 6, bloquant distribution : cohérent, mais
  P1-5 (listing réel à chaque release) n'est rattaché à aucun
  critère de sortie.
- **Reste honnête par vague : fermé** (§9, résiduels B/D/E/A/F/G
  repris, partition F 7/12/12/7/9/16/7/15 = 85 exacte, modèle
  cité). H/I/J/K y figurent.
- **Migrations avec rollback : fermées pour M1–M5**, avec
  l'honnêteté M1 (pas de retour v2 silencieux = fail-closed, pas
  un rollback). Manque la migration des projets existants vers
  le registre `asset_id` de l'étape 4 (chemins actuels →
  assets confinés, bundle ancien relu ou refus typé).
- **`pair_hash` : fermé en principe** (§6, obligatoire quand
  l'approbation repose sur un diff visuel, optionnel consigné
  quand la preuve numérique est dans le plan, jamais optionnel
  pour publish). Réserve : B2 LUT rangé côté optionnel
  (`scope_read` B1/B2) alors que l'effet est visuel et qu'une
  mesure de scope ne montre pas un décalage couleur ; les
  transitions/texte/vitesse de A, visuels, ne sont pas listés.
- **Non placés, hors des 8 mais dans decisions-v2** : P1-3
  (langue par défaut, preuve `fr_BE`) n'a aucun lot ni critère ;
  P0-8 est cité à l'étape 2 sans critère de sortie propre
  (pré-enregistrement, PKCE, tokens au coffre, révocation
  prouvée) alors que F5/J/G2b en dépendent ; P1-6 (PWA sur
  appareils réels) seulement via F7/F8 générique.

## 4. Critères de sortie et plan B

**Critères de sortie : présents aux étapes 0–7, propriétaires en
rôles, parallélismes nommés** — le trou principal de la v1 est
fermé. Trois faiblesses mesurables :

1. **Étape 1** : la sortie (`tools/list` des 3 binaires sans brut
   ni mutant libre, manifeste CI, G6) ne prouve pas le reste de
   P0-2 = A : helper CLI hors PATH non invocable par l'IA,
   `exec`/`run`/`script`/`mcp` à id libre absents, opt-in
   `YOURCUT_CRAFT_RAW_COMMANDS` supprimé. Ajouter ces tests
   négatifs sur binaires release, sinon la garantie reste
   prouvée sur la seule surface `tools/list`.
2. **Étapes 5 et 6** : la sortie d'étape 5 (« par vague, bout en
   bout MCP réel ») ne nomme pas le lot H ; celle d'étape 6
   (7 routes E0, E7 local, E6 ou distribution fermée) ne couvre
   ni E4/E5, ni I, ni J/K, ni F5/F7/F8. Une étape peut donc
   « passer » avec des lots non fermés et non déclarés tels.
   Ajouter par lot : fermé avec preuve, ou explicitement reporté.
3. **Disjonctions assumées mais à étiqueter** : étape 2 (G2b
   **ou** plan B), étape 3 (D6 ou clonage fermé), étape 6 (E6 ou
   distribution fermée). Chacune est légitime ; chacune doit
   produire un état nommé qui suit le produit (plan B actif,
   clonage fermé, distribution fermée), pas une case cochée.

**Plan B si G2b n'existe pas : placé et cohérent avec P0-3 = A**
(étape 2 : clé d'appareil au coffre OS, `sub` device étiqueté,
local uniquement, publish et approbation renforcée refusés
hors-ligne, bascule dès G2b prouvé sur serveur réel, `jti`
unique conservé, étape 7 impossible à fermer en plan B). Reste
à borner avant de le promettre : (a) périmètre exact des gestes
locaux autorisés en plan B (apply ? rendu ? export local ?
paquet de publication préparé ?) ; (b) enrôlement, expiration,
révocation et perte de la clé d'appareil, multi-appareils ;
(c) plans approuvés en mode device mais non appliqués au moment
de la bascule G2b (honorés ou re-approuvés ?) — la v2 ne règle
que les `jti` déjà consommés ; (d) H3 clonage sous identité
device alors que le consentement v3 est lié au compte Quantum
(decisions-v2 P0-4) et que l'étape 2 dit l'identité compte de
G3 non prouvée en plan B : autorisé ou fermé ? ; (e) critère de
sortie plan B à étendre : rejeu/expiration d'assertion device
testés, pas seulement refus et étiquetage visibles. Et P0-3 = B
supprime le plan B : la v2 le dit (§0), à répéter à Nlox au
moment du choix, pas à l'étape 7.

## 5. Corrections demandées avant de coder sur la v2 (par priorité)

1. R0/étape 1/étape 0 : exception ou report de G1/G4a/G2a,
   second push explicite en sortie d'étape 0 (§2.1).
2. P1-4 = A : F5/`share_link_create`/J live fermés par décision
   sous l'hypothèse de base ; tout non-A hors P0-2/P0-3 = replan
   du lot (§2.3).
3. Compteur : formule cœur avec normalisation et lectures K/H,
   solde du « +15 » tenu, redéfinition de ~72 validée ou
   abandonnée (§2.2).
4. Sorties d'étapes 1/5/6 complétées (tests négatifs P0-2,
   lot H, E4/E5/I/J/K/F) et états disjonctifs étiquetés (§4).
5. Plan B borné (gestes, clé, bascule des plans en attente,
   H3 sous identité device) et propriétaire d'implémentation
   de `qa_check` avant l'étape 5 (§3, §4).

## 6. Critic-loop : qu'est-ce qui échoue chez Nlox ?

Le risque d'ordonnancement de la QA v1 est fermé : plus de B1/F
dans un arbre non poussé, plus de G4 fermé avant G2a sans
hypothèse, plus de « A–G couvert » sans lot captions/voix/IA
média. Le risque restant est de **promesse** : annoncer F5/liens
partagés alors que P1-4 = A les ferme, annoncer ~72 outils cœur
avec une formule qui en oublie, ou découvrir à l'étape 7 que le
plan B ne donne ni publish, ni collaboration, ni MCP Quantum.
La v2 dit presque tout cela ; les corrections §5 le rendent
impossible à rater. Sur l'appareil réel, rien n'est prouvé par
cette QA ni par la v2 : binaires release, export réel par route,
média réel H/I et appareil de Nlox restent les preuves qui
ferment les étapes, pas les documents.

## 7. Non vérifié par cette QA (explicite)

Lecture croisée de trois documents seulement
(`qa-synthese-integration.md`, `synthese-integration-v2.md`,
`decisions-nlox-v2.md`). Non relus : intégrations A–G,
`synthese-integration.md` v1, `synthese-p0-p1.md`,
`p0-captions-voix.md`, `p1-ia-media.md`, `p1-audio.md`,
`plan-registre-outils.md` — les chiffres qui en viennent
(308 effets, 85 ids F, 26 + 26 tests purs H/I, oracles G2/G3,
deltas d'outils A–D) sont vérifiés en arithmétique interne
seulement, pas à la source. Aucun test relancé, aucun code,
binaire, serveur ou appareil exercé. Les compteurs git/outils
bougent en parallèle (les trois sources sont non suivies par git
au moment de cette QA) : re-vérifier au début de chaque lot (G0),
comme la v2 le prescrit.

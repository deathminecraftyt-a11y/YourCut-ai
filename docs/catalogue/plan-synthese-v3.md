# Plan de synthèse intégration v3 — corrections exactes, compteurs, propriétaires

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Ce document est le plan d'écriture de la v3, pas la synthèse v3.**
Aucune `synthese-integration-v3.md` écrite ici, aucun plan source
modifié, aucun code touché, aucun commit.

Sources de ce plan, et elles seules pour les corrections :

- `qa-synthese-v2.md` — verdict « conditionnel renforcé », 5
  corrections prioritaires (§5), réserves §2.1–2.5, trous §3,
  critères de sortie et plan B §4.
- `plan-corrections-bde.md` — corrections B/D/E (§0–§8), compteurs
  B +5 / D +2 / E +19, noms canoniques, arbitrage template,
  dépendances transverses.
- `plan-lots-hk.md` — présent, donc intégré : carte de dépendances,
  enveloppe d'outils H +2 / I ≤ +4 / J 0 / K ≤ +2, sorties H1–H3,
  I0–I4, J, K, migrations.
- `synthese-integration-v2.md` relue uniquement pour sa structure
  (étapes 0–7, §5 compteurs, §6 `pair_hash`, §7 lots H–K, §8
  migrations, §9 reste honnête) : la v3 la remplace section par
  section, elle ne la réécrit pas de zéro.

Méthode : skill `evidence-based-completion`. Chaque correction
ci-dessous nomme son propriétaire et la preuve qui la ferme dans la
v3. Une correction « traitée » sans texte vérifiable dans la v3
(section citée, compteur recompté, nom gelé ou candidat étiqueté)
n'est pas fermée. Lecture documentaire uniquement : aucun test,
binaire, serveur, média ou appareil exercé par ce plan.

## 0. Règles d'écriture de la v3 (avant tout contenu)

| Règle | Propriétaire | Preuve de fermeture |
|---|---|---|
| Un seul auteur-coordinateur écrit `synthese-integration-v3.md` ; les vagues B/D/E/H/I/J/K corrigent leurs propres plans en parallèle, un agent à la fois par fichier partagé (BDE §8.4) | Coordinateur | Journal d'écriture : un seul fichier v3, aucun écrasement croisé |
| Hypothèse de base écrite en §0 v3 : recommandations A de `decisions-nlox-v2.md`, **non encore tranchées par Nlox** ; tout compteur ou périmètre qui en dépend est conditionnel et le dit (BDE en-tête) | Coordinateur ; décisions : Nlox | §0 v3 liste chaque décision supposée (P0-2, P0-3, P0-4, P0-6, P0-7, P0-9, P1-4, P1-9, P1-10, P1-11 au minimum) |
| Tout choix non-A hors P0-2/P0-3 = **replan du lot touché avant codage**, écrit en §0 (QA §2.3) : P0-5 (Mbps), P1-9, P1-10, P1-11 nommés explicitement | Coordinateur | Phrase présente en §0 v3, reprise dans chaque lot concerné |
| Aucun nom d'outil nouveau enregistré avant la sortie d'étape 0 ; noms « candidat » étiquetés comme propositions à geler au registre P0-7, jamais comme existants (HK §0, BDE §0) | Registre P0-7 + chaque vague | Contrôle anti-doublon du registre vert sur les noms gelés (BDE §7) |
| Chaque atterrissage de lot recompte le compteur réel sur `tools/list` du serveur ; aucun delta de plan ne fait foi (BDE §1.2, HK §2) | Vague propriétaire du lot | Compteur avant/après mesuré, archivé avec le rapport du lot |

## 1. Corrections QA §5 — les 5 prioritaires, texte exact attendu

### 1.1 R0 / étape 1 / étape 0 (QA §2.1) — propriétaire : coordinateur

La v3 doit écrire les trois phrases que la v2 ne contient pas :

1. R0 s'applique au **codage fonctionnel hors lots de l'étape 0** ;
   les écritures de l'étape 0 elle-même (registre P0-7, renommages
   P0-9, copies licence point 5) sont l'exception nommée.
2. G1/G4a/G2a restent en **conception** jusqu'à la sortie d'étape 0,
   ou l'exception « parallèle dès G0 » est nommée et bornée — pas
   les deux lectures à la fois.
3. Sortie d'étape 0 = **push final vérifié sur le remote incluant
   les points 2–5** (P0-7/P0-9/licences), donc second push explicite
   après le push P0-1.

Preuve : les trois phrases présentes aux étapes 0 et 1 v3 ; aucune
occurrence de « dès G0 » sans l'exception ou le report associé.

### 1.2 P1-4 = A ferme F5, `share_link_create`, J live (QA §2.3)

Propriétaires : coordinateur (texte v3) ; décision P1-4 : Nlox ;
application : F, J.

Sous l'hypothèse de base tout-en-A, la v3 remplace partout la
formule conditionnelle « F5 live seulement si P0-8 + G2b + P1-4 »
(v2, reprise telle quelle par HK §1/§5/§7) par : **F5 live, le lien
partagé (UI lot J compris) et `share_link_create` sont fermés par
décision**, rouverts seulement si Nlox choisit P1-4 = B
(fournisseur, hébergement, coût à trancher alors). Même correction
dans le plan HK quand son propriétaire le révisera ; la v3 ne
recopie pas la formule conditionnelle.

Preuve : recherche dans la v3 — zéro occurrence de la condition
« seulement si … P1-4 » comme porte ouverte ; état « fermé par
décision (P1-4 = A) » visible aux étapes 6, lot F, lot J et §9
reste honnête.

### 1.3 Compteur et définition de ~72 (QA §2.2) — voir §3 ci-dessous

Propriétaires : coordinateur (calcul) ; arbitrage de définition :
coordinateur/Nlox ; gel des enveloppes : registre P0-7.

### 1.4 Sorties d'étapes 1/5/6 et états disjonctifs (QA §4)

Propriétaires : coordinateur (critères) ; G (étape 1), vagues
A–D/H (étape 5), E/I/J/K/F (étape 6) pour les preuves.

- **Étape 1** : ajouter aux tests négatifs sur binaires release,
  au-delà de `tools/list` des 3 binaires : helper CLI hors PATH non
  invocable par l'IA ; `exec`/`run`/`script`/`mcp` à id libre
  absents ; opt-in `YOURCUT_CRAFT_RAW_COMMANDS` supprimé.
- **Étape 5** : la sortie nomme le lot H (H1, H2, H3 séparément) en
  plus des vagues A–D, bout en bout MCP réel par vague/lot.
- **Étape 6** : la sortie couvre E4/E5, I, J, K, F5/F7/F8 en plus
  des 7 routes E0, E7 local et E6.
- **Par lot, aux étapes 5 et 6** : fermé avec preuve, ou
  explicitement reporté — une étape ne « passe » pas avec des lots
  non fermés et non déclarés.
- **Disjonctions étiquetées en états qui suivent le produit** :
  étape 2 « plan B actif », étape 3 « clonage fermé » si D6 non
  validé, étape 6 « distribution fermée » si E6 non fermé. Pas de
  case cochée sans état nommé.

Preuve : tableau de sortie par étape v3, une ligne par lot, colonne
« fermé avec preuve / reporté / état disjonctif ».

### 1.5 Plan B borné et propriétaire de `qa_check` (QA §3, §4)

Propriétaires : G2b/identité (plan B) ; E (implémentation
`qa_check`) ; C et H (consommateurs loudness) ; coordinateur
(arbitrage d'ordre).

Plan B — la v3 borne les 5 points ouverts, avant de le promettre :

a. Périmètre exact des gestes locaux autorisés en plan B (apply ?
   rendu ? export local ? paquet de publication préparé ?) — liste
   fermée, pas d'implicite.
b. Enrôlement, expiration, révocation, perte de la clé d'appareil,
   multi-appareils.
c. Plans approuvés en mode device non appliqués à la bascule G2b :
   honorés ou re-approuvés — tranché, pas seulement les `jti`
   consommés.
d. H3 clonage sous identité device alors que le consentement v3
   est lié au compte Quantum et que l'identité compte de G3 n'est
   pas prouvée en plan B : autorisé ou fermé. **Défaut proposé par
   ce plan : fermé tant que non tranché** (HK §1 dit « H/I locaux
   restent possibles » en plan B ; la v3 ne recopie pas cette phrase
   pour H3 sans l'arbitrage).
e. Sortie plan B étendue : rejeu et expiration d'assertion device
   testés, pas seulement refus et étiquetage visibles.
   Et répéter à Nlox au moment du choix P0-3 : P0-3 = B supprime le
   plan B (v2 §0), pas à l'étape 7.

`qa_check` — le trou d'ordre : H2 et la vague C mesurent via
`qa_check(kind=loudness)` à l'étape 5, mais la famille `qa_check`
est propriété de E3 (BDE §5.1, étape 6). La v3 écrit donc :
**propriétaire d'implémentation = E**, livré en **tranche anticipée
étape 5** (`qa_check` seul, kind loudness au minimum) avant H2 et
la vague C ; `qa_file_check` et `qa_catalog_list` restent étape 6.
Compteur : +1 de la famille QA atterrit étape 5, +2 étape 6 (§3).
Le nom de l'outil de normalisation bornée (id 528) est **proposé**
au gel, pas seulement « à geler » : candidat à valider au registre,
propriétaire d'implémentation C, mesure par `qa_check` (E).

Preuve : §plan B v3 points a–e tranchés ou fermés par défaut ;
ligne `qa_check` avec propriétaire E et étape 5 dans la carte des
dépendances v3.

## 2. Réserves QA §2.4–2.5 et trous §3 restants

| # | Correction exacte dans la v3 | Propriétaire | Preuve |
|---|---|---|---|
| 2.4 | Étape 7 : dire si « apply/publish » est le **paquet préparé** (P1-10 = A : préparation d'abord, envoi par l'utilisateur) ou l'envoi direct ; si envoi direct, lui donner son critère propre (comptes réels, `output_sha256`, approbation renforcée signée) en sortie d'étape 6 ou 7 | Coordinateur ; E4 ; décision P1-10 : Nlox | Un seul sens du mot publish aux étapes 6 et 7 v3 |
| 2.5 | Sortie d'étape 0 : « **16 provisoires, dont 6 à re-prouver** » (ids 135–139 et 585), rétrogradés si `test_agent_loop` non vert à l'étape 2 (3 échecs `approval_unverified` actuels) | Coordinateur ; G/approbation | Chiffre 16 toujours qualifié « provisoires » dans la v3 |
| 2.5 | « 16 cas oracle G2 » et « 27 cas G3 » : citer le document G source ou les étiqueter « rapportés, non re-vérifiés » | G | Source citée à côté de chaque oracle |
| §3 | Migration des projets existants vers le registre `asset_id` (étape 4) : chemins actuels → assets confinés, bundle ancien relu ou refus typé ; à ajouter aux migrations M1–M5 | Socle assets (étape 4) | Ligne migration + rollback dans le tableau §8 v3 |
| §3 | Étape 3 : valideur juridique de D6 **nommé** (programme P0-6) ; sortie disjonctive écrite comme état « clonage fermé », pas comme fermeture | Coordinateur nomme ; P0-6/D6 valide | Nom ou rôle du valideur en étape 3 v3 |
| §3 | P1-5 (listing réel d'artefacts à chaque release) rattaché à un critère de sortie (E6, étape 6) | E6/licence | Critère P1-5 dans la sortie d'étape 6 |
| §3 | `pair_hash` : B2 LUT rangé côté **obligatoire** (effet visuel, une mesure de scope ne montre pas un décalage couleur) ; transitions/texte/vitesse de A listés dans le tableau §6 v3 | B, A ; coordinateur | Tableau `pair_hash` v3 corrigé, plus de `scope_read` B1/B2 en optionnel sans distinction |
| §3 | P1-3 (langue par défaut, preuve `fr_BE`) : lot et critère affectés — candidat proposé : interface/connexion, avec H1 pour la langue captions | Coordinateur affecte | Lot + critère `fr_BE` dans la v3 |
| §3 | P0-8 : critère de sortie propre à l'étape 2 (pré-enregistrement, PKCE, tokens au coffre, révocation prouvée), dont F5/J/G2b dépendent | G/connexion | Critère P0-8 en sortie d'étape 2 |
| §3 | P1-6 (PWA sur appareils réels) : critère propre, pas seulement F7/F8 générique | F7/F8, interface | Critère appareils réels nommé |

Fermés par la v2 et à **conserver tels quels** dans la v3 (QA §1,
§3) : ordre G4 après G2a sous hypothèse P0-2 = A avec branche B ;
E4 avant E5, E7 local fin d'étape 6 bloquant l'étape 7 ;
`asset_import` réputé non branché (fail-closed) avec socle assets
étape 4 avant B2/C2/C3/H/I ; 311 = 184 + 127 relancés par
`synthese-p0-p1.md`, aucun test relancé par v1/v2 ; ordre étape 0
P0-1 → P0-7 → P0-9 → G0/G6 et ses 4 arbitrages ; lots H/I/J/K ;
route loudness placée ; P1-8 et D6 placés ; actions licence sans
décision à l'étape 0 point 5 ; reste honnête par vague (partition F
7/12/12/7/9/16/7/15 = 85) ; migrations M1–M5 avec l'honnêteté M1 ;
`pair_hash` en principe.

## 3. Compteurs — le calcul que la v3 doit porter

### 3.1 Deltas par vague/lot (sources BDE et HK, recomptés ici)

| Ajout | Delta | Cumul depuis 38 | Source / propriétaire |
|---|---:|---:|---|
| Base actuelle gelée | — | 38 | Registre, à re-mesurer sur `tools/list` |
| A (`text_update`, `clip_speed_set`) | +2 | 40 | Vague A |
| B (3 read `scope_probe`, `lut_list`, `lut_probe` ; 2 write/plan `lut_apply`, `color_match_apply` ; `color_update` existant étendu en B0, hors delta) | **+5** | 45 | BDE §1.1, §2 — vague B |
| C (ducking, restauration, meters renommé §4) | +3 | 48 | Vague C |
| D (`template_list`, `template_apply` unifiés §4) | **+2** | 50 | BDE §1.2, §3 — vague D |
| E export/rendu/jobs (9 noms BDE §5.1) | +9 | 59 | Vague E, lots E0–E2 |
| E publication (7 noms BDE §5.1, périmètre P1-10 §5) | +7 | 66 | Vague E, lot E4 |
| E QA (`qa_check` étape 5 anticipée §1.5, `qa_file_check`, `qa_catalog_list` étape 6) | +3 | **69** | Vague E, lot E3 |
| Normalisation bornée (528), si outil nouveau | +1 | 70 | Candidat à geler, propriétaire C |
| H (`captions_generate`, candidat `voice_synthesize` ; SRT/VTT par `export_interchange` existant étendu, +0) | **+2** | **72** | HK §2 — lot H |
| I (un par fonction, ou candidat fusionné `media_ai_plan_create` + apply : nombre exact tranché au gel) | **≤ +4** | ≤ 76 | HK §2 — lot I |
| J collaboration `ui_only` (P1-9 = A) | **0** | ≤ 76 | HK §2, §5 — lot J |
| K lectures (`marketplace_item_list`, `plugin_list`, si gelées étape 0) | **≤ +2** | **≤ 78** | HK §2 — lot K |
| F `share_link_create` sous P1-4 = A et P1-9 = A | **+0, fermé par décision** (§1.2) | ≤ 78 | F/J ; décision Nlox |

Vérifications d'arithmétique à porter dans la v3 : 38 + 2 + 5 + 3
+ 2 = 50 avant E ; 50 + 19 (E) = 69 ; 69 + 1 + 2 = 72 ; 72 + 4 + 2
= 78 maximum local H/I/K inclus. Le calcul BDE §1.3 (50 + 19 + 1
`share_link_create` = 70) est **supersédé** sous l'hypothèse de
base : le +1 F tombe à 0 par P1-4 = A, et normalisation +1 et H +2
entrent dans le calcul — la v3 dit cette supersession, elle ne
juxtapose pas les deux totaux.

### 3.2 La définition de ~72 : arbitrage explicite, pas coïncidence

Deux définitions coexistent et la v3 doit en choisir une, validée
par le coordinateur/Nlox, puis aligner registre et decisions-v2 :

- **Définition decisions-v2** : 38 + export 9 + publication 7 +
  collaboration 13 + QA 3 = 70, ~72 avec marge ; collaboration
  **dans** les ~72 (P1-9 : « 13 des ~72 outils V2 »), A–D et H/I/K
  hors de ce compte.
- **Définition proposée par ce plan (à valider)** : cœur V2 ≤ 72 =
  38 + A–D 12 + E 19 + normalisation 1 + H 2 = **72 exactement** ;
  collaboration fermée `ui_only` (0), F fermé (0), I ≤ 4 et K ≤ 2
  hors cœur en maturité/opt-in lecture. Total local maturité
  ≤ 78, plafond dur 120 inchangé.

Si l'arbitrage refuse la redéfinition, la v3 garde la définition
decisions-v2 et écrit le total réel ≤ 78 comme dépassement assumé
de la cible ~72, révisée explicitement — jamais dépassée en
silence (BDE §1.3). Dans les deux cas, la formule v2 « 38 + A–D 12
+ export/QA 12 + publication 7 + F ≤ 3 ≈ 69–72 » est abandonnée :
elle omet normalisation, H et K (QA §2.2).

Scénarios à chiffrer dans la v3, chacun avec son propriétaire de
décision :

- **Retrait de `lut_compare`/`lut_probe`** (arbitrage coordinateur,
  BDE §1.1) : B = +4, A–D cumul 49, cœur proposé 71, total ≤ 77 ;
  en échange l'id 456 devient non couvert, l'arithmétique de
  couverture B (29 couverts + 467 optionnel + 14 hors vague = 44
  ids) est réécrite et 456 classé hors vague explicitement. Pas
  d'état où le compteur dit 4 et le plan en code 5.
- **P1-9 = B** (groupe opt-in collaboration, décision Nlox) : +13
  hors cœur, total local ≤ 91 — à condition de trancher si les
  `share_link_*` sont **dans** les 13 (HK §5 : les 13 sont
  `collab_*`/`comment_*`/`share_link_*`) ; si `share_link_create`
  s'ajoute aux 13, total ≤ 92 à 94 selon `list`/`revoke`. La v3
  tranche l'inclusion, sinon BDE (83) et v2 (84–86) continuent de
  diverger d'1 à 3 outils.
- **P1-11 = B** (installation marketplace/plugins côté IA) : groupe
  opt-in hors cœur, nombre d'outils à geler alors, seulement après
  signature + sandbox + licences (HK §5). Aucun chiffre promis
  avant ce gel.

### 3.3 Noms fantômes et enveloppes maturité ~103

La v3 affecte chaque nom du registre à exactement une vague
propriétaire et une enveloppe, somme des deltas = somme des
enveloppes, recomptée (BDE §5.2) :

- `system_encoder_list` : compté au budget système, fonctionnellement
  E2 ; surface codée par E = 20 noms si E le possède, 19 sinon —
  le compteur de la vague propriétaire le porte, total global
  inchangé mais **+1 dans le total local** s'il est enregistré
  (≤ 79 avec §3.1).
- `integration_account_list` (E4.2) : enveloppe intégrations,
  propriétaire à nommer au gel (E4 ou F) ; +1 au total s'il est
  enregistré (≤ 80 avec le précédent).
- `interchange_import` : rangé export par le registre, touche
  projet/bibliothèque ; affectation E2 confirmée ou déplacée au
  gel, pas en silence.
- `template_create`/`template_delete` : hors +2 de D ; affectés au
  gel (recommandé BDE §3.3 : D différé après les 6 rendus prouvés)
  ou déclarés hors V2 ; +2 au total le jour où ils s'enregistrent.
- Enveloppe « +15 » (audio/captions/voix/immersif/automatisation/
  système/sécurité) : C 3 + H 2 + I ≤ 4 = ≤ 9 (HK §2), + normalisation
  1 + `system_encoder_list` 1 = ≤ 11, solde ≥ 4 tenu par écrit dans
  la v3, pas seulement « marge ».
- Enveloppe « +10 » (média/métadonnées/templates/plugins/
  marketplace/intégrations — libellés HK et BDE à harmoniser) :
  tension à résoudre au gel, chiffres BDE/HK additionnés ici :
  B 5 + D 2 + `template_create`/`delete` 2 + K ≤ 2 +
  `integration_account_list` 1 = **12 > 10**. Au moins 2 outils
  sont donc hors enveloppe, différés ou hors V2 ; la v3 écrit
  lesquels, au lieu du « plausible, non prouvé » de BDE §1.3.
- Cible maturité : une seule valeur partout, ~103
  (= 38 + 9 + 7 + 13 + 3 + 8 + 10 + 15) ou ~102, écart registre
  §4/§9.2 corrigé à l'étape 0 (v2 §5) ; ventilation par vague au
  gel P0-7 (BDE §1.3).

### 3.4 Compteurs d'état à porter sans sur-vente

- **E part de 0 prouvée IA si P0-9 = A** (BDE §4) : 193 ids =
  0 prouvées IA + 149 codées non prouvées + 27 à créer + 12 moteur
  séparé + 5 matériel/cloud/licence ; par domaine 771–830 :
  0/44/9/6/1 ; 831–890 : 0/46/8/4/2 ; 891–930 : 0/29/7/2/2 ;
  1226–1258 : 0/30/3/0/0. H.264/HEVC/AV1 (771–773) « prouvés
  **moteur**, pas IA », 819 rétrogradé. Tant que Nlox n'a pas
  tranché P0-9, la v3 porte les deux lectures (« 4 avant P0-9, 0
  si P0-9 = A ») ; re-promotion seulement sur preuve IA bout en
  bout (E0/E7). Propriétaire : vague E ; décision P0-9 : Nlox.
- Compteur matrice global 23 → 16 provisoires (§2, QA 2.5).
- 311 tests = 184 + 127, relancés par `synthese-p0-p1.md` seulement.
- 26 + 26 tests purs H/I, 308 effets, 3 283 paramètres, 85 ids F :
  rapportés des plans, vérifiés en arithmétique interne seulement,
  étiquetés comme tels (QA §7, BDE §9, HK §10).

## 4. Corrections B/D/E à intégrer dans la v3 (BDE §0–§8)

Ordre d'application BDE §8 conservé : gel P0-7 d'abord, décisions
Nlox en parallèle, règle flottants et ordre couleur avant codage,
chaque vague corrige son plan, fermeture par preuves.

| Correction | Texte exact attendu dans la v3 | Propriétaire |
|---|---|---|
| Gel cité partout (BDE §0) | Même ligne en tête de `integration-b/d/e.md` : noms et compteurs **proposés**, gelés au registre avant le premier lot codé ; tout nom non gelé ne s'enregistre pas. La v3 cite cette ligne comme prérequis d'étape 0 | Coordinateur (texte) + B/D/E (citation) |
| B4.1 compteur (BDE §1.1) | « 5 nouveaux outils (3 read, 2 write/plan) », delta B = +5 porté dans le plan B et la v3 (§3.1) ; alternative retrait §3.2 | Vague B ; maintien : coordinateur |
| D delta (BDE §1.2) | Delta D = +2 écrit dans le plan D, recomptage `tools/list` à l'atterrissage étape 5 | Vague D |
| Noms canoniques (BDE §2) | `scope_read` → `yourcut.scope_probe(kind=…)` ; `lut_compare` → `yourcut.lut_probe(asset_ids=[…])` ; `color_match_shots` → `yourcut.color_match_apply` ; `template_catalog` → `yourcut.template_list` ; `template_render` → `yourcut.template_apply` (arbitrage de schéma, ci-dessous) ; `job_status`/`job_cancel` toujours préfixés `yourcut.` dans tous les docs. Conformes intouchés : `lut_list`, `lut_apply`, `color_update`, `effect_catalog`, `effect_add`, `effect_update`, `render_create` | Registre (gel) + B/D/E (plans) ; synthèse : coordinateur |
| Fantômes de lecture (BDE §2) | `effect.set_params`/`reorder`/`set_enabled` = kinds d'opération internes, pas des outils MCP (D §2.2/2.3) ; `audio_meters_read` (C) traité au même gel que `scope_read`, même défaut `_read` | D ; C + registre |
| `audio_ducking` (v2 §5) | Nom candidat avec verbe final proposé au gel (type `audio_duck_apply`), pas seulement listé « à geler » | C + registre |
| Template unifié (BDE §3) | Un seul `yourcut.template_apply` : `kind` dérivé renvoyé par `template_list` (intro/outro/workflow/broadcast/genre, source 6 Quantum + 8 moteur, props bornées), contrat P0 de D tel quel (`template_id`, props/format/fps/durée/reduced_motion/input_asset_id bornés, jamais chemin/URL/police/couleur libres), `genre_profile_*` = templates `kind=genre` ; sortie asset hôte insérable comme clip, pas d'insertion timeline implicite ; dépendance jobs écrite (§6.2 BDE) ; refus preset/template hostile à l'import (ids inconnus, params hors bornes, taille : refus typés, lot annulé en entier) | Registre + D ; schéma validé coordinateur (Nlox si périmètre change) |
| Surface E nommée (BDE §5.1) | Les 19 noms affectés aux lots : E0/E2 `export_preview` ; E1 `render_estimate_size`, `render_estimate_time` (ETA = champ `eta_ms` de `job_status`), `job_priority_set`, `render_batch_create` ; E2 `preset_list/create/delete` (presets immuables : modifier = créer une version, pas d'`update`), `interchange_import` à confirmer ; E4 les 7 `publish_*`/`thumbnail_generate` ; E3 `qa_check` (anticipé §1.5), `qa_file_check`, `qa_catalog_list`. Hors delta : `render_create` sort de `_NOT_WIRED` en E7, `yourcut.job_status/cancel`, `qa_report` resserré au rapport stocké | Vague E ; gel registre ; affectations §3.3 coordinateur |
| Flottants/hash (BDE §6.1) | Règle commune préalable à B0 et D étape 4 : quantification par type logique (milli-entiers par défaut, exceptions listées au gel), encodage canonique dans le hash de plan (même valeur = même hash en A, B, D), migration explicite des plans approuvés (`intensity`/`gain_db` historiques), refus typés NaN/infini/hors bornes/perte de précision ; preuve croisée B `color_update` vs D `effect_add/update` même encodage hashé | Coordinateur (règle) + B, D, A keyframes aligné |
| Template sur jobs (BDE §6.2) | `template_apply` crée un job du socle persistant E1/C0 étape 4 (idempotence, annulation, reprise ou échec propre, `pair_hash`), asset succès seulement après `validate_render_result`, jamais de partiel publié ; alternative synchrone bornée seulement si mesurée (6 templates × formats, timeout typé). Coût `scope_probe` mesuré sur séquence lourde | D ; dépendance E/C ; mesure B |
| Ordre couleur/effets/export (BDE §6.3) | Ordre canonique écrit dans B, D, E et la v3 : **source → pile d'effets D (comp hôte par clip) → couleur B (Lumetri timeline) → mesure `scope_probe` → export E** ; `scope_probe` mesure après D+B ; E0 prouve au moins une route sur montage réel avec effets D + couleur B ; preuve frame exportée E vs aperçu/mesure B, écart borné écrit | Coordinateur (ordre) + B, D, E |
| Double route couleur, ordres de lots (BDE §6.4) | Kind `color` de `effect_add` déprécié vers `color_update` (recommandé) ou sémantique distincte bornée, tranché au gel ; B1 peut partir tôt après gel des noms, B0 avant toute écriture B2/B3 ; preuve E0 locale ≠ branchement `render_create` (E7), store E1 re-prouvé sur les mêmes routes | B + D, arbitrage registre ; ordres coordinateur |
| Approbation renforcée (BDE §6.5) | Critère commun avant classement `scopes.py` : **envoi externe, visibilité publique ou destruction = renforcée** (`publish_create` public/programmé, `publish_cancel`) ; production de fichier interne = write/plan + job journalisé (`template_apply`, `render_create` — si `render_create` reste renforcée, exception héritée écrite, pas règle). Chemin interne du LUT résolu depuis `asset_id` jamais ressorti dans `lut_list` ni les erreurs moteur, refus testé B2.5 | Registre/coordinateur ; P1-10 Nlox ; application B, D, E |
| `ai_tool` fantômes (BDE §7) | Chaque lot renomme les `ai_tool` de ses ids vers le nom canonique gelé **avant** tout changement de statut ; `ai_tool` = nom nu seul, discriminants en champs séparés, alias jamais exposés au MCP. Table B : 453 `lut_import` → `asset_import` + `lut_list` ; 468–471 → `scope_probe` ; 467 → `scope_probe` si gamut en B1 sinon hors vague sans outil promis ; 474 → `color_update` ; 457–459 → `color_match_apply` ; 452/455 → `lut_apply`. D : seuls `template_list/apply` en matrice. E : chaque nom entre en matrice au lot qui le prouve | B (449–475), D, E ; contrôle registre ; matrice coordinateur |

Preuve de fermeture commune B/D/E : contrôle anti-doublon vert sur
la matrice entière (zéro `ai_tool` sans outil gelé ou existant,
zéro outil gelé sans id ou hors-vague explicite), compteurs
recomptés sur `tools/list` réel à chaque atterrissage, et les trois
preuves « appareil réel » en premier : export E0 sur montage réel
D+B, coût `scope_probe` mesuré, compteurs sans dérive (BDE §8.5).

## 5. Lots H–K à intégrer dans la v3 (HK), avec leurs corrections

La v3 reprend la carte de dépendances HK §1 et les sorties par lot,
en appliquant les corrections §1.2, §1.5 et §3 de ce plan là où HK
recopie la v2. Règle inchangée : `yourcut.*` dans le MCP Quantum
unique = toute dernière étape (étape 7), jamais un second MCP ;
H–K se prouvent en local avant.

| Lot | Contenu repris de HK | Correction à appliquer dans la v3 | Propriétaire |
|---|---|---|---|
| H1 transcription + captions, étape 5 après étape 4 | Adaptateur faster-whisper par `asset_id` + `asset_sha256`, modèles fermés, `word_timestamps` obligatoire, document `yourcut.words/1` validé (source provisoire refusée, clés `path/url/token/secret` refusées), `captions_generate` (alignement ≥ 0,55, chunk 2–3 mots), zone sûre Shorts (71,5 %, 3,2 %, encre ≤ 68 % au pic 1,06, zéro warning), ASS échappé, burn-in FFmpeg confiné G1, SRT/VTT assainis ; sortie sur média réel FR, frames extraites, refus typés, idempotence après redémarrage | Compteur H +2 dans le cœur proposé (§3.2) ; langue P1-3/`fr_BE` rattachée (§2) ; migration lane SoundCraft `{enabled, language}` → `TranscriptionSettings` typé, ancienne coquille relue ou refus typé | Captions/voix |
| H2 Kokoro, étape 5 sans attendre G3 | Voix prédéfinies fermées, tout champ de clonage refusé `cloning_forbidden`, `ai_disclosure: true`, QA −16 LUFS ±1 / TP ≤ −1 dBTP fail-closed, mix −14 LUFS ±1 ; sortie écoute humaine datée + mesures jointes | Mesure via `qa_check(kind=loudness)` propriété E anticipée étape 5 (§1.5), normalisation écriture bornée séparée propriétaire C ; les 26 tests purs = indice, pas preuve | Captions/voix ; mesure E/C |
| H3 Pocket clonage, étape 5 après étape 3 + D6 | Entrée double sans raccourci : consentement v3 seul, ré-attestation M1, gate captions alignée v3 avec empreinte audio unique, 27 cas G3, v1/v2 refusés partout ; D6 bloque l'usage réel, pas le code ; vérification cryptographique `engines/voice/consent.py`, portée exacte, zéro repli silencieux ; refus prouvés un par un | Valideur D6 nommé (§2) ; état « clonage fermé » si D6 non validé ; plan B identité device tranché, défaut fermé (§1.5d) | Captions/voix ; D6 programme P0-6 |
| I0 licences, étape 6, préparation lecture dès étape 0 | Un moteur par fonction d'abord, fiche licence datée sur source officielle, code et poids = deux licences séparées, NLLB et B-roll CC-BY-NC écartés par défaut (vidéos monétisées), restrictions affichées avant téléchargement, LibreTranslate AGPL processus séparé seulement ; sortie par moteur, pas globale | Aucun téléchargement avant I0 du moteur ; exception NC = décision Nlox consignée | IA média ; P0-6 |
| I1–I4, étape 6 | I1 traduction mêmes ids/timecodes, avertissement > 25 car./s ; I2 `licence_record` avant insertion, attributions CC-BY à l'export ; I3 modes fermés `remove`/`replace`/`generate` avec `seed` obligatoire ; I4 facteurs ×1,5/×2/×4, plafond 7680 px ; processus séparés, approbation sur `job_hash` exact, `pair_hash` visuel, sortie `asset_id` + provenance, undo exact | Nombre d'outils exact tranché au gel (≤ +4 ou candidat fusionné, §3.1) ; hors cœur proposé ; sans I0, la fonction reste un contrat | IA média |
| J collaboration `ui_only`, étape 6 | Interface construite (présence, commentaires, rôles, verrous, revues), aucun `collab_*`/`comment_*`/`share_link_*` enregistré, compteur +0 ; sortie 2 appareils réels, révocation sans oracle, projets locaux intacts, captures clair/sombre multi-écrans | **Live fermé par décision sous P1-4 = A** (§1.2), état visible dans l'UI, pas « conditionnel » ; P1-9 = B = groupe opt-in +13 hors cœur après identité + approbation signée + cloud (§3.2) | Interface/connexion ; décisions Nlox |
| K marketplace `ui_only`, étape 6 | Lectures ≤ +2 si gelées, installation humaine UI uniquement, aucun `*_install` côté IA avant signature + sandbox + licences ; sortie plugin/template réel installé puis utilisé, refus d'artefact non signé/altéré, désinstallation prouvée par listing | Lectures hors cœur proposé, dans l'enveloppe +10 à ventiler (§3.3) ; P1-11 = B seulement après modèle de confiance | Interface/licences |

Migrations H–K reprises dans le tableau §8 v3 (HK §6) : M1
ré-attestation v2→v3 sans retour v2 silencieux ; H1 lane
transcription ; I0 `licence_verified` False→True par moteur,
retour à False re-bloque sans casser les assets produits ; J
révocation totale = retour local ; K désinstallation propre, aucun
fichier partiel. M2 (store jobs étape 4) et M5 (renommages registre
étape 0) restent des prérequis, non refaits dans H–K. S'y ajoute la
migration `asset_id` des projets existants (§2).

Gabarit de sortie commun H–K (HK §8) repris pour tous les lots de
la v3 : surface réelle que Nlox verra, bout en bout local
plan → approbation hash exact (`pair_hash` si visuel) → apply/job →
relecture → undo exact, idempotence rejouée, refus typés démontrés
un par un, compteur recompté comparé à l'enveloppe, licences/
provenance affichées avec captures, non-vérifié explicite.

## 6. Structure de la v3 et ordre d'écriture

La v3 garde le squelette v2, chaque section reçoit les corrections
ci-dessus ; aucune section nouvelle sans propriétaire.

1. **§0 Hypothèses** — tout-en-A conditionnel, règle non-A = replan
   (§0, §1.2), P0-3 = B supprime le plan B.
2. **§1 Carte de correction** — les 8 incohérences QA avec leur état
   v3, plus les 5 corrections QA §5 et leur section de fermeture.
3. **§2 Preuves** — 311 = 184 + 127, 16 provisoires dont 6 à
   re-prouver, oracles G2/G3 sourcés ou étiquetés.
4. **§3 Étapes 0–7** — R0 corrigée et second push (§1.1), sorties
   par lot fermé/reporté/état disjonctif (§1.4), tests négatifs
   étape 1, P0-8 étape 2, plan B borné a–e (§1.5), D6 nommé
   étape 3, socle assets + migration `asset_id` étape 4,
   `qa_check` anticipé et H nommé étape 5, E4/E5/I/J/K/F couverts
   étape 6, publish désambiguïsé étapes 6–7 (§2).
5. **§4 Dépendances** — ordre source → D → B → `scope_probe` → E,
   double route couleur tranchée, B0/B1 et E0/E1 alignés, carte
   H–K corrigée (§5).
6. **§5 Compteurs** — tableau §3.1, arbitrage ~72 §3.2, fantômes et
   enveloppes §3.3, compteurs d'état §3.4. Aucun total sans sa
   formule ; aucun scénario sans son delta.
7. **§6 `pair_hash`** — B2 LUT obligatoire, A transitions/texte/
   vitesse listés, jamais optionnel pour publish.
8. **§7 Lots propriétaires** — A–G corrigés BDE (§4), H–K (§5),
   P1-3 et P1-6 affectés (§2).
9. **§8 Migrations** — M1–M5 + `asset_id` + H–K, rollback ou
   fail-closed dit tel quel.
10. **§9 Reste honnête** — par vague et par lot, états fermés par
    décision (F5, J live, clonage si D6, distribution si E6)
    visibles, partition F = 85 conservée.
11. **§10 Critic-loop** — risque de promesse (QA §6) : F5/liens
    annoncés alors que fermés, ~72 avec formule incomplète, plan B
    découvert à l'étape 7 ; parades HK §9 (H3 ouvert trop tôt,
    licence NC, compteur silencieux, J/K présentés fonctionnels,
    preuve en tests purs, G2b absent tard).
12. **§11 Non vérifié** — explicite, §7 ci-dessous.

Ordre d'écriture recommandé : arbitrages et compteurs (§0, §5 v3)
d'abord, car étapes et lots en dépendent ; puis étapes 0–7 ; puis
lots ; carte de correction et reste honnête en dernier, relus
contre les sections écrites. Relecture adversariale finale contre
QA §5, BDE §8 et HK §7–§8, correction par correction.

## 7. Preuves de fermeture du plan et non-vérifié

La v3 est fermée comme document quand, preuves à l'appui :

- chaque correction des §1, §2, §4, §5 de ce plan pointe vers une
  section v3 qui la contient (table de traçabilité §1 v3) ;
- l'arithmétique §3 est recomptée dans la v3 : 50, 69, 72, ≤ 78,
  scénarios 71 / ≤ 91, enveloppes +15 solde tenu et +10 tension
  12 > 10 résolue par écrit ;
- les noms §4 sont les seuls noms d'outils nouveaux cités, candidats
  étiquetés, formes préfixées partout, aucun `scope_read`,
  `lut_compare`, `color_match_shots`, `template_catalog`,
  `template_render` subsistant hors tables de renommage et liste
  d'interdits ;
- les états fermés par décision et disjonctifs sont nommés partout
  où le lot est promis ;
- le non-vérifié est listé dans la v3 elle-même.

Non vérifié par ce plan (explicite) : lecture croisée de
`qa-synthese-v2.md`, `plan-corrections-bde.md`, `plan-lots-hk.md` et
de la structure/compteurs de `synthese-integration-v2.md` seulement.
Intégrations A–G, `decisions-nlox-v2.md`, `plan-registre-outils.md`,
contrats H/I non relus ici : leurs chiffres (38 outils, deltas A/C,
oracles, 26 + 26 tests, 308 effets, 3 283 paramètres) sont rapportés
via les trois sources et vérifiés en arithmétique interne
seulement. Aucun code, test, binaire, serveur, média, licence ou
appareil exercé ; aucune décision P0/P1 prise ; aucun nom gelé ;
les compteurs bougent en parallèle, à re-vérifier au début de
chaque lot (G0). Les arbitrages proposés (§3.2 définition ~72,
§1.5d H3 en plan B fermé par défaut, §2 affectation P1-3) sont des
propositions pour le coordinateur/Nlox, pas des décisions.

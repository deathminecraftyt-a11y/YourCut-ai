# Plan de corrections B / D / E — suite à `qa-integration-bde.md`

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun plan modifié, aucun code touché, aucun commit.** Ce document
est le plan d'application des corrections demandées par la QA critique
(`qa-integration-bde.md`, 7 incohérences bloquantes avant codage) :
chaque correction nomme son **propriétaire** (la vague, le registre
P0-7, le coordinateur ou Nlox pour les décisions P0/P1), le texte à
changer, et la preuve qui fermera la correction. Les propriétaires
appliquent ensuite dans leurs fichiers respectifs, un agent à la fois
par fichier partagé.

Sources croisées pour ce plan : `qa-integration-bde.md`,
`integration-b.md`, `integration-d.md`, `integration-e.md`,
`plan-registre-outils.md` (§2–5), `decisions-nlox-v2.md` (P0-7, P0-9,
P1-9, P1-10 — recommandations A, **non encore tranchées par Nlox** :
tout compteur ci-dessous qui en dépend est conditionnel et le dit),
`synthese-integration.md` (§2, §4), `MATRICE-1320.md` (ids 449–475).

## 0. Règle commune préalable — gel P0-7 cité dans chaque plan

**Propriétaire : coordinateur (texte) + chaque vague B/D/E (citation).**

Aucun des trois plans ne cite explicitement le gel P0-7 (aucun nouvel
enregistrement d'outil avant mise en place du registre canonique et du
contrôle anti-doublon matrice). Correction : ajouter en tête de
`integration-b.md`, `integration-d.md`, `integration-e.md` la même
ligne — noms et compteurs de la vague sont **proposés**, gelés au
registre avant le premier lot codé ; tout nom non gelé ne s'enregistre
pas. Sans cette ligne, le premier lot codé viole le gel en silence.
Preuve de fermeture : les trois plans citent P0-7 et le gel ; le
contrôle anti-doublon du registre passe sur leurs noms gelés (§2, §7).

## 1. Compteurs B et D — chaque plan porte son delta

### 1.1 B4.1 : 5 nouveaux outils, pas 4

**Propriétaire : vague B** (arbitrage de maintien : coordinateur).

`integration-b.md` §2/§3 définissent 5 nouveaux outils — 3 read
(`scope_read`, `lut_list`, `lut_compare`), 2 write/plan (`lut_apply`,
`color_match_shots`) — plus `color_update` existant étendu en B0, soit
6 outils documentés en B4.4 ; mais B4.1 dit « classer les 4 nouveaux
outils (2 read, 2 write) ». Correction recommandée : **corriger B4.1
en « 5 nouveaux outils (3 read, 2 write/plan) »** et porter le delta
dans le plan : **B = +5** (base recomptée à l'atterrissage, pas
recopiée : en séquence synthèse, 38 + 2 A = 40 avant B si B suit A,
mais l'ordre réel décide du chiffre affiché). L'alternative —
retirer `lut_compare` — rend l'id 456 non couvert et casse
l'arithmétique de couverture 44 ids du §1 de la QA (29 couverts +
467 optionnel + 14 hors vague) : si le coordinateur la choisit, B
doit réécrire cette arithmétique et classer 456 hors vague
explicitement. Pas d'état intermédiaire où le compteur dit 4 et le
plan en code 5.

### 1.2 D : delta +2 écrit dans le plan

**Propriétaire : vague D.**

`integration-d.md` §3.5 dit seulement « compteur d'outils mis à jour » ;
le **+2** (2 outils templates, §3 ci-dessous) ne vient que de la
synthèse. Correction : écrire dans D le delta et sa règle de
recomptage — compteur avant/après mesuré sur `tools/list` du serveur
réel à l'atterrissage de l'étape 5, jamais recopié d'un autre plan
(en séquence synthèse A+B+C+D : 38 + 2 + 5 + 3 + 2 = **50** avant E).
Même règle pour B (§1.1) et E (§5) : la dérive de compteur à chaque
atterrissage est un des trois échecs « appareil réel » de la QA §5.

### 1.3 Séquence globale et plafond

**Propriétaire : coordinateur** (synthèse §4), décisions P1-9 : Nlox.

Écrire le calcul complet dans la synthèse, aucun plan B/D/E ne le
faisant : 50 (A–D, ci-dessus) + 19 de budget E (§5) + 1
(`share_link_create`, F) = **70**, compatible avec la cible V2 ~72
**uniquement si** la collaboration reste `ui_only` (P1-9 option A
recommandée). Si P1-9 bascule en groupe opt-in (+13), on passe à ~83 :
sous le plafond dur 120, mais la cible ~72 doit être révisée
explicitement, pas dépassée en silence. Ventiler aussi les enveloppes
budget maturité ~103 (= 38 + 9 + 7 + 13 + 3 + 8 + 10 + 15) par
vague au gel P0-7 : les 5 outils B, les 2 D templates et
`template_create`/`template_delete` du registre (§3.3) doivent tenir
dans l'enveloppe média/templates/intégrations +10 avec A/C — plausible,
non prouvé tant que l'allocation n'est pas écrite.

## 2. Noms canoniques — 5 noms hors convention, 2 collisions

Convention (`plan-registre-outils.md` §2–3, P0-7) :
`yourcut.<objet singulier>[_<qualificatif>]_<verbe final de la liste
fermée>`. Règle d'ajout de verbe : un verbe nouveau n'entre que s'il
change les annotations ou le scope par rapport au verbe générique le
plus proche — sinon c'est un renommage, pas une exception. Les noms
ci-dessous sont les propositions à geler au registre ; l'arbitrage
final appartient au **registre/coordinateur**, l'application du
renommage dans le plan à la vague propriétaire.

| Nom actuel | Plan | Défaut | Nom canonique proposé | Propriétaire |
|---|---|---|---|---|
| `yourcut.scope_read` | B | `_read` absent de la liste fermée (lecture = `_list`/`_get`/`_probe`/`_check`) | `yourcut.scope_probe(kind=histogram\|waveform\|vectorscope\|parade\|gamut?)` — lecture technique détaillée, un seul outil pour 468–471 (+467) | Registre (gel) + B (plan, B1, B4.4) |
| `yourcut.lut_compare` | B | `_compare` absent de la liste fermée | `yourcut.lut_probe(asset_ids=[…])` — delta moyen/max en sortie ; pas de verdict, donc pas `_check` | Registre + B (B2.4) |
| `yourcut.color_match_shots` | B | Verbe médian + pluriel final ; vient de la matrice (457), ce qui ne le rend pas canonique | `yourcut.color_match_apply` (un appel par clip cible, boucle côté plan pour 458/459) | Registre + B (B3) + matrice (§7) |
| `yourcut.template_catalog` | D | Collision : le registre a choisi `template_list` ; `_catalog` n'est toléré que comme exception héritée gelée (`effect_catalog`) | `yourcut.template_list` | Registre (déjà tranché) + D (§2.5, §3.5) |
| `yourcut.template_render` | D | Collision + `_render` absent de la liste fermée ; sémantique différente du `template_apply` du registre | `yourcut.template_apply` — **arbitrage de schéma**, §3 | Registre + D + coordinateur |
| `job_status` / `job_cancel` (nus) | E §7 | Existants réels cités sans préfixe ; la synthèse répète la forme nue | `yourcut.job_status` / `yourcut.job_cancel` dans tous les docs (aucun renommage d'outil) | E + coordinateur (synthèse) |

Conformes, à ne pas toucher : `lut_list`, `lut_apply` (B) ;
`color_update`, `effect_catalog`, `effect_add`, `effect_update`,
`render_create` (existants gelés). Deux clarifications d'une ligne
chacune, propriétaires D et coordinateur :

- **D** : `effect.set_params`, `effect.reorder`,
  `effect.set_enabled` sont des *kinds d'opération* internes, pas des
  outils MCP — le dire dans D §2.2/§2.3, sinon un lecteur compte
  +3 outils fantômes dans le delta D.
- **Hors B/D/E mais même gel** : `audio_meters_read` (C) a le même
  défaut `_read` que `scope_read` ; le gel P0-7 doit le traiter dans
  le même passage (propriétaire : C + registre), sinon la convention
  a deux poids.

Preuve de fermeture : noms gelés au registre, plans B/D/E et synthèse
alignés sur les noms gelés, contrôle anti-doublon vert (§7).

## 3. Arbitrage template — `template_apply`, un seul outil, schéma unifié

**Propriétaires : registre + vague D ; validation du schéma :
coordinateur (Nlox si le périmètre change).**

Ce n'est pas un renommage : D décrit un rendu borné du contrat P0
(`template_id`, `props` bornées, `format_id`, `fps`, durée,
`reduced_motion`, `input_asset_id` optionnel, `output_asset_id`
alloué par l'hôte), le registre un `template_apply(kind=intro|outro|
workflow|broadcast|genre, genre?)`. Deux outils ou deux schémas =
le doublon que P0-7 existe pour empêcher. Arbitrage proposé, à geler
avant le codage D étape 5 :

1. **Un seul outil** `yourcut.template_apply`. Le `kind` du registre
   devient un champ **dérivé** : `template_list` renvoie pour chaque
   template son `template_id`, son `kind`
   (intro/outro/workflow/broadcast/genre), sa source (6 Quantum +
   8 moteur), ses props éditables bornées, formats et durée ;
   `template_apply` prend `template_id` + le contrat P0 de D tel quel
   (props/format/fps/durée/reduced_motion/input_asset_id bornés,
   jamais de chemin/URL/police/couleur libres). Les
   `genre_profile_*` du registre sont des templates `kind=genre`
   listés comme les autres, pas un mode séparé.
2. **Sortie** : asset du projet alloué par l'hôte, insérable comme
   clip par les opérations existantes (posture D) — pas d'insertion
   timeline implicite dans `template_apply`. Si un jour l'application
   directe sur timeline est voulue, ce sera un argument explicite
   versionné au registre, pas un second outil.
3. **`template_create` / `template_delete`** (registre §5.5) n'ont
   aucune vague propriétaire et ne sont **pas** dans le +2 de D :
   les affecter explicitement au gel (recommandé : D différé, après
   les 6 rendus prouvés, dans l'enveloppe +10 du §1.3) ou les
   déclarer hors V2. Non affectés, ils réapparaîtront en fantômes
   matrice (§7).
4. **Jobs** : `template_apply` produit un asset vidéo, rendu
   potentiellement long — dépendance jobs au §6.2, à écrire dans D.
5. **Refus preset/template hostile** (QA §5) : D dit « aucun script,
   aucune expression » pour les presets, mais pas le traitement à
   l'import d'un preset hostile (ids inconnus, params hors bornes,
   taille) — mêmes refus typés qu'à l'écriture, lot annulé en entier,
   à écrire dans D §2.3 et prouver avec les refus de D §4.

Preuve de fermeture : schéma gelé au registre (un nom, un schéma),
D §2.5/§3.5 réécrits sur `template_list`/`template_apply`, delta D
toujours +2, `template_create/delete` affectés ou hors V2 écrit.

## 4. E part de 0 prouvée IA — recalcul après P0-9

**Propriétaire : vague E** (décision P0-9 : Nlox, recommandation A).

`integration-e.md` §1 compte 4 prouvées IA : H.264 (771), HEVC (772),
AV1 (773), ratio 16:9 (819). P0-9 propose de rétrograder 771–773 en
`moteur_separe` (`render_create` en `_NOT_WIRED`, rien d'encodé côté
IA) et 819 en `codee_non_prouvee` (compteur global 23 → 16). Si
P0-9 A est tranché, E part de **0 prouvée IA** et son tableau §1
devient :

| Domaine | IDs | Total | Prouvées IA | Codées non prouvées | À créer | Moteur séparé | Matériel/cloud/licence |
|---|---|---|---|---|---|---|---|
| 16. Formats et compatibilité | 771–830 | 60 | **0** | **44** (43 + 819) | 9 | **6** (3 + 771–773) | 1 |
| 17. Exportation et rendu | 831–890 | 60 | 0 | 46 | 8 | 4 | 2 |
| 18. Publication et réseaux sociaux | 891–930 | 40 | 0 | 29 | 7 | 2 | 2 |
| 28. Qualité et contrôle automatique | 1226–1258 | 33 | 0 | 30 | 3 | 0 | 0 |
| **Total vague E** | | **193** | **0** | **149** | **27** | **12** | **5** |

Corrections associées, même propriétaire : E §2 « H.264/HEVC/AV1 déjà
prouvés » devient « prouvés **moteur**, pas IA » ; la synthèse, qui
place P0-9 en étape 0, recalcule le tableau E au lieu de recopier le
4. Tant que Nlox n'a pas tranché P0-9, E §1 doit porter les deux
lectures (« 4 avant P0-9, 0 si P0-9 A ») plutôt que le seul 4 — sinon
le plan sur-vend l'IA réelle, le défaut exact de P0-9. Aucun statut
matrice ne bouge sur la foi de ce tableau : re-promotion de 771–773
et 819 seulement sur preuve IA bout-en-bout (E0/E7).

## 5. Surface MCP de E — +19 de budget, nommés et affectés aux lots

**Propriétaire : vague E** (gel des noms : registre P0-7 ;
affectation des noms hors budget E : coordinateur, voir 5.2).

E ne nomme presque rien de sa surface : seuls `render_create`
existant et `job_status`/`job_cancel` nus en E7. Le registre lui
attribue **+19 de budget** (export/rendu/jobs +9, publication +7,
QA +3) qu'aucun lot E0–E7 ne possède. Correction : nommer les 19,
les affecter aux lots, et enregistrer chaque outil au lot qui le
prouve (E7 = branchement/preuve finale, pas première nomination).

### 5.1 Les 19 noms et leur lot propriétaire

| Famille (budget) | Outils nouveaux | Lot E propriétaire |
|---|---|---|
| Export/rendu/jobs (+9) | `export_preview` (simulation du plan d'encodage, sans effet) | E0 (routes) / E2 (réglages) |
| | `render_estimate_size`, `render_estimate_time` (877/878 ; ETA pendant le rendu = champ `eta_ms` de `job_status`, pas un outil) | E1 |
| | `job_priority_set` (876, priorité créée en E1) | E1 |
| | `render_batch_create` (lot ; un rendu simple en arrière-plan = `render_create(execution=background)`) | E1 (socle), exercé en E5 |
| | `preset_list`, `preset_create`, `preset_delete` (profils personnalisés 848 en E2 ; presets **immuables** P0-7 : modifier = créer une version, appliquer = `preset_id` dans `render_create`, pas d'`update`) | E2 |
| | `interchange_import` | E2 (à confirmer au gel, cf. 5.2) |
| Publication (+7) | `publish_create`, `publish_list`, `publish_metrics_get`, `publish_update`, `publish_cancel`, `publish_metadata_generate`, `thumbnail_generate` | E4 (périmètre selon P1-10, §6.5) |
| QA (+3) | `qa_check` (avant export, E3 = la porte), `qa_file_check` (après export), `qa_catalog_list` (kinds/standards/schémas) | E3 |

Existants branchés, **hors delta** : `render_create` (E7, sort de
`_NOT_WIRED`), `yourcut.job_status`, `yourcut.job_cancel`, `qa_report`
resserré au rapport stocké (toute détection nouvelle passe par
`qa_check`/`qa_file_check`). Delta E à porter dans le plan :
**+19 de budget**, compteur avant/après recompté sur `tools/list` à
chaque atterrissage de lot (règle §1.2) ; en séquence synthèse,
50 + 19 = 69 avant F (§1.3).

### 5.2 Passe critique sur le « +19 » lui-même

Le +19 est un **budget**, pas un compte de noms possédés par E, et le
plan corrigé doit le dire pour ne pas recréer l'incohérence qu'il
corrige : le registre §5.1 liste **10** noms export/rendu/jobs, dont
`system_encoder_list` compté au budget système (+15) ; fonctionnellement
il relève de E2 (détection encodeurs), donc la surface que E code et
prouve est de **20 noms** si E le possède, 19 si le coordinateur
l'affecte à une autre vague — dans les deux cas le total global est
le même, mais le compteur de la vague propriétaire doit le porter.
De même `integration_account_list` (comptes/canaux, E4.2) est compté
dans l'enveloppe intégrations +10, hors +19 : propriétaire à nommer
au gel (E4 ou F), sinon fantôme. Et `interchange_import` est rangé
export par le registre alors qu'il touche projet/bibliothèque :
affectation E2 à confirmer ou à déplacer au gel, pas en silence.
Preuve de fermeture : au gel P0-7, chaque nom du registre a exactement
une vague propriétaire et une enveloppe budget ; la somme des deltas
de vagues = la somme des enveloppes, recomptée, pas recopiée.

## 6. Dépendances transverses non écrites

### 6.1 Quantification des flottants dans le hash de plan — règle commune B/D

**Propriétaires : coordinateur (règle) + B et D (application) ;
A keyframes aligné.**

D §1 voit le problème : `write_path._FLOAT_PARAMS` ne connaît que
`gain_db`/`intensity` en milli-entiers, et 3 283 paramètres exigent
une quantification par type. B0 étend `color_update` à des sections
basic/creative/wheels/HSL pleines de flottants et B2 convertit une
intensité 0..1, sans un mot sur la quantification. Correction : une
règle **commune et préalable** — décidée avant B0 et avant D étape 4,
sinon deux encodages incompatibles atterrissent dans `write_path.py` :

- quantification par type logique (milli-entiers par défaut,
  exceptions plus fines listées par paramètre/section quand le
  registre ou les bornes moteur l'exigent, décidées au gel, pas au
  fil du code) ;
- encodage canonique dans le hash de plan : même valeur métier =
  même hash en B, D et A ; migration explicite des plans déjà
  approuvés (`intensity`/`gain_db` historiques), pas de rupture
  silencieuse ;
- refus typés : NaN/infini, hors bornes, perte de précision au-delà
  de la quantification déclarée — refus plutôt qu'arrondi silencieux
  (posture déjà celle de D pour le temps) ;
- preuve croisée : un même paramètre flottant écrit via B
  (`color_update`) et via D (`effect_add`/`effect_update` typés)
  produit le même encodage hashé, testé des deux côtés.

### 6.2 Rendu template D sur le socle jobs

**Propriétaire : vague D ; dépendance : socle jobs E1/C0 (étape 4
synthèse), propriétaire E/C.**

La synthèse fait du store de jobs persistant un prérequis du rendu
templates D ; D ne mentionne ni job, ni `pair_hash`, ni
annulation/reprise pour ce qui devient `template_apply` (§3), qui
produit pourtant un asset vidéo comme E1. Correction recommandée :
écrire la dépendance dans D — `template_apply` crée un job du socle
persistant (idempotence, annulation, reprise ou échec propre,
`pair_hash` aperçu avant/après), l'asset n'existe comme succès
qu'après `validate_render_result` ; un job tué/redémarré ne publie
jamais un partiel comme asset. L'alternative — rendu synchrone borné
assumé — n'est recevable que prouvée (durée max mesurée sur les
6 templates × formats, timeout typé) ; à défaut de cette mesure, elle
est écartée. Même vigilance, moindre, pour le coût de
`scope_probe` : B le borne par `scale`, c'est documenté — reste à le
**mesurer** sur séquence lourde (QA §5), propriétaire B.

### 6.3 Ordre couleur / effets / export entre B, D, E

**Propriétaire : coordinateur (ordre canonique) + B, D, E
(application et preuve).**

Aucun plan ne dit dans quel ordre couleur et pile d'effets
s'appliquent, ni ce que `scope_probe` voit, ni sur quel contenu E0
prouve ses 7 routes. L'architecture décrite par D l'impose presque :
la comp hôte EffectCraft par clip réinjecte sa sortie « comme média
du clip », puis le Lumetri FilmCraft de B s'applique sur le clip de
timeline, puis E exporte. Ordre canonique proposé, à écrire dans les
trois plans et la synthèse :

**source → pile d'effets D (comp hôte par clip) → couleur B
(Lumetri timeline) → mesure `scope_probe` → export E.**

Conséquences à écrire avec l'ordre : `scope_probe` rend la séquence
FilmCraft **après** D+B (il mesure ce que l'export produira, sinon B1
mesure un état que E ne produit pas) ; E0 prouve au moins une route
sur un montage réel **avec effets D + couleur B**, pas seulement une
timeline synthétique nue (premier échec « appareil réel » de la QA) ;
tout ordre artistique différent (couleur avant effets) est un futur
nœud explicite, jamais un réordonnancement silencieux. Preuve :
frame exportée E comparée à l'aperçu/mesure B sur le même montage,
écart borné et écrit.

### 6.4 Double route couleur et ordres de lots

**Propriétaires : B + D (route couleur) ; coordinateur (ordres).**

- D conserve les 5 kinds historiques de `effect_add` (dont `color`)
  comme alias pendant que B0 fait de `color_update` la route Lumetri
  réelle : deux écritures couleur concurrentes = le défaut
  anti-doublon du registre. À trancher au gel : kind `color`
  déprécié vers `color_update` (recommandé), ou sémantique distincte
  écrite et bornée. Propriétaires B/D, arbitrage registre.
- Ordre B0/B1 : B §3 impose « chaque lot prouvé avant le suivant »
  (B0 d'abord), la synthèse §2 étape 5 fait partir B1 dès l'étape
  0/1. Techniquement B1 (lecture seule) ne dépend pas de B0 :
  aligner les textes sur « B1 peut partir tôt après gel des noms ;
  B0 avant toute écriture B2/B3 », pas seulement l'intention.
- E0/E1 : E séquence E0 (routes) puis E1 (jobs), la synthèse place
  le socle jobs en étape 4 avant E0. Écrire dans E que la preuve E0
  (export réel par route, locale) ne vaut **pas** branchement
  `render_create` (E7) et que le store E1 sera re-prouvé sur les
  mêmes routes — sinon double preuve ou fausse preuve.

### 6.5 Approbation renforcée et P1-10

**Propriétaire : registre/coordinateur (critère) ; décision P1-10 :
Nlox ; application : B, D, E.**

Le critère d'approbation renforcée n'est écrit nulle part de façon
commune : E §2 met `render_create` en renforcée, D met
`template_apply` (produit un fichier asset) en write/plan simple, B
en plan simple, P1-10 met la publication renforcée dès
`visibility=public`. À fixer avant que `scopes.py` ne classe les
nouveaux outils (reclasser après coup change les plans déjà
approuvables). Critère proposé : **envoi externe, visibilité
publique ou destruction = renforcée** (`publish_create` public/
programmé, `publish_cancel`) ; production de fichier interne au
projet = write/plan + job journalisé (`template_apply`,
`render_create` — si `render_create` reste renforcée comme existant
gelé, le dire comme exception héritée, pas comme règle). E4 doit
citer P1-10 : si l'option A recommandée est tranchée (préparation du
paquet d'abord, envoi par l'utilisateur), E4.2 (OAuth, comptes,
envoi direct) recule après preuve sur comptes réels et approbation
signée P0-3, et l'ordre des lots E4 le reflète ; le nom
`publish_create` ne change pas entre les deux périmètres.
Vigilance associée, propriétaire B : le chemin interne du fichier
LUT résolu depuis `asset_id` ne ressort ni dans `lut_list`, ni dans
les erreurs moteur relayées — à ajouter aux refus testés de B2.5.

## 7. `ai_tool` fantômes de la matrice — renommage, pas seulement statut

**Propriétaires : vague B (ids 449–475), D et E (leurs ids au fil des
lots) ; contrôle : registre ; application matrice : coordinateur.**

B4 ne prévoit que le changement de statut des ids couverts, pas le
renommage de leurs `ai_tool`. Sans étape de renommage, le contrôle
anti-doublon P0-7 signalera ces noms comme des outils manquants — le
défaut exact que P0-9 corrige pour les ids 2 et 74. Correction :
chaque lot qui couvre des ids renomme leurs `ai_tool` vers le nom
canonique gelé **avant** tout changement de statut, `ai_tool` = nom
nu seul (paramètres/discriminants dans des champs séparés, règle
registre P0.7), alias anciens jamais exposés au MCP. Pour B, la table
à appliquer (noms gelés du §2) :

| Id(s) | `ai_tool` actuel (matrice) | `ai_tool` corrigé |
|---|---|---|
| 453 | `yourcut.lut_import` | `yourcut.asset_import` (existant, flux confiné) + `yourcut.lut_list` selon le geste |
| 468–471 | `scope_histogram` / `scope_waveform` / `scope_vectorscope` / `scope_parade` | `yourcut.scope_probe` (discriminant `kind=` hors `ai_tool`) |
| 467 | `yourcut.color_gamut_check` | `yourcut.scope_probe` si le gamut est inclus en B1, sinon id hors vague sans outil promis |
| 474 | `yourcut.color_selective_correction` | `yourcut.color_update` (absorbé, section HSL) |
| 457 | `yourcut.color_match_shots` | `yourcut.color_match_apply` |
| 458/459 | (absorbés par le match) | `yourcut.color_match_apply` (boucle côté plan, pas d'outil séparé) |
| 452/455 | (même geste, slot en paramètre) | `yourcut.lut_apply` |

Même règle pour D (ids effets/templates : `template_catalog`/
`template_render` ne doivent jamais entrer en matrice, seuls
`template_list`/`template_apply` gelés y figurent ; les kinds
d'opération internes du §2 n'y sont pas des `ai_tool`) et pour E
(chaque nom du §5.1 entre en matrice au lot qui le prouve, pas avant ;
`job_status`/`job_cancel` toujours préfixés). Preuve de fermeture :
contrôle anti-doublon du registre vert sur la matrice entière, zéro
`ai_tool` sans outil gelé ou existant, zéro outil gelé sans id ou
hors-vague explicite.

## 8. Ordre d'application et preuves de fermeture

1. **Gel P0-7** (registre/coordinateur) : noms du §2, schéma template
   §3, affectations §5.2 et §3.3, critère d'approbation §6.5,
   enveloppes §1.3. Bloque tout codage B/D/E nouveau.
2. **Décisions Nlox** en parallèle : P0-9 (§4), P1-9 (§1.3), P1-10
   (§6.5). Sans elles, les plans portent les deux lectures écrites,
   pas un chiffre choisi en silence.
3. **Règle flottants/hash** (§6.1) avant B0 et D étape 4 ; **ordre
   couleur→effets→export** (§6.3) avant B1 comme instrument de
   preuve et avant E0.
4. **Chaque vague corrige son plan** (compteurs §1, noms §2, tableau
   E §4, surface E §5, dépendances §6, `ai_tool` §7), un agent à la
   fois par fichier ; le coordinateur aligne synthèse §2/§4
   (ordres, compteurs, formes préfixées).
5. **Fermeture par preuves, pas par relecture** : contrôle
   anti-doublon vert, compteurs recomptés sur `tools/list` réel à
   chaque atterrissage, et les trois preuves « appareil réel » de la
   QA §5 en premier — export E0 sur montage réel avec D+B (§6.3),
   coût `scope_probe` mesuré sur séquence lourde (§6.2), compteurs
   sans dérive (§1).

## 9. Non vérifié par ce plan (explicite)

- Aucun code exécuté, aucun test relancé, aucun rendu : plan
  documentaire issu de la QA et des sources citées en tête. Les
  constats techniques internes à B/D/E (commandes moteur, bornes,
  routes `blocked`, 308 effets / 3 283 paramètres, 38 outils
  actuels) sont repris de la QA et des plans, non re-prouvés ici.
- Les noms canoniques proposés au §2 et le schéma du §3 sont des
  propositions à geler au registre (P0-7), pas des noms en vigueur ;
  les compteurs conditionnels à P0-9/P1-9/P1-10 le restent tant que
  Nlox n'a pas tranché.
- `integration-a.md`, `integration-c.md`, `integration-f.md`,
  `integration-g-securite.md` non relus en entier : leurs deltas
  (A +2, C +3, F +1) sont repris de la synthèse et de la QA.

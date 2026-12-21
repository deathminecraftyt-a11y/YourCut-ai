# Synthèse intégration v3 — BROUILLON

Date : 2026-12-21. **Brouillon, pas une version gelée.** Ce document
intègre le plan d'écriture v3 corrigé par le plan de corrections QA
(6 priorités). Il ne prend **aucune décision de Nlox**, ne gèle
**aucun nom d'outil**, n'enregistre aucun outil et ne promet aucun
compteur sans sa formule. Aucun commit, aucun push par cette tâche.

Sources lues intégralement pour ce brouillon, empreintes figées à
l'écriture (les compteurs bougent en parallèle, `docs/catalogue/`
est non suivi par git) :

| Fichier | Lignes | SHA-256 |
|---|---:|---|
| `plan-corrections-qa-synthese-v3.md` | 537 | `94b716ead80d4e7ce9bc5f8002c1db355da81a57e26dbb34ac76e07be5e0354b` |
| `plan-synthese-v3.md` | 441 | `3fcb0850a670c1ae3c28cd4fbecd76fe9e2c7c7ad8aa192e4ad04c037a0a7896` |
| `qa-plan-synthese-v3.md` | 355 | `cd26481fcab045be2beb1e8b3732a2fa5068dfee7035543fa2504057a16d3c86` |
| `decisions-nlox-v3.md` | 285 | `8a7a0f0399f465cd9017c82d2445f1ac63c2a0b1d6ff26d5f0cef68ced08ba7e` |

Skill appliqué : `evidence-based-completion` — aucune affirmation
« corrigé / fonctionnel / fermé » sans preuve citée ; le non-vérifié
est listé en §11. Lecture documentaire uniquement : aucun code,
test, binaire, serveur, média, licence ou appareil exercé pour ce
brouillon. Les chiffres et noms repris des sources (38 outils,
deltas A +2 / C +3, enveloppes +8/+10/+15, 26 + 26 tests purs,
308 effets, 3 283 paramètres, oracles G2/G3, partition F = 85) sont
vérifiés en arithmétique interne seulement, pas à la source, sauf
recompte explicite en §5.

Cause racine corrigée (plan de corrections §0) : la preuve de
fermeture du plan était plus étroite que le plan. Règle appliquée
partout ci-dessous : **tout élément nommé reçoit exactement un
total ou un « hors V2 » écrit, un défaut applicable si non tranché,
un lead unique, et une ligne dans la preuve de fermeture étendue
(§12).** Règle de défaut générale, ne préjugeant d'aucune décision
de Nlox : **non tranché à l'échéance = fermé, différé ou hors V2,
jamais enregistré ni promis (fail-closed).**

Déjà décidé, non redemandé (repris de `decisions-nlox-v3.md`) :
`yourcut.*` dans le MCP Quantum unique = toute dernière étape
(étape 7), jamais un second MCP ; aucun achat sans accord ; style
bleu royal translucide.

## 0. Hypothèses — aucune décision prise

Hypothèse de base conditionnelle : les recommandations **A** des
20 décisions P0/P1 de `decisions-nlox-v3.md` sont supposées pour
chiffrer et ordonner, **aucune n'est tranchée par Nlox**. Tout
compteur ou périmètre qui en dépend est conditionnel et le dit.

Règles d'écriture et d'exécution :

- **Non-A = replan** : tout choix non-A hors P0-2/P0-3 = replan du
  lot touché **avant codage** (P0-5 Mbps, P1-9, P1-10, P1-11 nommés
  explicitement, et par extension chaque ligne du tableau §0.1).
- **P0-3 = B supprime le plan B** : sans serveur Quantum, le produit
  local est fermé ; à répéter à Nlox au moment du choix P0-3, pas à
  l'étape 7.
- **Aucun nom d'outil nouveau enregistré avant la sortie d'étape 0** ;
  tous les noms nouveaux ci-dessous sont des **candidats étiquetés**,
  à geler au registre P0-7 par le lead registre (§7.1), jamais des
  existants. Alias jamais exposés au MCP.
- **Recompte réel à chaque atterrissage** : chaque lot recompte le
  compteur sur `tools/list` du serveur réel ; aucun delta de plan ne
  fait foi. Le total comparé est celui de la ligne gelée (§5), pas
  un « ≤ 78 » générique.
- **Un seul auteur-coordinateur** écrit la v3 finale ; journal
  d'écriture, empreintes figées et relecteur distinct de l'auteur :
  §7.4. Un agent à la fois par fichier partagé.
- **Porte HK §7.2, écrite** : H/I/J/K ne codent aucune surface
  supposant l'approbation authentifiée avant `test_agent_loop`
  vert. L'ordre des étapes ne suffit pas, la porte est explicite.

### 0.1 Les 20 décisions énumérées, effet de chacune

Toutes supposées A à titre d'hypothèse conditionnelle, aucune
tranchée. Décideur de chaque ligne : **Nlox**. Défauts applicables
en attendant : §4 (arbitrages) et colonne « effet » ci-dessous.

| Décision | Effet si non-A ou sans décision |
|---|---|
| P0-1 sauvegarde | Sans décision : aucun codage dans l'arbre (R0), lecture/prototype seulement |
| P0-2 portes CLI/MCP | B : approbation authentifiée prouvée avant fermeture des mutants ; replan G |
| P0-3 approbation signée + plan B | B : plan B supprimé, produit local fermé hors-ligne ; défauts plan B §3.3 |
| P0-4 consentement voix v3 | B : double schéma v2/v3, rejeu inter-comptes ; clonage non branché avant décision |
| P0-5 CRF ou Mbps | B : replan du lot E ; sans effet compteur direct |
| P0-6 FFmpeg + licences | Sans programme : aucune distribution, moteurs I bloqués ; sans effet compteur direct |
| P0-7 registre + compteur | Sans décision : gel, aucun enregistrement (§4) ; B : dépassement ≤ 78–91 à réviser, enveloppes replanifiées |
| P0-8 OAuth pré-enregistré | B : pas de sessions réelles, ni P0-3 serveur ni consentement voix provisionné ; F5/J/G2b dépendent |
| P0-9 honnêteté compteur IA | Compteur 23 → 16 provisoires dont 6 à re-prouver ; E part de 0 prouvée IA si A (§5.6) |
| P1-1 vague A | Sans décision : 4 domaines `write_not_available` côté IA |
| P1-2 vague C | Sans décision : moteurs audio prouvés sans outil IA ; ordre meters → ducking → restauration |
| P1-3 langue | A recommandé : `system` repli `fr`, preuve `fr_BE`, lead interface (§7.2) |
| P1-4 cloud/liens | A : F5, lien partagé, `share_link_create` fermés par décision (§3.5, §6.4) ; B rouvre et replans F/J |
| P1-5 signatures + listing | Listing réel d'artefacts à chaque release dans tous les cas, rattaché à E6 étape 6 |
| P1-6 PWA appareils réels | A : PWA-only testée sur appareils réels, pas d'app native annoncée (§7.2) |
| P1-7 matériel de preuve | Sans décision : ids matériel `codee_non_prouvee`, rien d'autre bloqué |
| P1-8 binaires git/patch | À régler dans P0-1 avant le commit docs ; sans effet compteur direct |
| P1-9 collaboration MCP | A : `ui_only` +0 ; B seulement avec P1-4 = B (§5.5) |
| P1-10 publication IA | Défaut : paquet préparé (§3.6, §4) ; envoi direct seulement sur P1-10 = B écrit |
| P1-11 marketplace MCP | A : installation `ui_only`, lectures hors cœur ; B après signature + sandbox + licences |

## 1. Carte de correction et traçabilité

La table couvre plan §0–§6 **et** plan de corrections §1–§6 (la
preuve du plan, limitée à ses §1, §2, §4, §5, est supersédée par
§12). Chaque ligne pointe vers la section de ce brouillon qui porte
la correction ; « porté » = texte présent, pas preuve d'exécution.

| Source | Correction | Portée en |
|---|---|---|
| Plan §0 | Règles d'écriture, hypothèse tout-en-A, non-A = replan, gel avant enregistrement, recompte `tools/list` | §0, §0.1 |
| Plan §1.1 / QA v2 §5.1 | R0, G1/G4a/G2a en conception (défaut §4), second push étape 0 | §3.1 |
| Plan §1.2 / QA v2 §5.2 | P1-4 = A ferme F5, lien partagé, `share_link_create`, J live | §3.5, §6.4 |
| Plan §1.3, §3 / QA v2 §5.3 | Compteur et définition ~72, arbitrage explicite | §5, §4 |
| Plan §1.4 / QA v2 §5.4 | Sorties étapes 1/5/6 par lot, états disjonctifs + « fermé par décision » | §3.2, §3.5 |
| Plan §1.5 / QA v2 §5.5 | Plan B a–e borné avec défauts ; `qa_check` lead E, tranche étape 5 | §3.3, §3.4 |
| Plan §2 | Réserves 2.4–2.5, trous §3 (migration `asset_id`, D6 nommé, P1-5, `pair_hash` B2, P1-3, P0-8, P1-6) | §2, §3, §6, §7, §8 |
| Plan §4 / BDE §0–§8 | Gel cité, B +5 / D +2, noms, template unifié, surface E 19, flottants/hash, jobs, ordre couleur, scopes, `ai_tool` | §5–§8 |
| Plan §5 / HK §1–§9 | Lots H–K, migrations, gabarit de sortie, porte HK §7.2 | §0, §6.4, §8 |
| Plan §6 | Structure v3 §0–§11, ordre d'écriture | Ce document (+ §12 ajouté) |
| Corrections §1 | Fantômes, enveloppe +8 ventilée, réconciliation 103, chronologie 54, scénarios chiffrés | §5.2–§5.5 |
| Corrections §2 | Noms candidats réels H/I/K/C, 7 noms publication, divergences §2.3, preuve noms étendue | §5.7 |
| Corrections §3 | Arbitrages : défaut fail-closed + décideur unique + échéance ; 20 décisions | §4, §0.1 |
| Corrections §4 | Sortie J redéfinie sous live fermé, catégorie « fermé par décision » | §6.4, §3.5 |
| Corrections §5 | Leads uniques, tenant du registre, supersessions datées, journal/empreintes/relecteur | §7 |
| Corrections §6 | Classification scopes de tous les noms, `voice_synthesize` renforcée par défaut, tranches gelées | §6.5 |
| QA plan §1 | HK §7.2 porté comme porte écrite ; traçabilité étendue §0/§3 du plan | §0, §1, §12 |

Conservés de la v2 tels quels (QA v2 §1/§3, via plan §2) : ordre
G4 après G2a sous P0-2 = A avec branche B ; E4 avant E5 ; E7 local
fin d'étape 6 bloquant l'étape 7 ; `asset_import` réputé non
branché (fail-closed), socle assets étape 4 avant B2/C2/C3/H/I ;
311 = 184 + 127 relancés par `synthese-p0-p1.md` seulement, aucun
test relancé par v1/v2 ni par ce brouillon ; ordre étape 0
P0-1 → P0-7 → P0-9 → G0/G6 ; lots H/I/J/K ; route loudness placée ;
P1-8 et D6 placés ; actions licence sans décision à l'étape 0
point 5 ; reste honnête par vague (partition F
7/12/12/7/9/16/7/15 = 85) ; migrations M1–M5 avec l'honnêteté M1 ;
`pair_hash` en principe (§6.3).

## 2. Preuves d'état — sans sur-vente

- **311 tests = 184 + 127**, relancés par `synthese-p0-p1.md`
  seulement. Aucun test relancé par ce brouillon.
- **Compteur IA : 16 provisoires, dont 6 à re-prouver** (ids
  135–139 et 585) si P0-9 = A (23 avant) ; rétrogradés à leur tour
  si `test_agent_loop` non vert à l'étape 2 (3 échecs
  `approval_unverified` rapportés par les sources). Le chiffre 16
  est toujours qualifié « provisoires » dans ce document.
- **Oracles « 16 cas G2 » et « 27 cas G3 »** : rapportés par les
  sources, **non re-vérifiés** ici ; le document G source reste à
  citer à côté de chaque oracle avant fermeture (lead : G, §7.2).
- **E part de 0 prouvée IA si P0-9 = A** : détail §5.6. Tant que
  P0-9 n'est pas tranchée, les deux lectures sont portées
  (« 4 avant P0-9, 0 si P0-9 = A »).
- 26 + 26 tests purs H/I, 308 effets, 3 283 paramètres, 85 ids F :
  rapportés des plans, arithmétique interne seulement. Des tests
  purs verts sont un indice, pas une preuve sur surface réelle.

## 3. Étapes 0–7

Catégories de sortie par lot, aux étapes 5 et 6 (et par analogie
partout où un lot est promis) : **fermé avec preuve** /
**explicitement reporté** / **état disjonctif nommé** /
**fermé par décision** = fonction non livrée sous l'hypothèse de
base, preuve = absence d'enregistrement sur `tools/list` réel +
état visible dans l'UI + décision citée avec son statut non
tranché. Une ligne « fermé par décision » ne compte jamais comme
« fermé avec preuve » fonctionnelle. Une étape ne « passe » pas
avec des lots non fermés et non déclarés.

### 3.1 Étape 0 — gel, puis étape 1 — portes

Trois phrases obligatoires (plan §1.1, défaut corrections §3) :

1. R0 s'applique au **codage fonctionnel hors lots de l'étape 0** ;
   les écritures de l'étape 0 elle-même (registre P0-7, renommages
   P0-9, copies licence point 5) sont l'exception nommée.
2. G1/G4a/G2a restent en **conception jusqu'à la sortie d'étape 0**
   (défaut applicable, lead : coordinateur, échéance : avant
   écriture de la v3 finale). L'exception « parallèle dès G0 »
   n'existe que si elle est écrite et bornée avant cette écriture ;
   les deux lectures ne coexistent pas.
3. Sortie d'étape 0 = **push final vérifié sur le remote incluant
   les points 2–5** (P0-7/P0-9/licences), donc second push explicite
   après le push P0-1. Aucun enregistrement d'outil nouveau avant
   cette sortie.

Ordre étape 0 : P0-1 → P0-7 → P0-9 → G0/G6. Gel P0-7 d'abord,
décisions Nlox en parallèle, règle flottants et ordre couleur
avant codage (§6.1–§6.2), chaque vague corrige son plan (§7.3),
fermeture par preuves (§12). Ligne de gel en tête de chaque plan de
vague B/D/E : noms et compteurs **proposés**, gelés au registre
avant le premier lot codé ; tout nom non gelé ne s'enregistre pas.

**Étape 1, tests négatifs sur binaires release**, au-delà de
`tools/list` des 3 binaires : helper CLI hors PATH non invocable
par l'IA ; `exec`/`run`/`script`/`mcp` à id libre absents ; opt-in
`YOURCUT_CRAFT_RAW_COMMANDS` supprimé. Sous P0-2 = B, l'approbation
authentifiée doit être prouvée **avant** de fermer les mutants.

### 3.2 Étapes 2–4 — identité, consentement, socle

- **Étape 2** : critère P0-8 propre (pré-enregistrement, PKCE,
  tokens au coffre, révocation prouvée ; lead : connexion, §7.2),
  dont F5/J/G2b dépendent. Plan B borné (§3.3) ou état disjonctif
  « plan B actif » nommé. `test_agent_loop` vert conditionne la
  porte HK §7.2 (§0) et le maintien des 16 provisoires (§2).
- **Étape 3** : valideur juridique D6 **nommé** (programme P0-6,
  nommé par le coordinateur ; §7.2) ; sinon état disjonctif
  « clonage fermé », pas une fermeture. Consentement voix v3 seul
  si P0-4 = A ; aucun clonage branché avant décision.
- **Étape 4** : socle assets + jobs persistants (E1/C0) avant
  B2/C2/C3/H/I ; migration des projets existants vers le registre
  `asset_id` (§8, lead : socle assets) ; règle flottants/hash
  préalable à B0 et D (§6.1).

### 3.3 Plan B borné — défauts fail-closed a–e

Décideur : Nlox (P0-3). Lead rédaction : G2b/identité. Le plan B
n'est **pas promis** avant l'étape 2 ni avant que b soit écrit.

| Point | Défaut applicable si non tranché |
|---|---|
| a. Gestes locaux | Liste fermée proposée : apply local, rendu local, export local, paquet de publication préparé, H1/H2 et I locaux sous approbation device. Exclus : publish direct, approbation renforcée, clonage H3, collaboration, installation marketplace. Hors liste = refusé |
| b. Clé d'appareil | **Pas d'enrôlement écrit = plan B inactif et non promis.** Enrôlement, expiration, révocation, perte, multi-appareils écrits avant activation |
| c. Plans device à la bascule G2b | Re-approbation serveur exigée (fail-closed) ; `jti` consommés jamais rejoués |
| d. Clonage H3 sous identité device | **Fermé** tant que non tranché (P0-3/P0-4) ; la phrase « H/I locaux restent possibles » ne vaut pas pour H3 |
| e. Rejeu/expiration d'assertion | Tests de rejeu et d'expiration obligatoires en sortie plan B ; sans eux, sortie non fermée |

### 3.4 `qa_check` — tranche anticipée, schéma gelé

- Lead implémentation : **E**. Tranche anticipée **étape 5** :
  `qa_check` seul, `kind=loudness` au minimum, avant H2 et la vague
  C, qui mesurent via `qa_check(kind=loudness)`.
  `qa_file_check` et `qa_catalog_list` restent étape 6 (+2 alors,
  compteur +0 pour l'outil existant). Compteur : +1 de la famille
  QA atterrit étape 5, +2 étape 6 (§5.4).
- Schéma gelé dès l'étape 5, seuils écrits : H2 −16 LUFS ±1,
  TP ≤ −1 dBTP, fail-closed ; mix −14 LUFS ±1. Leads des seuils :
  captions/voix (H) pour la voix, C pour l'audio ; E implémente et
  ne change pas les seuils seul (§7.2). L'extension à d'autres
  kinds à l'étape 6 est un **nouveau gel de schéma** avec
  reclassification de scope, pas une extension silencieuse.
- Normalisation bornée (id 528) : écriture séparée de la mesure,
  lead C, candidat nommé §5.7. Mesure ≠ écriture.

### 3.5 Étapes 5–7 — sorties par lot

- **Étape 5** : vagues A–D **et lot H nommé** (H1, H2, H3
  séparément), bout en bout MCP réel par vague/lot. Chronologie
  compteur : 54 fin d'étape 5, ou 53 dit (§5.4). Clonage fermé par
  décision/état si D6 non validé.
- **Étape 6** : 7 routes E0, E4/E5, E7 local, E6, I, J, K,
  F5/F7/F8 couverts ligne par ligne. F5, J live et
  `share_link_create` : **fermés par décision** sous P1-4 = A
  (hypothèse non tranchée), jamais « conditionnels ». Distribution
  fermée si E6 non fermé. P1-5 (listing réel d'artefacts à chaque
  release) rattaché au critère E6. E7 local fin d'étape 6 bloque
  l'étape 7.
- **Étape 7** : `yourcut.*` dans le MCP Quantum unique, toute
  dernière étape, jamais un second MCP. H–K se prouvent en local
  avant. Publish désambiguïsé §3.6.

Sous P1-4 = A, la formule conditionnelle « F5 live seulement si
P0-8 + G2b + P1-4 » est **supersédée partout** : F5 live, le lien
partagé (UI lot J comprise) et `share_link_create` sont fermés par
décision, rouverts seulement si Nlox choisit P1-4 = B (fournisseur,
hébergement, coût à trancher alors, replan F/J). Preuve attendue :
zéro occurrence de la condition comme porte ouverte dans la v3
finale ; état « fermé par décision (P1-4 = A, non tranché) »
visible étape 6, lot F, lot J, §9.

### 3.6 Publish — un seul sens

Défaut applicable : **paquet préparé** (P1-10 = A recommandé :
métadonnées, miniature, fichier préparés, envoi par l'utilisateur).
Envoi direct seulement sur décision P1-10 = B écrite de Nlox, avec
critère propre (comptes réels, `output_sha256`, approbation
renforcée signée) en sortie d'étape 6 ou 7. Échéance du défaut :
avant étape 6. Leads : E4, coordinateur. Un seul sens du mot
« publish » aux étapes 6 et 7.

## 4. Arbitrages — défaut applicable et décideur unique

Chaque arbitrage s'applique seul à l'échéance si le décideur n'a
pas tranché. Un défaut fermé/différé n'est pas une décision de Nlox
et ne la remplace pas : il empêche de promettre ou d'enregistrer
avant décision.

| Arbitrage | Défaut applicable | Décideur unique | Échéance |
|---|---|---|---|
| Définition ~72 (cœur 72 exact vs decisions-v2 70) | Aucun chiffre annoncé sans formule ; aucun outil enregistré (gel) ; les deux formules citées comme en conflit (§5.1) | Nlox (P0-7) | Sortie d'étape 0 |
| R0 : G1/G4a/G2a conception ou exception | **Conception jusqu'à la sortie d'étape 0** (§3.1) | Coordinateur | Avant écriture v3 finale |
| Plan B a–e | Défauts §3.3 ; b non écrit = plan B inactif et non promis | Nlox (P0-3), lead G2b/identité | Étape 2 (d : étape 3) |
| Retrait de l'outil de comparaison LUT (§5.7) | Maintenu (B = +5) tant que le retrait n'est pas décidé avec sa couverture réécrite (§5.5) | Coordinateur | Gel étape 0 |
| Double route couleur (`effect_add` kind `color` vs `color_update`) | Kind `color` **déprécié** vers `color_update` ; sémantique distincte seulement si bornée et écrite au gel. B1 parti tôt = re-preuve obligatoire après D, ordre canonique §6.2 | Lead registre, B et D consultés | Gel étape 0 ; re-preuve à l'atterrissage D |
| `interchange_import` | E2, dans les 19 de E, scope §6.5 ; déplacement d'owner sans changement de compteur, écrit au gel | Lead registre | Gel |
| Fantômes (§5.2) | Hors cœur, **hors V2** par défaut | Lead registre | Gel |
| I fusionné ou séparés ; K gelées ou non | I séparés ≤ 4 comptés ; K = 0 tant que non gelées | Lead registre | Gel |
| Publish étape 7 | **Paquet préparé** (§3.6) | Nlox (P1-10) | Avant étape 6 |
| Noms en conflit (§5.7) | Aucun enregistrement ; les deux jeux cités comme candidats en conflit | Nlox (P0-7), gel par lead registre | Sortie d'étape 0 |
| E = 19 ou 20 (§5.2) | Les 19 noms énumérés font foi jusqu'à ce que le registre nomme le 20e ou corrige le 19 | Lead registre | Gel |
| Gamut id 467 | Hors B1 par défaut ; couverture réécrite en hors vague sans outil promis, compteur inchangé, couverture recalculée et dite ; liste fermée des kinds fournie par B avant le gel | Lead registre, B fournit | Gel |

Fichiers alignés par arbitrage : définition ~72 →
`decisions-nlox-v2.md`, registre, §5 de ce document (coordinateur,
après P0-7) ; noms → registre et plans de vague A–D ; plan B →
G2b/identité ; double couleur → plans B et D ; fantômes → D, E4, E
selon §5.2. Supersessions des fichiers sources : §7.3.

## 5. Compteurs — aucun total sans sa formule

Lead calcul et texte : coordinateur. Gel : lead registre (§7.1).
Décideur de la définition : Nlox, via P0-7. Plafond dur **120**
inchangé. Cible maturité : **103**, une seule valeur partout
(~102 corrigé à l'étape 0).

### 5.1 Base recomptée et définitions en conflit

Arithmétique recomptée pour ce brouillon :

- 38 + 2 (A) + 5 (B) + 3 (C) + 2 (D) = **50** avant E.
- E = 9 (export/rendu/jobs) + 7 (publication) + 3 (QA) = **19** ;
  50 + 19 = **69**.
- 69 + 1 (normalisation) + 2 (H) = **72 cœur proposé**.
- 72 + 4 (I) + 2 (K) = **78 maximum local** sans fantôme.
- Définition decisions-v2 : 38 + 9 + 7 + 13 + 3 = **70**
  (collaboration dans le « ~72 », A–D et H/I/K hors compte).
- Cible maturité : 38 + 9 + 7 + 13 + 3 + 8 + 10 + 15 = **103**.

**Divergence signalée, non tranchée** : « 72 » désigne plusieurs
compositions (`decisions-nlox-v3.md`, conflit de compteurs) —
70 decisions-v2 ; 70 → 72 plan-gel (38 + A–D 12 + E strict 20,
+ 2 système/intégration, collaboration +13 = 85) ; 72 exact
plan-synthese-v3 (formule ci-dessus, collaboration hors cœur,
≤ 91 avec elle). Le chiffre 82 est absent des sources relues et ne
doit pas être utilisé sans formule écrite. La définition cœur 72
exact est une **proposition à valider par Nlox (P0-7)**, pas un
acquis. Si l'arbitrage refuse la redéfinition, le total réel ≤ 78
est écrit comme dépassement assumé d'une cible ~72 révisée
explicitement, jamais dépassée en silence. La formule v2
« 38 + A–D 12 + export/QA 12 + publication 7 + F ≤ 3 ≈ 69–72 » est
abandonnée : elle omet normalisation, H et K. Le calcul BDE
50 + 19 + 1 (`share_link_create`) = 70 est supersédé sous
l'hypothèse de base (F = +0 par P1-4 = A ; normalisation +1 et
H +2 entrent) : supersession dite, totaux non juxtaposés.

Deltas par vague/lot (candidats §5.7, aucun nom gelé) :

| Ajout | Delta | Cumul depuis 38 | Lead |
|---|---:|---:|---|
| Base actuelle | — | 38 | Registre, à re-mesurer sur `tools/list` |
| A (`text_update`, `clip_speed_set`) | +2 | 40 | A |
| B (3 read, 2 write/plan ; `color_update` existant étendu en B0, hors delta) | **+5** | 45 | B |
| C (ducking, restauration, meters) | +3 | 48 | C |
| D (liste + application template unifiées) | **+2** | 50 | D |
| E export/rendu/jobs (9 noms §5.7) | +9 | 59 | E (E0–E2) |
| E publication (7 noms §5.7) | +7 | 66 | E4 |
| E QA (`qa_check` étape 5, `qa_file_check`, `qa_catalog_list` étape 6) | +3 | **69** | E3 |
| Normalisation bornée id 528, si outil nouveau | +1 | 70 | C |
| H (`captions_generate`, `voice_synthesize` candidats ; SRT/VTT par `export_interchange` étendu, +0) | **+2** | **72** | Captions/voix |
| I séparés (ou fusionné §5.5) | **≤ +4** | ≤ 76 | IA média |
| J collaboration `ui_only` (P1-9 = A) | **0** | ≤ 76 | Interface/connexion |
| K lectures si gelées | **≤ +2** | **≤ 78** | Interface/licences |
| F `share_link_create` sous P1-4 = A et P1-9 = A | **+0, fermé par décision** | ≤ 78 | F/J ; décision Nlox |

Le « 72 exactement » est conditionnel à quatre gels simultanés
(I hors cœur, K hors cœur, H = 2, normalisation = 1 outil du
cœur) : la fourchette des scénarios §5.5 fait foi, pas le seul 72.
Surface C réelle = **+4** avec la normalisation (ducking,
restauration, meters, normalisation) ; plan C à corriger par C
(§7.3).

### 5.2 Fantômes — hors cœur, hors V2 par défaut

Le cœur proposé vaut 72 exactement, sans marge : **aucun fantôme
n'entre dans le cœur.** Chaque fantôme ne s'enregistre que si le
gel l'affecte par écrit, auquel cas le total annoncé devient celui
de sa ligne, pas 78. Annoncer « ≤ 78 » en enregistrant un fantôme
est un échec de preuve.

| Fantôme (candidat) | Cœur ? | Étape si enregistré | Total local cumulé | Défaut | Lead |
|---|---|---|---:|---|---|
| `system_encoder_list` (fonctionnellement E2) | Hors cœur | 6 | ≤ 79 | Hors V2, non enregistré | E (surface), registre (affectation) |
| `system_capability_list` (« budgété à part », decisions-v3 P0-7) | Hors cœur | À geler | ≤ 79 si seul ; ≤ 80 si distinct du précédent | Hors V2 tant que son identité avec le précédent n'est pas prouvée au registre (même outil renommé ou deux outils) | Registre |
| `integration_account_list` (E4.2) | Hors cœur | 6 | ≤ 80 (avec un seul fantôme système) | Hors V2, non enregistré | E4, F consulté |
| `template_create` + `template_delete` | Hors cœur | Après les 6 rendus D prouvés | ≤ 82 (avec les deux précédents, un seul système) ; ≤ 83 si les deux noms système sont distincts | Hors V2 | D |
| `interchange_import` | Dans les 19 de E (déjà compté) | 6 | Inchangé (78) | Reste E2 ; déplacement écrit au gel | E2 |

**Divergence signalée** : decisions-v3 P0-7 compte « E strict 20 »
là où le plan compte E = 19 noms énumérés. L'écart d'1 outil n'est
expliqué dans aucune source relue. Défaut (§4) : E = 19 fait foi
jusqu'à ce que le registre nomme le 20e outil ou corrige le 19 ;
les deux formules ne coexistent pas dans la v3 finale.

### 5.3 Enveloppes — +8 ventilée, réconciliation écrite

Affectation **proposée au gel** (hypothèse à geler par le lead
registre, pas un fait) : A +2 dans +8 ; B +5, D +2, K ≤ +2 dans
+10 ; C +3, normalisation +1, H +2, I ≤ +4 dans +15. Grand livre
sans fantôme enregistré :

| Enveloppe | Consommée | Solde |
|---|---:|---:|
| +8 | A 2 | 6 |
| +10 | B 5 + D 2 + K 2 = 9 | 1 |
| +15 | C 3 + normalisation 1 + H 2 + I 4 = 10 | 5 |
| **Total** | **21** (= A–D 12 + normalisation 1 + H 2 + I 4 + K 2) | **12** |

Réconciliation unique à porter : **78 + 13 (collaboration, hors
cœur) + 12 (soldes) = 103**. La réconciliation esquissée par la QA
du plan (13 + 4 + 6 − 2 = 21, pas 25, soldes « fantômes
enregistrés » mélangés à la base 78 « sans fantôme ») ne doit pas
être recopiée.

Si les fantômes s'enregistrent, ils consomment les soldes et
l'enveloppe +10 casse : `system_*` 1 → solde +15 = 4 ;
`integration_account_list` 1 → solde +10 = 0 ;
`template_create/delete` 2 → +10 consommée 12 > 10, dépassement 2
(soldes totaux 8 ; 82 + 13 + 8 = 103, arithmétique tenue mais
enveloppe violée). La tension « 12 > 10 » est donc
**conditionnelle** à l'enregistrement des trois fantômes +10, pas
un fait de base ; le défaut hors V2 (§5.2) la résout sans replan
d'enveloppe. Si le gel affecte un fantôme +10, il nomme
simultanément l'outil différé ou hors V2 qui libère la place, ou
révise l'enveloppe explicitement. Même règle si A +2 était affecté
à +10 au lieu de +8 : tension 11 > 10 sans fantôme, à résoudre au
gel, pas présentée comme fait. Les libellés d'enveloppes HK et BDE
restent à harmoniser au gel ; l'affectation de B +5 à +10 est une
hypothèse d'affectation, pas un fait arithmétique.

### 5.4 Cumul chronologique

Le cumul 69 avant H du tableau §5.1 ne correspond à aucun état du
serveur. Chronologie à comparer à chaque recompte `tools/list` :

| Échéance | Ajouts | Total serveur |
|---|---|---:|
| Fin d'étape 5 | 38 + A–D 12 + H 2 + `qa_check` anticipé 1 + normalisation 1 | **54** |
| Étape 6, reste de E | +18 (19 − `qa_check` déjà atterri) | 72 |
| Étape 6, I puis K | + ≤ 4, + ≤ 2 | ≤ 76, puis ≤ 78 |
| Fantômes si gelés | §5.2 | 79 / 80 / ≤ 82 (≤ 83 cas distinct) |

Condition écrite : 54 suppose la normalisation livrée à l'étape 5
avec la vague C ; si elle glisse à l'étape 6, fin d'étape 5 = 53
et le cœur 72 n'est atteint qu'à l'étape 6. La v3 finale dit
laquelle des deux chronologies est gelée ; ce brouillon ne tranche
pas.

### 5.5 Scénarios chiffrés — delta, total, défaut, décideur

| Scénario | Cœur | Total local | Défaut / condition | Décideur |
|---|---:|---:|---|---|
| Base gelée (I séparés, K gelées, H 2, normalisation outil nouveau) | 72 | ≤ 78 | — | Gel registre |
| K lectures non gelées | 72 | ≤ 76 ; +10 consommée 7, solde 3 | **Défaut** : K = 0 tant que non gelées | Registre, lead interface |
| I fusionné (2 outils, §5.7) | 72 | ≤ 76 | Seulement si gelé ; défaut = I séparés ≤ 4 (compteur prudent) | Registre, lead IA média |
| H éclaté Kokoro/Pocket en 2 outils voix | 73 | ≤ 79 | Refusé par défaut (§6.5 : un outil, scope renforcé) ; si gelé, cœur révisé explicitement | Registre, lead captions/voix |
| Normalisation fusionnée dans un outil existant | 71 | ≤ 77 | Seulement si le gel nomme l'outil hôte et son scope d'écriture | Registre, lead C |
| Retrait de l'outil de comparaison LUT | 71 | ≤ 77 | Couverture B réécrite : 28 couverts + 467 optionnel + 15 hors vague (456 inclus) = 44 ; lead de réécriture : B | Coordinateur |
| P1-9 = B **et** P1-4 = B | 72 | ≤ 91 ; ≤ 92–94 selon `share_link_*` dans ou hors les 13 ; avec fantômes au maximum (82) : ≤ 95 si `share_link_*` dans les 13, ≤ 98 si hors | Jamais P1-9 = B seul sous P1-4 = A (live fermé, §6.4) ; replan F/J avant codage ; inclusion des `share_link_*` tranchée au gel, sinon divergence BDE 83 / v2 84–86 maintenue et dite | Nlox (P1-4, P1-9) |
| P1-11 = B | 72 | Non chiffré, aucun chiffre promis avant gel | Après signature + sandbox + licences seulement | Nlox |

### 5.6 Compteurs d'état

E, si P0-9 = A : 193 ids = 0 prouvées IA + 149 codées non
prouvées + 27 à créer + 12 moteur séparé + 5
matériel/cloud/licence ; par domaine 771–830 : 0/44/9/6/1 ;
831–890 : 0/46/8/4/2 ; 891–930 : 0/29/7/2/2 ; 1226–1258 :
0/30/3/0/0. H.264/HEVC/AV1 (771–773) « prouvés **moteur**, pas
IA », 819 rétrogradé. Re-promotion seulement sur preuve IA bout en
bout (E0/E7). Lead : E ; décision P0-9 : Nlox. Compteur matrice
global : 23 → 16 provisoires dont 6 à re-prouver (§2).

### 5.7 Noms candidats — aucun gelé, divergences signalées

Convention rappelée par decisions-v3 P0-7 (**recommandation, non
tranchée**) : plate `yourcut.<objet>[_<qualificatif>]_<verbe>`,
verbe fermé, `_plan` banni, `_restore` réservé aux archives, alias
jamais exposés au MCP, une valeur = un argument `enum`. Tout
candidat violant la convention gelée est renommé au gel, le
compteur ne bouge pas. Lead du gel : registre (§7.1) ; chaque
vague propose ses noms. Préfixe `yourcut.` partout, y compris
`yourcut.job_status` / `yourcut.job_cancel` (existants, hors
delta).

Candidats manquants dans le plan, proposés par le plan de
corrections (étiquetés, non gelés) :

| Surface | Candidat proposé | Lead | Note |
|---|---|---|---|
| Normalisation bornée, id 528 | `yourcut.audio_loudness_normalize_create` (alternative si le verbe fermé l'exige : `yourcut.audio_normalize_apply`) | C | Écriture bornée séparée de la mesure `qa_check(kind=loudness)` (E) ; surface C = +4 |
| Meters (C) | `yourcut.audio_meter_list` | C | Remplace la forme interdite du tableau de renommage ci-dessous |
| Ducking (C) | `yourcut.audio_ducking_create` ; le plan proposait le type `audio_duck_apply` | C | Un seul des deux au gel ; forme nue interdite (tableau ci-dessous) |
| Restauration dialogue (C) | `yourcut.audio_dialogue_restore_create` | C | `_restore` ici est un qualificatif, pas le verbe archive : à confirmer au gel contre la restriction du verbe |
| I séparés (≤ 4) | `yourcut.media_translation_create` (I1), `yourcut.media_stock_search` (I2, avant `licence_record`), `yourcut.media_background_create` (I3, `kind=remove/replace/generate`), `yourcut.media_upscale_create` (I4) | IA média | Aucun nom I n'existait dans les sources |
| I fusionné (2) | `yourcut.media_ai_create(kind=…)` + `yourcut.media_ai_apply` | IA média | Remplace la forme du plan violant « `_plan` banni » (tableau ci-dessous) ; l'outil apply, sans nom dans le plan, est nommé ici |
| H (2) | `yourcut.captions_generate`, `yourcut.voice_synthesize` | Captions/voix | Scope §6.5 ; SRT/VTT par `export_interchange` étendu, +0, lead §7.2 |
| K (≤ 2) | `marketplace_item_list`, `plugin_list` | Interface/licences | Read, hors cœur ; aucun `*_install` côté IA avant signature + sandbox + licences |

Les 7 noms publication, énumérés (lead E4, classification §6.5) :
`publish_create`, `publish_list`, `publish_metric_get` (singulier,
decisions-v3 ; le plan/BDE écrivaient la forme plurielle du tableau
de divergence ci-dessous : une seule forme au gel, l'autre devient
forme interdite), `publish_update`, `publish_cancel`,
`publish_metadata_generate`, `thumbnail_generate`.

Surface E 19 affectée aux lots : E0/E2 `export_preview` ; E1
`render_estimate_size`, `render_estimate_time` (ETA = champ
`eta_ms` de `yourcut.job_status`), `job_priority_set`,
`render_batch_create` ; E2 `preset_list`, `preset_create`,
`preset_delete` (presets immuables : modifier = créer une version,
pas d'`update`), `interchange_import` ; E4 les 7 noms publication
ci-dessus ; E3 `qa_check` (anticipé §3.4), `qa_file_check`,
`qa_catalog_list`. Hors delta : `render_create` sort de
`_NOT_WIRED` en E7, `yourcut.job_status/cancel`, `qa_report`
resserré au rapport stocké.

**Divergences de noms plan (BDE) vs decisions-v3 P0-7 — arbitrage
P0-7, aucun jeu choisi ici.** Défaut : aucun enregistrement tant
que P0-7 n'a pas gelé un jeu unique ; les deux jeux sont cités
comme candidats en conflit, pas comme acquis. Delta compteur nul
dans les deux jeux (B +5, C +3/+4, D +2 inchangés).

| Surface | Plan (BDE) | decisions-v3 P0-7 |
|---|---|---|
| Scopes couleur | `scope_probe(kind=…)` | `color_scope_list` |
| Comparaison LUT | `lut_probe(asset_ids=[…])` | `lut_diff_get` |
| Match couleur | `color_match_apply` | `color_match_apply` (accord) |
| Meters / ducking / restauration | candidats ci-dessus | `audio_meter_list`, `audio_ducking_create`, `audio_dialogue_restore_create` |
| Templates | `template_list` + `template_apply` unifié | `template_list` + `template_render_create` |
| Système | `system_encoder_list` | `system_capability_list` (§5.2, identité à prouver) |
| Publication métriques | `publish_metrics_get` | `publish_metric_get` |

Schéma template unifié conservé quel que soit le nom gelé : un seul
outil d'application, `kind` dérivé renvoyé par `template_list`
(intro/outro/workflow/broadcast/genre, source 6 Quantum + 8
moteur, props bornées), contrat P0 de D tel quel (`template_id`,
props/format/fps/durée/reduced_motion/input_asset_id bornés, jamais
chemin/URL/police/couleur libres), `genre_profile_*` = templates
`kind=genre` ; sortie asset hôte insérable comme clip, pas
d'insertion timeline implicite ; dépendance jobs §6.5 ; refus
preset/template hostile à l'import (ids inconnus, params hors
bornes, taille : refus typés, lot annulé en entier).

Renommages et formes interdites — **ce tableau est le seul endroit
où ces formes apparaissent**, hors liste d'interdits §12 :

| Forme interdite / ancienne | Forme candidate |
|---|---|
| `scope_read` | outil scopes couleur du tableau de divergence |
| `lut_compare` | outil de comparaison LUT du tableau de divergence |
| `color_match_shots` | `color_match_apply` |
| `template_catalog` | `template_list` |
| `template_render` | outil d'application template du tableau de divergence |
| `audio_meters_read` | `audio_meter_list` |
| `audio_ducking` (nu, sans verbe) | candidat ducking ci-dessus |
| `media_ai_plan_create` | `media_ai_create(kind=…)` + `media_ai_apply` |
| `job_status` / `job_cancel` sans préfixe | `yourcut.job_status` / `yourcut.job_cancel` |
| kinds d'opération internes présentés comme outils (ex. `effect.set_params`, `reorder`, `set_enabled`) | kinds internes, pas des outils MCP |
| forme écartée de chaque paire du tableau de divergence | forme gelée unique, l'autre devient interdite |

Conformes intouchés : `lut_list`, `lut_apply`, `color_update`,
`effect_catalog`, `effect_add`, `effect_update`, `render_create`.
Autre divergence signalée : noms hérités gelés 7 (decisions-v2) vs
15 signalés par le prototype (plan-gel, via decisions-v3) — une
seule liste doit faire foi au gel, non tranchée ici.

Preuve noms étendue (§12) : ce document ne cite comme noms nouveaux
que les candidats étiquetés ci-dessus, **H, I et K compris** ;
formes interdites absentes hors ce tableau et §12 ; contrôle
anti-doublon du registre vert sur la matrice entière avant tout
enregistrement.

## 6. Dépendances, `pair_hash`, lots, scopes

### 6.1 Flottants/hash — règle commune préalable

Préalable à B0 et D étape 4 : quantification par type logique
(milli-entiers par défaut, exceptions listées au gel), encodage
canonique dans le hash de plan (même valeur = même hash en A, B,
D), migration explicite des plans approuvés (`intensity`/`gain_db`
historiques), refus typés NaN/infini/hors bornes/perte de
précision. Preuve croisée : B `color_update` vs D
`effect_add/update`, même encodage hashé. Leads §7.2 : règle
commune = coordinateur ; inventaire des exceptions parmi les
3 283 paramètres = D (B valide le hash, A aligné) ; correction du
plan A (keyframes alignés) = A, avant codage B0/D.

### 6.2 Ordre couleur/effets/export et ordres de lots

Ordre canonique écrit dans B, D, E et ici : **source → pile
d'effets D (comp hôte par clip) → couleur B (Lumetri timeline) →
mesure scopes → export E**. La mesure scopes se fait après D+B ;
E0 prouve au moins une route sur montage réel avec effets D +
couleur B ; preuve frame exportée E vs aperçu/mesure B, écart borné
écrit. Double route couleur : défaut §4 (kind `color` déprécié
vers `color_update`). B1 peut partir tôt après gel des noms, B0
avant toute écriture B2/B3 ; B1 parti tôt = re-preuve obligatoire
après D dans l'ordre canonique, coût de la mesure scopes mesuré sur
séquence lourde. Preuve E0 locale ≠ branchement `render_create`
(E7) ; store E1 re-prouvé sur les mêmes routes.

### 6.3 `pair_hash`

`pair_hash` obligatoire dès que l'approbation repose sur un diff
visuel : **B2 LUT rangé côté obligatoire** (effet visuel, une
mesure de scope ne montre pas un décalage couleur) ;
transitions/texte/vitesse de A listés ; jamais optionnel pour
publish (`output_sha256` obligatoire). Leads : B, A ; coordinateur
pour le tableau. Aucune option « mesure seule » sans distinction
B1/B2.

### 6.4 Lots H–K — sorties, J redéfinie sous live fermé

Gabarit de sortie commun à tous les lots : surface réelle que Nlox
verra, bout en bout local plan → approbation hash exact
(`pair_hash` si visuel) → apply/job → relecture → undo exact,
idempotence rejouée, refus typés démontrés un par un, compteur
recompté comparé à la ligne gelée, licences/provenance affichées
avec captures, non-vérifié explicite. Porte HK §7.2 : §0.

| Lot | Contenu et sortie | Correction portée | Lead |
|---|---|---|---|
| H1 transcription + captions, étape 5 après étape 4 | Adaptateur faster-whisper par `asset_id` + `asset_sha256`, modèles fermés, `word_timestamps` obligatoire, document `yourcut.words/1` validé (source provisoire refusée, clés `path/url/token/secret` refusées), `captions_generate` candidat (alignement ≥ 0,55, chunk 2–3 mots), zone sûre Shorts (71,5 %, 3,2 %, encre ≤ 68 % au pic 1,06, zéro warning), ASS échappé, burn-in FFmpeg confiné G1, SRT/VTT assainis ; sortie sur média réel FR, frames extraites, refus typés, idempotence après redémarrage | H +2 dans le cœur proposé ; langue P1-3/`fr_BE` rattachée (lead interface) ; migration lane SoundCraft `{enabled, language}` → `TranscriptionSettings` typé, ancienne coquille relue ou refus typé ; extension SRT/VTT lead H1 (§6.5) | Captions/voix |
| H2 Kokoro, étape 5 sans attendre G3 | Voix prédéfinies fermées, tout champ de clonage refusé `cloning_forbidden`, `ai_disclosure: true`, QA −16 LUFS ±1 / TP ≤ −1 dBTP fail-closed, mix −14 LUFS ±1 ; sortie écoute humaine datée + mesures jointes | Mesure via `qa_check(kind=loudness)` lead E anticipée étape 5 ; normalisation écriture bornée séparée lead C ; 26 tests purs = indice, pas preuve | Captions/voix ; mesure E/C |
| H3 Pocket clonage, étape 5 après étape 3 + D6 | Entrée double sans raccourci : consentement v3 seul, ré-attestation M1, gate captions alignée v3 avec empreinte audio unique, 27 cas G3 (rapportés, §2), v1/v2 refusés partout ; D6 bloque l'usage réel, pas le code ; vérification cryptographique `engines/voice/consent.py`, portée exacte, zéro repli silencieux ; refus prouvés un par un | Valideur D6 nommé (§7.2) ; état « clonage fermé » si D6 non validé ; plan B identité device fermé par défaut (§3.3d) | Captions/voix ; D6 programme P0-6 |
| I0 licences, étape 6, préparation lecture dès étape 0 | Un moteur par fonction d'abord, fiche licence datée sur source officielle, code et poids = deux licences séparées, NLLB et B-roll CC-BY-NC écartés par défaut (vidéos monétisées), restrictions affichées avant téléchargement, LibreTranslate AGPL processus séparé seulement ; sortie par moteur, pas globale | Aucun téléchargement avant I0 du moteur ; exception NC = décision Nlox consignée | IA média ; P0-6 |
| I1–I4, étape 6 | I1 traduction mêmes ids/timecodes, avertissement > 25 car./s ; I2 `licence_record` avant insertion, attributions CC-BY à l'export ; I3 modes fermés `remove`/`replace`/`generate` avec `seed` obligatoire ; I4 facteurs ×1,5/×2/×4, plafond 7680 px ; processus séparés, approbation sur `job_hash` exact, `pair_hash` visuel, sortie `asset_id` + provenance, undo exact | Nombre exact au gel (≤ +4 séparés par défaut, ou 2 fusionnés §5.5) ; hors cœur ; sans I0, la fonction reste un contrat | IA média |
| J collaboration `ui_only`, étape 6 | Sortie redéfinie ci-dessous ; compteur +0 | Live fermé par décision sous P1-4 = A ; P1-9 = B seulement avec P1-4 = B (§5.5) | Interface/connexion ; décisions Nlox |
| K marketplace `ui_only`, étape 6 | Lectures ≤ +2 si gelées (défaut K = 0), installation humaine UI uniquement, aucun `*_install` côté IA avant signature + sandbox + licences ; sortie plugin/template réel installé puis utilisé, refus d'artefact non signé/altéré, désinstallation prouvée par listing | Lectures hors cœur, enveloppe +10 §5.3 ; P1-11 = B seulement après modèle de confiance | Interface/licences |

**Sortie J sous live fermé** (corrections §4 ; la formule
« 2 appareils réels, révocation sans oracle » reprise de HK est
incompatible avec P1-4 = A et ne réapparaît que dans le scénario
P1-4 = B + P1-9 = B avec replan) :

- **État visible** : interface collaboration construite (présence,
  commentaires, rôles, verrous, revues) avec état « live fermé par
  décision (P1-4 = A, hypothèse non tranchée) » affiché dans l'UI,
  pas « conditionnel », pas « bientôt ».
- **Compteur prouvé** : aucun `collab_*`/`comment_*`/`share_link_*`
  enregistré, vérifié sur `tools/list` réel à l'atterrissage étape
  6 (J = +0).
- **Preuve locale, 1 appareil réel** : parcours UI local complet
  sur l'appareil réel de Nlox, captures clair/sombre multi-écrans,
  projets locaux intacts après le parcours. Un second profil local
  peut simuler un second participant, étiqueté « simulation locale,
  pas une session live » ; il ne vaut pas preuve 2 appareils.
- **Révocation locale** : révocation totale = retour local prouvé
  sur données locales (sessions locales effacées, aucun oracle de
  présence/révocation exposé, refus typés), sans prétendre tester
  des sessions serveur qui n'existent pas sous P1-4 = A.
- **Non promis** : présence réelle, commentaires partagés, liens
  partagés, synchronisation.

### 6.5 Scopes — classification de tous les noms nouveaux

Lead classification : registre (§7.1), **avant tout code
`scopes.py`**. Critère commun : **envoi externe, visibilité
publique ou destruction = approbation renforcée** ; production de
fichier interne = write/plan + job journalisé ; lecture = read.
Tout nom nouveau sans ligne de classification ne s'enregistre pas.
Noms ci-dessous = candidats §5.7, paires en conflit citées comme
telles.

| Groupe | Noms candidats | Scope |
|---|---|---|
| A +2 | `text_update`, `clip_speed_set` | Write/plan, `pair_hash` visuel |
| B +5 read | outil scopes couleur, `lut_list`, outil de comparaison LUT | Read |
| B write | `lut_apply`, `color_match_apply` | Write/plan, `pair_hash` (B2 LUT obligatoire) |
| C +4 | `audio_meter_list` read ; `audio_ducking_create`, `audio_dialogue_restore_create`, normalisation (§5.7) | Write/plan |
| D +2 | `template_list` read ; outil d'application template | Write/plan + job journalisé, refus preset/template hostile typés |
| D fantômes | `template_create` write/plan ; `template_delete` | **Renforcée** (destruction), hors V2 par défaut |
| E export/jobs 9 | `export_preview`, `render_estimate_size`, `render_estimate_time`, `preset_list` read ; `job_priority_set`, `render_batch_create`, `preset_create`, `interchange_import` write/plan ; `preset_delete` | **Renforcée** (destruction) pour `preset_delete` |
| E publication 7 | `publish_list`, `publish_metric_get` read ; `publish_metadata_generate`, `thumbnail_generate` write/plan (renforcée si envoi externe de contenu) ; `publish_create`, `publish_update`, `publish_cancel` | **Renforcée** : `publish_update` peut passer en public, classé comme tel, pas seulement create/cancel |
| E QA 3 | `qa_check`, `qa_file_check`, `qa_catalog_list` | Read (mesure seule ; la normalisation qui écrit est l'outil C) |
| H +2 | `captions_generate` write/plan ; `voice_synthesize` | Ci-dessous |
| I ≤ 4 | Candidats §5.7 | Write/plan + job, approbation sur `job_hash` exact, `pair_hash` visuel ; `media_stock_search` read, insertion seulement après `licence_record` |
| K ≤ 2 | `marketplace_item_list`, `plugin_list` | Read, hors cœur ; aucun `*_install` côté IA avant signature + sandbox + licences |
| Fantômes | `system_*`, `integration_account_list` | Read, hors cœur, hors V2 par défaut |
| Existants étendus | `color_update`, `export_interchange` (SRT/VTT), `render_create` | Scope inchangé ou exception héritée écrite : si `render_create` reste renforcée, exception nommée, pas la règle ; chemin interne LUT jamais ressorti dans `lut_list` ni les erreurs, refus testé |

**`voice_synthesize`, scope par moteur** : la classification
`scopes.py` est par outil, pas par argument `engine=` (Kokoro H2
clonage refusé, Pocket H3 clonage consenti, même outil). **Défaut :
outil entier en approbation renforcée** tant qu'un scope par
argument n'est pas prouvé par test. Dans tous les cas, côté serveur
et avant création de job : `engine=pocket` exige consentement v3 +
D6 validé + état clonage ouvert, refus typé sinon ;
`engine=kokoro` refuse tout champ de clonage
(`cloning_forbidden`) ; plan B identité device : H3 fermé (§3.3d).
Lead : captions/voix, classification gelée par le registre. Le
scénario H éclaté (§5.5, cœur 73) seulement si ce défaut bloque H2
en pratique, cœur alors révisé explicitement.

**Outils à `kind=`** (`media_ai_create(kind=…)`, outil scopes
couleur, `qa_check(kind=…)`) : liste des kinds fermée au gel,
chaque kind hérite du scope le plus strict de l'outil, tout kind
inconnu refusé typé. Gamut id 467 : défaut §4.

**Tranches et extensions** : `qa_check` §3.4 (schéma gelé étape 5,
leads des seuils §7.2, extension étape 6 = nouveau gel) ;
`export_interchange` étendu SRT/VTT (+0) : lead H1, livré étape 5
pour la sortie H1 sans attendre la route export E étape 6,
assainissement SRT/VTT prouvé étape 5, re-prouvé sur la route
E0/E7 étape 6 ; outil d'application template sur jobs : job du
socle persistant E1/C0 étape 4 (idempotence, annulation, reprise ou
échec propre, `pair_hash`), asset succès seulement après
`validate_render_result`, jamais de partiel publié, synchrone borné
seulement si mesuré.

**`ai_tool` id 453 : un seul nom**, `asset_import`, avec champ
discriminant séparé (type d'asset, ex. LUT) ; `lut_list` est
l'outil read B déjà compté dans B +5 et ne couvre pas l'id 453.
Règle générale : chaque lot renomme les `ai_tool` de ses ids vers le
nom canonique gelé **avant** tout changement de statut ; `ai_tool`
= nom nu seul, discriminants en champs séparés, alias jamais
exposés au MCP ; anti-doublon vert sur la matrice (zéro `ai_tool`
sans outil gelé ou existant, zéro outil gelé sans id ou hors-vague
explicite). Tables : B ids 449–475 (453 ci-dessus ; 468–471 outil
scopes ; 467 §4 ; 474 `color_update` ; 457–459
`color_match_apply` ; 452/455 `lut_apply`) ; D seuls les 2 noms
template en matrice ; E chaque nom entre en matrice au lot qui le
prouve.

## 7. Propriétaires — leads uniques, échéances, journal

Lead général : coordinateur. Un lead par ligne ; les contributeurs
ne sont pas co-propriétaires.

### 7.1 Tenant du registre

**Lead registre = coordinateur** (rôle unique, nommé avant
l'écriture de la v3 finale) : tient le registre P0-7, gèle les noms
et les enveloppes, affecte les fantômes, arbitre la double route
couleur, classe les scopes (§6.5), peut refuser un nom ou un
enregistrement. Les vagues proposent, le lead registre gèle ou
refuse par écrit. « Registre P0-7 » seul n'est plus cité comme
propriétaire.

### 7.2 Leads uniques des doubles propriétaires

| Sujet | Lead unique | Contributeurs | Preuve |
|---|---|---|---|
| P0-8 OAuth (pré-enregistrement, PKCE, tokens au coffre, révocation prouvée) | Connexion | G | Critère de sortie étape 2 fermé ou état disjonctif |
| P1-6 PWA appareils réels | Interface | F7/F8 (preuves) | Critère appareils réels nommé, captures |
| P1-3 langue `fr_BE` | Interface | H1 (langue captions) | Preuve `fr_BE` exécutée, pas seulement affectée |
| Migration `asset_id` projets existants (étape 4) | Socle assets | Coordinateur (arbitrage), B2/C2/C3/H/I consommateurs | Ligne migration + rollback ou refus typé (§8) |
| Flottants/hash : règle commune | Coordinateur | B, D, A aligné | Même valeur = même hash A/B/D, preuve croisée §6.1 |
| Flottants : inventaire des exceptions (3 283 paramètres) | D | B (validation hash), A | Liste d'exceptions au gel, refus testés |
| Correction du plan A (keyframes alignés) | A | Coordinateur | Plan A corrigé avant codage B0/D |
| Correction du plan C (surface +4, noms §5.7) | C | Registre | Plan C corrigé, noms candidats étiquetés |
| `qa_check` implémentation et tranche anticipée | E | C, H consommateurs | §3.4 |
| Seuils loudness | Captions/voix (H) voix, C audio | E implémente, ne change pas seul | §3.4 |
| Extension `export_interchange` SRT/VTT | H1 (captions) | E (route export prouvée étape 6) | §6.5 |
| Valideur juridique D6 | Programme P0-6, nommé par le coordinateur | Captions/voix | Nom ou rôle en étape 3, état « clonage fermé » sinon |
| Oracles G2/G3 : source citée ou étiquette « rapportés » | G | Coordinateur | Source à côté de chaque oracle (§2) |
| Sortie J (preuve) / texte v3 | Interface/connexion / coordinateur | — | §6.4 |
| Compteurs (calcul, texte) / gel | Coordinateur / lead registre | — | §5 |

### 7.3 Supersessions — fichier source, lead, échéance

La v3 finale ne recopiera ni la formule conditionnelle F5 de HK ni
le total 70 de BDE ; les fichiers sources eux-mêmes sont corrigés,
pas renvoyés à « quand son propriétaire le révisera ». Défaut si
l'échéance glisse : bandeau daté en tête du fichier « supersédé sur
<point> par <document>, ne pas appliquer » posé par le lead.

| Fichier à corriger | Lead | Échéance |
|---|---|---|
| `plan-lots-hk.md` (formule F5 conditionnelle, sortie J 2 appareils) | Interface/connexion | Avant la sortie d'étape 0, ou bandeau dès l'écriture v3 finale |
| `plan-corrections-bde.md` (total 70 supersédé, tension +10 conditionnelle §5.3) | Coordinateur (intégration), B/D/E leurs sections | Idem |
| Plan C (surface +4, noms) | C | Avant le gel des noms C |
| `decisions-nlox-v2.md` (définition ~72, cible ~102) | Coordinateur, après décision P0-7 de Nlox | À la décision, avant tout enregistrement |
| Plans de vague B/D/E (ligne de gel en tête, compteurs +5/+2/19) | B, D, E respectivement | Étape 0 |

### 7.4 Journal, empreintes, relecture indépendante

- Journal : `docs/catalogue/journal-ecriture-v3.md` (à créer par
  l'auteur-coordinateur ; **hors de la présente tâche**, non créé
  ici), une ligne par section écrite : date, section, corrections
  portées, empreintes des sources. Un seul auteur ; un agent à la
  fois par fichier partagé.
- Empreintes des sources figées au début de l'écriture (format :
  tableau en tête de ce brouillon) et revérifiées avant la
  relecture finale : si une source a bougé, compteurs/noms portés
  depuis cette source sont recomptés, pas supposés inchangés.
- Relecture adversariale finale : relecteur **distinct de
  l'auteur**, nommé par le coordinateur avant l'écriture (rôle
  critic), grille = QA v2 §5 + BDE §8 + HK §7–§8 + plan §0 et §3 +
  les 6 priorités du plan de corrections. Porte HK §7.2 portée en
  §0.

## 8. Migrations — rollback ou fail-closed dit tel quel

| Migration | Contenu | Rollback / refus |
|---|---|---|
| M1 | Ré-attestation consentement voix v2→v3, sans retour v2 silencieux | Refus v1/v2 partout ; clonage fermé si D6 non validé |
| M2 | Store jobs étape 4 (prérequis, non refait dans H–K) | Idempotence, annulation, reprise ou échec propre |
| M5 | Renommages registre étape 0 (prérequis) | Alias jamais exposés au MCP, supprimés après réécriture mécanique vérifiée par diff |
| `asset_id` projets existants (étape 4, ajoutée à M1–M5) | Chemins actuels → assets confinés, bundle ancien relu ou refus typé | Rollback ou refus typé ; lead socle assets (§7.2) |
| H1 lane transcription | `{enabled, language}` → `TranscriptionSettings` typé | Ancienne coquille relue ou refus typé |
| I0 `licence_verified` | False→True par moteur | Retour à False re-bloque sans casser les assets produits |
| J révocation totale | Retour local (§6.4) | Sessions locales effacées, aucun oracle exposé |
| K désinstallation | Désinstallation propre | Aucun fichier partiel, prouvée par listing |
| Plans approuvés (flottants) | Migration explicite `intensity`/`gain_db` historiques (§6.1) | Refus typés hors bornes/perte de précision |

M3/M4 : conservées de la v2 avec l'honnêteté M1 (détail non relu
ici, §11) ; aucune migration nouvelle sans lead ni refus écrit.

## 9. Reste honnête — par vague et par lot

États fermés par décision visibles partout où le lot est promis,
sous hypothèse tout-en-A non tranchée : **F5 live, lien partagé et
`share_link_create` fermés par décision (P1-4 = A)** ; **J live
fermé par décision**, sortie locale §6.4 seulement ; **clonage
fermé** si D6 non validé ; **distribution fermée** si E6 non fermé ;
**plan B inactif et non promis** tant que l'enrôlement (§3.3b)
n'est pas écrit. Partition F 7/12/12/7/9/16/7/15 = 85 conservée.
Compteurs d'état sans sur-vente : §2, §5.6 (16 provisoires dont 6 ;
E 0 prouvée IA si P0-9 = A ; oracles rapportés). Fantômes hors V2
par défaut (§5.2) : aucun total ≤ 78 promis si un fantôme
s'enregistre. Noms tous candidats (§5.7) : rien n'est gelé, rien
n'est enregistré. Décisions : 20 en attente de Nlox (§0.1).

## 10. Critic-loop — risques de promesse et parades

- F5/liens annoncés alors que fermés par décision → état visible
  UI + §3.5/§6.4/§9, catégorie « fermé par décision » jamais
  comptée comme preuve fonctionnelle.
- « Cœur 72, total ≤ 78 » exact sous quatre gels simultanés, faux
  dès qu'un fantôme s'enregistre (79 à 82, voire 83) → totaux par
  ligne gelée §5.2, recompte `tools/list` à chaque atterrissage,
  preuve §12 incluant les fantômes.
- Sortie J « 2 appareils » alors que le live est fermé, ou étape 6
  bloquée sur une preuve impossible → sortie locale 1 appareil
  §6.4, simulation étiquetée.
- Plan B promis à l'étape 2, découvert inutilisable à l'étape 7 →
  défauts a–e §3.3, b non écrit = inactif et non promis, P0-3 = B
  répété au moment du choix.
- H3 ouvert trop tôt → consentement v3 + D6 + état clonage ouvert
  côté serveur avant job, scope renforcé par défaut §6.5, plan B
  fermé.
- Licence NC / moteur I sans I0 → écartés par défaut, exception =
  décision Nlox consignée, aucun téléchargement avant I0.
- Compteur silencieux / noms non gelés cités → candidats étiquetés
  H/I/K compris, formes interdites §5.7, anti-doublon avant
  enregistrement.
- J/K présentés fonctionnels → `ui_only` dit, compteur +0 / K = 0
  par défaut, non-promis listés §6.4.
- Preuve en tests purs → gabarit de sortie surface réelle §6.4 ;
  tests purs = indice.
- G2b absent tard / approbation supposée → porte HK §7.2 écrite
  §0, critère P0-8 étape 2, re-approbation fail-closed §3.3c.
- Divergence de noms/compteurs tranchée en silence → divergences
  signalées §5.1/§5.2/§5.7, défaut gel, décideur Nlox P0-7.

## 11. Non vérifié par ce brouillon (explicite)

Lecture documentaire des quatre sources en tête uniquement. Non
relus : `qa-synthese-v2.md`, `plan-corrections-bde.md`,
`plan-lots-hk.md`, `synthese-integration-v2.md`,
`decisions-nlox-v2.md`, `plan-registre-outils.md`,
`plan-gel-noms-outils.md`, intégrations A–G, contrats H/I — leurs
chiffres et noms cités via les sources sont vérifiés en
arithmétique interne seulement (§5.1, §5.3–§5.5 recomptés), pas à
la source. Aucun code, test, binaire, serveur, média, licence ou
appareil exercé ; aucune décision P0/P1 prise ; aucun nom gelé ;
aucun outil enregistré. Les candidats de noms (§5.7), défauts
d'arbitrage (§4), affectations d'enveloppes (§5.3) et leads (§7)
sont des propositions reprises des sources pour le coordinateur et,
pour les P0/P1, pour Nlox — pas des décisions. Sur l'appareil
réel, rien n'est prouvé par ce brouillon : recompte `tools/list` à
chaque atterrissage, binaires release étape 1, export E0 sur
montage D+B, coût de la mesure scopes mesuré, média réel H/I,
parcours J local, preuve `fr_BE`, captures PWA appareils réels
restent les preuves qui ferment les étapes. Journal d'écriture
(§7.4) non créé par cette tâche ; relecteur distinct non nommé ici
(à nommer par le coordinateur avant l'écriture finale) ;
supersessions des fichiers sources (§7.3) non appliquées par cette
tâche, zone exclusive respectée.

## 12. Preuve de fermeture étendue — état de ce brouillon

Remplace la preuve §7 du plan (plus étroite que le plan). La v3
finale est fermée comme document quand, preuves à l'appui, chaque
ligne ci-dessous est cochée avec sa preuve. **Ce brouillon ne
coche aucune ligne comme fermée** : il porte le texte et signale
ce qui reste à prouver ou à trancher.

- [ ] Table de traçabilité couvrant plan §0–§6 et plan de
  corrections §1–§6, chaque correction pointant vers sa section
  (§1 de ce brouillon : porté, à revérifier après écriture finale).
- [ ] Compteurs recomptés : base 50 / 69 / 72 / ≤ 78, chronologie
  54 fin d'étape 5 (ou 53 dit et gelé), fantômes 79/80/≤ 82
  (≤ 83 cas distinct) selon affectations gelées ou hors V2 écrits,
  grand livre §5.3 et réconciliation 78 + 13 + 12 = 103,
  scénarios §5.5 chacun avec delta, total, défaut, décideur
  (texte porté §5 ; gel et recompte `tools/list` restants).
- [ ] Noms : candidats §5.7 gelés ou étiquetés, H/I/K inclus,
  formes interdites absentes hors tableau de renommage §5.7 et
  cette liste — `scope_read`, `lut_compare`, `color_match_shots`,
  `template_catalog`, forme template écartée au gel,
  `audio_meters_read`, forme ducking nue, `media_ai_plan_create`,
  `job_status`/`job_cancel` sans préfixe `yourcut.`, kinds
  d'opération internes présentés comme outils, forme écartée de
  chaque paire en conflit — anti-doublon vert sur la matrice
  entière avant tout enregistrement.
- [ ] Arbitrages §4 : chacun tranché par son décideur ou défaut
  applicable écrit ; 20 décisions énumérées avec effet (§0.1) ;
  aucune décision de Nlox inventée.
- [ ] Sortie J §6.4 sous live fermé, catégorie « fermé par
  décision » aux étapes 5 et 6, aucune promesse 2 appareils sous
  P1-4 = A.
- [ ] Propriétaires §7 : lead registre nommé, leads uniques,
  fichiers sources corrigés ou bandeau de supersession, journal et
  empreintes figées, relecteur distinct de l'auteur, porte
  HK §7.2 écrite (§0).
- [ ] Scopes §6.5 : classification de tous les noms nouveaux avant
  `scopes.py`, `voice_synthesize` renforcée par défaut, tranches
  `qa_check`/`export_interchange` gelées avec leads.
- [ ] États fermés par décision et disjonctifs nommés partout où le
  lot est promis ; non-vérifié listé dans la v3 elle-même (§11).
- [ ] Divergences signalées et non tranchées en silence : définitions
  70 / 70→72 / 72 exact (§5.1), E = 19 ou 20 (§5.2), identité
  `system_*` (§5.2), paires de noms (§5.7), noms hérités 7 vs 15
  (§5.7), inclusion `share_link_*` dans les 13 (§5.5), libellés
  d'enveloppes (§5.3).

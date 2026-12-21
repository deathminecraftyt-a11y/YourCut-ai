# QA critique — `plan-synthese-v3.md` (critic-loop, lecture sources QA v2 / BDE / HK)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucune synthèse modifiée, aucun plan source modifié, aucun commit.**
Lecture documentaire uniquement : aucun code, test, binaire, serveur,
média ou appareil exercé. Méthode : skill `critic-loop` — passe
adversariale ciblée compteurs, arbitrages, propriétaires, puis
question « qu'est-ce qui échoue chez Nlox, sur son appareil réel ? ».

Sources relues intégralement, empreintes au moment de cette QA
(les compteurs bougent en parallèle, tout `docs/catalogue/` est non
suivi par git : sans ces empreintes, « les sources » ne désignent
rien de stable) :

| Fichier | SHA-256 |
|---|---|
| `plan-synthese-v3.md` (441 lignes, objet de cette QA) | `3fcb0850a670c1ae3c28cd4fbecd76fe9e2c7c7ad8aa192e4ad04c037a0a7896` |
| `qa-synthese-v2.md` | `010b883443b7af62b7f6bb5d2bb4add5304ae7ecad5b230d6087a76a237ac8cb` |
| `plan-corrections-bde.md` | `edb650b902f032572f516be4fe1e9cef821ae704b9adc98f616e32f6e62eea49` |
| `plan-lots-hk.md` | `e48a461cd9d66bc574729ca4c16609ded86c668d451030841e928972168e9f03` |

Non relus ici, comme le plan lui-même : `synthese-integration-v2.md`
au-delà de ce que QA v2/BDE/HK en rapportent, `decisions-nlox-v2.md`,
`plan-registre-outils.md`, intégrations A–G, contrats H/I. Leurs
chiffres (38 outils, deltas A/C, enveloppes, oracles) sont vérifiés
en arithmétique interne seulement, pas à la source.

## Verdict

**Conditionnel — plan d'écriture solide, mais ne pas écrire la v3
avant les 6 corrections prioritaires du §6, ou les traiter comme
bloquants écrits en §0/§5 de la v3.** La traçabilité est réelle :
les 5 corrections QA v2 §5, les réserves §2.4–2.5, les trous §3,
BDE §0–§8 et HK §1–§9 ont chacun une section de fermeture nommée
(§1 ci-dessous), et l'arithmétique de base est exacte (§2.1). Ce
qui reste n'est pas un refaire : ce sont des compteurs qui
débordent par les fantômes que le plan liste lui-même sans les
additionner au total de fermeture, une enveloppe maturité +8
jamais ventilée, des noms candidats promis mais absents
(normalisation, meters, restauration, apply I), des arbitrages
sans défaut ni propriétaire de décision, et une sortie J qui
exige 2 appareils réels alors que le même plan ferme le live par
décision.

## 1. Traçabilité — ce qui est fermé par le plan

| Source | État | Preuve dans le plan |
|---|---|---|
| QA v2 §5.1 R0/étape 1/étape 0 | Fermée | §1.1 : les 3 phrases exactes, second push explicite, preuve par recherche « dès G0 » |
| QA v2 §5.2 P1-4 = A ferme F5/J live | Fermée, réserve §4.2 | §1.2 + §0 règle non-A = replan ; état « fermé par décision » aux étapes 6, F, J, §9 |
| QA v2 §5.3 compteur ~72 | Partielle | §3.1–3.2 : formule complète, supersession BDE §1.3 dite ; mais fantômes/enveloppes §2.2 ci-dessous |
| QA v2 §5.4 sorties 1/5/6, disjonctions | Fermée | §1.4 : tests négatifs étape 1, H nommé étape 5, E4/E5/I/J/K/F étape 6, états nommés |
| QA v2 §5.5 plan B + `qa_check` | Partielle | §1.5 : points a–e listés, propriétaire E + tranche étape 5 ; défauts manquants §3 ci-dessous |
| QA v2 §2.4–2.5, trous §3 | Fermée sauf noms | §2 tableau complet : publish désambiguïsé, 16 provisoires dont 6, migration `asset_id`, D6 nommé, P1-5, `pair_hash` B2 obligatoire, P1-3/P0-8/P1-6 affectés |
| BDE §0–§8 | Fermée sauf classification | §4 tableau ligne à ligne : gel cité, B +5 / D +2, 5 noms canoniques, template unifié, surface E 19, flottants/hash, jobs D, ordre source → D → B → `scope_probe` → E, `ai_tool` fantômes, ordre §8 conservé |
| HK §1–§9 | Fermée sauf J et §7.2 | §5 tableau H1–H3/I0–I4/J/K, migrations, gabarit de sortie §8 HK repris, critic §9 HK en §6.10 du plan |
| Conservés v2 (QA §1/§3) | Écrits | §2 dernier paragraphe : ordre G4, E4 avant E5, `asset_import` fail-closed, 311 = 184 + 127, partition F = 85, M1–M5 |

Deux trous de traçabilité dans la preuve de fermeture du plan
lui-même (§7 du plan) :

- La table de traçabilité exigée ne couvre que les corrections
  « des §1, §2, §4, §5 » du plan : **§0 (règles d'écriture) et §3
  (compteurs et arbitrages, le cœur du plan) n'y figurent pas**.
  Une v3 peut donc fermer la preuve §7 sans avoir porté
  l'arbitrage ~72 ni la règle non-A = replan.
- HK §7.2 (H/I/J/K ne codent aucune surface supposant
  l'approbation authentifiée avant `test_agent_loop` vert) n'est
  repris nulle part : le plan cite `test_agent_loop` pour les 16
  provisoires (§2), pas comme porte de codage H–K. L'étape 5
  après l'étape 4 l'implique, l'implicite est exactement ce que
  R0 devait tuer.

## 2. Compteurs — arithmétique exacte, total de fermeture incomplet

### 2.1 Vérifié exact (recompté par script, pas recopié)

38 + 2 + 5 + 3 + 2 = 50 avant E ; E = 9 + 7 + 3 = 19 ;
50 + 19 = 69 ; 69 + 1 (normalisation) + 2 (H) = 72 ;
72 + 4 (I) + 2 (K) = 78 maximum ; définition decisions-v2
38 + 9 + 7 + 13 + 3 = 70 ; maturité 38 + 9 + 7 + 13 + 3 + 8 +
10 + 15 = 103 ; retrait `lut_probe` : A–D 49, cœur 71, total
≤ 77 ; P1-9 = B : 78 + 13 = 91 ; enveloppe +15 consommée
3 + 2 + 4 + 1 + 1 = 11, solde ≥ 4 ; enveloppe +10 consommée
5 + 2 + 2 + 2 + 1 = 12 > 10 ; E 193 = 149 + 27 + 12 + 5 et ses
4 domaines ; partition F 7/12/12/7/9/16/7/15 = 85 ;
311 = 184 + 127 ; 16 provisoires dont 6 (ids 135–139 = 5, + 585).

### 2.2 Les fantômes débordent le ≤ 78 sans entrer dans la fermeture

Le §3.3 du plan liste `system_encoder_list` (+1 → ≤ 79),
`integration_account_list` (+1 → ≤ 80) et
`template_create`/`template_delete` (+2 le jour où ils
s'enregistrent, cumul ≤ 82 avec les deux précédents) — mais la
preuve de fermeture §7 du plan n'exige que « 50, 69, 72, ≤ 78,
scénarios 71 / ≤ 91 ». Une v3 conforme à sa propre preuve peut
donc annoncer ≤ 78 en enregistrant 79 à 82 outils. Pire pour le
cœur : la définition proposée vaut **72 exactement, sans marge**,
et le plan ne dit pas si les fantômes sont dans le cœur ou hors
cœur. `system_encoder_list` est « budget système » (maturité
+15) mais fonctionnellement E2, enregistré à l'étape 6 : s'il
compte dans le total local de l'étape 6, le cœur ≤ 72 est
dépassé par l'outil même que le plan a repéré. Correction :
chaque fantôme reçoit cœur/hors-cœur, étape d'enregistrement et
total cumulé, et la preuve §7 exige 79/80/≤ 82 selon les
affectations gelées — ou les fantômes sont déclarés hors V2 par
écrit, pas seulement « à affecter au gel ».

### 2.3 Enveloppe +8 jamais ventilée

La cible ~103 contient un terme **+8** que ni §3.3 ni la preuve
§7 ne ventilent : quelle enveloppe, quelles vagues la
consomment, quel solde ? Le plan ventile +15 (solde ≥ 4 tenu)
et +10 (tension 12 > 10), puis s'arrête. Réconciliation
possible mais non écrite : écart maturité 103 − 78 = 25 =
collaboration 13 + solde +15 (4) + solde +8 si A +2 y loge (6)
+ dépassement +10 (−2). Tant que ce n'est pas écrit, « somme des
deltas = somme des enveloppes, recomptée » (plan §3.3, reprenant
BDE §5.2) est invérifiable : il manque un terme sur sept.
Même famille : l'affectation de B +5 à l'enveloppe +10 repose
sur BDE §1.3 (« tenir dans l'enveloppe +10 avec A/C ») alors que
HK met K dans un +10 au libellé différent et que C est compté
par HK dans le +15 : si les deux +10 ne sont pas la même
enveloppe, la tension 12 > 10 est un artefact d'addition ; si
A +2 y loge aussi, elle vaut 14 > 10. Le plan dit « libellés à
harmoniser » mais présente 12 > 10 comme un fait arithmétique :
c'est une hypothèse d'affectation à geler, propriétaire registre.

### 2.4 Cumul non chronologique, scénarios incomplets

Le tableau §3.1 cumule dans l'ordre A–D, E (étapes 6), puis
normalisation et H (étape 5) : le cumul 69 avant H ne correspond
à aucun état réel du serveur. Chronologie réelle sous le plan :
fin d'étape 5 = 38 + 12 (A–D) + 2 (H) + 1 (`qa_check` anticipé)
+ 1 (normalisation) = **54** ; étape 6 après le reste de E
(+18) = 72 ; I/K portent à ≤ 78. Sans cette ligne, le premier
recompte `tools/list` à l'atterrissage H (règle §0 du plan)
comparera 54 à un tableau qui affiche 69/72 et conclura à une
dérive imaginaire — ou pire, masquera une vraie. Scénarios non
chiffrés alors que le plan les ouvre : K lectures non gelées
(total ≤ 76, tension +10 retombe à 10 = 10), I fusionné
(`media_ai_plan_create` + apply = +2, total ≤ 76), H éclaté
Kokoro/Pocket en deux outils (cœur 73), normalisation fusionnée
dans un outil existant (cœur 71). Le « 72 exactement » est donc
conditionnel à quatre gels simultanés ; la v3 doit le dire ou
porter la fourchette.

### 2.5 P1-9 = B suppose P1-4 = B, non dit

Le scénario +13 (≤ 91, voire ≤ 92–94 selon `share_link_*`) est
chiffré sous l'hypothèse de base tout-en-A, donc P1-4 = A : pas
de cloud, live et `share_link_create` fermés par décision
(plan §1.2). Enregistrer 13 outils de collaboration dont le
live est fermé contredit §5 J du plan (« P1-9 = B seulement
après identité + approbation signée + cloud »). Le scénario
correct est P1-9 = B **et** P1-4 = B, avec replan des lots F/J
(règle §0 du plan) ; chiffré seul, il réémet la promesse que
QA v2 §2.3 corrigeait. L'inclusion des `share_link_*` dans les
13 reste en outre à trancher (le plan le dit) : sans elle, BDE
83 et v2 84–86 continuent de diverger, et ≤ 91–94 aussi.

## 3. Arbitrages — proposés, ouverts, ou sans défaut

| Arbitrage | État dans le plan | Manque |
|---|---|---|
| Définition ~72 (cœur A–D+E+norm+H, collab/I/K hors cœur) | Proposée, repli écrit si refusée | Propriétaire de décision ambigu « coordinateur/Nlox » ; qui aligne `decisions-nlox-v2.md` et le registre, dans quel fichier, avant quelle étape ? |
| R0 : G1/G4a/G2a en conception **ou** exception « dès G0 » bornée | Deux lectures laissées ouvertes (§1.1 point 2) | Le plan d'écriture ne tranche pas et ne donne ni critère ni échéance de choix : la v3 hérite de l'ambiguïté que QA v2 §2.1 dénonçait, en la nommant |
| Plan B points a–e | Listés ; défaut « fermé » proposé pour d (H3) seulement | a (périmètre des gestes, H/I jobs compris), b (clé d'appareil), c (plans en attente), e (rejeu/expiration) sans défaut : la preuve §7 « tranchés ou fermés par défaut » est inapplicable à b — un plan B actif sans enrôlement/révocation n'est pas « fermé par défaut », il est inutilisable ou dangereux |
| Retrait `lut_probe` | Chiffré (71 / ≤ 77) | Nouvelle partition de couverture non chiffrée : 456 hors vague ⇒ 28 couverts + 467 optionnel + 15 hors vague = 44, à écrire ; propriétaire de la réécriture (B) non nommé dans le scénario |
| Double route couleur (`effect_add` kind `color` vs `color_update`) | « Déprécié (recommandé) ou sémantique distincte » | Pas de défaut si le gel ne tranche pas ; B1 « peut partir tôt » mesure alors avant D, alors que l'ordre canonique exige `scope_probe` après D+B : re-preuve B1 après D non exigée |
| `interchange_import`, `template_create/delete`, `integration_account_list` | « À confirmer / à affecter au gel » | Aucun défaut, aucun propriétaire de l'affectation pour les deux premiers ; voir §2.2 |
| I fusionné ou séparés, K lectures gelées ou non | « Tranché au gel » | Compteur et noms dépendent du choix (§2.4, §4) ; propriétaire du gel non nommé (registre = qui ?) |
| Publish étape 7 = paquet préparé ou envoi direct | Question posée, critère exigé si direct | Pas de défaut proposé alors que P1-10 = A désigne déjà le paquet préparé : la v3 peut rouvrir l'envoi direct sans décision Nlox écrite |
| Décisions supposées §0 | Liste « au minimum » de 10 décisions | P0-5, P0-8, P1-3, P1-5, P1-6, P1-8, dont le plan dépend (§2), absents de la liste ; les 20 décisions ne sont ni énumérées ni déclarées sans effet compteur pour les autres |

## 4. Noms et surfaces — candidats promis, absents

Le plan reproche à juste titre « à geler » sans candidat
(QA v2 §3, `audio_ducking`), puis commet la même faute quatre
fois :

1. **Normalisation bornée (id 528)** : §1.5 dit « le nom est
   **proposé** au gel… candidat à valider au registre » — aucun
   nom candidat n'apparaît dans le plan. Propriétaire C nommé,
   nom absent.
2. **C +3** : « ducking, restauration, meters renommé §4 »
   (§3.1) ; §4 ne propose un candidat que pour le ducking
   (`audio_duck_apply`, « type »). `audio_meters_read` est
   « traité au même gel » sans candidat (type
   `audio_meters_probe` absent), l'outil de restauration n'a ni
   nom ni candidat. Et la normalisation propriétaire C porte la
   surface C à **+4**, pas +3 : le plan C à corriger et son
   propriétaire ne sont pas nommés (C est hors sources BDE/HK,
   c'est dit en §7, mais la correction à appliquer chez C doit
   quand même avoir un propriétaire).
3. **I** : candidat fusionné `media_ai_plan_create` « + apply »
   — l'outil apply n'a pas de nom ; option séparée : 4 noms
   absents. La preuve §7 « les noms §4 sont les seuls noms
   nouveaux cités » ne couvre ni H, ni I, ni K : une v3 peut
   citer des noms I/H/K non gelés sans violer sa preuve.
4. **E publication** : « les 7 `publish_*`/`thumbnail_generate` »
   (§4) abrège les 6 noms `publish_create/list/metrics_get/
   update/cancel/metadata_generate` de BDE §5.1. Une famille
   abrégée n'est pas contrôlable par l'anti-doublon que le plan
   exige en preuve.

Surfaces à scope indéterminé, même famille : `voice_synthesize`
unique pour Kokoro (H2, clonage refusé) et Pocket (H3,
clonage consenti) — la classification `scopes.py` est par outil,
pas par argument `engine=` : le plan ne dit pas si l'outil est
write/plan ou renforcé, ni comment un appel Pocket sans
consentement v3 + D6 est refusé au niveau scope et pas seulement
gate interne. Idem `media_ai_plan_create(kind=…)` et
`qa_check(kind=loudness)` anticipé étape 5 : schéma gelé dès
l'étape 5 (kinds, seuils −16/−14 LUFS, fail-closed) ou extension
étape 6 sans recompte ? Propriétaire des seuils entre E
(implémentation), C et H (consommateurs) non désigné.
`export_interchange` « existant étendu » +0 pour SRT/VTT H1 :
propriétaire de l'extension absent (H ? E ?), alors que la
sortie H1 étape 5 en dépend et que la route export E se prouve
à l'étape 6. Classification approbation renforcée (§4 du plan) :
le critère « envoi externe, visibilité publique ou destruction »
n'est appliqué qu'à `publish_create`/`publish_cancel` ;
`publish_update` (peut passer en public), `preset_delete`,
`template_delete` si affecté, `publish_metadata_generate`
tombent sous le critère sans être classés. Preuve à exiger :
tableau de classification de **tous** les noms nouveaux avant
`scopes.py`, pas des exemples.

`ai_tool` id 453 → `asset_import` + `lut_list` « selon le geste »
(BDE §7 repris §4 du plan) contredit la règle « `ai_tool` = nom
nu seul » du même paragraphe : deux outils pour un id, champ
discriminant non défini, l'anti-doublon ne peut pas le valider.
Id 467 gamut : `scope_probe(kind=…)` sans liste de kinds dans le
plan, scénario compteur/couverture si gamut hors B1 non chiffré
(même outil, couverture différente).

## 5. Propriétaires — rôles nommés, leads manquants

Points forts : chaque correction §1/§2/§4/§5 du plan nomme un
propriétaire en rôle et une preuve ; décisions P0/P1 rendues à
Nlox ; un seul auteur-coordinateur pour la v3 ; un agent à la
fois par fichier partagé. Failles :

- **« Registre P0-7 » n'est pas un propriétaire** : gel des noms,
  enveloppes, affectations fantômes, arbitrage double couleur,
  classification scopes lui sont rendus sans dire qui tient le
  registre (coordinateur ? vague G ?) ni qui peut refuser un nom.
  C'est le propriétaire le plus cité et le moins défini.
- **Doubles propriétaires sans lead** : P0-8 « G/connexion »,
  P1-6 « F7/F8, interface », P1-3 affecté par le coordinateur
  mais exécuté par personne (qui prouve `fr_BE` ?), migration
  `asset_id` « socle assets (étape 4) » sans vague, flottants
  « coordinateur + B, D, A aligné » sans propriétaire de
  l'inventaire des exceptions parmi les 3 283 paramètres ni de
  la correction du plan A.
- **Supersessions sans propriétaire ni échéance** : la v3 ne
  recopiera ni la formule F5 conditionnelle de HK ni le total 70
  de BDE §1.3, mais la correction des fichiers HK et BDE
  eux-mêmes est renvoyée à « quand son propriétaire le révisera »
  (§1.2). Tout agent lisant HK/BDE avant cette révision
  réémettra l'ancienne promesse. Même trou pour le plan C (+4,
  noms) et `decisions-nlox-v2.md` (définition ~72).
- **Journal d'écriture** (§0 du plan, preuve de l'auteur unique) :
  emplacement, format, propriétaire non définis ; aucune
  empreinte/version des sources figée alors que les vagues
  corrigent leurs plans en parallèle pendant l'écriture v3 —
  la v3 peut intégrer un compteur déjà supersédé sans le voir.
- **Relecture adversariale finale** (§6 du plan) sans propriétaire
  ni indépendance : si l'auteur-coordinateur se relit, ce n'est
  pas un critic-loop. Nommer un relecteur distinct de l'auteur,
  avec la liste QA §5 / BDE §8 / HK §7–§8 comme grille — et y
  ajouter les §0/§3 du plan (§1 ci-dessus).
- **Sortie J contradictoire** : contenu repris HK « sortie
  2 appareils réels, révocation sans oracle » (§5 du plan) contre
  correction « live fermé par décision sous P1-4 = A ». Sous
  l'hypothèse de base, la preuve 2 appareils est impossible ou
  locale déguisée ; le plan ne redéfinit pas la sortie J fermée
  (UI locale 1 appareil ? révocation testée comment sans
  sessions ?). L'étape 6 peut alors « passer » J sur une preuve
  que son propre §1.2 interdit de promettre — exactement le
  risque de promesse de QA v2 §6. Même tension, moindre :
  F5 « fermé par décision » dans la sortie d'étape 6 (§1.4)
  sans catégorie « fermé par décision » dans la colonne preuve
  (fermé avec preuve / reporté / état disjonctif).

## 6. Corrections prioritaires avant écriture de la v3

1. **Compteurs fermés** : fantômes cœur/hors-cœur + totaux
   79/80/≤ 82 dans la preuve de fermeture, enveloppe +8 ventilée
   et réconciliation 103 − 78 écrite, cumul chronologique
   (54 fin étape 5), scénarios K/I/H/normalisation chiffrés,
   P1-9 = B réécrit en P1-9 = B + P1-4 = B. Propriétaire :
   coordinateur ; gel : registre nommé (point 5).
2. **Noms candidats réels** : normalisation 528, meters,
   restauration, apply I ou 4 noms I, énumération des 7 noms
   publication ; preuve §7 étendue aux noms H/I/K et aux formes
   interdites `audio_meters_read`/`audio_ducking`/kinds internes/
   `job_status` nu. Propriétaires : C, IA média, E + registre.
3. **Arbitrages avec défaut et décideur** : R0 tranché ou critère
   de choix daté, plan B a–e avec défauts applicables (ou plan B
   déclaré non promis tant que b n'est pas écrit), définition
   ~72 décideur unique + fichier aligné, double couleur défaut,
   publish défaut = paquet préparé, liste des 20 décisions.
   Propriétaires : coordinateur, Nlox pour P0/P1.
4. **Sortie J redéfinie sous live fermé** et catégorie « fermé
   par décision » dans les sorties d'étapes 5/6. Propriétaire :
   interface/connexion ; texte : coordinateur.
5. **Propriétaires complétés** : tenant du registre nommé, leads
   uniques P0-8/P1-6/P1-3/`asset_id`/flottants, corrections des
   fichiers HK/BDE/C/decisions-v2 avec propriétaire et échéance,
   journal + empreintes des sources figées, relecteur adversarial
   distinct de l'auteur. Propriétaire : coordinateur.
6. **Scopes et tranches** : classification de tous les noms
   nouveaux avant `scopes.py` (`publish_update`, `preset_delete`
   compris), scope `voice_synthesize` par moteur tranché,
   schéma `qa_check` anticipé gelé avec propriétaire des seuils,
   propriétaire de l'extension `export_interchange`, `ai_tool`
   453 à un seul nom + discriminant. Propriétaires : registre,
   captions/voix, E/C/H, B.

## 7. Critic-loop — qu'est-ce qui échoue chez Nlox ?

Le plan ferme le risque d'ordonnancement et presque tout le
risque de promesse de QA v2 §6. Reste le risque de **compteur
annoncé** : « cœur 72, total ≤ 78 » est exact sous quatre gels
simultanés et faux dès qu'un fantôme s'enregistre — Nlox verra
79 à 82 outils là où la v3 en promet 78, sans qu'aucune règle du
plan ait été violée, puisque la preuve de fermeture ne compte
pas les fantômes. Reste aussi la **sortie J** : annoncer une
collaboration prouvée sur 2 appareils alors que P1-4 = A ferme
le live, ou bloquer l'étape 6 sur une preuve impossible. Et le
**plan B** : promis à l'étape 2, découvert inutilisable à
l'étape 7 si l'enrôlement de la clé (point b) n'a jamais été
écrit. Sur l'appareil réel, rien n'est prouvé par ce plan ni par
cette QA : binaires release étape 1, export E0 sur montage D+B,
coût `scope_probe` mesuré, média réel H/I et recompte
`tools/list` à chaque atterrissage restent les preuves qui
ferment les étapes, pas les documents.

## 8. Non vérifié par cette QA (explicite)

Lecture croisée de quatre documents seulement (plan + QA v2 +
BDE + HK, empreintes en tête). Non relus : `synthese-integration-v2.md`,
`decisions-nlox-v2.md`, `plan-registre-outils.md`, intégrations
A–G, `qa-integration-bde.md`, `qa-plan-corrections-bde.md`,
contrats `p0-captions-voix.md`/`p1-ia-media.md` — les chiffres
qui en viennent via les sources (38 outils, deltas A +2 / C +3,
enveloppes +8/+10/+15, 308 effets, 3 283 paramètres, 26 + 26
tests, oracles G2/G3) sont vérifiés en arithmétique interne
seulement. Aucun test relancé, aucun code, binaire, serveur,
média, licence ou appareil exercé ; aucune décision P0/P1 prise ;
aucun nom gelé. Les propositions ci-dessus (candidats de noms,
défauts d'arbitrage, réconciliation +8) sont des corrections
demandées au plan, pas des décisions.

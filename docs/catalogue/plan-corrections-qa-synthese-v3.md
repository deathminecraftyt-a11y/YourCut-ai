# Plan de corrections — QA du plan de synthèse v3 (6 priorités)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Ce document corrige le plan d'écriture, il n'est pas la synthèse v3.**
Aucune `synthese-integration-v3.md` écrite, aucun plan source modifié,
aucune décision de Nlox prise ou inventée, aucun commit, aucun push.

Sources lues intégralement pour cette tâche, empreintes figées
(les compteurs bougent en parallèle, tout `docs/catalogue/` est non
suivi par git) :

| Fichier | Lignes | SHA-256 |
|---|---:|---|
| `qa-plan-synthese-v3.md` | 355 | `cd26481fcab045be2beb1e8b3732a2fa5068dfee7035543fa2504057a16d3c86` |
| `plan-synthese-v3.md` | 441 | `3fcb0850a670c1ae3c28cd4fbecd76fe9e2c7c7ad8aa192e4ad04c037a0a7896` |
| `decisions-nlox-v3.md` | 285 | `8a7a0f0399f465cd9017c82d2445f1ac63c2a0b1d6ff26d5f0cef68ced08ba7e` |

L'empreinte de `plan-synthese-v3.md` est identique à celle citée en
tête de la QA : la QA porte bien sur le texte relu ici.
`decisions-nlox-v3.md` est postérieur à la QA et n'était pas dans ses
sources : il fournit une partie des noms candidats manquants (§2) mais
introduit aussi des divergences nouvelles avec le plan (§2.3, §3),
signalées comme arbitrages, jamais tranchées ici. Skill appliqué :
`root-cause-debugger` — reproduire l'écart, éliminer les hypothèses,
corriger à la racine, prouver par recompte.

## 0. Cause racine commune aux 6 priorités

Reproduction : une v3 conforme à la preuve de fermeture du plan
(§7 du plan : « 50, 69, 72, ≤ 78, scénarios 71 / ≤ 91 », noms du §4
seuls contrôlés, corrections des §1, §2, §4, §5 tracées) peut
enregistrer 79 à 82 outils, citer des noms H/I/K non gelés, et fermer
sa preuve sans avoir porté ni la règle non-A = replan (§0 du plan) ni
l'arbitrage ~72 (§3 du plan).

Hypothèses éliminées : l'arithmétique de base n'est pas fausse
(recomptée §1.1, exacte) ; les corrections QA v2/BDE/HK ne sont pas
perdues (traçabilité QA §1). La divergence commence au premier point
où un élément listé par le plan (fantôme, enveloppe +8, nom candidat,
arbitrage, sortie J, double propriétaire) n'entre ni dans un total,
ni dans un défaut, ni dans la preuve de fermeture.

**Cause racine : la preuve de fermeture du plan est plus étroite que
le plan.** Correction à la racine, applicable aux 6 priorités : tout
élément nommé dans le plan reçoit exactement un total ou un
« hors V2 » écrit, un défaut applicable si non tranché, un lead
unique, et une ligne dans la preuve de fermeture étendue (§7
ci-dessous, qui remplace la preuve §7 du plan). Aucune correction
ci-dessous ne se ferme par « à affecter au gel » sans défaut.

Règle de défaut générale, valable partout ci-dessous et ne préjugeant
d'aucune décision de Nlox : **non tranché à l'échéance = fermé,
différé ou hors V2, jamais enregistré ni promis.** Les défauts sont
des propositions de ce plan ; les décisions P0/P1 restent à Nlox
(`decisions-nlox-v3.md` : aucune n'est prise, les A sont des
recommandations).

## 1. Priorité 1 — Compteurs : fantômes, enveloppes, scénarios

Lead : coordinateur (calcul et texte). Gel : lead registre (§5.1).
Décideur de la définition : Nlox, via P0-7 (§3).

### 1.1 Base recomptée (inchangée, vérifiée par script)

38 + 2 (A) + 5 (B) + 3 (C) + 2 (D) = 50 avant E ; E = 9 + 7 + 3 = 19 ;
50 + 19 = 69 ; 69 + 1 (normalisation) + 2 (H) = 72 cœur proposé ;
72 + 4 (I) + 2 (K) = 78 maximum local ; plafond dur 120 inchangé.
Définition decisions-v2 : 38 + 9 + 7 + 13 + 3 = 70. Cible maturité :
38 + 9 + 7 + 13 + 3 + 8 + 10 + 15 = 103 (une seule valeur, ~102
corrigé partout à l'étape 0).

### 1.2 Fantômes : cœur/hors-cœur, étape, total cumulé, défaut

Le cœur proposé vaut 72 exactement, sans marge : **aucun fantôme
n'entre dans le cœur.** Chaque fantôme est hors cœur, et son défaut
est « hors V2 » : il ne s'enregistre que si le gel l'affecte par
écrit, auquel cas le total annoncé devient celui de sa ligne, pas 78.

| Fantôme | Cœur ? | Étape si enregistré | Total local cumulé | Défaut si non affecté au gel | Lead |
|---|---|---|---:|---|---|
| `system_encoder_list` (plan §3.3, fonctionnellement E2) | Hors cœur | 6 | ≤ 79 | Hors V2, non enregistré | E (surface), registre (affectation) |
| `system_capability_list` (decisions-v3 P0-7, « budgété à part ») | Hors cœur | À geler | ≤ 79 si seul ; ≤ 80 si distinct du précédent | Hors V2 tant que son identité avec `system_encoder_list` n'est pas prouvée au registre (même outil renommé ou deux outils) | Registre |
| `integration_account_list` (E4.2) | Hors cœur | 6 | ≤ 80 (avec un seul fantôme système) | Hors V2, non enregistré | E4 (lead), F consulté |
| `template_create` + `template_delete` | Hors cœur | Après les 6 rendus D prouvés | ≤ 82 (avec les deux précédents, un seul système) ; ≤ 83 si les deux noms système sont distincts | Hors V2 (recommandation BDE §3.3 reprise comme défaut) | D |
| `interchange_import` | Dans les 19 de E (déjà compté §6) | 6 | Inchangé (78) | Reste E2 ; déplacement d'owner sans changement de compteur, écrit au gel | E2 |

Preuve de fermeture corrigée : la v3 annonce le total correspondant
aux affectations gelées (78 sans fantôme, 79/80/≤ 82, voire ≤ 83
dans le cas distinct ci-dessus), et le recompte `tools/list` à
chaque atterrissage compare au total de la ligne gelée. Annoncer
« ≤ 78 » en enregistrant un fantôme est un échec de preuve, pas une
dérive acceptable.

Divergence nouvelle à geler, pas à additionner en silence :
decisions-v3 P0-7 compte « E strict 20 » (38 + 12 + 20 = 70, puis
+2 système/intégration = 72, collaboration +13 = 85) là où le plan
compte E = 19. L'écart d'1 outil n'est expliqué dans aucune des
trois sources relues. Défaut : le compteur du plan (E = 19, noms
énumérés §6) fait foi jusqu'à ce que le registre nomme le 20e outil
ou corrige le 19 ; les deux formules ne coexistent pas dans la v3.

### 1.3 Enveloppes : +8 ventilée, réconciliation 103 − 78 écrite

Affectation proposée au gel (hypothèse à geler par le lead registre,
pas un fait) : A +2 dans l'enveloppe +8 ; B +5, D +2, K ≤ +2 dans
+10 ; C +3, normalisation +1, H +2, I ≤ +4 dans +15. Grand livre
sans fantôme enregistré :

| Enveloppe | Consommée | Solde |
|---|---:|---:|
| +8 | A 2 | 6 |
| +10 | B 5 + D 2 + K 2 = 9 | 1 |
| +15 | C 3 + normalisation 1 + H 2 + I 4 = 10 | 5 |
| **Total** | **21** (= A–D 12 + normalisation 1 + H 2 + I 4 + K 2) | **12** |

Réconciliation : 78 (maximum local) + 13 (collaboration, hors cœur)
+ 12 (soldes) = **103**. C'est la seule réconciliation à porter dans
la v3. Note de recompte : la réconciliation esquissée par la QA
§2.3 (13 + 4 + 6 − 2) vaut 21, pas 25, parce qu'elle mélange des
soldes « fantômes enregistrés » avec la base 78 « sans fantôme » ;
elle ne doit pas être recopiée.

Si les fantômes s'enregistrent, ils consomment les soldes et
l'enveloppe +10 casse : `system_*` 1 → solde +15 = 4 ;
`integration_account_list` 1 → solde +10 = 0 ;
`template_create/delete` 2 → +10 consommée 12 > 10, dépassement 2
(soldes totaux 8 ; 82 + 13 + 8 = 103, arithmétique tenue mais
enveloppe violée). La tension « 12 > 10 » du plan est donc
conditionnelle à l'enregistrement des trois fantômes +10, pas un
fait de base : la v3 l'écrit ainsi, avec le défaut §1.2 (hors V2)
qui la résout sans replan d'enveloppe. Si le gel affecte un fantôme
+10, il nomme simultanément l'outil différé ou hors V2 qui libère la
place, ou révise l'enveloppe explicitement. Même règle si A +2 était
affecté à +10 au lieu de +8 : tension 11 > 10 sans fantôme, à
résoudre au gel, pas présentée comme fait.

### 1.4 Cumul chronologique (remplace le cumul du tableau §3.1 du plan)

Le cumul du plan (69 avant H) ne correspond à aucun état du serveur.
Chronologie sous le plan, à porter dans la v3 et à comparer à chaque
recompte `tools/list` :

| Échéance | Ajouts | Total serveur |
|---|---|---:|
| Fin d'étape 5 | 38 + A–D 12 + H 2 + `qa_check` anticipé 1 + normalisation 1 | **54** |
| Étape 6, reste de E | +18 (19 − `qa_check` déjà atterri) | 72 |
| Étape 6, I puis K | + ≤ 4, + ≤ 2 | ≤ 76, puis ≤ 78 |
| Fantômes si gelés | §1.2 | 79 / 80 / ≤ 82 (≤ 83 cas distinct) |

Condition écrite : 54 suppose la normalisation livrée à l'étape 5
avec la vague C ; si elle glisse à l'étape 6, fin d'étape 5 = 53 et
le cœur 72 n'est atteint qu'à l'étape 6. La v3 dit laquelle des deux
chronologies est gelée.

### 1.5 Scénarios chiffrés (chacun : delta, total, défaut, décideur)

| Scénario | Cœur | Total local | Défaut / condition | Décideur |
|---|---:|---:|---|---|
| Base gelée (I séparés, K gelées, H 2, normalisation outil nouveau) | 72 | ≤ 78 | — | Gel registre |
| K lectures non gelées | 72 | ≤ 76 ; +10 consommée 7, solde 3 | **Défaut** : K = 0 tant que non gelées | Registre, lead interface |
| I fusionné (2 outils, §2.2) | 72 | ≤ 76 | Seulement si gelé ; défaut = I séparés ≤ 4 (compteur prudent) | Registre, lead IA média |
| H éclaté Kokoro/Pocket en 2 outils voix | 73 | ≤ 79 | Refusé par défaut (§6.2 : un outil, scope renforcé) ; si gelé, cœur révisé explicitement | Registre, lead captions/voix |
| Normalisation fusionnée dans un outil existant | 71 | ≤ 77 | Seulement si le gel nomme l'outil hôte et son scope d'écriture | Registre, lead C |
| Retrait `lut_probe` | 71 | ≤ 77 | Couverture B réécrite : 28 couverts + 467 optionnel + 15 hors vague (456 inclus) = 44 ; lead de réécriture : B | Coordinateur |
| P1-9 = B **et** P1-4 = B | 72 | ≤ 91 ; ≤ 92–94 selon `share_link_*` dans ou hors les 13 ; avec fantômes au maximum (82) : ≤ 95 si `share_link_*` dans les 13, ≤ 98 si hors | Jamais P1-9 = B seul sous P1-4 = A (live fermé, §4) ; replan F/J avant codage ; inclusion des `share_link_*` tranchée au gel, sinon divergence BDE 83 / v2 84–86 maintenue et dite | Nlox (P1-4, P1-9) |
| P1-11 = B | 72 | Non chiffré, aucun chiffre promis avant gel | Après signature + sandbox + licences seulement | Nlox |

Le « 72 exactement » est donc conditionnel à quatre gels simultanés
(I séparés ou fusionnés hors cœur, K hors cœur, H = 2, normalisation
= 1 outil du cœur) : la v3 porte la fourchette des scénarios, pas le
seul 72.

## 2. Priorité 2 — Noms candidats réels

Lead : registre (§5.1) pour le gel ; chaque vague propose ses noms.
Tous les noms ci-dessous sont des **candidats étiquetés**, aucun n'est
gelé ni enregistré avant la sortie d'étape 0. Convention rappelée par
decisions-v3 P0-7 (recommandation, non tranchée) : plate
`yourcut.<objet>[_<qualificatif>]_<verbe>`, verbe fermé, `_plan`
banni, `_restore` réservé aux archives, alias jamais exposés au MCP.
Tout candidat violant la convention gelée est renommé au gel, le
compteur ne bouge pas.

### 2.1 Candidats manquants dans le plan, proposés ici

| Surface | Candidat proposé | Lead | Note |
|---|---|---|---|
| Normalisation bornée, id 528 | `yourcut.audio_loudness_normalize_create` (alternative si le verbe fermé l'exige : `yourcut.audio_normalize_apply`) | C | Écriture bornée séparée de la mesure `qa_check(kind=loudness)` (E) ; surface C = +4 (ducking, restauration, meters, normalisation), plan C à corriger par C |
| Meters (C) | `yourcut.audio_meter_list` (decisions-v3 P0-7) | C | Remplace la forme interdite `audio_meters_read` ; même défaut `_read` que `scope_read` |
| Ducking (C) | `yourcut.audio_ducking_create` (decisions-v3) ; le plan proposait le type `audio_duck_apply` | C | Un seul des deux au gel (§2.3) ; `audio_ducking` nu interdit |
| Restauration dialogue (C) | `yourcut.audio_dialogue_restore_create` (decisions-v3) | C | `_restore` ici est un qualificatif, pas le verbe archive : à confirmer au gel contre la restriction du verbe |
| I séparés (≤ 4) | `yourcut.media_translation_create` (I1), `yourcut.media_stock_search` (I2, avant `licence_record`), `yourcut.media_background_create` (I3, `kind=remove/replace/generate`), `yourcut.media_upscale_create` (I4) | IA média | Candidats de ce plan, fonctions I1–I4 du plan §5 ; aucun nom I n'existait dans les sources |
| I fusionné (2) | `yourcut.media_ai_create(kind=…)` + `yourcut.media_ai_apply` | IA média | Remplace `media_ai_plan_create` du plan, qui viole « `_plan` banni » ; l'outil apply, sans nom dans le plan, est nommé ici |
| H (2) | `yourcut.captions_generate`, `yourcut.voice_synthesize` (candidats du plan, conservés) | Captions/voix | Scope §6.2 ; SRT/VTT par `export_interchange` étendu, +0, lead §6.3 |

### 2.2 Les 7 noms publication, énumérés (fin de l'abréviation)

`publish_create`, `publish_list`, `publish_metric_get` (singulier,
decisions-v3 ; le plan/BDE écrivaient `publish_metrics_get` : une
seule forme au gel, l'autre devient forme interdite),
`publish_update`, `publish_cancel`, `publish_metadata_generate`,
`thumbnail_generate`. Lead : E4. Classification §6.1.

### 2.3 Divergences de noms entre plan et decisions-v3 : arbitrage P0-7

decisions-v3 P0-7 (recommandation A, non tranchée) nomme 8
canoniques A–D qui contredisent les noms canoniques BDE repris par
le plan §4. Aucun des deux jeux n'est choisi ici ; défaut : aucun
enregistrement tant que P0-7 n'a pas gelé un jeu unique, et la v3
cite les deux jeux comme candidats en conflit, pas comme acquis.

| Surface | Plan (BDE §2) | decisions-v3 P0-7 | Delta |
|---|---|---|---:|
| Scopes couleur | `scope_probe(kind=…)` | `color_scope_list` | B +5 inchangé dans les deux |
| Comparaison LUT | `lut_probe(asset_ids=[…])` | `lut_diff_get` | Idem ; scénario retrait §1.5 vaut pour les deux noms |
| Match couleur | `color_match_apply` | `color_match_apply` | Accord |
| Meters / ducking / restauration | §2.1 ci-dessus | `audio_meter_list`, `audio_ducking_create`, `audio_dialogue_restore_create` | C +3 (+ normalisation = +4) |
| Templates | `template_list` + `template_apply` unifié | `template_list` + `template_render_create` | D +2 inchangé ; schéma unifié du plan conservé quel que soit le nom gelé |
| Système | `system_encoder_list` | `system_capability_list` | §1.2, identité à prouver |
| Publication métriques | `publish_metrics_get` | `publish_metric_get` | §2.2 |

### 2.4 Preuve noms étendue (remplace la preuve noms §7 du plan)

La v3 ne cite comme noms nouveaux que les noms gelés ou candidats
étiquetés des §2.1–2.3 et §6.1, **H, I et K compris** (K :
`marketplace_item_list`, `plugin_list`, candidats du plan). Formes
interdites hors tables de renommage et liste d'interdits, contrôle
par recherche dans la v3 : `scope_read`, `lut_compare`,
`color_match_shots`, `template_catalog`, `template_render` (si
`template_apply` gelé) ou `template_apply` (si
`template_render_create` gelé), `audio_meters_read`, `audio_ducking`
nu, `media_ai_plan_create`, `job_status`/`job_cancel` sans préfixe
`yourcut.`, kinds d'opération internes (`effect.set_params` et
assimilés) présentés comme outils, et la forme écartée de chaque
paire du §2.3. Contrôle anti-doublon du registre vert sur la matrice
entière avant tout enregistrement.

## 3. Priorité 3 — Arbitrages : défaut applicable et décideur unique

Chaque arbitrage reçoit un défaut qui s'applique seul à l'échéance
si le décideur n'a pas tranché. Un défaut « fermé/différé » n'est pas
une décision de Nlox et ne la remplace pas : il empêche seulement de
promettre ou d'enregistrer avant décision.

| Arbitrage | Défaut applicable | Décideur unique | Échéance | Fichier aligné par |
|---|---|---|---|---|
| Définition ~72 (cœur 72 exact vs decisions-v2 70) | Aucun chiffre annoncé sans formule ; aucun outil enregistré (gel) ; les deux formules citées comme en conflit | Nlox (P0-7) | Sortie d'étape 0 | Coordinateur : `decisions-nlox-v2.md`, registre, v3 §5 |
| R0 : G1/G4a/G2a en conception ou exception « dès G0 » | **Conception jusqu'à la sortie d'étape 0** ; l'exception n'existe que si elle est écrite et bornée avant l'écriture v3 | Coordinateur | Avant écriture v3 | Coordinateur (étapes 0–1 v3) |
| Plan B a. gestes locaux | Liste fermée proposée : apply local, rendu local, export local, paquet de publication préparé, H1/H2 et I locaux sous approbation device ; exclus : publish direct, approbation renforcée, clonage H3, collaboration, installation marketplace. Hors liste = refusé | Nlox (P0-3), lead rédaction G2b/identité | Avant de promettre le plan B (étape 2) | G2b/identité |
| Plan B b. clé d'appareil | **Pas d'enrôlement écrit = plan B inactif et non promis** ; enrôlement, expiration, révocation, perte, multi-appareils écrits avant activation, pas « fermés par défaut » | Nlox (P0-3), lead G2b/identité | Étape 2 | G2b/identité |
| Plan B c. plans device non appliqués à la bascule G2b | Re-approbation serveur exigée (fail-closed), `jti` consommés jamais rejoués | Lead G2b/identité, validé P0-3 | Étape 2 | G2b/identité |
| Plan B d. clonage H3 sous identité device | Fermé tant que non tranché (défaut du plan, conservé) | Nlox (P0-3/P0-4) | Étape 3 | Captions/voix |
| Plan B e. rejeu/expiration d'assertion | Tests de rejeu et d'expiration obligatoires en sortie plan B ; sans eux, sortie non fermée | Lead G2b/identité | Étape 2 | G2b/identité |
| Retrait `lut_probe`/`lut_diff_get` | Maintenu (B = +5) tant que le retrait n'est pas décidé avec sa couverture réécrite (§1.5) | Coordinateur | Gel étape 0 | B |
| Double route couleur (`effect_add` kind `color` vs `color_update`) | Kind `color` **déprécié** vers `color_update` ; sémantique distincte seulement si bornée et écrite au gel. B1 parti tôt = re-preuve obligatoire après D + `scope_probe` dans l'ordre canonique source → D → B → mesure → export | Lead registre, B et D consultés | Gel étape 0 ; re-preuve à l'atterrissage D | B, D |
| `interchange_import` | E2, dans les 19, scope §6.1 | Lead registre | Gel | E |
| `template_create/delete`, `integration_account_list`, `system_*` | Hors V2 (§1.2) | Lead registre | Gel | D, E4, E |
| I fusionné ou séparés ; K lectures gelées ou non | I séparés ≤ 4 comptés, K = 0 (§1.5) | Lead registre | Gel | IA média, interface |
| Publish étape 7 : paquet préparé ou envoi direct | **Paquet préparé** (P1-10 = A recommandé) ; envoi direct seulement sur décision P1-10 = B écrite, avec critère propre (comptes réels, `output_sha256`, approbation renforcée signée) | Nlox (P1-10) | Avant étape 6 | E4, coordinateur |
| Noms §2.3 en conflit | Aucun enregistrement, deux jeux cités | Nlox (P0-7), gel par lead registre | Sortie d'étape 0 | Registre, vagues A–D |
| E = 19 ou 20 (§1.2) | 19 noms énumérés font foi | Lead registre | Gel | E, coordinateur |

### 3.1 Les 20 décisions énumérées, effet de chacune

La liste « au minimum » de 10 décisions du plan §0 est remplacée par
les 20 de decisions-v3, chacune avec son effet compteur/périmètre
ou « sans effet compteur direct ». Toutes supposées A à titre
d'hypothèse de base conditionnelle, aucune tranchée.

| Décision | Effet si non-A ou sans décision |
|---|---|
| P0-1 sauvegarde | Sans décision : aucun codage dans l'arbre (R0), lecture/prototype seulement |
| P0-2 portes CLI/MCP | B : approbation authentifiée prouvée avant fermeture des mutants ; replan G |
| P0-3 approbation signée + plan B | B : plan B supprimé, produit local fermé hors-ligne ; défauts §3 ci-dessus |
| P0-4 consentement voix v3 | B : double schéma v2/v3, rejeu inter-comptes ; clonage non branché avant décision |
| P0-5 CRF ou Mbps | B : replan du lot E ; sans effet compteur |
| P0-6 FFmpeg + licences | Sans programme : aucune distribution, moteurs I bloqués ; sans effet compteur |
| P0-7 registre + compteur | Défaut §3 : gel, aucun enregistrement ; B : dépassement ≤ 78–91 à réviser, enveloppes replanifiées |
| P0-8 OAuth pré-enregistré | B : pas de sessions réelles, ni P0-3 serveur ni consentement voix provisionné ; F5/J/G2b dépendent |
| P0-9 honnêteté compteur IA | Compteur 23 → 16 provisoires dont 6 à re-prouver ; E part de 0 prouvée IA si A |
| P1-1 vague A | Sans décision : 4 domaines `write_not_available` côté IA |
| P1-2 vague C | Sans décision : moteurs audio prouvés sans outil IA ; ordre meters → ducking → restauration |
| P1-3 langue | A recommandé : `system` repli `fr`, preuve `fr_BE`, lead interface (§5.2) |
| P1-4 cloud/liens | A : F5, lien partagé, `share_link_create` fermés par décision (§4) ; B rouvre et replans F/J |
| P1-5 signatures + listing | Listing réel d'artefacts à chaque release dans tous les cas, rattaché à E6 étape 6 |
| P1-6 PWA appareils réels | A : PWA-only testée sur appareils réels, pas d'app native annoncée (§5.2) |
| P1-7 matériel de preuve | Sans décision : ids matériel `codee_non_prouvee`, rien d'autre bloqué |
| P1-8 binaires git/patch | À régler dans P0-1 avant le commit docs ; sans effet compteur |
| P1-9 collaboration MCP | A : `ui_only` +0 ; B seulement avec P1-4 = B (§1.5) |
| P1-10 publication IA | Défaut paquet préparé (§3) |
| P1-11 marketplace MCP | A : installation `ui_only`, lectures hors cœur ; B après modèle de confiance |

## 4. Priorité 4 — Sortie J redéfinie sous live fermé

Lead : interface/connexion (preuve), coordinateur (texte v3).
Décisions : Nlox (P1-4, P1-9), non tranchées.

Contradiction corrigée : le contenu HK repris par le plan §5
(« sortie 2 appareils réels, révocation sans oracle ») est
incompatible avec « live fermé par décision sous P1-4 = A » (plan
§1.2). Sous l'hypothèse de base, la sortie J est redéfinie ainsi, et
la formule 2 appareils ne réapparaît que dans le scénario
P1-4 = B + P1-9 = B avec replan :

- **État visible** : interface collaboration construite (présence,
  commentaires, rôles, verrous, revues) avec état « live fermé par
  décision (P1-4 = A, hypothèse non tranchée) » affiché dans l'UI,
  pas « conditionnel », pas « bientôt ».
- **Compteur prouvé** : aucun `collab_*`/`comment_*`/`share_link_*`
  enregistré, vérifié sur `tools/list` réel à l'atterrissage étape 6
  (J = +0).
- **Preuve locale, 1 appareil réel** : parcours UI local complet sur
  l'appareil réel de Nlox, captures clair/sombre multi-écrans,
  projets locaux intacts après le parcours. Un second profil local
  peut simuler un second participant, étiqueté « simulation locale,
  pas une session live » dans le rapport ; il ne vaut pas preuve
  2 appareils.
- **Révocation locale** : révocation totale = retour local prouvé sur
  données locales (sessions locales effacées, aucun oracle de
  présence/révocation exposé, refus typés), sans prétendre tester des
  sessions serveur qui n'existent pas sous P1-4 = A.
- **Non promis** : présence réelle, commentaires partagés, liens
  partagés, synchronisation. Toute annonce contraire est le risque de
  promesse QA v2 §6.

Catégorie de sortie ajoutée aux étapes 5 et 6, à côté de « fermé avec
preuve / reporté / état disjonctif » : **« fermé par décision »** =
fonction non livrée sous l'hypothèse de base, preuve = absence
d'enregistrement sur `tools/list` + état visible dans l'UI + décision
citée avec son statut non tranché. Elle s'applique à F5, J live,
`share_link_create` (étape 6), et par analogie au clonage si D6 non
validé (étape 5, état « clonage fermé ») et à la distribution si E6
non fermé. Une ligne « fermé par décision » ne compte jamais comme
« fermé avec preuve » fonctionnelle.

## 5. Priorité 5 — Propriétaires : leads uniques, échéances, journal

Lead général : coordinateur. Un lead par ligne ; les contributeurs
ne sont pas co-propriétaires.

### 5.1 Tenant du registre

**Lead registre = coordinateur** (rôle unique, nommé avant l'écriture
v3) : tient le registre P0-7, gèle les noms et les enveloppes,
affecte les fantômes, arbitre la double route couleur, classe les
scopes (§6), et peut refuser un nom ou un enregistrement. Les vagues
proposent, le lead registre gèle ou refuse par écrit. « Registre
P0-7 » seul n'est plus cité comme propriétaire dans la v3.

### 5.2 Leads uniques des doubles propriétaires

| Sujet | Lead unique | Contributeurs | Preuve |
|---|---|---|---|
| P0-8 OAuth (critère étape 2 : pré-enregistrement, PKCE, tokens au coffre, révocation prouvée) | Connexion | G | Critère de sortie étape 2 fermé ou état disjonctif |
| P1-6 PWA appareils réels | Interface | F7/F8 (preuves) | Critère appareils réels nommé, captures |
| P1-3 langue `fr_BE` | Interface | H1 (langue captions) | Preuve `fr_BE` exécutée, pas seulement affectée |
| Migration `asset_id` projets existants (étape 4) | Socle assets | Coordinateur (arbitrage), B2/C2/C3/H/I consommateurs | Ligne migration + rollback ou refus typé au tableau §8 v3 |
| Flottants/hash : règle commune | Coordinateur | B, D, A aligné | Même valeur = même hash A/B/D, preuve croisée B `color_update` vs D `effect_add/update` |
| Flottants : inventaire des exceptions parmi les 3 283 paramètres | D | B (validation hash), A | Liste d'exceptions au gel, refus NaN/infini/hors bornes/perte de précision testés |
| Correction du plan A (keyframes alignés) | A | Coordinateur | Plan A corrigé avant codage B0/D |
| Correction du plan C (surface +4, noms §2.1) | C | Registre | Plan C corrigé, noms candidats étiquetés |
| `qa_check` implémentation et tranche anticipée | E | C, H consommateurs | §6.3 |
| Seuils loudness | Captions/voix (H) pour la voix, C pour l'audio | E implémente, ne change pas seul | §6.3 |
| Extension `export_interchange` SRT/VTT | H1 (captions) | E (route export prouvée étape 6) | §6.3 |
| Valideur juridique D6 | Programme P0-6, nommé par le coordinateur | Captions/voix | Nom ou rôle en étape 3 v3, état « clonage fermé » sinon |

### 5.3 Supersessions : propriétaire et échéance de chaque fichier source

La v3 ne recopiera ni la formule conditionnelle F5 de HK ni le total
70 de BDE §1.3 ; mais les fichiers sources eux-mêmes sont corrigés,
pas renvoyés à « quand son propriétaire le révisera » :

| Fichier à corriger | Lead | Échéance |
|---|---|---|
| `plan-lots-hk.md` (formule F5 conditionnelle, sortie J 2 appareils) | Interface/connexion | Avant la sortie d'étape 0, ou bandeau de supersession en tête dès l'écriture v3 |
| `plan-corrections-bde.md` (total 70 supersédé, tension +10 conditionnelle §1.3) | Coordinateur (intégration), B/D/E pour leurs sections | Idem |
| Plan C (surface +4, noms) | C | Avant le gel des noms C |
| `decisions-nlox-v2.md` (définition ~72, cible ~102) | Coordinateur, après décision P0-7 de Nlox | À la décision, avant tout enregistrement |
| Plans de vague B/D/E (ligne de gel en tête, compteurs +5/+2/19) | B, D, E respectivement | Étape 0 |

Défaut si l'échéance glisse : bandeau daté en tête du fichier
« supersédé sur <point> par <document>, ne pas appliquer » posé par
le lead, pour qu'aucun agent ne réémette l'ancienne promesse en
lisant la source avant sa révision complète.

### 5.4 Journal d'écriture, empreintes figées, relecture indépendante

- Journal : `docs/catalogue/journal-ecriture-v3.md` (à créer par
  l'auteur-coordinateur, hors de la présente tâche), une ligne par
  section v3 écrite : date, section, corrections portées, empreintes
  des sources utilisées. Un seul auteur écrit la v3 ; un agent à la
  fois par fichier partagé.
- Empreintes des sources figées au début de l'écriture (tableau en
  tête du journal, format du tableau en tête du présent plan) et
  revérifiées avant la relecture finale : si une source a bougé, les
  compteurs/noms portés depuis cette source sont recomptés, pas
  supposés inchangés.
- Relecture adversariale finale : relecteur **distinct de l'auteur**,
  nommé par le coordinateur avant l'écriture (rôle critic, pas
  l'auteur-coordinateur lui-même), grille = QA v2 §5 + BDE §8 + HK
  §7–§8 + plan §0 et §3 + les 6 priorités du présent plan. HK §7.2
  est porté explicitement dans la v3 : H/I/J/K ne codent aucune
  surface supposant l'approbation authentifiée avant `test_agent_loop`
  vert ; l'ordre des étapes ne suffit pas, la porte est écrite.
- Table de traçabilité v3 étendue : elle couvre les corrections des
  §0 à §6 du plan et du présent plan, pas seulement §1, §2, §4, §5.

## 6. Priorité 6 — Scopes et tranches

Lead classification : registre (§5.1), avant tout code `scopes.py`.
Critère commun (BDE §6.5, conservé) : **envoi externe, visibilité
publique ou destruction = approbation renforcée** ; production de
fichier interne = write/plan + job journalisé ; lecture = read.

### 6.1 Classification de tous les noms nouveaux (pas des exemples)

| Groupe | Noms | Scope |
|---|---|---|
| A +2 | `text_update`, `clip_speed_set` | Write/plan, `pair_hash` visuel |
| B +5 | `scope_probe`/`color_scope_list`, `lut_list`, `lut_probe`/`lut_diff_get` | Read |
| B | `lut_apply`, `color_match_apply` | Write/plan, `pair_hash` (B2 LUT obligatoire) |
| C +4 | `audio_meter_list` read ; `audio_ducking_create`, `audio_dialogue_restore_create`, normalisation (§2.1) | Write/plan |
| D +2 | `template_list` read ; `template_apply`/`template_render_create` | Write/plan + job journalisé, refus preset/template hostile typés |
| D fantômes | `template_create` write/plan ; `template_delete` | **Renforcée** (destruction), hors V2 par défaut |
| E export/jobs 9 | `export_preview`, `render_estimate_size`, `render_estimate_time` read ; `job_priority_set`, `render_batch_create`, `preset_list` (read), `preset_create`, `interchange_import` write/plan ; `preset_delete` | **Renforcée** (destruction) |
| E publication 7 | `publish_list`, `publish_metric_get` read ; `publish_metadata_generate`, `thumbnail_generate` write/plan (renforcée si envoi externe de contenu) ; `publish_create`, `publish_update`, `publish_cancel` | **Renforcée** : `publish_update` peut passer en public, il tombe sous le critère et est classé comme tel, pas seulement create/cancel |
| E QA 3 | `qa_check`, `qa_file_check`, `qa_catalog_list` | Read (mesure seule ; la normalisation qui écrit est l'outil C §2.1) |
| H +2 | `captions_generate` write/plan ; `voice_synthesize` | §6.2 |
| I ≤ 4 | Candidats §2.1 | Write/plan + job, approbation sur `job_hash` exact, `pair_hash` visuel ; `media_stock_search` read, insertion seulement après `licence_record` |
| K ≤ 2 | `marketplace_item_list`, `plugin_list` | Read, hors cœur ; aucun `*_install` côté IA avant signature + sandbox + licences |
| Fantômes | `system_*`, `integration_account_list` | Read, hors cœur, hors V2 par défaut (§1.2) |
| Existants étendus | `color_update`, `export_interchange` (SRT/VTT), `render_create` | Scope inchangé ou exception héritée écrite : si `render_create` reste renforcée, c'est une exception nommée, pas la règle ; chemin interne LUT jamais ressorti dans `lut_list` ni les erreurs, refus testé |

Preuve : ce tableau, complété des noms gelés définitifs, est porté
dans la v3 et dans le registre avant `scopes.py` ; tout nom nouveau
sans ligne de classification ne s'enregistre pas.

### 6.2 `voice_synthesize` : scope par moteur tranché

La classification `scopes.py` est par outil, pas par argument
`engine=` : un même outil sert Kokoro (H2, clonage refusé) et Pocket
(H3, clonage consenti). Correction : **défaut = outil entier en
approbation renforcée** tant qu'un scope par argument n'est pas
prouvé par test. Dans tous les cas, côté serveur et avant création
de job : `engine=pocket` exige consentement v3 + D6 validé + état
clonage ouvert, refus typé sinon (pas seulement gate interne) ;
`engine=kokoro` refuse tout champ de clonage (`cloning_forbidden`) ;
plan B identité device : H3 fermé (§3). Lead : captions/voix,
classification gelée par le registre. Le scénario H éclaté en deux
outils (§1.5, cœur 73) n'est retenu que si ce défaut renforcé bloque
H2 en pratique, et alors le cœur est révisé explicitement.

Même règle pour les outils à `kind=` : `media_ai_create(kind=…)`,
`scope_probe(kind=…)`, `qa_check(kind=…)` — la liste des kinds est
fermée au gel, chaque kind hérite du scope le plus strict de
l'outil, tout kind inconnu est refusé typé. Pour `scope_probe`, B
fournit la liste fermée des kinds avant le gel (gamut inclus ou
non) ; défaut : gamut hors B1, couverture de l'id 467 réécrite en
hors vague sans outil promis, compteur inchangé, couverture
recalculée et dite.

### 6.3 Tranches anticipées et extensions : schéma gelé, lead nommé

- `qa_check` tranche anticipée étape 5 (lead implémentation E) :
  schéma gelé dès l'étape 5 avec `kind=loudness` seul, seuils écrits
  (H2 : −16 LUFS ±1, TP ≤ −1 dBTP, fail-closed ; mix −14 LUFS ±1),
  leads des seuils §5.2. L'extension à d'autres kinds à l'étape 6
  (`qa_file_check`, `qa_catalog_list` atterrissent alors, +2) est un
  nouveau gel de schéma avec reclassification de scope, compteur +0
  pour l'outil existant, pas une extension silencieuse.
- `export_interchange` étendu SRT/VTT (+0) : lead H1 (§5.2),
  livré à l'étape 5 pour la sortie H1, sans attendre la preuve de la
  route export E à l'étape 6 ; assainissement SRT/VTT prouvé à
  l'étape 5, re-prouvé sur la route E0/E7 à l'étape 6.
- B1 parti tôt après gel des noms : re-preuve après D (§3), coût
  `scope_probe` mesuré sur séquence lourde, ordre canonique
  source → D → B → mesure → export prouvé sur montage réel D+B (E0).
- `template_apply` sur jobs : job du socle persistant E1/C0 étape 4
  (idempotence, annulation, reprise ou échec propre, `pair_hash`),
  asset succès seulement après `validate_render_result`, jamais de
  partiel publié ; synchrone borné seulement si mesuré.
- `ai_tool` id 453 : **un seul nom**, `asset_import`, avec champ
  discriminant séparé (type d'asset, ex. LUT) ; `lut_list` est
  l'outil read B déjà compté dans B +5 et ne couvre pas l'id 453.
  Règle générale conservée : `ai_tool` = nom nu seul, discriminants
  en champs séparés, alias jamais exposés au MCP, renommage avant
  tout changement de statut, anti-doublon vert sur la matrice
  (zéro `ai_tool` sans outil gelé ou existant, zéro outil gelé sans
  id ou hors-vague explicite).

## 7. Preuve de fermeture corrigée (remplace la preuve §7 du plan)

La v3 est fermée comme document quand, preuves à l'appui :

- table de traçabilité couvrant plan §0–§6 et présent plan §1–§6,
  chaque correction pointant vers la section v3 qui la contient ;
- compteurs recomptés dans la v3 : base 50 / 69 / 72 / ≤ 78,
  chronologie 54 fin d'étape 5 (ou 53 dit), fantômes 79/80/≤ 82
  (≤ 83 cas distinct) selon affectations gelées ou hors V2 écrits,
  grand livre d'enveloppes §1.3 et réconciliation 78 + 13 + 12 = 103,
  scénarios §1.5 chacun avec delta, total, défaut, décideur ;
- noms : candidats §2 gelés ou étiquetés, H/I/K inclus, formes
  interdites §2.4 absentes hors renommages/interdits, anti-doublon
  vert ;
- arbitrages §3 : chacun tranché par son décideur ou défaut
  applicable écrit, les 20 décisions énumérées avec effet ;
- sortie J §4 sous live fermé, catégorie « fermé par décision » aux
  étapes 5 et 6, aucune promesse 2 appareils sous P1-4 = A ;
- propriétaires §5 : lead registre nommé, leads uniques, fichiers
  sources corrigés ou bandeau de supersession, journal et empreintes
  figées, relecteur distinct de l'auteur, porte HK §7.2 écrite ;
- scopes §6 : classification de tous les noms nouveaux avant
  `scopes.py`, `voice_synthesize` renforcée par défaut, tranches
  `qa_check`/`export_interchange` gelées avec leads ;
- états fermés par décision et disjonctifs nommés partout où le lot
  est promis ; non-vérifié listé dans la v3 elle-même.

## 8. Non vérifié par ce plan de corrections (explicite)

Lecture documentaire des trois sources en tête uniquement. Non
relus : `qa-synthese-v2.md`, `plan-corrections-bde.md`,
`plan-lots-hk.md`, `synthese-integration-v2.md`,
`decisions-nlox-v2.md`, `plan-registre-outils.md`,
`plan-gel-noms-outils.md`, intégrations A–G, contrats H/I — leurs
chiffres et noms cités via les trois sources (38 outils, deltas
A +2 / C +3, enveloppes +8/+10/+15, E strict 20, 8 canoniques A–D,
3 283 paramètres, oracles, tests) sont vérifiés en arithmétique
interne seulement, pas à la source. Aucun code, test, binaire,
serveur, média, licence ou appareil exercé ; aucune décision P0/P1
prise ; aucun nom gelé ; les candidats de noms (§2.1), défauts
d'arbitrage (§3), affectations d'enveloppes (§1.3) et leads (§5)
sont des propositions de correction pour le coordinateur et, pour
les P0/P1, pour Nlox — pas des décisions. Sur l'appareil réel, rien
n'est prouvé par ce plan : recompte `tools/list` à chaque
atterrissage, export E0 sur montage D+B, coût `scope_probe` mesuré,
média réel H/I et parcours J local restent les preuves qui ferment
les étapes.

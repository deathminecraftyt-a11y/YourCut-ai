# QA critique — plans d'intégration B / D / E (critic-loop, lecture croisée)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier. Aucun plan
modifié, aucun code touché, aucun commit. Sources croisées :
`integration-b.md`, `integration-d.md`, `integration-e.md`,
`decisions-nlox-v2.md`, `synthese-integration.md`,
`plan-registre-outils.md` (noms/compteurs), matrice (ids 449–475),
`yourcut/mcp/scopes.py` (38 outils réels), registre EffectCraft généré
(`craft/effectcraft/docs/effects.md`), `yourcut/templates/index.json`.

**Note de périmètre** : aucun fichier `synthese-v2.md` n'existe dans
`docs/catalogue/` (vérifié par recherche `*v2*` : seul
`decisions-nlox-v2.md`). La synthèse croisée est donc
`synthese-integration.md`, présente ; elle n'est pas une « v2 » et ne
doit pas être citée comme telle.

## Verdict

**Conditionnel — plans solides comme cartes de branchement, pas encore
codables tels quels.** Le constat technique des trois vagues est exact
et honnête (moteurs/logiques existent, exposition IA à prouver), les
dépendances structurantes sont cohérentes avec `decisions-nlox-v2.md`
et la synthèse. Mais **7 incohérences bloquantes avant codage** :
compteur B faux dans son propre lot de clôture, 4 noms d'outils hors
convention du registre (dont 2 en collision directe avec des noms
canoniques déjà choisis), compteur « prouvées IA » de E contredit par
P0-9, surface MCP de E absente du plan (19 outils du registre non
nommés, delta non compté), et 3 dépendances transverses non écrites
dans les plans concernés (hash flottant B, jobs pour le rendu D,
ordre couleur/effets/export entre B, D et E). Aucune n'exige de refaire
un plan : corrections ciblées + gel P0-7 respecté.

## 1. Vérifié correct (passe exactitude)

- **B** : ids 432–475 = 44 ids, arithmétique de couverture exacte si
  467 (gamut) est inclus : 29 couverts (468–471, 432–448, 474, 452,
  453, 455, 456, 457–459) + 467 optionnel + 14 hors vague nommés
  (449–451, 454, 460–466, 472–473, 475) = 44. Le piège
  `scopes.py` (autorisation) vs scopes vidéo est correctement nommé,
  les noms plats `snake_case` respectent le regex réel, l'import LUT
  confiné par `asset_import` (existant, scope renforcé dans
  `scopes.py`) ne contourne ni `_FORBIDDEN_ARG_KEYS` ni `rules.toml`.
- **D** : 308 effets / 3 283 paramètres revérifiés dans le registre
  généré (308 lignes, somme des paramètres = 3 283) ; 6 templates
  Quantum revérifiés dans `index.json` ; 38 outils actuels revérifiés
  dans `scopes.py` (`effect_catalog`, `effect_add`, `effect_update`,
  `color_update`, `render_create`, `job_status`, `job_cancel` existent,
  aucun `template_*`). Le refus d'inventer le pont clip→comp et la
  classification P1/P2/P3 comme livrable mesuré, pas estimé, sont la
  bonne posture.
- **E** : tableau 193 ids arithmétiquement exact (60+60+40+33 = 193 ;
  colonnes 4+148+27+9+5 = 193). Principe « un seul chemin », refus
  typé plutôt que substitution silencieuse, publication sur SHA exact :
  cohérents avec P0-3/P0-5/P0-6 et la synthèse.
- **Commun** : les trois plans rappellent MCP Quantum unique en toute
  dernière étape, aucun second MCP, aucune publication sans
  approbation — conforme aux décisions déjà prises, non redemandées.

## 2. Incohérences noms (passe cohérence registre P0-7)

Convention canonique (`plan-registre-outils.md` §2–3, reprise par
P0-7) : `yourcut.<objet singulier>[_<qualificatif>]_<verbe final de la
liste fermée>`. Le gel de tout nouvel enregistrement jusqu'à la mise
en place du registre (P0-7, option A recommandée) s'applique aux
trois vagues ; aucun des trois plans ne le cite explicitement (B et D
disent « à valider », E ne nomme presque rien) — à écrire dans chaque
plan avant codage, sinon le premier lot codé viole le gel.

| Nom proposé | Plan | Problème |
|---|---|---|
| `yourcut.scope_read` | B | `_read` absent de la liste fermée des verbes (lecture = `_list`/`_get`/`_probe`/`_check`). Exige une entrée de verbe justifiée au registre ou un renommage (ex. `scope_probe`). La synthèse signale `audio_meters_read` (C) mais pas celui-ci. |
| `yourcut.lut_compare` | B | `_compare` absent de la liste fermée. Même traitement que ci-dessus. |
| `yourcut.color_match_shots` | B | Verbe médian + nom pluriel final : viole « verbe final » et « objet au singulier ». Déjà signalé par la synthèse §4.3 ; le nom vient de la matrice (id 457), ce qui ne le rend pas canonique. |
| `yourcut.template_catalog` | D | Collision directe : le registre a déjà choisi `template_list` (§5, templates/presets/marketplace). `_catalog` n'est toléré que comme exception héritée gelée (`effect_catalog`), pas pour un nouvel outil. |
| `yourcut.template_render` | D | Collision + verbe absent : le registre a choisi `template_apply(kind=…)` ; `_render` n'est pas dans la liste fermée. De plus la sémantique diffère (D : props/format/fps/durée bornés du contrat P0 ; registre : `kind=intro\|outro\|workflow\|broadcast\|genre`) — ce n'est pas un simple renommage, c'est un arbitrage de schéma à trancher. |
| `job_status` / `job_cancel` (sans préfixe) | E §7 | Outils existants réels, mais cités sans `yourcut.` ; la synthèse répète la forme nue. Présentation à uniformiser pour ne pas créer de quasi-homonymes dans les docs. |

Conformes : `lut_list`, `lut_apply` (B) ; `color_update`,
`effect_catalog`, `effect_add`, `effect_update`, `render_create`
(existants gelés). Les noms internes à point de D (`effect.set_params`,
`effect.reorder`, `effect.set_enabled`) sont des kinds d'opération,
pas des outils MCP — le plan devrait le dire en une ligne, sinon un
lecteur compte +3 outils fantômes dans le delta D.

**Noms matrice non résorbés** : B4 ne prévoit que le changement de
statut des ids couverts, pas le renommage de leurs `ai_tool` dans la
matrice. Or la matrice nomme encore `lut_import` (453, que B sert par
`asset_import` + `lut_list`), `scope_histogram/waveform/vectorscope/
parade` (468–471, collapsés en un outil), `color_gamut_check` (467),
`color_selective_correction` (474, absorbé par `color_update`). Sans
étape de renommage matrice, le contrôle anti-doublon du registre
(P0-7) signalera ces noms fantômes comme des outils manquants — le
défaut exact que P0-9 corrige pour les ids 2 et 74.

## 3. Incohérences compteurs

1. **B se contredit** : §2/§3 définissent 5 nouveaux outils (3 read :
   `scope_read`, `lut_list`, `lut_compare` ; 2 write : `lut_apply`,
   `color_match_shots`) + `color_update` étendu = 6 outils documentés
   en B4.4, mais B4.1 dit « classer les 4 nouveaux outils (2 read,
   2 write) ». Déjà signalé par la synthèse §4.2, toujours non corrigé
   dans B. Si `lut_compare` tombe, l'id 456 redevient non couvert et
   l'arithmétique du §1 ci-dessus change (43/44).
2. **E « 4 prouvées IA » contredit par P0-9** : E §1 compte H.264
   (771), HEVC (772), AV1 (773) et ratio 16:9 (819) comme prouvées IA.
   `decisions-nlox-v2.md` P0-9 propose de rétrograder 771–773 en
   `moteur_separe` (`render_create` en `_NOT_WIRED`, rien d'encodé
   côté IA) et 819 en `codee_non_prouvee`, compteur global 23 → 16.
   Après P0-9, E part de **0 prouvée IA**, pas 4, et ses colonnes
   deviennent 0 / 149 / 27 / 12 / 5. E §2 (« H.264/HEVC/AV1 déjà
   prouvés ») doit préciser « prouvés moteur, pas IA ». La synthèse
   place P0-9 en étape 0 mais ne recalcule pas le tableau E.
3. **E ne compte pas sa surface MCP** : le registre attribue à E
   export/rendu/jobs +9 net (10 nouveaux noms listés §5.1, dont
   `render_estimate_size/time`, `render_batch_create`,
   `export_preview`, `preset_list/create/delete`, `job_priority_set`),
   publication +7, QA +3 (`qa_check`, `qa_file_check`,
   `qa_catalog_list`) = **+19 outils**. E n'en nomme aucun (seuls
   `render_create` existant et `job_status`/`job_cancel` nus en E7).
   Conséquences : delta E invérifiable contre le plafond 120, lots
   E0–E7 sans propriétaire pour `preset_*` (alors que E2 crée des
   profils personnalisés 848, soumis à l'arbitrage « presets
   immuables » de P0-7), `job_priority_set` (alors que E1 crée la
   priorité 876), `qa_check` (alors que E3 est la porte QA) et
   `publish_*` (alors que E4 est la publication). La synthèse §4 dit
   « à geler P0-7 » pour E, ce qui constate le trou sans le combler.
4. **Séquence réelle et plafond** : 38 + 2 (A) + 5 (B) + 3 (C) + 2 (D)
   = 50 (synthèse §4.1, exact), + 19 (E, ci-dessus) = 69, + 1
   (`share_link_create`, F) = 70 — compatible avec la cible V2 ~72
   **uniquement si** la collaboration (13 outils) reste `ui_only`
   (P1-9 option A). Si P1-9 bascule en groupe opt-in, on passe à ~83 :
   sous le plafond dur 120, mais la cible V2 ~72 est dépassée et doit
   être révisée explicitement, pas en silence. Aucun plan B/D/E ne
   fait ce calcul ; chacun suppose la base 38.
5. **Budget maturité non alloué par vague** : le registre ventile
   ~103 = 38 + 9 + 7 + 13 + 3 + 8 + 10 + 15. Les 5 outils B, les 2 D
   (templates, dans le +10 média/templates qui doit aussi contenir
   `template_create`/`template_delete` du registre, sans vague
   propriétaire dans D) et les 2 A + 3 C doivent tenir dans les
   enveloppes +10/+15 — plausible, mais aucune allocation écrite ne
   le prouve. À ventiler au gel P0-7.
6. **D** : aucun delta chiffré dans le plan (« compteur mis à jour »
   §3.5) ; le +2 vient de la synthèse. Même remarque que B4 : le plan
   qui code doit porter son propre compteur avant/après, recompté à
   l'atterrissage sur le serveur réel, pas recopié.

## 4. Dépendances manquantes ou contradictoires

1. **Hash de plan et flottants — B muet, D explicite.** D §1 signale
   que `write_path._FLOAT_PARAMS` ne connaît que `gain_db`/`intensity`
   en milli-entiers et que 3 283 paramètres exigent une quantification
   par type. B0 étend `color_update` à des sections basic/creative/
   wheels/HSL pleines de flottants et B2 convertit une intensité
   0..1, sans un mot sur la quantification dans le hash de plan.
   Même problème, un seul plan le voit : la règle de quantification
   doit être commune B/D (et A keyframes), décidée avant B0, sinon
   deux encodages incompatibles atterrissent dans `write_path.py`.
2. **Rendu template D sans jobs.** La synthèse fait du socle jobs
   persistant (étape 4) un prérequis du rendu templates D ; D ne
   mentionne ni job, ni `pair_hash`, ni annulation/reprise pour
   `template_render`, qui produit pourtant un asset vidéo (rendu
   potentiellement long, comme E1). Soit D assume un rendu synchrone
   borné et le prouve (durée max, timeout), soit il dépend d'E1/C0 et
   doit l'écrire. Même question, moindre, pour le coût de rendu de
   `scope_read` (B le borne par `scale`, c'est documenté — correct).
3. **Ordre couleur / effets / export entre B, D, E non écrit.** B
   écrit du Lumetri FilmCraft sur des clips timeline ; D applique des
   effets EffectCraft via une comp hôte par clip dont la sortie est
   « réinjectée comme média du clip » ; E exporte via FFmpeg. Aucun
   plan ne dit dans quel ordre couleur et pile d'effets s'appliquent,
   ni si `scope_read` (rendu de la séquence FilmCraft) voit le
   résultat de la comp EffectCraft, ni sur quel contenu E0 prouve ses
   7 routes (timeline nue ou avec effets D + couleur B ?). Sans cet
   ordre, B1 peut mesurer un état que l'export E ne produit pas.
4. **Double route couleur.** D conserve les 5 kinds historiques de
   `effect_add` (dont `color`) comme alias, pendant que B0 fait de
   `color_update` la route Lumetri réelle. Deux écritures couleur
   concurrentes = le défaut anti-doublon du registre. À trancher :
   kind `color` déprécié vers `color_update`, ou sémantique distincte
   écrite.
5. **Ordre B0/B1.** B §3 impose « chaque lot prouvé avant le suivant »
   (B0 d'abord) ; la synthèse §2 étape 5 fait partir B1 « dès
   l'étape 0/1 », avant B0. Techniquement B1 (lecture seule) ne
   dépend pas de B0, mais les deux documents donnent des ordres
   différents : aligner le texte, pas seulement l'intention.
6. **E0/E1 vs socle jobs.** E séquence E0 (routes) puis E1 (jobs
   persistants) ; la synthèse place le socle jobs en étape 4, avant
   E0 (étape 6). E0 prouve « un export réel par route » sans le store
   persistant : acceptable en preuve locale, mais le plan doit dire
   que cette preuve ne vaut pas branchement `render_create` (E7) et
   que le store E1 sera re-prouvé sur les mêmes routes, sinon double
   preuve ou fausse preuve.
7. **Approbation renforcée incohérente.** E §2 : `render_create` en
   approbation renforcée. D : `template_render` (produit un fichier
   asset) en write/plan simple. B : écritures plan simple. P1-10 :
   publication renforcée dès `visibility=public`. Le critère
   (production de fichier ? envoi externe ? irréversibilité ?) n'est
   écrit nulle part de façon commune ; à fixer avant que `scopes.py`
   ne classe les nouveaux outils, car reclasser après coup change les
   plans déjà approuvables.
8. **Publication E4 vs P1-10.** E4 branche des connecteurs plateforme
   avec envoi approuvé ; P1-10 (recommandation A) limite d'abord le
   MCP à préparer le paquet, envoi par l'utilisateur. E ne cite pas
   P1-10. Si A est choisi, E4.2 (OAuth, comptes, envoi) recule après
   preuve sur comptes réels — l'ordre des lots E4 doit le refléter.
9. **Dépendances correctement écrites** (à conserver) : A avant D
   (keyframes, shim d'état unique), B1 instrument de preuve B2/B3,
   asset confiné avant LUT B2, P0-5 avant E0, P0-6 bloquant
   distribution et non développement, preuves rendu réel D/E avant
   tout statut `disponible_prouvee_ia`.

## 5. Passe sécurité / appareil réel

- Aucun plan B/D/E ne rouvre de surface interdite : pas de chemin
  libre, pas de `command_run` brut, pas de filtre FFmpeg libre, pas
  de publication non approuvée. Les fermetures G (P0-2/P0-3) restent
  le prérequis de la garantie, correctement renvoyées à la synthèse.
- Point de vigilance B2 : le chemin interne du fichier LUT résolu
  depuis `asset_id` ne doit ressortir ni dans `lut_list`, ni dans les
  erreurs du moteur relayées telles quelles — à ajouter aux refus
  testés de B2.5.
- Point de vigilance D : un preset multi-clips sérialisé est un
  document importable ; D dit « aucun script, aucune expression »,
  mais pas le traitement d'un preset hostile (ids inconnus, params
  hors bornes, taille) à l'import — mêmes refus typés qu'à l'écriture,
  à écrire.
- « Qu'est-ce qui ferait échouer ceci chez Nlox, sur son appareil
  réel ? » : un export E0 prouvé sur timeline synthétique qui échoue
  sur un montage réel avec effets D + couleur B (dépendance 4.3), un
  `scope_read` trop lent sur séquence lourde appelé en boucle par
  l'IA (borné mais non mesuré), et un compteur d'outils qui dérive à
  chaque atterrissage faute de recomptage (3.4/3.6). Ce sont les
  trois preuves à exiger en premier, avant les statuts matrice.

## 6. Corrections demandées avant codage (ciblées, par propriétaire)

1. **B** : corriger B4.1 (5 nouveaux, 3 read / 2 write) ou retirer
   `lut_compare` et assumer 456 hors vague ; trancher les verbes
   `_read`/`_compare` et le nom `color_match_shots` au registre ;
   ajouter quantification flottant/hash, renommage `ai_tool` matrice,
   refus de fuite de chemin LUT.
2. **D** : renommer vers `template_list` et arbitrer
   `template_apply` vs schéma P0 de `template_render` ; écrire la
   dépendance jobs (ou le bornage synchrone prouvé) ; trancher le kind
   `color` face à B0 ; porter son delta compteur (+2) dans le plan ;
   refus preset hostile.
3. **E** : recalculer le tableau après P0-9 (0 prouvée IA) ; nommer la
   surface registre (+19) et l'affecter aux lots E0–E7
   (`preset_*`, `job_priority_set`, `qa_*`, `publish_*`,
   `render_estimate_*`, `render_batch_create`, `export_preview`) ;
   aligner E4 sur P1-10 ; préciser le contenu de preuve E0 vis-à-vis
   de B/D.
4. **Synthèse/coordinateur** : écrire l'ordre couleur→effets→export
   et ce que `scope_read` voit ; critère commun d'approbation
   renforcée ; allocation des enveloppes budget ~103 par vague ;
   aligner l'ordre B0/B1 entre B et la synthèse ; rappeler le gel
   P0-7 dans chaque plan.

## 7. Non vérifié par cette QA (explicite)

- Aucun code exécuté, aucun test relancé, aucun rendu, binaire ou
  appareil exercé : lecture croisée documentaire + vérifications
  d'arithmétique et de présence (compteurs 38/308/3 283/6 templates,
  absence de `synthese-v2.md`). Les constats techniques internes à
  B/D/E (commandes moteur, bornes, routes `blocked`) sont rapportés
  de leurs plans, non re-prouvés ici.
- `integration-a.md`, `integration-c.md`, `integration-f.md`,
  `integration-g-securite.md` non relus en entier : leurs deltas
  (A +2, C +3) et dépendances sont repris de la synthèse.
- Les décisions P0/P1 sont en attente de Nlox : ce rapport suppose
  les recommandations A quand un calcul en dépend (P0-7, P0-9,
  P1-9, P1-10) et le dit à chaque fois ; un choix B/C invalide les
  compteurs correspondants, pas les incohérences de noms.

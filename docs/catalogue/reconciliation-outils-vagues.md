# Réconciliation des compteurs d'outils — vagues A–E

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier. Aucun code
touché, **aucun outil enregistré dans le MCP, aucun commit**. Sources lues :
`synthese-integration.md` (§4), `integration-a.md` … `integration-e.md`,
`plan-registre-outils.md` (tous dans `docs/catalogue/`). Méthode :
critic-loop (passe adversariale en §5).

## 1. Verdict en une ligne

Séquence réconciliée : **38 → 50 (A–D) → 72 (A–E)**, à condition de
retenir B = +5 (pas +4), d'exclure la collaboration (+13, `ui_only`
d'abord) et d'inclure dans E les 2 outils système/intégration nommés au
registre. Sans ces 2 outils, le total honnête est **70**, ce qui reste
compatible avec la cible « ~72 » du registre (§4) — le 72 exact n'est
écrit nulle part dans les sources, c'est une construction de cette
réconciliation, à valider par le coordinateur.

## 2. Séquence cumulative (remplace les compteurs isolés de chaque vague)

Chaque vague supposait la base 38 (A : 38 → 40, C : 38 → 41) : ces
compteurs ne s'additionnent pas tels quels (`synthese-integration.md`
§4.1). En séquence réelle, dans l'ordre A → B → C → D → E :

| Étape | Nouveaux outils (noms proposés, non gelés) | Delta | Cumul |
|---|---|---:|---:|
| Base | registre réel vérifié au plan-registre (14 lectures + 24 écritures) | — | **38** |
| A | `text_update`, `clip_speed_set` (2 write/plan) ; `transition_set`, `keyframe_set` sortent de `_NOT_WIRED` = déjà comptés, delta 0 | +2 | 40 |
| B | `scope_read`, `lut_list`, `lut_compare` (3 read) ; `lut_apply`, `color_match_shots` (2 write/plan) ; `color_update` étendu (B0) = delta 0 | +5 | 45 |
| C | `audio_meters_read` (1 read) ; `audio_ducking`, `audio_dialogue_restore` (2 write/plan, jobs) ; `audio_mix_update`, `qa_report` inchangés | +3 | 48 |
| D | `template_catalog` (1 read), `template_render` (1 write/plan) ; `effect_catalog` filtré 308, `effect_add`/`effect_update` params typés = delta 0 | +2 | **50** |
| E | voir détail §3 | +22 | **72** |

Différés hors compteur : `audio_ducking_automation` (C4), meters temps
réel et stems (C4), familles collaboration/marketplace (voir §3).

### Écart B : 4 vs 5 — tranché à 5

`integration-b.md` §2 définit 6 outils dont 1 existant étendu
(`color_update`), soit **5 nouveaux (3 read, 2 write)**, et §3 les
détaille lot par lot (B1 `scope_read`, B2 `lut_list`/`lut_apply`/
`lut_compare`, B3 `color_match_shots`). Le §3 B4 (« classer les 4
nouveaux outils (2 read, 2 write/plan) ») est donc une erreur
d'arithmétique, sauf à retirer `lut_compare` de la vague. Recommandation :
**garder `lut_compare`** (id catalogue 456 couvert, logique
`compare_luts` déjà prouvée par 7 tests selon B §1.3) et corriger B4 en
« 5 nouveaux outils (3 read, 2 write/plan) ». Si le coordinateur retire
`lut_compare`, toute la séquence baisse de 1 : 49 après D, 71 après E.

## 3. Détail vague E : de 50 à 72

`integration-e.md` ne nomme **aucun nouvel outil** : E7 branche
`render_create` + `job_status`/`job_cancel`, déjà dans les 38. Les
nouveaux outils de E viennent donc des familles du plan-registre qui
couvrent son périmètre (export/rendu/jobs §5.1, publication §5.2,
QA §5.4) :

| Famille registre | Outils nouveaux | Nombre |
|---|---|---:|
| Export / rendu / jobs (§5.1) | `render_estimate_size`, `render_estimate_time`, `render_batch_create`, `export_preview`, `system_encoder_list`, `interchange_import`, `preset_list`, `preset_create`, `preset_delete`, `job_priority_set` | 10 |
| Publication (§5.2) | `publish_create`, `publish_list`, `publish_metrics_get`, `publish_update`, `publish_cancel`, `publish_metadata_generate`, `thumbnail_generate` | 7 |
| QA (§5.4) | `qa_check`, `qa_file_check`, `qa_catalog_list` (`qa_report` existant resserré, delta 0) | 3 |
| **Sous-total E strict** | | **20 → cumul 70** |
| Système / intégration (nommés au registre, budget hors E) | `system_capability_list` (§5.4, matériel/encodeurs — sert E2 détection GPU), `integration_account_list` (§5.2/§5.5, comptes — sert E4 ids 902–903) | +2 → **cumul 72** |

Arbitrages que ce tableau rend visibles :

- **Collaboration exclue** : les 13 outils `collab_*`/`comment_*`/
  `share_link_*` (§5.3) ne sont pas dans les 72, conformément à la
  recommandation P1-9 (`ui_only` d'abord, synthèse §4.4). Si Nlox les
  branche en V2, la cible devient 72 + 13 = **85**, pas 72 — toujours
  sous la maturité ~103 et le plafond dur 120 du registre (§4).
  `share_link_create` (vague F) est déjà dans ces 13 : ne pas le
  recompter en F.
- **Le « ~72 » d'origine n'incluait pas A–D** : le registre (§4) le
  calcule depuis 38 + ~32 (budget export +9 net, publication +7,
  collaboration +13, QA +3 = 32, soit 70 arrondi ~72), pour la tranche
  catalogue 91–150. Les +12 de A–D (montage, couleur, audio, effets)
  sont hors de ce calcul. La séquence 38 → 50 → 72 ci-dessus est donc
  une **réallocation du budget V2** (collaboration différée, A–E
  d'abord), pas la somme des deux documents. L'addition aveugle
  A–D + les 4 familles du registre donnerait 50 + 33 = 83.
- **Publication conditionnelle** : si P1-10 retient « paquet préparé »
  sans envoi IA, `publish_create` change de sémantique mais pas de nom
  ni de compteur ; si la publication passe `ui_only`, E perd 7 outils
  (et `integration_account_list` devient sans objet) : cumul ~64–65.

## 4. Vérification des noms contre le registre

Convention (`plan-registre-outils.md` §2–3) : plat
`yourcut.<objet singulier>[_<qualificatif>]_<verbe final>`, verbe dans la
liste fermée (`list/get/probe/check/estimate_*/preview/create/update/
set/delete/revoke/cancel/remove/import/export/generate/apply/send/
acquire/release/decide` + verbes métier existants), `_plan` banni,
anglais US. Un verbe nouveau n'entre que s'il change annotations ou
scope par rapport au verbe générique le plus proche. Les 38 existants
sans verbe final (`effect_catalog`, `transition_catalog`,
`audio_waveform`, `qa_report`, `render_status`…) sont gelés en
exceptions héritées : la convention ne s'applique qu'aux nouveaux.

| Nom proposé | Verdict | Nom canonique recommandé (à geler, non enregistré) |
|---|---|---|
| `text_update`, `clip_speed_set` (A) | conforme | inchangés |
| `scope_read` (B) | **non conforme** : `read` hors liste fermée, même annotation que `get`/`list` ; ambigu avec les scopes OAuth (`scopes.py`, signalé par B §1.2) | `color_scope_list` (collection de mesures, domaine visible) |
| `lut_list`, `lut_apply` (B) | conforme (`lut` en liste blanche d'abréviations) | inchangés |
| `lut_compare` (B) | **non conforme** : `compare` hors liste fermée | `lut_diff_get` |
| `color_match_shots` (B) | **non conforme** : verbe médian + objet pluriel `shots` (déjà signalé synthèse §4.3) | `color_match_apply` |
| `audio_meters_read` (C) | **non conforme** : `read` hors liste + pluriel `meters` (déjà signalé synthèse §4.3) | `audio_meter_list` (série de fenêtres = collection) |
| `audio_ducking` (C) | **non conforme** : aucun verbe final | `audio_ducking_create` (lancement de job = `create`, §3) |
| `audio_dialogue_restore` (C) | **non conforme** : `restore` hors liste fermée | `audio_dialogue_restore_create` (job ; `restore` devient qualificatif) |
| `audio_ducking_automation` (C4 différé) | non conforme, hors compteur | `audio_ducking_automation_update` si C4 se fait |
| `template_catalog` (D) | **non conforme** pour un nouvel outil (`catalog` n'est toléré que dans les exceptions héritées) ; le registre §5.5 nomme déjà `template_list` | `template_list` — un seul outil, ne pas compter D +2 puis la famille templates §5.5 en plus |
| `template_render` (D) | **non conforme** : `render` hors liste ; divergence avec `template_apply` du registre §5.5 | `template_render_create` (produit un asset via job, ≠ appliquer à la timeline) — ou `template_apply` si le registre gagne, mais alors sa sémantique doit inclure le rendu ; arbitrage coordinateur, compteur inchangé dans les deux cas |
| 20 noms E du registre (§3 ci-dessus) | conforme, verbes tous dans la liste fermée | inchangés, sauf réserve ci-dessous |
| `publish_metrics_get` (E) | conforme au verbe, mais `metrics` pluriel contre la règle du singulier — c'est le nom du registre lui-même | `publish_metric_get`, ou exception assumée au registre |
| 13 noms collaboration (§5.3, hors compteur) | conforme (verbes tous dans la liste) | inchangés le jour où ils entrent |

Doublons sémantiques à surveiller au gel (contrôle §8.6 du registre) :
`preset_list/create/delete` sont définis pour les presets d'export
immuables (§5.1) ; le preset de pile d'effets de D §2.3 ne doit pas
réutiliser ces noms sans discriminant `kind` déclaré. De même
`template_list` (D) vs `preset_list` (E) vs `effect_catalog` (existant)
sont trois quasi-homonymes pour une IA appelante : descriptions avec
exemples d'appel obligatoires au branchement.

## 5. Critic-loop — attaques contre cette réconciliation

- **« La base 38 n'a pas été recomptée. »** Vrai : périmètre de lecture
  documentaire, aucun code relu. Le 38 vient du plan-registre (registre
  réel lu dans le code le 2026-12-21) et est confirmé par les compteurs
  de A et C. Des agents parallèles écrivent encore : recompter le
  compteur réel du serveur à chaque atterrissage de vague, ne jamais
  recopier le cumul de ce tableau dans un docstring sans vérification.
- **« Le 72 exact est fabriqué. »** Assumé et écrit en §1/§3 : les
  sources disent ~72 (70 par le budget). Le 72 exact exige les 2 outils
  système/intégration ; sans eux, annoncer 70. Présenter 72 comme un
  chiffre des sources serait faux.
- **« Renommer 8 outils sur 12 en A–D, c'est réécrire les vagues. »**
  Non : aucun n'est enregistré ni branché, le renommage avant gel coûte
  une ligne par document ; après enregistrement, ce serait une rupture
  d'API MCP. C'est exactement le gel P0-7 demandé avant codage. Si le
  coordinateur préfère ajouter `read`/`compare`/`restore` comme verbes
  métier au registre, il doit justifier le changement d'annotations ou
  de scope (§3) — pour `read`, il n'y en a pas.
- **« E +22 alors que E ne nomme aucun outil. »** C'est le point faible
  assumé : le rattachement des familles registre à la vague E est une
  décision de cette réconciliation (périmètres identiques :
  export/publication/QA), pas une phrase d'`integration-e.md`. Si le
  coordinateur classe ces familles hors vague E, la séquence s'arrête
  à 50 et les 72 deviennent un palier V2 séparé.
- **Qu'est-ce qui ferait échouer ceci chez l'utilisateur ?** Une IA qui
  choisit entre `template_list`, `preset_list`, `effect_catalog`,
  `qa_catalog_list` sans exemples dans les descriptions, ou un compteur
  docstring faux qui fait échouer les tests de scopes à chaque vague.
  Mitigations : gel des noms ci-dessus avant tout code A–E, compteur
  recompté à l'atterrissage, exemples d'appel par famille.

## 6. Non vérifié

- Aucun code lu, aucun test relancé, aucun serveur MCP exercé : base 38,
  classifications `scopes.py` et compteurs de tests sont rapportés des
  documents sources, pas revérifiés.
- Les noms recommandés en §4 ne sont ni gelés ni enregistrés : gel =
  arbitrage P0-7 (coordinateur/Nlox), enregistrement = branchement par
  vague prouvée, MCP Quantum unique en toute dernière étape.
- Vagues F et G hors périmètre de cette réconciliation (F surtout
  `ui_only`, G aucun outil nouveau, selon la synthèse §4).

# Contrat chroma key IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/chroma_key_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun rendu
réel.

Contexte catalogue 1320 : lignes 311–316 (fond vert/bleu, chroma key,
luma key, incrustation, suppression de couleur) classées
`codee_non_prouvee` via `agent_036/keying.py` (autre zone, non lue ni
modifiée ici). Ce prototype ne remplace pas ce code : il définit le
**contrat IA** au-dessus — paramètres bornés, aperçu obligatoire,
refus fail-closed — avant tout branchement moteur séparé
(FFmpeg/Craft).

## Flux obligatoire en deux temps

Une instance `ChromaKeyContract` tient un registre d'aperçus en
mémoire (protégé par verrou, ≤ 64 en attente, aucune éviction
silencieuse : au-delà, refus `preview_store_full`).

1. **`create_preview(request)`** — valide tout, calcule les
   statistiques sur un échantillon synthétique plafonné
   (≤ 256×256, ≤ 16 384 pixels, canaux normalisés [0, 1]), enregistre
   l'aperçu et renvoie `preview_id`, statistiques, avertissements,
   `render_executed: false`. Aucun pixel n'est réémis : réponse
   mesurée **719 octets** à entrée maximale (testée < 4 096).
2. **`build_apply_plan(request)`** — exige ce `preview_id`,
   `preview_reviewed` strictement `true`, et source + paramètres
   **identiques** à l'aperçu (après normalisation à 1e-6). L'aperçu
   est à **usage unique** : dès la revue déclarée, toute tentative
   le consomme, réussie ou refusée (dérive, demande malformée, gate)
   — pas de sondage répété, pas de rejeu. Seul
   `preview_not_reviewed` refuse sans consommer. Un aperçu d'une
   autre instance, inconnu ou déjà consommé → `preview_required`.

Le succès ne produit qu'un **plan** (`plan_only_no_render`,
`render_executed: false`, `requires_human_approval: true`,
`requires_separate_engine: true`, étapes approbation → moteur séparé
→ QA avant/après). L'aperçu prouve que l'étape d'aperçu a eu lieu
dans cette instance ; ce n'est ni une approbation humaine ni un jeton
de sécurité (`preview_reviewed` est une assertion de l'appelant).

## Paramètres bornés (tous obligatoires, aucun défaut)

Schéma fermé `yourcut.chroma-key/1` : clés inconnues ou manquantes =
refus. Source : `asset_id` borné (aucun chemin/URL), plage de frames
entière bornée (span ≤ 1 000 000), `color_space` déclaré dans
l'ensemble fermé `srgb`/`rec709`.

| Paramètre | Borne | Raison |
|---|---|---|
| `key_color` | triplet RGB [0, 1], spread max−min ≥ 0,25, max ≥ 0,3 | gris/noir/blanc refusés (`key_color_not_chromatic`) : un chroma key exige une couleur franche |
| `tolerance` | (0 ; 0,6] | 0 = aucun effet, > 0,6 mange le sujet |
| `feather` | [0 ; 0,4], `tolerance+feather ≤ 0,8` | transition bornée ; 0 accepté mais averti `hard_edge_no_feather` |
| `spill` | [0 ; 1] | force de suppression du spill |
| `despill` | `off` / `key_channel` / `balanced` | ensemble fermé ; cohérence exigée : `spill > 0` ⇔ mode actif, sinon `spill_despill_inconsistent` |

Cas limites tranchés en fail-closed : `despill=key_channel` avec deux
canaux dominants à égalité (jaune, cyan…) → `despill_channel_ambiguous`
(`balanced` reste accepté) ; NaN/±Inf (`nan_or_inf`), booléens,
chaînes refusés ; bornes jugées **après** normalisation à 1e-6 (une
`tolerance` de 1e-9 s'arrondit à 0 et est refusée, pas acceptée comme
« > 0 »). Chaque refus est une `ChromaKeyContractError` avec `code`
stable.

## Modèle de référence de l'aperçu (simplifié, assumé)

Distance RGB normalisée `d = sqrt(Σ(c−k)²/3)` dans l'espace encodé
déclaré ; alpha 0 si `d ≤ tolerance`, 1 si `d ≥ tolerance+feather`,
smoothstep entre les deux. Spill = excès du canal dominant de la clé
sur les autres canaux, compté seulement sur les pixels non totalement
transparents (le fond retiré ne « spill » pas), seuil d'affectation
0,05 ; correction despill estimée `spill × excès` sur le canal
dominant (`balanced` répartirait aussi sur les autres canaux côté
moteur — ici seule la réduction dominante est chiffrée).
Statistiques fixes : fractions transparent/partiel/opaque, alpha
moyen, fraction affectée par le spill, correction moyenne, excès max,
canal dominant. Avertissements bornés : bord dur, transparent
> 80 % / < 5 %, bord partiel > 25 %, spill > 25 %, spill présent
avec despill off.

**Gates d'application** (sur fractions brutes, pas arrondies) :
aperçu sans aucun pixel retiré → `apply_no_effect` ; transparent
> 95 % ou alpha moyen < 0,05 → `apply_key_eats_frame` (le sujet
serait mangé). Aucun contournement/override dans le contrat.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.chroma_key_sim.test_contract
# Ran 31 tests in 0.199s — OK
```

31 tests : références synthétiques (vert+rouge = 50 % transparent ;
pixel partiel smoothstep vérifié par calcul : d = 0,173205,
alpha = 0,303848 ; spill excès 0,6 → correction moyenne 0,15 ;
spill du fond transparent ignoré ; payload borné à entrée maximale ;
déterminisme), aperçu obligatoire (sans aperçu, autre instance,
non revu sans consommation, rejeu, dérive paramètres/source avec
consommation, demande malformée après revue, registre plein),
gates (sans effet, sujet mangé), bornes et refus (paramètres
manquants/inconnus, bornes, NaN/Inf/booléen/chaîne, clé neutre,
incohérence spill/despill, canal ambigu, valeurs minuscules après
normalisation, schéma fermé sans chemin, source/frames/espace,
pixels invalides/HDR/surplafond, aperçu échoué sans enregistrement).

Passe critique appliquée avant livraison : gates jugés sur fractions
arrondies → valeurs brutes ; `tolerance`/`spill` minuscules arrondis
à 0 mais acceptés → bornes après normalisation + tests ; registre
non protégé en concurrence → verrou ; calcul manuel smoothstep du
test corrigé après échec réel (0,303848, pas 0,303923).

## Non vérifié / hors périmètre (explicite)

- **Aucun rendu réel** : ni FFmpeg (`chromakey`/`despill`), ni Craft,
  ni GPU ; la correspondance entre ce modèle de distance RGB et un
  keyer réel (espace YCbCr, pré-multiplication, décontamination des
  bords, bruit/compression vidéo, flou de mouvement, transparences
  type verre/voile) n'est pas prouvée. Les seuils (spread 0,25,
  gates 95 %/0,05, avertissements) sont des conventions du prototype
  à calibrer sur footage réel.
- **Aucun média réel** : échantillon synthétique fourni par
  l'appelant, un seul échantillon statique (pas de suivi temporel,
  pas de vérification que l'échantillon vient bien de `asset_id` ni
  des frames déclarées — jonction à faire côté moteur/asset).
- **Aucune approbation humaine réelle** : `preview_reviewed` est une
  assertion ; l'UI d'aperçu (image avant/après, carte d'approbation)
  et la persistance des aperçus entre processus restent à construire.
  Le registre en mémoire ne survit ni au redémarrage ni au
  multi-processus.
- Aucune exposition MCP, aucun branchement à `agent_036/keying.py`
  ni aux lignes 311–316 de la matrice (non modifiée ici) : la
  jonction contrat → moteur séparé → QA vidéo entière reste la suite,
  MCP en toute dernière étape.
- Luma key, rotoscopie et suppression d'arrière-plan IA (lignes
  309–310, 314) sont hors périmètre de ce contrat.

## Suite recommandée

Brancher ce contrat devant le moteur séparé choisi pour les lignes
311–316, calibrer les seuils sur un clip fond vert réel avec capture
avant/après, puis seulement exposer l'outil typé via le MCP unique.

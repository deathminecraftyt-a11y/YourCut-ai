# Contrat QC cadence images IA — prototype logique pure

Prototype **non câblé** (`yourcut/catalogue/frame_rate_qc_sim/`) : une IA
déclare la cadence d'un montage (segments, fps, compteurs d'images,
dupliquées/perdues) et reçoit une **proposition de revue** calculée
exactement. Aucun média n'est analysé, aucune conversion ni correction
n'est effectuée, rien n'est appliqué (`appliquee: false`,
`conversion_effectuee: false`). Aucun statut de la matrice 1320 n'est
promu par ce prototype.

## Entrée déclarative (fail-closed)

Objet exact, aucun champ inconnu toléré :

| Champ | Forme exigée |
|---|---|
| `version` | entier exact `1` |
| `duree_totale` | rationnel `{numerateur, denominateur}` réduit, dans (0, 604800] s |
| `fps_cible` | rationnel réduit, dans [1/10, 1000] (ex. `24000/1001`, jamais `23.976`) |
| `segments` | liste de 1 à 512 segments ordonnés, sans chevauchement |

Chaque segment : `id` (`[A-Za-z0-9_-]{1,64}`, unique), `debut`/`fin`
timestamps rationnels (`0 ≤ debut < fin ≤ duree_totale`), `fps_declare`
rationnel borné comme `fps_cible`, et compteurs entiers exacts bornés
[0, 10⁹] : `images_declarees`, `images_dupliquees` (≤ déclarées),
`images_perdues`. Numérateurs bornés à ±10⁹, dénominateurs à 10⁶.

### Refus nommés (`RefusCadenceQC.code`)

`type_invalide`, `champ_inconnu`, `champ_manquant`, `cle_non_texte`,
`chemin_interdit` (toute clé chemin/fichier/url/source/média…),
`conversion_automatique_interdite` (conversion/correction/fps_sortie/
réencodage…), `booleen_deguise`, `flottant_ambigu`,
`rationnel_non_reduit` (forme canonique exigée, zéro = `0/1`),
`valeur_hors_bornes`, `fps_hors_bornes`, `duree_hors_bornes`,
`segments_vides`, `trop_de_segments`, `id_invalide`,
`segment_duplique`, `segments_non_ordonnes`, `chevauchement_segments`,
`timestamp_negatif`, `segment_duree_nulle_ou_negative`,
`segment_hors_duree`, `compteurs_incoherents` (dupliquées > déclarées).

Les trous de couverture ne sont **pas** un refus : ce sont des constats
localisés exactement dans la sortie.

## Calculs exacts (`fractions.Fraction`, aucun flottant)

Par segment : durée déclarée, images attendues (`durée × fps_declare`),
écart d'images (`uniques + perdues − attendues`, ±1 tolérée), durée
attendue vs déclarée et leur écart, fps effectif et écarts (vs déclaré,
vs cible), proportions dupliquées (`dupliquées/déclarées`) et perdues
(`perdues/(uniques+perdues)` ; `null` si dénominateur nul, jamais de
division par zéro), alignement des timestamps sur la grille de cadence.

Ensemble : totaux et proportions globales, couverture exacte, trous
localisés (début/entre/fin), durée attendue totale (segments + trous) vs
déclarée, changements de cadence entre segments consécutifs
(`de`/`vers`/`delta` exacts, niveau `info`).

## Verdict calculé et seuils

- `non_conforme` si un constat `echec` : proportion dupliquées/perdues
  > 5 %, écart d'images > max(2, attendues/200), couverture < 99 %,
  aucune image unique.
- `a_revoir` si un constat `avertissement` : proportions > 1 %, écart
  d'images > 1, écart fps déclaré vs cible > 0,1 % (avertissement au
  plus : un ralenti/VFR volontaire aux compteurs cohérents mérite une
  revue, pas un échec), timestamp non aligné, couverture < 100 %.
- `conforme` sinon. Les seuils sont stricts (`>`), testés aux frontières.

## Sortie bornée, jamais appliquée

Proposition JSON-sérialisable : verdict, rationnels sérialisés en
`{numerateur, denominateur}`, résultats par segment, constats, trous,
changements de cadence et `actions_proposees` (`revue_humaine:…`
uniquement, dédupliquées). Constats/actions/trous/changements plafonnés
à 64 entrées avec `*_total` et `*_tronques` signalés ; le verdict est
calculé sur l'ensemble complet **avant** troncature. Fonction pure :
idempotente, sans mutation de l'entrée (testées).

## Preuves

```bash
cd ~/workspace/YourCut-ai
python3 -m py_compile yourcut/catalogue/frame_rate_qc_sim/*.py \
  yourcut/catalogue/frame_rate_qc_sim/tests/*.py
python3 -m unittest yourcut.catalogue.frame_rate_qc_sim.tests.test_frame_rate_qc
# Ran 21 tests — OK
python3 -m yourcut.catalogue.frame_rate_qc_sim
# == conforme : verdict=conforme appliquee=False constats=0
# == a_revoir : verdict=a_revoir appliquee=False constats=4
# == non_conforme : verdict=non_conforme appliquee=False constats=4
```

## Limites / non-vérifiés

- Déclaratif seulement : rien ne prouve que les compteurs décrivent un
  vrai média ; aucun fichier lu, aucun moteur (MLT/FFmpeg) exercé.
- Seuils de verdict = choix de prototype documentés, non validés sur des
  montages réels ni par Nlox ; pas de seuils configurables par l'appelant.
- Pas de câblage produit, pas de MCP (un seul MCP Quantum, en toute
  dernière étape), aucun statut matrice promu.

# QC letterbox / pillarbox / ratios — prototype logique pure

Prototype déclaratif pour YourCut AI by Quantum : contrôle qualité des
barres noires (letterbox, pillarbox, windowbox) et des ratios à partir
de segments **déjà décrits** par l'hôte. Aucun pixel n'est analysé,
aucun média n'est lu, **aucun recadrage n'est désigné ni appliqué** :
la sortie est une proposition de revue humaine seulement. Aucun outil
MCP n'est exposé (le MCP Quantum unique reste la toute dernière
étape). Aucun statut de la matrice 1320 n'est promu par ce prototype.

Code : `yourcut/catalogue/letterbox_qc_sim/` (`contract.py`,
`__init__.py`, `__main__.py`, `test_contract.py`).

## Entrée (`yourcut.letterbox-qc/1`)

Objet fermé, aucun champ libre, aucun chemin :

| Champ | Type | Règle |
|---|---|---|
| `schema` | texte | exactement `yourcut.letterbox-qc/1` |
| `asset_id` | texte | opaque, `[A-Za-z0-9][A-Za-z0-9._-]{0,127}` (fullmatch) |
| `duration` | rationnel | dans (0, 43200] s |
| `thresholds` | objet fermé | part maximale des barres par intention, rationnel dans [0, 1] |
| `max_output_items` | entier | dans [1, 128], borne chaque liste de sortie |
| `review_only` | booléen | exactement `true` |
| `segments` | liste | 0 à 512 segments ordonnés, sans chevauchement |

Rationnel canonique : `{"num": int, "den": int}`, `den > 0`, fraction
réduite, zéro = `0/1`, `|num| ≤ 10^15`, `den ≤ 10^9`. Tout flottant,
où qu'il apparaisse, est refusé (`flottant_ambigu`) ; un booléen
déguisé en entier aussi (`booleen_deguise`).

Chaque segment est un objet fermé : `start`, `end` (rationnels,
`0 ≤ start < end ≤ duration`), `kind`, `frame {width, height}`,
`content {width, height}`, `margins {top, bottom, left, right}`
(entiers de pixels, cadre/contenu dans [1, 16384], marges dans
[0, 16384]) et `intention`.

Vocabulaires fermés :

- `kind` : `aucune`, `letterbox` (barres haut/bas seulement),
  `pillarbox` (gauche/droite seulement), `windowbox` (deux axes).
- `intention` : `artistique`, `format_source`, `inconnu`.

Géométrie exacte, vérifiée et jamais corrigée ni devinée :

- `left + content.width + right == frame.width`
- `top + content.height + bottom == frame.height`
- le `kind` déclaré doit correspondre aux marges.

## Calculs exacts (rationnels, jamais de flottant)

- Ratios cadre et contenu réduits (`1920×800 → 12/5`).
- Part des barres : `1 − aire_contenu / aire_cadre` (coins windowbox
  comptés une fois), parts verticale et horizontale séparées.
- Asymétries : `|top − bottom| / frame.height`,
  `|left − right| / frame.width`.
- Durée déclarée, durée affectée (segments avec barres) et leurs
  parts de la durée totale ; part des barres pondérée par la durée
  déclarée ; comptes et durées par type ; pire segment (égalité : le
  premier gagne) ; nombre de segments asymétriques et asymétrie max.
- Changements entre segments consécutifs déclarés : ratio contenu
  (liste bornée, avec `adjacent: false` si un trou sépare les deux
  segments), ratio cadre, type ; ratios distincts.

Verdict calculé, sur les seuls segments déclarés :

- `non_conforme` : un segment d'intention `inconnu` dépasse son seuil
  de part de barres ;
- `a_revoir` : un autre dépassement, ou aucun segment déclaré (rien
  d'évalué n'est pas « conforme ») ;
- `conforme` : aucun dépassement. L'égalité au seuil est conforme
  (dépassement strict). Seuil 0 : toute barre dépasse ; seuil 1 :
  jamais dépassé (le contenu occupe au moins 1 px).

Avertissements bornés à 6, dans cet ordre, troncature signalée
(`warnings_truncated`, `warnings_omitted_count`) :
`aucun_segment_declare`, `intention_inconnue_presente`,
`couverture_partielle` (déclaré < durée totale : le verdict ne couvre
pas le reste), `barres_asymetriques` (asymétrie max > 1/50 de l'axe ;
un écart de centrage de 1 px est compté mais pas averti),
`part_barres_elevee` (part pondérée > 1/4),
`changements_de_ratio_multiples` (≥ 3), `windowbox_present`,
`plafond_segments_atteint`.

## Sortie (`yourcut.letterbox-qc-report/1`)

Rapport JSON-sérialisable à rationnels canoniques : agrégats ci-dessus,
`segment_summaries` et `ratio_changes` bornés par `max_output_items`
avec `*_truncated` / `*_omitted_count`, et `review_proposal` :
`action: revue_humaine_seulement`, items au-delà du seuil (avec seuil
et excès exacts), bornés et troncature signalée,
`recadrage_designe: false`, `recadrage_automatique: false`.
`pixels_analyzed: false`, `media_read: false`.

## Refus nommés (fail-closed)

`LetterboxQcError.code` stable pour l'appelant IA : `invalid_request`,
`invalid_schema`, `invalid_asset_id`, `invalid_duration`,
`invalid_type`, `invalid_key`, `invalid_kind`, `invalid_intention`,
`unknown_keys`, `missing_keys`, `chemin_interdit` (clé de
chemin/accès où qu'elle soit), `recadrage_automatique_interdit` (clé
de recadrage présente, même à `false`), `revue_seulement_requise`,
`booleen_deguise`, `flottant_ambigu`, `rationnel_non_canonique`,
`rationnel_hors_bornes`, `dimensions_hors_bornes`,
`marges_hors_bornes`, `geometrie_incoherente`,
`type_incoherent_avec_geometrie`, `seuil_hors_bornes`,
`param_out_of_bounds`, `segment_hors_duree`, `segment_duplique`
(même intervalle, même avec une autre géométrie),
`segments_non_ordonnes`, `chevauchement_segments`,
`too_many_segments`, `request_too_deep`, `request_too_large`.

Aucune correction, fusion, clipping, tri ni troncature silencieuse de
l'entrée. Fonction pure : idempotente, ne mute jamais son entrée.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.letterbox_qc_sim.test_contract -v
python3 -m py_compile yourcut/catalogue/letterbox_qc_sim/*.py
python3 -m yourcut.catalogue.letterbox_qc_sim
```

La démo enchaîne un letterbox artistique 1920×800 (part 7/27 > seuil
1/4) et un pillarbox d'intention inconnue (part 1/4 > seuil 1/10) :
verdict `non_conforme`, un changement de ratio contenu.

## Limites / non vérifiés

- Les marges et dimensions sont **déclarées** : rien ne prouve
  qu'elles décrivent un média réel ; la détection sur pixels relèvera
  d'un moteur séparé, hors de ce prototype.
- La couleur des barres (noir ou autre) n'est pas décrite : « barres »
  signifie ici marges géométriques hors contenu.
- Seuils d'avertissement (1/50, 1/4, 3 changements) : constantes du
  prototype, à valider sur des cas réels avant tout usage produit.
- Pas d'intégration produit, pas de MCP, pas de recadrage : revue
  humaine seulement, par contrat.

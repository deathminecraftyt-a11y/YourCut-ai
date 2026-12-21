# QC artefacts de compression — prototype de contrat (logique pure)

Prototype déclaratif : un hôte (futur moteur séparé) déclare des
segments où des artefacts de compression ont **déjà été mesurés
ailleurs** ; le contrat valide, calcule exactement et propose une
**revue humaine seulement**. Aucun pixel analysé, aucun média lu,
aucun réencodage, aucune correction automatique, aucun outil MCP
(le MCP Quantum unique reste la toute dernière étape). Aucun statut
de la matrice 1320 n'est promu par ce prototype.

Code : `yourcut/catalogue/compression_artifact_qc_sim/`
(`contract.py`, `__init__.py`, `__main__.py`, `test_contract.py`).

## Entrée (`yourcut.compression-artifact-qc/1`)

Objet fermé, aucune clé inconnue ni manquante :

| Champ | Contrat |
|---|---|
| `schema` | exactement `yourcut.compression-artifact-qc/1` |
| `asset_id` | identifiant opaque borné (`[A-Za-z0-9][A-Za-z0-9._-]{0,127}`), jamais un chemin/URL |
| `duration` | rationnel canonique, dans (0, 43200] s |
| `encoding.codec` | vocabulaire fermé : `h264`, `h265`, `av1`, `vp9`, `mpeg2`, `inconnu` (descriptif, aucune causalité inférée) |
| `encoding.bitrate_kbps` | entier strict dans [1, 1 000 000] (déclaré, descriptif) |
| `severity_thresholds` | un seuil rationnel dans [0, 1] par type, les 4 types requis |
| `max_over_ratio` | rationnel dans [0, 1] : tolérance de proportion de durée en dépassement |
| `max_review_items` | entier strict dans [1, 128] |
| `review_only` | exactement `true` |
| `segments` | liste de 0 à 512 segments, ordonnés, sans chevauchement (adjacents acceptés) |

Segment (objet fermé) : `start`, `end` (rationnels, dans
[0, `duration`], `start < end`), `kind` fermé (`blocage`, `banding`,
`ringing`, `perte_detail`), `severity` rationnelle dans (0, 1]
(une sévérité nulle pour un artefact déclaré est incohérente :
refus), `confidence` rationnelle dans [0, 1].

Tous les temps et scores sont des rationnels canoniques
`{"num", "den"}` (`den > 0`, fraction réduite, zéro = `0/1`,
|num| ≤ 10^15, den ≤ 10^9). Les flottants sont refusés
(`flottant_ambigu`) : aucun binaire approché ne décide d'un seuil.

## Calculs exacts et verdict calculé

Arithmétique `fractions.Fraction`, sorties en rationnels canoniques :

- durée affectée par type (`by_kind` : compte, durée, compte et durée
  en dépassement, sévérité maximale ou `null`) ;
- pire segment : sévérité maximale, puis durée maximale, puis premier
  déclaré (égalité déterministe documentée) ;
- dépassement : sévérité **strictement** supérieure au seuil du type
  (égalité = conforme) ; excès de sévérité exact par segment ;
- proportion au-delà des seuils : `over_threshold_ratio` =
  durée en dépassement / durée totale ;
- verdict **calculé**, jamais déclaré : `conforme` si aucun
  dépassement ; `non_conforme` si `over_threshold_ratio` dépasse
  strictement `max_over_ratio` (égalité = dans la tolérance) ;
  `a_revoir` sinon. Cas limites assumés : `max_over_ratio = 0` rend
  tout dépassement `non_conforme` ; `max_over_ratio = 1` ne produit
  jamais `non_conforme` par la proportion (choix de l'appelant).

La sortie (`yourcut.compression-artifact-qc-report/1`) contient une
`review_proposal` (`action: revue_humaine_seulement`) listant les
segments en dépassement dans l'ordre déclaré, bornée par
`max_review_items` avec `truncated`/`omitted_count` explicites ; le
verdict utilise toujours **tous** les dépassements, pas la liste
bornée. `correction_appliquee` et `reencodage_applique` valent
toujours `false`, comme `pixels_analyzed` et `media_read`.

Avertissements bornés (≤ 8, `warnings_truncated` signalé ; 6 codes
possibles aujourd'hui, donc troncature actuellement inatteignable) :
`aucun_segment_declare`, `codec_inconnu`,
`confiance_faible_presente` (confiance < 1/2),
`severite_maximale_presente` (sévérité = 1),
`part_importante_de_la_duree` (déclaré > 1/10 de la durée),
`plafond_segments_atteint`. Un avertissement n'est jamais un verdict.

## Refus nommés (fail-closed)

`CompressionArtifactQcError.code` stable, aucune correction, fusion,
clipping, tri ni troncature silencieuse de l'entrée :

- structure : `invalid_request`, `invalid_schema`, `unknown_keys`,
  `missing_keys`, `invalid_key`, `request_too_deep`,
  `request_too_large`, `invalid_asset_id`, `invalid_type`,
  `revue_seulement_requise` ;
- accès/correction : `chemin_interdit` (clés `path`, `url`,
  `chemin`… où qu'elles apparaissent), 
  `correction_automatique_interdite` (clés `auto_fix`, `reencode`,
  `deband`, `action`, `export`… présentes = refus, même à `false` ;
  les variantes non listées tombent sous `unknown_keys`) ;
- nombres : `booleen_deguise` (`True` n'est pas `1`),
  `flottant_ambigu`, `rationnel_non_canonique`,
  `rationnel_hors_bornes`, `invalid_duration`, `debit_hors_bornes`,
  `seuil_hors_bornes`, `param_out_of_bounds` ;
- segments/scores : `invalid_kind`, `invalid_codec`,
  `severite_hors_bornes`, `severite_nulle_incoherente`,
  `confiance_hors_bornes`, `segment_hors_duree`,
  `segment_duplique`, `segments_non_ordonnes`,
  `chevauchement_segments`, `too_many_segments`.

`evaluate(request)` est pure : idempotente, ne mute jamais son
entrée, aucun état, aucun accès fichier/réseau.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.compression_artifact_qc_sim.test_contract
python3 -m py_compile yourcut/catalogue/compression_artifact_qc_sim/*.py
python3 -m yourcut.catalogue.compression_artifact_qc_sim
```

Résultats à la création : 23 tests OK ; `py_compile` OK ; démo
déterministe : blocage 4 s en dépassement sur 60 s
(`over_threshold_ratio = 1/15 > 1/20`) → verdict `non_conforme`,
banding sous le seuil non listé en revue.

## Limites / non vérifiés

- Prototype de contrat seulement : aucune mesure réelle d'artefact,
  aucun moteur de détection, aucun média, aucune intégration produit
  ou MCP ; la qualité des sévérités/confiances déclarées relève de
  l'hôte mesureur, non vérifiée ici.
- Les seuils par type et `max_over_ratio` sont fournis par
  l'appelant ; aucune valeur « métier » n'est validée par ce
  prototype. Codec/débit sont descriptifs : le contrat n'affirme
  aucun lien causal avec les artefacts.
- Un même intervalle ne peut porter qu'un seul type (chevauchement
  refusé) : un hôte mesurant blocage + banding simultanés devra
  découper ou un futur contrat devra admettre des couches.
- Non vérifiés : appareil réel, intégration YourCut, comportement
  sous un appelant IA réel.

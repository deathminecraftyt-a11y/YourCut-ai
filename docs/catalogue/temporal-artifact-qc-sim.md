# Prototype — contrat QC artefacts temporels IA (logique pure)

Zone : `yourcut/catalogue/temporal_artifact_qc_sim/`
(`qc.py`, `fixtures.py`, `__main__.py`, `tests/`).
Prototype **non câblé** : aucun produit, aucun MCP, aucune matrice promue.

## But et limites de périmètre

QC **déclaratif** d'artefacts temporels **déjà mesurés par l'hôte** et
déclarés par segments : `scintillement`, `ghosting` (images fantômes /
traînées), `saccades` (à-coups de mouvement). Le module ne lit aucun
fichier, n'analyse aucun média, ne mesure aucun artefact réel et ne
corrige **jamais** automatiquement. Il calcule exactement les durées
affectées, le pire segment et les proportions au-delà des seuils
déclarés, puis propose une revue humaine.

Hors périmètre (zones voisines, non dupliquées) : échantillons de
luminance et clignotements (flash QC), interpolation d'images,
stabilisation, artefacts de compression, bruit image. Ici, aucun
échantillon, aucun pixel : uniquement des segments typés avec score
déclaré. Aucune conclusion de conformité ni d'innocuité : même sans
alerte, le verdict dit seulement « aucun dépassement des seuils
déclarés sur les segments fournis », jamais « propre » ni « sans
artefact ». L'absence de segment déclaré ne prouve rien (avertissement
explicite quand la liste est vide).

## Contrat d'entrée (fail-closed)

Demande fermée (dict JSON-like), champs fermés à chaque niveau :

| Champ | Règle |
|---|---|
| `asset_id` | opaque `[A-Za-z0-9_.:-]`, 1–128 car., sans `..`, sans chemin |
| `profile` | fermé : seul `provisoire_v1` (provisoire, sans valeur normative) |
| `duration_seconds` | rationnel exact `{num, den}`, dans (0, 86 400] s |
| `thresholds.score_attention_min` | rationnel exact dans (0, 1] |
| `thresholds.score_critique_min` | rationnel exact dans (0, 1], **strictement supérieur** au seuil d'attention |
| `thresholds.proportion_attention_max` | rationnel exact dans [0, 1] |
| `thresholds.proportion_critique_max` | rationnel exact dans [0, 1], **≤** `proportion_attention_max` |
| `segments` | liste bornée (≤ 5 000), peut être vide |
| `segments[].debut` / `.fin` | rationnels exacts, `fin > debut`, dans [0, durée] |
| `segments[].type` | fermé : `scintillement` \| `ghosting` \| `saccades` |
| `segments[].score` | rationnel exact dans [0, 1] |
| `claimed_verdict` (optionnel) | fermé (`propre`/`a_risque`/`inconnu`), **jamais cru** : ignoré + avertissement |

Refus nommés (`TemporalArtifactQcRefusal.code`, aucun résultat partiel) :
`CHAMP_INCONNU`, `CHAMP_MANQUANT`, `CHEMIN_INTERDIT`
(`path`/`url`/`file`/…, insensible à la casse, à tout niveau),
`CORRECTION_AUTOMATIQUE_INTERDITE`
(`auto_correct`/`apply`/`delete_segments`/`deflicker`/…, à tout niveau),
`FLOTTANT_AMBIGU_INTERDIT` (tout flottant, y compris `0.5`, `NaN`,
`inf`), `TYPE_INVALIDE` (dont booléen déguisé en nombre),
`RATIONNEL_INVALIDE` (`den ≤ 0`, bornes exactes dépassées :
`|num| ≤ 10^12`, `den ≤ 10^6`), `VALEUR_HORS_BORNES`,
`ASSET_ID_INVALIDE`, `PROFIL_INCONNU`, `TYPE_ARTEFACT_INCONNU`,
`SEGMENT_DUREE_INVALIDE`, `SEGMENT_HORS_DUREE`, `SEGMENT_DUPLIQUE`
(même début/fin/type), `SEGMENTS_NON_ORDONNES` (débuts non monotones,
jamais triés en silence), `SEGMENTS_CHEVAUCHANTS` (tout chevauchement,
même entre types différents ; le contact `fin == début suivant` est
admis), `SEUILS_INCOHERENTS`, `VERDICT_REVANDIQUE_INVALIDE`,
`TROP_SEGMENTS`.

Conséquence assumée du non-chevauchement : des artefacts simultanés de
types différents ne sont pas représentables tels quels ; l'hôte doit
découper ou déclarer le type dominant par plage. C'est un choix
fail-closed du prototype (durées additionnables sans double compte),
pas une affirmation sur les médias réels.

## Calculs exacts et verdict

Arithmétique `fractions.Fraction` de bout en bout ; toutes les durées,
scores et proportions de sortie sont des rationnels réduits
`{num, den}`.

- Durée affectée par type (les trois types toujours présents en
  sortie, même à zéro) et au total, proportion de la durée totale.
- Durée/proportion **d'attention** : segments de score ≥ seuil
  d'attention (l'égalité compte) ; durée/proportion **critique** :
  score ≥ seuil critique. La durée critique est incluse dans la durée
  d'attention (seuils emboîtés).
- Pire segment global et pire score par type ; en cas d'égalité de
  score, le segment le plus précoce gagne.
- Verdict **toujours calculé** :
  - `alerte_a_revoir` si proportion critique > `proportion_critique_max`
    **ou** proportion d'attention > `proportion_attention_max`
    (une proportion égale au maximum ne le dépasse pas) ;
  - sinon `revue_recommandee` si au moins un segment atteint le seuil
    d'attention ;
  - sinon `aucun_depassement_des_seuils_declares`.

## Sortie (proposition seulement)

`proposal_only: true`, `applied: false`, `auto_correction: false`,
`confidence: declare_non_verifie`, écho des seuils, totaux exacts par
type et globaux, pire segment, segments à revoir (score ≥ attention,
pire score d'abord puis début croissant, niveau `attention`/`critique`)
bornés à 200 avec `segments_a_revoir_total` et
`segments_a_revoir_tronques` exacts, avertissements triés et bornés
(ensemble fermé de codes), recommandations de revue humaine, disclaimer
français. Rien n'est appliqué ; une correction future exigerait un plan
exact, un aperçu et une approbation humaine — hors prototype.
Idempotent, sans mutation de l'entrée.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.temporal_artifact_qc_sim.tests.test_temporal_artifact_qc -v
python3 -m py_compile yourcut/catalogue/temporal_artifact_qc_sim/*.py yourcut/catalogue/temporal_artifact_qc_sim/tests/*.py
python3 -m yourcut.catalogue.temporal_artifact_qc_sim
```

Résultats constatés à la création : voir le rapport de mission
(nombre de tests, démo des quatre fixtures calme/revue/alerte/propre
revandiqué mais alerte).

## Limites et non-vérifiés

- Scores et segments **déclarés non vérifiés** : aucune mesure réelle,
  aucun média, aucune validation sur contenu réel.
- Seuils **globaux** (mêmes pour les trois types) et profil
  `provisoire_v1` sans valeur normative ; la sémantique du score par
  type reste à définir par l'hôte mesureur.
- Non-chevauchement imposé (voir ci-dessus) ; pas de segments
  multi-types simultanés, pas de confiance par segment, pas de
  pondération par durée dans le pire segment (score seul).
- Non câblé au produit ni au MCP Quantum (un seul MCP, à la toute fin) ;
  aucun statut de la matrice 1320 promu par ce prototype.

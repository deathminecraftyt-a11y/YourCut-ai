# QC plans noirs / blancs / gelés — contrat déclaratif IA (prototype pur)

> Prototype logique pure du catalogue 1320. Aucun pixel analysé, aucun
> média lu, aucune coupe ni suppression automatique, aucun outil MCP
> (le MCP Quantum unique reste la toute dernière étape). Aucun statut
> de matrice n'est promu par ce prototype.

Code : `yourcut/catalogue/black_freeze_qc_sim/` (`contract.py`,
`__init__.py`, `__main__.py`, `test_contract.py`).

## Rôle

Un futur moteur séparé (hôte) détectera les plans noirs, blancs ou
gelés. Ce contrat borne ce qu'il peut **déclarer** et calcule un
verdict QC exact, puis propose une **revue humaine seulement** :
aucun segment n'est désigné pour suppression, aucune coupe n'est
proposée ni exécutée (`suppression_designee: false`,
`coupe_automatique: false` dans chaque rapport).

Distinct des zones voisines : analyse de scènes, scènes/silences,
netteté/exposition, flash QC, pacing/highlights. Ici, uniquement le
QC déclaratif de segments noir/blanc/gelé déjà décrits.

## Entrée (`yourcut.black-freeze-qc/1`)

Objet fermé, aucun champ inconnu ni manquant, aucun défaut :

| Champ | Forme |
|---|---|
| `schema` | `"yourcut.black-freeze-qc/1"` exact |
| `asset_id` | identifiant opaque borné `[A-Za-z0-9._-]{1,128}` — aucun chemin/URL |
| `duration` | rationnel canonique, secondes, dans (0, 43200] |
| `thresholds` | `{transition, effet, inconnu}` : seuil de durée max par intention déclarée, rationnel dans (0, duration] |
| `max_review_items` | entier strict 1..128 (borne la liste de revue en sortie) |
| `review_only` | `true` booléen exact (`1` refusé) |
| `segments` | liste ordonnée, 0..512 segments |

Chaque segment est un objet fermé :

| Champ | Forme |
|---|---|
| `start`, `end` | rationnels canoniques, `0 <= start < end <= duration` |
| `kind` | vocabulaire fermé : `noir`, `blanc`, `gele` |
| `luminance`, `variation` | rationnels canoniques dans [0, 1] |
| `intention` | vocabulaire fermé : `transition`, `effet`, `inconnu` |

### Rationnels exacts

Tout temps et toute mesure s'écrivent `{"num": int, "den": int}` avec
`den > 0`, fraction réduite, zéro = `0/1`, `|num| <= 10^15`,
`den <= 10^9`. Tout flottant est refusé (`flottant_ambigu`) : un
`0.1` binaire ne décide jamais d'un seuil. Les booléens déguisés en
entiers sont refusés (`booleen_deguise`). Tous les calculs sont faits
en `fractions.Fraction` et ressortent en rationnels canoniques.

### Cohérence type ↔ mesures (bornes inclusives, exactes)

- `noir` : luminance ≤ 1/20, sinon `luminance_incoherente_avec_type`.
- `blanc` : luminance ≥ 19/20, sinon même refus.
- `gele` : variation ≤ 1/100, sinon
  `variation_incoherente_avec_type`.

### Ordre et unicité

Segments strictement ordonnés par début croissant, adjacence permise
(`end` = début suivant). Refus nommés, sans tri/fusion/clipping
silencieux : `segments_non_ordonnes`, `segment_duplique` (même
début/fin/type), `chevauchement_segments`, `segment_hors_duree`.

### Clés interdites partout (récursif, profondeur et taille bornées)

- Chemins/accès (`path`, `file`, `url`, `chemin`, …) :
  `chemin_interdit`.
- Coupe/suppression (`auto_cut`, `cut`, `delete`, `suppression`, …),
  quelle que soit leur valeur : `coupe_automatique_interdite`.

Autres refus nommés : `unknown_keys`, `missing_keys`,
`invalid_schema`, `invalid_asset_id`, `invalid_duration`,
`invalid_kind`, `invalid_intention`, `luminance_hors_bornes`,
`variation_hors_bornes`, `rationnel_non_canonique`,
`rationnel_hors_bornes`, `seuil_hors_bornes`, `param_out_of_bounds`,
`too_many_segments`, `request_too_large`, `request_too_deep`,
`revue_seulement_requise`, `invalid_request`, `invalid_type`,
`invalid_key`. Erreur : `BlackFreezeQcError` avec `.code` stable.

## Sortie (`yourcut.black-freeze-qc-report/1`)

Calculs exacts : durée totale déclarée, part de la durée totale
(`declared_ratio`), nombre et durée par type (les trois types,
zéros inclus), plus long segment (égalité : le premier), segments
au-delà du seuil de leur intention (dépassement strict : égalité =
conforme) avec excès exact.

Verdict calculé :

- `conforme` : aucun dépassement ;
- `a_revoir` : dépassement(s) d'intention connue seulement
  (`transition`/`effet`) ;
- `non_conforme` : au moins un dépassement d'intention `inconnu`.

Avertissements bornés (≤ 8, ordre fixe, `warnings_truncated`) :
`aucun_segment_declare`, `intention_inconnue_presente`,
`part_importante_de_la_duree` (part > 1/10),
`plafond_segments_atteint`.

`review_proposal` : `action: "revue_humaine_seulement"`, items bornés
par `max_review_items` ; troncature explicitement signalée
(`truncated`, `omitted_count`, `items_total`) — jamais silencieuse.
`pixels_analyzed: false`, `media_read: false`.

`evaluate(request)` est pure et sans état : idempotente, ne mute
jamais son entrée.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.black_freeze_qc_sim.test_contract -v
python3 -m py_compile yourcut/catalogue/black_freeze_qc_sim/*.py
python3 -m yourcut.catalogue.black_freeze_qc_sim
```

## Limites / non-vérifiés

- Déclaratif seulement : la véracité des segments, de la luminance et
  de l'intention relève du futur moteur hôte ; rien ne prouve qu'un
  segment déclaré `noir` l'est dans le média réel.
- Liste vide = `conforme` + avertissement `aucun_segment_declare` :
  un détecteur en panne qui ne déclare rien n'est pas distingué d'une
  vidéo propre — à traiter côté hôte.
- Les constantes de cohérence (1/20, 19/20, 1/100) et le seuil
  d'avertissement 1/10 sont des choix de contrat du prototype, pas
  des mesures sur médias réels.
- `warnings_truncated` est défensif : avec 4 avertissements possibles
  et un plafond de 8, il vaut toujours `false` aujourd'hui.
- Aucune intégration produit, aucun MCP, aucun média réel testé.

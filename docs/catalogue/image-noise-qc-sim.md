# QC bruit / grain image — prototype de contrat déclaratif

Prototype logique pure : `yourcut/catalogue/image_noise_qc_sim/`
(`contract.py`, `__init__.py`, `__main__.py`, `test_contract.py`).

## Périmètre

QC **déclaratif** du bruit/grain **déjà mesuré ailleurs**, par segments :
niveau déclaré, type fermé, intention créative déclarée. Ce prototype
ne lit aucun pixel, aucun média, aucun fichier, aucun réseau,
n'expose aucun outil MCP (le MCP Quantum unique reste la toute
dernière étape, quand tout sera fini et prouvé) et **ne débruite ni
ne corrige rien** : la sortie est une proposition de revue humaine
seulement, jamais appliquée (`applied: false` partout).

Distinct des zones voisines : débruitage vidéo (traitement),
restauration image, netteté/exposition, artefacts de compression.
Ici, aucune mesure n'est produite et aucun traitement n'est proposé
au-delà de « confirmer l'intention ou envisager un débruitage
manuel » (`proposal` fermée, `applied: false`).

## Contrat d'entrée (`yourcut.image-noise-qc/1`)

- `schema` exact, `asset_id` opaque (lettres/chiffres/`._-`, aucun
  chemin, aucun `..`), `review_only` exactement `true`,
  `max_review_items` entier dans [1, 128].
- `duration` rationnelle canonique dans (0, 43200] s.
- `thresholds` : un seuil de niveau par intention, rationnel dans
  [0, 1], avec cohérence exigée
  `propre_attendu ≤ inconnu ≤ grain_creatif`
  (sinon `seuils_incoherents`).
- `segments` : 1 à 512 segments, chacun exactement
  `{start, end, noise_type, level, intention}`.
  - `noise_type` fermé : `luminance`, `chrominance`,
    `grain_argentique`, `impulsionnel`, `motif_fixe`.
  - `intention` fermée : `propre_attendu`, `inconnu`,
    `grain_creatif`. `impulsionnel`/`motif_fixe` déclarés
    `grain_creatif` = `intention_incoherente` (un défaut capteur
    n'est pas un grain créatif).
  - `level` rationnel canonique dans [0, 1] ; temps rationnels
    canoniques. Tout flottant (NaN/inf compris) est refusé
    (`flottant_ambigu`) ; les booléens déguisés en entiers sont
    refusés (`entier_invalide`).
  - Segments ordonnés par début croissant, sans chevauchement
    (adjacence `end == start` suivant autorisée), sans doublon
    `[start, end]`, dans la durée, `end > start`. Liste vide =
    `segments_vides` : l'absence de mesure n'est pas une conformité.

Fail-closed, refus nommés (`ImageNoiseQcError.code`) : champs
inconnus/manquants, clés de chemin (`chemin_interdit`), clés de
correction/débruitage automatique présentes quelle que soit leur
valeur (`correction_automatique_interdite`), rationnels non
canoniques ou hors bornes, type/intention hors ensembles fermés,
segments non ordonnés/dupliqués/chevauchants/hors durée, demande
trop profonde ou démesurée. Aucune correction, fusion, clipping ni
troncature silencieuse de l'entrée.

## Calculs exacts (Fraction, sortie rationnelle canonique)

- Durée affectée, ratio de couverture, durée non couverte.
- Pire segment : niveau maximal (égalité : premier début), avec son
  seuil d'intention et son excès exact. Le pire niveau peut être un
  grain créatif toléré : `beyond_threshold` le distingue.
- Écarts adjacents : nombre de paires, écart temporel maximal,
  écart de niveau absolu maximal et sa paire, nombre de sauts
  (> 1/4). Sans paire, ces champs valent `null`.
- Par intention : seuil, nombre/durée de segments, nombre/durée
  au-delà du seuil, proportion au-delà rapportée à la durée totale
  et à la durée de l'intention (`null` si l'intention est absente).
- Verdict calculé : `conforme` si aucun dépassement ; `a_revoir` si
  excès maximal ≤ 1/10 **et** proportion de durée au-delà ≤ 1/20 ;
  sinon `non_conforme`. Au seuil exactement = pas de dépassement.
- Revue : segments au-delà de leur seuil, excès décroissant puis
  début croissant, bornée par `max_review_items`, troncature
  signalée (`review_truncated`, `review_omitted_count`).
- Avertissements bornés (8 max, `warnings_truncated`) :
  `intention_inconnue_presente`, `saut_niveau_adjacent`,
  `type_defaut_present`, `grain_creatif_proche_du_seuil`
  (à ≤ 1/20 sous le seuil), `mesure_partielle_de_la_duree`.

`evaluate(request)` est pure, idempotente et ne mute pas son entrée.

## Preuves

Depuis `~/workspace/YourCut-ai` :

- `python3 -m unittest yourcut.catalogue.image_noise_qc_sim.test_contract`
  → 18 tests, OK (calculs exacts du scénario démo, bornes exactes du
  verdict, refus nommés, idempotence, non-mutation).
- `python3 -m py_compile` sur les 4 fichiers → OK.
- `python3 -m yourcut.catalogue.image_noise_qc_sim` → rapport JSON
  déterministe : grain créatif 3/10 toléré (seuil 2/5), chrominance
  d'intention inconnue 1/2 en excès 3/10, verdict `non_conforme`,
  couverture 11/12, saut adjacent 9/20 signalé.

Passe critic-loop (adversariale) : NaN refusé comme flottant, type
non hachable refusé sans crash, demande auto-référente coupée par la
borne de profondeur, bornes exactes du verdict testées des deux
côtés. Aucune faille ouverte trouvée ; limites assumées ci-dessous.

## Limites / non-vérifiés

- Prototype déclaratif seulement : aucune mesure réelle de bruit,
  aucune validation perceptuelle des constantes (1/10, 1/20, 1/4,
  1/20) — ce sont des choix de contrat, pas des vérités mesurées.
- La cohérence type/intention et l'ordre des seuils sont des règles
  déclaratives inventées pour le contrat, à valider par Nlox avant
  tout usage produit.
- Le classement de revue trie par excès seul : un long segment
  modérément en excès passe après un court segment très en excès.
- `warnings_truncated` est défensif : 5 codes possibles au plus
  aujourd'hui, sous la borne de 8.
- Aucun statut de la matrice 1320 n'est promu par ce prototype ;
  aucun commit, push, MCP ni code produit.

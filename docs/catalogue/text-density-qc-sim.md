# QC densité de texte à l'écran — prototype déclaratif

Prototype logique pure (`yourcut/catalogue/text_density_qc_sim/`). Il évalue
la densité de texte **déclarée** par des blocs déjà décrits : aucune lecture
de pixels, aucun média ouvert, aucun OCR, aucune réécriture ni suppression
de texte. La sortie est une **proposition de revue seulement**
(`appliquee: false`), jamais appliquée. Aucun statut de la matrice 1320
n'est promu par ce prototype.

## Entrée (fail-closed)

Requête exacte, aucun champ inconnu :

- `duree_totale_ms` : entier exact, 1 à 86 400 000 (24 h).
- `politique` : seuils exacts —
  - `aire_bloc_max`, `aire_simultanee_max` : rationnels `{numerateur, denominateur}` dans (0, 1] ;
  - `mots_par_seconde_max` : rationnel dans (0, 100] ;
  - `blocs_simultanes_max` : entier 1 à 512 ;
  - `chevauchement` : `autorise` | `interdit_meme_role` | `interdit_tout` ;
  - `seuil_avertissement` : rationnel dans (0, 1], fraction de la limite
    au-delà de laquelle un avertissement est émis sans dépassement.
- `blocs` : liste de 0 à 512 blocs. Chaque bloc, champs exacts :
  - `id` : `[A-Za-z0-9_-]{1,64}`, unique ;
  - `role` fermé : `titre`, `sous_titre`, `legende`, `etiquette`,
    `bandeau`, `avertissement` ;
  - `debut_ms`, `fin_ms` : entiers exacts, `0 ≤ debut < fin ≤ duree_totale_ms` ;
  - `boite` : `x`, `y`, `largeur`, `hauteur` rationnels normalisés,
    largeur/hauteur > 0, boîte entièrement dans l'écran ;
  - exactement **un** de : `texte` (brut borné, 1 à 500 caractères, sans
    contrôle ni format invisible) **ou** `metriques`
    `{mots, caracteres}` déclarées (caractères = total espaces compris,
    donc `caracteres ≥ 2·mots − 1`).

Refus nommés (code seul, le texte brut n'est jamais échoé) :
`champ_inconnu`, `champ_manquant`, `chemin_interdit` (champ chemin, id ou
texte en forme de chemin), `correction_automatique_interdite`,
`booleen_deguise_interdit`, `flottant_ambigu_interdit`, `role_inconnu`,
`boite_hors_ecran`, `bloc_hors_duree`, `duree_bloc_invalide`,
`id_duplique`, `bloc_duplique` (contenu exact dupliqué),
`chevauchement_temporel_interdit` (selon la politique),
`texte_et_metriques_ambigus`, `metriques_incoherentes`, `texte_vide`,
`texte_hors_bornes`, `texte_controle_interdit`, `trop_de_blocs`,
`imbrication_excessive`, `politique_invalide`,
`politique_chevauchement_inconnue`, etc.

## Calculs exacts

Arithmétique rationnelle (`fractions.Fraction`), aucun flottant :

- aire d'un bloc = `largeur × hauteur` ; **aire totale** = somme des blocs ;
- balayage des segments élémentaires entre instants d'événements,
  intervalles semi-ouverts `[debut, fin)` : deux blocs qui se touchent ne
  sont jamais simultanés ;
- **aire simultanée maximale** = somme des aires actives du pire segment
  (somme, pas union géométrique : du texte empilé compte double, c'est la
  densité lue) ;
- **mots par seconde d'affichage** par bloc = `mots × 1000 / durée_ms` ;
  taux simultané = somme des taux des blocs actifs ;
- **blocs simultanés max**, **pire segment** (aire, puis blocs, puis taux,
  puis instant le plus tôt — déterministe), couverture temporelle (union
  des durées d'affichage), totaux mots/caractères.
- caractères du texte brut = points de code, espaces de bord compris ;
  mots = découpage sur espaces.

## Verdict et bornes de sortie

- `non_conforme` si au moins un dépassement (aire bloc, taux bloc, aire
  simultanée, blocs simultanés, taux simultané) ;
- sinon `a_revoir` si au moins un avertissement (mesure > seuil × limite) ;
- sinon `conforme`.
- Dépassements et avertissements bornés à 32 entrées chacun, avec
  `*_total` et `*_tronques` signalés ; le verdict est calculé avant
  troncature.
- Idempotent, entrée jamais mutée, texte brut absent de la sortie.

## Limites assumées

- Déclaratif seulement : la boîte et les métriques sont crues sur parole,
  rien ne vérifie le rendu réel (police, retour à la ligne, contraste).
- Un bloc `texte` et un bloc `metriques` de même géométrie/instants ne sont
  pas détectés comme doublons exacts (contenus non comparables).
- Pas de lisibilité par rôle au-delà des seuils globaux de la politique.
- Non vérifié : intégration produit, MCP (dernière étape seulement),
  appareil réel, matrice 1320 (aucun statut promu).

## Preuves

```bash
cd ~/workspace/YourCut-ai
python3 -m unittest yourcut.catalogue.text_density_qc_sim.tests.test_text_density_qc -v
python3 -m py_compile yourcut/catalogue/text_density_qc_sim/*.py \
  yourcut/catalogue/text_density_qc_sim/tests/*.py
python3 -m yourcut.catalogue.text_density_qc_sim
```

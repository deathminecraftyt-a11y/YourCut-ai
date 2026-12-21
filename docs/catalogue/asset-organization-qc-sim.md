# QC organisation d'assets IA — prototype pur (simulation)

Prototype logique pure, mémoire seulement. Aucun branchement produit,
aucun MCP, aucun commit, aucun statut de la matrice 1320 promu.
Code : `yourcut/catalogue/asset_organization_qc_sim/`
(`sim.py`, `__init__.py`, `__main__.py`, tests).

## Périmètre

QC **déclaratif** d'assets déjà décrits par l'hôte : catégories,
étiquettes, licences déclarées, doublons de noms déclarés, assets sans
catégorie/licence. Le prototype ne lit aucun fichier, ne vérifie ni
l'existence ni le contenu d'un média, et ne renomme, ne déplace et ne
supprime **rien** : la sortie est un rapport et une proposition de
revue humaine, jamais appliquée (`appliquee: false`,
`action_automatique: false`, `recommandation: revue_humaine_uniquement`).

Distinct des zones voisines : import d'asset, doublons de médias
(hash), reliaison de médias, archive de projet, budget de stockage —
ici, seule l'organisation déclarée est contrôlée.

## Entrée (fermée, fail-closed)

```json
{"assets": [{"asset_id": "asset_a01", "kind": "video",
             "nom_declare": "Plan ouverture", "categorie": "rush",
             "licence": "proprietaire", "etiquettes": ["hero"]}],
 "limite_liste": 50}
```

- `assets` : liste de 0 à 5 000 objets, champs exactement
  `asset_id, kind, nom_declare, categorie, licence, etiquettes`
  (tous requis ; `categorie`/`licence` valent une valeur fermée ou
  `null` explicite — un champ absent est refusé, pas deviné).
- `asset_id` : opaque, `asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]`, unique.
- Vocabulaires fermés : `kind` ∈ {video, audio, image, graphique,
  sous_titre, police} ; `categorie` ∈ {rush, b_roll, musique, voix,
  effet_sonore, graphique, titre, sous_titre, miniature, reference,
  archive} ; `licence` ∈ {cc0, domaine_public, cc_by, cc_by_sa, libre,
  sous_licence, proprietaire, usage_interne, inconnue} ;
  `etiquettes` ⊆ {hero, valide, brouillon, final, temporaire,
  a_verifier, client, interne, externe, prioritaire}, 8 maximum, sans
  doublon.
- `nom_declare` : chaîne de 1 à 80 caractères, sans espace en bordure,
  jamais un chemin (séparateurs `/\`, `: * ? " < > |` refusés),
  caractères de contrôle/format Unicode refusés (ZWSP, ZWJ, contrôles
  bidi…). **Jamais échoé** : ni dans les erreurs, ni dans la sortie.
- `limite_liste` : entier strict de 1 à 200 (défaut 50), borne toutes
  les listes de sortie.
- Types exacts exigés : booléens déguisés (`true` comme limite, `1`
  comme chaîne) et sous-classes Python refusés.

### Refus nommés (code seul, aucune valeur échoée)

`type_invalide`, `champ_inconnu`, `champ_manquant`, `chemin_interdit`
(champ de chemin à tout niveau), `action_automatique_interdite`
(renommer/déplacer/supprimer/appliquer…, même à `false`),
`limite_invalide`, `trop_assets`, `asset_id_invalide`,
`asset_id_duplique`, `kind_inconnu`, `categorie_inconnue`,
`licence_inconnue`, `etiquette_inconnue`, `etiquette_dupliquee`,
`trop_etiquettes`, `nom_declare_invalide`, `nom_declare_interdit`.

## Calculs déterministes

- Compteurs `par_kind`, `par_categorie` (+ `sans_categorie`),
  `par_licence` (+ `sans_licence`), `par_etiquette` — toutes les clés
  du vocabulaire présentes, ordre fixe.
- Listes bornées `sans_categorie`, `sans_licence`, `licence_inconnue`
  : ids triés, `total` réel, `tronque` signalé.
- Doublons de noms déclarés : normalisation NFKC + casefold + espaces
  internes réduits ; groupes (≥ 2) triés, membres bornés, `kinds`
  présents, troncatures signalées, **ids seulement** en sortie.
- Avertissements bornés et triés : `aucun_asset`, `sans_categorie`,
  `categorie_kind_incoherente` (catégorie implausible pour le kind —
  revue, pas refus), `sans_licence`, `licence_inconnue`,
  `sans_etiquette`, `etiquette_a_verifier`, `nom_declare_duplique`.
- Propositions de revue seulement : `classer_categorie_a_revoir`,
  `declarer_licence_a_revoir`, `verifier_doublons_nom_a_revoir`
  (ids bornés, aucune valeur de catégorie/licence/nom inventée,
  `appliquee: false`).
- Verdict calculé : `non_conforme` si licence absente/inconnue ou
  doublon de nom ; sinon `a_revoir` si avertissement ; sinon
  `conforme`. Liste vide : `a_revoir` (`aucun_asset`).
- Entrée jamais mutée ; résultat identique à entrée égale, insensible
  à l'ordre des assets, des clés et des étiquettes.

## Limites assumées / non vérifiés

- Déclarations non vérifiées : catégorie, licence et nom sont crus sur
  parole ; aucune preuve média, aucun droit réel contrôlé.
- Normalisation sans homoglyphes (cyrillique « а » ≠ latin « a ») et
  sans repli d'accents (« Café » ≠ « Cafe ») : doublons visuels
  possibles non détectés.
- Caractères de format refusés : certains noms à emoji composés (ZWJ)
  sont rejetés — choix fail-closed.
- Vocabulaires fermés volontairement étroits : toute extension est une
  décision produit, pas un ajout silencieux.
- Aucun branchement produit/MCP, aucune UI, aucun média réel testé ;
  aucun statut matrice promu.

## Preuves

Depuis `~/workspace/YourCut-ai` :

- `python3 -m py_compile yourcut/catalogue/asset_organization_qc_sim/*.py`
- `python3 -m unittest yourcut.catalogue.asset_organization_qc_sim.test_asset_organization_qc_sim -v`
- `python3 -m yourcut.catalogue.asset_organization_qc_sim` (démo JSON)

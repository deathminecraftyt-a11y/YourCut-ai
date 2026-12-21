# Prototype — Contrat QC zones sûres IA (déclaratif)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/safe_zone_qc_sim/` (`qc.py`, `fixtures.py`,
`__init__.py`, `__main__.py`, `tests/test_safe_zone_qc.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push,
aucun MCP** (le MCP Quantum unique reste la toute dernière étape),
aucun média réel, aucune analyse de pixels, aucun déplacement
automatique. Aucun statut de la matrice 1320 n'est promu par ce
prototype.

## Objet

Contrôler des éléments **déjà décrits** (boîtes normalisées de texte,
logo, sujet, visage, produit, sous-titre, décor) contre des zones
interdites déclarées, et rendre une **proposition de revue seulement**
(`statut: proposition_de_revue`, `applique: false`,
`deplacement_automatique: false`, aucune nouvelle coordonnée proposée).
Le QC ne voit aucun pixel : si la boîte déclarée est fausse, le verdict
est faux — l'extraction des boîtes depuis un vrai rendu reste à prouver.

## Profils fermés — provisoires, jamais officiels

| Profil | Zones interdites (coordonnées normalisées, origine haut-gauche) |
|---|---|
| `vertical_9_16_provisoire` | bande haute `y<1/16`, bande basse `y>4/5`, rail droit `x>7/8, 1/2<y<4/5` |
| `carre_1_1_provisoire` | marges `1/20` sur les 4 côtés |
| `horizontal_16_9_provisoire` | haut/gauche/droite `1/20`, bas `1/10` |
| `marges_declarees` | marges exactes `gauche/droite/haut/bas` fournies par l'appelant |

⚠️ Les trois profils prédéfinis sont **inventés pour exercer le
contrat** : ce ne sont pas les règles officielles d'une plateforme
(YouTube, TikTok, Instagram…). La sortie le dit à chaque fois
(`profil.provisoire: true`, `profil.officiel: false`, avertissement
`PROFIL_PROVISOIRE_NON_OFFICIEL` ; pour les marges déclarées :
`MARGES_DECLAREES_NON_VERIFIEES`). **Chaque profil devra être revalidé
contre la documentation officielle de la plateforme visée, datée et
sourcée, avant tout usage produit.**

## Contrat d'entrée (fail-closed, refus nommés)

```json
{
  "contract_version": "safe-zone-qc/1",
  "mode": "revue_seulement",
  "profile": "vertical_9_16_provisoire",
  "elements": [
    {"id": "sous-titre", "role": "sous_titre", "criticality": "critique",
     "box": {"x_min": "1/4", "y_min": "3/4", "x_max": "3/4", "y_max": "7/8"}}
  ]
}
```

- Rationnels exacts uniquement : entier, chaîne `"num/den"` ou décimal
  en chaîne (`"0.125"` = 1/8). **Flottants refusés**
  (`FLOTTANT_AMBIGU`), booléens refusés partout (`BOOLEEN_DEGUISE`).
- Rôles fermés : `texte, logo, sujet, visage, produit, sous_titre,
  decor`. Criticités fermées : `critique, important, decoratif`.
- Boîtes dans `[0,1]²`, `min < max` strict ; hors cadre
  (`BOITE_HORS_CADRE`), inversée/vide (`BOITE_INVERSEE_OU_VIDE`),
  dupliquée — y compris sous une autre écriture du même rationnel
  (`1/2` = `0.5` = `2/4` → `BOITE_DUPLIQUEE`), id dupliqué ou hors
  format `[a-z0-9][a-z0-9_-]*` ≤ 64 (`ID_DUPLIQUE`, `ID_INVALIDE`).
  Les éléments peuvent se chevaucher entre eux (texte sur sujet) :
  seul le doublon exact est refusé.
- Champs inconnus refusés à tous les niveaux (`CHAMP_INCONNU`,
  `CHAMP_MANQUANT`) ; clés de chemin/média (`path`, `url`, `video`…)
  et valeurs en forme de chemin → `CHEMIN_INTERDIT` ; clés de
  correction (`auto_fix`, `deplacer`, `nouvelle_boite`…) et tout
  `mode` ≠ `revue_seulement` → `CORRECTION_AUTO_INTERDITE`.
- Marges déclarées : chacune dans `[0, 1/2)`, zone sûre restante
  non vide, pas toutes nulles (`MARGES_INVALIDES`) ;
  `declared_margins` interdit avec un profil prédéfini.
- Bornes : 1 à 64 éléments (`AUCUN_ELEMENT` — un QC vide n'est pas un
  succès —, `TROP_ELEMENTS`), chaînes ≤ 128, objets ≤ 16 clés,
  profondeur ≤ 6, numérateur/dénominateur ≤ 10⁶. Les structures
  géantes sont refusées avant parcours complet.

## Calculs exacts et verdict

Tout est en `fractions.Fraction` ; la sortie ne contient **aucun
flottant** (rationnels en chaînes `"num/den"` réduites).

- Par élément : aire, intersections avec chaque zone interdite,
  **aire recouverte = union** des intersections (les zones qui se
  chevauchent, ex. coins, ne sont comptées qu'une fois ; la somme des
  parts par zone peut donc dépasser la part recouverte, c'est
  documenté et testé), part recouverte exacte, zones touchées.
- Contact de bord exact (aire d'intersection nulle) : conforme, mais
  avertissement `CONTACT_BORD_ZONE` (fragile au moindre recadrage).
- Verdict par élément (seuils du prototype, à revalider) :
  `critique` : tout recouvrement > 0 → `non_conforme` ;
  `important` : > 1/20 → `non_conforme`, sinon > 0 → `avertissement` ;
  `decoratif` : > 1/4 → `avertissement`, sinon conforme avec
  avertissement `DECOR_EN_ZONE_INTERDITE` si > 0.
- Verdict global calculé : `non_conforme` si un élément l'est, sinon
  `conforme_avec_avertissements` si un avertissement géométrique
  existe, sinon `conforme`. **« Conforme » veut dire conforme au
  profil déclaré/provisoire, pas à une plateforme réelle** — d'où
  l'avertissement de profil toujours présent en plus du verdict.
- Pire élément : part recouverte maximale, égalité départagée par
  criticité (critique d'abord) puis id — déterministe.
- Bornes de sortie : intersections ≤ 48, avertissements ≤ 32, avec
  `troncatures` signalant total et dépassement ; le résumé par élément
  (≤ 64) n'est jamais tronqué.
- Idempotence et non-mutation : même entrée → même sortie, l'entrée
  n'est pas mutée, muter la sortie n'affecte pas l'appel suivant.

## Preuves (exécution réelle, 2026-12-21)

```
$ cd ~/workspace/YourCut-ai
$ python3 -m unittest yourcut.catalogue.safe_zone_qc_sim.tests.test_safe_zone_qc
Ran 26 tests in 0.017s
OK
$ python3 -m py_compile yourcut/catalogue/safe_zone_qc_sim/*.py \
    yourcut/catalogue/safe_zone_qc_sim/tests/test_safe_zone_qc.py
PY_COMPILE_OK
$ python3 -m yourcut.catalogue.safe_zone_qc_sim   # 3 fixtures en JSON
```

26 tests : fixtures (conforme + avertissement provisoire, sous-titre
recouvert 3/5 non conforme, décor 1/2 en avertissement, marges
déclarées 1/5), contact de bord, union des zones qui se chevauchent
(coin : part 3/4 et non 1/2+1/2), seuils aux bornes exactes (1/20,
1/4), pire élément déterministe, idempotence/non-mutation, sortie
sans flottant ni nouvelle boîte, troncatures signalées
(intersections et avertissements), et refus nommés (champ inconnu/
manquant, chemin, correction auto, booléen déguisé, flottant ambigu
même caché, rationnels invalides, boîtes hors cadre/inversées/
dupliquées, rôles/profils/version fermés, marges invalides, bornes
d'éléments et d'id, types hors contrat).

Passe critique (critic-loop), failles trouvées et corrigées avec tests
de non-régression :

1. `../secret` comme coordonnée était classé `RATIONNEL_INVALIDE` au
   lieu de `CHEMIN_INTERDIT` → détection `..` ajoutée.
2. Le pré-scan de types parcourait une liste géante avant le contrôle
   de borne → bornes (liste ≤ 64, objet ≤ 16 clés, chaîne ≤ 128)
   appliquées pendant le scan.
3. Doublon de boîte sous une autre écriture (`1/2` vs `0.5`),
   troncature des avertissements et mutation de la sortie n'étaient
   pas testés → tests ajoutés (comportement déjà correct, désormais
   verrouillé).

## Limites / non vérifiés (explicitement)

- **Profils à revalider** : aucune zone n'est sourcée d'une plateforme
  réelle ; seuils 1/20 et 1/4 = choix du prototype. Avant produit :
  documentation officielle datée par plateforme et format, zones
  d'interface réelles (boutons, légendes, barres) par appareil.
- **Boîtes déclarées, pas mesurées** : aucune détection de texte/logo/
  sujet, aucun pixel lu. Le branchement devra prouver l'extraction des
  boîtes (rendu, OCR, détection) et sa précision aux bords.
- Pas de notion de temps (élément présent sur une plage d'images),
  pas d'animation/déplacement d'élément, pas de rotation ni de forme
  non rectangulaire, pas de zone sûre non rectangulaire (les zones
  déclarées sont des marges, donc des bandes pleines).
- Aucun câblage produit/MCP, aucune UI, aucun test sur appareil réel.
  Aucun statut de la matrice 1320 promu.

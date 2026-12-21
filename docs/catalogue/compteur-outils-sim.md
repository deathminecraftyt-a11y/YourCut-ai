# Compteur outils — prototype cœur 72 = 38+12+19+1+2

- **Statut** : prototype de logique pure, 2026-12-21, selon
  `plan-synthese-v3.md` §3.1–3.2 (définition **proposée, arbitrage
  coordinateur/Nlox encore à valider** — ce prototype ne tranche pas).
  **Aucun outil enregistré, aucun MCP touché, aucun commit/push.**
- **Zone** : `yourcut/catalogue/compteur_outils_sim/` (`compteur.py`,
  `__init__.py`, `__main__.py`, `test_compteur_outils_sim.py`) + ce
  document.

## Formule jugée

```
cœur 72 = base 38 + A–D 12 + E 19 + normalisation 1 + H 2
          A–D 12 = A 2 + B 5 + C 3 + D 2
          E 19   = export/rendu/jobs 9 + publication 7 + QA 3
hors cœur (jamais absorbés dans les 72) :
          I ≤ 4 · K ≤ 2 · collab 0 (ui_only) ou 13 (opt-in P1-9=B)
          · système/intégration ≤ 2
total local = 72 + hors-cœur (78 sans collab/système, 93 tout au max)
plafond dur 120
```

## API pure (aucune E/S, aucune exception sur entrée illisible, aucune mutation)

- `evaluer(formule: dict)` — clés cœur `base/ad/e/normalisation/h`
  requises à leurs valeurs exactes ; optionnelles `i/k/collab/systeme`,
  `total_annonce`, `detail_ad`, `detail_e`. Rend `RapportCompteur`
  (`ok`, `coeur`, `hors_coeur`, `total_local`, `composantes`,
  `erreurs`/`codes`).
- `evaluer_formule_texte("72=38+12+19+1+2")` — les deux sens acceptés,
  ordre canonique exigé, aucun `eval`.
- `compter_noms({nom: "coeur:e"|"hors:i"|…})` — compteur d'étiquettes
  par nom (préfixe `yourcut.` normalisé).
- `formule_canonique(hors=None)` — dict de départ.

## Refus (fail-closed)

| Cas | Code |
|---|---|
| Somme ≠ total annoncé (dont decisions-v2 38+9+7+13+3 annoncé 72) | `somme_incoherente` |
| Somme juste, composition fausse (38+13+19+1+1=72 ; termes permutés ; hors-cœur glissé dans la somme) | `composante_coeur_deviante` / `composition_deviante` |
| Sous-décomposition déviante ou incohérente (B=4 si `lut_probe` retiré ⇒ cœur 71, pas 72) | `detail_deviant` / `detail_incoherent` |
| Hors-cœur au-delà du cap (I>4, K>2, système>2, collab>13, négatif) | `hors_coeur_hors_cap` |
| Collaboration partielle (ni 0 ni 13) | `collab_partielle` |
| Nom de vague I/K/collab/système/F/J étiqueté cœur ; même nom cœur+hors ou deux fois même zone | `hors_coeur_dans_coeur` / `double_compte` |
| Booléen, flottant `38.0`, chaîne `"38"`, `None` à la place d'un entier | `valeur_non_entiere` |
| Clé inconnue/typo (`i_dans_coeur`), composante manquante, zone inconnue | `cle_inconnue` / `composante_manquante` / `zone_inconnue` |
| Texte : `≈`, `≤`, parenthèses, `*`, signe, décimale, zéro de tête, terme > 3 chiffres (anti-DoS `int()`), injection | `formule_illisible` |
| Total local > 120 | `plafond_depasse` (inatteignable avec les caps actuels : garde-fou si les caps changent) |

## Preuves

```
python3 -m unittest yourcut.catalogue.compteur_outils_sim.test_compteur_outils_sim
# 19 tests, OK (voir rapport de livraison pour la sortie exacte)
python3 -m yourcut.catalogue.compteur_outils_sim
# OK canonique 72 · OK hors I4+K2 -> 78 · OK tout max -> 93
# REFUS composition fausse · REFUS decisions-v2 · REFUS collab 5
```

Passe critic-loop effectuée : terme textuel de 5 000 chiffres
(`ValueError` CPython avant correctif), zéros de tête et doublon
même zone trouvés puis refusés, avec tests de non-régression.

## Limites assumées (non vérifié / hors périmètre)

- **Ne mesure rien de réel** : ni `tools/list`, ni le registre, ni
  l'existence des 38/12/19/1/2 outils. Un `ok` dit « la formule est
  celle du plan », pas « 72 outils existent ».
- La définition 72 elle-même reste **à arbitrer** (plan §3.2) ; si
  l'arbitrage garde decisions-v2, ce prototype doit être réécrit, pas
  contourné. Le scénario `lut_probe` retiré (cœur 71) est refusé ici
  comme non canonique, pas jugé mauvais en soi.
- Caps hors-cœur repris du plan §3.1 ; le total 93 (tout au max,
  collab 13 + système 2 inclus) est une arithmétique, pas un chiffre
  gelé — le plan chiffre 78 (sans collab/système) et ≤ 91–94 selon
  l'inclusion des `share_link_*` dans les 13, point non tranché ici.
- `compter_noms` ne vérifie ni que le cœur fait 72 noms, ni
  l'appartenance réelle d'un nom à sa vague : il juge les étiquettes
  fournies.
- Aucun branchement registre/MCP/CI, aucun enregistrement d'outil.

# Validateur matrice v2 strict — prototype logique pure

- Date : 2026-12-21. Base : `audit-queue-manager.md` (le test réel v1
  tolérait « ≤ 20 `nom_non_padde` » : vert avant **et** après clôture,
  donc aveugle ; `queue_manager.py` ne liste jamais `agents/`, parasites
  et doublons invisibles, `int(r["id"])` coercitif),
  `validateur-matrice.md` (v1), `matrix-builder-v2.md` (même contrat).
  Méthode : skill `evidence-based-completion` (preuves ci-dessous,
  non-vérifié listé).
- Zone exclusive : `yourcut/catalogue/validateur_matrice_v2/` + ce
  fichier. **Aucun JSON modifié** (hash avant/après identique, voir
  mesure), aucun renommage, aucun générateur exécuté, aucun commit/push.
- Nature : logique pure, aucune E/S, autonome (n'importe pas la v1 :
  le contrat est repris pour que la v2 puisse la remplacer sans
  couplage). L'appelant fournit l'inventaire total et les textes bruts.

## API

```python
from yourcut.catalogue.validateur_matrice_v2 import (
    EntreeInventaire, valider_catalogue_v2,
)

rapport = valider_catalogue_v2(
    inventaire,      # {nom: texte JSON} OU séquence d'EntreeInventaire
                     # (nom, texte, type_entree=fichier|dossier|symlink|autre)
    tranches_texte,  # texte JSON brut de slices-150.json
    noms_non_paddes_toleres=(),  # numéros d'agents exacts, défaut : aucun
)                    # défauts : 150 agents, ids 1..1320
rapport.ok             # STRICT, toujours : erreur OU avertissement => False
rapport.ok_strict      # alias explicite de ok
rapport.ok_contenu     # aucune erreur (avertissements tolérés ignorés)
rapport.exiger_valide()          # strict : lève dès erreur ou avertissement
rapport.exiger_contenu_valide()  # lève dès une erreur seulement
rapport.resume()       # dict JSON déterministe : ok/ok_contenu, comptes,
                       # classifications, inventaire entrée par entrée,
                       # doublons numéros/ids + provenance, tolérance
                       # configurée/appliquée, avertissements, erreurs
```

## Les trois durcissements v2

1. **Tolérance configurable puis `ok` strict.** La tolérance nomme des
   numéros d'agents exacts (`{18, 22, …}`) : leur nom non paddé devient
   un avertissement `nom_non_padde_tolere`, le contenu est ingéré et
   prouvé via `ok_contenu`. Mais `rapport.ok` reste **faux** tant qu'un
   avertissement existe — impossible de confondre « contenu sain en
   transition » avec « clôture faite ». Tout nom non paddé hors de la
   liste exacte reste une erreur ; un nom sur-paddé (`agent-0018.json`)
   n'est **jamais** tolérable et son contenu n'est pas ingéré.
   Configuration invalide (bool, `"18"`, hors plage, doublon, scalaire)
   = `ValueError` : c'est une erreur de programmation, pas de données.
2. **Inventaire total, parasites/doublons nommés.** Chaque entrée est
   classifiée : `canonique`, `non_padde_tolere`, `non_padde`,
   `sur_padde`, `hors_plage`, `parasite` (`README.md`, `.DS_Store`,
   `agent-001.json.bak`, casse `Agent-…`), `type_non_fichier`
   (dossier/symlink/autre, même sous nom canonique — aucun symlink
   suivi). Le contenu des parasites n'est jamais parsé. Doublons :
   `doublon_numero` (`agent-18` + `agent-018`, provenance complète),
   `doublon_nom_exact` (possible en séquence, impossible en mapping),
   `id_duplique` avec provenance distinguant les occurrences
   (`agent-001.json#1[0]`). Agents manquants et taille d'inventaire
   comptés hors parasites.
3. **Ids stricts partout.** `type(x) is int` pour les ids de lignes,
   les ids de features **et** le numéro d'agent des tranches :
   `true`, `1.0`, `1.9`, `"7"`, `" 7 "` rejetés sans coercition
   (`id_non_entier` / `tranche_agent_invalide`).

Contrat repris de v1/builder v2 : unicité globale des ids avec
provenance, égalité exacte fichier ↔ tranche, statuts en vocabulaire
fermé (`en_attente_agent` = `statut_reserve`), schéma de ligne fermé
(8 champs), textes sans espaces de bord, JSON strict (BOM, clés
dupliquées, forme unique = liste). Ajouts : schéma de tranche fermé
`{agent, skill, skill2, features}`, **ordre des tranches 1..N** vérifié
(`tranches_ordre` — les zones queue sont découpées par position),
doublons dans `created_files` rejetés. Toutes les erreurs collectées
en une passe, triées de façon déterministe ; entrées absurdes
(`None`, chaîne, `[42]`, clé non-texte) = erreurs nommées, jamais de
crash, `resume()` toujours sérialisable JSON.

## Mesure réelle (2026-12-21, lecture seule, inventaire total `iterdir()`)

```text
strict (défaut)        : ok=False, ok_contenu=False, 20 erreurs, toutes
                         nom_non_padde (agents 18, 22, 43, 44, 45, 51, 55,
                         63, 86-93, 95, 97, 98, 99), 0 avertissement
tolérance exacte (20)  : ok=False (strict), ok_contenu=True, 0 erreur,
                         20 avertissements nom_non_padde_tolere,
                         tolerance_appliquee = les 20 numéros
tolérance partielle {18}: ok=False, ok_contenu=False, 19 erreurs,
                         1 avertissement (la tolérance ne déborde pas)
renommage simulé mémoire: ok=True, 0 erreur, 0 avertissement, 150 canoniques
inventaire total       : 150 entrées, 150 fichiers agents, classifications
                         130 canonique + 20 non_padde, 0 parasite,
                         0 doublon de numéro, 0 id manquant, 1320 lignes
statuts                : a_creer 316, codee_non_prouvee 850,
                         disponible_prouvee_ia 23,
                         materiel_cloud_licence 52, moteur_separe 79
hash agents+slices     : d010ba2895fb691bef9bc594c4c9aef15d132d05e393edd47a
                         41f2cb041aa20f avant = après (aucun JSON touché)
```

Donc : contenu sain, seuls les 20 noms fautifs — et désormais la
preuve de contenu (`ok_contenu`) ne peut plus être lue comme un feu
vert de clôture (`ok` reste faux jusqu'au renommage réel).

## Tests

```bash
python3 -m unittest yourcut.catalogue.validateur_matrice_v2.test_validateur_matrice_v2
YOURCUT_CATALOGUE_REEL=1 python3 -m unittest \
    yourcut.catalogue.validateur_matrice_v2.test_validateur_matrice_v2
```

27 tests : tolérance exacte/partielle/sur mauvais agent, sur-paddé
jamais tolérable, config invalide, parasites (5 formes, contenu jamais
parsé), dossier/symlink/type inconnu sous nom canonique, doublons
numéro/nom exact/id avec provenance, hors plage, ids coercés en ligne
et tranches (agent + feature), statuts, schéma fermé, formes JSON,
ordre des tranches, déterminisme et sérialisabilité du résumé, entrées
absurdes sans crash. Le test réel (optionnel, lecture seule, hash
vérifié avant/après) ancre l'état pré-clôture : strict 20 erreurs,
tolérance exacte `ok=False`/`ok_contenu=True`, renommage simulé
`ok=True`. **Après la clôture réelle, ce test doit être mis à jour
dans le même geste** (attendre `ok=True` direct, 0 avertissement) —
c'est voulu : contrairement à la tolérance ≤ 20 de la v1, il ne peut
pas rester vert en silence. Résultat 2026-12-21 : vert dans les deux
modes (27 tests, 1 ignoré sans la variable) ; non-régression voisins
`validateur_matrice` + `matrix_builder_v2` : 37 tests OK (2 ignorés).

## Non vérifié / hors périmètre

- Branchement dans `build_matrix.py` / `queue_manager.py`, renommage
  des 20 fichiers, régénération de la matrice/queue : non faits ici,
  à coordonner (plans de clôture existants). La v2 ne remplace encore
  aucun outil en place.
- L'appelant doit fournir l'inventaire **total** (`iterdir()` + types
  sans suivre les symlinks) : en mapping simple, un parasite présent
  sur disque mais non transmis resterait invisible — la logique pure
  ne peut pas le deviner. Le test réel montre le câblage correct.
- État git : `agents/` et `slices-150.json` non suivis (`??`) au
  moment de la mesure ; l'alignement disque ne dit rien du commité.

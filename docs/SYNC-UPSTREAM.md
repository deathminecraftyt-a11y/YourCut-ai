# Synchronisation upstream Craft — procédure hebdomadaire

YourCut est bâti sur une copie modifiée de FilmCraft, EffectCraft et
SoundCraft (storytold, MIT OU Apache-2.0, choix Apache-2.0) sous
`craft/<moteur>/`. Ces projets sont en alpha et bougent vite : on les
suit **chaque semaine**, mais on n'importe que des **révisions épinglées
et testées**, une par une, après revue humaine.

**Règle absolue : jamais d'auto-merge.** Ni le script, ni un cron, ni un
agent ne fusionnent, ne poussent vers storytold, ni n'élargissent
l'exposition IA. Le script `scripts/sync-upstream.sh` est un dry-run
pur (aucun fetch de code, aucune écriture) ; l'import est manuel et
approuvé, moteur par moteur.

## État épinglé de départ (2026-12-21)

| Moteur | Dépôt amont | Révision épinglée testée | Fichier de référence |
|---|---|---|---|
| FilmCraft | https://github.com/storytold/filmcraft | `c4e987c11c3b06e9f2d337421b6697ce7bb081d0` | `craft/filmcraft/UPSTREAM.md` |
| EffectCraft | https://github.com/storytold/effectcraft | `fac86c57d9bf7a6ec4f546687be173db133785ed` | `craft/effectcraft/UPSTREAM.md` |
| SoundCraft | https://github.com/storytold/soundcraft | `533507870f5b44ee8c3924d394a9c956aef8ba74` | `craft/soundcraft/UPSTREAM.md` |

La source de vérité reste `craft/<moteur>/UPSTREAM.md` (le script y lit
la révision et l'URL) ; ce tableau n'est qu'un point de départ daté.
Modifications YourCut : `docs/MODIFICATIONS-CRAFT.md` (Apache-2.0 §4b).

## Cadence et rôles

- **Hebdomadaire** : une revue par semaine, même si la conclusion est
  « rien à importer » (la consigner, voir modèle en bas).
- **Un moteur à la fois** : une branche, un import, un commit/PR par
  moteur. Jamais les trois Craft dans le même changement : en cas de
  régression, la bissection doit désigner un seul coupable.
- **Approbation humaine explicite** avant tout merge sur `main`
  (Nlox ou intégrateur désigné). Un agent peut préparer la revue, les
  diffs et les tests ; il ne merge pas de sa propre initiative.
- **Révision épinglée seulement** : on teste un SHA précis. Si `main`
  amont avance pendant la revue, on ne « suit » pas en silence : soit
  on garde la candidate testée, soit on ré-épingle et on reteste.

## Étape 0 — Dry-run de revue

```bash
scripts/sync-upstream.sh              # ls-remote HEAD des 3 moteurs
scripts/sync-upstream.sh --offline    # sans réseau (revue locale)
scripts/sync-upstream.sh --strict     # code 5 si écart ou diff catalogue
```

Le script lit les révisions épinglées, compare au HEAD distant
(`git ls-remote`, rien n'est téléchargé), vérifie
`LICENSE-APACHE`/`LICENSE-MIT`/`NOTICE`/`ATTRIBUTION.md` et l'absence
de `craft/<moteur>/docs/brand` (marques ArtCraft, retirées à l'import).
Il refuse `--apply/--merge/--fetch/--push` : ce mode n'existera pas.
Distant injoignable = revue à refaire, jamais « à jour » par défaut.

## Étape 1 — Choisir et épingler une candidate

Pour chaque moteur en écart, dans un clone **séparé** (hors du dépôt
YourCut, ex. `/tmp/upstream-<moteur>`) :

1. Noter le SHA candidate exact et sa date ; préférer un point où la CI
   amont est verte plutôt que le tout dernier commit.
2. Lire les messages de commits `épinglée..candidate` : correctifs,
   ruptures d'API/format de projet, nouvelles dépendances, changements
   de licence ou de marques. Tout changement de licence = arrêt et
   décision humaine avant d'aller plus loin.
3. Regarder en priorité les zones que YourCut a modifiées (identité,
   thème royal, langues FR+EN, audio/ducking/loudness, packaging —
   voir `docs/MODIFICATIONS-CRAFT.md`) : ce sont les conflits futurs.

## Étape 2 — Diff relu avant tout import

Dans le clone séparé, entre la révision épinglée et la candidate :

```bash
git diff --stat <épinglée>..<candidate>
git diff <épinglée>..<candidate> -- LICENSE-APACHE LICENSE-MIT NOTICE \
    ATTRIBUTION.md Cargo.toml Cargo.lock .github docs/brand
```

Points de contrôle obligatoires :

- **Licences/notices** : inchangées, ou diff relu ligne à ligne.
- **Dépendances** : nouvelles crates et leur licence, `rev` git
  (craft-libs) déplacés, `Cargo.lock` cohérent. Une dépendance à
  licence non permissive n'entre pas dans le code YourCut.
- **Surface d'exécution** : nouveaux workflows CI, scripts, hooks,
  binaires, téléchargements réseau, plugins. Rien de tout cela ne
  s'exécute chez nous sans revue ; les workflows amont retirés à
  l'import ne reviennent pas par la sync.
- **Marques/assets** : `docs/brand` et tout nouvel asset sans
  provenance/licence claire sont exclus de l'import.
- **Formats** : changement de format de projet ou de protocole de
  contrôle = test de compatibilité avec un projet YourCut existant.

## Étape 3 — Diff du catalogue de commandes (défaut fermé)

Le catalogue IA est **fermé** (`yourcut/core/catalog.py`) : une
commande nouvelle ou non classée est `interne` (invisible pour l'IA),
le niveau 0 (`command_run`, `ui_*`, scripts, `prefs.*`, imports/
téléchargements/publications par chemin libre…) est `interdit` pour
toujours. **Une sync ne doit jamais élargir l'exposition.**

1. Avant import, générer le catalogue depuis les CLI actuelles
   (`<moteur>-cli commands --json`, puis
   `python -m yourcut.core.catalog <moteur>=cmds.json --out avant.json`).
2. Après import sur la branche (étape 4), régénérer de même en
   `apres.json`, puis :

   ```bash
   scripts/sync-upstream.sh --offline \
     --catalog-old avant.json --catalog-new apres.json \
     --allowlist allowlist.json   # si un fichier allowlist est fourni
   ```

3. Lire le diff : **ajoutées** (restent `interne`/`interdit`, point),
   **supprimées**, **modifiées** (paramètres, `journal`, classification).
   Le script bloque (code 3) si une nouvelle commande est classée
   `read`/`write`/`garde` ou si une commande niveau 0 est exposée, et
   (code 4) si une commande allowlistée disparaît ou change.
4. Toute exposition d'une nouvelle commande est un **changement séparé**
   de la sync : classification curatée, allowlist exacte
   (commande + paramètres transmissibles, jamais de paramètre dangereux
   type `path`/`force`), outil sémantique `yourcut.*` si `garde`,
   tests. Jamais dans le commit d'import.

## Étape 4 — Import manuel sur branche dédiée

1. Arbre propre, checkpoint noté (SHA YourCut de départ).
2. Branche `sync/<moteur>-<AAAA-MM-JJ>-<candidate-court>`.
3. Import en **trois voies** : base = révision épinglée, amont =
   candidate, nôtre = `craft/<moteur>/` actuel. Ne jamais écraser
   `craft/<moteur>/` par la copie amont : les modifications YourCut
   (identité, style, langues, audio, packaging) doivent survivre ou
   être réappliquées sciemment, une par une.
4. Réappliquer les retraits d'import : `docs/brand`, CI/packaging/docs
   amont non référencés. Conserver licences, `NOTICE`, `ATTRIBUTION.md`.
5. Mettre à jour dans le même changement :
   `craft/<moteur>/UPSTREAM.md` (nouvelle révision épinglée, date,
   modifications), `docs/MODIFICATIONS-CRAFT.md`, et `NOTICE` racine
   si les notices amont ont changé.

## Étape 5 — Tests de la candidate (preuve, pas promesse)

La candidate n'est « testée » que si, sur la branche d'import :

- le moteur modifié passe `cargo fmt --check`, clippy et ses tests
  ciblés ; build complet du moteur vert ;
- les tests YourCut touchés passent : catalogue/allowlist
  (`yourcut/core/test_catalog.py` et suite core), adaptateur Craft
  (`yourcut/mcp/`), et tout outil sémantique dont une commande a changé ;
- un smoke réel tourne : CLI du moteur (`commands --json` régénéré,
  étape 3), ouverture/rendu d'un projet de démonstration, QA habituelle
  (ffprobe, images extraites, niveaux audio) si le rendu est touché ;
- les limites sont écrites : ce qui n'a pas été testé (autres OS,
  GPU, formats) est dit, pas passé sous silence.

**Régression = cause racine, pas rustine.** Reproduire d'abord sur la
branche, classer les hypothèses, bissecter entre l'épinglée et la
candidate dans le clone séparé pour isoler le commit amont fautif,
puis décider : correctif YourCut documenté, candidate réduite à la
révision d'avant, ou sync reportée. Jamais de contournement silencieux
dans le code YourCut pour masquer un bug amont non compris.

## Étape 6 — Décision et merge

- Résumé de revue : moteur, épinglée → candidate, diff catalogue,
  tests exécutés et résultats, risques, non-vérifié.
- **Merge seulement après approbation humaine explicite** de ce résumé.
  Aucun auto-merge, aucun merge « parce que la CI est verte ».
- Après merge : vérifier le build sur `main`, consigner la revue
  (modèle ci-dessous). Rollback = revert du commit d'import (la
  révision épinglée précédente reste la référence testée).

## Modèle de consignation hebdomadaire

```markdown
### Revue upstream AAAA-MM-JJ
- filmcraft : épinglée <sha> ; distant <sha> ; décision : rien / candidate <sha>
- effectcraft : …
- soundcraft : …
- Catalogue : ajoutées N (internes), supprimées N, modifiées N ; allowlist intacte oui/non
- Tests : <commandes et résultats> ; non vérifié : <…>
- Merge : aucun / approuvé par <qui> le <date>, commit <sha>
```

## Limites du script

`scripts/sync-upstream.sh` ne télécharge aucun code, ne connaît que le
HEAD distant (pas l'historique : la lecture des commits se fait dans le
clone séparé), et ne diffère le catalogue que sur les JSON qu'on lui
fournit. Il prouve l'état des épinglages et le défaut fermé du diff ;
il ne prouve ni la qualité ni la sécurité d'une candidate — c'est le
travail des étapes 1 à 5.

# Prototype collecteur notices — Cargo.lock et cache en lecture seule

Prototype du 2026-12-21, suite de `docs/catalogue/notices-bundle-prototype.md`
(le manifeste recevait entrées et mesures injectées ; le collecteur qui
lirait les `Cargo.lock` et le cache n'était « pas écrit »). Ce prototype
est cette étape d'avant, toujours en **logique pure** : textes de lock,
listing de cache et mesures sont injectés, aucune E/S dans le module,
aucun réseau, **aucune copie dans `LICENSES/`**, aucun commit, aucun
branchement packaging/CI. Ce document n'est pas un avis juridique : la
copie et le nommage final restent au coordinateur, propriétaire de
`LICENSES/`.

**Périmètre** : `yourcut/catalogue/notices_collecteur/`
(`collecteur.py`, `fixtures.py`, `test_notices_collecteur.py`) +
ce document. Réutilise `NoticeEntry` / `ObservedContent` /
`build_manifest` / `verify_observed` de `notices_bundle` sans les
modifier.

## Chaîne

1. `parse_cargo_lock(texte)` / `parse_app_revisions({app: texte})` —
   extrait la révision craft-libs épinglée : toutes les sources
   `git+https://github.com/storytold/craft-libs?rev=<40hex>#<40hex>`
   du lock doivent porter la même révision (répétée par package) ;
   sources registre et autres dépôts git ignorées.
2. `resolve_checkout(révision, listing)` — choisit dans un listing
   injecté du cache Cargo le seul `craft-libs-<hash>/<rev7>` matching
   (le suffixe du dossier parent est un hash interne Cargo non
   dérivable, d'où le listing injecté plutôt qu'un chemin deviné) ;
   `document_path(checkout, document)` joint un nom simple validé.
3. `measure_content(octets)` — mesure `(sha256, taille)` d'octets
   injectés, sans les conserver.
4. `collect_entries(locks, mesures)` — mesures indexées
   `(app, document)`, couverture exacte apps × documents
   (`ATTRIBUTION.md`, `LICENSE-APACHE`, `LICENSE-MIT`, `NOTICE` par
   défaut), entrées construites avec la révision parsée, manifeste
   dédupliqué par hash.
5. `collect_and_verify(locks, mesures, entrées_déclarées)` — refuse
   d'abord la dérive de révision (lock bumpé sans fixtures mises à
   jour), puis tout écart hash/taille via `verify_observed`. C'est le
   contrôle à passer avant toute copie éventuelle.

## Refus (fail-closed)

- **Source craft-libs mal formée** : révision courte, `branch=`/`tag=`
  au lieu de `rev=`, fragment `#…` différent du `rev=` ou absent —
  refusée, jamais ignorée en silence (toute ligne `source` mentionnant
  le dépôt est examinée).
- **Deux révisions distinctes** dans un même lock
  (`AmbiguousRevisionError`) ; source absente, lock vide/non-texte,
  app invalide, mapping vide.
- **Checkout** absent (`CheckoutNotFoundError`), ambigu (deux dossiers
  `craft-libs-*` pour le même `rev7`), chemin absolu ou avec `..`.
- **Mesures** manquantes ou surnuméraires, illisibles, documents en
  double ou avec chemin, contenu vide/non-bytes.
- **Dérive** : révision parsée ≠ déclarée (`RevisionDriftError`), hash
  échangé entre apps (le piège réel des 2 contenus `ATTRIBUTION.md`),
  hash divergent à taille égale.

## Preuve — tests fixtures

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.notices_collecteur.test_notices_collecteur \
  yourcut.catalogue.notices_bundle.test_notices_bundle
# Ran 48 tests in 0.103s — OK (2026-12-21, 28 collecteur + 20 manifeste)
```

Fixtures : locks synthétiques au format exact des vrais
`craft/<app>/Cargo.lock` (révisions réelles citées, source registre +
autre dépôt storytold à ignorer), listing de cache au format observé,
mesures = métadonnées citées des fixtures `notices_bundle`. Aucun
contenu de notice copié.

## Preuve — mesure réelle en lecture seule (2026-12-21)

Exécutant jetable hors dépôt (script `/tmp`, non livré) : lecture des
3 vrais `craft/<app>/Cargo.lock`, listing de
`~/.cargo/git/checkouts/craft-libs-*/*`, lecture + hash des 4 documents
dans chaque checkout résolu, `collect_and_verify` contre
`CRAFT_LIBS_ENTRIES`. Aucune écriture, aucune copie.

| App | Révision parsée | Occurrences lock | Checkout résolu |
|---|---|---:|---|
| filmcraft | `52b9746cbc2f5e2952f63bedda247643cd0614fa` | 117 | `craft-libs-d830b991a08c6c3d/52b9746` |
| effectcraft | `a754ce614e68eaa6f767c8ede383085666f89264` | 82 | `craft-libs-d830b991a08c6c3d/a754ce6` |
| soundcraft | `abe14c9628064da59e386335f6ae2a4ecc97b016` | 55 | `craft-libs-d830b991a08c6c3d/abe14c9` |

12 mesures conformes à l'identique aux fixtures citées
(`ATTRIBUTION.md` filmcraft `07f8e3bf…` 54 345 o ; effectcraft =
soundcraft `4165837a…` 53 810 o ; `NOTICE` `03c6852f…` 46 793 o ;
`LICENSE-MIT` `2f42c0ca…` 1 102 o ; `LICENSE-APACHE` `0d542e0c…`
10 174 o). Totaux manifeste : 12 entrées, 5 contenus distincts,
336 172 o naïfs → 166 224 o dédupliqués (169 948 o économisés),
identiques au prototype manifeste.

## Non vérifié / hors prototype

- **Aucune copie réelle dans `LICENSES/`**, aucun listing d'artefact :
  l'embarquement dans un bundle livré et le « trou connu »
  `LICENSES/README.md` + `NOTICE` restent ouverts tant que le
  coordinateur n'a pas copié (rappel du prototype manifeste :
  `LICENSE-APACHE` déjà présent à l'identique dans
  `LICENSES/Apache-2.0.txt`, ne pas dupliquer).
- L'exécutant réel (lecture locks/cache, écriture éventuelle) n'est
  pas livré : seul le contrôle jetable ci-dessus a lu les vrais
  fichiers, en lecture seule. Branchement CI/packaging : non fait.
- Provenance réseau : cache local concordant avec les documents
  cités, pas de re-fetch amont ; un cache absent/périmé sur une autre
  machine donnera `CheckoutNotFoundError`, pas un faux positif.
- `licenses/` amont craft-libs, forks storytold, notices par crate
  (`cargo about`, plan §4) : hors périmètre ; le parseur est
  paramétrable par `repo_url` mais seul craft-libs est prouvé.
- Suffisance juridique du nommage/dédup : non tranchée ici
  (coordinateur / juriste, plan §8).

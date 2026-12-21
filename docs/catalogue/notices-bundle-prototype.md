# Prototype manifeste notices bundle — entrées par app, dédup par hash

Prototype du 2026-12-21, en réponse à `docs/catalogue/attribution-craft-libs.md`
(3 révisions épinglées craft-libs, 2 contenus distincts d'`ATTRIBUTION.md`)
et à l'étape 1 de `docs/catalogue/plan-licence-suite.md` (copie hash-vérifiée
dans `LICENSES/craft`, décision ATTRIBUTION multi-révisions).

**Périmètre** : logique pure dans `yourcut/catalogue/notices_bundle/`
(`manifest.py`, `fixtures.py`, `test_notices_bundle.py`). Aucune E/S,
aucun réseau, **aucune copie dans `LICENSES/`**, aucun commit, aucun
branchement packaging/CI. Ce document n'est pas un avis juridique : la
décision de copie et le nommage final restent au coordinateur,
propriétaire de `LICENSES/`.

## Modèle

Une entrée = une notice amont épinglée par une app :

```text
NoticeEntry(app, revision, document, sha256, size_bytes)
```

- `app` : slug minuscule (`filmcraft`, `effectcraft`, `soundcraft`) ;
- `revision` : révision complète épinglée dans le `Cargo.lock` de l'app
  (40 hex minuscules, refus sinon — pas de révision courte) ;
- `document` : nom de fichier simple amont (`ATTRIBUTION.md`, `NOTICE`,
  `LICENSE-MIT`, `LICENSE-APACHE`), tout chemin refusé ;
- `sha256` : 64 hex minuscules du contenu amont à cette révision ;
- `size_bytes` : taille en octets, entier > 0.

`build_manifest(entries)` valide, trie de façon déterministe
(app, document), puis déduplique par sha256 en « blobs » : un blob =
un contenu distinct, avec la liste de ses références (app, révision,
document) et un nom de fichier **proposé** dérivé du hash
(`craft-libs-ATTRIBUTION-4165837a07d4.md`). C'est la variante
« 2 fichiers distincts nommés par hash + table de correspondance
app → fichier » de l'analyse d'attribution ; la variante recommandée
par cette analyse (copie par app suffixée par révision, plus lisible
dans un bundle livré) reste possible : le manifeste contient assez
d'information pour générer l'une ou l'autre, le choix est au
coordinateur. L'union tenue à la main reste écartée pour les raisons
de l'analyse (hybride sans hash vérifiable au prochain écart).

`Manifest.to_dict()` sérialise entrées, blobs et totaux
(`bytes_naive` = copies par entrée, `bytes_deduped` = contenus
distincts, `bytes_saved`) ; `entries_from_dicts()` relit les entrées
en refusant clés inconnues ou manquantes ; `render_markdown()` rend la
table de correspondance app → blob.

## Refus (fail-closed)

- **Doublon** `(app, document)` : refusé même si l'entrée est
  identique, et même si la seconde porte une autre révision/hash —
  une app épingle une seule révision, un document par app.
- **App à deux révisions** : une même app déclarée avec deux
  révisions différentes sur des documents différents est refusée.
- **Même hash, tailles différentes** : incohérence de contenu refusée.
- **Hash mismatch** : `verify_content(entry, octets)` refuse si le
  sha256 des octets injectés diffère du déclaré (taille vérifiée
  d'abord, `SizeMismatchError`) ; `verify_observed(entries, mesures)`
  refuse de même sur mesures `(sha256, taille)` injectées indexées par
  `(app, document)`, plus les mesures manquantes ou surnuméraires.
  C'est le contrôle qu'un futur collecteur exécutera sur les fichiers
  réels avant toute copie : servir le contenu effectcraft à filmcraft
  (le piège réel des 2 contenus) est refusé par test.
- **Formats invalides** : révision courte/majuscule, hash
  court/majuscule, taille 0/booléenne/texte, document avec chemin,
  manifeste vide.

## Fixtures réelles citées

`fixtures.py` ne contient que des métadonnées citées, aucun contenu :
révisions et `ATTRIBUTION.md` depuis le tableau de
`attribution-craft-libs.md`, sha256 complets de `NOTICE` /
`LICENSE-MIT` / `LICENSE-APACHE` depuis le plan §1 (tailles depuis le
contraste de l'analyse : 46 793 / 1 102 / 10 174 o, identiques aux
3 révisions). Re-mesure en lecture seule dans le cache Cargo local le
2026-12-21 (`sha256sum` + `wc -c` sur les 3 checkouts épinglés) :
conforme à l'identique aux deux documents, aucune copie faite.

Résultats prouvés par les tests :

| Périmètre | Entrées | Contenus distincts | Naïf | Dédupliqué | Économisé |
|---|---:|---:|---:|---:|---:|
| `ATTRIBUTION.md` seul | 3 | **2** | 161 965 o | 108 155 o | 53 810 o |
| 4 documents × 3 apps | 12 | 5 | 336 172 o | 166 224 o | 169 948 o |

Le blob `4165837a07d4…` (53 810 o) est référencé par effectcraft
`a754ce6` et soundcraft `abe14c9` ; filmcraft `52b9746` référence seul
`07f8e3bf19f6…` (54 345 o).

Attention d'intégration : le blob `LICENSE-APACHE` proposé ici
(`craft-libs-LICENSE-APACHE-0d542e0c8804`) ne doit pas devenir une
copie de plus si le coordinateur suit le plan §1 — ce contenu est déjà
présent à l'identique dans `LICENSES/Apache-2.0.txt` (« ne pas
dupliquer, le noter »). De même, le plan propose
`LICENSES/MIT-craft-libs.txt` et `LICENSES/craft/craft-libs-NOTICE.txt` :
le nom proposé par le prototype est un identifiant de contenu, pas la
destination décidée.

## Preuve

```bash
python3 -m unittest yourcut.catalogue.notices_bundle.test_notices_bundle
# Ran 20 tests in 0.009s — OK (2026-12-21)
```

20 tests : dédup réelle 3→2 et 12→5 avec totaux exacts, correspondance
effectcraft/soundcraft, noms proposés, déterminisme, roundtrip dict,
markdown, doublons (identique et autre révision), app à deux
révisions, même hash/tailles divergentes, formats invalides,
`verify_content` (ok synthétique, hash mismatch à taille réelle,
taille mismatch), `verify_observed` (ok, hash échangé entre apps,
taille divergente, manquant, surnuméraire).

## Non vérifié / hors prototype

- Aucune copie réelle dans `LICENSES/`, aucun listing d'artefact :
  l'embarquement dans un bundle livré reste à prouver par canal
  (plan §6), et le « trou connu » `LICENSES/README.md` + `NOTICE`
  reste ouvert tant que le coordinateur n'a pas copié.
- Le collecteur qui lirait les `Cargo.lock`, le cache Cargo et
  mesurerait les fichiers avant copie n'est pas écrit : le prototype
  reçoit entrées et mesures injectées.
- `licenses/` amont craft-libs, forks storytold (egui, cpal, winit…),
  notices par crate (`cargo about`, plan §4) : hors périmètre, le
  modèle d'entrée les accueillera tels quels le jour venu.
- Suffisance juridique du nommage/dédup : non tranchée ici
  (coordinateur / juriste, plan §8).
- Provenance réseau des hashes : cache local concordant avec les deux
  documents cités, pas de re-fetch amont.

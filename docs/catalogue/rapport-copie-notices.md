# Rapport copie notices craft-libs — par app/révision

Exécution du 2026-12-21 selon `docs/catalogue/plan-copie-notices.md`
(décisions 1–4, destinations, étapes 1–3), zone exclusive :
`LICENSES/craft/` (nouveaux fichiers seulement) + ce rapport.
Aucun autre fichier touché par cette tâche, aucun commit/push.
Ce document n'est pas un avis juridique.

## Résultat

**9 fichiers copiés, 0 écart, 0 écrasement.** `LICENSE-APACHE`
non dupliqué (décision 2 du plan) : aucun fichier Apache créé,
`LICENSES/Apache-2.0.txt` inchangé. Total copié : 305 650 o,
mode 0644 pour les 9 fichiers.

## Vérification avant copie (lecture seule)

- Révisions des locks conformes au plan, une seule révision
  craft-libs par app (`craft/<app>/Cargo.lock`) :
  - filmcraft `52b9746cbc2f5e2952f63bedda247643cd0614fa`
    (lock sha256 `014182f8441802f0cb4822d4c4fc95bab79b486ea1253ea654777928d1142377`)
  - effectcraft `a754ce614e68eaa6f767c8ede383085666f89264`
    (lock sha256 `e3feed1c0a2b8d3bb4cd4b0427de4f205e4f8bd0605a193abcfe2737381a8dac`)
  - soundcraft `abe14c9628064da59e386335f6ae2a4ecc97b016`
    (lock sha256 `f68fd1f94543395bf7a4b0c56e00b2cacc9ef46395f8bfbe367e5416bb3785c5`)
- Checkout résolu sans ambiguïté par listing du cache Cargo :
  un seul dossier parent
  `~/.cargo/git/checkouts/craft-libs-d830b991a08c6c3d/`
  contenant exactement `52b9746`, `a754ce6`, `abe14c9`.
- Les 12 documents sources mesurés (3 apps × `ATTRIBUTION.md`,
  `NOTICE`, `LICENSE-MIT`, `LICENSE-APACHE`) : taille et sha256
  tous conformes au tableau du plan, aucun symlink
  (`ALL_12_MATCH True`).
- Les 9 destinations absentes avant copie (re-vérifiées juste
  avant la bascule) ; `LICENSES/craft/` contenait les 7 fichiers
  préexistants des apps, aucun `craft-libs-*`.
- `LICENSES/Apache-2.0.txt` avant copie : 10 174 o, sha256
  `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594`,
  identique au `LICENSE-APACHE` des 3 révisions.

## Copie

Staging temporaire hors dépôt
(`/tmp/yourcut-notices-2026-12-21.yV5uNv/`), `sha256sum -c` du
staging : 9/9 `OK`, tailles conformes, puis bascule sans
écrasement (`cp -n`) vers les destinations du plan, mode 0644.
Textes copiés tels quels, aucune conversion.

## Vérification après copie

`sha256sum` des 9 destinations = tableau du plan ; `cmp`
source checkout ↔ destination : 9/9 identiques.

| Destination | Taille | sha256 | cmp |
|---|---:|---|---|
| `LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md` | 54 345 o | `07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33` | OK |
| `LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md` | 53 810 o | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` | OK |
| `LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md` | 53 810 o | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` | OK |
| `LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt` | 46 793 o | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` | OK |
| `LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt` | 46 793 o | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` | OK |
| `LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt` | 46 793 o | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` | OK |
| `LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt` | 1 102 o | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` | OK |
| `LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt` | 1 102 o | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` | OK |
| `LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt` | 1 102 o | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` | OK |

- Non-duplication Apache prouvée : `sha256sum
  LICENSES/Apache-2.0.txt` inchangé (`0d542e0c…`, 10 174 o) et
  `find LICENSES -iname '*apache*'` ne rend que
  `LICENSES/Apache-2.0.txt`.
- `LICENSES/craft/` : 16 fichiers (7 préexistants + 9 nouveaux).
- `git status --short -- LICENSES/craft` : exactement les 9
  ajouts en `??`, rien d'autre dans la zone.

## Écarts

Aucun écart source/destination : aucune dérive de révision,
aucun hash divergent ou échangé, aucun checkout ambigu, aucune
destination préexistante. Le fail-closed n'a pas eu à
s'appliquer.

Observation hors zone (non touchée par cette tâche) :
`git status -- LICENSES NOTICE` montre aussi `M
LICENSES/README.md` et `M NOTICE`, modifications préexistantes
d'autres équipes dans l'arbre de travail.

## Non vérifié / reste à faire (hors zone de cette tâche)

- Étape 4 du plan non exécutée ici (hors zone exclusive) :
  fermeture du « trou connu » craft-libs dans
  `LICENSES/README.md` + `NOTICE` (table app → révision complète
  → fichiers/sha256, correspondance Apache). Tant qu'elle n'est
  pas faite, ces deux fichiers peuvent encore décrire les
  notices comme absentes.
- Étape 5 non exécutée : aucun commit/push (interdit par la
  tâche) ; les 9 fichiers + ce rapport sont non commités.
- Aucun listing d'artefact : l'embarquement des 9 fichiers dans
  un installeur/bundle livré reste à prouver par canal sur
  artefact réel (section « Vérification listing artefacts » du
  plan) ; rien n'est affirmé ici à ce sujet.
- Provenance : hashes mesurés sur le cache Cargo local,
  concordants avec le plan, `attribution-craft-libs.md` et
  `p1-licence.md` ; aucun re-fetch amont, aucun resync GitHub
  effectué dans cette tâche.
- Suffisance juridique du nommage/copie par app : non tranchée
  ici (coordinateur / juriste).

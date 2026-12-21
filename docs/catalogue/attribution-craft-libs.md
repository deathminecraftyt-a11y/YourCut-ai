# ATTRIBUTION.md craft-libs — 3 révisions épinglées, hashes différents

Analyse du 2026-12-21, en réponse au point 2 de l'étape 1 de
`docs/catalogue/plan-licence-suite.md` (« décision explicite requise »).
Lecture seule : aucune copie faite dans `LICENSES/`, aucun commit.
Ce document n'est pas un avis juridique.

## Correction de prémisse

Il y a bien **3 révisions épinglées**, mais seulement **2 contenus
distincts** d'`ATTRIBUTION.md` : EffectCraft et SoundCraft partagent un
fichier byte-identique. Seule la révision FilmCraft diffère.

## Copies localisées (cache Cargo, lecture seule)

Chemin : `~/.cargo/git/checkouts/craft-libs-d830b991a08c6c3d/<rev>/ATTRIBUTION.md`
Révisions confirmées dans les `Cargo.lock` des 3 apps
(`craft/<app>/Cargo.lock`, source `git+https://github.com/storytold/craft-libs?rev=…`),
une seule révision par app.

| App | Révision épinglée (complète) | Date du commit amont | Taille | Lignes | sha256 d'`ATTRIBUTION.md` |
|---|---|---|---|---|---|
| filmcraft | `52b9746cbc2f5e2952f63bedda247643cd0614fa` | 2026-12-18 | 54 345 o | 287 | `07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33` |
| effectcraft | `a754ce614e68eaa6f767c8ede383085666f89264` | 2026-12-15 | 53 810 o | 286 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| soundcraft | `abe14c9628064da59e386335f6ae2a4ecc97b016` | 2026-12-14 | 53 810 o | 286 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |

Les hashes courts du plan (`07f8e3bf…` vs `4165837a…`, 54 345 o à
`52b9746`) sont **confirmés à l'identique** par re-mesure locale.

Contraste utile : aux mêmes 3 révisions, `NOTICE` (46 793 o,
`03c6852f…`), `LICENSE-MIT` (1 102 o, `2f42c0ca…`) et `LICENSE-APACHE`
(10 174 o, `0d542e0c…`) sont **identiques** — une copie unique suffit
pour eux (déjà noté dans le plan). Le problème est propre à
`ATTRIBUTION.md`.

## État dans le dépôt (lecture seule)

- Aucune copie de l'`ATTRIBUTION.md` craft-libs dans `LICENSES/` :
  `LICENSES/craft/` ne contient que `filmcraft-`, `effectcraft-`,
  `soundcraft-ATTRIBUTION.md` (attributions des apps elles-mêmes,
  hashes différents : 33 531 o `d6192075…`, 23 756 o `3536f67b…`,
  6 115 o `35f1f139…`) et les `*-NOTICE.txt`. Le « trou connu » de
  `LICENSES/README.md` et `NOTICE` est donc toujours ouvert pour
  craft-libs, attribution comprise.
- `grep speech-guitar` dans `LICENSES/`, `craft/*/ATTRIBUTION.md`,
  `NOTICE`, `THIRD-PARTY.md` : aucun résultat — le contenu divergent
  n'est reproduit nulle part dans le dépôt.

## Diff résumé (effectcraft/soundcraft → filmcraft)

`diff -u` entre `a754ce6` et `52b9746` : **un seul hunk**, +535 o,
+1 ligne nette (286 → 287). Deux changements, au même endroit
(section des fixtures audio, vers la ligne 129) :

1. La ligne existante `crates/audio/tests/fixtures/` gagne une clause
   d'exception : « (except `speech-guitar.flac` and `speech-guitar.py`,
   next row) ».
2. Une ligne nouvelle attribue `crates/audio/tests/fixtures/speech-guitar.flac`
   et `speech-guitar.py` : œuvre originale des contributeurs craft-libs
   (voix synthétisée par formants + guitare Karplus-Strong, générée par
   le script, aucun enregistrement ni audio tiers), licence
   MIT OR Apache-2.0, source « this repository ».

Rien d'autre ne change : aucune attribution tierce ajoutée, retirée ou
modifiée. La version FilmCraft est donc un **sur-ensemble strict** de
l'autre : elle contient tout ce que contiennent les deux autres, plus
cette ligne.

Cohérence vérifiée dans le cache : les fichiers `speech-guitar.flac`
(165 274 o) et `speech-guitar.py` (8 919 o) existent à `52b9746` et
sont **absents** à `a754ce6` et `abe14c9`. L'attribution suit donc
l'ajout réel du fixture entre les révisions.

Ancestralité (base git du cache `~/.cargo/git/db/craft-libs-*`) :
`a754ce6` et `abe14c9` sont tous deux ancêtres de `52b9746`
(2 017 et 3 038 commits d'écart respectivement). La révision
FilmCraft est la plus récente des trois ; ce n'est pas une divergence
de branches.

## Recommandation : copie par app (par révision), pas union

**Recommandé : une copie par app, suffixée par révision**, p. ex.
`LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md`,
`…-effectcraft-a754ce6.md`, `…-soundcraft-abe14c9.md`
(nommage final au coordinateur, propriétaire de `LICENSES/`).

- **Preuve par hash** : chaque copie reste byte-identique à l'amont de
  la révision épinglée dans le `Cargo.lock` de l'app ; vérification
  mécanique (`sha256sum` = tableau ci-dessus, `cmp` avec le checkout
  du cache) à chaque bump de révision, dans l'esprit de
  `scripts/check-craft-libs.sh` qui lit déjà les révisions des locks.
- **Coût négligeable** : 161 965 o au total pour 3 copies (dont deux
  identiques aujourd'hui) ; variante à 2 fichiers distincts nommés par
  hash/révision + table de correspondance app → fichier = 108 155 o,
  si le coordinateur préfère dédupliquer. Le nommage par app reste
  plus lisible dans un bundle livré.
- **L'union est tentante aujourd'hui, mauvaise comme règle** : ici,
  l'union serait exactement le fichier `52b9746` (54 345 o) — sur-
  attribution bénigne pour EffectCraft/SoundCraft (une ligne sur un
  fixture de test absent de leurs révisions, œuvre originale
  MIT OR Apache-2.0, aucune notice requise omise puisque le reste est
  identique). Mais les révisions épinglées divergent de milliers de
  commits ; au prochain écart, un diff peut **retirer** une attribution
  tierce côté récent tout en la gardant côté ancien. Une union tenue à
  la main devient alors un hybride ne correspondant à aucune révision
  amont, sans hash vérifiable, et chaque bump exige un merge manuel
  relu ligne à ligne — exactement le mode d'échec que la copie
  hash-vérifiée évite.
- Si le coordinateur choisit quand même l'union en intérim : copier
  `52b9746` tel quel (pas de texte rédigé) + note explicite dans
  `LICENSES/README.md` donnant les 3 révisions, les 2 hashes et la
  nature de l'écart (ligne `speech-guitar` ci-dessus), avec date de
  réexamen au prochain bump craft-libs.

Dans les deux cas : copier tels quels, ne rien « nettoyer », et fermer
le « trou connu » de `LICENSES/README.md` + `NOTICE` dans le même
geste que la copie NOTICE/LICENSE-MIT de l'étape 1 du plan.

## Non vérifié

- Provenance réseau : hashes mesurés sur le cache Cargo local et
  concordants avec le plan ; pas de re-fetch amont effectué ici.
- Embarquement réel : `speech-guitar.*` est un fixture de test
  (`crates/audio/tests/fixtures/`) ; sa présence ou non dans un
  artefact livré n'a pas été prouvée sur artefact (aucun listing
  d'artefact fait dans cette analyse).
- Suffisance juridique du choix (copie par app comme union) : non
  tranchée ici, relève du coordinateur / juriste (plan §1 et
  bloquants).
- Aucune copie effectuée : la décision et l'écriture dans `LICENSES/`
  restent au coordinateur.

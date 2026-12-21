# Rapport fermeture du trou notices craft-libs — README + NOTICE

Exécution du 2026-12-21, étape 4 de
`docs/catalogue/plan-copie-notices.md`, après la copie prouvée par
`docs/catalogue/rapport-copie-notices.md` (9 fichiers, `cmp` 9/9).
Zone exclusive : `LICENSES/README.md`, `NOTICE` et ce rapport.
Aucun autre fichier touché par cette tâche, aucun commit/push.
Ce document n'est pas un avis juridique.

## Vérification avant édition (lecture seule)

- Les 9 fichiers `LICENSES/craft/craft-libs-*` re-mesurés
  (`sha256sum` + `wc -c`) : tailles et sha256 tous conformes au
  tableau du plan et du rapport de copie, 0 écart.
  - ATTRIBUTION filmcraft 54 345 o `07f8e3bf…dcd33` ;
    effectcraft et soundcraft 53 810 o `4165837a…c20e`.
  - NOTICE (3 apps) 46 793 o `03c6852f…8f54`.
  - MIT (3 apps) 1 102 o `2f42c0ca…6d26`.
- `LICENSES/Apache-2.0.txt` : 10 174 o,
  `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594`,
  et `find LICENSES -iname '*apache*'` ne rend que ce fichier
  (non-duplication toujours prouvée).
- `LICENSES/craft/` : 16 fichiers (7 préexistants + 9 craft-libs).
- Instantané avant édition : `LICENSES/README.md` sha256
  `e0ec5c00ea28041cbedcd430cad73b044ebcf3d64b2217eaea9cdce1bfc260ee`
  (6 079 o), `NOTICE`
  `4d80f6ff6ca82e2c97173f75644b525ddd2dbb34e908e49f9355c0cb659ee7c4`
  (2 058 o), re-vérifiés inchangés juste avant la première édition.
  Les deux fichiers portaient déjà des modifications non commitées
  d'autres équipes (`git status` : `M` sur les deux) ; elles sont
  préservées, seules les mentions devenues fausses sont remplacées.
- Ce rapport n'existait pas avant la tâche (pas d'écrasement).

## Éditions

### `LICENSES/README.md` (§ couche 1)

- Paragraphe « **Trou connu … la notice craft-libs manque** »
  remplacé par « **Notices craft-libs copiées le 2026-12-21 (trou
  fermé dans le dépôt)** », conservant le contexte d'inventaire
  (110/82/55 crates craft-libs aux locks, trois révisions).
- Table app → révision complète épinglée → 3 fichiers copiés avec
  taille et sha256 complets :
  filmcraft `52b9746cbc2f5e2952f63bedda247643cd0614fa`,
  effectcraft `a754ce614e68eaa6f767c8ede383085666f89264`,
  soundcraft `abe14c9628064da59e386335f6ae2a4ecc97b016`.
- Correspondance Apache écrite : `LICENSE-APACHE` des trois
  révisions non dupliqué, `Apache-2.0.txt` (10 174 o, sha256 complet)
  sert de texte Apache pour les trois apps/révisions ; procédure de
  bump rappelée (recopie, retrait des anciens, re-contrôle du hash
  Apache, réouverture si divergence).
- Réserve embarquement explicite : présence dans le dépôt ≠
  embarquement dans un installeur/bundle livré, à vérifier par canal
  sur artefact réel (listing + sha256 extraits) avant distribution.
- Réserve forks storytold egui/CPAL conservée telle quelle (toujours
  ouverte, hors périmètre) ; paragraphe `THIRD-PARTY.md` inventaire
  seul / licences transitives non vérifiées inchangé.

### `NOTICE`

- Phrase « Known gap, to close before any public distribution …
  its upstream NOTICE is not yet reproduced in LICENSES/ » remplacée
  par la reproduction effective par app/révision
  (`craft-libs-*-filmcraft-52b9746.*`,
  `craft-libs-*-effectcraft-a754ce6.*`,
  `craft-libs-*-soundcraft-abe14c9.*`, révisions complètes/tailles/
  sha256 renvoyés à `LICENSES/README.md`), correspondance Apache vers
  `LICENSES/Apache-2.0.txt` byte-identique non dupliqué, et même
  réserve embarquement installeur/bundle à vérifier sur l'artefact
  distribué.
- Liste des textes reproduits complétée par
  `LICENSES/craft/craft-libs-MIT-*.txt` (les globs existants
  `*-NOTICE.txt` / `*-ATTRIBUTION.md` couvraient déjà les notices
  craft-libs, pas leurs textes MIT).

## Vérification après édition

- `grep -in 'trou connu\|known gap\|notice craft-libs manque\|not
  yet reproduced' LICENSES/README.md NOTICE` : aucune mention
  (`AUCUNE_MENTION`). Aucune phrase décrivant les notices craft-libs
  comme absentes ne coexiste avec les nouvelles.
- Contrôle croisé par script (lecture seule) : pour chacun des
  9 fichiers + `Apache-2.0.txt`, sha256 recalculé présent dans
  `LICENSES/README.md` et taille présente ; les 3 révisions
  complètes présentes ; les 9 noms de fichiers présents sous forme
  `craft/<nom>` ; fragments craft-libs/Apache présents dans
  `NOTICE` → `ALL_OK True`.
- Hashes des 9 fichiers + Apache re-vérifiés après édition :
  inchangés (conformes au plan).
- Après édition : `LICENSES/README.md` sha256
  `08b1a596c87e821cff475740b449f10b5c18b7ba642c92a048a3d5fa6bd62780`,
  `NOTICE`
  `67ae50913c1cd3011588b860eebdcdbc7ac3befad9c7df971181b26d8f46ab7a`,
  stables entre la vérification post-édition et la rédaction de ce
  rapport (aucun changement concurrent détecté dans la zone).
- `git status --short -- LICENSES NOTICE
  docs/catalogue/rapport-fermeture-notices.md` : `M
  LICENSES/README.md`, `M NOTICE`, les 9 ajouts `??` de la copie, et
  ce rapport en `??` une fois écrit ; rien d'autre dans la zone.

## Non vérifié / reste à faire (hors zone de cette tâche)

- Étape 5 du plan non exécutée : aucun commit/push (interdit par la
  tâche) ; 9 fichiers copiés, 2 éditions et ce rapport sont non
  commités, et les modifications préexistantes d'autres équipes dans
  `LICENSES/README.md`/`NOTICE` rendent le « commit unique » du plan
  à arbitrer par le coordinateur.
- Embarquement installeurs/bundles non prouvé : aucun listing
  d'artefact effectué ici ; à prouver par canal sur artefact réel
  re-téléchargé (section « Vérification listing artefacts » du plan),
  y compris l'amélioration proposée `packaging/validate.py` qui ne
  refuse pas encore un bundle sans les 9 fichiers.
- Réserves toujours ouvertes, inchangées : forks storytold
  egui/CPAL (et, hors périmètre du plan, winit/winprint.rs/
  craft-ai-integrations, dossier `licenses/` amont, notices par
  crate), `THIRD-PARTY.md` en inventaire seul tant que
  `scripts/licences.sh` complet (`cargo deny`) n'a pas réussi sur les
  trois apps.
- Provenance : hashes mesurés sur les fichiers du dépôt, concordants
  avec le plan et le rapport de copie ; aucun re-fetch amont, aucun
  resync GitHub effectué dans cette tâche.
- Suffisance juridique du nommage/copie par app et relecture juriste
  avant distribution publique : non tranchées ici.

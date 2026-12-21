# Manifeste de sauvegarde — zone licences/docs catalogue (2026-12-21, soir)

Exécution P0-1 option A (approuvée par Nlox le 2026-12-21 : commits
découpés, captures PNG exclues) limitée à la zone
sauvegarde/licences/docs : `LICENSES/`, `NOTICE`, `docs/catalogue/`,
`.gitignore`. Aucun push dans cette tâche (push seulement après tests,
par le coordinateur). Les autres zones (code Craft, `yourcut/`,
packaging, workflows) ne sont ni touchées ni committées ici.

## État mesuré avant commits

- HEAD de départ : `1709a719e73be2a49dd67ceb7f538b074afbe290` (`main`),
  index vide (0 stagé), 211 modifiés et 2 121 non suivis toutes zones
  confondues (autres équipes, laissés intacts).
- `docs/catalogue/` : 532 fichiers non suivis (378 `.md`, 152 `.json`,
  2 `.py`, aucun binaire/PNG), agrégé SHA-256 (lignes
  `<sha256>  <chemin>`, tri `LC_ALL=C`, ce manifeste exclu car écrit
  après mesure) :
  `4565e330368b36e4974a9f148fe3ae5e838feaaa1b4ecce49d3e28d963ded29a`.
- Rapports agents `docs/catalogue/agents/` : 150/150, agrégé
  `49e842e78e6ceb699f03d6573e424577594bc292367f54d001be3bc1110a51ca`,
  identique à `manifest-sauvegarde.md` (15:54 CET) — inchangés depuis.
- `MATRICE-1320.md` : 475 250 o, sha256
  `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521`,
  identique au manifeste et au checkpoint de consolidation.

## Scan secrets (zone entière, 559 fichiers)

Motifs cherchés : clés privées PEM, jetons GitHub (`ghp_`/`gho_`/
`github_pat_`), clés `sk-`, clés AWS `AKIA…`, `Bearer …`,
affectations `password/api_key/secret/token = "…"`, chemins
`/home/<utilisateur>/`, e-mails.

- **0 secret, 0 chemin personnel** dans `LICENSES/`, `NOTICE`,
  `docs/catalogue/`.
- 15 e-mails, uniquement dans les notices amont Craft/craft-libs
  (`LICENSES/craft/*-NOTICE.txt`, auteurs tiers) : attribution
  légitime, à conserver telle quelle.

## Notices craft-libs (P0-6, partie dépôt)

9 fichiers `LICENSES/craft/craft-libs-{ATTRIBUTION,NOTICE,MIT}-<app>-<rev>.*`
présents, sha256 revérifiés conformes au tableau de
`LICENSES/README.md` (ATTRIBUTION filmcraft `07f8e3bf…`, effectcraft
et soundcraft `4165837a…`, NOTICE ×3 `03c6852f…`, MIT ×3
`2f42c0ca…`) ; `LICENSES/Apache-2.0.txt` = `0d542e0c…`, identique au
`LICENSE-APACHE` des trois révisions (non dupliqué, documenté).
`bash scripts/check-craft-libs.sh` : **exit 0**, chaque app cohérente
(Cargo.toml == Cargo.lock, 1 rev) — filmcraft `52b9746c…`,
effectcraft `a754ce61…`, soundcraft `abe14c96…`, conformes aux noms
des notices ; avertissement connu : 3 revs distinctes entre apps
(alignement restant à faire, hors cette zone).

Non prouvé ici : embarquement des notices dans un installeur livré
(listing d'artefact réel requis, P0-6), `cargo deny` vert sur les
trois apps (`scripts/licences.sh --check` non exécuté : il touche
`THIRD-PARTY.md`, hors zone), forks egui/CPAL (réserve ouverte,
documentée dans `LICENSES/README.md`).

## Captures exclues (P1-8 A)

`.gitignore` : `docs/captures-linux/`, `docs/captures-pwa-tablette/`,
`docs/connexion/captures/` ajoutés (vérifié par `git check-ignore`
sur les trois chemins). Les captures restent en archive privée /
manifeste + SHA, jamais committées. Aucun PNG dans `docs/catalogue/`.

## Découpage des commits de cette zone

1. Licences : `LICENSES/` + `NOTICE` (notices craft-libs, README
   couches 1–3, addendum NOTICE).
2. `.gitignore` : exclusion des captures.
3. Catalogue — matrice et rapports : `MATRICE-1320.md`,
   `catalogue-fonctionnalites-1320.md`, `slices-150.json`,
   `agents/` (150 rapports).
4. Catalogue — reste des docs : décisions, checkpoints, plans,
   simulations et ce manifeste.

Vérification après commits : `git status` de la zone propre,
`git log` des 4 commits, aucun autre fichier stagé/committé.
Restauration : clone au HEAD final, les fichiers de la zone sont
alors suivis ; comparer les agrégés ci-dessus (hors ce manifeste).
Le risque de perte ne sera fermé qu'après push vérifié sur le
remote par le coordinateur (étape 0, P0-1).

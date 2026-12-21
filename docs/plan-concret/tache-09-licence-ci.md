# Tâche 9/13 — Licence, notices, marques, CI, notes de release

Checkpoint 2026-12-21 (soir). Aucun commit/push, aucun nouveau run GitHub.
Le dépôt contient beaucoup de modifications non commitées d'autres agents :
préservées, seules les zones ci-dessous ont été touchées par cette tâche.

## État prouvé (déjà en place, vérifié ici)

- **Licence composite Cargo** : les 3 workspaces déclarent
  `LicenseRef-YourCut-Permanent-No-Sale AND (MIT OR Apache-2.0)`,
  `publish = false`, repository YourCut. `LICENSE` v1.1 : carve-out Craft
  d'origine MIT OU Apache-2.0 (extractible/vendable sans matériel YourCut),
  modifications YourCut sous licence permanente sans vente, crédit dans le
  logiciel seulement. `NOTICE` + `LICENSES/README.md` (3 couches) cohérents.
- **Notices craft-libs** : 9 documents (ATTRIBUTION/NOTICE/MIT × 3 apps,
  révisions épinglées 52b9746/a754ce6/abe14c9) dans `LICENSES/craft/`,
  hashés dans `LICENSES/README.md`. `bash scripts/check-craft-libs.sh` → OK
  (chaque app cohérente, 1 rev ; avertissement : 3 revs distinctes entre apps).
- **THIRD-PARTY.md** : inventaire depuis les `Cargo.lock` (2 817 lignes de
  tableau), honnête sur ses limites (licences transitives non prouvées par
  l'inventaire, exceptions MPL-2.0 nommées, notices par paquet type
  `cargo about` encore à générer avant release binaire publique).
- **Marques** : `packaging/validate.py` vert — « aucune marque amont
  visible », bundle licence LICENSE+NOTICE+THIRD-PARTY+LICENSES exigé dans
  tous les installeurs (desktop/MIME/metainfo/flatpak/nfpm/plist/WiX).
  Mentions FilmCraft/EffectCraft/SoundCraft restantes = attribution factuelle
  (README, NOTICE) et noms internes de crates/CI, pas du branding produit.
- **CI partie par partie** : `ci-yourcut.yml` = porte rapide fail-fast
  (packaging + craft-libs + release-notes + tests Python) puis matrice
  1 job/app (`cargo test --locked` default-members PUIS build release,
  artefact+SHA256 par app, cache-on-failure, fail-fast: false, annulation
  seulement sur PR). `licences.yml` = cargo-deny licenses+sources × 3 apps.
  `release-test.yml` = manuel, 9 builds app×OS + assemblage par OS,
  checkpoints artefacts, SHA256 vérifiés à l'assemblage.

## Corrigé dans cette tâche

1. **Contradiction Cargo** : `craft/effectcraft/examples/plugins/posterize-bands/Cargo.toml`
   était renommé « YourCut Effets » mais gardait `license = "MIT OR Apache-2.0"`
   pur → passé en composite (avec commentaire). Les 2 seules mentions pures
   restantes sont des fixtures de test amont non modifiées
   (`soundcraft/crates/{clap,vst3}-host/tests/fixture`, `publish=false`,
   jamais distribuées) : licence d'origine exacte, exception nommée.
2. **Porte verrouillée** : `packaging/validate.py` contrôle désormais TOUS
   les `Cargo.toml` sous `craft/` (avant : crates/apps/xtask seulement,
   l'exemple passait au travers), avec l'exception fixtures ci-dessus.
   Test négatif prouvé : licence pure réinjectée → erreur
   `posterize-bands/Cargo.toml: license non composite`, puis restauré, vert.
3. **Tests JS en CI** : ils n'y étaient pas. Étape `node --test`
   (test_app_js + test_service_worker) ajoutée à la porte rapide de
   `ci-yourcut.yml`. Local : 33/33 verts (node v24.22.1).
4. **Notes MSI** : `docs/release-notes-v0.1.0-test.md` disait « Windows
   absent » alors que le MSI est publié. Corrigé depuis la surface réelle
   (`gh release view v0.1.0-test`, 2026-12-21) : asset
   `yourcut-0.1.0-windows-x86_64-non-signe.msi`, 77 766 656 octets,
   sha256 `be6c185e02e17123b50148263d3bdbd9a154105942734a116ffb536211b8170e`
   (digest GitHub = ligne du `SHA256SUMS` publié, téléchargé et relu),
   SmartScreen/Authenticode, commande `Get-FileHash`, run 50809869740 vert
   (workflow Release test, commit `1709a719e73be2a49dd67ceb7f538b074afbe290`).
   `docs/release-test-notes.md` aligné (plus aucune mention « Windows absent »).

## Preuves locales (sorties réelles)

- `bash scripts/validate-packaging.sh` → OK (marques, bundle licence, composite).
- `python3 scripts/release-notes.py --check docs/release-notes-v0.1.0-test.md` → OK.
- `bash scripts/test-release-notes.sh` → 15 contrôles OK.
- `bash scripts/check-craft-libs.sh` → OK (avertissement 3 revs).
- Tests Python porte CI : 91 tests OK (6,4 s). Tests JS : 33/33.
- YAML des 5 workflows parsé OK. Aucun run GitHub lancé.

## Non vérifié / reste ouvert

- `cargo deny` non exécuté ici (pas de cargo local) : licences transitives
  toujours « non vérifiées paquet par paquet » tant que `licences.yml`
  n'est pas vert sur le code final intégré. Ne pas lancer de run juste
  pour ça avant l'intégration (tâche 11).
- Notices par paquet transitif (type `cargo about`) et forks storytold
  egui/CPAL : couverture partielle, à générer avant release publique.
- Embarquement réel du bundle licence dans chaque installeur livré :
  exigé par validate.py sur les scripts, pas prouvé par extraction des
  assets publiés.
- Installation/lancement du MSI sur vrai Windows, GUI sur appareil réel :
  non vérifiés. Commit/run d'origine des assets Linux/macOS : non renseignés.
- Corps de la pré-release GitHub : notes corrigées dans le dépôt, pas
  republiées sur GitHub (étape séparée, tâche 11).
- Relecture juriste de la licence : toujours requise avant distribution
  publique (`LICENSES/README.md`).

# Audit final licence / notices / marques — 2026-12-22

> Préparation, **pas un avis juridique définitif**. Faits vérifiés dans le
> dépôt le 2026-12-22, corrections faites dans la zone licence, reste
> juriste en fin de document. Complète `docs/licence-relecture.md`,
> `docs/licence/marques.md`, `docs/plan-concret/tache-09d-notices.md`.

## 1. Notices par crate / paquet (preuves)

- `LICENSES/` : **42 fichiers** (comptés le 2026-12-22) — Apache-2.0,
  MIT ×3 apps, OFL ×5 polices, `craft/` 16 (NOTICE/ATTRIBUTION des 3
  apps, SAM 2, craft-libs ATTRIBUTION/NOTICE/MIT ×3 révisions
  épinglées), `transitives/` 16 (MPL-2.0 symphonia/option-ext/colored,
  CDLA webpki, forks git egui/cpal/winit/craft-ai-integrations/
  winprint + polices egui), `README.md` (3 couches, hash épinglés
  vérifiés par `packaging/validate.py`).
- Cargo : **92 `Cargo.toml` suivis** — 86 `license.workspace = true`,
  1 composite explicite, 2 fixtures amont non modifiées en
  `MIT OR Apache-2.0` (`publish = false`, jamais distribuées),
  3 racines workspace déclarant
  `LicenseRef-YourCut-Permanent-No-Sale AND (MIT OR Apache-2.0)` +
  `publish = false`. Aucune licence non composite hors fixtures.
  `publish` : 76 workspace + 13 `false`, aucun crate publiable.
- Par app : `craft/*/LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE`,
  `ATTRIBUTION.md` présents ; polices avec textes OFL à côté des
  fichiers (`assets/fonts/OFL-*.txt`, SoundCraft `OFL.txt`) et
  `.attribution` par police/icône. Les `docs/brand/` amont sont absents
  du dépôt ; le `NOTICE` racine l'explique (référence pendante dans les
  NOTICE amont reproduits tels quels, assumée).
- Crédit exact « Based on YourCut AI by Quantum, created by Nlox »
  présent dans les écrans À propos des 3 apps (grep 2026-12-22 :
  filmcraft `panels/about.rs`, effectcraft `panels/dialogs.rs`,
  soundcraft `panels/about.rs`), le metainfo, le plist macOS et les
  installeurs. Rendu réel non recapturé dans cet audit.
- **Manquant connu, inchangé** : notices par paquet permissives
  (~870/844/755 lignes crates.io par app, type `cargo about`) toujours
  absentes. `THIRD-PARTY.md` est un inventaire noms/versions/sources,
  pas ces notices. À générer et embarquer avant release binaire
  publique présentée comme telle.

## 2. THIRD-PARTY, 3 OS

- Régénéré le 2026-12-22 (`scripts/licences.sh --inventory-only`) :
  **2 773 lignes externes** (FilmCraft 995, EffectCraft 953,
  SoundCraft 825), concordance nom+version vérifiée contre les
  3 `Cargo.lock` (0 manquant). Le lock est un sur-ensemble
  (toutes cibles/features/dev), pas la liste d'un binaire donné.
- Corrections du texte généré (demande `tache-09d-notices.md` §3-2) :
  `colored` 2.2.0 (MPL-2.0, SoundCraft) enfin nommé ; webpki en
  **CDLA-Permissive-2.0 seul** (pas MPL) ; mention de
  `LICENSES/transitives/` ; réserves `webpki-root-certs` 1.0.11 (texte
  non vérifié par checksum, licence confirmée par métadonnées Fedora
  1.0.11 le 2026-12-22) et `symphonia*` 0.5.5 sans fichier LICENSE.
- `deny.toml` ×3 : exception MPL-2.0 webpki retirée (CDLA seul),
  contrôle fail-closed si une version future change de licence.
  Exceptions restantes : `symphonia*` + `option-ext` MPL-2.0 (×3 apps),
  `colored` MPL-2.0 (SoundCraft), webpki CDLA. Allow-list permissive
  identique ×3, sources limitées crates.io + forks git épinglés.
- **Non prouvé localement** : `cargo`/`cargo-deny` absents de cette
  machine (`scripts/licences.sh --check` → code 2, échec honnête).
  La preuve licence reste le workflow CI `licences.yml`
  (`cargo deny check licenses sources` ×3) — son dernier run vert
  n'a pas été revérifié dans cet audit.
- Bundle licence (LICENSE + NOTICE + THIRD-PARTY.md + LICENSES/)
  exigé par `packaging/validate.py` dans chaque canal : tarball Linux,
  Flatpak, nfpm (contrat de stage, **aucun script de staging nfpm,
  aucun .deb/.rpm réel listé**), DMG macOS, MSI Windows, refus des
  liens symboliques dans LICENSES/ partout. Présence dans les scripts
  ≠ présence dans l'artefact : lister chaque artefact publié.
  `scripts/test-validate-embedded-licenses.sh` vert le 2026-12-22
  (bundle conforme accepté, altéré/manquant/lien refusés).
- Python sous-titres : 24 paquets épinglés inventoriés, licences
  **non vérifiées**, non embarqués ; `av` (PyAV/FFmpeg LGPL ou GPL
  selon wheel) = décision explicite avant tout bundling. Moteurs
  externes et poids de modèles : non embarqués, à épingler avant
  toute release qui les inclut.

## 3. Marques ArtCraft restantes (état 2026-12-22)

Corrigés depuis `docs/licence/marques.md` (2026-12-21) : ProductName/
FileDescription/LegalCopyright Windows des 3 apps en YourCut,
titres web + manifest PWA en YourCut, desktop AppImage/dev en
« YourCut Effets/Montage », About des 3 apps. Corrigé dans cet audit :
champ `engine` des démos PWA (`yourcut/web/demo-projects.json`,
visible) passé en YourCut Montage/Effets/Audio, garde ajoutée dans
`packaging/validate.py`.

Restes assumés / à traiter par les zones propriétaires :

- Noms de fichiers d'icônes legacy (`filmcraft.svg`,
  `ai.storyteller.*.png`) : contenu Y Nova Cut, noms amont.
- `ai.storyteller.*` comme APP_ID internes (profils, chemins,
  desktop généré, marker AppImage) : invisibles en usage normal,
  visibles en inspection ; contraires à la règle packaging si un
  canal les expose.
- `craft/*/packaging/` interne (Flatpak `ai.storyteller.*.yml`,
  desktop `Name=FilmCraft`) : non utilisé par le packaging racine,
  à exclure des artefacts ou supprimer.
- Chaînes d'automation : `APP_NAME = "FilmCraft"/"EffectCraft"/
  "SoundCraft"`, instructions MCP « FilmCraft video editor
  (Premiere Pro-class) » — présentes dans les binaires, même portes
  brutes fermées.
- Attribution factuelle Craft dans LICENSE/NOTICE/README/About :
  **à conserver** (obligation Apache/MIT), pas du branding.
- Nom « YourCut » vs YouCut/YourCut tiers/CapCut : risque inchangé,
  décision nom + antériorité avant tout store (voir marques.md §5).

## 4. Metainfo honnête

`packaging/linux/*.metainfo.xml.in` relu : alpha dit dans summary et
description, vente interdite, crédit exact, aucun filigrane, base
MIT/Apache + OFL + moteurs séparés non forcément inclus, release
`type="development"` avec placeholders substitués au staging
(refus si non substitués), pas de screenshot maquette, pas de
content_rating vide. Limites assumées et commentées dans le fichier :
`project_license` résumé (sans alternative MIT, OFL, MPL, transitives
— textes complets embarqués), `metadata_license CC0-1.0` à assumer
par Nlox avant store. XML parsé OK ; `appstreamcli` absent, validation
AppStream officielle non faite. Même résumé de licence dans
`identity.json` et nfpm, commenté comme résumé.

## 5. Corrections faites dans cet audit

1. `scripts/licences.sh` + `THIRD-PARTY.md` régénéré (colored, webpki
   CDLA seul, transitives, réserves).
2. `craft/*/deny.toml` : exception MPL webpki retirée ×3.
3. `LICENSES/README.md` : réserve webpki 1.0.11 mise à jour.
4. `README.md` : trou craft-libs périmé retiré (notices copiées).
5. `docs/MODIFICATIONS-CRAFT.md` : « marques retirées » nuancé.
6. `yourcut/web/demo-projects.json` : moteurs en noms YourCut.
7. `packaging/validate.py` : gardes anti-rechute (THIRD-PARTY
   colored/CDLA/transitives, deny webpki sans MPL, README sans trou
   périmé, démos sans marque Craft).
8. Ce document.

Preuves : `python3 packaging/validate.py` OK (2026-12-22, après
corrections) ; `test-validate-embedded-licenses.sh` OK ;
`bash -n scripts/licences.sh` OK ; `deny.toml` ×3 parsés (tomllib) ;
JSON démos parsé ; XML metainfo/mime/wxs parsés.
Non vérifié : cargo-deny (absent localement, CI à revérifier),
appstreamcli, artefacts réels 3 OS listés, rendu About capturé,
binaires inspectés (chaînes/propriétés .exe), stores.

## 6. Reste juriste / décisions Nlox

Reprendre `docs/licence-relecture.md` §1.3, §3, §7.2 et
`docs/licence/marques.md` §5. En résumé, rien n'est tranché ici :

- Validité/portée de la clause anti-vente (hébergement, support,
  dons, IAP, publicité, forks renommés), frontière Craft/YourCut
  dans les fichiers mixtes, crédit + clause marque, terminaison,
  brevets, garantie UE/Belgique, droit applicable/langue, titulaire
  exact (« Nlox / Quantum »), contributions externes (CLA/DCO).
- Antériorité YourCut/YouCut/CapCut/Quantum (EUIPO, BOIP, USPTO,
  OMPI, classes 9/41/42), décision garder/renommer/hybride avant
  store, dépôt éventuel, logo Y Nova Cut (originalité, images).
- Exceptions MPL-2.0/CDLA : obligations concrètes à la distribution
  du binaire, remplacement éventuel ; notices par paquet à générer.
- Moteurs GPL/AGPL embarqués ou téléchargés, codecs/brevets
  H.264/HEVC/AAC, poids de modèles, assets/templates/sons livrés,
  Python `av`/FFmpeg si bundlé.
- Stores : EULA compatible, champ licence `LicenseRef-…`, CC0-1.0
  des métadonnées AppStream, maintainer nfpm identifiable,
  déclarations IA, mentions légales/RGPD si compte ou MCP hébergé.

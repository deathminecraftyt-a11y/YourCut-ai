# THIRD-PARTY — dépendances tierces de YourCut AI by Quantum

Inventaire généré le 2026-12-23 par `scripts/licences.sh --inventory-only`
depuis les `Cargo.lock` des 3 apps (`craft/filmcraft`,
`craft/effectcraft`, `craft/soundcraft`). **Ne pas éditer à la main** :
régénérer avec le script.

## Ce que ce fichier prouve — et ne prouve pas

- `Cargo.lock` contient les **noms, versions et sources** des paquets,
  mais **pas leurs licences**. Cet inventaire ne prouve donc pas qu'une
  dépendance est permissive, ni qu'elle est compatible avec la licence
  YourCut.
- La preuve licence, c'est `cargo deny check licenses sources` avec le
  `deny.toml` de chaque app (allow-list permissive, copyleft refusé,
  sources limitées à crates.io et aux dépôts git épinglés listés),
  lancé par `scripts/licences.sh` en mode complet. Tant qu'une
  exécution complète n'a pas réussi sur les 3 apps, l'état honnête est
  « licences transitives **non vérifiées paquet par paquet** ».
- Le lock couvre **toutes les cibles et features** (desktop, web/WASM,
  dev, build) : c'est un sur-ensemble de ce qui finit dans un binaire
  donné, pas la liste exacte d'un paquet de release.
- Un même nom peut apparaître en plusieurs versions : chaque ligne du
  lock est listée, doublons compris.
- Les crates du workspace local (sans `source` dans le lock) sont
  exclues des tableaux : licence composite Cargo
  `LicenseRef-YourCut-Permanent-No-Sale AND (MIT OR Apache-2.0)`
  (matériel YourCut sous `LICENSE`, vente interdite ; portions Craft
  d'origine MIT OU Apache-2.0, voir `LICENSES/README.md`, `NOTICE`),
  `publish = false` partout : aucun crate sur crates.io.
- Exceptions connues, **non permissives** : quelques crates MPL-2.0
  (copyleft faible au niveau fichier : `symphonia*`, `option-ext`, et
  `colored` 2.2.0 dans SoundCraft) et les racines TLS Mozilla
  `webpki-roots` / `webpki-root-certs` en CDLA-Permissive-2.0 seul
  (pas MPL-2.0 aux versions du lock, vérifié le 2026-12-22) sont
  tolérées nommément dans les `deny.toml`, jamais dans l'allow-list
  globale. Textes copiés dans `LICENSES/transitives/` (MPL-2.0
  symphonia/option-ext/colored, CDLA webpki, forks git épinglés
  egui/cpal/winit/craft-ai-integrations/winprint et polices egui).
  Réserves : `webpki-root-certs` 1.0.11 (EffectCraft/SoundCraft)
  n'est pas dans le cache cargo local, son texte n'est pas vérifié
  par checksum ici ; les crates `symphonia*` 0.5.5 ne livrent aucun
  fichier LICENSE, le texte MPL copié depuis 0.6.1 sert pour elles.
  Toute autre licence
  copyleft (GPL, AGPL, LGPL…) ou inconnue fait échouer le contrôle.
  Ces exceptions sont à revalider avant la première release publique
  (avec la relecture juriste déjà prévue dans `LICENSES/README.md`).
- Hors Cargo.lock, donc hors tableaux ci-dessous : les polices OFL-1.1
  et les polices embarquées egui (notices dans `LICENSES/` et
  `craft/*/NOTICE`), le portage SAM 2 Apache-2.0
  (`LICENSES/craft/effectcraft-sam2-NOTICE.txt`, poids de modèle non
  inclus), et les moteurs externes appelés en processus séparés
  (Blender, Natron, Ardour, OBS, FFmpeg, MLT, Kdenlive, Whisper…), qui
  gardent leurs propres licences : leurs versions exactes et licences
  devront être épinglées ici avant toute release qui les embarque.
- Avant chaque release : `scripts/licences.sh` vert sur les 3 apps,
  notices/attributions embarquées dans les paquets, et ce fichier
  régénéré. Un inventaire à jour sans contrôle vert ne suffit pas.
- Ce fichier est un inventaire, pas les textes de licence des crates
  transitives : les notices par paquet (copyright + texte, type
  `cargo about`) restent à générer et embarquer avant une release
  binaire publique. Ne pas présenter cet inventaire comme cette preuve.

## Embarquement dans les installeurs (tous OS)

Le bundle licence complet est `LICENSE` + `NOTICE` + `THIRD-PARTY.md`
+ `LICENSES/` (arbre entier). Chaque canal doit l'installer lisible
hors-ligne après installation ; `packaging/validate.py` refuse un
script d'installeur qui ne le mentionne pas.

| Canal | Emplacement installé | Script / manifeste |
|---|---|---|
| Linux tarball | `share/doc/yourcut/` | `scripts/stage-linux-tarball.sh` |
| Linux Flatpak | `/app/share/doc/yourcut/` | `packaging/flatpak/*.yml` |
| Linux deb/rpm (nfpm) | `/usr/share/doc/yourcut/` (stage à prouver) | `packaging/linux/nfpm.yaml` |
| macOS .app/DMG | `YourCut.app/Contents/Resources/` | `packaging/macos/build-dmg.sh` |
| Windows MSI | dossier d'installation (+ `LICENSES/`) | `packaging/windows/build-installer.ps1` |

Présence dans le script ne prouve pas présence dans l'artefact :
chaque release doit lister le contenu réel de l'artefact publié.

## Résumé par app

| App | Paquets au lock | Externes listés | Workspace local (exclus) | Sources externes |
|---|---:|---:|---:|---|
| FilmCraft (`craft/filmcraft`) | 1029 | 995 | 34 | crates.io : 870; git https://github.com/storytold/cpal@46a1628163de : 1; git https://github.com/storytold/craft-ai-integrations@d94a3593adcf : 1; git https://github.com/storytold/craft-libs@52b9746cbc2f : 110; git https://github.com/storytold/egui.git@327a96f97134 : 10; git https://github.com/storytold/winit.git@60d49bec0ab2 : 1; git https://github.com/storytold/winprint.rs@08c5460c2874 : 2 |
| EffectCraft (`craft/effectcraft`) | 987 | 953 | 34 | crates.io : 844; git https://github.com/storytold/cpal@46a1628163de : 1; git https://github.com/storytold/craft-ai-integrations@d94a3593adcf : 1; git https://github.com/storytold/craft-libs@a754ce614e68 : 82; git https://github.com/storytold/egui.git@dab3e05b3ee4 : 11; git https://github.com/storytold/filmcraft@0b5bcb0c6920 : 13; git https://github.com/storytold/winit.git@60d49bec0ab2 : 1 |
| SoundCraft (`craft/soundcraft`) | 843 | 825 | 18 | crates.io : 755; git https://github.com/storytold/cpal@46a1628163de : 2; git https://github.com/storytold/craft-ai-integrations@d94a3593adcf : 1; git https://github.com/storytold/craft-libs@abe14c962806 : 55; git https://github.com/storytold/egui.git@c4550042e06a : 11; git https://github.com/storytold/winit.git@3fd7ae64762f : 1 |

## FilmCraft — `craft/filmcraft/Cargo.lock` (995 paquets externes)

| Paquet | Version | Source |
|---|---|---|
| accesskit | 0.25.2 | crates.io |
| accesskit_atspi_common | 0.21.0 | crates.io |
| accesskit_consumer | 0.39.2 | crates.io |
| accesskit_ios | 0.2.1 | crates.io |
| accesskit_macos | 0.27.2 | crates.io |
| accesskit_unix | 0.24.0 | crates.io |
| accesskit_windows | 0.35.1 | crates.io |
| accesskit_winit | 0.34.1 | crates.io |
| adler2 | 2.0.1 | crates.io |
| aead | 0.5.2 | crates.io |
| aes | 0.8.4 | crates.io |
| aes | 0.9.4 | crates.io |
| aes-gcm | 0.10.3 | crates.io |
| ahash | 0.8.12 | crates.io |
| aho-corasick | 1.1.5 | crates.io |
| aligned | 0.4.3 | crates.io |
| aligned-vec | 0.6.4 | crates.io |
| alloc-no-stdlib | 2.0.4 | crates.io |
| alloc-no-stdlib | 3.0.0 | crates.io |
| alloc-stdlib | 0.2.4 | crates.io |
| alloc-stdlib | 0.3.0 | crates.io |
| allocator-api2 | 0.2.21 | crates.io |
| alsa | 0.11.0 | crates.io |
| alsa-sys | 0.4.0 | crates.io |
| ambient-authority | 0.0.2 | crates.io |
| android-activity | 0.6.1 | crates.io |
| android-properties | 0.2.2 | crates.io |
| android_system_properties | 0.1.6 | crates.io |
| annotate-snippets | 0.11.5 | crates.io |
| anstyle | 1.0.14 | crates.io |
| anyhow | 1.0.104 | crates.io |
| arbitrary | 1.5.0 | crates.io |
| arboard | 3.7.0 | crates.io |
| arg_enum_proc_macro | 0.3.4 | crates.io |
| arrayref | 0.3.9 | crates.io |
| arrayvec | 0.7.8 | crates.io |
| as-raw-xcb-connection | 1.0.1 | crates.io |
| as-slice | 0.2.1 | crates.io |
| ash | 0.38.0+1.3.281 | crates.io |
| async-broadcast | 0.7.2 | crates.io |
| async-channel | 2.5.0 | crates.io |
| async-executor | 1.14.0 | crates.io |
| async-io | 2.6.0 | crates.io |
| async-lock | 3.4.2 | crates.io |
| async-process | 2.5.0 | crates.io |
| async-recursion | 1.1.1 | crates.io |
| async-signal | 0.2.14 | crates.io |
| async-task | 4.7.1 | crates.io |
| async-trait | 0.1.92 | crates.io |
| atomic-waker | 1.1.2 | crates.io |
| atspi | 0.29.0 | crates.io |
| atspi-common | 0.13.0 | crates.io |
| atspi-proxies | 0.13.0 | crates.io |
| autocfg | 1.5.1 | crates.io |
| av-scenechange | 0.14.1 | crates.io |
| av1-grain | 0.2.5 | crates.io |
| base16ct | 0.2.0 | crates.io |
| base64 | 0.13.1 | crates.io |
| base64 | 0.22.1 | crates.io |
| base64 | 0.23.1 | crates.io |
| base64ct | 1.8.3 | crates.io |
| bindgen | 0.72.1 | crates.io |
| bit-set | 0.10.0 | crates.io |
| bit-set | 0.11.1 | crates.io |
| bit-set | 0.8.0 | crates.io |
| bit-vec | 0.10.1 | crates.io |
| bit-vec | 0.8.0 | crates.io |
| bit-vec | 0.9.1 | crates.io |
| bit_field | 0.10.4 | crates.io |
| bitflags | 1.3.2 | crates.io |
| bitflags | 2.13.2 | crates.io |
| bitstream-io | 4.10.0 | crates.io |
| block-buffer | 0.10.4 | crates.io |
| block-buffer | 0.12.2 | crates.io |
| block2 | 0.5.1 | crates.io |
| block2 | 0.6.2 | crates.io |
| blocking | 1.7.0 | crates.io |
| borsh | 1.8.1 | crates.io |
| borsh-derive | 1.8.1 | crates.io |
| brotli | 9.1.1 | crates.io |
| brotli-decompressor | 5.0.3 | crates.io |
| brotli-decompressor | 6.4.0 | crates.io |
| built | 0.8.1 | crates.io |
| bumpalo | 3.20.3 | crates.io |
| bytemuck | 1.25.2 | crates.io |
| bytemuck_derive | 1.12.1 | crates.io |
| byteorder | 1.5.0 | crates.io |
| byteorder-lite | 0.1.0 | crates.io |
| bytes | 1.12.1 | crates.io |
| calendrical_calculations | 0.2.4 | crates.io |
| calloop | 0.13.0 | crates.io |
| calloop | 0.14.4 | crates.io |
| calloop-wayland-source | 0.3.0 | crates.io |
| calloop-wayland-source | 0.4.1 | crates.io |
| candle-core | 0.11.1 | crates.io |
| candle-nn | 0.11.1 | crates.io |
| cap-primitives | 4.0.3 | crates.io |
| castaway | 0.2.4 | crates.io |
| cc | 1.5.1 | crates.io |
| cexpr | 0.6.0 | crates.io |
| cfg-expr | 0.20.11 | crates.io |
| cfg-if | 1.0.5 | crates.io |
| cfg_aliases | 0.2.2 | crates.io |
| cgl | 0.3.2 | crates.io |
| chacha20 | 0.10.2 | crates.io |
| chacha20 | 0.9.1 | crates.io |
| chacha20poly1305 | 0.10.1 | crates.io |
| chrono | 0.4.45 | crates.io |
| cipher | 0.4.4 | crates.io |
| cipher | 0.5.2 | crates.io |
| clang-sys | 1.9.1 | crates.io |
| clipboard-win | 5.4.1 | crates.io |
| cmov | 0.5.4 | crates.io |
| cobs | 0.3.0 | crates.io |
| codespan-reporting | 0.13.1 | crates.io |
| color | 0.3.3 | crates.io |
| color_quant | 1.1.0 | crates.io |
| combine | 4.6.8 | crates.io |
| compact_str | 0.9.1 | crates.io |
| concurrent-queue | 2.5.0 | crates.io |
| const-oid | 0.10.3 | crates.io |
| const-oid | 0.9.6 | crates.io |
| constant_time_eq | 0.6.2 | crates.io |
| cookie-factory | 0.3.3 | crates.io |
| core-foundation | 0.10.1 | crates.io |
| core-foundation | 0.9.4 | crates.io |
| core-foundation-sys | 0.8.7 | crates.io |
| core-graphics | 0.23.2 | crates.io |
| core-graphics-types | 0.1.3 | crates.io |
| core_detect | 1.0.0 | crates.io |
| core_maths | 0.1.1 | crates.io |
| coreaudio-rs | 0.14.2 | crates.io |
| cpal | 0.18.2 | git https://github.com/storytold/cpal@46a1628163de |
| cpu-time | 1.0.0 | crates.io |
| cpubits | 0.1.1 | crates.io |
| cpufeatures | 0.2.17 | crates.io |
| cpufeatures | 0.3.1 | crates.io |
| craft | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-aaf | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ai-agents | 0.1.0 | git https://github.com/storytold/craft-ai-integrations@d94a3593adcf |
| craft-appkit | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-asr | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-atomic | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-audio | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-automation | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-behavior | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-browse | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-captions | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-cfb | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-cloud-ui | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-cms | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-codepage | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-color | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-color-transform | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-color-ui | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-control | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-control-protocol | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-crop-geom | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-dds | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-develop-model | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-dialogs | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-doc | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-docpath | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-docx | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-dpx | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-draw | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-drawingml | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ecproj-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-exr | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-fcproj-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-flags | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-font-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-font-info | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-font-manager | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-font-os-windows | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-font-store | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-fonts-build | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-frame | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-geom | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-gpu | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-hdr | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-host | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-i18n | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-image-codecs | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-imaging | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-jpeg | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-jsonrpc | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-keymap | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-math | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-media | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-media-source | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-menu | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-metadata | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-naming | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-nightly | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-offcrypto | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-opc | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-pages | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-pathops | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-pcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-pdf | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-platform | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-plist | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-png | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-preview-policy | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-print | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-prproj | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-psd | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-quit | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-raw | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-review | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-settings | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-sniff | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-stream-codecs | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-svg | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-table | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-text | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-texture | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-tga | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-theme | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-theme-store | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-tiff | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-time | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-timeline | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-tracked | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui-canvas | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui-contract | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui-macros | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui-panels | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui-patterns | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui-shell | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-ui-widgets | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-update | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-vectorcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-video | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-wayland | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-web-api | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-web-host | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-win32 | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-window | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-winprint-gdi | 0.1.0 | git https://github.com/storytold/winprint.rs@08c5460c2874 |
| craft-wordmodel | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-xml | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-y4m | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| craft-zip | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| crc32fast | 1.5.2 | crates.io |
| crossbeam-channel | 0.5.17 | crates.io |
| crossbeam-deque | 0.8.8 | crates.io |
| crossbeam-epoch | 0.9.21 | crates.io |
| crossbeam-utils | 0.8.23 | crates.io |
| crunchy | 0.2.4 | crates.io |
| crypto-bigint | 0.5.5 | crates.io |
| crypto-common | 0.1.7 | crates.io |
| crypto-common | 0.2.2 | crates.io |
| ctr | 0.9.2 | crates.io |
| ctutils | 0.4.9 | crates.io |
| cursor-icon | 1.2.0 | crates.io |
| curve25519-dalek | 4.1.3 | crates.io |
| curve25519-dalek | 5.1.0 | crates.io |
| curve25519-dalek-derive | 0.1.1 | crates.io |
| daachorse | 3.0.3 | crates.io |
| darling | 0.20.11 | crates.io |
| darling | 0.24.1 | crates.io |
| darling_core | 0.20.11 | crates.io |
| darling_core | 0.24.1 | crates.io |
| darling_macro | 0.20.11 | crates.io |
| darling_macro | 0.24.1 | crates.io |
| dary_heap | 0.3.9 | crates.io |
| dasp_sample | 0.11.0 | crates.io |
| data-url | 0.3.2 | crates.io |
| der | 0.7.10 | crates.io |
| der | 0.8.3 | crates.io |
| deranged | 0.5.9 | crates.io |
| derive_builder | 0.20.2 | crates.io |
| derive_builder_core | 0.20.2 | crates.io |
| derive_builder_macro | 0.20.2 | crates.io |
| digest | 0.10.7 | crates.io |
| digest | 0.11.3 | crates.io |
| dirs | 7.0.0 | crates.io |
| dirs-sys | 0.5.0 | crates.io |
| dispatch | 0.2.0 | crates.io |
| dispatch2 | 0.3.1 | crates.io |
| display-info | 0.5.10 | crates.io |
| displaydoc | 0.2.7 | crates.io |
| dlib | 0.5.3 | crates.io |
| document-features | 0.2.12 | crates.io |
| downcast-rs | 1.2.1 | crates.io |
| dpi | 0.1.2 | crates.io |
| drm | 0.14.1 | crates.io |
| drm | 0.15.0 | crates.io |
| drm-ffi | 0.9.1 | crates.io |
| drm-fourcc | 2.2.0 | crates.io |
| drm-sys | 0.8.1 | crates.io |
| dunce | 1.0.5 | crates.io |
| dyn-clone | 1.0.20 | crates.io |
| dyn-stack | 0.13.2 | crates.io |
| dyn-stack-macros | 0.1.3 | crates.io |
| ecdsa | 0.16.9 | crates.io |
| ecolor | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| ed25519 | 2.2.3 | crates.io |
| ed25519 | 3.0.0 | crates.io |
| ed25519-dalek | 2.2.0 | crates.io |
| ed25519-dalek | 3.0.0 | crates.io |
| eframe | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| egui | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| egui-wgpu | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| egui-winit | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| egui_glow | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| egui_kittest | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| either | 1.18.0 | crates.io |
| elliptic-curve | 0.13.8 | crates.io |
| emath | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| embedded-io | 0.4.0 | crates.io |
| embedded-io | 0.6.1 | crates.io |
| encoding_rs | 0.8.42 | crates.io |
| endi | 1.1.1 | crates.io |
| enum-as-inner | 0.6.1 | crates.io |
| enum-primitive-derive | 0.3.0 | crates.io |
| enumflags2 | 0.7.12 | crates.io |
| enumflags2_derive | 0.7.12 | crates.io |
| epaint | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| epaint_default_fonts | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 |
| equator | 0.4.2 | crates.io |
| equator-macro | 0.4.2 | crates.io |
| equivalent | 1.0.2 | crates.io |
| errno | 0.3.14 | crates.io |
| error-code | 3.4.0 | crates.io |
| esaxx-rs | 0.1.10 | crates.io |
| euclid | 0.22.14 | crates.io |
| event-listener | 5.4.2 | crates.io |
| event-listener-strategy | 0.5.4 | crates.io |
| exr | 1.74.3 | crates.io |
| extended | 0.1.0 | crates.io |
| fancy-regex | 0.17.0 | crates.io |
| fastrand | 2.5.0 | crates.io |
| fax | 0.2.7 | crates.io |
| fdeflate | 0.3.7 | crates.io |
| fearless_simd | 0.4.1 | crates.io |
| ff | 0.13.1 | crates.io |
| fiat-crypto | 0.2.9 | crates.io |
| fiat-crypto | 0.3.0 | crates.io |
| filetime | 0.2.29 | crates.io |
| find-msvc-tools | 0.1.14 | crates.io |
| fixed_decimal | 0.7.3 | crates.io |
| fixedbitset | 0.5.7 | crates.io |
| flate2 | 1.1.10 | crates.io |
| float-cmp | 0.9.0 | crates.io |
| float8 | 0.7.0 | crates.io |
| fmt-derive | 0.1.2 | crates.io |
| fmt-derive-proc | 0.1.2 | crates.io |
| fmv-macos-events | 0.1.0 | crates.io |
| fnv | 1.0.7 | crates.io |
| foldhash | 0.1.5 | crates.io |
| foldhash | 0.2.0 | crates.io |
| font-types | 0.12.7 | crates.io |
| fontique | 0.11.1 | crates.io |
| foreign-types | 0.5.0 | crates.io |
| foreign-types-macros | 0.2.4 | crates.io |
| foreign-types-shared | 0.3.1 | crates.io |
| form_urlencoded | 1.2.2 | crates.io |
| fs-set-times | 0.20.3 | crates.io |
| futures | 0.3.34 | crates.io |
| futures-channel | 0.3.34 | crates.io |
| futures-core | 0.3.34 | crates.io |
| futures-executor | 0.3.34 | crates.io |
| futures-io | 0.3.34 | crates.io |
| futures-lite | 2.6.1 | crates.io |
| futures-macro | 0.3.34 | crates.io |
| futures-sink | 0.3.34 | crates.io |
| futures-task | 0.3.34 | crates.io |
| futures-util | 0.3.34 | crates.io |
| gbm | 0.18.0 | crates.io |
| gbm-sys | 0.4.0 | crates.io |
| gemm | 0.19.0 | crates.io |
| gemm-c32 | 0.19.0 | crates.io |
| gemm-c64 | 0.19.0 | crates.io |
| gemm-common | 0.19.0 | crates.io |
| gemm-f16 | 0.19.0 | crates.io |
| gemm-f32 | 0.19.0 | crates.io |
| gemm-f64 | 0.19.0 | crates.io |
| generic-array | 0.14.7 | crates.io |
| gethostname | 1.1.0 | crates.io |
| getrandom | 0.2.17 | crates.io |
| getrandom | 0.3.4 | crates.io |
| getrandom | 0.4.3 | crates.io |
| ghash | 0.5.1 | crates.io |
| gif | 0.14.2 | crates.io |
| gl | 0.14.0 | crates.io |
| gl_generator | 0.14.0 | crates.io |
| glifo | 0.3.0 | crates.io |
| glob | 0.3.4 | crates.io |
| glow | 0.17.0 | crates.io |
| glutin | 0.32.3 | crates.io |
| glutin-winit | 0.5.0 | crates.io |
| glutin_egl_sys | 0.7.1 | crates.io |
| glutin_glx_sys | 0.6.1 | crates.io |
| glutin_wgl_sys | 0.6.1 | crates.io |
| gpu-allocator | 0.28.0 | crates.io |
| group | 0.13.0 | crates.io |
| guillotiere | 0.7.0 | crates.io |
| half | 2.7.1 | crates.io |
| harfrust | 0.12.0 | crates.io |
| harfrust | 0.13.3 | crates.io |
| hashbrown | 0.15.5 | crates.io |
| hashbrown | 0.16.1 | crates.io |
| hashbrown | 0.17.1 | crates.io |
| hayro-ccitt | 0.3.0 | crates.io |
| hayro-jbig2 | 0.3.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| hayro-jpeg2000 | 0.3.5 | crates.io |
| hayro-syntax | 0.7.2 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| heck | 0.5.0 | crates.io |
| hermit-abi | 0.5.3 | crates.io |
| hex | 0.4.3 | crates.io |
| hkdf | 0.12.4 | crates.io |
| hmac | 0.12.1 | crates.io |
| hmac | 0.13.0 | crates.io |
| http | 1.5.0 | crates.io |
| httparse | 1.10.1 | crates.io |
| hybrid-array | 0.4.15 | crates.io |
| iana-time-zone | 0.1.65 | crates.io |
| iana-time-zone-haiku | 0.1.2 | crates.io |
| icu_calendar | 2.3.0 | crates.io |
| icu_collator | 2.3.1 | crates.io |
| icu_collections | 2.3.0 | crates.io |
| icu_datetime | 2.3.0 | crates.io |
| icu_decimal | 2.3.0 | crates.io |
| icu_locale_core | 2.3.0 | crates.io |
| icu_locale_fallback | 2.3.0 | crates.io |
| icu_locale_fallback_data | 2.3.0 | crates.io |
| icu_normalizer | 2.3.0 | crates.io |
| icu_normalizer_data | 2.3.0 | crates.io |
| icu_pattern | 0.5.0 | crates.io |
| icu_plurals | 2.3.0 | crates.io |
| icu_properties | 2.3.0 | crates.io |
| icu_properties_data | 2.3.0 | crates.io |
| icu_provider | 2.3.1 | crates.io |
| icu_provider_adapters | 2.3.0 | crates.io |
| icu_provider_blob | 2.3.0 | crates.io |
| icu_time | 2.3.0 | crates.io |
| ident_case | 1.0.1 | crates.io |
| idna | 1.1.0 | crates.io |
| idna_adapter | 1.2.2 | crates.io |
| image | 0.25.10 | crates.io |
| image-webp | 0.2.4 | crates.io |
| imagesize | 0.15.0 | crates.io |
| indexmap | 2.14.2 | crates.io |
| inotify | 0.11.5 | crates.io |
| inotify-sys | 0.1.8 | crates.io |
| inout | 0.1.4 | crates.io |
| inout | 0.2.6 | crates.io |
| interpolate_name | 0.2.4 | crates.io |
| inventory | 0.3.25 | crates.io |
| io-extras | 0.19.0 | crates.io |
| io-lifetimes | 2.0.4 | crates.io |
| io-lifetimes | 3.0.1 | crates.io |
| ipnet | 2.12.2 | crates.io |
| itertools | 0.13.0 | crates.io |
| itertools | 0.14.0 | crates.io |
| itertools | 0.15.0 | crates.io |
| itoa | 1.0.18 | crates.io |
| jni | 0.22.4 | crates.io |
| jni-macros | 0.22.4 | crates.io |
| jni-sys | 0.3.1 | crates.io |
| jni-sys | 0.4.1 | crates.io |
| jni-sys-macros | 0.4.1 | crates.io |
| jobserver | 0.1.35 | crates.io |
| jpeg-encoder | 0.7.1 | crates.io |
| js-sys | 0.3.106 | crates.io |
| keyboard-types | 0.8.3 | crates.io |
| khronos-egl | 6.0.0 | crates.io |
| khronos_api | 3.1.0 | crates.io |
| kittest | 0.5.0 | crates.io |
| kqueue | 1.2.1 | crates.io |
| kqueue-sys | 1.1.2 | crates.io |
| kurbo | 0.13.1 | crates.io |
| lazy_static | 1.5.0 | crates.io |
| lebe | 0.5.3 | crates.io |
| libc | 0.2.189 | crates.io |
| libfuzzer-sys | 0.4.13 | crates.io |
| libloading | 0.8.9 | crates.io |
| libm | 0.2.16 | crates.io |
| libredox | 0.1.25 | crates.io |
| libspa | 0.10.1 | crates.io |
| libspa-sys | 0.10.1 | crates.io |
| libwayshot-xcap | 0.3.3 | crates.io |
| linebender_resource_handle | 0.1.1 | crates.io |
| linesweeper | 0.5.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f |
| linux-raw-sys | 0.12.1 | crates.io |
| linux-raw-sys | 0.4.15 | crates.io |
| linux-raw-sys | 0.9.4 | crates.io |
| litemap | 0.8.3 | crates.io |
| litrs | 1.0.0 | crates.io |
| lock_api | 0.4.14 | crates.io |
| log | 0.4.34 | crates.io |
| mach2 | 0.6.0 | crates.io |
| macro_rules_attribute | 0.2.3 | crates.io |
| macro_rules_attribute-proc_macro | 0.2.3 | crates.io |
| maybe-owned | 0.3.4 | crates.io |
| maybe-rayon | 0.1.1 | crates.io |
| md-5 | 0.10.6 | crates.io |
| md-5 | 0.11.0 | crates.io |
| memchr | 2.8.3 | crates.io |
| memmap2 | 0.9.11 | crates.io |
| memoffset | 0.9.1 | crates.io |
| minimal-lexical | 0.2.1 | crates.io |
| miniz_oxide | 0.8.9 | crates.io |
| miniz_oxide | 0.9.1 | crates.io |
| mio | 1.2.3 | crates.io |
| monostate | 0.1.18 | crates.io |
| monostate-impl | 0.1.18 | crates.io |
| moxcms | 0.8.1 | crates.io |
| muda | 0.21.2 | crates.io |
| multiversion | 0.8.1 | crates.io |
| multiversion-macros | 0.8.1 | crates.io |
| multiversion_no_op | 1.0.0 | crates.io |
| naga | 30.0.1 | crates.io |
| naga-types | 30.0.1 | crates.io |
| ndk | 0.9.0 | crates.io |
| ndk-context | 0.1.1 | crates.io |
| ndk-sys | 0.6.0+11769913 | crates.io |
| new_debug_unreachable | 1.0.6 | crates.io |
| nix | 0.31.3 | crates.io |
| no_std_io2 | 0.9.4 | crates.io |
| nohash-hasher | 0.2.0 | crates.io |
| nom | 7.1.3 | crates.io |
| nom | 8.0.0 | crates.io |
| noop_proc_macro | 0.3.0 | crates.io |
| notify | 9.0.0 | crates.io |
| notify-types | 2.3.1 | crates.io |
| ntapi | 0.4.3 | crates.io |
| num-bigint | 0.4.8 | crates.io |
| num-bigint-dig | 0.8.6 | crates.io |
| num-complex | 0.4.6 | crates.io |
| num-conv | 0.2.2 | crates.io |
| num-derive | 0.4.2 | crates.io |
| num-integer | 0.1.47 | crates.io |
| num-iter | 0.1.46 | crates.io |
| num-rational | 0.4.2 | crates.io |
| num-traits | 0.2.19 | crates.io |
| num_cpus | 1.17.0 | crates.io |
| num_enum | 0.7.6 | crates.io |
| num_enum_derive | 0.7.6 | crates.io |
| objc-sys | 0.3.5 | crates.io |
| objc2 | 0.5.2 | crates.io |
| objc2 | 0.6.5 | crates.io |
| objc2-app-kit | 0.2.2 | crates.io |
| objc2-app-kit | 0.3.2 | crates.io |
| objc2-audio-toolbox | 0.3.2 | crates.io |
| objc2-av-foundation | 0.3.2 | crates.io |
| objc2-avf-audio | 0.3.2 | crates.io |
| objc2-cloud-kit | 0.2.2 | crates.io |
| objc2-cloud-kit | 0.3.2 | crates.io |
| objc2-contacts | 0.2.2 | crates.io |
| objc2-core-audio | 0.3.2 | crates.io |
| objc2-core-audio-types | 0.3.2 | crates.io |
| objc2-core-data | 0.2.2 | crates.io |
| objc2-core-data | 0.3.2 | crates.io |
| objc2-core-foundation | 0.3.2 | crates.io |
| objc2-core-graphics | 0.3.2 | crates.io |
| objc2-core-image | 0.2.2 | crates.io |
| objc2-core-image | 0.3.2 | crates.io |
| objc2-core-location | 0.2.2 | crates.io |
| objc2-core-media | 0.3.2 | crates.io |
| objc2-core-services | 0.3.2 | crates.io |
| objc2-core-text | 0.3.2 | crates.io |
| objc2-core-video | 0.3.2 | crates.io |
| objc2-encode | 4.1.0 | crates.io |
| objc2-foundation | 0.2.2 | crates.io |
| objc2-foundation | 0.3.2 | crates.io |
| objc2-image-io | 0.3.2 | crates.io |
| objc2-io-kit | 0.3.2 | crates.io |
| objc2-io-surface | 0.3.2 | crates.io |
| objc2-link-presentation | 0.2.2 | crates.io |
| objc2-media-toolbox | 0.3.2 | crates.io |
| objc2-metal | 0.2.2 | crates.io |
| objc2-metal | 0.3.2 | crates.io |
| objc2-quartz-core | 0.2.2 | crates.io |
| objc2-quartz-core | 0.3.2 | crates.io |
| objc2-symbols | 0.2.2 | crates.io |
| objc2-ui-kit | 0.2.2 | crates.io |
| objc2-ui-kit | 0.3.2 | crates.io |
| objc2-uniform-type-identifiers | 0.2.2 | crates.io |
| objc2-user-notifications | 0.2.2 | crates.io |
| objc2-video-toolbox | 0.3.2 | crates.io |
| once_cell | 1.21.4 | crates.io |
| opaque-debug | 0.3.1 | crates.io |
| openssl-probe | 0.2.1 | crates.io |
| option-ext | 0.2.0 | crates.io |
| orbclient | 0.3.55 | crates.io |
| ordered-float | 5.5.0 | crates.io |
| ordered-stream | 0.2.0 | crates.io |
| os_pipe | 1.2.3 | crates.io |
| p256 | 0.13.2 | crates.io |
| p384 | 0.13.1 | crates.io |
| parking | 2.2.1 | crates.io |
| parking_lot | 0.12.5 | crates.io |
| parking_lot_core | 0.9.12 | crates.io |
| parlance | 0.1.1 | crates.io |
| paste | 1.0.15 | crates.io |
| pastey | 0.1.1 | crates.io |
| pastey | 0.2.3 | crates.io |
| pem-rfc7468 | 0.7.0 | crates.io |
| pem-rfc7468 | 1.0.0 | crates.io |
| peniko | 0.6.1 | crates.io |
| percent-encoding | 2.3.2 | crates.io |
| petgraph | 0.8.3 | crates.io |
| phf | 0.14.0 | crates.io |
| phf_generator | 0.14.0 | crates.io |
| phf_macros | 0.14.0 | crates.io |
| phf_shared | 0.14.0 | crates.io |
| pico-args | 0.5.0 | crates.io |
| pin-project | 1.1.13 | crates.io |
| pin-project-internal | 1.1.13 | crates.io |
| pin-project-lite | 0.2.17 | crates.io |
| piper | 0.2.5 | crates.io |
| pipewire | 0.10.1 | crates.io |
| pipewire-sys | 0.10.1 | crates.io |
| pkcs1 | 0.7.5 | crates.io |
| pkcs5 | 0.7.1 | crates.io |
| pkcs8 | 0.10.2 | crates.io |
| pkcs8 | 0.11.0 | crates.io |
| pkg-config | 0.3.34 | crates.io |
| plain | 0.2.3 | crates.io |
| plist | 1.10.3 | crates.io |
| png | 0.17.16 | crates.io |
| png | 0.18.1 | crates.io |
| polling | 3.11.0 | crates.io |
| pollster | 0.4.0 | crates.io |
| pollster | 1.0.1 | crates.io |
| poly1305 | 0.8.0 | crates.io |
| polycool | 0.4.0 | crates.io |
| polyval | 0.6.2 | crates.io |
| portable-atomic | 1.15.0 | crates.io |
| portable-atomic-util | 0.2.8 | crates.io |
| postcard | 1.1.3 | crates.io |
| potential_utf | 0.1.6 | crates.io |
| powerfmt | 0.2.1 | crates.io |
| ppv-lite86 | 0.2.21 | crates.io |
| presser | 0.3.1 | crates.io |
| primeorder | 0.13.6 | crates.io |
| proc-macro-crate | 3.5.0 | crates.io |
| proc-macro-error | 1.0.4 | crates.io |
| proc-macro-error-attr | 1.0.4 | crates.io |
| proc-macro2 | 1.0.107 | crates.io |
| profiling | 1.0.18 | crates.io |
| profiling-procmacros | 1.0.18 | crates.io |
| proptest | 1.12.0 | crates.io |
| pulp | 0.22.3 | crates.io |
| pulp-wasm-simd-flag | 0.1.1 | crates.io |
| pulseaudio | 0.3.2 | crates.io |
| pxfm | 0.1.30 | crates.io |
| qoi | 0.4.1 | crates.io |
| quick-error | 1.2.3 | crates.io |
| quick-error | 2.0.1 | crates.io |
| quick-xml | 0.41.0 | crates.io |
| quick-xml | 0.42.0 | crates.io |
| quote | 1.0.47 | crates.io |
| r-efi | 5.3.0 | crates.io |
| r-efi | 6.0.0 | crates.io |
| rand | 0.10.3 | crates.io |
| rand | 0.8.8 | crates.io |
| rand | 0.9.5 | crates.io |
| rand_chacha | 0.3.1 | crates.io |
| rand_chacha | 0.9.0 | crates.io |
| rand_core | 0.10.1 | crates.io |
| rand_core | 0.6.4 | crates.io |
| rand_core | 0.9.5 | crates.io |
| rand_distr | 0.5.1 | crates.io |
| rand_xorshift | 0.5.0 | crates.io |
| range-alloc | 0.1.5 | crates.io |
| rav1e | 0.8.1 | crates.io |
| raw-cpuid | 11.6.0 | crates.io |
| raw-window-handle | 0.6.2 | crates.io |
| raw-window-metal | 1.1.0 | crates.io |
| rayon | 1.12.0 | crates.io |
| rayon-cond | 0.4.0 | crates.io |
| rayon-core | 1.13.0 | crates.io |
| read-fonts | 0.41.0 | crates.io |
| read-fonts | 0.43.3 | crates.io |
| read-fonts | 0.44.0 | crates.io |
| reborrow | 0.5.5 | crates.io |
| redox_syscall | 0.4.1 | crates.io |
| redox_syscall | 0.5.18 | crates.io |
| redox_syscall | 0.9.4 | crates.io |
| redox_users | 0.5.3 | crates.io |
| ref-cast | 1.0.27 | crates.io |
| ref-cast-impl | 1.0.27 | crates.io |
| regex | 1.13.1 | crates.io |
| regex-automata | 0.4.18 | crates.io |
| regex-lite | 0.1.9 | crates.io |
| regex-syntax | 0.8.11 | crates.io |
| renderdoc-sys | 1.1.0 | crates.io |
| resvg | 0.48.1 | crates.io |
| rfc6979 | 0.4.0 | crates.io |
| rfd | 0.17.2 | crates.io |
| rgb | 0.8.53 | crates.io |
| ring | 0.17.14 | crates.io |
| rmcp | 3.6.0 | crates.io |
| rmcp-macros | 3.7.0 | crates.io |
| roxmltree | 0.21.2 | crates.io |
| rsa | 0.9.10 | crates.io |
| rustc-hash | 1.1.0 | crates.io |
| rustc-hash | 2.1.3 | crates.io |
| rustc_version | 0.4.1 | crates.io |
| rustix | 0.38.44 | crates.io |
| rustix | 1.1.6 | crates.io |
| rustix-linux-procfs | 0.1.1 | crates.io |
| rustls | 0.23.46 | crates.io |
| rustls-native-certs | 0.8.4 | crates.io |
| rustls-pki-types | 1.15.1 | crates.io |
| rustls-platform-verifier | 0.7.1 | crates.io |
| rustls-platform-verifier-android | 0.2.0 | crates.io |
| rustls-rustcrypto | 0.0.2-alpha | crates.io |
| rustls-webpki | 0.102.8 | crates.io |
| rustls-webpki | 0.103.15 | crates.io |
| rustversion | 1.0.23 | crates.io |
| rusty-fork | 0.3.1 | crates.io |
| ruzstd | 0.9.1 | crates.io |
| ryu | 1.0.23 | crates.io |
| safetensors | 0.8.0 | crates.io |
| same-file | 1.0.6 | crates.io |
| schannel | 0.1.29 | crates.io |
| schemars | 1.2.3 | crates.io |
| schemars_derive | 1.2.3 | crates.io |
| scoped-tls | 1.0.1 | crates.io |
| scopeguard | 1.2.0 | crates.io |
| sec1 | 0.7.3 | crates.io |
| security-framework | 3.7.0 | crates.io |
| security-framework-sys | 2.17.0 | crates.io |
| self_cell | 1.3.0 | crates.io |
| semver | 1.0.28 | crates.io |
| send_wrapper | 0.6.0 | crates.io |
| seq-macro | 0.3.6 | crates.io |
| serde | 1.0.229 | crates.io |
| serde_core | 1.0.229 | crates.io |
| serde_derive | 1.0.229 | crates.io |
| serde_derive_internals | 0.30.0 | crates.io |
| serde_json | 1.0.154 | crates.io |
| serde_repr | 0.1.21 | crates.io |
| serde_spanned | 1.1.2 | crates.io |
| sha1 | 0.11.0 | crates.io |
| sha2 | 0.10.9 | crates.io |
| sha2 | 0.11.3 | crates.io |
| shlex | 1.3.0 | crates.io |
| shlex | 2.0.1 | crates.io |
| signal-hook-registry | 1.4.8 | crates.io |
| signature | 2.2.0 | crates.io |
| signature | 3.0.0 | crates.io |
| simd-adler32 | 0.3.10 | crates.io |
| simd_cesu8 | 1.2.0 | crates.io |
| simd_helpers | 0.1.0 | crates.io |
| simdutf8 | 0.1.5 | crates.io |
| simplecss | 0.2.2 | crates.io |
| siphasher | 1.0.4 | crates.io |
| skrifa | 0.44.0 | crates.io |
| skrifa | 0.47.0 | crates.io |
| slab | 0.4.12 | crates.io |
| slotmap | 1.1.1 | crates.io |
| smallvec | 1.16.2 | crates.io |
| smithay-client-toolkit | 0.19.2 | crates.io |
| smithay-client-toolkit | 0.20.0 | crates.io |
| smithay-clipboard | 0.7.3 | crates.io |
| smol_str | 0.2.2 | crates.io |
| socket2 | 0.6.5 | crates.io |
| spin | 0.9.9 | crates.io |
| spirv | 0.4.0+sdk-1.4.341.0 | crates.io |
| spki | 0.7.3 | crates.io |
| spki | 0.8.1 | crates.io |
| spm_precompiled | 0.1.4 | crates.io |
| stable_deref_trait | 1.2.1 | crates.io |
| static_assertions | 1.1.0 | crates.io |
| strict-num | 0.1.1 | crates.io |
| stringprep | 0.1.5 | crates.io |
| strsim | 0.11.1 | crates.io |
| strum | 0.28.0 | crates.io |
| strum_macros | 0.28.0 | crates.io |
| subtle | 2.6.1 | crates.io |
| svgtypes | 0.16.2 | crates.io |
| symphonia | 0.5.5 | crates.io |
| symphonia | 0.6.1 | crates.io |
| symphonia-bundle-flac | 0.5.5 | crates.io |
| symphonia-bundle-flac | 0.6.1 | crates.io |
| symphonia-bundle-mp3 | 0.5.5 | crates.io |
| symphonia-bundle-mp3 | 0.6.1 | crates.io |
| symphonia-codec-aac | 0.5.5 | crates.io |
| symphonia-codec-aac | 0.6.1 | crates.io |
| symphonia-codec-adpcm | 0.6.1 | crates.io |
| symphonia-codec-alac | 0.5.5 | crates.io |
| symphonia-codec-alac | 0.6.1 | crates.io |
| symphonia-codec-pcm | 0.5.5 | crates.io |
| symphonia-codec-pcm | 0.6.1 | crates.io |
| symphonia-codec-vorbis | 0.5.5 | crates.io |
| symphonia-codec-vorbis | 0.6.1 | crates.io |
| symphonia-common | 0.6.1 | crates.io |
| symphonia-core | 0.5.5 | crates.io |
| symphonia-core | 0.6.1 | crates.io |
| symphonia-format-caf | 0.6.1 | crates.io |
| symphonia-format-isomp4 | 0.5.5 | crates.io |
| symphonia-format-isomp4 | 0.6.1 | crates.io |
| symphonia-format-mkv | 0.6.1 | crates.io |
| symphonia-format-ogg | 0.5.5 | crates.io |
| symphonia-format-ogg | 0.6.1 | crates.io |
| symphonia-format-riff | 0.5.5 | crates.io |
| symphonia-format-riff | 0.6.1 | crates.io |
| symphonia-metadata | 0.5.5 | crates.io |
| symphonia-metadata | 0.6.1 | crates.io |
| symphonia-utils-xiph | 0.5.5 | crates.io |
| syn | 1.0.109 | crates.io |
| syn | 2.0.119 | crates.io |
| syn | 3.0.6 | crates.io |
| synstructure | 0.14.0 | crates.io |
| sys-locale | 0.3.2 | crates.io |
| sysctl | 0.6.0 | crates.io |
| sysinfo | 0.39.6 | crates.io |
| system-deps | 7.0.8 | crates.io |
| tar | 0.4.46 | crates.io |
| target-features | 0.1.6 | crates.io |
| target-lexicon | 0.13.5 | crates.io |
| tempfile | 3.27.0 | crates.io |
| termcolor | 1.4.1 | crates.io |
| thiserror | 1.0.69 | crates.io |
| thiserror | 2.0.21 | crates.io |
| thiserror-impl | 1.0.69 | crates.io |
| thiserror-impl | 2.0.21 | crates.io |
| tiff | 0.11.3 | crates.io |
| time | 0.3.55 | crates.io |
| time-core | 0.1.9 | crates.io |
| time-macros | 0.2.32 | crates.io |
| tiny-skia | 0.12.0 | crates.io |
| tiny-skia-path | 0.12.0 | crates.io |
| tinystr | 0.8.4 | crates.io |
| tinyvec | 1.13.3 | crates.io |
| tokenizers | 0.23.2 | crates.io |
| tokio | 1.54.1 | crates.io |
| tokio-macros | 2.7.2 | crates.io |
| tokio-util | 0.7.19 | crates.io |
| toml | 1.1.8+spec-1.1.0 | crates.io |
| toml_datetime | 1.1.2+spec-1.1.0 | crates.io |
| toml_edit | 0.25.15+spec-1.1.0 | crates.io |
| toml_parser | 1.1.5+spec-1.1.0 | crates.io |
| toml_writer | 1.1.3+spec-1.1.0 | crates.io |
| tracing | 0.1.44 | crates.io |
| tracing-attributes | 0.1.31 | crates.io |
| tracing-core | 0.1.36 | crates.io |
| tree_magic_mini | 3.2.2 | crates.io |
| type-map | 0.5.1 | crates.io |
| typed-path | 0.13.0 | crates.io |
| typeid | 1.0.3 | crates.io |
| typenum | 1.20.1 | crates.io |
| uds_windows | 1.2.1 | crates.io |
| unarray | 0.1.4 | crates.io |
| unicode-bidi | 0.3.18 | crates.io |
| unicode-bidi-mirroring | 0.4.0 | crates.io |
| unicode-general-category | 1.1.0 | crates.io |
| unicode-ident | 1.0.26 | crates.io |
| unicode-linebreak | 0.1.5 | crates.io |
| unicode-normalization | 0.1.26 | crates.io |
| unicode-normalization-alignments | 0.1.12 | crates.io |
| unicode-properties | 0.1.4 | crates.io |
| unicode-segmentation | 1.13.3 | crates.io |
| unicode-width | 0.2.2 | crates.io |
| unicode_categories | 0.1.1 | crates.io |
| universal-hash | 0.5.1 | crates.io |
| untrusted | 0.9.0 | crates.io |
| ureq | 3.5.0 | crates.io |
| ureq-proto | 0.6.5 | crates.io |
| url | 2.5.8 | crates.io |
| usvg | 0.48.1 | crates.io |
| utf16_iter | 1.0.5 | crates.io |
| utf8-zero | 0.8.1 | crates.io |
| utf8_iter | 1.0.4 | crates.io |
| uuid | 1.26.1 | crates.io |
| v_frame | 0.3.9 | crates.io |
| vello_common | 0.2.0 | crates.io |
| vello_cpu | 0.2.0 | crates.io |
| verifysign | 1.0.1 | crates.io |
| version-compare | 0.2.1 | crates.io |
| version_check | 0.9.5 | crates.io |
| wait-timeout | 0.2.1 | crates.io |
| walkdir | 2.5.0 | crates.io |
| wasi | 0.11.1+wasi-snapshot-preview1 | crates.io |
| wasip2 | 1.0.4+wasi-0.2.12 | crates.io |
| wasm-bindgen | 0.2.129 | crates.io |
| wasm-bindgen-futures | 0.4.79 | crates.io |
| wasm-bindgen-macro | 0.2.129 | crates.io |
| wasm-bindgen-macro-support | 0.2.129 | crates.io |
| wasm-bindgen-shared | 0.2.129 | crates.io |
| wayland-backend | 0.3.17 | crates.io |
| wayland-client | 0.31.15 | crates.io |
| wayland-csd-frame | 0.3.0 | crates.io |
| wayland-cursor | 0.31.14 | crates.io |
| wayland-protocols | 0.32.13 | crates.io |
| wayland-protocols-experimental | 20250721.0.1 | crates.io |
| wayland-protocols-misc | 0.3.12 | crates.io |
| wayland-protocols-wlr | 0.3.12 | crates.io |
| wayland-scanner | 0.31.11 | crates.io |
| wayland-server | 0.31.14 | crates.io |
| wayland-sys | 0.31.11 | crates.io |
| web-sys | 0.3.106 | crates.io |
| web-time | 1.1.0 | crates.io |
| webpki-root-certs | 1.0.9 | crates.io |
| webpki-roots | 1.0.12 | crates.io |
| weezl | 0.1.12 | crates.io |
| wgpu | 30.0.1 | crates.io |
| wgpu-core | 30.0.1 | crates.io |
| wgpu-core-deps-apple | 30.0.1 | crates.io |
| wgpu-core-deps-emscripten | 30.0.1 | crates.io |
| wgpu-core-deps-wasm | 30.0.1 | crates.io |
| wgpu-core-deps-windows-linux-android | 30.0.1 | crates.io |
| wgpu-hal | 30.0.1 | crates.io |
| wgpu-naga-bridge | 30.0.1 | crates.io |
| wgpu-types | 30.0.1 | crates.io |
| widestring | 1.2.1 | crates.io |
| winapi | 0.3.9 | crates.io |
| winapi-i686-pc-windows-gnu | 0.4.0 | crates.io |
| winapi-util | 0.1.11 | crates.io |
| winapi-x86_64-pc-windows-gnu | 0.4.0 | crates.io |
| windows | 0.62.2 | crates.io |
| windows-collections | 0.3.2 | crates.io |
| windows-core | 0.62.2 | crates.io |
| windows-future | 0.3.2 | crates.io |
| windows-implement | 0.60.2 | crates.io |
| windows-interface | 0.59.3 | crates.io |
| windows-link | 0.2.1 | crates.io |
| windows-numerics | 0.3.1 | crates.io |
| windows-registry | 0.6.1 | crates.io |
| windows-result | 0.4.1 | crates.io |
| windows-strings | 0.5.1 | crates.io |
| windows-sys | 0.52.0 | crates.io |
| windows-sys | 0.59.0 | crates.io |
| windows-sys | 0.61.2 | crates.io |
| windows-targets | 0.52.6 | crates.io |
| windows-threading | 0.2.1 | crates.io |
| windows_aarch64_gnullvm | 0.52.6 | crates.io |
| windows_aarch64_msvc | 0.52.6 | crates.io |
| windows_i686_gnu | 0.52.6 | crates.io |
| windows_i686_gnullvm | 0.52.6 | crates.io |
| windows_i686_msvc | 0.52.6 | crates.io |
| windows_x86_64_gnu | 0.52.6 | crates.io |
| windows_x86_64_gnullvm | 0.52.6 | crates.io |
| windows_x86_64_msvc | 0.52.6 | crates.io |
| winit | 0.30.13 | git https://github.com/storytold/winit.git@60d49bec0ab2 |
| winnow | 1.0.4 | crates.io |
| winprint | 0.2.1 | git https://github.com/storytold/winprint.rs@08c5460c2874 |
| winreg | 0.55.0 | crates.io |
| winresource | 0.1.34 | crates.io |
| winsafe | 0.0.29 | crates.io |
| winx | 0.36.4 | crates.io |
| wit-bindgen | 0.57.1 | crates.io |
| wl-clipboard-rs | 0.9.4 | crates.io |
| write16 | 1.0.0 | crates.io |
| writeable | 0.6.4 | crates.io |
| wuff | 0.2.10 | crates.io |
| x11-dl | 2.21.0 | crates.io |
| x11rb | 0.13.2 | crates.io |
| x11rb-protocol | 0.13.2 | crates.io |
| x25519-dalek | 2.0.1 | crates.io |
| xcap | 0.9.8 | crates.io |
| xcb | 1.7.1 | crates.io |
| xcursor | 0.3.11 | crates.io |
| xkbcommon-dl | 0.4.2 | crates.io |
| xkeysym | 0.2.1 | crates.io |
| xml | 1.4.0 | crates.io |
| xml-rs | 0.8.29 | crates.io |
| xxhash-rust | 0.8.21 | crates.io |
| y4m | 0.8.0 | crates.io |
| yeslogic-fontconfig-sys | 6.0.1 | crates.io |
| yoke | 0.8.3 | crates.io |
| yoke-derive | 0.8.4 | crates.io |
| zbus | 5.19.0 | crates.io |
| zbus-lockstep | 0.5.2 | crates.io |
| zbus-lockstep-macros | 0.5.2 | crates.io |
| zbus_macros | 5.19.0 | crates.io |
| zbus_names | 4.3.4 | crates.io |
| zbus_xml | 5.2.1 | crates.io |
| zcheapstr | 1.1.0 | crates.io |
| zerocopy | 0.8.59 | crates.io |
| zerocopy-derive | 0.8.59 | crates.io |
| zerofrom | 0.1.8 | crates.io |
| zerofrom-derive | 0.1.8 | crates.io |
| zeroize | 1.9.0 | crates.io |
| zeroize_derive | 1.5.0 | crates.io |
| zerotrie | 0.2.5 | crates.io |
| zerovec | 0.11.8 | crates.io |
| zerovec-derive | 0.11.7 | crates.io |
| zip | 9.9.0 | crates.io |
| zlib-rs | 0.6.8 | crates.io |
| zmij | 1.0.23 | crates.io |
| zune-core | 0.5.3 | crates.io |
| zune-inflate | 0.2.54 | crates.io |
| zune-jpeg | 0.5.15 | crates.io |
| zvariant | 5.15.0 | crates.io |
| zvariant_derive | 5.15.0 | crates.io |
| zvariant_utils | 4.2.0 | crates.io |

## EffectCraft — `craft/effectcraft/Cargo.lock` (953 paquets externes)

| Paquet | Version | Source |
|---|---|---|
| accesskit | 0.25.1 | crates.io |
| accesskit_atspi_common | 0.21.0 | crates.io |
| accesskit_consumer | 0.39.1 | crates.io |
| accesskit_ios | 0.2.1 | crates.io |
| accesskit_macos | 0.27.1 | crates.io |
| accesskit_unix | 0.24.0 | crates.io |
| accesskit_windows | 0.35.1 | crates.io |
| accesskit_winit | 0.34.1 | crates.io |
| adler2 | 2.0.1 | crates.io |
| ahash | 0.8.12 | crates.io |
| aho-corasick | 1.1.5 | crates.io |
| aligned | 0.4.3 | crates.io |
| aligned-vec | 0.6.4 | crates.io |
| alloc-no-stdlib | 3.0.0 | crates.io |
| alloc-stdlib | 0.3.0 | crates.io |
| allocator-api2 | 0.2.21 | crates.io |
| alsa | 0.11.0 | crates.io |
| alsa-sys | 0.4.0 | crates.io |
| ambient-authority | 0.0.2 | crates.io |
| android-activity | 0.6.1 | crates.io |
| android-properties | 0.2.2 | crates.io |
| android_system_properties | 0.1.6 | crates.io |
| annotate-snippets | 0.11.5 | crates.io |
| anstyle | 1.0.14 | crates.io |
| anyhow | 1.0.104 | crates.io |
| arbitrary | 1.5.0 | crates.io |
| arboard | 3.6.1 | crates.io |
| arg_enum_proc_macro | 0.3.4 | crates.io |
| arrayref | 0.3.9 | crates.io |
| arrayvec | 0.7.8 | crates.io |
| as-raw-xcb-connection | 1.0.1 | crates.io |
| as-slice | 0.2.1 | crates.io |
| ash | 0.38.0+1.3.281 | crates.io |
| async-broadcast | 0.7.2 | crates.io |
| async-channel | 2.5.0 | crates.io |
| async-executor | 1.14.0 | crates.io |
| async-io | 2.6.0 | crates.io |
| async-lock | 3.4.2 | crates.io |
| async-process | 2.5.0 | crates.io |
| async-recursion | 1.1.1 | crates.io |
| async-signal | 0.2.14 | crates.io |
| async-task | 4.7.1 | crates.io |
| async-trait | 0.1.92 | crates.io |
| atomic-waker | 1.1.2 | crates.io |
| atspi | 0.29.0 | crates.io |
| atspi-common | 0.13.0 | crates.io |
| atspi-proxies | 0.13.0 | crates.io |
| autocfg | 1.5.1 | crates.io |
| av-scenechange | 0.14.1 | crates.io |
| av1-grain | 0.2.5 | crates.io |
| base64 | 0.13.1 | crates.io |
| base64 | 0.22.1 | crates.io |
| base64 | 0.23.1 | crates.io |
| base64ct | 1.8.3 | crates.io |
| bindgen | 0.72.1 | crates.io |
| bit-set | 0.10.0 | crates.io |
| bit-set | 0.8.0 | crates.io |
| bit-vec | 0.8.0 | crates.io |
| bit-vec | 0.9.1 | crates.io |
| bit_field | 0.10.3 | crates.io |
| bitflags | 1.3.2 | crates.io |
| bitflags | 2.13.2 | crates.io |
| bitstream-io | 4.10.0 | crates.io |
| blake3 | 1.8.7 | crates.io |
| block-buffer | 0.10.4 | crates.io |
| block-buffer | 0.12.2 | crates.io |
| block2 | 0.5.1 | crates.io |
| block2 | 0.6.2 | crates.io |
| blocking | 1.7.0 | crates.io |
| boa_ast | 0.22.0 | crates.io |
| boa_engine | 0.22.0 | crates.io |
| boa_gc | 0.22.0 | crates.io |
| boa_interner | 0.22.0 | crates.io |
| boa_macros | 0.22.0 | crates.io |
| boa_parser | 0.22.0 | crates.io |
| boa_string | 0.22.0 | crates.io |
| brotli | 9.1.1 | crates.io |
| brotli-decompressor | 6.4.0 | crates.io |
| built | 0.8.1 | crates.io |
| bumpalo | 3.20.3 | crates.io |
| bytemuck | 1.25.2 | crates.io |
| bytemuck_derive | 1.12.1 | crates.io |
| byteorder | 1.5.0 | crates.io |
| byteorder-lite | 0.1.0 | crates.io |
| bytes | 1.12.1 | crates.io |
| calendrical_calculations | 0.2.4 | crates.io |
| calloop | 0.13.0 | crates.io |
| calloop | 0.14.4 | crates.io |
| calloop-wayland-source | 0.3.0 | crates.io |
| calloop-wayland-source | 0.4.1 | crates.io |
| candle-core | 0.11.1 | crates.io |
| candle-nn | 0.11.1 | crates.io |
| cap-primitives | 4.0.3 | crates.io |
| cap-std | 4.0.3 | crates.io |
| cast | 0.3.0 | crates.io |
| castaway | 0.2.4 | crates.io |
| cc | 1.5.1 | crates.io |
| cexpr | 0.6.0 | crates.io |
| cfg-expr | 0.20.11 | crates.io |
| cfg-if | 1.0.5 | crates.io |
| cfg_aliases | 0.2.2 | crates.io |
| cgl | 0.3.2 | crates.io |
| chacha20 | 0.10.2 | crates.io |
| chrono | 0.4.45 | crates.io |
| clang-sys | 1.9.1 | crates.io |
| clipboard-win | 5.4.1 | crates.io |
| cobs | 0.3.0 | crates.io |
| codespan-reporting | 0.13.1 | crates.io |
| color | 0.3.3 | crates.io |
| color_quant | 1.1.0 | crates.io |
| combine | 4.6.8 | crates.io |
| compact_str | 0.9.1 | crates.io |
| concurrent-queue | 2.5.0 | crates.io |
| const-oid | 0.10.3 | crates.io |
| constant_time_eq | 0.4.2 | crates.io |
| constant_time_eq | 0.6.2 | crates.io |
| cookie-factory | 0.3.3 | crates.io |
| core-foundation | 0.10.1 | crates.io |
| core-foundation | 0.9.4 | crates.io |
| core-foundation-sys | 0.8.7 | crates.io |
| core-graphics | 0.23.2 | crates.io |
| core-graphics-types | 0.1.3 | crates.io |
| core_detect | 1.0.0 | crates.io |
| core_maths | 0.1.1 | crates.io |
| coreaudio-rs | 0.14.2 | crates.io |
| cow-utils | 0.1.3 | crates.io |
| cpal | 0.18.2 | git https://github.com/storytold/cpal@46a1628163de |
| cpu-time | 1.0.0 | crates.io |
| cpufeatures | 0.2.17 | crates.io |
| cpufeatures | 0.3.1 | crates.io |
| craft-aaf | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-aep | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ai-agents | 0.1.0 | git https://github.com/storytold/craft-ai-integrations@d94a3593adcf |
| craft-appkit | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-atomic | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-audio | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-automation | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-behavior | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-cfb | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-cloud-ui | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-cms | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-codepage | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-color | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-color-transform | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-control | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-control-protocol | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-dds | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-doc | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-docpath | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-dpx | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ecproj-format | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-eps | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-exr | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-flags | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-font-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-fonts-build | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-frame | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-geom | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-gif | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-hdr | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-host | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-i18n | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-image-codecs | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-jpeg | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-jsonrpc | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-keymap | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-lottie | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-media | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-media-source | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-mesh | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-metadata | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-mime | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-nightly | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-pathops | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-pcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-pdf | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-platform | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-preview-policy | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-prproj | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ps | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-psd | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-quit | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-raw | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-settings | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-sniff | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-svg | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-texture | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-tga | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-theme | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-tiff | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-time | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-timeline | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-tracked | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui-canvas | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui-contract | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui-macros | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui-panels | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui-patterns | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui-shell | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-ui-widgets | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-update | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-vectorcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-video | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-webp | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-win32 | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-window | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-xml | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-y4m | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| craft-zip | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| crc32fast | 1.5.2 | crates.io |
| crossbeam-channel | 0.5.17 | crates.io |
| crossbeam-deque | 0.8.8 | crates.io |
| crossbeam-epoch | 0.9.21 | crates.io |
| crossbeam-utils | 0.8.23 | crates.io |
| crunchy | 0.2.4 | crates.io |
| crypto-common | 0.1.7 | crates.io |
| crypto-common | 0.2.2 | crates.io |
| cursor-icon | 1.2.0 | crates.io |
| curve25519-dalek | 5.1.0 | crates.io |
| curve25519-dalek-derive | 0.1.1 | crates.io |
| daachorse | 3.0.3 | crates.io |
| darling | 0.20.11 | crates.io |
| darling_core | 0.20.11 | crates.io |
| darling_macro | 0.20.11 | crates.io |
| dary_heap | 0.3.9 | crates.io |
| dashmap | 6.2.1 | crates.io |
| dasp_sample | 0.11.0 | crates.io |
| data-url | 0.3.2 | crates.io |
| der | 0.8.3 | crates.io |
| deranged | 0.5.8 | crates.io |
| derive_builder | 0.20.2 | crates.io |
| derive_builder_core | 0.20.2 | crates.io |
| derive_builder_macro | 0.20.2 | crates.io |
| digest | 0.10.7 | crates.io |
| digest | 0.11.3 | crates.io |
| dirs | 7.0.0 | crates.io |
| dirs-sys | 0.5.0 | crates.io |
| dispatch | 0.2.0 | crates.io |
| dispatch2 | 0.3.1 | crates.io |
| displaydoc | 0.2.7 | crates.io |
| dlib | 0.5.3 | crates.io |
| document-features | 0.2.12 | crates.io |
| downcast-rs | 1.2.1 | crates.io |
| dpi | 0.1.2 | crates.io |
| drm | 0.14.1 | crates.io |
| drm | 0.15.0 | crates.io |
| drm-ffi | 0.9.1 | crates.io |
| drm-fourcc | 2.2.0 | crates.io |
| drm-sys | 0.8.1 | crates.io |
| dunce | 1.0.5 | crates.io |
| dyn-stack | 0.13.2 | crates.io |
| dyn-stack-macros | 0.1.3 | crates.io |
| dynify | 0.1.2 | crates.io |
| dynify-macros | 0.1.2 | crates.io |
| ecolor | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| ed25519 | 3.0.0 | crates.io |
| ed25519-dalek | 3.0.0 | crates.io |
| eframe | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| egui | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| egui-wgpu | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| egui-winit | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| egui_extras | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| egui_glow | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| egui_kittest | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| either | 1.18.0 | crates.io |
| emath | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| embedded-io | 0.4.0 | crates.io |
| embedded-io | 0.6.1 | crates.io |
| encoding_rs | 0.8.42 | crates.io |
| endi | 1.1.1 | crates.io |
| enum-as-inner | 0.6.1 | crates.io |
| enum-map | 3.1.0 | crates.io |
| enum-map-derive | 1.0.1 | crates.io |
| enum-primitive-derive | 0.3.0 | crates.io |
| enumflags2 | 0.7.12 | crates.io |
| enumflags2_derive | 0.7.12 | crates.io |
| epaint | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| epaint_default_fonts | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 |
| equator | 0.4.2 | crates.io |
| equator-macro | 0.4.2 | crates.io |
| equivalent | 1.0.2 | crates.io |
| errno | 0.3.14 | crates.io |
| error-code | 3.4.0 | crates.io |
| esaxx-rs | 0.1.10 | crates.io |
| euclid | 0.22.14 | crates.io |
| event-listener | 5.4.2 | crates.io |
| event-listener-strategy | 0.5.4 | crates.io |
| exr | 1.74.2 | crates.io |
| extended | 0.1.0 | crates.io |
| fancy-regex | 0.17.0 | crates.io |
| fast-float2 | 0.2.4 | crates.io |
| fastrand | 2.5.0 | crates.io |
| fax | 0.2.7 | crates.io |
| fdeflate | 0.3.7 | crates.io |
| fearless_simd | 0.4.1 | crates.io |
| fiat-crypto | 0.3.0 | crates.io |
| filetime | 0.2.29 | crates.io |
| filmcraft-bitstream | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-cfb | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-codecs | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-color | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-dng | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-frame | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-geom | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-interchange | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-isobmff | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-matroska | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-media | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-project | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| filmcraft-time | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 |
| find-msvc-tools | 0.1.14 | crates.io |
| fixed_decimal | 0.7.3 | crates.io |
| fixedbitset | 0.5.7 | crates.io |
| flate2 | 1.1.10 | crates.io |
| float-cmp | 0.9.0 | crates.io |
| float8 | 0.7.0 | crates.io |
| fmv-macos-events | 0.1.0 | crates.io |
| fnv | 1.0.7 | crates.io |
| foldhash | 0.1.5 | crates.io |
| foldhash | 0.2.0 | crates.io |
| font-types | 0.12.5 | crates.io |
| foreign-types | 0.5.0 | crates.io |
| foreign-types-macros | 0.2.4 | crates.io |
| foreign-types-shared | 0.3.1 | crates.io |
| form_urlencoded | 1.2.2 | crates.io |
| fs-set-times | 0.20.3 | crates.io |
| futures | 0.3.34 | crates.io |
| futures-channel | 0.3.34 | crates.io |
| futures-concurrency | 7.7.1 | crates.io |
| futures-core | 0.3.34 | crates.io |
| futures-executor | 0.3.34 | crates.io |
| futures-io | 0.3.34 | crates.io |
| futures-lite | 2.6.1 | crates.io |
| futures-macro | 0.3.34 | crates.io |
| futures-sink | 0.3.34 | crates.io |
| futures-task | 0.3.34 | crates.io |
| futures-util | 0.3.34 | crates.io |
| gbm | 0.18.0 | crates.io |
| gbm-sys | 0.4.0 | crates.io |
| gemm | 0.19.0 | crates.io |
| gemm-c32 | 0.19.0 | crates.io |
| gemm-c64 | 0.19.0 | crates.io |
| gemm-common | 0.19.0 | crates.io |
| gemm-f16 | 0.19.0 | crates.io |
| gemm-f32 | 0.19.0 | crates.io |
| gemm-f64 | 0.19.0 | crates.io |
| generic-array | 0.14.7 | crates.io |
| gethostname | 1.1.0 | crates.io |
| getrandom | 0.2.17 | crates.io |
| getrandom | 0.3.4 | crates.io |
| getrandom | 0.4.3 | crates.io |
| gif | 0.14.2 | crates.io |
| gl | 0.14.0 | crates.io |
| gl_generator | 0.14.0 | crates.io |
| glifo | 0.3.0 | crates.io |
| glob | 0.3.4 | crates.io |
| glow | 0.17.0 | crates.io |
| glutin | 0.32.3 | crates.io |
| glutin-winit | 0.5.0 | crates.io |
| glutin_egl_sys | 0.7.1 | crates.io |
| glutin_glx_sys | 0.6.1 | crates.io |
| glutin_wgl_sys | 0.6.1 | crates.io |
| gpu-allocator | 0.28.0 | crates.io |
| guillotiere | 0.7.0 | crates.io |
| half | 2.7.1 | crates.io |
| harfrust | 0.12.0 | crates.io |
| harfrust | 0.13.3 | crates.io |
| hashbrown | 0.14.5 | crates.io |
| hashbrown | 0.15.5 | crates.io |
| hashbrown | 0.16.1 | crates.io |
| hashbrown | 0.17.1 | crates.io |
| hayro-ccitt | 0.3.0 | crates.io |
| hayro-jbig2 | 0.3.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| hayro-jpeg2000 | 0.3.5 | crates.io |
| hayro-syntax | 0.7.2 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| heck | 0.5.0 | crates.io |
| hermit-abi | 0.5.3 | crates.io |
| hex | 0.4.3 | crates.io |
| hmac | 0.12.1 | crates.io |
| http | 1.5.0 | crates.io |
| httparse | 1.10.1 | crates.io |
| hybrid-array | 0.4.15 | crates.io |
| iana-time-zone | 0.1.65 | crates.io |
| iana-time-zone-haiku | 0.1.2 | crates.io |
| icu_calendar | 2.3.0 | crates.io |
| icu_collator | 2.3.1 | crates.io |
| icu_collections | 2.3.0 | crates.io |
| icu_datetime | 2.3.0 | crates.io |
| icu_decimal | 2.3.0 | crates.io |
| icu_locale_core | 2.3.0 | crates.io |
| icu_locale_fallback | 2.3.0 | crates.io |
| icu_locale_fallback_data | 2.3.0 | crates.io |
| icu_normalizer | 2.3.0 | crates.io |
| icu_normalizer_data | 2.3.0 | crates.io |
| icu_pattern | 0.5.0 | crates.io |
| icu_plurals | 2.3.0 | crates.io |
| icu_properties | 2.3.0 | crates.io |
| icu_properties_data | 2.3.0 | crates.io |
| icu_provider | 2.3.1 | crates.io |
| icu_provider_adapters | 2.3.0 | crates.io |
| icu_provider_blob | 2.3.0 | crates.io |
| icu_time | 2.3.0 | crates.io |
| ident_case | 1.0.1 | crates.io |
| idna | 1.1.0 | crates.io |
| idna_adapter | 1.2.2 | crates.io |
| image | 0.25.10 | crates.io |
| image-webp | 0.2.4 | crates.io |
| imagesize | 0.15.0 | crates.io |
| indexmap | 2.14.2 | crates.io |
| inotify | 0.11.5 | crates.io |
| inotify-sys | 0.1.8 | crates.io |
| interpolate_name | 0.2.4 | crates.io |
| intrusive-collections | 0.10.3 | crates.io |
| inventory | 0.3.25 | crates.io |
| io-extras | 0.19.0 | crates.io |
| io-lifetimes | 2.0.4 | crates.io |
| io-lifetimes | 3.0.1 | crates.io |
| ipnet | 2.12.2 | crates.io |
| itertools | 0.13.0 | crates.io |
| itertools | 0.14.0 | crates.io |
| itertools | 0.15.0 | crates.io |
| itoa | 1.0.18 | crates.io |
| jni | 0.22.4 | crates.io |
| jni-macros | 0.22.4 | crates.io |
| jni-sys | 0.3.1 | crates.io |
| jni-sys | 0.4.1 | crates.io |
| jni-sys-macros | 0.4.1 | crates.io |
| jobserver | 0.1.35 | crates.io |
| jpeg-encoder | 0.7.1 | crates.io |
| js-sys | 0.3.106 | crates.io |
| keyboard-types | 0.8.3 | crates.io |
| khronos-egl | 6.0.0 | crates.io |
| khronos_api | 3.1.0 | crates.io |
| kittest | 0.5.0 | crates.io |
| kqueue | 1.2.1 | crates.io |
| kqueue-sys | 1.1.2 | crates.io |
| kurbo | 0.13.1 | crates.io |
| lazy_static | 1.5.1 | crates.io |
| leb128fmt | 0.1.0 | crates.io |
| lebe | 0.5.3 | crates.io |
| libc | 0.2.189 | crates.io |
| libfuzzer-sys | 0.4.13 | crates.io |
| libloading | 0.8.9 | crates.io |
| libm | 0.2.16 | crates.io |
| libredox | 0.1.25 | crates.io |
| libspa | 0.10.1 | crates.io |
| libspa-sys | 0.10.1 | crates.io |
| libwayshot-xcap | 0.3.3 | crates.io |
| linebender_resource_handle | 0.1.1 | crates.io |
| linesweeper | 0.5.0 | git https://github.com/storytold/craft-libs@a754ce614e68 |
| linux-raw-sys | 0.12.1 | crates.io |
| linux-raw-sys | 0.4.15 | crates.io |
| linux-raw-sys | 0.9.4 | crates.io |
| litemap | 0.8.3 | crates.io |
| litrs | 1.0.0 | crates.io |
| lock_api | 0.4.14 | crates.io |
| log | 0.4.34 | crates.io |
| lz4_flex | 0.14.0 | crates.io |
| mach2 | 0.6.0 | crates.io |
| macro_rules_attribute | 0.2.3 | crates.io |
| macro_rules_attribute-proc_macro | 0.2.3 | crates.io |
| matrixmultiply | 0.3.11 | crates.io |
| maybe-owned | 0.3.4 | crates.io |
| maybe-rayon | 0.1.1 | crates.io |
| md-5 | 0.10.6 | crates.io |
| memchr | 2.8.3 | crates.io |
| memmap2 | 0.9.11 | crates.io |
| memoffset | 0.9.1 | crates.io |
| memory-stats | 1.2.0 | crates.io |
| minicov | 0.3.8 | crates.io |
| minimal-lexical | 0.2.1 | crates.io |
| miniz_oxide | 0.8.9 | crates.io |
| miniz_oxide | 0.9.1 | crates.io |
| mio | 1.2.4 | crates.io |
| monostate | 0.1.18 | crates.io |
| monostate-impl | 0.1.18 | crates.io |
| moxcms | 0.8.1 | crates.io |
| muda | 0.21.2 | crates.io |
| multiversion_no_op | 1.0.0 | crates.io |
| naga | 30.0.1 | crates.io |
| naga-types | 30.0.1 | crates.io |
| ndarray | 0.17.2 | crates.io |
| ndk | 0.9.0 | crates.io |
| ndk-context | 0.1.1 | crates.io |
| ndk-sys | 0.6.0+11769913 | crates.io |
| new_debug_unreachable | 1.0.6 | crates.io |
| nix | 0.31.3 | crates.io |
| no_std_io2 | 0.9.4 | crates.io |
| nohash-hasher | 0.2.0 | crates.io |
| nom | 7.1.3 | crates.io |
| nom | 8.0.0 | crates.io |
| noop_proc_macro | 0.3.0 | crates.io |
| notify | 9.0.0 | crates.io |
| notify-types | 2.3.1 | crates.io |
| ntapi | 0.4.3 | crates.io |
| nu-ansi-term | 0.50.3 | crates.io |
| num-bigint | 0.4.8 | crates.io |
| num-bigint | 0.5.1 | crates.io |
| num-complex | 0.4.6 | crates.io |
| num-conv | 0.2.2 | crates.io |
| num-derive | 0.4.2 | crates.io |
| num-integer | 0.1.47 | crates.io |
| num-rational | 0.4.2 | crates.io |
| num-traits | 0.2.19 | crates.io |
| num_cpus | 1.17.0 | crates.io |
| num_enum | 0.7.6 | crates.io |
| num_enum_derive | 0.7.6 | crates.io |
| num_threads | 0.1.7 | crates.io |
| objc-sys | 0.3.5 | crates.io |
| objc2 | 0.5.2 | crates.io |
| objc2 | 0.6.5 | crates.io |
| objc2-app-kit | 0.2.2 | crates.io |
| objc2-app-kit | 0.3.2 | crates.io |
| objc2-audio-toolbox | 0.3.2 | crates.io |
| objc2-av-foundation | 0.3.2 | crates.io |
| objc2-avf-audio | 0.3.2 | crates.io |
| objc2-cloud-kit | 0.2.2 | crates.io |
| objc2-cloud-kit | 0.3.2 | crates.io |
| objc2-contacts | 0.2.2 | crates.io |
| objc2-core-audio | 0.3.2 | crates.io |
| objc2-core-audio-types | 0.3.2 | crates.io |
| objc2-core-data | 0.2.2 | crates.io |
| objc2-core-data | 0.3.2 | crates.io |
| objc2-core-foundation | 0.3.2 | crates.io |
| objc2-core-graphics | 0.3.2 | crates.io |
| objc2-core-image | 0.2.2 | crates.io |
| objc2-core-image | 0.3.2 | crates.io |
| objc2-core-location | 0.2.2 | crates.io |
| objc2-core-media | 0.3.2 | crates.io |
| objc2-core-services | 0.3.2 | crates.io |
| objc2-core-text | 0.3.2 | crates.io |
| objc2-core-video | 0.3.2 | crates.io |
| objc2-encode | 4.1.0 | crates.io |
| objc2-foundation | 0.2.2 | crates.io |
| objc2-foundation | 0.3.2 | crates.io |
| objc2-image-io | 0.3.2 | crates.io |
| objc2-io-kit | 0.3.2 | crates.io |
| objc2-io-surface | 0.3.2 | crates.io |
| objc2-link-presentation | 0.2.2 | crates.io |
| objc2-media-toolbox | 0.3.2 | crates.io |
| objc2-metal | 0.2.2 | crates.io |
| objc2-metal | 0.3.2 | crates.io |
| objc2-quartz-core | 0.2.2 | crates.io |
| objc2-quartz-core | 0.3.2 | crates.io |
| objc2-symbols | 0.2.2 | crates.io |
| objc2-ui-kit | 0.2.2 | crates.io |
| objc2-ui-kit | 0.3.2 | crates.io |
| objc2-uniform-type-identifiers | 0.2.2 | crates.io |
| objc2-uniform-type-identifiers | 0.3.2 | crates.io |
| objc2-user-notifications | 0.2.2 | crates.io |
| once_cell | 1.21.4 | crates.io |
| oneshot | 0.2.1 | crates.io |
| oorandom | 11.1.5 | crates.io |
| openssl-probe | 0.2.1 | crates.io |
| option-ext | 0.2.0 | crates.io |
| orbclient | 0.3.55 | crates.io |
| ordered-float | 5.5.0 | crates.io |
| ordered-stream | 0.2.0 | crates.io |
| os_pipe | 1.2.3 | crates.io |
| parking | 2.2.1 | crates.io |
| parking_lot | 0.12.5 | crates.io |
| parking_lot_core | 0.9.12 | crates.io |
| paste | 1.0.15 | crates.io |
| pastey | 0.1.1 | crates.io |
| pastey | 0.2.3 | crates.io |
| pdf-writer | 0.15.0 | crates.io |
| pem-rfc7468 | 1.0.0 | crates.io |
| peniko | 0.6.1 | crates.io |
| percent-encoding | 2.3.2 | crates.io |
| petgraph | 0.8.3 | crates.io |
| phf | 0.14.0 | crates.io |
| phf_generator | 0.14.0 | crates.io |
| phf_macros | 0.14.0 | crates.io |
| phf_shared | 0.14.0 | crates.io |
| pico-args | 0.5.0 | crates.io |
| pin-project | 1.1.13 | crates.io |
| pin-project-internal | 1.1.13 | crates.io |
| pin-project-lite | 0.2.17 | crates.io |
| piper | 0.2.5 | crates.io |
| pipewire | 0.10.1 | crates.io |
| pipewire-sys | 0.10.1 | crates.io |
| pkcs8 | 0.11.0 | crates.io |
| pkg-config | 0.3.34 | crates.io |
| plain | 0.2.3 | crates.io |
| plist | 1.10.3 | crates.io |
| png | 0.17.16 | crates.io |
| png | 0.18.1 | crates.io |
| polling | 3.11.0 | crates.io |
| pollster | 0.4.0 | crates.io |
| pollster | 1.0.1 | crates.io |
| polycool | 0.4.0 | crates.io |
| portable-atomic | 1.15.0 | crates.io |
| portable-atomic-util | 0.2.8 | crates.io |
| postcard | 1.1.3 | crates.io |
| potential_utf | 0.1.6 | crates.io |
| powerfmt | 0.2.0 | crates.io |
| ppv-lite86 | 0.2.21 | crates.io |
| presser | 0.3.1 | crates.io |
| proc-macro-crate | 3.5.0 | crates.io |
| proc-macro2 | 1.0.107 | crates.io |
| profiling | 1.0.18 | crates.io |
| profiling-procmacros | 1.0.18 | crates.io |
| proptest | 1.12.0 | crates.io |
| pulp | 0.22.3 | crates.io |
| pulp-wasm-simd-flag | 0.1.1 | crates.io |
| pulseaudio | 0.3.2 | crates.io |
| pxfm | 0.1.30 | crates.io |
| qoi | 0.4.1 | crates.io |
| quick-error | 2.0.1 | crates.io |
| quick-xml | 0.41.0 | crates.io |
| quick-xml | 0.42.0 | crates.io |
| quote | 1.0.47 | crates.io |
| r-efi | 5.3.0 | crates.io |
| r-efi | 6.0.0 | crates.io |
| rand | 0.10.3 | crates.io |
| rand | 0.9.5 | crates.io |
| rand_chacha | 0.9.0 | crates.io |
| rand_core | 0.10.1 | crates.io |
| rand_core | 0.9.5 | crates.io |
| rand_distr | 0.5.1 | crates.io |
| rand_xorshift | 0.5.0 | crates.io |
| range-alloc | 0.1.5 | crates.io |
| rav1e | 0.8.1 | crates.io |
| raw-cpuid | 11.6.0 | crates.io |
| raw-window-handle | 0.6.2 | crates.io |
| raw-window-metal | 1.1.0 | crates.io |
| rawpointer | 0.2.1 | crates.io |
| rayon | 1.12.0 | crates.io |
| rayon-cond | 0.4.0 | crates.io |
| rayon-core | 1.13.0 | crates.io |
| read-fonts | 0.41.0 | crates.io |
| read-fonts | 0.43.3 | crates.io |
| read-fonts | 0.44.0 | crates.io |
| reborrow | 0.5.5 | crates.io |
| redox_syscall | 0.4.1 | crates.io |
| redox_syscall | 0.5.18 | crates.io |
| redox_syscall | 0.9.4 | crates.io |
| redox_users | 0.5.3 | crates.io |
| regex | 1.13.1 | crates.io |
| regex-automata | 0.4.18 | crates.io |
| regex-lite | 0.1.9 | crates.io |
| regex-syntax | 0.8.11 | crates.io |
| regress | 0.12.0 | crates.io |
| renderdoc-sys | 1.1.0 | crates.io |
| resvg | 0.48.1 | crates.io |
| rfd | 0.17.2 | crates.io |
| rfd | 0.18.0 | crates.io |
| rgb | 0.8.53 | crates.io |
| ring | 0.17.14 | crates.io |
| roxmltree | 0.21.2 | crates.io |
| rustc-hash | 1.1.0 | crates.io |
| rustc-hash | 2.1.3 | crates.io |
| rustc_version | 0.4.1 | crates.io |
| rustix | 0.38.44 | crates.io |
| rustix | 1.1.6 | crates.io |
| rustix-linux-procfs | 0.1.1 | crates.io |
| rustls | 0.23.46 | crates.io |
| rustls-native-certs | 0.8.5 | crates.io |
| rustls-pki-types | 1.15.1 | crates.io |
| rustls-platform-verifier | 0.7.1 | crates.io |
| rustls-platform-verifier-android | 0.2.0 | crates.io |
| rustls-webpki | 0.103.16 | crates.io |
| rustversion | 1.0.23 | crates.io |
| ruzstd | 0.9.1 | crates.io |
| ryu | 1.0.23 | crates.io |
| ryu-js | 1.0.3 | crates.io |
| safetensors | 0.8.0 | crates.io |
| same-file | 1.0.6 | crates.io |
| schannel | 0.1.30 | crates.io |
| scoped-tls | 1.0.1 | crates.io |
| scopeguard | 1.2.0 | crates.io |
| sctk-adwaita | 0.10.1 | crates.io |
| security-framework | 3.7.0 | crates.io |
| security-framework-sys | 2.17.0 | crates.io |
| self_cell | 1.3.0 | crates.io |
| semver | 1.0.28 | crates.io |
| send_wrapper | 0.6.0 | crates.io |
| seq-macro | 0.3.6 | crates.io |
| serde | 1.0.229 | crates.io |
| serde_core | 1.0.229 | crates.io |
| serde_derive | 1.0.229 | crates.io |
| serde_json | 1.0.154 | crates.io |
| serde_repr | 0.1.21 | crates.io |
| serde_spanned | 1.1.2 | crates.io |
| sha2 | 0.10.9 | crates.io |
| sha2 | 0.11.3 | crates.io |
| shlex | 1.3.0 | crates.io |
| shlex | 2.0.1 | crates.io |
| signal-hook-registry | 1.4.8 | crates.io |
| signature | 3.0.0 | crates.io |
| simd-adler32 | 0.3.10 | crates.io |
| simd_cesu8 | 1.2.0 | crates.io |
| simd_helpers | 0.1.0 | crates.io |
| simdutf8 | 0.1.5 | crates.io |
| simplecss | 0.2.2 | crates.io |
| siphasher | 1.0.4 | crates.io |
| skrifa | 0.44.0 | crates.io |
| skrifa | 0.47.0 | crates.io |
| slab | 0.4.12 | crates.io |
| slotmap | 1.1.1 | crates.io |
| small_btree | 0.1.0 | crates.io |
| smallvec | 1.16.2 | crates.io |
| smithay-client-toolkit | 0.19.2 | crates.io |
| smithay-client-toolkit | 0.20.0 | crates.io |
| smithay-clipboard | 0.7.3 | crates.io |
| smol_str | 0.2.2 | crates.io |
| socket2 | 0.6.5 | crates.io |
| spin | 0.9.9 | crates.io |
| spirv | 0.4.0+sdk-1.4.341.0 | crates.io |
| spki | 0.8.1 | crates.io |
| spm_precompiled | 0.1.4 | crates.io |
| stable_deref_trait | 1.2.1 | crates.io |
| static_assertions | 1.1.0 | crates.io |
| strict-num | 0.1.1 | crates.io |
| string-interner | 0.19.0 | crates.io |
| stringprep | 0.1.5 | crates.io |
| strsim | 0.11.1 | crates.io |
| strum | 0.28.0 | crates.io |
| strum_macros | 0.28.0 | crates.io |
| subtle | 2.6.1 | crates.io |
| svgtypes | 0.16.2 | crates.io |
| symphonia | 0.5.5 | crates.io |
| symphonia | 0.6.1 | crates.io |
| symphonia-bundle-flac | 0.5.5 | crates.io |
| symphonia-bundle-flac | 0.6.1 | crates.io |
| symphonia-bundle-mp3 | 0.5.5 | crates.io |
| symphonia-bundle-mp3 | 0.6.1 | crates.io |
| symphonia-codec-aac | 0.5.5 | crates.io |
| symphonia-codec-aac | 0.6.1 | crates.io |
| symphonia-codec-adpcm | 0.6.1 | crates.io |
| symphonia-codec-alac | 0.5.5 | crates.io |
| symphonia-codec-alac | 0.6.1 | crates.io |
| symphonia-codec-pcm | 0.5.5 | crates.io |
| symphonia-codec-pcm | 0.6.1 | crates.io |
| symphonia-codec-vorbis | 0.5.5 | crates.io |
| symphonia-codec-vorbis | 0.6.1 | crates.io |
| symphonia-common | 0.6.1 | crates.io |
| symphonia-core | 0.5.5 | crates.io |
| symphonia-core | 0.6.1 | crates.io |
| symphonia-format-caf | 0.6.1 | crates.io |
| symphonia-format-isomp4 | 0.5.5 | crates.io |
| symphonia-format-isomp4 | 0.6.1 | crates.io |
| symphonia-format-mkv | 0.6.1 | crates.io |
| symphonia-format-ogg | 0.5.5 | crates.io |
| symphonia-format-ogg | 0.6.1 | crates.io |
| symphonia-format-riff | 0.5.5 | crates.io |
| symphonia-format-riff | 0.6.1 | crates.io |
| symphonia-metadata | 0.5.5 | crates.io |
| symphonia-metadata | 0.6.1 | crates.io |
| symphonia-utils-xiph | 0.5.5 | crates.io |
| syn | 2.0.119 | crates.io |
| syn | 3.0.6 | crates.io |
| synstructure | 0.14.0 | crates.io |
| sys-locale | 0.3.2 | crates.io |
| sysctl | 0.6.0 | crates.io |
| sysinfo | 0.37.2 | crates.io |
| sysinfo | 0.39.6 | crates.io |
| system-deps | 7.0.8 | crates.io |
| tag_ptr | 0.1.0 | crates.io |
| tap | 1.0.1 | crates.io |
| tar | 0.4.46 | crates.io |
| target-lexicon | 0.13.5 | crates.io |
| tempfile | 3.27.0 | crates.io |
| termcolor | 1.4.1 | crates.io |
| thin-vec | 0.2.20 | crates.io |
| thiserror | 1.0.69 | crates.io |
| thiserror | 2.0.21 | crates.io |
| thiserror-impl | 1.0.69 | crates.io |
| thiserror-impl | 2.0.21 | crates.io |
| tiff | 0.11.3 | crates.io |
| time | 0.3.55 | crates.io |
| time-core | 0.1.9 | crates.io |
| time-macros | 0.2.32 | crates.io |
| tiny-skia | 0.11.4 | crates.io |
| tiny-skia | 0.12.0 | crates.io |
| tiny-skia-path | 0.11.4 | crates.io |
| tiny-skia-path | 0.12.0 | crates.io |
| tinystr | 0.8.4 | crates.io |
| tinyvec | 1.13.3 | crates.io |
| tokenizers | 0.23.2 | crates.io |
| tokio | 1.53.1 | crates.io |
| toml | 1.1.8+spec-1.1.0 | crates.io |
| toml_datetime | 1.1.2+spec-1.1.0 | crates.io |
| toml_edit | 0.25.15+spec-1.1.0 | crates.io |
| toml_parser | 1.1.5+spec-1.1.0 | crates.io |
| toml_writer | 1.1.3+spec-1.1.0 | crates.io |
| tracing | 0.1.44 | crates.io |
| tracing-attributes | 0.1.31 | crates.io |
| tracing-core | 0.1.36 | crates.io |
| tree_magic_mini | 3.2.2 | crates.io |
| type-map | 0.5.1 | crates.io |
| typed-path | 0.13.0 | crates.io |
| typeid | 1.0.3 | crates.io |
| typenum | 1.20.1 | crates.io |
| uds_windows | 1.2.1 | crates.io |
| unarray | 0.1.4 | crates.io |
| unicode-bidi | 0.3.18 | crates.io |
| unicode-general-category | 1.1.0 | crates.io |
| unicode-ident | 1.0.26 | crates.io |
| unicode-linebreak | 0.1.5 | crates.io |
| unicode-normalization | 0.1.25 | crates.io |
| unicode-normalization-alignments | 0.1.12 | crates.io |
| unicode-properties | 0.1.4 | crates.io |
| unicode-segmentation | 1.13.3 | crates.io |
| unicode-width | 0.2.2 | crates.io |
| unicode_categories | 0.1.1 | crates.io |
| untrusted | 0.9.0 | crates.io |
| ureq | 3.5.0 | crates.io |
| ureq-proto | 0.6.5 | crates.io |
| url | 2.5.8 | crates.io |
| usvg | 0.48.1 | crates.io |
| utf16_iter | 1.0.5 | crates.io |
| utf8-zero | 0.8.1 | crates.io |
| utf8_iter | 1.0.4 | crates.io |
| uuid | 1.26.1 | crates.io |
| v_frame | 0.3.9 | crates.io |
| vello_common | 0.2.0 | crates.io |
| vello_cpu | 0.2.0 | crates.io |
| verifysign | 1.0.1 | crates.io |
| version-compare | 0.2.1 | crates.io |
| version_check | 0.9.5 | crates.io |
| walkdir | 2.5.0 | crates.io |
| wasi | 0.11.1+wasi-snapshot-preview1 | crates.io |
| wasip2 | 1.0.4+wasi-0.2.12 | crates.io |
| wasm-bindgen | 0.2.129 | crates.io |
| wasm-bindgen-futures | 0.4.79 | crates.io |
| wasm-bindgen-macro | 0.2.129 | crates.io |
| wasm-bindgen-macro-support | 0.2.129 | crates.io |
| wasm-bindgen-shared | 0.2.129 | crates.io |
| wasm-bindgen-test | 0.3.79 | crates.io |
| wasm-bindgen-test-macro | 0.3.79 | crates.io |
| wasm-bindgen-test-shared | 0.2.129 | crates.io |
| wasm-encoder | 0.261.0 | crates.io |
| wasmi | 2.0.0 | crates.io |
| wasmi_collections | 2.0.0 | crates.io |
| wasmi_core | 2.0.0 | crates.io |
| wasmi_ir | 2.0.0 | crates.io |
| wasmparser | 0.228.0 | crates.io |
| wasmparser | 0.261.0 | crates.io |
| wast | 261.0.0 | crates.io |
| wat | 1.261.0 | crates.io |
| wayland-backend | 0.3.17 | crates.io |
| wayland-client | 0.31.15 | crates.io |
| wayland-csd-frame | 0.3.0 | crates.io |
| wayland-cursor | 0.31.14 | crates.io |
| wayland-protocols | 0.32.13 | crates.io |
| wayland-protocols-experimental | 20250721.0.1 | crates.io |
| wayland-protocols-misc | 0.3.12 | crates.io |
| wayland-protocols-wlr | 0.3.12 | crates.io |
| wayland-scanner | 0.31.11 | crates.io |
| wayland-server | 0.31.14 | crates.io |
| wayland-sys | 0.31.11 | crates.io |
| web-sys | 0.3.106 | crates.io |
| web-time | 1.1.0 | crates.io |
| webbrowser | 1.2.4 | crates.io |
| webpki-root-certs | 1.0.11 | crates.io |
| weezl | 0.1.12 | crates.io |
| wgpu | 30.0.1 | crates.io |
| wgpu-core | 30.0.1 | crates.io |
| wgpu-core-deps-apple | 30.0.1 | crates.io |
| wgpu-core-deps-emscripten | 30.0.1 | crates.io |
| wgpu-core-deps-wasm | 30.0.1 | crates.io |
| wgpu-core-deps-windows-linux-android | 30.0.1 | crates.io |
| wgpu-hal | 30.0.1 | crates.io |
| wgpu-naga-bridge | 30.0.1 | crates.io |
| wgpu-types | 30.0.1 | crates.io |
| widestring | 1.2.1 | crates.io |
| winapi | 0.3.9 | crates.io |
| winapi-i686-pc-windows-gnu | 0.4.0 | crates.io |
| winapi-util | 0.1.11 | crates.io |
| winapi-x86_64-pc-windows-gnu | 0.4.0 | crates.io |
| windows | 0.61.3 | crates.io |
| windows | 0.62.2 | crates.io |
| windows-collections | 0.2.0 | crates.io |
| windows-collections | 0.3.2 | crates.io |
| windows-core | 0.61.2 | crates.io |
| windows-core | 0.62.2 | crates.io |
| windows-future | 0.2.1 | crates.io |
| windows-future | 0.3.2 | crates.io |
| windows-implement | 0.60.2 | crates.io |
| windows-interface | 0.59.3 | crates.io |
| windows-link | 0.1.3 | crates.io |
| windows-link | 0.2.1 | crates.io |
| windows-numerics | 0.2.0 | crates.io |
| windows-numerics | 0.3.1 | crates.io |
| windows-registry | 0.6.1 | crates.io |
| windows-result | 0.3.4 | crates.io |
| windows-result | 0.4.1 | crates.io |
| windows-strings | 0.4.2 | crates.io |
| windows-strings | 0.5.1 | crates.io |
| windows-sys | 0.52.0 | crates.io |
| windows-sys | 0.59.0 | crates.io |
| windows-sys | 0.61.2 | crates.io |
| windows-targets | 0.52.6 | crates.io |
| windows-threading | 0.1.0 | crates.io |
| windows-threading | 0.2.1 | crates.io |
| windows_aarch64_gnullvm | 0.52.6 | crates.io |
| windows_aarch64_msvc | 0.52.6 | crates.io |
| windows_i686_gnu | 0.52.6 | crates.io |
| windows_i686_gnullvm | 0.52.6 | crates.io |
| windows_i686_msvc | 0.52.6 | crates.io |
| windows_x86_64_gnu | 0.52.6 | crates.io |
| windows_x86_64_gnullvm | 0.52.6 | crates.io |
| windows_x86_64_msvc | 0.52.6 | crates.io |
| winit | 0.30.13 | git https://github.com/storytold/winit.git@60d49bec0ab2 |
| winnow | 1.0.4 | crates.io |
| winreg | 0.55.0 | crates.io |
| winresource | 0.1.34 | crates.io |
| winsafe | 0.0.29 | crates.io |
| winx | 0.36.5 | crates.io |
| wit-bindgen | 0.57.1 | crates.io |
| wl-clipboard-rs | 0.9.4 | crates.io |
| write16 | 1.0.0 | crates.io |
| writeable | 0.6.4 | crates.io |
| x11-dl | 2.21.0 | crates.io |
| x11rb | 0.13.2 | crates.io |
| x11rb-protocol | 0.13.2 | crates.io |
| xcap | 0.9.8 | crates.io |
| xcb | 1.7.1 | crates.io |
| xcursor | 0.3.11 | crates.io |
| xkbcommon-dl | 0.4.2 | crates.io |
| xkeysym | 0.2.1 | crates.io |
| xml-rs | 0.8.29 | crates.io |
| xxhash-rust | 0.8.21 | crates.io |
| y4m | 0.8.0 | crates.io |
| yoke | 0.8.3 | crates.io |
| yoke-derive | 0.8.4 | crates.io |
| zbus | 5.19.0 | crates.io |
| zbus-lockstep | 0.5.2 | crates.io |
| zbus-lockstep-macros | 0.5.2 | crates.io |
| zbus_macros | 5.19.0 | crates.io |
| zbus_names | 4.3.4 | crates.io |
| zbus_xml | 5.2.1 | crates.io |
| zcheapstr | 1.1.0 | crates.io |
| zerocopy | 0.8.59 | crates.io |
| zerocopy-derive | 0.8.59 | crates.io |
| zerofrom | 0.1.8 | crates.io |
| zerofrom-derive | 0.1.8 | crates.io |
| zeroize | 1.9.1 | crates.io |
| zeroize_derive | 1.5.0 | crates.io |
| zerotrie | 0.2.5 | crates.io |
| zerovec | 0.11.8 | crates.io |
| zerovec-derive | 0.11.6 | crates.io |
| zip | 9.9.0 | crates.io |
| zlib-rs | 0.6.8 | crates.io |
| zmij | 1.0.23 | crates.io |
| zune-core | 0.5.3 | crates.io |
| zune-inflate | 0.2.54 | crates.io |
| zune-jpeg | 0.5.15 | crates.io |
| zvariant | 5.15.0 | crates.io |
| zvariant_derive | 5.15.0 | crates.io |
| zvariant_utils | 4.2.0 | crates.io |

## SoundCraft — `craft/soundcraft/Cargo.lock` (825 paquets externes)

| Paquet | Version | Source |
|---|---|---|
| accesskit | 0.25.2 | crates.io |
| accesskit_atspi_common | 0.21.1 | crates.io |
| accesskit_consumer | 0.39.2 | crates.io |
| accesskit_ios | 0.2.2 | crates.io |
| accesskit_macos | 0.27.2 | crates.io |
| accesskit_unix | 0.24.1 | crates.io |
| accesskit_windows | 0.35.2 | crates.io |
| accesskit_winit | 0.34.2 | crates.io |
| adler2 | 2.0.1 | crates.io |
| ahash | 0.8.12 | crates.io |
| aho-corasick | 1.1.5 | crates.io |
| aligned | 0.4.3 | crates.io |
| aligned-vec | 0.6.4 | crates.io |
| alloc-no-stdlib | 3.0.0 | crates.io |
| alloc-stdlib | 0.3.0 | crates.io |
| allocator-api2 | 0.2.21 | crates.io |
| alsa | 0.11.0 | crates.io |
| alsa-sys | 0.4.0 | crates.io |
| android-activity | 0.6.1 | crates.io |
| android-build | 0.1.4 | crates.io |
| android-properties | 0.2.2 | crates.io |
| android_system_properties | 0.1.6 | crates.io |
| annotate-snippets | 0.11.5 | crates.io |
| anstream | 1.0.0 | crates.io |
| anstyle | 1.0.14 | crates.io |
| anstyle-parse | 1.0.0 | crates.io |
| anstyle-query | 1.1.5 | crates.io |
| anstyle-wincon | 3.0.11 | crates.io |
| anyhow | 1.0.104 | crates.io |
| arbitrary | 1.5.0 | crates.io |
| arboard | 3.7.0 | crates.io |
| arg_enum_proc_macro | 0.3.4 | crates.io |
| arrayref | 0.3.9 | crates.io |
| arrayvec | 0.7.8 | crates.io |
| as-raw-xcb-connection | 1.0.1 | crates.io |
| as-slice | 0.2.1 | crates.io |
| ash | 0.38.0+1.3.281 | crates.io |
| asio-sys | 0.4.0 | git https://github.com/storytold/cpal@46a1628163de |
| async-broadcast | 0.7.2 | crates.io |
| async-channel | 2.5.0 | crates.io |
| async-executor | 1.14.0 | crates.io |
| async-io | 2.6.0 | crates.io |
| async-lock | 3.4.2 | crates.io |
| async-process | 2.5.0 | crates.io |
| async-recursion | 1.2.0 | crates.io |
| async-signal | 0.2.14 | crates.io |
| async-task | 4.7.1 | crates.io |
| async-trait | 0.1.92 | crates.io |
| atomic-waker | 1.1.2 | crates.io |
| atspi | 0.29.0 | crates.io |
| atspi-common | 0.13.0 | crates.io |
| atspi-proxies | 0.13.0 | crates.io |
| autocfg | 1.5.1 | crates.io |
| av-scenechange | 0.14.1 | crates.io |
| av1-grain | 0.2.5 | crates.io |
| base64 | 0.22.1 | crates.io |
| base64 | 0.23.1 | crates.io |
| base64ct | 1.8.3 | crates.io |
| bindgen | 0.72.1 | crates.io |
| bit-set | 0.10.0 | crates.io |
| bit-set | 0.11.1 | crates.io |
| bit-vec | 0.10.1 | crates.io |
| bit-vec | 0.9.1 | crates.io |
| bitflags | 1.3.2 | crates.io |
| bitflags | 2.13.2 | crates.io |
| bitstream-io | 4.10.0 | crates.io |
| blake3 | 1.8.9 | crates.io |
| block-buffer | 0.10.4 | crates.io |
| block-buffer | 0.12.2 | crates.io |
| block2 | 0.5.1 | crates.io |
| block2 | 0.6.2 | crates.io |
| blocking | 1.7.0 | crates.io |
| borsh | 1.8.1 | crates.io |
| borsh-derive | 1.8.1 | crates.io |
| brotli | 9.1.3 | crates.io |
| brotli-decompressor | 6.4.1 | crates.io |
| built | 0.8.1 | crates.io |
| bumpalo | 3.20.3 | crates.io |
| bytemuck | 1.25.2 | crates.io |
| bytemuck_derive | 1.12.1 | crates.io |
| byteorder | 1.5.1 | crates.io |
| byteorder-lite | 0.1.0 | crates.io |
| bytes | 1.12.1 | crates.io |
| calendrical_calculations | 0.2.4 | crates.io |
| calloop | 0.13.0 | crates.io |
| calloop | 0.14.5 | crates.io |
| calloop-wayland-source | 0.3.0 | crates.io |
| calloop-wayland-source | 0.4.1 | crates.io |
| cc | 1.10.0 | crates.io |
| cesu8 | 1.1.0 | crates.io |
| cexpr | 0.6.0 | crates.io |
| cfb | 0.15.0 | crates.io |
| cfg-expr | 0.20.11 | crates.io |
| cfg-if | 1.0.5 | crates.io |
| cfg_aliases | 0.2.2 | crates.io |
| cgl | 0.3.2 | crates.io |
| chacha20 | 0.10.2 | crates.io |
| chrono | 0.4.45 | crates.io |
| clang-sys | 1.9.1 | crates.io |
| clap | 4.6.7 | crates.io |
| clap-sys | 0.5.0 | crates.io |
| clap_builder | 4.6.7 | crates.io |
| clap_complete | 4.6.11 | crates.io |
| clap_derive | 4.6.7 | crates.io |
| clap_lex | 1.1.1 | crates.io |
| clap_mangen | 0.3.3 | crates.io |
| clipboard-win | 5.4.3 | crates.io |
| cobs | 0.3.0 | crates.io |
| codespan-reporting | 0.13.1 | crates.io |
| color | 0.3.3 | crates.io |
| colorchoice | 1.0.5 | crates.io |
| colored | 2.2.0 | crates.io |
| com-scrape-types | 0.1.1 | crates.io |
| combine | 4.6.9 | crates.io |
| concurrent-queue | 2.5.0 | crates.io |
| const-oid | 0.10.3 | crates.io |
| constant_time_eq | 0.6.2 | crates.io |
| cookie-factory | 0.3.3 | crates.io |
| core-foundation | 0.10.1 | crates.io |
| core-foundation | 0.9.4 | crates.io |
| core-foundation-sys | 0.8.7 | crates.io |
| core-graphics | 0.23.2 | crates.io |
| core-graphics-types | 0.1.3 | crates.io |
| core_detect | 1.0.0 | crates.io |
| core_maths | 0.1.1 | crates.io |
| coreaudio-rs | 0.14.2 | crates.io |
| coremidi | 0.9.2 | crates.io |
| coremidi-sys | 3.2.1 | crates.io |
| cpal | 0.18.2 | git https://github.com/storytold/cpal@46a1628163de |
| cpufeatures | 0.2.17 | crates.io |
| cpufeatures | 0.3.1 | crates.io |
| craft-aaf | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ai-agents | 0.1.0 | git https://github.com/storytold/craft-ai-integrations@d94a3593adcf |
| craft-appkit | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-atomic | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-audio | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-automation | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-behavior | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-cfb | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-cloud-ui | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-codepage | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-control | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-control-protocol | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-docpath | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-flags | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-font-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-fonts-build | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-geom | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-host | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-i18n | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-jpeg | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-jsonrpc | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-keymap | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-mcp-server | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-media | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-media-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-midi | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-mime | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-nightly | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-pathops | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-pdf | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-platform | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-quit | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-score | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-scraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-settings | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-svg | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-texture | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-theme | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-time | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-timeline | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-tracked | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui-canvas | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui-contract | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui-macros | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui-panels | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui-patterns | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui-shell | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-ui-widgets | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-update | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-video | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-web-api | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-win32 | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-window | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-xml | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| craft-zip | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 |
| crc32fast | 1.5.3 | crates.io |
| crossbeam-channel | 0.5.17 | crates.io |
| crossbeam-deque | 0.8.8 | crates.io |
| crossbeam-epoch | 0.9.21 | crates.io |
| crossbeam-utils | 0.8.23 | crates.io |
| crunchy | 0.2.4 | crates.io |
| crypto-common | 0.1.7 | crates.io |
| crypto-common | 0.2.2 | crates.io |
| cursor-icon | 1.2.0 | crates.io |
| curve25519-dalek | 5.1.0 | crates.io |
| curve25519-dalek-derive | 0.1.1 | crates.io |
| dasp_sample | 0.11.0 | crates.io |
| data-url | 0.3.2 | crates.io |
| der | 0.8.3 | crates.io |
| deranged | 0.5.9 | crates.io |
| dify | 0.8.0 | crates.io |
| digest | 0.10.7 | crates.io |
| digest | 0.11.3 | crates.io |
| dirs | 7.0.0 | crates.io |
| dirs-sys | 0.5.0 | crates.io |
| dispatch | 0.2.0 | crates.io |
| dispatch2 | 0.3.1 | crates.io |
| displaydoc | 0.2.7 | crates.io |
| dlib | 0.5.3 | crates.io |
| dlopen2 | 0.9.0 | crates.io |
| document-features | 0.2.12 | crates.io |
| downcast-rs | 1.2.1 | crates.io |
| dpi | 0.1.2 | crates.io |
| drm | 0.14.1 | crates.io |
| drm | 0.15.0 | crates.io |
| drm-ffi | 0.9.1 | crates.io |
| drm-fourcc | 2.2.0 | crates.io |
| drm-sys | 0.8.1 | crates.io |
| dunce | 1.0.5 | crates.io |
| ecolor | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| ed25519 | 3.0.0 | crates.io |
| ed25519-dalek | 3.0.0 | crates.io |
| eframe | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| egui | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| egui-wgpu | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| egui-winit | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| egui_extras | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| egui_glow | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| egui_kittest | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| either | 1.19.0 | crates.io |
| emath | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| embedded-io | 0.4.0 | crates.io |
| embedded-io | 0.6.1 | crates.io |
| encoding_rs | 0.8.44 | crates.io |
| endi | 1.1.1 | crates.io |
| enum-map | 3.1.0 | crates.io |
| enum-map-derive | 1.0.1 | crates.io |
| enum-primitive-derive | 0.3.0 | crates.io |
| enumflags2 | 0.7.12 | crates.io |
| enumflags2_derive | 0.7.12 | crates.io |
| epaint | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| epaint_default_fonts | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a |
| equator | 0.4.2 | crates.io |
| equator-macro | 0.4.2 | crates.io |
| equivalent | 1.0.3 | crates.io |
| errno | 0.3.14 | crates.io |
| error-code | 3.4.0 | crates.io |
| euclid | 0.22.14 | crates.io |
| event-listener | 5.4.2 | crates.io |
| event-listener-strategy | 0.5.4 | crates.io |
| extended | 0.1.0 | crates.io |
| fallible-iterator | 0.3.0 | crates.io |
| fallible-streaming-iterator | 0.1.9 | crates.io |
| fastrand | 2.5.0 | crates.io |
| fax | 0.2.7 | crates.io |
| fdeflate | 0.3.7 | crates.io |
| fearless_simd | 0.4.1 | crates.io |
| fiat-crypto | 0.3.0 | crates.io |
| filetime | 0.2.29 | crates.io |
| find-msvc-tools | 0.1.15 | crates.io |
| fixed_decimal | 0.7.3 | crates.io |
| fixedbitset | 0.5.7 | crates.io |
| flate2 | 1.1.10 | crates.io |
| float-cmp | 0.9.0 | crates.io |
| fnv | 1.0.7 | crates.io |
| foldhash | 0.1.5 | crates.io |
| foldhash | 0.2.0 | crates.io |
| font-types | 0.12.7 | crates.io |
| foreign-types | 0.5.0 | crates.io |
| foreign-types-macros | 0.2.4 | crates.io |
| foreign-types-shared | 0.3.1 | crates.io |
| form_urlencoded | 1.2.2 | crates.io |
| futures | 0.3.34 | crates.io |
| futures-channel | 0.3.34 | crates.io |
| futures-core | 0.3.34 | crates.io |
| futures-executor | 0.3.34 | crates.io |
| futures-io | 0.3.34 | crates.io |
| futures-lite | 2.6.1 | crates.io |
| futures-macro | 0.3.34 | crates.io |
| futures-sink | 0.3.34 | crates.io |
| futures-task | 0.3.34 | crates.io |
| futures-util | 0.3.34 | crates.io |
| gbm | 0.18.0 | crates.io |
| gbm-sys | 0.4.0 | crates.io |
| generic-array | 0.14.7 | crates.io |
| gethostname | 1.1.0 | crates.io |
| getopts | 0.2.24 | crates.io |
| getrandom | 0.2.17 | crates.io |
| getrandom | 0.3.4 | crates.io |
| getrandom | 0.4.3 | crates.io |
| gl | 0.14.0 | crates.io |
| gl_generator | 0.14.0 | crates.io |
| glifo | 0.3.0 | crates.io |
| glob | 0.3.4 | crates.io |
| glow | 0.17.0 | crates.io |
| glutin | 0.32.3 | crates.io |
| glutin-winit | 0.5.0 | crates.io |
| glutin_egl_sys | 0.7.1 | crates.io |
| glutin_glx_sys | 0.6.1 | crates.io |
| glutin_wgl_sys | 0.6.1 | crates.io |
| gpu-allocator | 0.28.0 | crates.io |
| guillotiere | 0.7.0 | crates.io |
| half | 2.7.1 | crates.io |
| harfrust | 0.12.0 | crates.io |
| harfrust | 0.13.3 | crates.io |
| hashbrown | 0.15.5 | crates.io |
| hashbrown | 0.16.1 | crates.io |
| hashbrown | 0.17.1 | crates.io |
| hashlink | 0.12.3 | crates.io |
| heck | 0.5.0 | crates.io |
| hermit-abi | 0.5.3 | crates.io |
| hex | 0.4.3 | crates.io |
| hmac | 0.12.1 | crates.io |
| http | 1.5.0 | crates.io |
| httparse | 1.10.1 | crates.io |
| hybrid-array | 0.4.15 | crates.io |
| iana-time-zone | 0.1.65 | crates.io |
| iana-time-zone-haiku | 0.1.2 | crates.io |
| icu_calendar | 2.3.0 | crates.io |
| icu_collator | 2.3.1 | crates.io |
| icu_collections | 2.3.0 | crates.io |
| icu_datetime | 2.3.0 | crates.io |
| icu_decimal | 2.3.0 | crates.io |
| icu_locale_core | 2.3.0 | crates.io |
| icu_locale_fallback | 2.3.0 | crates.io |
| icu_locale_fallback_data | 2.3.0 | crates.io |
| icu_normalizer | 2.3.0 | crates.io |
| icu_normalizer_data | 2.3.0 | crates.io |
| icu_pattern | 0.5.1 | crates.io |
| icu_plurals | 2.3.0 | crates.io |
| icu_properties | 2.3.0 | crates.io |
| icu_properties_data | 2.3.0 | crates.io |
| icu_provider | 2.3.1 | crates.io |
| icu_provider_adapters | 2.3.0 | crates.io |
| icu_provider_blob | 2.3.0 | crates.io |
| icu_time | 2.3.0 | crates.io |
| idna | 1.1.0 | crates.io |
| idna_adapter | 1.2.2 | crates.io |
| image | 0.25.10 | crates.io |
| imagesize | 0.15.0 | crates.io |
| indexmap | 2.14.2 | crates.io |
| inotify | 0.11.5 | crates.io |
| inotify-sys | 0.1.8 | crates.io |
| interpolate_name | 0.2.4 | crates.io |
| inventory | 0.3.25 | crates.io |
| is-docker | 0.2.0 | crates.io |
| is-wsl | 0.4.0 | crates.io |
| is_terminal_polyfill | 1.70.2 | crates.io |
| itertools | 0.13.0 | crates.io |
| itertools | 0.14.0 | crates.io |
| itertools | 0.15.0 | crates.io |
| itoa | 1.0.18 | crates.io |
| java-locator | 0.1.9 | crates.io |
| jni | 0.21.1 | crates.io |
| jni | 0.22.4 | crates.io |
| jni-macros | 0.22.4 | crates.io |
| jni-min-helper | 0.3.4 | crates.io |
| jni-sys | 0.3.1 | crates.io |
| jni-sys | 0.4.1 | crates.io |
| jni-sys-macros | 0.4.1 | crates.io |
| jobserver | 0.1.35 | crates.io |
| js-sys | 0.3.106 | crates.io |
| keyboard-types | 0.8.3 | crates.io |
| khronos-egl | 6.0.0 | crates.io |
| khronos_api | 3.1.0 | crates.io |
| kittest | 0.5.0 | crates.io |
| kqueue | 1.2.1 | crates.io |
| kqueue-sys | 1.1.2 | crates.io |
| kurbo | 0.13.1 | crates.io |
| lazy_static | 1.5.1 | crates.io |
| libc | 0.2.191 | crates.io |
| libfuzzer-sys | 0.4.13 | crates.io |
| libloading | 0.7.4 | crates.io |
| libloading | 0.8.9 | crates.io |
| libloading | 0.9.0 | crates.io |
| libm | 0.2.16 | crates.io |
| libredox | 0.1.25 | crates.io |
| libspa | 0.10.1 | crates.io |
| libspa-sys | 0.10.1 | crates.io |
| libsqlite3-sys | 0.40.0 | crates.io |
| libwayshot-xcap | 0.3.3 | crates.io |
| linebender_resource_handle | 0.1.1 | crates.io |
| linesweeper | 0.5.0 | crates.io |
| linux-raw-sys | 0.12.1 | crates.io |
| linux-raw-sys | 0.4.15 | crates.io |
| linux-raw-sys | 0.9.4 | crates.io |
| litemap | 0.8.3 | crates.io |
| litrs | 1.0.1 | crates.io |
| lock_api | 0.4.14 | crates.io |
| log | 0.4.34 | crates.io |
| mach2 | 0.6.0 | crates.io |
| maybe-rayon | 0.1.1 | crates.io |
| memchr | 2.8.3 | crates.io |
| memmap2 | 0.9.12 | crates.io |
| memoffset | 0.9.1 | crates.io |
| midir | 0.11.1 | crates.io |
| minimal-lexical | 0.2.1 | crates.io |
| miniz_oxide | 0.8.9 | crates.io |
| miniz_oxide | 0.9.1 | crates.io |
| mio | 1.2.5 | crates.io |
| moxcms | 0.8.1 | crates.io |
| muda | 0.21.2 | crates.io |
| multiversion_no_op | 1.0.0 | crates.io |
| naga | 30.0.1 | crates.io |
| naga-types | 30.0.1 | crates.io |
| ndk | 0.9.0 | crates.io |
| ndk-context | 0.1.1 | crates.io |
| ndk-sys | 0.6.0+11769913 | crates.io |
| new_debug_unreachable | 1.0.6 | crates.io |
| nix | 0.31.3 | crates.io |
| no_std_io2 | 0.9.4 | crates.io |
| nohash-hasher | 0.2.0 | crates.io |
| nom | 7.1.3 | crates.io |
| nom | 8.0.0 | crates.io |
| noop_proc_macro | 0.3.0 | crates.io |
| notify | 9.0.0 | crates.io |
| notify-types | 2.3.1 | crates.io |
| ntapi | 0.4.3 | crates.io |
| num-bigint | 0.4.8 | crates.io |
| num-complex | 0.4.6 | crates.io |
| num-conv | 0.2.2 | crates.io |
| num-derive | 0.4.2 | crates.io |
| num-integer | 0.1.47 | crates.io |
| num-rational | 0.4.2 | crates.io |
| num-traits | 0.2.19 | crates.io |
| num_enum | 0.7.6 | crates.io |
| num_enum_derive | 0.7.6 | crates.io |
| objc-sys | 0.3.5 | crates.io |
| objc2 | 0.5.3 | crates.io |
| objc2 | 0.6.5 | crates.io |
| objc2-app-kit | 0.2.2 | crates.io |
| objc2-app-kit | 0.3.2 | crates.io |
| objc2-audio-toolbox | 0.3.2 | crates.io |
| objc2-av-foundation | 0.3.2 | crates.io |
| objc2-avf-audio | 0.3.2 | crates.io |
| objc2-cloud-kit | 0.2.2 | crates.io |
| objc2-cloud-kit | 0.3.2 | crates.io |
| objc2-contacts | 0.2.2 | crates.io |
| objc2-core-audio | 0.3.2 | crates.io |
| objc2-core-audio-types | 0.3.2 | crates.io |
| objc2-core-data | 0.2.2 | crates.io |
| objc2-core-data | 0.3.2 | crates.io |
| objc2-core-foundation | 0.3.2 | crates.io |
| objc2-core-graphics | 0.3.2 | crates.io |
| objc2-core-image | 0.2.2 | crates.io |
| objc2-core-image | 0.3.2 | crates.io |
| objc2-core-location | 0.2.2 | crates.io |
| objc2-core-media | 0.3.2 | crates.io |
| objc2-core-services | 0.3.2 | crates.io |
| objc2-core-text | 0.3.2 | crates.io |
| objc2-core-video | 0.3.2 | crates.io |
| objc2-encode | 4.1.0 | crates.io |
| objc2-foundation | 0.2.2 | crates.io |
| objc2-foundation | 0.3.2 | crates.io |
| objc2-image-io | 0.3.2 | crates.io |
| objc2-io-kit | 0.3.2 | crates.io |
| objc2-io-surface | 0.3.2 | crates.io |
| objc2-link-presentation | 0.2.2 | crates.io |
| objc2-media-toolbox | 0.3.2 | crates.io |
| objc2-metal | 0.2.2 | crates.io |
| objc2-metal | 0.3.2 | crates.io |
| objc2-quartz-core | 0.2.2 | crates.io |
| objc2-quartz-core | 0.3.2 | crates.io |
| objc2-symbols | 0.2.2 | crates.io |
| objc2-ui-kit | 0.2.2 | crates.io |
| objc2-ui-kit | 0.3.2 | crates.io |
| objc2-uniform-type-identifiers | 0.2.2 | crates.io |
| objc2-user-notifications | 0.2.2 | crates.io |
| once_cell | 1.21.4 | crates.io |
| once_cell_polyfill | 1.70.2 | crates.io |
| open | 5.4.5 | crates.io |
| openssl-probe | 0.2.1 | crates.io |
| option-ext | 0.2.0 | crates.io |
| orbclient | 0.3.55 | crates.io |
| ordered-float | 5.5.1 | crates.io |
| ordered-stream | 0.2.0 | crates.io |
| os_pipe | 1.2.3 | crates.io |
| parking | 2.2.1 | crates.io |
| parking_lot | 0.12.5 | crates.io |
| parking_lot_core | 0.9.12 | crates.io |
| paste | 1.0.15 | crates.io |
| pastey | 0.1.1 | crates.io |
| pem-rfc7468 | 1.0.0 | crates.io |
| peniko | 0.6.1 | crates.io |
| percent-encoding | 2.3.2 | crates.io |
| petgraph | 0.8.3 | crates.io |
| phf | 0.14.0 | crates.io |
| phf_generator | 0.14.0 | crates.io |
| phf_macros | 0.14.0 | crates.io |
| phf_shared | 0.14.0 | crates.io |
| pico-args | 0.5.0 | crates.io |
| pin-project | 1.1.13 | crates.io |
| pin-project-internal | 1.1.13 | crates.io |
| pin-project-lite | 0.2.17 | crates.io |
| piper | 0.2.5 | crates.io |
| pipewire | 0.10.1 | crates.io |
| pipewire-sys | 0.10.1 | crates.io |
| pkcs8 | 0.11.0 | crates.io |
| pkg-config | 0.3.34 | crates.io |
| plain | 0.2.3 | crates.io |
| plist | 1.10.3 | crates.io |
| png | 0.17.16 | crates.io |
| png | 0.18.1 | crates.io |
| polling | 3.11.0 | crates.io |
| pollster | 0.4.0 | crates.io |
| pollster | 1.0.1 | crates.io |
| polycool | 0.4.0 | crates.io |
| portable-atomic | 1.15.0 | crates.io |
| portable-atomic-util | 0.2.8 | crates.io |
| postcard | 1.1.3 | crates.io |
| potential_utf | 0.1.6 | crates.io |
| powerfmt | 0.2.1 | crates.io |
| ppv-lite86 | 0.2.21 | crates.io |
| presser | 0.3.1 | crates.io |
| prettyplease | 0.2.37 | crates.io |
| primal-check | 0.3.4 | crates.io |
| proc-macro-crate | 3.5.0 | crates.io |
| proc-macro2 | 1.0.107 | crates.io |
| process_path | 0.1.4 | crates.io |
| profiling | 1.0.18 | crates.io |
| profiling-procmacros | 1.0.18 | crates.io |
| proptest | 1.12.0 | crates.io |
| pulseaudio | 0.3.2 | crates.io |
| pxfm | 0.1.30 | crates.io |
| quick-error | 1.2.3 | crates.io |
| quick-error | 2.0.1 | crates.io |
| quick-xml | 0.41.0 | crates.io |
| quick-xml | 0.42.0 | crates.io |
| quote | 1.0.47 | crates.io |
| r-efi | 5.3.0 | crates.io |
| r-efi | 6.0.0 | crates.io |
| rand | 0.10.3 | crates.io |
| rand | 0.9.5 | crates.io |
| rand_chacha | 0.9.0 | crates.io |
| rand_core | 0.10.1 | crates.io |
| rand_core | 0.9.5 | crates.io |
| rand_xorshift | 0.5.0 | crates.io |
| range-alloc | 0.1.5 | crates.io |
| rav1e | 0.8.1 | crates.io |
| raw-window-handle | 0.6.2 | crates.io |
| raw-window-metal | 1.1.0 | crates.io |
| rayon | 1.12.0 | crates.io |
| rayon-core | 1.13.0 | crates.io |
| read-fonts | 0.41.0 | crates.io |
| read-fonts | 0.43.3 | crates.io |
| read-fonts | 0.44.0 | crates.io |
| redox_syscall | 0.4.1 | crates.io |
| redox_syscall | 0.5.18 | crates.io |
| redox_syscall | 0.9.5 | crates.io |
| redox_users | 0.5.3 | crates.io |
| regex | 1.13.1 | crates.io |
| regex-automata | 0.4.18 | crates.io |
| regex-lite | 0.1.9 | crates.io |
| regex-syntax | 0.8.11 | crates.io |
| renderdoc-sys | 1.1.0 | crates.io |
| resvg | 0.48.1 | crates.io |
| rfd | 0.17.2 | crates.io |
| rgb | 0.8.53 | crates.io |
| ring | 0.17.14 | crates.io |
| roff | 1.1.1 | crates.io |
| roxmltree | 0.21.2 | crates.io |
| rsqlite-vfs | 0.2.0 | crates.io |
| rusqlite | 0.43.0 | crates.io |
| rustc-hash | 1.1.0 | crates.io |
| rustc-hash | 2.1.3 | crates.io |
| rustc_version | 0.4.1 | crates.io |
| rustfft | 6.4.1 | crates.io |
| rustix | 0.38.44 | crates.io |
| rustix | 1.1.6 | crates.io |
| rustls | 0.23.46 | crates.io |
| rustls-native-certs | 0.8.5 | crates.io |
| rustls-pki-types | 1.15.1 | crates.io |
| rustls-platform-verifier | 0.7.1 | crates.io |
| rustls-platform-verifier-android | 0.2.0 | crates.io |
| rustls-webpki | 0.103.16 | crates.io |
| rustversion | 1.0.23 | crates.io |
| rusty-fork | 0.3.1 | crates.io |
| same-file | 1.0.6 | crates.io |
| schannel | 0.1.30 | crates.io |
| scoped-tls | 1.0.1 | crates.io |
| scopeguard | 1.2.0 | crates.io |
| sctk-adwaita | 0.10.1 | crates.io |
| security-framework | 3.7.0 | crates.io |
| security-framework-sys | 2.17.0 | crates.io |
| self_cell | 1.3.0 | crates.io |
| semver | 1.0.28 | crates.io |
| send_wrapper | 0.6.0 | crates.io |
| serde | 1.0.229 | crates.io |
| serde_core | 1.0.229 | crates.io |
| serde_derive | 1.0.229 | crates.io |
| serde_json | 1.0.154 | crates.io |
| serde_repr | 0.1.21 | crates.io |
| serde_spanned | 1.1.2 | crates.io |
| sha1_smol | 1.0.1 | crates.io |
| sha2 | 0.10.9 | crates.io |
| sha2 | 0.11.3 | crates.io |
| shlex | 1.3.0 | crates.io |
| shlex | 2.0.1 | crates.io |
| signal-hook-registry | 1.4.8 | crates.io |
| signature | 3.0.0 | crates.io |
| simd-adler32 | 0.3.10 | crates.io |
| simd_cesu8 | 1.2.0 | crates.io |
| simd_helpers | 0.1.0 | crates.io |
| simdutf8 | 0.1.5 | crates.io |
| simplecss | 0.2.2 | crates.io |
| siphasher | 1.0.4 | crates.io |
| skrifa | 0.44.0 | crates.io |
| skrifa | 0.47.0 | crates.io |
| slab | 0.4.12 | crates.io |
| slotmap | 1.1.1 | crates.io |
| smallvec | 1.16.4 | crates.io |
| smithay-client-toolkit | 0.19.2 | crates.io |
| smithay-client-toolkit | 0.20.0 | crates.io |
| smithay-clipboard | 0.7.3 | crates.io |
| smol_str | 0.2.2 | crates.io |
| spirv | 0.4.0+sdk-1.4.341.0 | crates.io |
| spki | 0.8.1 | crates.io |
| sqlite-wasm-rs | 0.6.3 | crates.io |
| stable_deref_trait | 1.2.1 | crates.io |
| static_assertions | 1.1.0 | crates.io |
| strength_reduce | 0.2.4 | crates.io |
| strict-num | 0.1.1 | crates.io |
| strsim | 0.11.1 | crates.io |
| subtle | 2.6.1 | crates.io |
| svgtypes | 0.16.2 | crates.io |
| symphonia | 0.6.1 | crates.io |
| symphonia-bundle-flac | 0.6.1 | crates.io |
| symphonia-bundle-mp3 | 0.6.1 | crates.io |
| symphonia-codec-aac | 0.6.1 | crates.io |
| symphonia-codec-adpcm | 0.6.1 | crates.io |
| symphonia-codec-alac | 0.6.1 | crates.io |
| symphonia-codec-pcm | 0.6.1 | crates.io |
| symphonia-codec-vorbis | 0.6.1 | crates.io |
| symphonia-common | 0.6.1 | crates.io |
| symphonia-core | 0.6.1 | crates.io |
| symphonia-format-caf | 0.6.1 | crates.io |
| symphonia-format-isomp4 | 0.6.1 | crates.io |
| symphonia-format-mkv | 0.6.1 | crates.io |
| symphonia-format-ogg | 0.6.1 | crates.io |
| symphonia-format-riff | 0.6.1 | crates.io |
| symphonia-metadata | 0.6.1 | crates.io |
| syn | 2.0.119 | crates.io |
| syn | 3.0.9 | crates.io |
| synstructure | 0.14.0 | crates.io |
| sys-locale | 0.3.2 | crates.io |
| sysinfo | 0.39.6 | crates.io |
| system-deps | 7.0.8 | crates.io |
| tar | 0.4.46 | crates.io |
| target-lexicon | 0.13.5 | crates.io |
| tempfile | 3.27.0 | crates.io |
| termcolor | 1.4.1 | crates.io |
| thiserror | 1.0.69 | crates.io |
| thiserror | 2.0.21 | crates.io |
| thiserror-impl | 1.0.69 | crates.io |
| thiserror-impl | 2.0.21 | crates.io |
| tiff | 0.11.3 | crates.io |
| time | 0.3.55 | crates.io |
| time-core | 0.1.9 | crates.io |
| time-macros | 0.2.32 | crates.io |
| tiny-skia | 0.11.4 | crates.io |
| tiny-skia | 0.12.0 | crates.io |
| tiny-skia-path | 0.11.4 | crates.io |
| tiny-skia-path | 0.12.0 | crates.io |
| tinystr | 0.8.5 | crates.io |
| tokio | 1.54.1 | crates.io |
| toml | 1.1.8+spec-1.1.0 | crates.io |
| toml_datetime | 1.1.2+spec-1.1.0 | crates.io |
| toml_edit | 0.25.17+spec-1.1.0 | crates.io |
| toml_parser | 1.1.5+spec-1.1.0 | crates.io |
| toml_writer | 1.1.3+spec-1.1.0 | crates.io |
| tracing | 0.1.44 | crates.io |
| tracing-attributes | 0.1.31 | crates.io |
| tracing-core | 0.1.36 | crates.io |
| transpose | 0.2.3 | crates.io |
| tree_magic_mini | 3.2.2 | crates.io |
| type-map | 0.5.1 | crates.io |
| typed-path | 0.13.0 | crates.io |
| typeid | 1.0.3 | crates.io |
| typenum | 1.20.1 | crates.io |
| uds_windows | 1.2.1 | crates.io |
| unarray | 0.1.4 | crates.io |
| unicode-bidi | 0.3.18 | crates.io |
| unicode-general-category | 1.1.0 | crates.io |
| unicode-ident | 1.0.27 | crates.io |
| unicode-properties | 0.1.4 | crates.io |
| unicode-segmentation | 1.13.3 | crates.io |
| unicode-width | 0.2.2 | crates.io |
| untrusted | 0.9.0 | crates.io |
| ureq | 3.5.0 | crates.io |
| ureq-proto | 0.6.5 | crates.io |
| url | 2.5.8 | crates.io |
| usvg | 0.48.1 | crates.io |
| utf16_iter | 1.0.5 | crates.io |
| utf8-zero | 0.8.1 | crates.io |
| utf8_iter | 1.0.4 | crates.io |
| utf8parse | 0.2.2 | crates.io |
| uuid | 1.29.0 | crates.io |
| v_frame | 0.3.9 | crates.io |
| vcpkg | 0.2.15 | crates.io |
| vello_common | 0.2.0 | crates.io |
| vello_cpu | 0.2.0 | crates.io |
| verifysign | 1.0.1 | crates.io |
| version-compare | 0.2.1 | crates.io |
| version_check | 0.9.5 | crates.io |
| vst3 | 0.3.0 | crates.io |
| wait-timeout | 0.2.1 | crates.io |
| walkdir | 2.5.0 | crates.io |
| wasi | 0.11.1+wasi-snapshot-preview1 | crates.io |
| wasip2 | 1.0.4+wasi-0.2.12 | crates.io |
| wasm-bindgen | 0.2.129 | crates.io |
| wasm-bindgen-futures | 0.4.79 | crates.io |
| wasm-bindgen-macro | 0.2.129 | crates.io |
| wasm-bindgen-macro-support | 0.2.129 | crates.io |
| wasm-bindgen-shared | 0.2.129 | crates.io |
| wayland-backend | 0.3.17 | crates.io |
| wayland-client | 0.31.15 | crates.io |
| wayland-csd-frame | 0.3.0 | crates.io |
| wayland-cursor | 0.31.14 | crates.io |
| wayland-protocols | 0.32.13 | crates.io |
| wayland-protocols-experimental | 20250721.0.1 | crates.io |
| wayland-protocols-misc | 0.3.12 | crates.io |
| wayland-protocols-wlr | 0.3.12 | crates.io |
| wayland-scanner | 0.31.11 | crates.io |
| wayland-server | 0.31.14 | crates.io |
| wayland-sys | 0.31.11 | crates.io |
| web-sys | 0.3.106 | crates.io |
| web-time | 1.1.0 | crates.io |
| webbrowser | 1.2.5 | crates.io |
| webpki-root-certs | 1.0.11 | crates.io |
| weezl | 0.1.12 | crates.io |
| wgpu | 30.0.1 | crates.io |
| wgpu-core | 30.0.1 | crates.io |
| wgpu-core-deps-apple | 30.0.1 | crates.io |
| wgpu-core-deps-emscripten | 30.0.1 | crates.io |
| wgpu-core-deps-wasm | 30.0.1 | crates.io |
| wgpu-core-deps-windows-linux-android | 30.0.1 | crates.io |
| wgpu-hal | 30.0.1 | crates.io |
| wgpu-naga-bridge | 30.0.1 | crates.io |
| wgpu-types | 30.0.1 | crates.io |
| widestring | 1.2.1 | crates.io |
| winapi | 0.3.9 | crates.io |
| winapi-i686-pc-windows-gnu | 0.4.0 | crates.io |
| winapi-util | 0.1.11 | crates.io |
| winapi-x86_64-pc-windows-gnu | 0.4.0 | crates.io |
| windows | 0.62.2 | crates.io |
| windows-collections | 0.3.2 | crates.io |
| windows-core | 0.62.2 | crates.io |
| windows-future | 0.3.2 | crates.io |
| windows-implement | 0.60.2 | crates.io |
| windows-interface | 0.59.3 | crates.io |
| windows-link | 0.2.1 | crates.io |
| windows-numerics | 0.3.1 | crates.io |
| windows-registry | 0.6.1 | crates.io |
| windows-result | 0.4.1 | crates.io |
| windows-strings | 0.5.1 | crates.io |
| windows-sys | 0.45.0 | crates.io |
| windows-sys | 0.52.0 | crates.io |
| windows-sys | 0.59.0 | crates.io |
| windows-sys | 0.61.2 | crates.io |
| windows-targets | 0.42.2 | crates.io |
| windows-targets | 0.52.6 | crates.io |
| windows-threading | 0.2.1 | crates.io |
| windows_aarch64_gnullvm | 0.42.2 | crates.io |
| windows_aarch64_gnullvm | 0.52.6 | crates.io |
| windows_aarch64_msvc | 0.42.2 | crates.io |
| windows_aarch64_msvc | 0.52.6 | crates.io |
| windows_i686_gnu | 0.42.2 | crates.io |
| windows_i686_gnu | 0.52.6 | crates.io |
| windows_i686_gnullvm | 0.52.6 | crates.io |
| windows_i686_msvc | 0.42.2 | crates.io |
| windows_i686_msvc | 0.52.6 | crates.io |
| windows_x86_64_gnu | 0.42.2 | crates.io |
| windows_x86_64_gnu | 0.52.6 | crates.io |
| windows_x86_64_gnullvm | 0.42.2 | crates.io |
| windows_x86_64_gnullvm | 0.52.6 | crates.io |
| windows_x86_64_msvc | 0.42.2 | crates.io |
| windows_x86_64_msvc | 0.52.6 | crates.io |
| winit | 0.30.13 | git https://github.com/storytold/winit.git@3fd7ae64762f |
| winnow | 1.0.4 | crates.io |
| winreg | 0.55.0 | crates.io |
| winresource | 0.1.34 | crates.io |
| winsafe | 0.0.29 | crates.io |
| wit-bindgen | 0.57.1 | crates.io |
| wl-clipboard-rs | 0.9.4 | crates.io |
| write16 | 1.0.0 | crates.io |
| writeable | 0.6.4 | crates.io |
| x11-dl | 2.21.0 | crates.io |
| x11rb | 0.13.2 | crates.io |
| x11rb-protocol | 0.13.2 | crates.io |
| xcap | 0.9.8 | crates.io |
| xcb | 1.7.1 | crates.io |
| xcursor | 0.3.11 | crates.io |
| xkbcommon-dl | 0.4.2 | crates.io |
| xkeysym | 0.2.1 | crates.io |
| xml-rs | 0.8.29 | crates.io |
| xxhash-rust | 0.8.21 | crates.io |
| y4m | 0.8.0 | crates.io |
| yoke | 0.8.4 | crates.io |
| yoke-derive | 0.8.4 | crates.io |
| zbus | 5.19.0 | crates.io |
| zbus-lockstep | 0.5.2 | crates.io |
| zbus-lockstep-macros | 0.5.2 | crates.io |
| zbus_macros | 5.19.0 | crates.io |
| zbus_names | 4.3.5 | crates.io |
| zbus_xml | 5.2.1 | crates.io |
| zcheapstr | 1.1.0 | crates.io |
| zerocopy | 0.8.63 | crates.io |
| zerocopy-derive | 0.8.63 | crates.io |
| zerofrom | 0.1.8 | crates.io |
| zerofrom-derive | 0.1.8 | crates.io |
| zeroize | 1.9.1 | crates.io |
| zeroize_derive | 1.5.0 | crates.io |
| zerotrie | 0.2.5 | crates.io |
| zerovec | 0.11.9 | crates.io |
| zerovec-derive | 0.11.7 | crates.io |
| zip | 9.8.2 | crates.io |
| zlib-rs | 0.6.8 | crates.io |
| zmij | 1.0.23 | crates.io |
| zune-core | 0.5.3 | crates.io |
| zune-jpeg | 0.5.15 | crates.io |
| zvariant | 5.15.1 | crates.io |
| zvariant_derive | 5.15.1 | crates.io |
| zvariant_utils | 4.2.0 | crates.io |

## Python — sous-titres (`yourcut/captions/requirements-lock.txt`)

Paquets épinglés pour l'environnement sous-titres installé par
l'utilisateur. Ils ne sont **pas embarqués** par les scripts
d'installeur actuels et leurs licences ne sont **pas vérifiées** ici :
noms/versions seulement, comme pour Rust. Attention particulière :
`av` (PyAV) embarque des bibliothèques FFmpeg dont la licence dépend
du build de la wheel (LGPL ou GPL) — décision explicite requise avant
de bundler cet environnement dans un installeur. Même règle pour tout
autre environnement Python (scènes, voix) : inventaire + notices avant
embarquement, jamais après.

| Paquet | Version |
|---|---|
| anyio | 4.16.0 |
| av | 16.1.0 |
| click | 8.5.1 |
| ctranslate2 | 4.9.4 |
| faster-whisper | 1.2.1 |
| filelock | 4.7.0 |
| flatbuffers | 26.12.11 |
| fsspec | 2026.9.0 |
| h11 | 0.16.0 |
| hf-xet | 1.8.2 |
| httpcore2 | 2.18.1 |
| httpx2 | 2.18.1 |
| huggingface_hub | 2.8.0 |
| idna | 3.22 |
| numpy | 2.5.5 |
| onnxruntime | 1.32.0 |
| packaging | 26.4 |
| pillow | 13.0.0 |
| protobuf | 7.37.1 |
| PyYAML | 6.0.5 |
| tokenizers | 0.23.3 |
| tqdm | 4.70.2 |
| truststore | 0.10.5 |
| typing_extensions | 4.16.0 |

## Polices (OFL-1.1)

Textes complets dans `LICENSES/OFL-*.txt`, embarqués avec le bundle
licence ci-dessus ; ne pas vendre les polices seules, respecter les
noms réservés indiqués dans chaque texte :

- `LICENSES/OFL-Inter.txt`
- `LICENSES/OFL-JetBrainsMono.txt`
- `LICENSES/OFL-NotoSansSC.txt`
- `LICENSES/OFL-NotoSansSymbols2.txt`
- `LICENSES/OFL-NotoSerif.txt`
Les polices embarquées par egui relèvent des notices amont
(`LICENSES/craft/*-NOTICE.txt`) ; leur révision épinglée doit être
revérifiée à chaque sync amont.

## Moteurs externes — processus séparés, non embarqués

FFmpeg, MLT/Kdenlive, Blender, Natron, Ardour, OBS, Whisper et
équivalents sont appelés en processus séparés, sans code copié ni
liaison dans le binaire YourCut, et ne sont pas embarqués par les
installeurs actuels. Chacun garde sa licence. Toute release qui en
embarque un doit épingler ici sa version exacte, sa licence et ses
notices avant publication.

## Modèles IA — téléchargeables, jamais embarqués

Aucun poids de modèle n'est embarqué dans les installeurs actuels
ni versionné dans le dépôt. Les modèles ci-dessous sont obtenus
par téléchargement explicite de l'utilisateur, par fichier fourni
par l'utilisateur, ou restent fournis par l'utilisateur ; chacun
garde sa licence. Détail épinglé (taille, SHA-256, source) :
`docs/licence/modeles.md` et les registres cités. Le portage de
code SAM 2 (Apache-2.0) est notifié dans
`LICENSES/craft/effectcraft-sam2-NOTICE.txt`, poids non inclus.

| Modèle | App / régime | Licence déclarée | Notice |
|---|---|---|---|
| MobileSAM (`mobile_sam.pt`) | EffectCraft, téléchargement app | Apache-2.0 | `craft/effectcraft/ATTRIBUTION.md` + `<fichier>.NOTICE.txt` à l'installation |
| SAM 2.1 Tiny/Small/Base+/Large | EffectCraft, fichier fourni par l'utilisateur (SHA-256 vérifié) | Apache-2.0 (Meta AI) | idem |
| MediaPipe Face Landmarker (BlazeFace + Face Mesh V2) | EffectCraft, téléchargement app | Apache-2.0 (Google LLC, model cards) | idem |
| Whisper tiny/base/small | FilmCraft, téléchargement après confirmation | MIT (poids OpenAI), conversion HF étiquetée Apache-2.0 | `craft/filmcraft/ATTRIBUTION.md` |
| Kokoro-82M + 9 voix, CMUdict | FilmCraft, téléchargement après confirmation | Apache-2.0 déclaré (pas de LICENSE amont), CMUdict BSD-style (texte à reproduire) | idem |
| Kokoro ONNX, Pocket TTS | YourCut voix, poids fournis par l'utilisateur | licence amont de l'utilisateur (à nommer : licence/source/version) | `yourcut/engines/voice/catalog.py` |
| faster-whisper `small`, Silero VAD v6 | YourCut captions, téléchargement au premier usage | MIT déclaré (poids Whisper), Silero à vérifier sur texte amont | inventaire Python ci-dessus |
| MI-GAN 512 Places2 ONNX | YourCut reframe, téléchargement explicite | MIT (code et poids) ; réserve Places2 à trancher | `yourcut/reframe/LICENSE-MIGAN.txt` |

Tout modèle téléchargé ou bundlé plus tard exige licence, taille
et empreinte épinglées ici avant distribution.

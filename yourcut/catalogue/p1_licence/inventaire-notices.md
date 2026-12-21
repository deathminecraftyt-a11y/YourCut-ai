# Inventaire notices par crate — YourCut AI by Quantum

Généré le 2026-12-21 par `yourcut/catalogue/p1_licence/` (collecte locale hors-ligne : Cargo.lock des 3 apps + sources épinglées du cache Cargo). Ne pas éditer à la main.

## Ce que cet inventaire prouve — et ne prouve pas

- `Cargo.lock` donne noms/versions/sources, **pas** les licences.
- La colonne Licence est le champ `license` déclaré par la source épinglée retrouvée localement ; `—` = source absente du cache local ou champ manquant, **jamais** une licence devinée.
- `licence_et_texte_presents` = expression déclarée permissive (ou exception nommée) ET au moins un fichier LICENSE/NOTICE dans la source. Ce n'est ni un avis juridique, ni la preuve que le texte couvre chaque fichier du crate, ni un `cargo deny` vert.
- Le lock couvre toutes cibles/features/dev/build : sur-ensemble d'un binaire donné, pas son contenu exact.
- Avant release binaire publique : `scripts/licences.sh` (cargo-deny) vert sur les 3 apps, notices par paquet embarquées (type `cargo about`), contenu réel de l'artefact listé. Voir `docs/catalogue/p1-licence.md`.

Externes uniques : 1361 ; workspace local exclu : 86 ; noms en plusieurs versions : 171.

| Statut | Crates |
|---|---:|
| choix_permissif_a_documenter | 3 |
| licence_declaree_sans_texte | 398 |
| licence_et_texte_presents | 893 |
| source_absente_locale | 67 |

| Crate | Version | Source | Apps | Licence déclarée | Classe | Textes dans la source | Statut |
|---|---|---|---|---|---|---|---|
| accesskit | 0.25.1 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit | 0.25.2 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_atspi_common | 0.21.0 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_atspi_common | 0.21.1 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| accesskit_consumer | 0.39.1 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_consumer | 0.39.2 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_ios | 0.2.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_ios | 0.2.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| accesskit_macos | 0.27.1 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| accesskit_macos | 0.27.2 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_unix | 0.24.0 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_unix | 0.24.1 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| accesskit_windows | 0.35.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_windows | 0.35.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| accesskit_winit | 0.34.1 | crates.io | effectcraft, filmcraft | Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| accesskit_winit | 0.34.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| adler2 | 2.0.1 | crates.io | effectcraft, filmcraft, soundcraft | 0BSD OR MIT OR Apache-2.0 | permissif | LICENSE-0BSD, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| aead | 0.5.2 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| aes | 0.8.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| aes | 0.9.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| aes-gcm | 0.10.3 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ahash | 0.8.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| aho-corasick | 1.1.5 | crates.io | effectcraft, filmcraft, soundcraft | Unlicense OR MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| aligned | 0.4.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| aligned-vec | 0.6.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| alloc-no-stdlib | 2.0.4 | crates.io | filmcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| alloc-no-stdlib | 3.0.0 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| alloc-stdlib | 0.2.4 | crates.io | filmcraft | BSD-3-Clause | permissif | — | licence_declaree_sans_texte |
| alloc-stdlib | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | — | licence_declaree_sans_texte |
| allocator-api2 | 0.2.21 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| alsa | 0.11.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0/MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| alsa-sys | 0.4.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| ambient-authority | 0.0.2 | crates.io | effectcraft, filmcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| android-activity | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| android-build | 0.1.4 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| android-properties | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| android_system_properties | 0.1.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| annotate-snippets | 0.11.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| anstream | 1.0.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| anstyle | 1.0.14 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| anstyle-parse | 1.0.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| anstyle-query | 1.1.5 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| anstyle-wincon | 3.0.11 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| anyhow | 1.0.104 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| arbitrary | 1.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| arboard | 3.6.1 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE.txt, LICENSE-MIT.txt | licence_et_texte_presents |
| arboard | 3.7.0 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE.txt, LICENSE-MIT.txt | licence_et_texte_presents |
| arg_enum_proc_macro | 0.3.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| arrayref | 0.3.9 | crates.io | effectcraft, filmcraft, soundcraft | BSD-2-Clause | permissif | LICENSE | licence_et_texte_presents |
| arrayvec | 0.7.8 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| as-raw-xcb-connection | 1.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| as-slice | 0.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ash | 0.38.0+1.3.281 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| asio-sys | 0.4.0 | git https://github.com/storytold/cpal@46a1628163de | soundcraft | Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| async-broadcast | 0.7.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-channel | 2.5.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-executor | 1.14.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-io | 2.6.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-lock | 3.4.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-process | 2.5.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-recursion | 1.1.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-recursion | 1.2.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-signal | 0.2.14 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-task | 4.7.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| async-trait | 0.1.92 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| atomic-waker | 1.1.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-THIRD-PARTY | licence_et_texte_presents |
| atspi | 0.29.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE2.txt, LICENSE-MIT.txt | licence_et_texte_presents |
| atspi-common | 0.13.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE2.txt, LICENSE-MIT.txt | licence_et_texte_presents |
| atspi-proxies | 0.13.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE2.txt, LICENSE-MIT.txt | licence_et_texte_presents |
| autocfg | 1.5.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| av-scenechange | 0.14.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| av1-grain | 0.2.5 | crates.io | effectcraft, filmcraft, soundcraft | BSD-2-Clause | permissif | LICENSE | licence_et_texte_presents |
| base16ct | 0.2.0 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| base64 | 0.13.1 | crates.io | effectcraft, filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| base64 | 0.22.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| base64 | 0.23.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| base64ct | 1.8.3 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bindgen | 0.72.1 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| bit-set | 0.10.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bit-set | 0.11.1 | crates.io | filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bit-set | 0.8.0 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bit-vec | 0.10.1 | crates.io | filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bit-vec | 0.8.0 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bit-vec | 0.9.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bit_field | 0.10.3 | crates.io | effectcraft | Apache-2.0/MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bit_field | 0.10.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bitflags | 1.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bitflags | 2.13.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bitstream-io | 4.10.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| blake3 | 1.8.7 | crates.io | effectcraft | CC0-1.0 OR Apache-2.0 OR Apache-2.0 WITH LLVM-exception | permissif | LICENSE_A2, LICENSE_A2LLVM, LICENSE_CC0 | licence_et_texte_presents |
| blake3 | 1.8.9 | crates.io | soundcraft | CC0-1.0 OR Apache-2.0 OR Apache-2.0 WITH LLVM-exception | permissif | LICENSE_A2, LICENSE_A2LLVM, LICENSE_CC0 | licence_et_texte_presents |
| block-buffer | 0.10.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| block-buffer | 0.12.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| block2 | 0.5.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| block2 | 0.6.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| blocking | 1.7.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| boa_ast | 0.22.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| boa_engine | 0.22.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| boa_gc | 0.22.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| boa_interner | 0.22.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| boa_macros | 0.22.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| boa_parser | 0.22.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| boa_string | 0.22.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| borsh | 1.8.1 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| borsh-derive | 1.8.1 | crates.io | filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| brotli | 9.1.1 | crates.io | effectcraft, filmcraft | BSD-3-Clause AND MIT | permissif | LICENSE.BSD-3-Clause, LICENSE.MIT | licence_et_texte_presents |
| brotli | 9.1.3 | crates.io | soundcraft | BSD-3-Clause AND MIT | permissif | LICENSE.BSD-3-Clause, LICENSE.MIT | licence_et_texte_presents |
| brotli-decompressor | 5.0.3 | crates.io | filmcraft | BSD-3-Clause/MIT | permissif | LICENSE | licence_et_texte_presents |
| brotli-decompressor | 6.4.0 | crates.io | effectcraft, filmcraft | BSD-3-Clause/MIT | permissif | LICENSE | licence_et_texte_presents |
| brotli-decompressor | 6.4.1 | crates.io | soundcraft | BSD-3-Clause/MIT | permissif | LICENSE | licence_et_texte_presents |
| built | 0.8.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| bumpalo | 3.20.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| bytemuck | 1.25.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| bytemuck_derive | 1.12.1 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| byteorder | 1.5.0 | crates.io | effectcraft, filmcraft | Unlicense OR MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| byteorder | 1.5.1 | crates.io | soundcraft | Unlicense OR MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| byteorder-lite | 0.1.0 | crates.io | effectcraft, filmcraft, soundcraft | Unlicense OR MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| bytes | 1.12.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| calendrical_calculations | 0.2.4 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| calloop | 0.13.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| calloop | 0.14.4 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| calloop | 0.14.5 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| calloop-wayland-source | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| calloop-wayland-source | 0.4.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| candle-core | 0.11.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| candle-nn | 0.11.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| cap-primitives | 4.0.3 | crates.io | effectcraft, filmcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| cap-std | 4.0.3 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| cast | 0.3.0 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| castaway | 0.2.4 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| cc | 1.10.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cc | 1.5.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cesu8 | 1.1.0 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| cexpr | 0.6.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0/MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cfb | 0.15.0 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| cfg-expr | 0.20.11 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cfg-if | 1.0.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cfg_aliases | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE, NOTICES.md | licence_et_texte_presents |
| cgl | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT / Apache-2.0 | permissif | COPYING, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| chacha20 | 0.10.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| chacha20 | 0.9.1 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| chacha20poly1305 | 0.10.1 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| chrono | 0.4.45 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.txt | licence_et_texte_presents |
| cipher | 0.4.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cipher | 0.5.2 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| clang-sys | 1.9.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE.txt | licence_et_texte_presents |
| clap | 4.6.7 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| clap-sys | 0.5.0 | crates.io | soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| clap_builder | 4.6.7 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| clap_complete | 4.6.11 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| clap_derive | 4.6.7 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| clap_lex | 1.1.1 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| clap_mangen | 0.3.3 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| clipboard-win | 5.4.1 | crates.io | effectcraft, filmcraft | BSL-1.0 | permissif | — | licence_declaree_sans_texte |
| clipboard-win | 5.4.3 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| cmov | 0.5.4 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cobs | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| codespan-reporting | 0.13.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| color | 0.3.3 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| color_quant | 1.1.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| colorchoice | 1.0.5 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| colored | 2.2.0 | crates.io | soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| com-scrape-types | 0.1.1 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| combine | 4.6.8 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| combine | 4.6.9 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| compact_str | 0.9.1 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| concurrent-queue | 2.5.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| const-oid | 0.10.3 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| const-oid | 0.9.6 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| constant_time_eq | 0.4.2 | crates.io | effectcraft | CC0-1.0 OR MIT-0 OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-CC0, LICENSE-MIT0 | licence_et_texte_presents |
| constant_time_eq | 0.6.2 | crates.io | effectcraft, filmcraft, soundcraft | CC0-1.0 OR MIT-0 OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-CC0, LICENSE-MIT0 | licence_et_texte_presents |
| cookie-factory | 0.3.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| core-foundation | 0.10.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| core-foundation | 0.9.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| core-foundation-sys | 0.8.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| core-graphics | 0.23.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| core-graphics-types | 0.1.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| core_detect | 1.0.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| core_maths | 0.1.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| coreaudio-rs | 0.14.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| coremidi | 0.9.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| coremidi-sys | 3.2.1 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| cow-utils | 0.1.3 | crates.io | effectcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| cpal | 0.18.2 | git https://github.com/storytold/cpal@46a1628163de | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| cpu-time | 1.0.0 | crates.io | effectcraft, filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cpubits | 0.1.1 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cpufeatures | 0.2.17 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cpufeatures | 0.3.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| craft | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-aaf | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-aaf | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-aaf | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-aep | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ai-agents | 0.1.0 | git https://github.com/storytold/craft-ai-integrations@d94a3593adcf | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-appkit | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-appkit | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-appkit | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-asr | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-atomic | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-atomic | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-atomic | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-audio | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-audio | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-audio | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-automation | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-automation | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-automation | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-behavior | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-behavior | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-behavior | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-browse | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-captions | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cfb | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cfb | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cfb | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cloud-ui | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cloud-ui | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cloud-ui | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cms | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-cms | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-codepage | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-codepage | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-codepage | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-color | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-color | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-color-transform | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-color-transform | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-color-ui | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-control | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-control | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-control | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-control-protocol | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-control-protocol | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-control-protocol | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-crop-geom | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-dds | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-dds | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-develop-model | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-dialogs | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-doc | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-doc | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-docpath | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-docpath | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-docpath | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-docx | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-dpx | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-dpx | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-draw | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-drawingml | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ecproj-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ecproj-format | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-eps | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-exr | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-exr | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-fcproj-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-flags | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-flags | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-flags | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-font-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-font-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-font-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-font-info | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-font-manager | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-font-os-windows | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-font-store | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-fonts-build | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-fonts-build | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-fonts-build | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-frame | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-frame | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-geom | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-geom | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-geom | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-gif | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-gpu | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-hdr | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-hdr | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-host | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-host | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-host | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-i18n | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-i18n | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-i18n | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-image-codecs | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | NOTICE | licence_et_texte_presents |
| craft-image-codecs | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | NOTICE | licence_et_texte_presents |
| craft-imaging | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-jpeg | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-jpeg | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-jpeg | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-jsonrpc | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-jsonrpc | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-jsonrpc | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-keymap | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-keymap | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-keymap | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-lottie | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-math | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-mcp-server | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-media | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-media | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-media | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-media-catalog | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-media-source | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-media-source | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-menu | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-mesh | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-metadata | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-metadata | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-midi | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-mime | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-mime | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-naming | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-nightly | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-nightly | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-nightly | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-offcrypto | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-opc | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pages | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pathops | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pathops | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pathops | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pdf | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pdf | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-pdf | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-platform | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT, NOTICE | licence_et_texte_presents |
| craft-platform | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT, NOTICE | licence_et_texte_presents |
| craft-platform | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT, NOTICE | licence_et_texte_presents |
| craft-plist | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| craft-png | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-preview-policy | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-preview-policy | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-print | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-prproj | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-prproj | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ps | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-psd | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-psd | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-quit | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-quit | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-quit | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-raw | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-raw | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-review | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-score | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-scraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-settings | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-settings | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-settings | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-sniff | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-sniff | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-stream-codecs | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-svg | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-svg | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-svg | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-table | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-text | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-texture | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-texture | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-texture | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-tga | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-tga | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-theme | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-theme | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-theme | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-theme-store | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-tiff | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-tiff | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-time | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-time | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-time | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-timeline | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-timeline | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-timeline | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-tracked | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-tracked | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-tracked | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-canvas | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-canvas | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-canvas | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-contract | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-contract | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-contract | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-macros | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-macros | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-macros | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-panels | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-panels | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-panels | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-patterns | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-patterns | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-patterns | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-shell | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-shell | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-shell | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-widgets | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-widgets | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-ui-widgets | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-update | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-update | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-update | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-vectorcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-vectorcraft-format | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-video | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-video | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-video | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-wayland | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-web-api | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-web-api | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-web-host | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-webp | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-win32 | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-win32 | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-win32 | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-window | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-window | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-window | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-winprint-gdi | 0.1.0 | git https://github.com/storytold/winprint.rs@08c5460c2874 | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| craft-wordmodel | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-xml | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-xml | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-xml | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-y4m | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-y4m | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-zip | 0.1.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-zip | 0.1.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| craft-zip | 0.1.0 | git https://github.com/storytold/craft-libs@abe14c962806 | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| crc32fast | 1.5.2 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| crc32fast | 1.5.3 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| crossbeam-channel | 0.5.17 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-THIRD-PARTY | licence_et_texte_presents |
| crossbeam-deque | 0.8.8 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| crossbeam-epoch | 0.9.21 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| crossbeam-utils | 0.8.23 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| crunchy | 0.2.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| crypto-bigint | 0.5.5 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| crypto-common | 0.1.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| crypto-common | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ctr | 0.9.2 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ctutils | 0.4.9 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| cursor-icon | 1.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR Zlib | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| curve25519-dalek | 4.1.3 | crates.io | filmcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| curve25519-dalek | 5.1.0 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| curve25519-dalek-derive | 0.1.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| daachorse | 3.0.3 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| darling | 0.20.11 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| darling | 0.24.1 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| darling_core | 0.20.11 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| darling_core | 0.24.1 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| darling_macro | 0.20.11 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| darling_macro | 0.24.1 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| dary_heap | 0.3.9 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dashmap | 6.2.1 | crates.io | effectcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| dasp_sample | 0.11.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| data-url | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| der | 0.7.10 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| der | 0.8.3 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| deranged | 0.5.8 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| deranged | 0.5.9 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| derive_builder | 0.20.2 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| derive_builder_core | 0.20.2 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| derive_builder_macro | 0.20.2 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dify | 0.8.0 | crates.io | soundcraft | MIT | permissif | LICENSE.md | licence_et_texte_presents |
| digest | 0.10.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| digest | 0.11.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dirs | 7.0.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dirs-sys | 0.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dispatch | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| dispatch2 | 0.3.1 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| display-info | 0.5.10 | crates.io | filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| displaydoc | 0.2.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dlib | 0.5.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| dlopen2 | 0.9.0 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| document-features | 0.2.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| downcast-rs | 1.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dpi | 0.1.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 AND MIT | permissif | LICENSE, LICENSE-LIBM-MIT | licence_et_texte_presents |
| drm | 0.14.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| drm | 0.15.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| drm-ffi | 0.9.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| drm-fourcc | 2.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| drm-sys | 0.8.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| dunce | 1.0.5 | crates.io | effectcraft, filmcraft, soundcraft | CC0-1.0 OR MIT-0 OR Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| dyn-clone | 1.0.20 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dyn-stack | 0.13.2 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| dyn-stack-macros | 0.1.3 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| dynify | 0.1.2 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| dynify-macros | 0.1.2 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ecdsa | 0.16.9 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ecolor | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| ecolor | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| ecolor | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| ed25519 | 2.2.3 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ed25519 | 3.0.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ed25519-dalek | 2.2.0 | crates.io | filmcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| ed25519-dalek | 3.0.0 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| eframe | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| eframe | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| eframe | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui-wgpu | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui-wgpu | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui-wgpu | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui-winit | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui-winit | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui-winit | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_extras | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_extras | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_glow | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_glow | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_glow | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_kittest | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_kittest | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| egui_kittest | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| either | 1.18.0 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| either | 1.19.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| elliptic-curve | 0.13.8 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| emath | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| emath | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| emath | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| embedded-io | 0.4.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| embedded-io | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| encoding_rs | 0.8.42 | crates.io | effectcraft, filmcraft | (Apache-2.0 OR MIT) AND BSD-3-Clause | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT, LICENSE-WHATWG | licence_et_texte_presents |
| encoding_rs | 0.8.44 | crates.io | soundcraft | (Apache-2.0 OR MIT) AND BSD-3-Clause | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT, LICENSE-WHATWG | licence_et_texte_presents |
| endi | 1.1.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| enum-as-inner | 0.6.1 | crates.io | effectcraft, filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT, copyright.txt | licence_et_texte_presents |
| enum-map | 3.1.0 | crates.io | effectcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| enum-map-derive | 1.0.1 | crates.io | effectcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| enum-primitive-derive | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| enumflags2 | 0.7.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| enumflags2_derive | 0.7.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| epaint | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| epaint | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| epaint | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| epaint_default_fonts | 0.37.0 | git https://github.com/storytold/egui.git@327a96f97134 | filmcraft | (MIT OR Apache-2.0) AND OFL-1.1 AND Ubuntu-font-1.0 | permissif | — | licence_declaree_sans_texte |
| epaint_default_fonts | 0.37.0 | git https://github.com/storytold/egui.git@c4550042e06a | soundcraft | (MIT OR Apache-2.0) AND OFL-1.1 AND Ubuntu-font-1.0 | permissif | — | licence_declaree_sans_texte |
| epaint_default_fonts | 0.37.0 | git https://github.com/storytold/egui.git@dab3e05b3ee4 | effectcraft | (MIT OR Apache-2.0) AND OFL-1.1 AND Ubuntu-font-1.0 | permissif | — | licence_declaree_sans_texte |
| equator | 0.4.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| equator-macro | 0.4.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| equivalent | 1.0.2 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| equivalent | 1.0.3 | crates.io | soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| errno | 0.3.14 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| error-code | 3.4.0 | crates.io | effectcraft, filmcraft, soundcraft | BSL-1.0 | permissif | LICENSE | licence_et_texte_presents |
| esaxx-rs | 0.1.10 | crates.io | effectcraft, filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| euclid | 0.22.14 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| event-listener | 5.4.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| event-listener-strategy | 0.5.4 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| exr | 1.74.2 | crates.io | effectcraft | BSD-3-Clause | permissif | LICENSE.md | licence_et_texte_presents |
| exr | 1.74.3 | crates.io | filmcraft | BSD-3-Clause | permissif | LICENSE.md | licence_et_texte_presents |
| extended | 0.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| fallible-iterator | 0.3.0 | crates.io | soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fallible-streaming-iterator | 0.1.9 | crates.io | soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fancy-regex | 0.17.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| fast-float2 | 0.2.4 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fastrand | 2.5.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fax | 0.2.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| fdeflate | 0.3.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fearless_simd | 0.4.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ff | 0.13.1 | crates.io | filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fiat-crypto | 0.2.9 | crates.io | filmcraft | MIT OR Apache-2.0 OR BSD-1-Clause | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-BSD-1, LICENSE-MIT | licence_et_texte_presents |
| fiat-crypto | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR BSD-1-Clause | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-BSD-1, LICENSE-MIT | licence_et_texte_presents |
| filetime | 0.2.29 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| filmcraft-bitstream | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-cfb | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-codecs | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-color | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-dng | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-frame | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-geom | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-interchange | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-isobmff | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-matroska | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-media | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-project | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| filmcraft-time | 0.21.1 | git https://github.com/storytold/filmcraft@0b5bcb0c6920 | effectcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| find-msvc-tools | 0.1.14 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| find-msvc-tools | 0.1.15 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fixed_decimal | 0.7.3 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| fixedbitset | 0.5.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| flate2 | 1.1.10 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| float-cmp | 0.9.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| float8 | 0.7.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| fmt-derive | 0.1.2 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| fmt-derive-proc | 0.1.2 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| fmv-macos-events | 0.1.0 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fnv | 1.0.7 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 / MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| foldhash | 0.1.5 | crates.io | effectcraft, filmcraft, soundcraft | Zlib | permissif | LICENSE | licence_et_texte_presents |
| foldhash | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | Zlib | permissif | LICENSE | licence_et_texte_presents |
| font-types | 0.12.5 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| font-types | 0.12.7 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fontique | 0.11.1 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| foreign-types | 0.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| foreign-types-macros | 0.2.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| foreign-types-shared | 0.3.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| form_urlencoded | 1.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| fs-set-times | 0.20.3 | crates.io | effectcraft, filmcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| futures | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-channel | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-concurrency | 7.7.1 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-core | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-executor | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-io | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-lite | 2.6.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-THIRD-PARTY | licence_et_texte_presents |
| futures-macro | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-sink | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-task | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| futures-util | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| gbm | 0.18.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gbm-sys | 0.4.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| gemm | 0.19.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gemm-c32 | 0.19.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gemm-c64 | 0.19.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gemm-common | 0.19.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gemm-f16 | 0.19.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gemm-f32 | 0.19.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gemm-f64 | 0.19.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| generic-array | 0.14.7 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| gethostname | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| getopts | 0.2.24 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| getrandom | 0.2.17 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| getrandom | 0.3.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| getrandom | 0.4.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ghash | 0.5.1 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| gif | 0.14.2 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| gl | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| gl_generator | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| glifo | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| glob | 0.3.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| glow | 0.17.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR Zlib | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| glutin | 0.32.3 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| glutin-winit | 0.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| glutin_egl_sys | 0.7.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| glutin_glx_sys | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| glutin_wgl_sys | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| gpu-allocator | 0.28.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| group | 0.13.0 | crates.io | filmcraft | MIT/Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| guillotiere | 0.7.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| half | 2.7.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| harfrust | 0.12.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| harfrust | 0.13.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| hashbrown | 0.14.5 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hashbrown | 0.15.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hashbrown | 0.16.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hashbrown | 0.17.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hashlink | 0.12.3 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hayro-ccitt | 0.3.0 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hayro-jbig2 | 0.3.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hayro-jbig2 | 0.3.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hayro-jpeg2000 | 0.3.5 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hayro-syntax | 0.7.2 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hayro-syntax | 0.7.2 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| heck | 0.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hermit-abi | 0.5.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hex | 0.4.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hkdf | 0.12.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hmac | 0.12.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hmac | 0.13.0 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| http | 1.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| httparse | 1.10.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| hybrid-array | 0.4.15 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| iana-time-zone | 0.1.65 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| iana-time-zone-haiku | 0.1.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| icu_calendar | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_collator | 2.3.1 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_collections | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_datetime | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_decimal | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_locale_core | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_locale_fallback | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_locale_fallback_data | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_normalizer | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_normalizer_data | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_pattern | 0.5.0 | crates.io | effectcraft, filmcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_pattern | 0.5.1 | crates.io | soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_plurals | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_properties | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_properties_data | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_provider | 2.3.1 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_provider_adapters | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_provider_blob | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| icu_time | 2.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| ident_case | 1.0.1 | crates.io | effectcraft, filmcraft | MIT/Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| idna | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| idna_adapter | 1.2.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| image | 0.25.10 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| image-webp | 0.2.4 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| imagesize | 0.15.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| indexmap | 2.14.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| inotify | 0.11.5 | crates.io | effectcraft, filmcraft, soundcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| inotify-sys | 0.1.8 | crates.io | effectcraft, filmcraft, soundcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| inout | 0.1.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| inout | 0.2.6 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| interpolate_name | 0.2.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| intrusive-collections | 0.10.3 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| inventory | 0.3.25 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| io-extras | 0.19.0 | crates.io | effectcraft, filmcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| io-lifetimes | 2.0.4 | crates.io | effectcraft, filmcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| io-lifetimes | 3.0.1 | crates.io | effectcraft, filmcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| ipnet | 2.12.2 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| is-docker | 0.2.0 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| is-wsl | 0.4.0 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| is_terminal_polyfill | 1.70.2 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| itertools | 0.13.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| itertools | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| itertools | 0.15.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| itoa | 1.0.18 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| java-locator | 0.1.9 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| jni | 0.21.1 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| jni | 0.22.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| jni-macros | 0.22.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| jni-min-helper | 0.3.4 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| jni-sys | 0.3.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| jni-sys | 0.4.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| jni-sys-macros | 0.4.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| jobserver | 0.1.35 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| jpeg-encoder | 0.7.1 | crates.io | effectcraft, filmcraft | (MIT OR Apache-2.0) AND IJG | permissif | LICENSE-APACHE, LICENSE-IJG, LICENSE-MIT | licence_et_texte_presents |
| js-sys | 0.3.106 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| keyboard-types | 0.8.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| khronos-egl | 6.0.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| khronos_api | 3.1.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| kittest | 0.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| kqueue | 1.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| kqueue-sys | 1.1.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| kurbo | 0.13.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| lazy_static | 1.5.0 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| lazy_static | 1.5.1 | crates.io | effectcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| leb128fmt | 0.1.0 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| lebe | 0.5.3 | crates.io | effectcraft, filmcraft | BSD-3-Clause | permissif | LICENSE-BSD-3-Clause | licence_et_texte_presents |
| libc | 0.2.189 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| libc | 0.2.191 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| libfuzzer-sys | 0.4.13 | crates.io | effectcraft, filmcraft, soundcraft | (MIT OR Apache-2.0) AND NCSA | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| libloading | 0.7.4 | crates.io | soundcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| libloading | 0.8.9 | crates.io | effectcraft, filmcraft, soundcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| libloading | 0.9.0 | crates.io | soundcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| libm | 0.2.16 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| libredox | 0.1.25 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| libspa | 0.10.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| libspa-sys | 0.10.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| libsqlite3-sys | 0.40.0 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| libwayshot-xcap | 0.3.3 | crates.io | effectcraft, filmcraft, soundcraft | BSD-2-Clause | permissif | — | licence_declaree_sans_texte |
| linebender_resource_handle | 0.1.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| linesweeper | 0.5.0 | git https://github.com/storytold/craft-libs@52b9746cbc2f | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| linesweeper | 0.5.0 | git https://github.com/storytold/craft-libs@a754ce614e68 | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| linesweeper | 0.5.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| linux-raw-sys | 0.12.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| linux-raw-sys | 0.4.15 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| linux-raw-sys | 0.9.4 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| litemap | 0.8.3 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| litrs | 1.0.0 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| litrs | 1.0.1 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| lock_api | 0.4.14 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| log | 0.4.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| lz4_flex | 0.14.0 | crates.io | effectcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| mach2 | 0.6.0 | crates.io | effectcraft, filmcraft, soundcraft | BSD-2-Clause OR MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | licence_et_texte_presents |
| macro_rules_attribute | 0.2.3 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT OR Zlib | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| macro_rules_attribute-proc_macro | 0.2.3 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT OR Zlib | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| matrixmultiply | 0.3.11 | crates.io | effectcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| maybe-owned | 0.3.4 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| maybe-rayon | 0.1.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| md-5 | 0.10.6 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| md-5 | 0.11.0 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| memchr | 2.8.3 | crates.io | effectcraft, filmcraft, soundcraft | Unlicense OR MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| memmap2 | 0.9.11 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| memmap2 | 0.9.12 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| memoffset | 0.9.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| memory-stats | 1.2.0 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| midir | 0.11.1 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| minicov | 0.3.8 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| minimal-lexical | 0.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE.md | licence_et_texte_presents |
| miniz_oxide | 0.8.9 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Zlib OR Apache-2.0 | permissif | LICENSE, LICENSE-APACHE.md, LICENSE-MIT.md, LICENSE-ZLIB.md | licence_et_texte_presents |
| miniz_oxide | 0.9.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Zlib OR Apache-2.0 | permissif | LICENSE, LICENSE-APACHE.md, LICENSE-MIT.md, LICENSE-ZLIB.md | licence_et_texte_presents |
| mio | 1.2.3 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| mio | 1.2.4 | crates.io | effectcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| mio | 1.2.5 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| monostate | 0.1.18 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| monostate-impl | 0.1.18 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| moxcms | 0.8.1 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause OR Apache-2.0 | permissif | LICENSE-APACHE.md, LICENSE.md | licence_et_texte_presents |
| muda | 0.21.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE.spdx | licence_et_texte_presents |
| multiversion | 0.8.1 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| multiversion-macros | 0.8.1 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| multiversion_no_op | 1.0.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| naga | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| naga-types | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| ndarray | 0.17.2 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ndk | 0.9.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| ndk-context | 0.1.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| ndk-sys | 0.6.0+11769913 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| new_debug_unreachable | 1.0.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| nix | 0.31.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| no_std_io2 | 0.9.4 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| nohash-hasher | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| nom | 7.1.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| nom | 8.0.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| noop_proc_macro | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| notify | 9.0.0 | crates.io | effectcraft, filmcraft, soundcraft | CC0-1.0 | permissif | LICENSE-CC0 | licence_et_texte_presents |
| notify-types | 2.3.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ntapi | 0.4.3 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| nu-ansi-term | 0.50.3 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| num-bigint | 0.4.8 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-bigint | 0.5.1 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-bigint-dig | 0.8.6 | crates.io | filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-complex | 0.4.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-conv | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| num-derive | 0.4.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-integer | 0.1.47 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-iter | 0.1.46 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-rational | 0.4.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num-traits | 0.2.19 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num_cpus | 1.17.0 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| num_enum | 0.7.6 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause OR MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | licence_et_texte_presents |
| num_enum_derive | 0.7.6 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause OR MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | licence_et_texte_presents |
| num_threads | 0.1.7 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| objc-sys | 0.3.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2 | 0.5.2 | crates.io | effectcraft, filmcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2 | 0.5.3 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| objc2 | 0.6.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-app-kit | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-app-kit | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-audio-toolbox | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-av-foundation | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-avf-audio | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-cloud-kit | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-cloud-kit | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-contacts | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-audio | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-audio-types | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-data | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-data | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-foundation | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-graphics | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-image | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-image | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-location | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-media | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-services | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-text | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-core-video | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-encode | 4.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-foundation | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-foundation | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-image-io | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-io-kit | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-io-surface | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-link-presentation | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-media-toolbox | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-metal | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-metal | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-quartz-core | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-quartz-core | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-symbols | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-ui-kit | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-ui-kit | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| objc2-uniform-type-identifiers | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-uniform-type-identifiers | 0.3.2 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| objc2-user-notifications | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| objc2-video-toolbox | 0.3.2 | crates.io | filmcraft | Zlib OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| once_cell | 1.21.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| once_cell_polyfill | 1.70.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| oneshot | 0.2.1 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| oorandom | 11.1.5 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| opaque-debug | 0.3.1 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| open | 5.4.5 | crates.io | soundcraft | MIT | permissif | LICENSE.md | licence_et_texte_presents |
| openssl-probe | 0.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| option-ext | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE.txt | licence_et_texte_presents |
| orbclient | 0.3.55 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| ordered-float | 5.5.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| ordered-float | 5.5.1 | crates.io | soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| ordered-stream | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| os_pipe | 1.2.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| p256 | 0.13.2 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| p384 | 0.13.1 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| parking | 2.2.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-THIRD-PARTY | licence_et_texte_presents |
| parking_lot | 0.12.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| parking_lot_core | 0.9.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| parlance | 0.1.1 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| paste | 1.0.15 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pastey | 0.1.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pastey | 0.2.3 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pdf-writer | 0.15.0 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pem-rfc7468 | 0.7.0 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pem-rfc7468 | 1.0.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| peniko | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| percent-encoding | 2.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| petgraph | 0.8.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| phf | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| phf_generator | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| phf_macros | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| phf_shared | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| pico-args | 0.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| pin-project | 1.1.13 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pin-project-internal | 1.1.13 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pin-project-lite | 0.2.17 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| piper | 0.2.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pipewire | 0.10.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| pipewire-sys | 0.10.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| pkcs1 | 0.7.5 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pkcs5 | 0.7.1 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pkcs8 | 0.10.2 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pkcs8 | 0.11.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pkg-config | 0.3.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| plain | 0.2.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| plist | 1.10.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENCE | licence_et_texte_presents |
| png | 0.17.16 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| png | 0.18.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| polling | 3.11.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pollster | 0.4.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0/MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pollster | 1.0.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0/MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| poly1305 | 0.8.0 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| polycool | 0.4.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| polyval | 0.6.2 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| portable-atomic | 1.15.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| portable-atomic-util | 0.2.8 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| postcard | 1.1.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| potential_utf | 0.1.6 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| powerfmt | 0.2.0 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| powerfmt | 0.2.1 | crates.io | filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| ppv-lite86 | 0.2.21 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| presser | 0.3.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| prettyplease | 0.2.37 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| primal-check | 0.3.4 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| primeorder | 0.13.6 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| proc-macro-crate | 3.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| proc-macro-error | 1.0.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| proc-macro-error-attr | 1.0.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| proc-macro2 | 1.0.107 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| process_path | 0.1.4 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| profiling | 1.0.18 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| profiling-procmacros | 1.0.18 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| proptest | 1.12.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| pulp | 0.22.3 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| pulp-wasm-simd-flag | 0.1.1 | crates.io | effectcraft, filmcraft | MIT | permissif | — | licence_declaree_sans_texte |
| pulseaudio | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.md | licence_et_texte_presents |
| pxfm | 0.1.30 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause OR Apache-2.0 | permissif | LICENSE-APACHE.md, LICENSE.md | licence_et_texte_presents |
| qoi | 0.4.1 | crates.io | effectcraft, filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| quick-error | 1.2.3 | crates.io | filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| quick-error | 2.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| quick-xml | 0.41.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT.md | licence_et_texte_presents |
| quick-xml | 0.42.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT.md | licence_et_texte_presents |
| quote | 1.0.47 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| r-efi | 5.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR LGPL-2.1-or-later | alternative_copyleft_non_choisie | — | choix_permissif_a_documenter |
| r-efi | 6.0.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR LGPL-2.1-or-later | alternative_copyleft_non_choisie | — | choix_permissif_a_documenter |
| rand | 0.10.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand | 0.8.8 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand | 0.9.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand_chacha | 0.3.1 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand_chacha | 0.9.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand_core | 0.10.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand_core | 0.6.4 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand_core | 0.9.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand_distr | 0.5.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rand_xorshift | 0.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| range-alloc | 0.1.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| rav1e | 0.8.1 | crates.io | effectcraft, filmcraft, soundcraft | BSD-2-Clause | permissif | LICENSE | licence_et_texte_presents |
| raw-cpuid | 11.6.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE.md | licence_et_texte_presents |
| raw-window-handle | 0.6.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR Zlib | permissif | LICENSE-APACHE.md, LICENSE-MIT.md, LICENSE-ZLIB.md | licence_et_texte_presents |
| raw-window-metal | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rawpointer | 0.2.1 | crates.io | effectcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rayon | 1.12.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rayon-cond | 0.4.0 | crates.io | effectcraft, filmcraft | Apache-2.0/MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rayon-core | 1.13.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| read-fonts | 0.41.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| read-fonts | 0.43.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| read-fonts | 0.44.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| reborrow | 0.5.5 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| redox_syscall | 0.4.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| redox_syscall | 0.5.18 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| redox_syscall | 0.9.4 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| redox_syscall | 0.9.5 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| redox_users | 0.5.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| ref-cast | 1.0.27 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ref-cast-impl | 1.0.27 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| regex | 1.13.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| regex-automata | 0.4.18 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| regex-lite | 0.1.9 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| regex-syntax | 0.8.11 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| regress | 0.12.0 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| renderdoc-sys | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| resvg | 0.48.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rfc6979 | 0.4.0 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rfd | 0.17.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| rfd | 0.18.0 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| rgb | 0.8.53 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| ring | 0.17.14 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 AND ISC | permissif | LICENSE, LICENSE-BoringSSL, LICENSE-other-bits | licence_et_texte_presents |
| rmcp | 3.6.0 | crates.io | filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| rmcp-macros | 3.7.0 | crates.io | filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| roff | 1.1.1 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| roxmltree | 0.21.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rsa | 0.9.10 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rsqlite-vfs | 0.2.0 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| rusqlite | 0.43.0 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| rustc-hash | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0/MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rustc-hash | 2.1.3 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rustc_version | 0.4.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rustfft | 6.4.1 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rustix | 0.38.44 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| rustix | 1.1.6 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| rustix-linux-procfs | 0.1.1 | crates.io | effectcraft, filmcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| rustls | 0.23.46 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR ISC OR MIT | permissif | LICENSE-APACHE, LICENSE-ISC, LICENSE-MIT | licence_et_texte_presents |
| rustls-native-certs | 0.8.4 | crates.io | filmcraft | Apache-2.0 OR ISC OR MIT | permissif | LICENSE, LICENSE-APACHE, LICENSE-ISC, LICENSE-MIT | licence_et_texte_presents |
| rustls-native-certs | 0.8.5 | crates.io | effectcraft, soundcraft | Apache-2.0 OR ISC OR MIT | permissif | LICENSE, LICENSE-APACHE, LICENSE-ISC, LICENSE-MIT | licence_et_texte_presents |
| rustls-pki-types | 1.15.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rustls-platform-verifier | 0.7.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rustls-platform-verifier-android | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| rustls-rustcrypto | 0.0.2-alpha | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rustls-webpki | 0.102.8 | crates.io | filmcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| rustls-webpki | 0.103.15 | crates.io | filmcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| rustls-webpki | 0.103.16 | crates.io | effectcraft, soundcraft | ISC | permissif | LICENSE | licence_et_texte_presents |
| rustversion | 1.0.23 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| rusty-fork | 0.3.1 | crates.io | filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ruzstd | 0.9.1 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| ryu | 1.0.23 | crates.io | effectcraft, filmcraft | Apache-2.0 OR BSL-1.0 | permissif | LICENSE-APACHE, LICENSE-BOOST | licence_et_texte_presents |
| ryu-js | 1.0.3 | crates.io | effectcraft | Apache-2.0 OR BSL-1.0 | permissif | LICENSE-APACHE, LICENSE-BOOST | licence_et_texte_presents |
| safetensors | 0.8.0 | crates.io | effectcraft, filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| same-file | 1.0.6 | crates.io | effectcraft, filmcraft, soundcraft | Unlicense/MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| schannel | 0.1.29 | crates.io | filmcraft | MIT | permissif | LICENSE.md | licence_et_texte_presents |
| schannel | 0.1.30 | crates.io | effectcraft, soundcraft | — | sans_expression | — | source_absente_locale |
| schemars | 1.2.3 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| schemars_derive | 1.2.3 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| scoped-tls | 1.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| scopeguard | 1.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| sctk-adwaita | 0.10.1 | crates.io | effectcraft, soundcraft | — | sans_expression | — | source_absente_locale |
| sec1 | 0.7.3 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| security-framework | 3.7.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| security-framework-sys | 2.17.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| self_cell | 1.3.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR GPL-2.0-only | alternative_copyleft_non_choisie | LICENSE-APACHE, LICENSE-GPLv2 | choix_permissif_a_documenter |
| semver | 1.0.28 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| send_wrapper | 0.6.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE.txt, LICENSE-MIT.txt | licence_et_texte_presents |
| seq-macro | 0.3.6 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| serde | 1.0.229 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| serde_core | 1.0.229 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| serde_derive | 1.0.229 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| serde_derive_internals | 0.30.0 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| serde_json | 1.0.154 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| serde_repr | 0.1.21 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| serde_spanned | 1.1.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| sha1 | 0.11.0 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| sha1_smol | 1.0.1 | crates.io | soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| sha2 | 0.10.9 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| sha2 | 0.11.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| shlex | 1.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| shlex | 2.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| signal-hook-registry | 1.4.8 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| signature | 2.2.0 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| signature | 3.0.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| simd-adler32 | 0.3.10 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.md | licence_et_texte_presents |
| simd_cesu8 | 1.2.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| simd_helpers | 0.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | — | licence_declaree_sans_texte |
| simdutf8 | 0.1.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| simplecss | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| siphasher | 1.0.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYING, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| skrifa | 0.44.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| skrifa | 0.47.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| slab | 0.4.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| slotmap | 1.1.1 | crates.io | effectcraft, filmcraft, soundcraft | Zlib | permissif | LICENSE | licence_et_texte_presents |
| small_btree | 0.1.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| smallvec | 1.16.2 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| smallvec | 1.16.4 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| smithay-client-toolkit | 0.19.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| smithay-client-toolkit | 0.20.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| smithay-clipboard | 0.7.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| smol_str | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| socket2 | 0.6.5 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| spin | 0.9.9 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| spirv | 0.4.0+sdk-1.4.341.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| spki | 0.7.3 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| spki | 0.8.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| spm_precompiled | 0.1.4 | crates.io | effectcraft, filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| sqlite-wasm-rs | 0.6.3 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| stable_deref_trait | 1.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| static_assertions | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| strength_reduce | 0.2.4 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| strict-num | 0.1.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| string-interner | 0.19.0 | crates.io | effectcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| stringprep | 0.1.5 | crates.io | effectcraft, filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| strsim | 0.11.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| strum | 0.28.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| strum_macros | 0.28.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| subtle | 2.6.1 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| svgtypes | 0.16.2 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| symphonia | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-bundle-flac | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-bundle-flac | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-bundle-mp3 | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-bundle-mp3 | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-codec-aac | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-codec-aac | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-codec-adpcm | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-codec-alac | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-codec-alac | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-codec-pcm | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-codec-pcm | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-codec-vorbis | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-codec-vorbis | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-common | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-core | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-core | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-format-caf | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-format-isomp4 | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-format-isomp4 | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-format-mkv | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-format-ogg | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-format-ogg | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-format-riff | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-format-riff | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-metadata | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| symphonia-metadata | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MPL-2.0 | exception_nommee | LICENSE | licence_et_texte_presents |
| symphonia-utils-xiph | 0.5.5 | crates.io | effectcraft, filmcraft | MPL-2.0 | exception_nommee | — | licence_declaree_sans_texte |
| syn | 1.0.109 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| syn | 2.0.119 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| syn | 3.0.6 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| syn | 3.0.9 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| synstructure | 0.14.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| sys-locale | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| sysctl | 0.6.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| sysinfo | 0.37.2 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| sysinfo | 0.39.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| system-deps | 7.0.8 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| tag_ptr | 0.1.0 | crates.io | effectcraft | Unlicense OR MIT | permissif | — | licence_declaree_sans_texte |
| tap | 1.0.1 | crates.io | effectcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| tar | 0.4.46 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| target-features | 0.1.6 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| target-lexicon | 0.13.5 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception | permissif | LICENSE | licence_et_texte_presents |
| tempfile | 3.27.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| termcolor | 1.4.1 | crates.io | effectcraft, filmcraft, soundcraft | Unlicense OR MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| thin-vec | 0.2.20 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| thiserror | 1.0.69 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| thiserror | 2.0.21 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| thiserror-impl | 1.0.69 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| thiserror-impl | 2.0.21 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| tiff | 0.11.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| time | 0.3.55 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| time-core | 0.1.9 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| time-macros | 0.2.32 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-Apache, LICENSE-MIT | licence_et_texte_presents |
| tiny-skia | 0.11.4 | crates.io | effectcraft, soundcraft | — | sans_expression | — | source_absente_locale |
| tiny-skia | 0.12.0 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| tiny-skia-path | 0.11.4 | crates.io | effectcraft, soundcraft | — | sans_expression | — | source_absente_locale |
| tiny-skia-path | 0.12.0 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| tinystr | 0.8.4 | crates.io | effectcraft, filmcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| tinystr | 0.8.5 | crates.io | soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| tinyvec | 1.13.3 | crates.io | effectcraft, filmcraft | Zlib OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE.md, LICENSE-MIT.md, LICENSE-ZLIB.md | licence_et_texte_presents |
| tokenizers | 0.23.2 | crates.io | effectcraft, filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| tokio | 1.53.1 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| tokio | 1.54.1 | crates.io | filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| tokio-macros | 2.7.2 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| tokio-util | 0.7.19 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| toml | 1.1.8+spec-1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| toml_datetime | 1.1.2+spec-1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| toml_edit | 0.25.15+spec-1.1.0 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| toml_edit | 0.25.17+spec-1.1.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| toml_parser | 1.1.5+spec-1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| toml_writer | 1.1.3+spec-1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| tracing | 0.1.44 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| tracing-attributes | 0.1.31 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| tracing-core | 0.1.36 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| transpose | 0.2.3 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| tree_magic_mini | 3.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| type-map | 0.5.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| typed-path | 0.13.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| typeid | 1.0.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| typenum | 1.20.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| uds_windows | 1.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| unarray | 0.1.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode-bidi | 0.3.18 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode-bidi-mirroring | 0.4.0 | crates.io | filmcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode-general-category | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| unicode-ident | 1.0.26 | crates.io | effectcraft, filmcraft | (MIT OR Apache-2.0) AND Unicode-3.0 | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-UNICODE | licence_et_texte_presents |
| unicode-ident | 1.0.27 | crates.io | soundcraft | (MIT OR Apache-2.0) AND Unicode-3.0 | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-UNICODE | licence_et_texte_presents |
| unicode-linebreak | 0.1.5 | crates.io | effectcraft, filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| unicode-normalization | 0.1.25 | crates.io | effectcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode-normalization | 0.1.26 | crates.io | filmcraft | (MIT OR Apache-2.0) AND Unicode-3.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT, LICENSE-UNICODE | licence_et_texte_presents |
| unicode-normalization-alignments | 0.1.12 | crates.io | effectcraft, filmcraft | MIT/Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode-properties | 0.1.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode-segmentation | 1.13.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode-width | 0.2.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| unicode_categories | 0.1.1 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| universal-hash | 0.5.1 | crates.io | filmcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| untrusted | 0.9.0 | crates.io | effectcraft, filmcraft, soundcraft | ISC | permissif | LICENSE.txt | licence_et_texte_presents |
| ureq | 3.5.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| ureq-proto | 0.6.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE.txt, LICENSE-MIT.txt | licence_et_texte_presents |
| url | 2.5.8 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| usvg | 0.48.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| utf16_iter | 1.0.5 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| utf8-zero | 0.8.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| utf8_iter | 1.0.4 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| utf8parse | 0.2.2 | crates.io | soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| uuid | 1.26.1 | crates.io | effectcraft, filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| uuid | 1.29.0 | crates.io | soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| v_frame | 0.3.9 | crates.io | effectcraft, filmcraft, soundcraft | BSD-2-Clause | permissif | LICENSE | licence_et_texte_presents |
| vcpkg | 0.2.15 | crates.io | soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| vello_common | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| vello_cpu | 0.2.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| verifysign | 1.0.1 | crates.io | effectcraft, filmcraft, soundcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| version-compare | 0.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| version_check | 0.9.5 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| vst3 | 0.3.0 | crates.io | soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| wait-timeout | 0.2.1 | crates.io | filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| walkdir | 2.5.0 | crates.io | effectcraft, filmcraft, soundcraft | Unlicense/MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| wasi | 0.11.1+wasi-snapshot-preview1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| wasip2 | 1.0.4+wasi-0.2.12 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| wasm-bindgen | 0.2.129 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| wasm-bindgen-futures | 0.4.79 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| wasm-bindgen-macro | 0.2.129 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| wasm-bindgen-macro-support | 0.2.129 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| wasm-bindgen-shared | 0.2.129 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| wasm-bindgen-test | 0.3.79 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| wasm-bindgen-test-macro | 0.3.79 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| wasm-bindgen-test-shared | 0.2.129 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| wasm-encoder | 0.261.0 | crates.io | effectcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| wasmi | 2.0.0 | crates.io | effectcraft | MIT/Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| wasmi_collections | 2.0.0 | crates.io | effectcraft | MIT/Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| wasmi_core | 2.0.0 | crates.io | effectcraft | MIT/Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| wasmi_ir | 2.0.0 | crates.io | effectcraft | MIT/Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| wasmparser | 0.228.0 | crates.io | effectcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | — | licence_declaree_sans_texte |
| wasmparser | 0.261.0 | crates.io | effectcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| wast | 261.0.0 | crates.io | effectcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| wat | 1.261.0 | crates.io | effectcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| wayland-backend | 0.3.17 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-client | 0.31.15 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-csd-frame | 0.3.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| wayland-cursor | 0.31.14 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-protocols | 0.32.13 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-protocols-experimental | 20250721.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-protocols-misc | 0.3.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-protocols-wlr | 0.3.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-scanner | 0.31.11 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-server | 0.31.14 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| wayland-sys | 0.31.11 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.txt | licence_et_texte_presents |
| web-sys | 0.3.106 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| web-time | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| webbrowser | 1.2.4 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| webbrowser | 1.2.5 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| webpki-root-certs | 1.0.11 | crates.io | effectcraft, soundcraft | — | sans_expression | — | source_absente_locale |
| webpki-root-certs | 1.0.9 | crates.io | filmcraft | CDLA-Permissive-2.0 | permissif | LICENSE | licence_et_texte_presents |
| webpki-roots | 1.0.12 | crates.io | filmcraft | CDLA-Permissive-2.0 | permissif | LICENSE | licence_et_texte_presents |
| weezl | 0.1.12 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| wgpu | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-core | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-core-deps-apple | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-core-deps-emscripten | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-core-deps-wasm | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-core-deps-windows-linux-android | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-hal | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-naga-bridge | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| wgpu-types | 30.0.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE.APACHE, LICENSE.MIT | licence_et_texte_presents |
| widestring | 1.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| winapi | 0.3.9 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| winapi-i686-pc-windows-gnu | 0.4.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| winapi-util | 0.1.11 | crates.io | effectcraft, filmcraft, soundcraft | Unlicense OR MIT | permissif | COPYING, LICENSE-MIT | licence_et_texte_presents |
| winapi-x86_64-pc-windows-gnu | 0.4.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT/Apache-2.0 | permissif | — | licence_declaree_sans_texte |
| windows | 0.61.3 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows | 0.62.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-collections | 0.2.0 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-collections | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-core | 0.61.2 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-core | 0.62.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-future | 0.2.1 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-future | 0.3.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-implement | 0.60.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-interface | 0.59.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-link | 0.1.3 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-link | 0.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-numerics | 0.2.0 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-numerics | 0.3.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-registry | 0.6.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-result | 0.3.4 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-result | 0.4.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-strings | 0.4.2 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-strings | 0.5.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-sys | 0.45.0 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows-sys | 0.52.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-sys | 0.59.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-sys | 0.61.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-targets | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows-targets | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows-threading | 0.1.0 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| windows-threading | 0.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_aarch64_gnullvm | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows_aarch64_gnullvm | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_aarch64_msvc | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows_aarch64_msvc | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_i686_gnu | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows_i686_gnu | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_i686_gnullvm | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_i686_msvc | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows_i686_msvc | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_x86_64_gnu | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows_x86_64_gnu | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_x86_64_gnullvm | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows_x86_64_gnullvm | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| windows_x86_64_msvc | 0.42.2 | crates.io | soundcraft | — | sans_expression | — | source_absente_locale |
| windows_x86_64_msvc | 0.52.6 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | license-apache-2.0, license-mit | licence_et_texte_presents |
| winit | 0.30.13 | git https://github.com/storytold/winit.git@3fd7ae64762f | soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| winit | 0.30.13 | git https://github.com/storytold/winit.git@60d49bec0ab2 | effectcraft, filmcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| winnow | 1.0.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| winprint | 0.2.1 | git https://github.com/storytold/winprint.rs@08c5460c2874 | filmcraft | BSD-3-Clause | permissif | LICENSE.md | licence_et_texte_presents |
| winreg | 0.55.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| winresource | 0.1.34 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| winsafe | 0.0.29 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE.md | licence_et_texte_presents |
| winx | 0.36.4 | crates.io | filmcraft | Apache-2.0 WITH LLVM-exception | permissif | LICENSE | licence_et_texte_presents |
| winx | 0.36.5 | crates.io | effectcraft | — | sans_expression | — | source_absente_locale |
| wit-bindgen | 0.57.1 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-Apache-2.0_WITH_LLVM-exception, LICENSE-MIT | licence_et_texte_presents |
| wl-clipboard-rs | 0.9.4 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| write16 | 1.0.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | COPYRIGHT, LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| writeable | 0.6.4 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| wuff | 0.2.10 | crates.io | filmcraft | MIT | permissif | — | licence_declaree_sans_texte |
| x11-dl | 2.21.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| x11rb | 0.13.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| x11rb-protocol | 0.13.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| x25519-dalek | 2.0.1 | crates.io | filmcraft | BSD-3-Clause | permissif | LICENSE | licence_et_texte_presents |
| xcap | 0.9.8 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 | permissif | LICENSE | licence_et_texte_presents |
| xcb | 1.7.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| xcursor | 0.3.11 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| xkbcommon-dl | 0.4.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| xkeysym | 0.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR Zlib | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| xml | 1.4.0 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| xml-rs | 0.8.29 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| xxhash-rust | 0.8.21 | crates.io | effectcraft, filmcraft, soundcraft | BSL-1.0 | permissif | LICENSE | licence_et_texte_presents |
| y4m | 0.8.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| yeslogic-fontconfig-sys | 6.0.1 | crates.io | filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| yoke | 0.8.3 | crates.io | effectcraft, filmcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| yoke | 0.8.4 | crates.io | soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| yoke-derive | 0.8.4 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zbus | 5.19.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zbus-lockstep | 0.5.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| zbus-lockstep-macros | 0.5.2 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| zbus_macros | 5.19.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zbus_names | 4.3.4 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zbus_names | 4.3.5 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zbus_xml | 5.2.1 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zcheapstr | 1.1.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zerocopy | 0.8.59 | crates.io | effectcraft, filmcraft | BSD-2-Clause OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | licence_et_texte_presents |
| zerocopy | 0.8.63 | crates.io | soundcraft | BSD-2-Clause OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | licence_et_texte_presents |
| zerocopy-derive | 0.8.59 | crates.io | effectcraft, filmcraft | BSD-2-Clause OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | licence_et_texte_presents |
| zerocopy-derive | 0.8.63 | crates.io | soundcraft | BSD-2-Clause OR Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-BSD, LICENSE-MIT | licence_et_texte_presents |
| zerofrom | 0.1.8 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zerofrom-derive | 0.1.8 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zeroize | 1.9.0 | crates.io | filmcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| zeroize | 1.9.1 | crates.io | effectcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| zeroize_derive | 1.5.0 | crates.io | effectcraft, filmcraft, soundcraft | Apache-2.0 OR MIT | permissif | LICENSE-APACHE, LICENSE-MIT | licence_et_texte_presents |
| zerotrie | 0.2.5 | crates.io | effectcraft, filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zerovec | 0.11.8 | crates.io | effectcraft, filmcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zerovec | 0.11.9 | crates.io | soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zerovec-derive | 0.11.6 | crates.io | effectcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zerovec-derive | 0.11.7 | crates.io | filmcraft, soundcraft | Unicode-3.0 | permissif | LICENSE | licence_et_texte_presents |
| zip | 9.8.2 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zip | 9.9.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zlib-rs | 0.6.8 | crates.io | effectcraft, filmcraft, soundcraft | Zlib | permissif | LICENSE | licence_et_texte_presents |
| zmij | 1.0.23 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE-MIT | licence_et_texte_presents |
| zune-core | 0.5.3 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR Zlib | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| zune-inflate | 0.2.54 | crates.io | effectcraft, filmcraft | MIT OR Apache-2.0 OR Zlib | permissif | — | licence_declaree_sans_texte |
| zune-jpeg | 0.5.15 | crates.io | effectcraft, filmcraft, soundcraft | MIT OR Apache-2.0 OR Zlib | permissif | LICENSE-APACHE, LICENSE-MIT, LICENSE-ZLIB | licence_et_texte_presents |
| zvariant | 5.15.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zvariant | 5.15.1 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zvariant_derive | 5.15.0 | crates.io | effectcraft, filmcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zvariant_derive | 5.15.1 | crates.io | soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |
| zvariant_utils | 4.2.0 | crates.io | effectcraft, filmcraft, soundcraft | MIT | permissif | LICENSE | licence_et_texte_presents |

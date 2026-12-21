# P1 — Licence / notices : inventaire par crate, THIRD-PARTY installeurs, metainfo honnête

Zone exclusive de cette tâche : ce document +
`yourcut/catalogue/p1_licence/` (logique pure, collecte locale lecture
seule, tests purs, inventaire généré). **`packaging/` n'a pas été
touché** (lecture seule pour l'audit), ni `LICENSE`, `NOTICE`,
`LICENSES/`, `THIRD-PARTY.md` (déjà modifiés par d'autres équipes dans
l'arbre de travail). Aucun commit.

## 1. Constat de départ (vérifié 2026-12-21, arbre de travail)

Le gros du travail licence existe déjà, non commité : licence YourCut
v1.1 avec carve-out Craft, `NOTICE` composite, `LICENSES/` (Apache-2.0,
3× MIT Craft, 5× OFL, notices/attributions Craft),
`THIRD-PARTY.md` généré par `scripts/licences.sh --inventory-only`
(2 773 lignes externes = somme des 3 locks, doublons inter-apps
compris), `deny.toml` par app (allow-list permissive + exceptions
MPL-2.0 nommées), bundle licence dans les scripts d'installeurs,
metainfo alpha honnête. Les trous restants, que cette tâche mesure :

1. **Pas d'inventaire notices par crate** : `THIRD-PARTY.md` liste
   noms/versions/sources, sans licence déclarée ni présence du texte
   de notice par paquet (il le dit lui-même : « type `cargo about`
   restent à générer »).
2. **Notice craft-libs absente de `LICENSES/`** alors que 247 lignes
   de lock (110+82+55, 3 révisions) en dépendent — trou déjà documenté
   dans `LICENSES/README.md` et `NOTICE`, toujours ouvert.
3. **Preuves artefact absentes** : présence dans un script ≠ présence
   dans l'installeur publié ; nfpm n'a pas de script de stage.
4. **`project_license` metainfo = résumé** assumé en commentaire, mais
   rien ne vérifiait mécaniquement que la description divulgue ce que
   l'expression omet.

## 2. Livré dans la zone

- `yourcut/catalogue/p1_licence/licence.py` — logique pure, aucune E/S :
  parseurs `Cargo.lock` / `Cargo.toml` (héritage
  `license.workspace = true` jamais deviné) / exceptions `deny.toml`,
  fusion dédupliquée des 3 locks (preuve contradictoire = refus),
  classification SPDX prudente (permissif / exception nommée /
  alternative copyleft non choisie / copyleft imposé / inconnu,
  fail-closed), statuts de notice par crate, audit bundle installeurs
  (mention en commentaire ≠ action de copie), audit d'honnêteté
  metainfo, rendu Markdown déterministe de l'inventaire.
- `yourcut/catalogue/p1_licence/collect.py` — collecte **locale et
  hors-ligne** : locks du dépôt + sources épinglées déjà présentes
  dans le cache Cargo (`~/.cargo/registry/src`,
  `~/.cargo/git/checkouts`). Lecture seule du dépôt ; écriture
  refusée hors `yourcut/catalogue/p1_licence/` (prouvé : `--markdown
  packaging/evil.md` → refus, exit 2, rien écrit).
- `yourcut/catalogue/p1_licence/inventaire-notices.md` — inventaire
  généré par crate (1 384 lignes), limites en tête du fichier.
- `yourcut/catalogue/p1_licence/test_licence.py` — **21 tests purs,
  verts** (`python3 -m unittest yourcut.catalogue.p1_licence.test_licence`).

Régénérer : `python3 -m yourcut.catalogue.p1_licence.collect --repo .
--markdown yourcut/catalogue/p1_licence/inventaire-notices.md`
(~1 min : indexation du cache Cargo local).

## 3. Inventaire notices par crate — chiffres mesurés

1 361 crates externes uniques (dédupliqués sur les 3 locks ; 86
crates workspace local exclus ; 171 noms en plusieurs versions ;
1 062 crates.io + 299 git storytold épinglés). Le lock couvre toutes
cibles/features/dev/build : sur-ensemble d'un binaire, pas son contenu.

| Statut | Crates | Sens honnête |
|---|---:|---|
| `licence_et_texte_presents` | 893 | expression déclarée permissive/exception **et** ≥1 fichier LICENSE/NOTICE dans la source épinglée |
| `licence_declaree_sans_texte` | 398 | expression déclarée, aucun texte dans le dossier du crate |
| `choix_permissif_a_documenter` | 3 | branche permissive utilisable, alternative copyleft à écarter explicitement |
| `source_absente_locale` | 67 | source non récupérée dans le cache local : licence **non vérifiée**, jamais devinée |

Classes : 1 260 permissives, 31 exceptions nommées, 3 alternatives
copyleft, 67 sans expression, **0 copyleft imposé, 0 inconnue** parmi
les sources retrouvées.

Détail des écarts :

- **398 sans texte dans le crate** : 235 craft-libs + 32 egui + 13
  filmcraft (git) relèvent des LICENSE/NOTICE à la **racine** de leur
  workspace amont — présents aux révisions épinglées dans le cache,
  mais **non reproduits dans `LICENSES/`** pour craft-libs et les
  forks egui/cpal/winit/winprint/craft-ai-integrations (seules les
  notices des 3 apps Craft y sont). Les 118 autres (116 crates.io,
  1 cpal `asio-sys`, 1 craft-ai-integrations) n'embarquent pas de
  fichier licence dans leur dossier : c'est le
  cas typique que `cargo about` résout en générant le texte depuis
  l'expression SPDX + copyright des auteurs.
- **31 exceptions MPL-2.0** : famille symphonia (0.5.5 et 0.6.1),
  `option-ext`, `colored` 2.2.0 (soundcraft) — toutes couvertes par
  une exception nommée dans au moins un `deny.toml`. `webpki-roots` /
  `webpki-root-certs` déclarent CDLA-Permissive-2.0 dans les versions
  retrouvées (l'exception MPL des deny.toml reste en réserve).
- **3 choix permissifs à documenter** : `r-efi` 5.3.0 et 6.0.0
  (`MIT OR Apache-2.0 OR LGPL-2.1-or-later`), `self_cell` 1.3.0
  (`Apache-2.0 OR GPL-2.0-only`). YourCut les utilise sous la branche
  permissive : à écrire noir sur blanc (THIRD-PARTY ou deny.toml),
  sinon un auditeur lira « GPL dans le produit ».
- **67 sources absentes** : surtout Windows/autres plateformes et dev
  (`windows-*`, `objc2*`, `wasm-bindgen-test*`, `tokio` 1.53.1…) non
  téléchargées sur cette machine Linux. Un `cargo fetch` complet ou
  `cargo deny` en CI les couvrira ; ici elles restent non vérifiées.
- **craft-libs** : la NOTICE amont est **identique aux 3 révisions
  épinglées** (46 793 octets, sha256
  `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54`),
  de même `LICENSE-MIT` (sha256 `2f42c0ca…`, **différent** du
  `LICENSES/MIT-filmcraft.txt` : ligne de copyright propre) et
  `LICENSE-APACHE` (sha256 `0d542e0c…`, identique à
  `LICENSES/Apache-2.0.txt`). Elle révèle aussi du matériel tiers
  hors lock (ex. pont DWG `acadrust` MPL-2.0, absent des 3 locks :
  non embarqué à ce jour, à re-vérifier si la feature s'active) et un
  dossier `licenses/` amont (thèmes, polices de test, hayro, IJG…).
  **Action coordinateur** (hors zone) : copier tels quels NOTICE +
  LICENSE-MIT craft-libs dans `LICENSES/craft/`, vérifier par les
  hash ci-dessus, mettre à jour `LICENSES/README.md` + `NOTICE`
  (retirer le « trou connu »), décider du sort de `licenses/`.

Ce que l'inventaire ne prouve toujours pas : ni avis juridique, ni
que le texte présent couvre chaque fichier du crate, ni un
`cargo deny check licenses sources` vert (cargo-deny absent du PATH
par défaut, non lancé ici), ni le contenu d'un binaire donné.

## 4. THIRD-PARTY dans les installeurs — audit lecture seule

Bundle attendu partout : `LICENSE + NOTICE + THIRD-PARTY.md +
LICENSES/` lisible hors-ligne après installation.

| Canal | Verdict audit | Preuve |
|---|---|---|
| Linux tarball (`scripts/stage-linux-tarball.sh`) | `bundle_embarque_par_script` | lignes `cp` du bundle + refus si manquant/symlink |
| Flatpak (`packaging/flatpak/*.yml`) | `bundle_embarque_par_script` | 4 `install`/`cp` vers `/app/share/doc/yourcut/` |
| macOS DMG (`packaging/macos/build-dmg.sh`) | `bundle_embarque_par_script` | copie vers `YourCut.app/Contents/Resources/` |
| Windows MSI (`build-installer.ps1` + `yourcut.wxs`) | `bundle_embarque_par_script` | staging + fragment WiX généré LICENSES/ récursif |
| Linux deb/rpm (`packaging/linux/nfpm.yaml`) | **`contrat_seulement`** | manifeste seul, aucun script de stage : le layout `usr/share/doc/yourcut/` est un contrat, pas un embarquement |

Reste à prouver par canal, à chaque release : le **listing réel de
l'artefact publié** (tar/DMG/MSI/deb) contenant le bundle, et pour
nfpm l'existence même du stage. `packaging/validate.py` refuse déjà
un script sans le bundle ; brancher `audit_installers` dedans (ou en
CI) ajouterait la distinction action vs commentaire — décision
coordinateur, `packaging/` hors zone ici.

## 5. Metainfo honnête — verdict

`packaging/linux/io.github.deathminecraftyt_a11y.YourCut.metainfo.xml.in`
audité contre `packaging/identity.json` : **0 erreur, 4
avertissements**. Alpha dit dans le résumé, « pas encore de version
stable / fonctions incomplètes » dits, vente interdite dite, crédit
« Based on YourCut AI by Quantum, created by Nlox » présent, base
MIT-ou-Apache + polices OFL-1.1 + moteurs en processus séparés
divulgués, pas de `content_rating` vide, pas de screenshot factice,
release `type="development"`, aucune affirmation « stable / complet /
open source » non qualifiée.

Avertissements assumés, à ne pas masquer :

1. `project_license` = `LicenseRef-YourCut-Permanent-No-Sale AND
   Apache-2.0` est un **résumé** : il omet l'alternative MIT de la
   base, les OFL-1.1 des polices et les exceptions MPL-2.0. La
   description et les notices embarquées les divulguent, et le
   commentaire XML le dit. Une expression SPDX complète du binaire
   (centaines de crates) serait illisible et fausse dès qu'une
   feature change ; si un store (Flathub…) exige plus, la forme
   honnête à proposer au coordinateur serait d'ajouter au minimum
   `AND OFL-1.1 AND MPL-2.0` en gardant le commentaire — pas fait
   ici, `packaging/` hors zone et décision Nlox/store.
2. `metadata_license` CC0-1.0 ne couvre que les métadonnées, pas le
   logiciel ni les captures : décision à assumer avant store (déjà
   commenté dans le fichier).

## 6. Reste à faire (coordinateur / Nlox, hors zone)

1. Copier NOTICE + LICENSE-MIT craft-libs dans `LICENSES/craft/`
   (hash §3), fermer le « trou connu » dans `LICENSES/README.md` et
   `NOTICE` ; statuer sur `licenses/` amont et les forks
   egui/cpal/winit/winprint/craft-ai-integrations.
2. Documenter le choix permissif pour `r-efi` et `self_cell`.
3. `scripts/licences.sh` complet (cargo-deny) vert sur les 3 apps,
   idéalement en CI où les 67 sources absentes seront fetchées.
4. Notices par paquet embarquées type `cargo about` avant release
   binaire publique (les 398 sans texte + copyrights).
5. Listing réel de chaque artefact installeur ; script de stage nfpm
   ou retrait du canal deb/rpm des promesses.
6. Décision store sur `project_license` résumé et CC0 métadonnées ;
   relecture juriste déjà prévue.

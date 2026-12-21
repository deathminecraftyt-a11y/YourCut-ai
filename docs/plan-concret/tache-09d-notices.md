# Tâche 9d — Notices transitives MPL/CDLA et forks git

Checkpoint 2026-12-21 (soir), suite de `tache-09-licence-ci.md`,
`tache-09b-licences-bundle.md` (§5.2-5.3) et
`tache-09c-controle-licences-ci.md`. Aucun commit/push, aucun run
GitHub, aucun réseau. Zone exclusive : `LICENSES/transitives/`
(nouveau, 16 fichiers), un paragraphe de `LICENSES/README.md`, ce
checkpoint. Règle appliquée : aucun texte ajouté sans source locale
vérifiée par hash (checksum du `Cargo.lock` pour crates.io,
`git show <révision épinglée>:<chemin>` dans la base cargo locale
pour les forks git).

## Verdict court

- **MPL-2.0 : textes copiés** pour les 3 variantes présentes au lock
  (symphonia, option-ext, colored). Les crates symphonia 0.5.5 ne
  livrent pas de fichier LICENSE : réserve notée, texte 0.6.1
  utilisé comme texte de licence.
- **CDLA-Permissive-2.0 : texte copié** (webpki-roots 1.0.12 =
  webpki-root-certs 1.0.9, identiques). Découverte : les versions
  webpki au lock sont **CDLA seulement, pas MPL** — l'exception MPL
  des `deny.toml` et la mention « aussi CDLA selon la version » de
  `THIRD-PARTY.md`/`scripts/licences.sh` sont périmées.
  `webpki-root-certs` **1.0.11** (EffectCraft/SoundCraft) absent du
  cache local : non vérifié, spec exacte en §4.
- **Forks git storytold : licences copiées** pour egui (+ polices
  embarquées), cpal, winit, craft-ai-integrations, winprint.rs.
  craft-libs déjà fait (9 documents), filmcraft déjà couvert à
  l'identique (hash égaux, rien recopié).
- `LICENSES/` passe de 26 à **42 fichiers** ; le test staging Linux
  prouve l'arbre complet embarqué (42/42, cmp fichier par fichier).
- Reste ouvert, inchangé : notices par paquet des ~2 500 autres
  crates crates.io permissives (type `cargo about`), `cargo deny`
  jamais exécuté ici, relecture juriste.

## 1. Inventaire MPL/CDLA (locks + deny.toml, recoupés)

Exceptions `deny.toml` : FilmCraft 20, EffectCraft 19, SoundCraft
19 — **aucune absente de son lock** (contrôle scripté). Contenu réel
des locks (noms×versions) :

| App | MPL-2.0 au lock | webpki au lock |
|---|---|---|
| FilmCraft | 29 symphonia (0.5.5 + 0.6.1) + option-ext 0.2.0 | webpki-roots 1.0.12, webpki-root-certs 1.0.9 |
| EffectCraft | idem FilmCraft (30 lignes) | webpki-root-certs 1.0.11 |
| SoundCraft | 16 symphonia 0.6.1 + option-ext 0.2.0 + colored 2.2.0 | webpki-root-certs 1.0.11 |

Licence déclarée lue dans le `Cargo.toml` de chaque paquet du cache
local : symphonia* (0.5.5 et 0.6.1), option-ext, colored =
`MPL-2.0` ; webpki-roots 1.0.12 et webpki-root-certs 1.0.9 =
`CDLA-Permissive-2.0` **seul**. `colored` 2.2.0 n'était nommé ni
dans 9b ni dans `THIRD-PARTY.md` (seulement dans le deny SoundCraft)
: inventaire corrigé ici.

## 2. Textes copiés depuis crates.io (source vérifiée par checksum)

Méthode : sha256 du `.crate` local == checksum du `Cargo.lock`
(assertion scriptée, échec = arrêt), puis extraction du fichier
licence **depuis l'archive .crate**, pas depuis l'arbre décompressé.

| Fichier ajouté | Source | Taille, sha256 du texte |
|---|---|---|
| `transitives/MPL-2.0-symphonia.txt` | `symphonia-0.6.1.crate` (sha `a7edef6a…f02424` = lock) `:LICENSE` ; **identique dans les 16 crates symphonia 0.6.1** du lock (vérifié un par un) | 16 725 o, `c76f740d1521b9bed9ca7a04ad526c310493c62621b1341d623b431736533b30` |
| `transitives/MPL-2.0-option-ext.txt` | `option-ext-0.2.0.crate` (sha `04744f49…b6e7d` = lock) `:LICENSE.txt` ; diff vs symphonia = URL https au lieu de http dans l'Exhibit A | 16 727 o, `66a3107d5ad6a058aab753eaac2047ccb2ed0e39465dd0fe5844da3e300d5172` |
| `transitives/MPL-2.0-colored.txt` | `colored-2.2.0.crate` (sha `117725a1…da3c` = lock) `:LICENSE` | 16 726 o, `fab3dd6bdab226f1c08630b1dd917e11fcb4ec5e1e020e2c16f83a0a13863e85` |
| `transitives/CDLA-Permissive-2.0-webpki.txt` | `webpki-roots-1.0.12.crate` (sha `7265c930…1297` = lock) `:LICENSE` ; **identique** à celui de `webpki-root-certs-1.0.9.crate` (sha `b96554aa…a1c9b` = lock) | 2 371 o, `e271993808fec50ab29350b39539cdec611a9103f827e0aa26d61da70e2d33f8` |

Réserve symphonia 0.5.5 (13 crates Film/Effect, dont
`symphonia-utils-xiph` qui n'existe qu'en 0.5.5) : leurs archives
`.crate` vérifiées par checksum ne contiennent **aucun fichier
LICENSE** (listing d'archive contrôlé : Cargo.toml, README, src…).
Seul `license = "MPL-2.0"` est déclaré. Le texte MPL copié depuis
0.6.1 est donc le texte de licence applicable, mais ce n'est pas
une copie du paquet 0.5.5 — à assumer tel quel ou à compléter par
les en-têtes de fichiers sources si un juriste l'exige.

## 3. Forks git storytold (source vérifiée par révision épinglée)

Méthode : `git show <révision complète du lock>:<chemin>` dans la
base bare locale `~/.cargo/git/db/<dépôt>` ; les 7 dépôts git des
locks y sont présents. Identités entre révisions vérifiées par
comparaison d'octets, pas supposées.

| Fork (révisions au lock) | Crates | Fichiers ajoutés (taille, sha256) |
|---|---|---|
| egui `327a96f9` (Film) / `dab3e05b` (Effect) / `c4550042` (Sound) | 10/11/11, dont `epaint_default_fonts` `(MIT OR Apache-2.0) AND OFL-1.1 AND Ubuntu-font-1.0` | `egui-MIT.txt` (1 092 o, `95ca92f5…f60c`), `egui-Apache-2.0.txt` (10 850 o, `8173d5c2…7c90`, format différent de `LICENSES/Apache-2.0.txt`, copié tel quel), polices : `egui-font-Hack.txt` (3 734 o, `47c0cccb…c87`), `egui-font-NotoEmoji-OFL-1.1.txt` (4 301 o, `6a73f954…fbf2`), `egui-font-Ubuntu-UFL-1.0.txt` (4 673 o, `2f001510…9002`), `egui-font-egui-icons.txt` (761 o, `36dbbfd7…c79`), `egui-font-emoji-icon-font-MIT.txt` (1 069 o, `b9d2c1d9…de1`) — **7 fichiers identiques aux 3 révisions** |
| cpal `46a16281` (3 apps) | cpal 0.18.2 (+ asio-sys 0.4.0 Sound), `Apache-2.0` | `cpal-Apache-2.0.txt` (11 357 o, `c71d239d…ab4`) |
| winit `60d49bec` (Film/Effect) / `3fd7ae64` (Sound) | winit 0.30.13 | `winit-Apache-2.0.txt` (11 323 o, `6dc0e068…a69a`) — **identique aux 2 révisions** |
| craft-ai-integrations `d94a3593` (3 apps) | craft-ai-agents 0.1.0, MIT OU Apache-2.0 | `craft-ai-integrations-MIT.txt` (1 113 o, `5200d520…1db`) ; son `LICENSE-APACHE` est **identique** à `LICENSES/Apache-2.0.txt` (hash `0d542e0c…4594`), non dupliqué |
| winprint.rs `08c5460c` (Film) | winprint 0.2.1 `BSD-3-Clause`, craft-winprint-gdi 0.1.0 MIT OU Apache-2.0 | `winprint-BSD-3-Clause.txt` (1 504 o, `970f241e…6d`), `winprint-gdi-MIT.txt` (1 102 o, `1a8f66d8…810af`) ; `crates/gdi/LICENSE-APACHE` identique à la racine, non dupliqué |
| filmcraft `0b5bcb0c` (Effect, 13 crates) | filmcraft-* 0.21.1 | **rien ajouté** : `LICENSES/craft/filmcraft-ATTRIBUTION.md` (`d6192075…a575`), `filmcraft-NOTICE.txt` (`2934862f…7bc`), `LICENSES/MIT-filmcraft.txt` (`d2d8416f…207`) et `Apache-2.0.txt` sont déjà **identiques octet pour octet** aux fichiers de cette révision (vérifié) |
| craft-libs 3 révisions | 110/82/55 | déjà fait : 9 documents `LICENSES/craft/craft-libs-*` |

Non copiés volontairement (hors périmètre des crates au lock) :
`crates/local/ai-engine-candle/NOTICE` de craft-ai-integrations
(crate absent des locks), assets/docs brand du fork filmcraft.

## 4. Spec exacte du reste (rien d'inventé, rien de téléchargé ici)

1. **webpki-root-certs 1.0.11** (Effect/Sound, checksum lock
   `e49d0e65abc00c142e8f9428da991da9f1a250c39be97459901eb12b9b49f62a`) :
   absent du cache cargo local (ni `.crate`, ni source). À faire sur
   une machine avec réseau/cargo : récupérer le `.crate`, vérifier
   sha256 == checksum ci-dessus, lire `license` du Cargo.toml et
   comparer son `LICENSE` à `transitives/CDLA-Permissive-2.0-webpki.txt`
   (`e2719938…33f8`). Si identique : déclarer couvert dans
   `LICENSES/README.md`. Si différent ou MPL : copier le texte sous
   `transitives/CDLA-Permissive-2.0-webpki-root-certs-1.0.11.txt`
   (ou MPL selon le cas) avec taille+hash dans ce checkpoint.
   Tant que ce n'est pas fait, ne pas déclarer 1.0.11 couvert.
2. **Nettoyage deny.toml/THIRD-PARTY** (hors zone 9d, à faire par la
   tâche qui possède ces fichiers) : retirer `MPL-2.0` des
   exceptions webpki des 3 `deny.toml` si 1.0.11 confirme CDLA seul
   (garder `CDLA-Permissive-2.0`), corriger le texte généré par
   `scripts/licences.sh` (« webpki aussi CDLA selon la version »,
   ajouter `colored` SoundCraft, mentionner `LICENSES/transitives/`).
   `THIRD-PARTY.md` n'a pas été édité à la main (généré).
3. **Notices par paquet permissives** (~870/844/755 lignes crates.io
   par app) : toujours absentes. Génération type `cargo about`
   (ou équivalent) sur les 3 locks, sortie embarquée dans
   `LICENSES/`, avant release binaire publique. Aucun outil
   disponible localement ici (pas de cargo) : non tenté.
4. À chaque bump de révision git ou de version symphonia/webpki :
   re-extraire et re-comparer les hash ci-dessus ; un écart rouvre
   la couverture du paquet concerné.

## 5. Preuves locales (sorties réelles, 2026-12-21 soir)

- Script de copie avec assertions : 16 fichiers écrits, chaque
  `.crate` sha256 == checksum lock, identités CDLA/MPL-symphonia/
  egui-3-révisions/winit-2-révisions/Apache-racine vérifiées par
  comparaison d'octets (sortie complète conservée dans le rapport
  de tâche).
- Recoupement deny/lock scripté : 0 exception absente de son lock ;
  comptes MPL/webpki du §1.
- `bash scripts/validate-packaging.sh` → OK (porte statique verte
  avec le nouvel arbre).
- `bash scripts/test-stage-linux-tarball.sh` → **18 assertions OK**,
  dont ok 7 « arbre LICENSES/ complet (42/42 fichiers, contenu cmp,
  9 craft-libs) » : les 16 notices transitives sont donc embarquées
  par le staging Linux actuel. macOS/Windows : même contrat
  dynamique (comptage vs dépôt, 9c), non ré-exécutés ici.

## Non vérifié / reste ouvert

- `webpki-root-certs` 1.0.11 : texte non vérifié (spec §4.1).
- `cargo deny` / `cargo about` : non exécutés (pas de cargo local,
  aucun run lancé) ; licences des autres crates transitives
  toujours « non vérifiées paquet par paquet ».
- Embarquement réel dans un artefact actuel macOS/Windows et
  listing d'artefact publié : inchangés depuis 9b/9c.
- Relecture juriste MPL/CDLA et de la licence YourCut : requise
  avant distribution publique.

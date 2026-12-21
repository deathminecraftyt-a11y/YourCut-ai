# Plan copie notices craft-libs — coordinateur, par app/révision

Plan du 2026-12-21, prêt à exécuter par le coordinateur (propriétaire
de `LICENSES/` + `NOTICE`). **Aucune copie n'est faite par ce
document** : il fixe destinations, ordre, preuves et rollback.
Sources : `docs/catalogue/notices-collecteur-prototype.md` (parse des
`Cargo.lock`, résolution checkout, `collect_and_verify`),
`docs/catalogue/notices-bundle-prototype.md` (manifeste 12 entrées,
5 contenus distincts), `docs/catalogue/attribution-craft-libs.md`
(3 révisions, 2 contenus `ATTRIBUTION.md`, recommandation copie par
app), `docs/catalogue/plan-licence-suite.md` §1 et §6. Ce document
n'est pas un avis juridique.

## Décisions

1. **Copie par app/révision, pas union, pas dédup physique.** Chaque
   app reçoit ses propres copies suffixées `<app>-<rev7>`, même quand
   le contenu est aujourd'hui byte-identique entre apps
   (`ATTRIBUTION.md` effectcraft = soundcraft ; `NOTICE` et
   `LICENSE-MIT` identiques aux 3 révisions). Raison : chaque copie
   reste byte-identique à l'amont de la révision épinglée dans le
   `Cargo.lock` de son app, vérifiable par hash à chaque bump, sans
   table de correspondance à maintenir pour savoir quel fichier sert
   quelle app, et sans renommage le jour où un contenu diverge.
   L'union tenue à la main est écartée (hybride sans hash vérifiable,
   voir analyse d'attribution). Coût assumé : 305 650 o copiés pour
   4 contenus distincts (156 050 o dédupliqués), écart négligeable.
   Ceci remplace la proposition « copie unique » du plan licence §1
   pour `NOTICE`/`LICENSE-MIT` ; le coordinateur peut opposer son
   veto avant exécution, pas après.
2. **`LICENSE-APACHE` non dupliqué.** Son contenu (10 174 o,
   sha256 `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594`)
   est déjà présent à l'identique dans `LICENSES/Apache-2.0.txt`
   (re-vérifié le 2026-12-21, voir Preuves). Aucun fichier
   `craft-libs-…APACHE…` ne sera créé ; la correspondance
   app/révision → `LICENSES/Apache-2.0.txt` est écrite dans
   `LICENSES/README.md` (étape 4). Si un bump futur fait diverger ce
   hash, l'exécution s'arrête et la décision est rouverte.
3. **Nom de fichier en `rev7`, révision complète dans la table.**
   Le suffixe est les 7 premiers hex de la révision épinglée
   (lisible dans un bundle) ; la révision complète (40 hex), le
   sha256 et la taille de chaque copie sont consignés dans
   `LICENSES/README.md`. Garde : si deux révisions complètes
   distinctes partageaient un même `rev7`, arrêt et suffixe allongé.
4. **Textes copiés tels quels.** Aucune rédaction, aucun
   « nettoyage », aucune conversion de fins de ligne, mode 0644.
   Seuls `LICENSES/README.md` et `NOTICE` sont édités, après copie
   vérifiée, pour fermer le « trou connu » craft-libs.

## Destinations (9 fichiers nouveaux, 0 Apache)

Révisions épinglées (locks du 2026-12-21) : filmcraft
`52b9746cbc2f5e2952f63bedda247643cd0614fa`, effectcraft
`a754ce614e68eaa6f767c8ede383085666f89264`, soundcraft
`abe14c9628064da59e386335f6ae2a4ecc97b016`.

| Source amont (checkout épinglé) | Destination | Taille | sha256 attendu |
|---|---|---:|---|
| filmcraft `ATTRIBUTION.md` | `LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md` | 54 345 o | `07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33` |
| effectcraft `ATTRIBUTION.md` | `LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md` | 53 810 o | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| soundcraft `ATTRIBUTION.md` | `LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md` | 53 810 o | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| filmcraft `NOTICE` | `LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt` | 46 793 o | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| effectcraft `NOTICE` | `LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt` | 46 793 o | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| soundcraft `NOTICE` | `LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt` | 46 793 o | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| filmcraft `LICENSE-MIT` | `LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt` | 1 102 o | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| effectcraft `LICENSE-MIT` | `LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt` | 1 102 o | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| soundcraft `LICENSE-MIT` | `LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt` | 1 102 o | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| 3 apps `LICENSE-APACHE` | **aucune copie** → `LICENSES/Apache-2.0.txt` existant | 10 174 o | `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594` |

État au 2026-12-21 : aucune de ces 9 destinations n'existe encore
(listing `LICENSES/craft/` : 7 fichiers, les notices des apps
elles-mêmes) ; le « trou connu » de `LICENSES/README.md` + `NOTICE`
est donc toujours ouvert.

## Exécution (coordinateur, un seul écrivain sur `LICENSES/`)

0. **Préalables.** Resync GitHub ; lister les modifications non
   commitées touchant `LICENSE`, `NOTICE`, `LICENSES/`,
   `THIRD-PARTY.md` et geler la zone pour un seul écrivain (arbre
   très modifié par d'autres équipes le 2026-12-21). Sauvegarder
   hors dépôt, avec sha256 : `LICENSES/README.md`, `NOTICE`,
   `LICENSES/Apache-2.0.txt`, et le sha256 des 3
   `craft/<app>/Cargo.lock` (référence de rollback, §Rollback).
   Vérifier que les 9 destinations sont absentes ; si l'une existe,
   arrêt (collision ou copie déjà faite par un autre agent).
1. **Collecte et vérification avant copie (lecture seule).**
   Parser les 3 locks (`parse_app_revisions`), résoudre chaque
   checkout dans le listing du cache Cargo (`resolve_checkout` —
   le dossier parent `craft-libs-<hash>` n'est pas deviné ; observé
   le 2026-12-21 : `craft-libs-d830b991a08c6c3d/{52b9746,a754ce6,abe14c9}`),
   mesurer les 12 documents et passer `collect_and_verify` contre
   `CRAFT_LIBS_ENTRIES`. Tout écart — dérive de révision, hash
   échangé entre apps, checkout absent/ambigu — arrête le plan :
   on ne copie jamais un contenu non conforme au manifeste.
   L'exécutant réel n'est pas livré (prototype en logique pure) :
   le coordinateur utilise un exécutant jetable hors dépôt, comme
   la mesure du 2026-12-21, ou livre l'exécutant dans sa zone.
2. **Copie en staging puis bascule.** Copier les 9 fichiers depuis
   les checkouts résolus vers un staging temporaire (hors
   `LICENSES/`, ex. `/tmp/yourcut-notices-<date>/`), vérifier
   `sha256sum` + `wc -c` du staging contre le tableau ci-dessus,
   puis seulement déplacer les 9 fichiers vers leurs destinations
   (`install -m 0644`, jamais d'écrasement : `--no-clobber` ou
   équivalent). Si une mesure du staging diverge, rien ne bascule.
3. **Vérification post-copie.** `sha256sum` des 9 destinations =
   tableau ; `cmp` source checkout ↔ destination pour chacun des 9 ;
   `sha256sum LICENSES/Apache-2.0.txt` inchangé
   (`0d542e0c…`) et `find LICENSES -iname '*apache*'` ne rend que
   `Apache-2.0.txt` (non-duplication prouvée, pas déclarée) ;
   `git status --short LICENSES NOTICE` ne montre que les
   9 ajouts (+ les 2 éditions de l'étape 4).
4. **Fermer le trou connu.** Mettre à jour `LICENSES/README.md`
   (§ couche 1) : table app → révision complète → 3 fichiers +
   sha256/tailles, correspondance Apache vers `Apache-2.0.txt`,
   suppression du paragraphe « Trou connu … craft-libs » ; même
   retrait dans `NOTICE`. Ne laisser aucune phrase devenue fausse
   coexister avec la nouvelle. `grep -in 'trou connu\|known gap'
   LICENSES/README.md NOTICE` ne doit plus rendre la mention
   craft-libs (les réserves forks egui/CPAL restent, hors périmètre).
5. **Commit unique** des 9 fichiers + `LICENSES/README.md` +
   `NOTICE`, message citant les 3 révisions. Aucun autre fichier
   dans ce commit (les régénérations `THIRD-PARTY.md` relèvent du
   plan licence §3-4).

## Vérification listing artefacts (après copie, à chaque release)

Présent dans le dépôt ≠ présent dans l'installeur. Le bundle est
`LICENSE + NOTICE + THIRD-PARTY.md + LICENSES/` (arbre entier) ;
`scripts/stage-linux-tarball.sh` copie déjà `LICENSES/` en entier et
refuse les symlinks, donc les 9 fichiers y entrent sans changement —
à prouver sur artefact, pas sur script. Pour chaque canal publié,
archiver le listing réel de l'artefact re-téléchargé (sha256 de
l'artefact consigné, daté, version + commit) :

| Canal | Listing | Contrôle notices |
|---|---|---|
| Linux tarball | `tar -tf` | 9 chemins `share/doc/yourcut/LICENSES/craft/craft-libs-*` + `LICENSES/Apache-2.0.txt` une seule fois |
| Flatpak | listing du bundle / `ls` du `/app` buildé | idem sous `/app/share/doc/yourcut/` |
| Linux deb/rpm | `dpkg-deb -c`, `rpm -qlp` | idem sous `/usr/share/doc/yourcut/` |
| macOS DMG | montage + `find YourCut.app/Contents/Resources` | idem sous `Contents/Resources/` |
| Windows MSI | extraction admin (`msiexec /a`) + `dir /s` | idem dans le dossier d'installation |

Le listing prouve la présence, pas le contenu : extraire en plus les
9 fichiers d'au moins un artefact par canal et vérifier leurs
sha256 contre le tableau. Tout canal sans artefact réel reste
« non prouvé », écrit comme tel. Amélioration proposée au
propriétaire packaging (hors ce plan) : faire refuser par
`packaging/validate.py` un bundle où l'une des 9 destinations
manque — aujourd'hui il n'exige nommément que
`LICENSES/Apache-2.0.txt` ; test négatif à montrer (retirer un
fichier du stage → refus).

## Bump de révision (procédure récurrente)

À chaque changement de révision craft-libs dans un lock : relancer
l'étape 1 (le collecteur refuse la dérive tant que les fixtures ne
sont pas mises à jour — c'est voulu), mettre à jour fixtures +
tableau, copier les nouveaux fichiers suffixés, retirer les anciens
de la même app **dans le même commit** après vérification des
nouveaux, re-contrôler le hash Apache (décision 2), re-lister les
artefacts de la release suivante. Jamais d'ancien et de nouveau
fichier de la même app coexistant dans une release.

## Rollback

Déclencheurs : hash divergent découvert après bascule, destination
erronée, édition README/NOTICE fautive, ou décision coordinateur/
juriste contraire.

- **Avant commit** : supprimer les 9 fichiers nouveaux (ce sont des
  ajouts purs, aucun fichier existant n'a été écrasé — garanti par
  l'étape 0 « destinations absentes » et la copie sans écrasement),
  restaurer `LICENSES/README.md` et `NOTICE` depuis la sauvegarde
  de l'étape 0 (vérifier leurs sha256 restaurés), pas par
  `git checkout` aveugle : l'arbre est modifié par d'autres équipes
  et ces fichiers peuvent porter du travail non commité étranger au
  plan. Contrôle final : `git status --short LICENSES NOTICE`
  revenu à l'état de l'étape 0, `LICENSES/Apache-2.0.txt` inchangé.
- **Après commit, avant release** : commit de revert du commit
  unique de l'étape 5 (d'où l'exigence d'un commit isolé), puis
  mêmes contrôles de hash/statut.
- **Après release publiée** : le rollback dépôt ne retire rien des
  artefacts déjà distribués. Décision Nlox requise : nouvelle
  release corrigée (et, selon le canal, retrait/yank de l'artefact
  fautif) ; ne jamais réécrire silencieusement un artefact publié
  sous le même numéro.

## Preuves (2026-12-21, lecture seule)

- Tests collecteur + manifeste relancés :
  `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
  yourcut.catalogue.notices_collecteur.test_notices_collecteur
  yourcut.catalogue.notices_bundle.test_notices_bundle`
  → `Ran 48 tests — OK`.
- `sha256sum LICENSES/Apache-2.0.txt` =
  `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594`
  (10 174 o), identique au `LICENSE-APACHE` des 3 révisions :
  non-duplication fondée.
- Listing `LICENSES/craft/` : 7 fichiers existants
  (`*-ATTRIBUTION.md`, `*-NOTICE.txt`, `effectcraft-sam2-NOTICE.txt`),
  aucune des 9 destinations présente ; aucune copie faite par ce plan.

## Non vérifié / hors périmètre

- Aucune copie réelle, aucun listing d'artefact : l'embarquement des
  9 fichiers dans un bundle livré reste à prouver par canal
  (section ci-dessus), et le trou connu reste ouvert tant que le
  coordinateur n'a pas exécuté les étapes 1-5.
- L'exécutant réel de collecte/copie n'est pas livré (prototype en
  logique pure + mesure jetable du 2026-12-21) ; branchement
  CI/packaging non fait, `validate.py` ne refuse pas encore un
  bundle sans les 9 fichiers.
- Provenance réseau : hashes mesurés sur le cache Cargo local,
  concordants entre les trois documents sources ; pas de re-fetch
  amont. Un cache absent sur la machine du coordinateur donne
  `CheckoutNotFoundError`, pas un faux positif.
- Hors périmètre, toujours ouverts au plan licence §1 : dossier
  `licenses/` amont craft-libs, notices des forks storytold
  (egui, cpal, winit, winprint.rs, craft-ai-integrations),
  notices par crate (`cargo about`, §4). Ce plan ne ferme que le
  trou craft-libs racine (ATTRIBUTION/NOTICE/MIT/Apache).
- Suffisance juridique du nommage et de la copie par app :
  non tranchée ici (coordinateur / juriste, plan licence §8).

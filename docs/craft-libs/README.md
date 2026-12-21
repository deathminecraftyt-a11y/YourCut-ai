# craft-libs — inventaire des revs, écarts et plan d'alignement (tâche 41)

Mesuré le 2026-12-21 sur l'arbre importé `craft/{filmcraft,effectcraft,
soundcraft}` (lecture seule, aucun fichier `craft/` modifié par cette tâche).
Reproductible : `scripts/check-craft-libs.sh` (voir §5).
Plan d'exécution fork + alignement pas à pas : `FORK-PLAN.md` (T4a).
Contexte : audit étape 5 (`docs/audit-craft/etape5-*.md`) — le thème
`quantum.royal` et les tokens bleu royal doivent vivre dans le socle partagé
`craft-theme`/`craft-ui` de craft-libs pour être identiques dans les 3 apps ;
tant que les revs divergent, ce socle n'existe pas en une seule version.

## 1. Inventaire craft-libs (déclaré = Cargo.toml, résolu = Cargo.lock)

| App (rev importée, `UPSTREAM.md`) | rev craft-libs | Déclarations Cargo.toml | Crates craft-libs dans Cargo.lock |
|---|---|---|---|
| FilmCraft `c4e987c11c3b06e9f2d337421b6697ce7bb081d0` | `52b9746cbc2f5e2952f63bedda247643cd0614fa` | 53 (43 hors patch + 10 en `[patch.crates-io]`) | 117 |
| EffectCraft `fac86c57d9bf7a6ec4f546687be173db133785ed` | `a754ce614e68eaa6f767c8ede383085666f89264` | 45 (42 + 3 patch) | 82 |
| SoundCraft `533507870f5b44ee8c3924d394a9c956aef8ba74` | `abe14c9628064da59e386335f6ae2a4ecc97b016` | 24 (24 + 0 patch) | 55 |

Fichiers porteurs des déclarations (les seuls à toucher lors d'un alignement) :

- FilmCraft : `craft/filmcraft/Cargo.toml` (50, dont les 10 patchs
  hayro/krilla/linesweeper/vello), `crates/codecs/Cargo.toml` (1),
  `crates/export/Cargo.toml` (2).
- EffectCraft : `craft/effectcraft/Cargo.toml` (45, dont 3 patchs
  hayro-syntax `=0.7.2`, hayro-jbig2 `=0.3.0`, linesweeper `=0.5.0`).
- SoundCraft : `craft/soundcraft/Cargo.toml` (23),
  `apps/soundcraft-web/Cargo.toml` (1, `craft-web-api`, commentaire
  « storytold/craft-libs#413 »).

Constats positifs, vérifiés par le script : **chaque app est cohérente en
interne** — une seule rev craft-libs dans ses Cargo.toml, la même dans son
Cargo.lock, aucun doublon de crate craft-libs dans les locks, versions
`0.1.0` partout sauf hayro-jbig2 `0.3.0`, linesweeper `0.5.0`,
hayro-syntax `0.7.2` (Film/Effect). `rust-version = 1.95` identique dans les
3 workspaces. Le code YourCut (`yourcut/`) ne dépend pas directement de
craft-libs.

48 crates craft-libs sont communes aux 3 locks (dont `craft-theme`,
`craft-ui` et ses sous-crates, `craft-timeline`, `craft-media`,
`craft-audio`, `craft-video`, `craft-window`, `craft-settings`) : c'est le
périmètre réel du risque d'API divergente. Crates propres à une app dans le
lock : FilmCraft 42 (ex. `craft-theme-store`, `craft-gpu`, `craft-asr`),
EffectCraft 7 (`craft-aep`, `craft-lottie`, `craft-mesh`…), SoundCraft 5
(`craft-mcp-server`, `craft-midi`, `craft-score`…).

## 2. Écarts

1. **3 revs craft-libs distinctes** (tableau §1) : trois versions du socle
   cohabitent, comme déjà signalé par l'audit étape 4. Aucune n'est prouvée
   plus récente que les autres : sans clone de craft-libs, l'ascendance
   (ancestor/descendant) entre `52b9746…`, `a754ce6…`, `abe14c9…` est
   **inconnue** — ne pas supposer que l'app importée en dernier a la rev la
   plus neuve.
2. **Fork egui : 3 revs distinctes aussi** — FilmCraft
   `327a96f97134fe6b677b902a02534d4583043c4c`, EffectCraft
   `dab3e05b3ee4636814834c5d846e12ebcf133dc6`, SoundCraft
   `c4550042e06a4bb43b2c453464b21e247e295dff` (déclarées en
   `[patch.crates-io]`, 28/11/14 occurrences). craft-libs dépend de ce fork :
   aligner craft-libs sans aligner egui peut casser la compilation ou
   produire deux egui dans un même graphe.
3. **winit : 2 revs** — Film/Effect `60d49bec0ab21a0f085dd0f89587771d42fdeda4`,
   Sound `3fd7ae64762f82a73b78bd24f453f82c4291067d`.
4. **cpal : déjà aligné** — `46a1628163deed5c3304e042897cf061df6e6ab1` dans
   les 3 apps. Preuve que l'alignement d'un tuple est le régime normal amont
   (règle amont SoundCraft `AGENTS.md` §10 : toutes les crates craft-libs à
   une seule rev fusionnée sur `main`, un déplacement de rev = sa propre PR).
5. **EffectCraft dépend de storytold/filmcraft** à la rev
   `0b5bcb0c69209a7e224a3752d76fe932ae82191e` (8 déclarations, 13 crates au
   lock), différente du FilmCraft importé (`c4e987c…`) : aligner craft-libs
   dans EffectCraft sans traiter ce pin peut créer un conflit de versions
   craft-* entre ses crates filmcraft épinglées et le nouveau socle.
6. **Patchs crates-io couplés à la rev** : les 10 patchs FilmCraft et les
   3 patchs EffectCraft pointent dans craft-libs (hayro, krilla, vello,
   linesweeper) avec parfois une version épinglée (`=0.7.2`…). Toute
   nouvelle rev doit contenir ces crates aux versions attendues, sinon le
   patch devient inutilisé/invalide (le commentaire EffectCraft signale
   qu'un patch inutilisé casse le build Nix vendoré).

## 3. Plan fork aligné sûr (à exécuter hors de cette tâche, accord de Nlox)

Principe : **une rev cible unique pour le tuple
(craft-libs, egui, winit, cpal), une app à la fois, un commit réversible par
app, aucune modification fonctionnelle mélangée au déplacement de rev.**

1. **Forker d'abord, aligner ensuite.** Fork de `storytold/craft-libs` sous
   le compte GitHub de Nlox (à créer, n'existe pas à ce jour — non vérifié
   en ligne), `upstream` = storytold, branche `yourcut` pour les patchs
   Quantum (thème `quantum.royal` étape 5), tags immuables
   `yourcut-<rev courte>` à chaque rev adoptée. Jamais de force-push sur la
   branche adoptée. Licence Apache-2.0 (audit étape 6) : conserver
   LICENSE/NOTICE, lister les modifications (§4b) comme pour les apps.
   Alternative vendoring écartée : dépôt ~195 Mo (audit étape 6), les revs
   git épinglées suffisent.
2. **Choisir la rev cible par l'ascendance, pas au hasard.** Dans le clone
   du fork : `git merge-base --is-ancestor` par paires entre les 3 revs
   actuelles + dates. Si l'une descend des deux autres, c'est la candidate.
   Sinon, prendre la première rev de `main` amont qui descend des trois
   (ou la plus récente rev `main` testée). Consigner le choix et sa preuve
   d'ascendance ici avant tout changement.
3. **Tuple complet.** Lire dans craft-libs à la rev cible les revs egui /
   winit / cpal qu'elle épinglé elle-même ; ce sont elles la cible, pas un
   choix libre par app. cpal est déjà aligné : le vérifier, ne pas le bouger
   sans raison.
4. **Une app à la fois, dans cet ordre** : SoundCraft d'abord (plus petit
   graphe, 55 crates, aucun patch craft-libs), puis EffectCraft (traiter le
   pin filmcraft `0b5bcb0…` dans le même lot ou avant), puis FilmCraft
   (plus gros graphe, 117 crates, 10 patchs). Branche
   `sync/craft-libs-<rev courte>-<app>` par app.
5. **Mécanique par app** : ne modifier que les fichiers listés au §1
   (remplacement de la rev, patchs inclus) ; `cargo check --locked` doit
   échouer (preuve que le lock est périmé), puis laisser Cargo régénérer le
   lock de façon minimale (`cargo check`), et **relire le diff du
   Cargo.lock** : seuls les paquets craft-libs/egui/winit doivent bouger,
   aucun bump crates.io parasite (sinon revenir en arrière et cibler
   `cargo update -p <crate>`).
6. **Portes de sortie par app, preuves exigées** (skill
   evidence-based-completion) : `scripts/check-craft-libs.sh --expect
   <rev cible>` vert pour l'app, `cargo check --workspace --locked`,
   tests ciblés thème/UI, build de l'app, capture clair/sombre (le thème
   est le consommateur critique, étape 5). Sans ces preuves, l'app n'est
   pas « alignée », on s'arrête et on rapporte.
7. **Bascule finale** : quand les 3 apps passent, activer
   `scripts/check-craft-libs.sh --strict-aligned` en CI comme garde
   permanente, et inscrire la rev cible dans ce fichier. Tout déplacement
   ultérieur de rev suit la règle amont : sa propre PR, les 3 apps dans la
   même vague, jamais une app seule durablement.
8. **Rollback** : un commit par app = un `git revert` par app ; le fork ne
   bouge pas. Ne jamais aligner « en passant » dans un commit fonctionnel.

Risques connus : API alpha de craft-libs (ruptures entre revs possibles,
coût non mesuré — aucun build d'alignement tenté à ce jour), versions des
patchs hayro/linesweeper à la rev cible, conflit EffectCraft/filmcraft
(écart 5), taille du premier fetch git de craft-libs en CI.

## 4. Ce qui n'est pas vérifié

- Ascendance et dates relatives des 3 revs (pas de clone craft-libs local,
  aucun accès réseau utilisé par cette tâche).
- Existence d'un fork craft-libs sous le compte de Nlox.
- Compilation d'une quelconque app sur une rev autre que la sienne.
- Contenu de craft-libs à ces revs (crates présentes, thème `quantum.royal`
  à y déclarer selon l'étape 5 : point d'extension `RootEnv` supposé,
  pas lu dans le code de craft-libs).

## 5. Script de vérification

`scripts/check-craft-libs.sh` — lecture seule, aucune dépendance hors
bash/grep/sed/find :

- défaut : tableau par app (rev déclarée, rev du lock, compteurs, revs
  egui/winit/cpal), échec (code 1) si une app est incohérente en interne
  (plusieurs revs, ou Cargo.toml ≠ Cargo.lock) ; divergence entre apps
  signalée en avertissement, code 0.
- `--strict-aligned` : échec si les 3 apps n'ont pas la même rev craft-libs
  (garde CI post-alignement ; échoue aujourd'hui, c'est l'état réel).
- `--expect <rev>` : échec si une app n'est pas à cette rev.
- `--root <dir>` : racine du dépôt (défaut : parent de `scripts/`).

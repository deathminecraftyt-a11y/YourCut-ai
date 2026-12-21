# craft-libs — plan fork + alignement exécutable (T4a)

Complète l'inventaire de `README.md` (tâche 41) avec la séquence
d'exécution pas à pas. **Rien n'est exécuté par ce document** : aucun fork
créé, aucune rev déplacée, aucun commit. Chaque phase a ses commandes,
sa porte de sortie (preuves exigées, skill evidence-based-completion) et
son rollback. Principe directeur : **ne jamais mélanger trois changements
dans un même pas** — (1) aligner les revs, (2) basculer l'URL vers le
fork, (3) patcher le thème `quantum.royal` sont trois pas séparés,
chacun réversible seul.

## 0. État mesuré le 2026-12-21 (preuves, pas suppositions)

- `scripts/check-craft-libs.sh` → code 0 : chaque app cohérente en
  interne (Cargo.toml == Cargo.lock, 1 rev), avertissement divergence.
  FilmCraft `52b9746cbc2f5e2952f63bedda247643cd0614fa` (53 décl., 117 lock),
  EffectCraft `a754ce614e68eaa6f767c8ede383085666f89264` (45, 82),
  SoundCraft `abe14c9628064da59e386335f6ae2a4ecc97b016` (24, 55).
- `scripts/check-craft-libs.sh --strict-aligned` → code 1 (3 revs) :
  c'est l'état réel, la garde CI ne peut pas encore être activée.
- Tuple associé : egui 3 revs (`327a96f9…` / `dab3e05b…` / `c4550042…`),
  winit 2 revs (`60d49bec…` Film+Effect / `3fd7ae64…` Sound),
  cpal déjà aligné (`46a16281…`, les 3 apps).
- EffectCraft épingle aussi `storytold/filmcraft`
  `0b5bcb0c69209a7e224a3752d76fe932ae82191e` (8 décl.), ≠ FilmCraft
  importé `c4e987c11c3b06e9f2d337421b6697ce7bb081d0`.
- Fork : **inexistant** au 2026-12-21 — `gh repo view
  deathminecraftyt-a11y/craft-libs` → « Could not resolve ». Amont
  vérifié : `storytold/craft-libs`, branche `main`, Apache-2.0,
  ~197 Mo (champ `size` GitHub), mis à jour le 2026-12-19.
- Machine locale : `cargo`/`rustc` **absents** (`command not found`).
  Les preuves de compilation passeront donc par la CI
  (`.github/workflows/ci-yourcut.yml`, Rust 1.95.0, `--locked`) ou par
  une installation rustup 1.95 préalable — à décider en phase 0.
- Piège identifié : `scripts/check-craft-libs.sh` code en dur
  `storytold/craft-libs` dans ses regex (déclarations **et** lock).
  Basculer l'URL vers le fork sans le généraliser d'abord le rend
  aveugle (0 déclaration comptée, faux échecs). D'où la phase 3.

## Décisions Nlox requises avant exécution

1. Créer le fork public `deathminecraftyt-a11y/craft-libs` (écriture
   externe sur son compte GitHub) — oui/non, nom confirmé.
2. Règle de choix de la rev cible (§2, arbre de décision) — valider la
   règle, le choix concret sera consigné avec sa preuve d'ascendance.
3. Compilation locale (installer Rust 1.95) ou CI uniquement.
4. Périmètre du patch `quantum.royal` dans le fork (phase 6, séparée).

## Phase 0 — Pré-requis (aucune écriture externe)

```bash
cd ~/workspace/YourCut-ai
git status --short --branch        # arbre propre exigé, noter le SHA de départ
git rev-parse HEAD                 # checkpoint rollback global
bash scripts/check-craft-libs.sh   # doit rester code 0 + avertissement
gh auth status                     # compte deathminecraftyt-a11y actif
df -h .                            # clone craft-libs ~197 Mo + target/ par app
```

Porte : arbre propre, checkpoint noté dans le journal de la vague.
Rollback : sans objet (lecture seule).

## Phase 1 — Fork (après décision Nlox n°1)

```bash
gh repo fork storytold/craft-libs --clone=false   # ou bouton Fork GitHub
gh repo view deathminecraftyt-a11y/craft-libs \
  --json nameWithOwner,isFork,parent,defaultBranchRef
# preuve attendue : isFork=true, parent=storytold/craft-libs, main
```

Réglages immédiats du fork : **désactiver GitHub Actions** dans le fork
(les workflows amont hérités ne doivent pas tourner/coûter chez Nlox),
protection de `main` (pas de force-push), description « Fork YourCut de
storytold/craft-libs (Apache-2.0) — patchs Quantum sur branche yourcut ».
Ne pas renommer, ne pas retirer LICENSE/NOTICE. Aucune app ne pointe
encore vers le fork à ce stade.

Porte : sortie `gh repo view` ci-dessus + capture/réglage Actions off.
Rollback : supprimer le fork (aucun consommateur ne le référence).

## Phase 2 — Choisir la rev cible par ascendance (clone séparé)

```bash
git clone --filter=blob:none https://github.com/deathminecraftyt-a11y/craft-libs.git /tmp/craft-libs
cd /tmp/craft-libs
git remote add upstream https://github.com/storytold/craft-libs.git
git fetch upstream main
for r in 52b9746cbc2f5e2952f63bedda247643cd0614fa \
         a754ce614e68eaa6f767c8ede383085666f89264 \
         abe14c9628064da59e386335f6ae2a4ecc97b016; do
  git cat-file -e "$r^{commit}" && git log -1 --format='%H %cI %s' "$r"
done
# matrice d'ascendance (6 paires)
for a in 52b9746 a754ce6 abe14c9; do for b in 52b9746 a754ce6 abe14c9; do
  [ "$a" = "$b" ] || { git merge-base --is-ancestor $a $b \
    && echo "$a ancêtre de $b" || echo "$a PAS ancêtre de $b"; }
done; done
```

Arbre de décision : si une rev descend des deux autres → candidate.
Sinon, première rev de `upstream/main` descendant des trois
(`git merge-base` commun + `git rev-list --count`), sinon `main` amont
du jour **épinglée par SHA** (jamais « main » flottant). Consigner dans
`README.md` : rev cible, dates, matrice, raison — avant tout changement
d'app. Lire ensuite le tuple que craft-libs épingle lui-même à la rev
cible (ce sont les cibles egui/winit/cpal, pas un choix par app) :

```bash
git show <REV_CIBLE>:Cargo.toml | grep -E 'storytold/(egui|winit|cpal)|rev ='
git ls-tree --name-only <REV_CIBLE>            # crates présentes
git show <REV_CIBLE>:Cargo.toml | grep -E 'hayro|krilla|linesweeper|vello'
```

Vérifier en particulier les versions des patchs crates-io attendues par
les apps (hayro-syntax `=0.7.2`, hayro-jbig2 `=0.3.0`, linesweeper
`=0.5.0`) : absentes ou différentes à la rev cible = arrêt, rapport,
pas d'improvisation (un patch inutilisé casse le build Nix vendoré
signalé par EffectCraft).

Porte : rev cible + tuple + preuve d'ascendance consignés.
Rollback : supprimer `/tmp/craft-libs`, rien d'autre n'a bougé.

## Phase 3 — Généraliser le script de contrôle (avant toute URL fork)

Hors zone `docs/craft-libs/` (`scripts/`, intégrateur) : rendre
`check-craft-libs.sh` agnostique du propriétaire — regex
`github.com/(storytold|deathminecraftyt-a11y)/craft-libs` pour les
déclarations et le lock, et signaler un mélange d'URL entre apps comme
échec. Preuve : sortie identique à l'état actuel (code 0 défaut,
code 1 `--strict-aligned`) avant/après, plus un test sur copie
temporaire avec URL fork substituée. Sans cette phase, la phase 5 est
interdite.

## Phase 4 — Aligner les revs, une app à la fois (URL storytold inchangée)

Ordre : **SoundCraft** (55 crates, 0 patch) → **EffectCraft** (82,
pin filmcraft) → **FilmCraft** (117, 10 patchs). Une branche
`sync/craft-libs-<cible-courte>-<app>` et un commit par app, aucun
changement fonctionnel mélangé. Mécanique identique par app (exemple
SoundCraft ; fichiers porteurs listés au README §1) :

```bash
cd ~/workspace/YourCut-ai
git switch -c sync/craft-libs-<cible-courte>-soundcraft
grep -rc 'abe14c9628064da59e386335f6ae2a4ecc97b016' \
  craft/soundcraft/Cargo.toml craft/soundcraft/apps/soundcraft-web/Cargo.toml
# attendu : 23 + 1 = 24 occurrences
sed -i 's/abe14c9628064da59e386335f6ae2a4ecc97b016/<REV_CIBLE>/g' \
  craft/soundcraft/Cargo.toml craft/soundcraft/apps/soundcraft-web/Cargo.toml
# idem egui/winit/cpal si le tuple cible diffère (rev entières, mêmes fichiers)
git diff --stat   # seuls les Cargo.toml listés doivent apparaître
cd craft/soundcraft
cargo check --workspace --locked   # DOIT échouer : lock périmé (preuve)
cargo check --workspace            # régénération minimale du lock
git diff Cargo.lock | grep -E '^[+-]source' | sort | uniq -c
```

Audit du diff lock obligatoire : seules les sources
craft-libs/egui/winit (et filmcraft pour EffectCraft) bougent ; tout
bump crates.io parasite = retour arrière (`git checkout -- Cargo.lock`)
et `cargo update -p <crate>` ciblé, jamais `cargo generate-lockfile`.

EffectCraft, cas spécial : traiter le pin filmcraft `0b5bcb0…` dans un
commit **préalable séparé** (aligner sur le FilmCraft importé
`c4e987c…` ou justifier le maintien), puis vérifier l'absence de
doublons de crates craft-* à deux revs dans le lock
(`grep 'source = "git+https://github.com/storytold/craft-libs' Cargo.lock
| sort | uniq -c` : une seule rev).

Portes par app (toutes exigées, sinon arrêt + rapport, pas de
« alignée » déclarée) : `check-craft-libs.sh` code 0 avec la rev cible
pour l'app traitée (`--expect` ne sert qu'en fin de phase 4 : il teste
les 3 apps à la fois), `cargo check --workspace --locked`,
`cargo build --release --locked -p <app> -p <app>-cli` (miroir CI),
`<app>-cli --version` + nombre de commandes inchangé ou diff catalogue
relu (règle catalogue fermé, `docs/SYNC-UPSTREAM.md` étape 3), tests
ciblés thème/UI, capture clair/sombre, build web/WASM pour
filmcraft-web/soundcraft-web. Preuves consignées (sorties, SHA de
commit) dans le journal de vague.

Rollback par app : `git revert <commit app>` — les autres apps et le
fork ne bougent pas.

## Phase 5 — Basculer l'URL vers le fork, à rev identique

Seulement quand les 3 apps sont alignées et vertes, et la phase 3
faite. Un commit par app (ou un seul si le diff est purement
mécanique, à trancher à l'intégration) :

```bash
sed -i 's|github.com/storytold/craft-libs|github.com/deathminecraftyt-a11y/craft-libs|g' \
  <fichiers porteurs de l'app>   # rev inchangée : le commit existe dans le fork
cargo check --workspace          # lock : seul le propriétaire de la source change
git diff Cargo.lock | grep -E '^[+-]source' | sort | uniq -c
bash scripts/check-craft-libs.sh --strict-aligned   # doit passer code 0
```

Mettre à jour dans le même pas : `README.md` (rev cible + URL fork),
`docs/MODIFICATIONS-CRAFT.md`, `NOTICE`/`THIRD-PARTY.md` via
`scripts/licences.sh`, commentaire CI cache
(`ci-yourcut.yml` : « revs divergent » devient faux ; clés de cache par
app conservées). Activer alors `--strict-aligned` comme étape CI
permanente (hors zone, intégrateur) : toute divergence future casse la
CI au lieu de se découvrir à l'audit.

Rollback : revert du/des commits URL — retour à storytold, même rev,
zéro perte.

## Phase 6 — Branche `yourcut` du fork et patch thème (séparée)

Dans le fork : branche `yourcut` créée **depuis la rev cible adoptée**,
patch `quantum.royal` minimal dans `craft-theme`/`craft-ui` (point
d'extension à lire dans le code réel de craft-libs, supposé `RootEnv`
par l'étape 5 — non vérifié), tag immuable `yourcut-<rev courte>` à
chaque rev adoptée, jamais de force-push sur une rev adoptée par les
apps. Les apps épinglent ensuite le SHA du commit patché (pas le nom
de branche). Sync amont ultérieure : merge de `upstream/main` dans
`yourcut` (préserve les SHA adoptés), re-test des 3 apps dans la même
vague, un déplacement de rev = sa propre PR (règle amont SoundCraft
`AGENTS.md` §10). Modifications listées (Apache-2.0 §4b) comme pour
les apps ; marques ArtCraft jamais réintroduites.

## Risques

| Risque | Détection | Mitigation / arrêt |
|---|---|---|
| Rupture d'API alpha entre revs (48 crates communes aux 3 locks) | `cargo check` phase 4, app par app | Ordre petit→gros graphe ; correctifs d'adaptation en commits séparés du déplacement de rev ; coût non mesuré à ce jour |
| Tuple egui/winit incohérent → deux egui dans un graphe | diff lock, erreurs de types egui | Tuple lu dans craft-libs à la rev cible (phase 2), jamais choisi par app |
| Patchs hayro/krilla/linesweeper/vello absents ou version différente à la cible | contrôle phase 2 | Arrêt avant phase 4 ; patch inutilisé = build Nix vendoré cassé |
| Conflit EffectCraft ↔ pin filmcraft `0b5bcb0…` | doublons craft-* au lock | Commit préalable séparé, contrôle d'unicité de rev |
| Churn crates.io dans le lock | audit `git diff Cargo.lock` | Revert lock + `cargo update -p` ciblé ; `generate-lockfile` interdit |
| Script de contrôle aveugle après bascule URL | phase 3 + test copie | Phase 5 interdite sans phase 3 prouvée |
| Workflows hérités tournant dans le fork (coût, bruit) | onglet Actions du fork | Actions désactivées dès la phase 1 |
| Fetch git ~197 Mo en CI, timeouts/cache | durée CI phase 4/5 | Cache Cargo par app déjà en place ; mesurer le premier run, ne pas partager les clés entre apps |
| Licence/marques : NOTICE retiré, marque ArtCraft réintroduite | diff licences phase 5/6 | LICENSE/NOTICE conservés, §4b, `licences.sh` relancé |
| Rust 1.95 absent localement → preuves impossibles hors CI | phase 0 | Décision Nlox n°3 ; ne jamais déclarer « compilé » sur la seule foi du diff |
| Rev cible déjà dépassée par l'amont pendant l'alignement | `git fetch upstream` | On finit sur la rev épinglée testée ; la suivante suit la cadence hebdo `SYNC-UPSTREAM.md` |

## Non vérifié (à ne pas présenter comme acquis)

- Ascendance/dates relatives des 3 revs actuelles (pas de clone fait).
- Contenu de craft-libs aux revs concernées (tuple egui/winit/cpal
  épinglé par craft-libs, versions des patchs, point d'extension thème).
- Compilation d'une app sur une rev autre que la sienne ; coût réel
  d'adaptation API.
- Réglages exacts du fork (Actions, protection) tant qu'il n'existe pas.

## Définition de « terminé »

Les 3 apps sur la même rev craft-libs via l'URL du fork,
`check-craft-libs.sh --strict-aligned` vert en local **et** en CI,
builds CLI+GUI `--locked` verts par app avec sorties consignées,
catalogues de commandes sans élargissement, captures clair/sombre
relues, docs (`README.md` craft-libs, MODIFICATIONS, NOTICE/THIRD-PARTY)
à jour. Tout élément manquant = état partiel rapporté tel quel.

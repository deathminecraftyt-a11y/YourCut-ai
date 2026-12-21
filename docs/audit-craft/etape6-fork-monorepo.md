# Étape 6 — Structure fork / monorepo YourCut (préparation, aucun import)

Agent 1/3, skill `evidence-based-completion`. Décision de Nlox (2026-12-21) :
les Craft en premier, les autres moteurs en rajout, style Quantum.
Ce rapport prépare la structure ; **aucun code Craft n'est importé ici,
aucun push**.

## Preuves relevées le 2026-12-21 (machine Muse)

| Dépôt upstream | Taille annoncée | Clone local `.cache/audit/` | HEAD audité | Structure |
|---|---|---|---|---|
| storytold/filmcraft | 63 Mo | 64 Mo | `c4e987c` | `apps/` filmcraft, filmcraft-cli, filmcraft-web ; 30 crates |
| storytold/effectcraft | 67 Mo | 68 Mo | `fac86c5` | `apps/` effectcraft, effectcraft-cli, effectcraft-web ; 30 crates |
| storytold/soundcraft | 19 Mo | clone incomplet au moment de l'audit | — | à revérifier avant import |
| storytold/craft-libs | ~195 Mo | non cloné | — | dépendance git épinglée par rev, Apache-2.0 |

- Chaque app est un workspace Cargo autonome (`Cargo.toml`/`Cargo.lock`
  racine, `crates/`, `apps/`, `LICENSE-APACHE`, `LICENSE-MIT`, `NOTICE`,
  `ATTRIBUTION.md`).
- Les deux workspaces audités dépendent de `storytold/craft-libs` en
  dépendance git épinglée, **à des rev différentes** (FilmCraft
  `52b9746…`, EffectCraft `a754ce6…`) : point de friction réel à traiter
  lors de l'import (aligner sur une rev commune testée, ou garder deux
  épinglages isolés par workspace).
- Crates FilmCraft notables : engine, edit, project, render, export,
  codecs, color, captions, audio-dsp, automation, interchange, ui-egui, tts.
- Crates EffectCraft notables : engine, effects, keyframe, track, sam2,
  segment, script, plugin, interchange, ui-egui, automation.
- Non vérifié : build Cargo (pas de toolchain Rust sur la machine au
  2026-12-21), structure interne SoundCraft, compatibilité des rev
  craft-libs entre les trois apps.

## Options de structure

### A. Monorepo unique avec import par sous-arbre (recommandée)
Un seul dépôt `YourCut-ai`, chaque Craft importé sous `craft/<app>/` avec
son historique préservé (`git subtree` ou import d'archive épinglée +
fichier `UPSTREAM.md` par app : dépôt, rev, date, licence). Avantages :
un seul endroit pour les agents, modifications Quantum visibles en diff,
synchronisation upstream par sous-arbre. Coût : dépôt ~150 Mo de sources
(+ craft-libs si vendu), clones plus lourds.

### B. Forks GitHub séparés + sous-modules
Forker filmcraft/effectcraft/soundcraft sous deathminecraftyt-a11y et les
référencer en sous-modules. Avantages : sync upstream native GitHub.
Inconvénients : 4 dépôts à coordonner, sous-modules pénibles sur mobile,
modifications Quantum éclatées, agents multi-dépôts.

### C. Snapshots vendus sans historique
Copier les sources à une rev donnée. Simple mais perd la traçabilité et
rend chaque mise à jour upstream manuelle et risquée. Écartée.

**Recommandation : A**, avec remotes upstream déclarés localement par
l'intégrateur (`upstream-filmcraft`, etc.) pour préparer les syncs, sans
jamais pousser vers storytold.

## Arborescence cible (après import, pas encore créée)

```text
YourCut-ai/
├─ LICENSE / NOTICE            licence YourCut + notices Craft conservées
├─ README.md / assets/         identité Y Nova Cut
├─ docs/                       OBJECTIFS, audits, étapes
├─ craft/
│  ├─ filmcraft/               workspace Cargo importé (apps+crates)
│  │  └─ UPSTREAM.md           dépôt, rev importée, licence, syncs
│  ├─ effectcraft/             idem
│  └─ soundcraft/              idem
├─ yourcut/                    code maison Nlox (licence YourCut)
│  ├─ core/                    projet JSON, journal, undo, QA
│  ├─ mcp/                     outils yourcut.* vers MCP Quantum
│  ├─ theme-quantum/           style bleu royal translucide, fonds modifiables
│  └─ engines/                 adaptateurs moteurs séparés (FFmpeg, Blender…)
├─ .github/workflows/          CI par workspace (paths filters)
└─ .gitignore                  .cache/, target/, médias de test lourds
```

Règles : le code maison vit dans `yourcut/`, jamais mélangé aux crates
Craft ; les modifications dans `craft/` restent minimales et listées dans
`UPSTREAM.md` (patchs Quantum) pour resynchroniser sans douleur ; les
notices Apache/MIT et `ATTRIBUTION.md` de chaque app sont conservées telles
quelles ; la licence sans vente de YourCut couvre le code maison et
l'ensemble distribué, le code Craft d'origine restant Apache/MIT.

## Synchronisation upstream storytold

1. Cadence : revue hebdomadaire des releases/commits des 3 apps (alpha très
   actif, pushs quotidiens constatés) ; import seulement de rev épinglées
   et testées, jamais de `main` flottant.
2. Procédure : branche `sync/<app>-<rev>`, import sous-arbre, résolution des
   conflits limitée aux patchs Quantum listés, tests du workspace concerné,
   preuve CLI (commandes, rendu démo) avant merge sur main.
3. craft-libs : épinglage unique décidé après test des deux rev actuelles ;
   ne pas vendrer ses ~195 Mo sans décision explicite.
4. Aucun push vers storytold, aucune PR upstream sans accord de Nlox.

## Zones exclusives agents (un écrivain par zone, un push à la fois)

| Zone | Périmètre | Règle |
|---|---|---|
| Intégrateur | racine, `docs/`, CI, merges, syncs upstream | seul à pousser sur main |
| Agent FilmCraft | `craft/filmcraft/` | patchs listés dans UPSTREAM.md |
| Agent EffectCraft | `craft/effectcraft/` | idem |
| Agent SoundCraft | `craft/soundcraft/` | idem |
| Agent noyau IA | `yourcut/core/`, `yourcut/mcp/` | aucune modification Craft directe |
| Agent style | `yourcut/theme-quantum/` + points d'accroche UI validés | style bleu royal translucide, fonds modifiables |
| Agent moteurs | `yourcut/engines/` | processus séparés, aucun code GPL copié |
| Agent QA | tests, preuves, captures | lecture seule sur le code |

Journal partagé : `docs/progress.md` (réservation de zone, rev upstream,
preuves) avant tout travail parallèle, comme la coordination Quantum.

## Procédure d'import future (à exécuter seulement sur accord de Nlox)

1. Revérifier SoundCraft (clone complet, HEAD, structure, licences).
2. Installer la toolchain Rust et prouver le build des 3 workspaces tels
   quels avant toute modification.
3. Importer chaque app en sous-arbre à rev épinglée, ajouter `UPSTREAM.md`,
   vérifier les notices et la taille du dépôt.
4. Preuve : CLI des 3 apps répond, rendu démo FilmCraft, tests ciblés.
5. Seulement ensuite : style Quantum, noyau IA, MCP.

## Non vérifié / limites

- SoundCraft non audité en interne (clone incomplet pendant l'audit).
- Aucun build Rust exécuté (toolchain absente) : la compilabilité des
  workspaces importés reste à prouver.
- Compatibilité des rev craft-libs entre apps non testée.
- Taille finale du monorepo et temps de clone mobile non mesurés.

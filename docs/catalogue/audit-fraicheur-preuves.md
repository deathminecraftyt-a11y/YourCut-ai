# Audit fraîcheur des preuves clés — YourCut AI by Quantum

- **Date de l'audit** : 2026-12-21, snapshot principal **16:53:53–16:53:57 CET** (Europe/Brussels)
- **Périmètre** : dépôt local `~/workspace/YourCut-ai`, lecture seule
- **Seule écriture** : ce fichier. Aucun commit, push, MCP, régénération de matrice/queue/index.
- **Effet propre** : les compteurs ci-dessous sont mesurés **avant** la création de ce fichier ; il ajoute ensuite +1 fichier à `docs/catalogue/` (niveau supérieur et récursif) et +1 fichier non suivi (mode `--untracked-files=all`).

## Verdict résumé

| Preuve | Valeur connue | Mesure 2026-12-21 16:53 CET | Écart |
|---|---|---|---|
| HEAD | `1709a719e73be2a49dd67ceb7f538b074afbe290` | identique | aucun |
| Rapports agents | 150/150 | 150 fichiers, numéros 1–150 complets, 150 JSON valides | aucun sur le nombre ; 20 noms non paddés (voir §2) |
| Matrice SHA-256 | `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521` | identique | aucun |
| Queue | — | 88 done / 62 missing / 0 invalid | **périmée** : contredit les 150 rapports présents (§4) |
| Notices craft-libs | 9/9 copiées localement | 9/9 présentes, non suivies par git | aucun sur la présence ; doublons de hash à noter (§5) |
| MSI Windows local | absent signalé | 0 fichier `.msi` dans le dépôt | confirmé absent localement (§6) |
| Docs catalogue / prototypes | — | 338 fichiers au niveau supérieur ; 368 dossiers `yourcut/catalogue/` | arbre en mouvement, compteurs déjà datés (§7) |
| État git | — | 0 staged, 211 modifiés non stagés, 55 entrées non suivies (2 041 fichiers en mode `all`) | HEAD ne représente pas l'arbre de travail (§8) |

## 1. HEAD

- Branche : `main`
- HEAD : `1709a719e73be2a49dd67ceb7f538b074afbe290`
- Dernier commit : 2026-12-21T13:18:06+00:00 (14:18:06 CET) — « CI partie par partie: 9 builds parallèles checkpoints, check fail-fast, cache-on-failure [skip ci] »
- `git status -sb` : `## main...origin/main` (aucun ahead/behind affiché par rapport à la référence locale `origin/main` ; aucun fetch effectué, donc fraîcheur distante non vérifiée).

## 2. Rapports agents — 150/150

- `docs/catalogue/agents/` : **150 fichiers** `agent-*.json`.
- Numérotation extraite des noms : 1 à 150, **aucun manquant, aucun doublon, aucun > 150**.
- **150/150 JSON parsables** (lecture + `json.loads`), 0 invalide.
- mtimes des rapports : de 2026-12-21 14:41:36 CET à 15:47:25 CET.
- Anomalie de nommage : **20 fichiers non paddés** sur 3 chiffres (ex. `agent-18.json` au lieu de `agent-018.json` ; liste mesurée : 18, 22, 43, 44, 45, 51, 55, 63, 86–93, 95, 97, 98, 99). Sans effet sur le comptage par numéro, mais tout outil cherchant le nom paddé exact les manquera.

## 3. Matrice 1320

- Fichier : `docs/catalogue/MATRICE-1320.md`, 475 250 octets, 1 481 lignes.
- SHA-256 mesuré : `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521` — **identique à la valeur connue**.
- mtime : 2026-12-21 15:47:35 CET.
- Non régénérée pendant cet audit (consigne respectée) ; son contenu (1 320 fonctionnalités classées) n'a pas été revalidé ligne à ligne, seul le hash prouve l'identité avec la version connue.

## 4. Queue — périmée, à ne pas citer comme état courant

- Fichier : `docs/catalogue/managers/queue.json`, 3 317 octets, SHA-256 `142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7`, mtime **2026-12-21 15:30:25 CET**.
- Contenu : `agents_done=88`, `agents_missing=62`, `agents_invalid=0`, 10 managers ; sommes internes cohérentes (done 88, missing 62, invalid 0).
- **Écart** : la queue annonce 62 agents manquants alors que les 150 rapports sont présents et valides (§2), dont des rapports modifiés jusqu'à 15:47:25 CET, après la queue. Elle est donc un instantané de 15:30, pas l'état de 16:53.
- Non régénérée pendant cet audit (consigne respectée).

## 5. Notices LICENSES/craft — 9/9 présentes, non suivies

9 fichiers `craft-libs-*` dans `LICENSES/craft/` (qui contient 16 fichiers au total ; `LICENSES/` en contient 10 au niveau supérieur). Tous copiés le 2026-12-21 à 16:22:04 CET, tous **non suivis par git** (`??`, §8) : présents localement, absents de HEAD.

| Fichier | Octets | SHA-256 |
|---|---:|---|
| `craft-libs-ATTRIBUTION-effectcraft-a754ce6.md` | 53 810 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| `craft-libs-ATTRIBUTION-filmcraft-52b9746.md` | 54 345 | `07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33` |
| `craft-libs-ATTRIBUTION-soundcraft-abe14c9.md` | 53 810 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| `craft-libs-MIT-effectcraft-a754ce6.txt` | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `craft-libs-MIT-filmcraft-52b9746.txt` | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `craft-libs-MIT-soundcraft-abe14c9.txt` | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `craft-libs-NOTICE-effectcraft-a754ce6.txt` | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `craft-libs-NOTICE-filmcraft-52b9746.txt` | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `craft-libs-NOTICE-soundcraft-abe14c9.txt` | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |

- **Doublons de contenu** : les 3 MIT sont identiques entre eux, les 3 NOTICE sont identiques entre eux, et l'ATTRIBUTION effectcraft est identique à celle de soundcraft (filmcraft diffère). Plausible si les trois Craft partagent les mêmes bibliothèques vendorées, mais cet audit n'a **pas** comparé ces copies à leurs sources amont : la présence et les hash locaux sont prouvés, pas l'exactitude de la copie par rapport à chaque Craft.

## 6. MSI Windows local — absent confirmé

- `find . -iname '*.msi'` sur tout le dépôt (y compris `.git/` et `.cache/`, ~16:52 CET) : **0 résultat**.
- Re-vérification au snapshot (parcours élagué `.git/.cache/__pycache__/target/node_modules`, 6 032 fichiers balayés) : **0 `.msi`**.
- `git ls-files` : aucun `.msi` suivi.
- Portée : absence prouvée **dans ce dépôt local uniquement**. La release GitHub / le MSI distant n'ont pas été vérifiés (aucun réseau, aucun MCP dans cette mission).

## 7. Docs catalogue et dossiers prototypes — compteurs datés, arbre en mouvement

Au snapshot 16:53:53 CET, avant création de ce fichier :

- `docs/catalogue/` niveau supérieur : **338 fichiers** (335 `.md`, 2 `.py`, 1 `.json`), dont 20 nommés `*prototype*` et 155 nommés `*-sim*`.
- `docs/catalogue/` récursif : **489 fichiers** (338 + 150 agents + 1 `managers/queue.json`) ; sous-dossiers : `agents/`, `managers/` uniquement.
- `docs/catalogue/INDEX.md` : 10 529 octets, SHA-256 `3f7a70c62f225f359b2e821c710db1b84b4b824155700f9e676a369c985529c2`, mtime 2026-12-21 16:00:41 CET. À 16:54:05 CET, 284 des 341 fichiers du niveau supérieur avaient un mtime postérieur à celui de l'INDEX : l'INDEX ne peut pas être supposé exhaustif pour les docs catalogue sans régénération/vérification (non faites ici).
- `yourcut/catalogue/` : **368 dossiers**, dont **150 `agent_001`–`agent_150`** et **218 autres dossiers prototypes/sim** ; 2 089 fichiers récursifs au snapshot.

**Preuve du mouvement pendant l'audit même** (autres agents actifs) :

- `docs/catalogue/` niveau supérieur : 330 fichiers à ~16:52:31 CET → 331 peu après → **338** à 16:53:53 CET → **341** à 16:54:05 CET.
- `yourcut/catalogue/` fichiers récursifs : 2 050 → 2 089 entre les deux mesures.
- Conséquence : tout compteur de cette section est un instantané de 16:53:53 CET, déjà dépassé à la lecture. Seuls HEAD, le hash matrice, les 150 agents et les 9 notices étaient stables sur la fenêtre observée.

## 8. État git résumé (aucun nom de fichier sensible listé)

Au snapshot 16:53:53 CET :

- **Staged : 0.**
- **Modifiés non stagés (suivis) : 211** (` M`).
- **Non suivis : 55 entrées** en mode normal (dossiers repliés, dont `docs/catalogue/` et `yourcut/catalogue/` entiers) ; **2 041 fichiers** en `--untracked-files=all`.
- Total porcelain mode normal : 266 entrées.
- Répartition par dossier de premier niveau (mode `all`) :
  - Modifiés : `craft` 131, `yourcut` 52, `packaging` 12, `.github` 5, `scripts` 4, `docs` 2, et 1 chacun pour `LICENSE`, `LICENSES`, `NOTICE`, `README.md`, `THIRD-PARTY.md`.
  - Non suivis : `yourcut` 1 461, `docs` 562, `LICENSES` 9 (les notices craft-libs du §5), `craft` 3, `scripts` 3, `packaging` 2, `assets` 1.
- Lecture : l'essentiel des preuves récentes (catalogue, prototypes, notices) vit **hors de HEAD**, en non suivi. Citer HEAD seul ne prouve donc ni le catalogue 150/150, ni la matrice, ni les notices.

## 9. Limites et non-vérifié

- Arbre en mouvement : voir §7 ; les compteurs docs/prototypes et git « all » vieillissent en minutes. HEAD/hash/agents/notices stables sur la fenêtre 16:52–16:54 CET seulement.
- Aucun fetch : fraîcheur de `origin/main` et état distant (release, MSI GitHub) non vérifiés.
- Contenu non revalidé : classification des 1 320 fonctionnalités, exactitude des notices vs sources amont, qualité des 150 rapports au-delà du parsing JSON.
- MSI : absence locale dans le dépôt seulement, pas sur toute la machine ni dans les releases.
- Aucune régénération (matrice, queue, index) et aucune écriture hors ce fichier, conformément à la zone exclusive.

## 10. Passe critique (auditeur hostile)

- « 150/150 » est vrai en fichiers présents et JSON valides, mais la queue officielle du dépôt dit encore 88/150 : quiconque lit `queue.json` conclura l'inverse. Régénérer la queue (hors cette mission) est le correctif.
- « Notices 9/9 » est vrai localement, mais elles sont non suivies : un clone propre ou un nettoyage les perd. Idem pour tout `docs/catalogue/` et `yourcut/catalogue/`.
- Les hash identiques MIT/NOTICE entre Craft méritent une comparaison aux sources avant de les présenter comme preuves par Craft.
- Les 20 rapports au nom non paddé casseront tout consommateur en nom exact `agent-NNN.json`.

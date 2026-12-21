# Manifeste de sauvegarde vague 3 — catalogue, prototypes, notices

Mesuré le **2026-12-21 entre 16:27:05 et 16:27:28 CET** (3 passes) dans
`~/workspace/YourCut-ai`, en **lecture seule** : comptages système de
fichiers et SHA-256 de contenu uniquement. **Aucune commande git**
(ni `status`, ni lecture d'état git re-mesurée ici), aucun test exécuté,
aucun code importé, aucun upload, aucun commit, aucun push, aucune
valeur de secret lue ni consignée. Seule écriture : ce fichier
(`docs/catalogue/manifest-vague-3.md`), **exclu de tous les agrégats**
(auto-référence impossible) ; il ajoute +1 `.md` à la racine de
`docs/catalogue/` après écriture. Sources lues : `checkpoint-vague-3.md`,
`manifest-sauvegarde.md` (instantané 15:54:34 CET),
`plan-corrections-qa-sauvegarde.md`.

> **Ce manifeste n'est pas une sauvegarde et n'est pas un gel.** Il
> contient des empreintes permettant de *vérifier* une copie, pas de la
> reconstruire. L'arbre écrivait pendant la mesure (voir passes
> ci-dessous) : les agrégats des classes en mouvement sont datés et déjà
> périmés à l'écriture. Avant toute sauvegarde réelle, régénérer ce
> manifeste sur un arbre gelé, selon P0-A de
> `plan-corrections-qa-sauvegarde.md` (instantané figé + égalité
> octets scannés = octets sauvegardés).

## Méthode d'agrégat

Hash agrégé = SHA-256 du texte formé des lignes `<sha256>  <chemin>\n`
(deux espaces, format `sha256sum`), chemins relatifs à la racine du
dépôt, triés en ordre d'octets (`LC_ALL=C sort`) — même définition que
`manifest-sauvegarde.md`, donc comparable à ses agrégats de 15:54.
Prototypes : `__pycache__/` et `*.pyc` exclus de l'agrégat principal,
comptés séparément comme classe cache.

## Arbre en mouvement — 3 passes en 23 secondes

| Compteur | Passe 1 16:27:05 | Passe 2 16:27:16 | Passe 3 16:27:25 (référence) |
|---|---:|---:|---:|
| `docs/catalogue/` récursif (fichiers) | 309 | 310 | **310** |
| — octets | 4 021 650 | 4 028 322 | **4 044 669** |
| `yourcut/catalogue/` hors cache (fichiers) | 736 | 739 | **744** |
| — octets | 4 604 855 | 4 630 273 | **4 672 988** |
| `__pycache__/*.pyc` prototypes | 398 | 402 | **404** |
| Rapports `docs/catalogue/agents/` | 150 | 150 | **150 (agrégat identique)** |
| `LICENSES/` récursif | 26 | 26 | **26 (agrégat identique)** |

Référence `checkpoint-vague-3.md` passe 2 (16:26:08, ~80 s avant) :
303 docs, 718 prototypes hors cache, 198 dossiers. En ~80 s :
**+7 docs, +26 prototypes, +4 dossiers**. Des fichiers étaient modifiés
à la seconde même des passes (ex. passe 1 :
`yourcut/catalogue/effect_catalogue_v2/{catalogue.py,
test_effect_catalogue_v2.py}` à 16:27:09). Les agrégats docs/prototypes
ci-dessous décrivent donc un état traversé pendant la passe 3, pas un
instant figé ; seuls les agrégats marqués « stable » sont identiques sur
les 3 passes.

## Classe 1 — Catalogue docs : `docs/catalogue/` (passe 3)

| Ensemble | Fichiers | Octets | SHA-256 agrégé | État |
|---|---:|---:|---|---|
| Racine (156 `.md`, 1 `.json`, 2 `.py`) | 159 | 2 943 795 | `234c3818c1be5caa170681c8baba8b2a5a22e22b8f79b41718b1e12789bdf876` | en mouvement |
| `agents/` (150 `.json`) | 150 | 1 097 557 | `49e842e78e6ceb699f03d6573e424577594bc292367f54d001be3bc1110a51ca` | **stable** |
| `managers/` (1 `.json`) | 1 | 3 317 | `c32765c67cfb0b7d37548268578a57ea62413a09448674d296cebecda4a41d3f` | stable (passe 1 = 3) |
| **Récursif total** (156 `.md`, 152 `.json`, 2 `.py`) | **310** | **4 044 669** | `a55c3e813bfc3bf27842cf19203bcf04c1c7d3372dd72f5322109f05227acb8d` | en mouvement |

- Rapports agents : **150/150**, numéros 1–150 complets, 0 manquant
  (vérifié passe 1) ; agrégat **identique** à celui de
  `manifest-sauvegarde.md` (15:54) — classe inchangée depuis.
- Évolution depuis 15:54 : 188 → 310 fichiers récursifs (+122, dont
  `.md` racine 34 → 156) ; l'agrégat 15:54
  (`c2c431c4…`) ne décrit plus l'arbre.
- Seuls sous-dossiers : `agents/` et `managers/`. Aucun lien
  symbolique dans tout le périmètre mesuré.

## Classe 2 — Prototypes : `yourcut/catalogue/` (passe 3, hors cache)

**202 dossiers** de premier niveau, 744 fichiers
(577 `.py`, 151 `.json`, 16 `.md`), 0 fichier à la racine du dossier.

| Catégorie | Dossiers | Fichiers | Octets | SHA-256 agrégé | État |
|---|---:|---:|---:|---|---|
| `agent_001`…`agent_150` (380 `.py`, 149 `.json`, 8 `.md`) | 150 | 537 | 2 151 397 | `6baf8e1ee2cf81fe6ac3d071fdac55300ae7efde6d5594f7f260697b0137411b` | **stable** |
| `p0_*` (26 `.py`) | 8 | 26 | 271 546 | `ed07bb648094675217c70119b6a129d39e91b58e4d853a0ee7fea0cade1a220d` | **stable** |
| `p1_*` (31 `.py`, 1 `.json`, 1 `.md`) | 6 | 33 | 504 729 | `71fd20367d22e8476264214919904853ce87e5b07419d32f4ae6d880d26a83cf` | **stable** |
| autres (140 `.py`, 1 `.json`, 7 `.md`) | 38 | 148 | 1 745 169 | `f0376b262bdcd42e05ac9d3ea4bf8da472a1586e64eca49209f464ac15172d03` | en mouvement |
| **Total hors cache** | **202** | **744** | **4 672 988** | `f2732354914a3bbf7bb26bf9f05dc29f23429a77fe47a5704d653b8623d20e91` | en mouvement |
| Cache `__pycache__/*.pyc` (exclu ci-dessus) | — | 404 | 3 219 993 | `88a9cfcd0de4d6b7ced344f36a00462838d08efb7b110b25e42b70a0c319d07b` | en mouvement |
| Total sur disque (cache inclus) | — | 1 148 | 7 892 834 | `5304aeaa1e4bf8e787c3068e5dee8c807a35efc2aed2bda59fb7883f98f3d57b` | en mouvement |

- `agent_*`, `p0_*`, `p1_*` : agrégats **identiques** à
  `manifest-sauvegarde.md` (15:54) — inchangés depuis. Toute la
  croissance est dans « autres » : 0 dossier à 15:54 (596 prototypes),
  34 dossiers au checkpoint 16:26, **38 dossiers / 148 fichiers** ici.
- Les 38 « autres » (passe 3) : `ai_tool_golden96`, `ai_tool_mapping`,
  `ai_tool_mapping_v2`, `ai_tool_migration_sim`, `alias_outils`,
  `approval_chain_sim`, `approval_policy`, `approval_scopes`,
  `approval_verifier`, `approval_verifier_v2`, `ci_gate`,
  `cloture_managers_v2`, `effect_catalogue`, `effect_catalogue_v2`,
  `g1_processus`, `g1_processus_v2`, `index_generator`,
  `jobs_idempotence_v2`, `jti_store`, `jti_store_v2`, `manifest_diff`,
  `matrix_builder_v2`, `normalisation_imports`,
  `normalisation_imports_v2`, `notices_bundle`, `notices_bundle_gate`,
  `notices_collecteur`, `queue_alignement`, `registre_outils`,
  `registre_outils_v2`, `release_notes_gate`, `renommage_rapports`,
  `resolution_matrice`, `spec_migration_sim`, `spec_normalizer`,
  `spec_normalizer_v2`, `statuts_correction_sim`, `validateur_matrice`.
- 32 fichiers vides dans le périmètre (passe 1 : tous des
  `__init__.py`, 22 sous `agent_*`, 10 sous `tests/` de prototypes).
  Aucun test exécuté ici : les comptes `def test_` du checkpoint
  (2 157 à 16:26) sont statiques, non re-mesurés, déjà dépassés.

## Classe 3 — Notices : `LICENSES/` + `NOTICE` (stable sur 3 passes)

| Ensemble | Fichiers | Octets | SHA-256 agrégé |
|---|---:|---:|---|
| `LICENSES/` racine (9 `.txt`, 1 `.md`) | 10 | 43 534 | `9aa4ecc5f9923771b6c11c4c4757df61b926f684a1bcc6e513de74891a7218af` |
| `LICENSES/craft/` (10 `.txt`, 6 `.md`) | 16 | 458 356 | `476e29435ed4ac15e7fe0a7d80864e2aa22cd68e681d0105ed563e27e3b456da` |
| — dont 9 `craft-libs-*` copiés | 9 | 305 650 | `4acc3d2f0a4c9669c565012131f74b439aa87f6fa9f2eaf81ff59f036cab64b3` |
| **`LICENSES/` récursif** (19 `.txt`, 7 `.md`) | **26** | **501 890** | `a4f6cd43bd3d6fc10e2d7810f61a837b4f82b9e2a8f0a3c123a672ea17d2c801` |
| `NOTICE` (racine dépôt, hors `LICENSES/`) | 1 | 2 528 | sha256 fichier `67ae50913c1cd3011588b860eebdcdbc7ac3befad9c7df971181b26d8f46ab7a` |

Détail individuel (passe 1, confirmé par l'agrégat stable) :

| Fichier | Octets | SHA-256 |
|---|---:|---|
| `LICENSES/Apache-2.0.txt` | 10 174 | `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594` |
| `LICENSES/MIT-effectcraft.txt` | 1 124 | `2da01426cc958cdac55d837acf12ea2966c5b022897be58fca2f09bcc749a563` |
| `LICENSES/MIT-filmcraft.txt` | 1 101 | `d2d8416f0883694c23b473e26372506e9e11f5f41b55a92b7388dab921d9a207` |
| `LICENSES/MIT-soundcraft.txt` | 1 102 | `6aff3a3f0d8eb4c2d4fca151a00cdf26d8ff3020889402a453381a12dba3381e` |
| `LICENSES/OFL-Inter.txt` | 4 380 | `262481e844521b326f5ecd053e59b98c8b2da78c8ee1bdbb6e8174305e54935a` |
| `LICENSES/OFL-JetBrainsMono.txt` | 4 399 | `a76abf002c49097d146e86740a3105a5d00450b1592e820a1109a8c5680cd697` |
| `LICENSES/OFL-NotoSansSC.txt` | 4 391 | `45c2dd6cbbc0c01555834372b4c18e846dd0204a8ac6acfae06bfadfcba51949` |
| `LICENSES/OFL-NotoSansSymbols2.txt` | 4 383 | `b118dd41337806a5d4797052c77caf3bd096aed783e5eb21b4d11154351e1ac0` |
| `LICENSES/OFL-NotoSerif.txt` | 4 396 | `cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a` |
| `LICENSES/README.md` | 8 084 | `08b1a596c87e821cff475740b449f10b5c18b7ba642c92a048a3d5fa6bd62780` |
| `LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md` | 53 810 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| `LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md` | 54 345 | `07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33` |
| `LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md` | 53 810 | `4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e` |
| `LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt` | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt` | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt` | 1 102 | `2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26` |
| `LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt` | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt` | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt` | 46 793 | `03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54` |
| `LICENSES/craft/effectcraft-ATTRIBUTION.md` | 23 756 | `3536f67bba957a78ddc6647cf7dba526771c98a49cb8016dcdad1706a225d880` |
| `LICENSES/craft/effectcraft-NOTICE.txt` | 41 584 | `c58ac9346a351aa89bfea9947c1af073b93e6454f0f907b5769a748870e92fbf` |
| `LICENSES/craft/effectcraft-sam2-NOTICE.txt` | 687 | `8cdddb5b0a6cb27f2fe43363160dc985f29dbb6bb0fd79ce2e60dd6ad6ba8d42` |
| `LICENSES/craft/filmcraft-ATTRIBUTION.md` | 33 531 | `d6192075ab2acbeb11ea291979aa6d4b91a20ad3e4da91ef23dae1212043a575` |
| `LICENSES/craft/filmcraft-NOTICE.txt` | 26 640 | `2934862f76e288c072dc0e235efc318e5518cbac612a0bbfbf30b5347dee47bc` |
| `LICENSES/craft/soundcraft-ATTRIBUTION.md` | 6 115 | `35f1f1397f52f77c9a49ccd797deb0ac00309edbaef2393ebc03280c47ffe6e2` |
| `LICENSES/craft/soundcraft-NOTICE.txt` | 20 393 | `c63606774461e0513655ebaad4896e31a5199c22916fe2690540954f0ff3cbaf` |

Les 9 `craft-libs-*` sont présents (3 apps × ATTRIBUTION/NOTICE/MIT),
conformes aux tailles/hashes cités par `checkpoint-vague-3.md`.
**Non prouvé ici** : embarquement dans un installeur/bundle livré,
complétude juridique des notices (réserves forks storytold egui/CPAL et
relecture juridique ouvertes selon les rapports sources).

## Fichiers clés (SHA-256 individuel, passe 1 16:27:05)

| Fichier | Octets | SHA-256 |
|---|---:|---|
| `docs/catalogue/MATRICE-1320.md` | 475 250 | `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521` |
| `docs/catalogue/catalogue-fonctionnalites-1320.md` | 43 914 | `da0e6fcd74b61e15e3f5b56ee5b54aa3dbf5c39390b45a99ad9ab8a7ce6f0ebc` |
| `docs/catalogue/slices-150.json` | 179 498 | `c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4` |
| `docs/catalogue/INDEX.md` | 10 529 | `3f7a70c62f225f359b2e821c710db1b84b4b824155700f9e676a369c985529c2` |
| `docs/catalogue/checkpoint-vague-3.md` | 9 742 | `fd6ca32b5cefb26503496d247e68186ec721eed734d449b4db9e8a956e531aa0` |
| `docs/catalogue/manifest-sauvegarde.md` | 8 131 | `74cab06b52266520a4aac635ff596ef824b05f83b624a5dcd035c9713e20e01d` |
| `docs/catalogue/plan-corrections-qa-sauvegarde.md` | 26 414 | `e692950d3e29c296dbbbfa2e15bf3064a5ae7425853b82da2424b98656ae270c` |
| `docs/catalogue/decisions-nlox-v3.md` | 15 803 | `8a7a0f0399f465cd9017c82d2445f1ac63c2a0b1d6ff26d5f0cef68ced08ba7e` |
| `docs/catalogue/build_matrix.py` | 2 439 | `f73651e89b84cfcde676474d36ecbd296d89074099261d96d2984bda0df17e7d` |
| `docs/catalogue/queue_manager.py` | 1 812 | `4418bcd62e6838e47ddf0468cafea5bae485df54e46cd8dcdfab1c7add96eeff` |
| `docs/catalogue/managers/queue.json` | 3 317 | `142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7` |

`MATRICE-1320.md`, sa source, `slices-150.json`, `build_matrix.py`,
`queue_manager.py`, `queue.json` : hashes **identiques** à
`manifest-sauvegarde.md` (15:54). `INDEX.md` inchangé depuis 16:00 —
antérieur à la vague 3, à régénérer avant de s'y fier (checkpoint).

## Périmètre combiné (passe 3)

`docs/catalogue/` + `yourcut/catalogue/` hors cache + `LICENSES/` +
`NOTICE`, ce manifeste exclu : **1 081 fichiers, 9 222 928 octets**
(579 `.py`, 303 `.json`, 179 `.md`, 19 `.txt`, 1 sans extension),
agrégé `6810ff422733592d10d4f2ca548a8a4e0fe5bcfb349ba5716b9940ffb097d95a`.
Avec ce fichier : 1 082 fichiers à sauvegarder pour ce périmètre —
chiffre déjà périmé (arbre en mouvement).

## ⚠️ Ignorés git : NON MESURÉS dans cette tâche

**Aucune commande git n'a été lancée** (consigne de la tâche) : le total
des fichiers ignorés, leur répartition par classe et tout état
staged/porcelain/HEAD **ne sont pas re-mesurés ici** et ne doivent pas
être déduits des chiffres ci-dessus. Seule classe de type cache mesurée
au système de fichiers : les 404 `__pycache__/*.pyc` des prototypes
(ci-dessus), régénérables en principe, verdict formel non prononcé ici.

Derniers chiffres connus, **datés, périssables, non confirmés ici** :
`plan-corrections-qa-sauvegarde.md` mesurait ~**50 570 ignorés** par
classe (`target/` 36 661 ; venvs `.cache/` 11 626 ; `__pycache__`/`.pyc`
535 ; `bench-target` 912 ; `yc-appearance` 549 ; `linux-install` 64 ;
`shorts-phase0` 61 ; `craft` 42 ; `home-fresh` 38 ; `models` 20 ;
`installers` 6 ; `audit`/`ci*`/`release-test*` et divers), porcelain
1 264 (211 modifiés, 1 053 non suivis), 0 stagé, HEAD
`1709a719e73be2a49dd67ceb7f538b074afbe290` cité aussi par
`checkpoint-vague-3.md` (lecture plain-file à 16:26). P0-C du plan de
corrections reste ouvert : aucune classe ignorée n'a de verdict
(régénérable justifié / tar des exclus / ABANDON signé) à ce jour.

## Hors périmètre et non vérifié

- **Hors périmètre** : tout le reste du dépôt (fichiers modifiés, autres
  zones non suivies, `target/`, `.cache/`, venvs, modèles, captures,
  moteurs, MCP…) — non inventorié ici, à sauvegarder séparément selon
  le plan de corrections.
- **Non vérifié** : contenu sémantique des 310 docs et 744 prototypes ;
  présence de secrets (aucun scan, contenu non lu hors les 3 sources) ;
  tests/CI (aucune exécution) ; état git frais et état distant ;
  embarquement des notices dans un artefact livré ; tout changement
  postérieur à 16:27:28 CET — les compteurs montaient encore, et ce
  fichier s'ajoute lui-même au périmètre.
- Aucune copie de sauvegarde créée, aucun upload/commit/push : le
  risque de perte reste ouvert jusqu'à l'exécution du plan corrigé
  (P0-A/B/C d'abord) ou d'un commit poussé décidé par Nlox (P0-1,
  `decisions-nlox-v3.md`, toujours sans réponse à 16:26).

## Vérification (lecture seule, sans git)

Depuis la racine du dépôt, agrégats recalculables par classe
(ce manifeste exclu ; un écart = arbre modifié depuis la passe 3,
attendu tant que la vague écrit) :

```bash
find docs/catalogue/agents -type f | LC_ALL=C sort | xargs sha256sum | sha256sum
# attendu stable : 49e842e78e6ceb699f03d6573e424577594bc292367f54d001be3bc1110a51ca (150 fichiers)
find LICENSES -type f | LC_ALL=C sort | xargs sha256sum | sha256sum
# attendu stable : a4f6cd43bd3d6fc10e2d7810f61a837b4f82b9e2a8f0a3c123a672ea17d2c801 (26 fichiers)
find docs/catalogue -type f ! -path docs/catalogue/manifest-vague-3.md \
  | LC_ALL=C sort | xargs sha256sum | sha256sum
# passe 3 : a55c3e813bfc3bf27842cf19203bcf04c1c7d3372dd72f5322109f05227acb8d (310 fichiers, périssable)
find yourcut/catalogue -type f ! -name '*.pyc' ! -path '*/__pycache__/*' \
  | LC_ALL=C sort | xargs sha256sum | sha256sum
# passe 3 : f2732354914a3bbf7bb26bf9f05dc29f23429a77fe47a5704d653b8623d20e91 (744 fichiers, périssable)
```

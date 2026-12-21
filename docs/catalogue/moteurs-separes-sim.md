# Contrat moteurs séparés — prototype pur (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/moteurs_separes_sim/`
(`__init__.py`, `contrat.py`, `test_contrat.py`) + ce document.
Aucun commit, aucun push, **aucun exécutable lancé**, aucun processus réel,
aucun branchement produit, MCP non touché (reste la dernière étape).

## Verdict en une phrase

Un contrat **simulé et testé en logique pure** qui refuse tout ce qui
n'est pas déclaré et épinglé — moteur, licence, version, hash, opération,
arguments typés, chemins, timeout, plafonds, environnement — et produit
un plan `argv` sans shell **jamais exécuté** par ce module. Il ne prouve
rien sur MLT, Blender, OBS ou Kdenlive réels.

## Contexte repris (lecture seule)

`docs/catalogue/synthese-p0-p1.md`, chantier MLT/processus : politique
pure existante non branchée ; trous ouverts cités — `melt` hors lanceur
borné, timeout sans plafond et **`NaN` désactive timeout et plafonds
dans `_proc`**, plafonds après `communicate()`, environnement parent
complet vers le coffre, extension MLT en denylist. Ce prototype attaque
le **contrat en amont** de ces lanceurs, pas les lanceurs eux-mêmes.
Règles du projet : moteurs GPL/AGPL séparés seulement (MLT, Blender,
OBS, Kdenlive), jamais de code copié, confinement processus G1
prototypé ailleurs, catalogue 1320.

## Le contrat

### Manifeste moteur (`ManifesteMoteur`, gelé)

- `engine_id` ASCII fermé ; moteur absent du `RegistreMoteurs` ⇒ refus
  `moteur_non_declare` ; doublon ⇒ refus.
- `licence_spdx` dans une liste fermée connue (GPL/LGPL/AGPL 2.x/3.x,
  `only`/`or-later`). Toute autre valeur — inconnue, inventée, `MIT`,
  `proprietary`, vide — ⇒ refus `licence_inconnue`. On ne devine jamais
  une licence ; en ajouter une exige une relecture datée.
- `separation` doit valoir `processus_separe` et `code_copie` doit être
  `False` ; liaison bibliothèque/statique ou code copié ⇒ refus.
- `sources_incluses` et `notice_incluse` obligatoires (`True` strict) :
  obligations GPL/AGPL/LGPL posées dès le manifeste.
- `version_epinglee` exacte `X.Y.Z[-pré][+build]` ; `latest`, `>=…`,
  `7.x`, `*`, `1.0.0-..` ⇒ refus `version_non_epinglee`.
- `sha256_binaire` : 64 hex minuscules, hash tout-zéro (placeholder)
  refusé. Si la demande fournit `binaire_observe` (fixture), version et
  hash doivent égaler l'épinglage, sinon refus.
- `executable` : basename seul, sans chemin, espace, métacaractère ni
  tiret initial. Opérations déclarées (1–32, noms uniques), champs
  typés (≤ 64, noms uniques).

### Arguments typés, sans shell, sans argument libre

- Demande à clés fermées : toute clé hors liste (`argv`, `command`,
  `shell`, `cwd`, `kill_groupe`, `drain_borne`…) ⇒ refus
  `demande_cle_libre`. Tout argument non déclaré ⇒ `argument_libre`.
- Types fermés : `asset_id`, `output_id`, `entier`, `reel`, `booleen`,
  `enum`, `texte_borne`. Types stricts (`bool` n'est pas un entier,
  `"1920"` n'est pas un nombre), bornes min/max finies, enum en liste
  fermée, requis vérifiés.
- `reel` non fini (`NaN`, `±inf`) ⇒ refus ; entier géant
  (`10**400`) ⇒ refus propre, sans exception fuyante.
- `texte_borne` : longueur plafonnée, jamais un chemin (`/`, `\`,
  `..`, `://`), jamais une option (tiret initial), aucun métacaractère
  shell ni caractère de contrôle (DEL inclus).
- Plan produit : `argv` tuple construit dans l'ordre déclaré,
  `--nom=valeur`, `shell=False`, `kill_groupe=True`, `drain_borne=True`
  non désactivables par la demande, `execute=False`.

### Chemins confinés par `asset_id`

- Aucun chemin brut accepté : seul `asset_<16-64 hex>` déclaré dans le
  `RegistreAssets` se résout, en `job/<job_id>/assets/<asset_id>/<nom>`.
  Chemin absolu, `../`, `file://`, asset non déclaré ⇒ refus.
- Déclaration d'asset : basename seul, extension en **allowlist** média
  (`.mp4`, `.wav`, `.png`, `.srt`, `.mlt`, `.blend`…) ; `.sh`/`.exe`
  refusés — allowlist, pas denylist (cf. trou MLT de la synthèse).
- `output_id` et `job_id` même format fermé ; sortie confinée en
  `job/<job_id>/output/…`, `cwd` confiné en `job/<job_id>/work`.

### Timeout, plafonds, environnement minimal

- `timeout_s` obligatoire, fini, entre 0,1 s et **3600 s** (plafond de
  la synthèse). `NaN`/`±inf`/`bool`/`str`/absent ⇒ refus
  `timeout_non_fini` : une limite ne peut pas être désactivée par
  `NaN`, le trou `_proc` signalé en P0.
- Plafonds obligatoires et entiers stricts : stdout/stderr ≤ 10 Mio,
  fichier de sortie ≤ 16 Gio ; `NaN`, flottant, 0, négatif, géant ⇒ refus.
- Environnement construit de zéro (jamais hérité du parent) :
  `PATH=/usr/bin:/bin`, `HOME`/`TMPDIR` confinés au job, `LANG`/`LC_ALL`,
  `TZ=UTC`. Seuls `LANG`/`LC_ALL`/`TZ` sont ajustables, vers des valeurs
  d'une liste fermée ; `PATH`, `HOME`, `LD_PRELOAD`, toute clé de secret
  (`*_API_KEY`, `*_SECRET_*`…) ⇒ refus `env_cle_refusee`.

### Fixtures

`manifestes_fixtures()` déclare MLT, Blender, OBS, Kdenlive avec
versions `1.0.0-fixture` et hash dérivés de chaînes de fixture.
**Ce ne sont ni des versions réelles, ni des binaires, ni des licences
revérifiées sur source officielle** : elles illustrent le contrat.

## Preuve exacte

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.moteurs_separes_sim.test_contrat
# Ran 39 tests in 0.011s — OK
```

39 tests : 5 positifs (plan MLT sans shell + env minimal, 4 fixtures,
binaire observé conforme, ajustement env fermé, optionnel absent) et
34 négatifs/régressions couvrant moteur non déclaré, opération non
déclarée, licence inconnue, séparation/code copié, sources/notice
absentes, version non épinglée, hash invalide/placeholder, exécutable
en chemin, doublons, binaire observé différent, argument libre, clés
libres (`argv`/`shell`/`kill_groupe=False`…), requis absent, types
stricts, réel `NaN`/`inf`, texte shell/chemin, chemins bruts et
traversal, asset non déclaré, extension refusée, timeout
`NaN`/`inf`/hors bornes, caps invalides, env secret/parent, demande
non-mapping, spécifications mal typées, et absence de tout lancement
dans le module (balayage source : ni `subprocess`, ni `os.system`,
ni `Popen`, ni `shell=True`).

## Passe critique (critic-loop) — failles trouvées puis corrigées

Sonde adversariale exécutée avant livraison, trois failles réelles
reproduites puis fermées à la racine, chacune avec test de régression :

1. **`job_id` avec `\n` final accepté** : `$` regex Python matche avant
   un newline final, le chemin confiné contenait un saut de ligne.
   Corrigé : `fullmatch` partout (12 sites).
2. **Timeout entier géant** (`10**400`) : `OverflowError` fuyante au
   lieu d'un refus. Corrigé : garde dans `_est_nombre_fini`.
3. **Valeur d'env non hashable** (`LANG: [...]`) : `TypeError` fuyante.
   Corrigé : types `str` exigés avant appartenance.
4. Durcissements associés : specs mutables refusées (listes au lieu de
   tuples pour opérations/champs/choix), `requis` booléen strict,
   version `1.0.0-..` refusée, DEL refusé dans le texte borné.

Performance : validation bornée (opérations/champs/texte plafonnés),
regex sans retour arrière catastrophique, aucun I/O.

## Non vérifié (explicite)

- **Aucun moteur réel** : ni MLT/`melt`, ni Blender, ni OBS, ni
  Kdenlive n'ont été installés, sondés ou lancés ; versions, hash et
  licences des fixtures sont fictifs/déclaratifs, non revérifiés sur
  source officielle (à faire avant tout embarquement, avec textes et
  sources dans l'installeur — chaîne licences de la synthèse).
- **Aucune exécution** : le plan n'est consommé par aucun lanceur ;
  confinement G1 réel (kill de groupe, drain en streaming, surveillance
  du fichier de sortie, plafonds pendant l'exécution), TOCTOU,
  symlinks/hardlinks, racine de job non inscriptible : non exercés.
- Aucun branchement produit (`engines/`, `_proc`, `craft_adapter`,
  previews, coffre non touchés) ; les trous P0 MLT/processus restent
  ouverts dans le produit livré.
- Windows/macOS réels, chemins et `PATH` de ces plateformes : le plan
  simule une forme POSIX ; non vérifié ailleurs.
- Valeur juridique des obligations de licence : posée en champs du
  manifeste, pas validée juridiquement.

## Intégration recommandée (plus tard, hors zone)

1. Relecture datée des licences/versions/hash réels par plateforme,
   sources + notices dans l'installeur, puis manifestes réels épinglés.
2. Lanceur borné unique consommant ce plan (melt compris), drain en
   streaming, kill de groupe, surveillance du fichier de sortie —
   preuves sur binaires réels.
3. Résolution `asset_id` sur le vrai système de fichiers avec contrat
   TOCTOU/hardlinks, `HOME`/`TMPDIR` confinés réels.
4. Exposition MCP `yourcut.*` en toute dernière étape seulement,
   derrière approbation, conformément à la règle du projet.

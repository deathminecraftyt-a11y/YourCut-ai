# P0 — MLT : chemins de ressources non confinés + processus externes (env / plafonds)

Audit Notion, vérifié sur le code le 2026-12-21 (~15:45 CET). Zone de ce
chantier : ce document + `yourcut/catalogue/p0_mlt/` (logique pure + tests).
**`engines/` n'a pas été touché** (équipes actives) : les correctifs à y
porter sont listés en §5, prêts à appliquer. Aucun commit.

Livrable de référence : `yourcut/catalogue/p0_mlt/policy.py` — politique
pure (aucun processus, aucun disque, aucun `os.environ` lu) + 35 tests
hostiles verts (`python3 -m unittest yourcut.catalogue.p0_mlt.test_policy`).
L'hôte injecte `realpath`, le mapping d'environnement parent et
l'exécution bornée ; la politique décide.

## 1. État constaté (déjà corrigé par les équipes actives)

| Surface | État | Preuve |
|---|---|---|
| Ressource fichier MLT (timeline JSON + XML relu) | Protocoles refusés (tout schéma), UNC/antislash/`?` refusés, extensions playlist/projet refusées, confinement sous `assets_root` après résolution des liens, racine **obligatoire** dès qu'un rendu ouvre des fichiers | `engines/mlt/interchange.py:91` (`validate_file_resource`), `engines/mlt/runner.py:163,246` (`require_assets_root=True`) |
| XML `.mlt` non fiable | Monde fermé : éléments/attributs/services en allowlist (`avformat`, `color`, `tone` ; filtres/transitions fermés), DOCTYPE/entités refusés, plafond 10 Mo, propriétés porteuses de chemin refusées | `engines/mlt/interchange.py:713,751` |
| Env enfant melt | Allowlist (pas d'héritage complet), interrupteurs headless forcés | `engines/mlt/runner.py:107,111` |
| ffmpeg / scènes / silences / blender / QA | Lanceur partagé borné : env allowlist, pas de shell, stdin fermé, timeout + kill du groupe, plafonds stdout/stderr **en streaming**, surveillance de la taille du fichier de sortie pendant l'encodage | `engines/_proc.py:101` (`run_bounded`), `qa/runner.py` |
| ffmpeg/ffprobe | `-protocol_whitelist file` sur probe et encodage ; `asset_id` opaque résolu dans un registre confiné | `engines/ffmpeg/engine.py:50,75,101` |
| Craft (MCP) | Env minimal, `HOME`/`TMPDIR` confinés dans la racine de travail, kill du groupe au timeout, timeout plafonné | `mcp/craft_adapter.py` (`execute`, `_check_timeout`) |
| Previews | Env `PATH` seul, timeout plafonné à 3600 s | `mcp/previews.py` (`Previews._run`) |

## 2. Écarts P0 restants

### P0-1 — `melt` contourne le lanceur borné : sortie non plafonnée, pas de kill de groupe, fichier de sortie non surveillé
`engines/mlt/runner.py:95` (probe) et `:195` (rendu) utilisent encore
`subprocess.run(capture_output=True)` : stdout/stderr sont bufferisés
**sans plafond** jusqu'à la fin du processus (un média hostile qui fait
inonder melt épuise la mémoire), le timeout ne tue que l'enfant direct
(les petits-enfants survivent), et la taille du fichier rendu n'est
vérifiée qu'après coup, sans borne haute (remplissage disque pendant un
rendu long). C'est exactement le trou que `engines/_proc.py` a fermé pour
ffmpeg — melt doit passer par `run_bounded(..., watch_files=[(sortie,
plafond)])`. Le probe aussi (plafond bas, ex. 64 Kio).

### P0-2 — Timeout non plafonné, et `NaN` désactive timeout et plafonds dans `_proc`
- `engines/mlt/runner.py:132` valide « positif et fini » mais **sans
  plafond** : `timeout_s=10**9` est accepté. Même absence de plafond dans
  les moteurs ffmpeg (3600 par défaut, libre en paramètre), scènes,
  silences, blender.
- `engines/_proc.py:101` garde `timeout_s <= 0` : avec `timeout_s=NaN`,
  la comparaison est fausse, le garde passe, la deadline vaut `NaN` et
  `monotonic() >= deadline` reste faux pour toujours — **timeout
  silencieusement désactivé**. Idem pour les plafonds : `len(buf) > NaN`
  est toujours faux. Vérifié par exécution le 2026-12-21.
  `probe_melt(timeout_s=...)` (`runner.py:90`) ne valide même pas.
- Correctif de référence : `policy.validate_timeout` (fini, `]0, 3600]`,
  bool refusé) et `policy.ProcessLimits` (caps entiers bornés, défauts
  alignés sur `_proc` : stdout 8 Mio, stderr 16 Mio).

### P0-3 — Plafonds vérifiés après `communicate()` = pas de plafond mémoire
- `mcp/craft_adapter.py:430` : `communicate()` bufferise tout, le plafond
  n'est contrôlé qu'après (le docstring du module l'admet). Un moteur
  Craft qui inonde stdout épuise la mémoire avant le refus.
- `mcp/previews.py` (`_run`) : même schéma, plafond 8 Mio après capture,
  pas de kill de groupe au timeout.
- `mcp/system_vault.py:77` : capture non bornée **et environnement parent
  hérité en entier** vers `security`/`secret-tool` (secrets compris),
  timeout fixe 30 s. Surface plus petite (argv interne fermé, secret par
  stdin), mais l'env complet contredit la règle « aucun secret hérité ».
- Modèle pur du drain borné : `policy.StreamCap` (mémoire conservée ≤
  limite quel que soit le débit, refus dès le dépassement) — c'est la
  sémantique que `run_bounded` applique déjà et que ces trois sites
  doivent adopter.

### P0-4 — MLT prend des chemins, pas des `asset_id` ; extension en denylist
Le confinement actuel est réel (§1) mais l'interface MLT reste « chemin
sous racine », là où ffmpeg/scènes/silences/voix imposent « `asset_id`
opaque → registre ». Deux conséquences :
- **Denylist d'extensions** : tout fichier sous la racine est une
  ressource acceptable, y compris `.env`, `.json`, une clé — si la
  racine est large (dossier projet), melt peut lire et ré-émettre du
  non-média. La politique de référence inverse en **allowlist média**
  (`policy.MEDIA_EXTENSIONS`), élargissable par configuration hôte
  uniquement, jamais par l'entrée IA.
- **Contenu sondé, pas seulement l'extension** : avformat sonde le format
  par le contenu ; une playlist/concat renommée `.mp4` peut référencer
  des URL distantes. Ni la denylist ni l'allowlist ne ferment cela :
  il faut en plus que le producteur n'ouvre que le fichier validé
  (options avformat fermées côté MLT à vérifier sur binaire réel, §6)
  et/ou un probe préalable `-protocol_whitelist file` rejetant les
  formats playlist/concat avant rendu.
- Référence : `policy.resolve_asset` / `validate_registry` (registre
  tout-ou-rien, entrées relatives uniquement — un registre contenant un
  chemin absolu ou une URL est refusé même s'il retombe sous la racine),
  `policy.validate_resource_ref` (tout schéma refusé, `-` initial, `~`,
  `?#`, UNC, antislash, extensions imbriquées).

## 3. Écarts P1

- **`HOME` hérité par melt** (`runner.py:107`) : melt/Qt/MLT peuvent lire
  config et plugins de l'utilisateur réel. Craft et Blender confinent
  déjà `HOME` dans le dossier de job ; melt doit faire pareil.
  `policy.minimal_env` n'hérite jamais `HOME` et ne l'accepte qu'en ajout
  hôte absolu (dossier de job).
- **`env_extra` de `_proc` trop permissif** (`engines/_proc.py:70`) :
  seuls les hooks chargeur/interpréteur sont refusés ; un appelant peut
  réintroduire `MLT_REPOSITORY`, `FREI0R_PATH`, `QT_PLUGIN_PATH`, `PATH`
  ou une clé API. `policy.minimal_env` passe en allowlist d'ajouts
  (valeurs fermées pour `SDL_*`/`QT_QPA_PLATFORM`/`PYTHONNOUSERSITE`,
  `HOME`/tmp absolus), tout le reste refusé explicitement.
- **`PATH` hérité tel quel** partout : une entrée `.` ou relative permet
  le détournement de binaire via le cwd. `policy.minimal_env` expurge
  entrées vides/`.`/relatives et déduplique.
- **TOCTOU liens symboliques** : validation puis ouverture par melt sont
  deux instants ; si l'entrée non fiable peut écrire dans la racine, elle
  peut échanger un lien entre les deux. Parade structurelle : racine =
  dossier de job non inscriptible par l'entrée, assets copiés/figés avant
  validation, ou ouverture par descripteur. À documenter dans le contrat
  d'appel, pas seulement dans le code.
- **Liens durs** : un hardlink sous la racine vers un fichier hors racine
  passe tout confinement par chemin. Même parade que ci-dessus (racine
  maîtrisée), plus allowlist média.
- **Previews ffprobe sans `-protocol_whitelist file`** (`mcp/previews.py`,
  `_probe`) : le chemin est local et absolu, mais l'alignement sur les
  moteurs coûte une option.
- **Windows** : kill de groupe incomplet dans `_proc` (`proc.kill()`
  seul) ; chemins `C:/...` refusés par le validateur MLT actuel (colon
  dans le premier segment) — la politique de référence les accepte en
  forme `C:/` et refuse `C:relative`, à confirmer sur machine Windows.

## 4. Politique de référence (`yourcut/catalogue/p0_mlt/`)

- `validate_asset_id` / `validate_output_name` : mêmes regex que les
  moteurs, erreur sans recopie de la valeur attaquante, noms réservés
  Windows refusés.
- `validate_assets_root` : absolue, normalisée, jamais `/`, jamais `~`,
  jamais relative (l'hôte résout d'abord).
- `validate_resource_ref` : protocoles tous refusés (liste documentaire
  `REFUSED_PROTOCOLS`), UNC/antislash/`?#`/`|`/contrôle/`-`/`~` refusés,
  extensions imbriquées refusées, allowlist média par défaut.
- `confine_resource(root, raw, realpath=...)` : confinement lexical puis,
  si l'hôte injecte `realpath`, revérification sur chemins réels
  (liens symboliques) ; échec de `realpath` = refus (fail-closed).
- `resolve_asset` / `validate_registry` : `asset_id` opaque → chemin
  confiné ; registre borné (10 000), tout-ou-rien.
- `minimal_env(parent, extra=...)` : allowlist parent, `PATH` expurgé,
  `HOME` jamais hérité, ajouts hôte en allowlist à valeurs fermées,
  hooks/secrets refusés explicitement.
- `ProcessLimits` : timeout `]0, 3600]` s (défaut 600), stdout 8 Mio,
  stderr 16 Mio (plafond dur 64 Mio/flux), fichier de sortie 8 Gio
  (défaut), stdin 1 Mio ; `NaN`/`inf`/bool/non-entier refusés.
- `StreamCap` : plafond en streaming, mémoire conservée bornée.
- `validate_argv` : argv sans shell, binaire en allowlist (nom nu ou
  chemin absolu, jamais `./melt`), NUL et tailles démesurées refusés.
- Deadline pure : `make_deadline` / `remaining_s` / `is_expired`,
  non-finis refusés.

Tests : 35, hostiles, sans processus ni disque (`realpath` et env
injectés) — protocoles (17 schémas + inventé), évasions `..`/absolu/
préfixe voisin (`assets2`), lien symbolique sortant, registre compromis,
secrets/hooks dans l'env, `PATH` piégé, timeout `NaN`/`inf`/10⁹,
plafond franchi en streaming et en un seul chunk géant, argv relatif.

## 5. Branchement attendu côté `engines/` (équipes actives, non fait ici)

1. `engines/mlt/runner.py` : remplacer les deux `subprocess.run(
   capture_output=True)` par `run_bounded` (probe : caps bas ; rendu :
   `watch_files=[(sortie, limits.max_output_file_bytes)]`, cwd = dossier
   du `.mlt` comme aujourd'hui). Valider le timeout du probe.
2. `engines/_proc.py` : valider timeout et caps comme
   `policy.ProcessLimits` (fini, plafonné, entier) — ferme le trou
   `NaN` ; passer `env_extra` en allowlist type `policy.minimal_env`
   (conserver les ajouts Blender : `HOME`, `BLENDER_USER_*`,
   `PYTHONNOUSERSITE=1`).
3. Plafonner le timeout partout où il est un paramètre (mlt, ffmpeg,
   scènes, silences, blender) à 3600 s ; défauts inchangés.
4. `engines/mlt/runner.py` env : `HOME`/`TMPDIR` forcés dans le dossier
   de job, `PATH` expurgé — ou adopter `policy.minimal_env` tel quel
   avec les interrupteurs headless en `extra`.
5. Interface MLT : à terme, `asset_id` + registre comme les autres
   moteurs ; en attendant, allowlist d'extensions média sur
   `validate_file_resource` et probe `-protocol_whitelist file`
   anti-playlist/concat avant rendu.
6. `mcp/craft_adapter.py`, `mcp/previews.py`, `mcp/system_vault.py` :
   drain borné en streaming (ou `run_bounded`), env minimal pour le
   coffre, `-protocol_whitelist file` dans le probe previews.

## 6. Non vérifié

- Aucun binaire `melt` exercé ici : le comportement réel du producteur
  avformat face à une playlist/concat renommée, et les options MLT qui le
  ferment, restent à prouver sur machine avec MLT installé.
- Windows/macOS réels : kill de groupe, chemins `C:/`, coffre système.
- Les numéros de ligne valent au 2026-12-21 ~15:45 CET ; `engines/` bouge
  en parallèle, revérifier avant d'appliquer le §5.
- TOCTOU/hardlinks : pas de parade code livrée, seulement le contrat
  d'appel du §3 — à trancher par l'équipe moteurs.

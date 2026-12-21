# G1 — Prototype validation processus (logique pure)

Tranche du 2026-12-21, selon `docs/catalogue/g0-baseline.md` §3/G1 et
le plan `docs/catalogue/integration-g-securite.md` §3. Zone exclusive :
`yourcut/catalogue/g1_processus/` + ce fichier. **`engines/_proc.py`
n'a pas été touché**, aucun appelant n'a été modifié, aucun commit.
Skill relu : `vibe-coding-security-audit` (preuve fichier:ligne ou
sortie de commande, aucun secret affiché, jamais déclarer
« sécurisé » — points engagés ici : 1/4 secrets d'environnement,
13 validation d'entrées, 20 bornes des appels coûteux).

## 1. Livrable

`yourcut/catalogue/g1_processus/validation.py` — logique pure : aucun
processus lancé, ni `os.environ` ni disque lus ; l'hôte injecte le
mapping parent et applique le résultat pendant l'exécution.

| API | Règle |
|---|---|
| `validate_timeout(v, maximum=3600)` | fini, `]0, maximum]`, `maximum ≤ 3600` ; refuse `NaN`, `±inf`, booléen, chaîne, `None`, `> 3600`, `10**400` |
| `validate_cap(v, maximum=…)` | entier strict `]0, maximum]` ; refuse booléen, float (même `1024.0`), `NaN`/`inf`, chaîne |
| `ProcessSpec` | défauts oracle P0 : timeout 600 s, stdout 8 Mio, stderr 16 Mio, fichier sortie 8 Gio, stdin 1 Mio ; plafonds durs 64 Mio/flux, 64 Gio/fichier, 16 Mio/stdin |
| `ProcessSpec.probe/mlt_render/craft` | valeurs déjà en vigueur chez les appelants (voir §3), aucune borne nouvelle |
| `build_child_env(parent, extra=…)` | allowlist parent, `HOME` jamais hérité, `PATH` expurgé (vides/`.`/relatives/UNC retirés, dédupliqué), ajouts hôte en allowlist exacte à valeurs fermées (`SDL_*`, `QT_QPA_PLATFORM`, `PYTHONNOUSERSITE=1`, `LC_NUMERIC`), dossiers de job absolus non-racine |
| `StreamCaps(spec)` | comptabilité du drain borné : `feed(stream, chunk)` lève `output_too_large` dès le chunk fautif, mémoire conservée ≤ plafond même pour un chunk géant unique, état terminal après dépassement |
| `validate_watch_files`, `check_input_size`, `check_output_size` | surveillance sortie et tailles stdin/fichier, entiers stricts bornés par la spec |
| `validate_run_request(...)` | pré-contrôle agrégé → `ValidatedRun(spec, env, input_bytes, watch_files)` prêt pour le lanceur de l'hôte |
| `make_deadline` / `remaining_s` | deadline finie garantie (le trou `NaN` de P0-2 ne peut pas naître) |

Erreurs : `ValidationError(ValueError)` à code stable
(`invalid_timeout`, `invalid_output_cap`, `output_too_large`,
`env_extra_forbidden`, `env_extra_not_allowlisted`,
`env_extra_value_refused`, `invalid_environment`, …), **sans jamais
recopier la valeur refusée** (testé avec sentinelle). La sous-classe
`ValueError` garde la compatibilité avec les `except ValueError`
existants lors du branchement.

Preuve :

```text
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.g1_processus.test_validation
................................
----------------------------------------------------------------------
Ran 32 tests in 0.023s
OK
```

32 tests hostiles : timeout `NaN`/`inf`/booléen/`>3600`/plafond
élargi par l'appelant, caps `NaN`/float/booléen/démesurés, secrets et
hooks (`LD_*`, `MLT_*`, `FREI0R_*`, `QT_PLUGIN_PATH`, `PYTHONPATH`,
clé API, variantes de casse `home`/`Ld_Preload`) refusés en extra et
abandonnés côté parent, `PATH` piégé, `HOME` hérité abandonné,
dossiers de job relatifs/`~`/`/`/`..` refusés, inondation en
streaming et en chunk géant unique (conservé ≤ plafond), watch-files
hostiles, non-recopie de la valeur attaquante.

## 2. Ce que le prototype ne fait pas

- Il ne lance rien : drain réel, kill de groupe, surveillance disque
  pendant l'exécution et timeout effectif restent le travail du
  lanceur hôte (`run_bounded` ou équivalent). Un plafond vérifié
  après `communicate()` reste un non-plafond mémoire (P0-3).
- Il ne valide ni argv, ni chemins de ressources média, ni
  extensions (oracle `p0_mlt` / G1 étapes 4–5, hors cette tranche).
- Kill de groupe Windows, binaire `melt` réel, macOS/Windows réels :
  non vérifiés ici, comme dans la baseline.

## 3. Mapping vers les appelants (branchement à faire, non fait)

Numéros de ligne relevés le 2026-12-21 sur l'arbre de travail ;
re-vérifier avant branchement (l'arbre bouge, agents parallèles).

### 3.1 `yourcut/engines/_proc.py` (G1 étapes 1–2)

État baseline : `run_bounded` (`:101`) valide seulement `<= 0`
(`:112-115`) — `NaN`/`inf`/booléen/`> 3600` passent ; `minimal_env`
(`:70`) refuse les hooks chargeur/interpréteur en `env_extra` mais
accepte toute autre clé (clé API, `MLT_REPOSITORY`, `PATH` brut) ;
`PATH` hérité tel quel.

Branchement proposé, sans changer la signature publique :

1. En tête de `run_bounded`, avant tout `Popen` :
   `run = validate_run_request(parent_env=dict(os.environ),
   spec=ProcessSpec(timeout_s=timeout_s,
   max_stdout_bytes=…, max_stderr_bytes=…), env_extra=env_extra,
   input_payload=input_text,
   watch_files=[(str(p), n) for p, n in watch_files])`, puis utiliser
   `run.spec`/`run.env`/`run.watch_files`. Ferme d'un coup timeout,
   caps, stdin, watch-files et env.
2. `minimal_env(extra)` devient un adaptateur :
   `build_child_env(dict(os.environ), extra=extra)`.
3. Drain : remplacer l'accumulation `buffers[name] += chunk` puis
   comparaison (mémoire = plafond + un chunk de 64 Kio) par
   `StreamCaps.feed` (conservé ≤ plafond exactement), ou trancher le
   chunk à la place restante avant accumulation. Sémantique
   d'erreur inchangée : `ProcOutputTooLarge` après kill de groupe.
4. Deadline : `make_deadline(time.monotonic(), spec.timeout_s)`.

Ruptures de comportement à assumer au branchement :

- `env_extra={"A": "1"}` (aujourd'hui accepté, testé dans
  `engines/tests/test_proc_bounds.py:43`) sera refusé
  (`env_extra_not_allowlisted`) : c'est le but (allowlist), le test
  doit être mis à jour dans la même tranche que le branchement.
- Blender (`engines/blender/engine.py:175-182,203`) passe `PATH`,
  `HOME`, `TMPDIR`, `BLENDER_USER_*`, `PYTHONNOUSERSITE=1` en extra :
  tous acceptés par le prototype, `PATH` expurgé au lieu d'être repris
  tel quel, dossiers de job exigés absolus (déjà le cas).
- Tout appelant passant un timeout `> 3600` ou un cap `> 64 Mio`
  échouera désormais avant spawn au lieu de tourner sans borne.

### 3.2 `yourcut/engines/mlt/runner.py` (G1 étape 3)

État baseline : probe (`:90-97`) et rendu (`:195-197`) en
`subprocess.run(capture_output=True)` hors lanceur borné ;
`_validate_timeout` (`:132-136`) refuse déjà `NaN`/inf/booléen mais
**sans plafond 3600** ; `probe_melt(timeout_s=…)` ne valide pas du
tout ; `_headless_env` (`:107-116`) hérite `HOME` et reprend `PATH`
tel quel.

Branchement proposé :

1. Probe : `spec = ProcessSpec.probe(timeout_s)` (10 s, flux
   64 Kio), exécution par `run_bounded` corrigé. Décision à prendre
   au branchement : un timeout invalide lève `ValidationError`
   (fail-closed, recommandé) au lieu d'être absorbé en
   `MeltInfo(present=True, version=None)` comme les `OSError`
   actuelles.
2. Rendu : `spec = ProcessSpec.mlt_render(timeout_s)` (600 s
   défaut, plafond 3600), `run_bounded(...,
   watch_files=[(str(output_path), spec.max_output_file_bytes)],
   cwd=…)` ; `_validate_timeout` local supprimé au profit de la spec.
3. Env : `build_child_env(dict(os.environ), extra={HOME/TMPDIR du
   dossier de job, SDL_VIDEODRIVER=dummy, SDL_AUDIODRIVER=dummy,
   QT_QPA_PLATFORM=offscreen, LC_NUMERIC=C})` — `HOME` hérité
   abandonné (P1 baseline) ; l'appelant doit fournir le dossier de
   job, c'est le seul nouveau paramètre à câbler.

### 3.3 `yourcut/mcp/craft_adapter.py` (G1 étape 7)

État baseline : timeout déjà correct (`_check_timeout`, `:183-193` :
fini, booléen refusé, plafond 3600 — équivalent à
`validate_timeout`) ; `max_output_bytes` (`:146,156-161`) entier
strict mais **sans plafond dur** ; env minimal construit à la main
(`:406-412`, `PATH` hérité tel quel, `HOME`/`TMPDIR` confinés) ;
capture par `communicate()` (`:430`), plafond vérifié après
(`:438`) — inondation mémoire possible avant refus (P0-3).

Branchement proposé :

1. Constructeur : `self._spec = ProcessSpec.craft(timeout_s,
   max_output_bytes)` remplace `_check_timeout` + contrôle local ;
   envelopper `ValidationError` en `_fail("config", …)` pour garder
   les codes `CraftAdapterError`. Rupture assumée :
   `max_output_bytes > 64 Mio` refusé (plafond dur oracle) au lieu
   d'être accepté.
2. Env : `build_child_env(dict(os.environ), extra={"LANG": "C.UTF-8",
   "LC_ALL": "C.UTF-8", "HOME": cwd, "TMPDIR": cwd})` — `PATH`
   expurgé au lieu d'hérité tel quel, mêmes clés finales.
3. Exécution : drain en streaming alimentant `StreamCaps(self._spec)`
   (threads lecteurs comme `_proc`) au lieu de `communicate()` ;
   sur `output_too_large`, kill de groupe existant (`_kill_group`,
   `:470`) puis `_fail("output_too_large", …)` — même code public,
   mais refus dès le dépassement, mémoire bornée. Alternative
   équivalente : déléguer à `run_bounded` corrigé si la dépendance
   `mcp → engines._proc` est acceptée par le propriétaire de zone.

## 4. Non vérifié (explicite)

- Aucun processus réel lancé par cette tranche : inondation réelle,
  kill de groupe, timeout effectif et surveillance disque restent à
  prouver au branchement (G1 étapes 2/11, faux binaire qui émet
  > cap).
- Suites baseline des zones appelantes non relancées ici (aucun code
  de production touché). Oracle `p0_mlt` relancé avec le prototype :
  67 tests OK (32 + 35), aucun écart avec la baseline G0.
- Windows/macOS réels, `melt` réel : non exercés.
- Le prototype duplique volontairement les constantes de l'oracle
  `p0_mlt/policy.py` (zone exclusive, pas d'import croisé) : au
  branchement, une seule source doit subsister — soit l'oracle est
  promu, soit ce module devient la référence et l'oracle le réexporte.

# QA G1 — Prototype processus (`g1_processus/`)

Revue QA du 2026-12-21, lecture seule du code : prototype
`docs/catalogue/g1-processus-prototype.md` +
`yourcut/catalogue/g1_processus/` (`validation.py` 477 lignes,
`test_validation.py` 333 lignes, `__init__.py`), mapping vérifié dans
le code actuel de `yourcut/engines/_proc.py`,
`yourcut/engines/mlt/runner.py` (et, en secondaire car le prototype
les cite, `yourcut/mcp/craft_adapter.py` et
`yourcut/engines/blender/engine.py`). Aucun code modifié, aucun
commit ; seul ce fichier est écrit. Skill relu :
`vibe-coding-security-audit` — preuves fichier:ligne ou sortie de
commande, aucun secret affiché, jamais déclarer « sécurisé ».
Points du skill engagés : 1/4 (secrets d'environnement), 13
(validation d'entrées), 20 (bornes des appels coûteux). Les 24 autres
points (auth, BDD, réseau, paiements…) sont hors périmètre de cette
tranche : non vérifiés ici, pas « OK ».

## Verdict

Prototype de logique pure **conforme à sa documentation** sur les
points testés : les 32 tests hostiles passent, les constantes
coïncident avec l'oracle `p0_mlt`, le mapping vers `_proc`/`mlt` est
exact ligne par ligne au moment de la revue. **Mais rien n'est
branché** : aucun import de `g1_processus` dans `_proc.py`,
`mlt/runner.py` ni `craft_adapter.py` (grep sans résultat, exit 1) —
les trous baseline restent donc vivants en production (voir §3).
Six écarts mineurs du prototype lui-même (§4), aucun bloquant pour
un prototype, à trancher avant branchement.

## 1. Tests relancés (commandes exactes, 2026-12-21)

```text
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.g1_processus.test_validation
................................
Ran 32 tests in 0.117s — OK (exit 0)

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.p0_mlt.test_policy
...................................
Ran 35 tests in 0.028s — OK (exit 0)
# combinés : Ran 67 tests in 0.205s — OK, comme annoncé §4 du prototype

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.engines.tests.test_proc_bounds
.............
Ran 13 tests in 5.867s — OK (exit 0)

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.engines.mlt.tests.test_mlt_security
Ran 12 tests in 1.189s — OK (exit 0)
# les deux ensemble : Ran 25 tests in 6.541s — OK
```

Donc 92 tests au total (32 prototype + 35 oracle + 13 `_proc` +
12 MLT sécurité), tous verts. Les suites appelantes, que le
prototype disait ne pas avoir relancées (§4), passent aussi :
aucune régression silencieuse dans l'arbre actuel — ce qui est
attendu, le prototype n'étant importé nulle part.

Pureté vérifiée : `validation.py:39-41` n'importe que `math`, `re`,
`dataclasses` ; `os.environ` n'apparaît qu'en docstring (`:6`),
aucun `subprocess`, aucun accès disque. Constantes alignées oracle :
`validation.py:56-66` = `p0_mlt/policy.py:367-372,398-402`
(timeout 3600/600, stdout 8 Mio, stderr 16 Mio, dur 64 Mio/flux,
sortie 8 Gio/64 Gio, stdin 1 Mio/16 Mio).

## 2. Mapping `_proc` / `mlt` : vérifié exact

Numéros relevés dans l'arbre le 2026-12-21, conformes au §3 du
prototype (l'arbre bouge, agents parallèles : re-vérifier avant
branchement, comme le prototype le dit lui-même).

### 2.1 `yourcut/engines/_proc.py`

- `minimal_env` `:70`, allowlist parent `:30-33` (sans `HOME`, sans
  `TZ`), refus extra limité aux hooks `:45-51,79-82` : toute autre
  clé (`A`, clé API, `MLT_REPOSITORY`, `PATH` brut) passe et écrase
  via `env.update(extra)` `:83`. Test qui cassera au branchement :
  `engines/tests/test_proc_bounds.py:43-44` (`{"A": "1"}` accepté) —
  confirmé présent.
- `run_bounded` `:101`, validation `:112-115` : seulement
  `timeout_s is None or timeout_s <= 0` et caps `<= 0`. Conséquences
  relues dans le code, non exercées : timeout `NaN` → deadline
  `NaN` (`:167`), comparaison `:184` toujours fausse, borne
  désactivée ; `inf`/booléen/`> 3600` acceptés ; cap `NaN` →
  `len(buffers[name]) > caps[name]` (`:142`) toujours faux, buffer
  sans borne. Le prototype ferme ces cas
  (`validation.py:94-107,110-123`, testés).
- Drain `:141` : `buffers[name] += chunk` **avant** comparaison →
  mémoire = plafond + un chunk (64 Kio, `:38`), exactement comme le
  mapping §3.1.3 le décrit ; `StreamCaps.feed`
  (`validation.py:402-415`) conserve ≤ plafond, chunk géant unique
  compris (testé, `test_validation.py` StreamCapsTest).
- Blender : extra `PATH/HOME/TMPDIR/BLENDER_USER_*/PYTHONNOUSERSITE=1`
  à `blender/engine.py:175-182`, appel `run_bounded` `:201-203` :
  tous dans l'allowlist extra du prototype
  (`validation.py:244-249`), dossiers de job absolus (construits
  depuis `job_dir`, `:170-172`). Branchement sans rupture pour cet
  appelant, hors `PATH` expurgé au lieu de repris tel quel.

### 2.2 `yourcut/engines/mlt/runner.py`

- Probe `:90-97` : `subprocess.run(capture_output=True, timeout=…)`,
  `timeout_s` **non validé du tout** dans `probe_melt` ; exceptions
  absorbées en `MeltInfo(present=True, version=None)` `:98-100`.
  `ProcessSpec.probe()` (10 s, 64 Kio/flux,
  `validation.py:152-156`) correspond au défaut actuel `:90`.
- Rendu `:195-197` : `capture_output=True` hors lanceur borné,
  aucun plafond flux/fichier pendant l'exécution ;
  `ProcessSpec.mlt_render()` (600 s, plafond 3600,
  `validation.py:159-161`) correspond au défaut `:141,228`. Le mapping
  `watch_files=[(output_path, 8 Gio)]` n'existe pas encore : la
  taille n'est lue qu'après coup (`:216-221`).
- `_validate_timeout` `:132-136` : refuse booléen/`NaN`/`inf`/`<= 0`
  mais **aucun plafond 3600**, comme dit le prototype. Écart
  supplémentaire trouvé en QA : `math.isfinite(float(timeout_s))`
  lève `OverflowError` non rattrapée sur un entier géant — prouvé :
  `_validate_timeout(10**400)` → `OverflowError: int too large to
  convert to float` (pas un `ValueError`). Même motif dans
  `craft_adapter.py:183-193` (`math.isfinite(value)`). Le prototype
  refuse proprement ce cas (`validation.py:81-91`, testé `10**400`).
- `_headless_env` `:107-116` : allowlist héritant `HOME` et
  `TMPDIR` (`:107-108`), `PATH` repris tel quel, ajouts
  `SDL_*=dummy`, `QT_QPA_PLATFORM=offscreen`, `LC_NUMERIC=C`
  (`:114-115`) — tous acceptés en extra par le prototype avec
  valeurs fermées (`validation.py:250-256`). Le seul nouveau
  paramètre à câbler reste le dossier de job pour `HOME`/`TMPDIR`,
  comme le mapping §3.2.3 l'annonce.

### 2.3 Secondaire : `craft_adapter.py`

Conforme au §3.3 : défauts 120 s / 16 Mio (`:90-92`) =
`ProcessSpec.craft()` (`validation.py:164-169`) ; timeout déjà
correct sauf `OverflowError` ci-dessus ; `max_output_bytes` entier
strict sans plafond dur (`:156-161`) ; env manuel `PATH` hérité,
`HOME`/`TMPDIR` confinés (`:406-412`) ; `communicate()` `:430`,
plafond vérifié après (`:438`) — inondation mémoire avant refus
possible, kill de groupe existant `:470`.

## 3. État réel de production (à ne pas confondre avec le prototype)

Le prototype ne protège encore rien : `_proc` accepte timeout/cap
`NaN` et toute clé d'env non-hook, `mlt` capture sans plafond avec
`HOME` hérité, `craft_adapter` vérifie le plafond après capture
complète. Ce sont les trous P0 baseline, inchangés par cette
tranche — le document du prototype le dit (§2, §3 « branchement à
faire, non fait »), cette QA le confirme dans le code.

## 4. Écarts du prototype (sondes QA, hors tests existants)

Sondes exécutées en lecture seule contre `validation.py` ; sorties
reproduites telles quelles. Gravité faible à moyenne, aucun
bloquant pour un prototype non branché, à trancher au branchement.

1. **Parent : dossiers/locale hérités sans la rigueur exigée en
   extra** (moyenne). `build_child_env` valide `HOME/TMPDIR/…` en
   extra comme dossiers de job absolus non-racine
   (`validation.py:298-315`), mais le parent hérite `TEMP/TMP/TMPDIR`,
   `LANG/LC_ALL/LC_CTYPE/TZ`, `COMSPEC/PATHEXT` tels quels
   (`validation.py:236-240,335-342`, seul le caractère de contrôle est filtré).
   Prouvé : parent `{"TMPDIR": "relative/tmp", "TEMP": "../../tmp"}`
   → hérités verbatim ; parent `{"LANG": "../../etc",
   "TZ": ":/etc/shadow"}` → hérités ; parent `COMSPEC` UNC
   `\\srv\evil.exe` → hérité. Si l'appelant ne passe pas `TMPDIR`
   en extra (cas `_proc` aujourd'hui), un `TMPDIR` relatif du parent
   redirige les temporaires de l'enfant. Recommandation : appliquer
   `_validate_job_dir`/locale au parent aussi, ou abandonner ces
   clés côté parent et exiger l'extra hôte.
2. **`extra` falsy non-dict accepté silencieusement** (faible).
   `if extra:` (`:346`) précède le contrôle de type : `extra=[]`,
   `extra=""`, `extra=0` retournent un env valide au lieu de
   `invalid_environment`. Les tests ne couvrent que le cas truthy
   `["HOME=/job"]`. Fail-open d'API, pas d'injection.
3. **`validate_cap` : plafond élargissable par l'appelant**
   (faible). Contrairement à `validate_timeout` (maximum ≤ 3600
   imposé), `validate_cap(10**12, maximum=10**12)` passe.
   `ProcessSpec` borne correctement (`validation.py:142-150`) ; le risque
   n'existe que si un hôte futur utilise `validate_cap` seul avec un
   maximum venu de l'entrée. La doc du prototype le décrit
   fidèlement, ce n'est pas un écart doc/code.
4. **`validate_watch_files` accepte relatif/`..`/racine** (faible).
   Prouvé : `[("../out.mp4", 10)]` et `[("/", 10)]` normalisés sans
   refus (`validation.py:203-233` : chaîne non vide sans contrôle seulement). Le
   mapping passe un chemin absolu résolu, donc sans effet là ; mais
   un chemin relatif se résoudrait contre le cwd de l'hôte, pas
   celui de l'enfant — plafond appliqué au mauvais fichier.
   Recommandation : exiger absolu non-racine comme les dossiers de
   job, ou documenter l'obligation hôte.
5. **Valeurs extra `TZ`/`LANG` trop larges** (faible). Prouvé :
   `TZ="/etc/shadow"` accepté (`validation.py:372-375` autorise `/`, seul `..`
   est refusé ; `:/etc/shadow` est, lui, refusé), `LANG=".."`
   accepté (`_LOCALE` `validation.py:269`). À resserrer en allowlist de formes
   (`Zone/Ville`, `UTC`, locale `xx_YY[.UTF-8]`) au branchement.
6. **`PATH` expurgé garde les segments `..`** (faible). Prouvé :
   parent `PATH="/usr/bin/../evil:/bin"` → conservé tel quel
   (`_sanitize_path` `validation.py:281-295` retire vide/`.`/relatif/UNC, pas
   `..`). Le `PATH` parent est de confiance hôte, donc risque
   limité ; cohérence à décider avec le refus de `..` dans les
   dossiers de job.

Points conformes revérifiés sans écart : refus `NaN`/`inf`/booléen/
chaîne/`10**400` en timeout et caps, secrets/hooks et variantes de
casse refusés en extra et abandonnés côté parent, `HOME` jamais
hérité, `PATH` piégé expurgé et dédupliqué, valeurs fermées
headless, non-recopie de la valeur refusée (sentinelle testée),
`StreamCaps` borné et terminal après dépassement, deadline finie.
Limite modèle à garder en tête au branchement : `StreamCaps` borne
la mémoire **conservée**, pas le chunk déjà lu par l'hôte — le
lanceur doit continuer à lire par chunks bornés (64 Kio dans
`_proc`, `:38`) pour que la borne mémoire totale tienne.

## 5. Non vérifié (explicite)

- Aucun processus réel lancé par cette QA ni par le prototype :
  inondation réelle, kill de groupe, timeout effectif, surveillance
  disque pendant exécution restent à prouver au branchement
  (faux binaire qui émet > cap), comme le prototype §4 l'annonce.
- Windows/macOS réels, binaire `melt` réel : non exercés (les
  chemins Windows du prototype ne sont couverts que par un test
  unitaire de mapping, `test_windows_parent`).
- Suites hors périmètre non relancées : reste de `engines/mlt`
  (`test_mlt_interchange`), `mcp/craft_adapter`, Blender, suite
  complète du dépôt.
- Les 24 points du skill hors périmètre (§ verdict) : non vérifiés.
- Arbre de travail très modifié par ailleurs (agents parallèles) :
  les numéros de ligne valent pour l'état lu le 2026-12-21.

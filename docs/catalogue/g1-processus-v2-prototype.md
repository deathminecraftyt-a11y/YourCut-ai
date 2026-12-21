# G1 — Prototype validation processus v2 (corrections QA)

Tranche du 2026-12-21 : successeur du prototype
`g1-processus-prototype.md` fermant les six écarts de
`qa-g1-processus.md` §4. Zone exclusive :
`yourcut/catalogue/g1_processus_v2/` + ce fichier.
**`g1_processus/` (v1) et `engines/` n'ont pas été touchés**, rien
n'est branché en production, aucun commit. Skill relu :
`vibe-coding-security-audit` (preuves par sortie de commande, aucun
secret affiché, jamais déclarer « sécurisé » — points engagés : 1/4
secrets d'environnement, 13 validation d'entrées, 20 bornes des
appels coûteux ; les 24 autres points restent non vérifiés ici).

Même contrat que v1 : logique pure, aucun processus lancé, ni
`os.environ` ni disque lus, constantes oracle P0 inchangées (timeout
]0, 3600] s, stdout 8 Mio, stderr 16 Mio, dur 64 Mio/flux, sortie
8 Gio/64 Gio, stdin 1 Mio/16 Mio), erreurs `ValidationError` à code
stable sans recopier la valeur refusée.

## 1. Écarts QA fermés

| # QA §4 | Écart v1 | Correction v2 | Preuve (test) |
|---|---|---|---|
| 1 (moyenne) | Parent `TEMP/TMP/TMPDIR`, `LANG/LC_*/TZ`, `COMSPEC/PATHEXT` hérités verbatim (`TMPDIR=relative/tmp`, `TZ=:/etc/shadow`, `COMSPEC=\\srv\evil.exe` passaient) | Parent validé/normalisé avec la même rigueur que l'extra : temps = dossiers absolus non-racine sans `..` ; TZ/locale formes canoniques (§2) ; `COMSPEC` = chemin absolu non-UNC vers `cmd.exe` seulement ; `PATHEXT` segments `.EXT` majuscules dédupliqués ; `SystemRoot/SYSTEMROOT/WINDIR` absolus non-racine (première valeur valide gardée). Valeur parent invalide **abandonnée** (jamais verbatim), valeur extra invalide **refusée** | `ParentEnvTest` (5 tests) |
| 2 | `extra=[]`/`""`/`0` acceptés silencieusement (`if extra:` avant contrôle de type) | Type strict : `extra` = `None` ou `dict`, tout falsy non-dict refusé `invalid_environment`, y compris via `validate_run_request(env_extra=[])` | `test_extra_type_strict` |
| 3 | `validate_cap(10**12, maximum=10**12)` passait : plafond élargissable | `maximum` lui-même ≤ `MAX_CAP_BYTES` = 64 Gio (plus grand plafond oracle), symétrique du plafond 3600 de `validate_timeout` | `test_ceiling_not_widenable_by_caller` |
| 4 | `validate_watch_files` acceptait `../out.mp4` et `/` | Chemin absolu non-racine exigé : relatif, `./`, segment `..` (`/` et `\`), `/`, `C:\`, `C:` relatif, `~`, UNC refusés ; normalisation (`/job//out` → `/job/out`) et doublons détectés après normalisation | `WatchFilesTest` (3 tests) |
| 5 | Extra `TZ=/etc/shadow` et `LANG=..` acceptés | Formes fermées (§2) côté extra **et** parent | `TzLangPathNormalizationTest` |
| 6 | `PATH` expurgé gardait `/usr/bin/../evil` | Toute entrée contenant un segment `..` retirée (jamais résolue lexicalement en `/usr/evil`), racine retirée, `//`/slash final repliés, dédup insensible à la casse sous Windows | `test_path_dotdot_root_and_slashes_normalized`, `test_path_windows_dedupe_case_insensitive` |

Demandé en plus dans la tranche, fermé aussi :

- **Overflow géant** : `10**400` en timeout, `maximum` de timeout/cap,
  caps, tailles, `make_deadline`/`remaining_s` → `ValidationError`
  propre, jamais `OverflowError` (le motif non rattrapé relevé par la
  QA dans `mlt/runner.py`/`craft_adapter.py` ne peut pas naître ici).
  Différence `remaining_s(1e308, -1e308)` → `inf` refusée ; deadline à
  `float` max reste finie. Chaînes à surrogates isolés
  (`UnicodeEncodeError`) rattrapées côté parent (abandon) et extra
  (refus). `spec` non-`ProcessSpec` et flux non-`str` non-hashable
  refusés proprement au lieu d'`AttributeError`/`TypeError`.
- **Confinement par groupe** : si l'extra fournit un temp de job
  (`TMPDIR`…), les `TEMP/TMP` parent ne survivent pas (contournement
  Windows) ; idem locale (`LANG` extra ⇒ `LC_ALL` parent retiré).
- **`default_path` validé toujours**, même si le `PATH` parent suffit
  (pas de valeur piégée en réserve).

Sonde adversariale pendant l'écriture : `Etc/GMT+15` passait par le
motif Zone/Ville générique — fermé, `Etc/…` ne replie plus sur le
motif générique et les plages tzdb réelles sont imposées
(`Etc/GMT+12` … `Etc/GMT-14`), testé.

## 2. Formes canoniques TZ / LANG

- **TZ** : `UTC`, `GMT`, `Etc/UTC`, `Etc/GMT`, `Etc/GMT+12`…`Etc/GMT-14`,
  ou `Zone/Ville[/Sous-zone]` segments capitalisés
  (`Europe/Brussels`, `America/Port-au-Prince`,
  `America/North_Dakota/New_Salem`). Refusés : chemins
  (`/etc/shadow`, `:/etc/shadow`), `..`, minuscules
  (`europe/brussels`), ville seule, POSIX `CET-1CEST,M3.5.0`,
  `UTC+01:00`. Un hôte qui a besoin d'une forme POSIX doit l'omettre
  ou passer la zone nommée — décision assumée, à rouvrir si un
  appelant réel en dépend.
- **LANG/LC_ALL/LC_CTYPE** : `C`, `POSIX`, `C.UTF-8`, ou
  `ll[_TT][.charset][@modifieur]` casse stricte (langue minuscule,
  territoire majuscule ou 3 chiffres type `es_419`), charset canonisé
  (`fr_FR.utf8` → `fr_FR.UTF-8`). Refusés : `..`, `../../etc`,
  `fr_fr.UTF-8`, espaces/`;`. `LC_NUMERIC` extra reste à valeurs
  fermées `C`/`C.UTF-8` (v1).

## 3. Preuve

```text
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    yourcut.catalogue.g1_processus_v2.test_validation \
    yourcut.catalogue.g1_processus.test_validation \
    yourcut.catalogue.p0_mlt.test_policy
..................................................................................................
Ran 98 tests in 0.181s
OK
```

31 tests v2 (reprise des refus v1 + fermeture des 6 écarts), 32 v1 et
35 oracle inchangés et verts : aucune régression, constantes toujours
alignées oracle. Fichiers : `validation.py`, `test_validation.py`,
`__init__.py` dans `yourcut/catalogue/g1_processus_v2/`.

## 4. Ruptures à assumer au branchement (en plus de celles v1 §3)

- Un parent avec `TMPDIR` relatif, `TZ` POSIX ou `LANG` non canonique
  perd ces clés dans l'enfant au lieu de les hériter : l'hôte fournit
  les valeurs de job en extra (déjà le mapping v1 pour `HOME/TMPDIR`).
- `watch_files` relatif refusé : l'appelant passe le chemin absolu
  résolu (déjà le cas du mapping MLT `output_path`).
- `validate_cap` avec `maximum > 64 Gio` refusé même pour un usage
  hors fichier de sortie : aucun plafond oracle ne dépasse 64 Gio.
- Le mapping v1 §3 (`_proc`, `mlt/runner`, `craft_adapter`) reste
  valable tel quel en remplaçant l'import par `g1_processus_v2` ;
  numéros de ligne à re-vérifier, l'arbre bouge (agents parallèles).

## 5. Non vérifié (explicite)

- Rien n'est branché : les trous baseline de production relevés par
  la QA §3 (`_proc` NaN/env libre, `mlt` capture sans plafond,
  `craft_adapter` plafond après capture, `OverflowError` géant chez
  les appelants) restent vivants tant que le branchement n'est pas
  fait dans les zones propriétaires.
- Aucun processus réel lancé : inondation, kill de groupe, timeout
  effectif, surveillance disque pendant exécution, `melt` réel,
  Windows/macOS réels non exercés (chemins Windows couverts en
  unitaire seulement). `StreamCaps` borne la mémoire conservée, pas
  le chunk déjà lu : le lanceur doit lire par chunks bornés.
- Duplication des constantes oracle assumée (zone exclusive) : au
  branchement, une seule source doit subsister, et v1 doit être
  retiré ou réexporter v2 pour ne pas laisser deux références.

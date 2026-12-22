# Tâche 10b — Thème clair natif Montage (filmcraft appearance.rs)

Date : 2026-12-22 (nuit, Europe/Brussels) · Zone exclusive : thème clair
natif Montage `craft/filmcraft/crates/ui-egui/src/appearance.rs` +
`quantum-royal.json`, captures `docs/captures-linux/` (gitignoré).
Aucun commit/push par cette tâche (le correctif a été commité entre-temps
par un autre agent dans `aa5e8a9`, vérifié : il contient le fix complet).

## Cause racine (prouvée par le code, pas celle du rapport 12:53)

Le rapport `docs/captures-linux/RAPPORT-CLAIR-SOMBRE.md` accusait
`defaults()` (`ThemePair { light: quantum.royal, dark: quantum.royal }`).
Faux : `quantum-royal.json` définit bien les deux variantes (clair
`surface.background #e8effc`, texte `#0f172a`, accent `#1d4ed8` ; sombre
`#060a14` / `#f8fafc` / `#3b82f6`), et `root_env` résout le slot du mode
affiché. Le vrai bug : la graine (`seed_change`) et chaque choix de thème
écrivaient l'id `quantum.royal` dans le store suite, qui le rejette
(`craft-libs crates/theme-store/src/store.rs:426` : tout thème non-builtin
absent de la bibliothèque → `StoreError::NotFound`). Résultat : sélection
acceptée vide, `lastSuite` éternellement null, fenêtre sombre quel que
soit `appearanceMode`.

## Correctif (dans l'arbre, commité par un autre agent : `aa5e8a9`)

- `theme_for` / `seed_change` écrivent la sentinelle `craft.app-default`
  (`craft::theme::APP_DEFAULT`, builtin donc acceptée par le store) ;
  `root_env` la résout vers `quantum.royal` (défauts des deux modes),
  `app_root_env` fournit la définition embarquée. Tous les points
  d'entrée passent par `theme_for` (Réglages, menu View, `ui.set`,
  favoris) — audités par grep.
- `follow_mode_pref` : un `appearanceMode` changé hors fenêtre
  (`prefs.set` headless, `preferences.json` édité) est repris au
  démarrage suivant ; `save_accepted` miroite le mode accepté dans la
  préférence (+ `colorTheme`).
- Bug corrigé par cette tâche dans ce correctif : le garde
  `outside_change` de `save_accepted` était calculé **après** l'écriture
  de `last_suite`, donc `last_suite.is_null()` toujours faux et le garde
  ne pouvait jamais tirer (une édition externe avant premier démarrage
  aurait été écrasée par le miroir). Déplacé avant l'écriture, commenté.
- Fond royal (`appearance/background_render.rs`) : déjà conscient du
  mode (dégradé clair `#f1f5fc→#e8effc` / sombre `#060a14`), rien à
  changer.

## Preuves

### Tests ciblés (compilés et exécutés localement, `-j2`)
`cargo test -j2 -p filmcraft-ui-egui --lib -- <4 tests>` :
**4 passed, 0 failed** (102 min de compilation sous charge partagée,
2 redémarrages VM traversés, artefacts repris) :
- `a_light_appearance_mode_seeds_and_is_followed` (graine claire
  acceptée, `lastSuite` sauvé, édition externe clair→sombre reprise,
  miroir préférence)
- `control_theme_names_are_productions`, `quantum_theme_parses_and_is_the_default`,
  `light_theme_has_light_chrome_and_plot_surfaces`

### Binaire + captures natives (luminance mesurée)
`cargo build -j2 -p filmcraft --no-default-features` OK
(`target/debug/filmcraft`, 660 073 992 octets, 2026-12-22 00:54 UTC).
Script nouveau `docs/captures-linux/captures-montage-10b.sh`
(Xvfb 1600×1000, rendu logiciel llvmpipe, `--demo`, HOME isolé,
attente 25 s, processus vivant vérifié) — 3 scénarios :

| Capture | Luminance moy. | Pixels >180 | SHA256 (16) |
|---|---|---|---|
| `16-montage-sombre-10b.png` (graine dark) | 34,3 | 2,3 % | `73dbe6cbe78e66b5` |
| `17-montage-clair-10b.png` (graine light) | **209,0** | 79,1 % | `f8aba3f1f582b745` |
| `18a-montage-sombre-avant-edition-10b.png` | 34,3 | 2,3 % | `73dbe6cbe78e66b5` |
| `18-montage-clair-edition-externe-10b.png` (prefs éditées light après 1er lancement sombre) | **209,0** | 79,1 % | `f8aba3f1f582b745` |

Verdict : clair = sombre + 174,8 (seuil +30) **PASS** dans les deux
scénarios ; clair graine et clair édition externe pixel-identiques
(même SHA), sombre idem. Avant correctif : clair 34,0 vs sombre 28,6
(Δ +5,4, FAIL). Relecture visuelle des deux captures : vrai clair bleu
royal translucide (fond #e8effc, panneaux quasi blancs, texte #0f172a,
accents #1d4ed8, pistes V1/A1 bleues) vs bleu nuit sombre ; aucun
élément coupé. Prefs relues : `appearanceMode: light` +
`colorTheme: light` persistés, `lastSuite` objet présent.
Logs `log-1[678]*10b.txt` : aucune erreur applicative (warnings
llvmpipe/ALSA/XSETTINGS de l'environnement Xvfb seulement ; popup
« Safe graphics mode » visible sur les captures, rendu logiciel).

Premier essai de capture avorté : `/tmp` tmpfs 512 Mio plein (autres
agents) → Xvfb mort ; relancé après libération, PASS. Le script écrit
son dossier de travail dans `/tmp` : si `/tmp` est plein, le libérer ou
adapter `WORK`.

## Non vérifié
- Appareil réel, GPU réel, Wayland, clics souris (bascule clair/sombre
  par le bouton d'en-tête non exercée : seuls graine, édition externe
  et test unitaire du suivi sont prouvés ; le chemin menu/Réglages passe
  par le même `theme_for` testé).
- Suite complète de tests ui-egui (seuls les 4 tests appearance lancés ;
  367 filtrés).
- Binaire `--no-default-features` (sans whisper) : le thème ne dépend
  pas de cette feature, mais la release complète n'a pas été rebuildée.
- Interface démo en anglais sur les captures (langue par défaut du
  HOME isolé) : hors zone 10b, l'i18n FR est la tâche 10.

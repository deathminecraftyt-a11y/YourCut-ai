# P1 Interface — thème clair Montage, FR actif, identité : plan de correction prouvé pixel

Date : 2026-12-21. Zone de ce plan : ce fichier + `yourcut/catalogue/p1_interface/`
(tests purs). **Aucune modification `craft/` ni `web/` ici** : ce document dit à
l'équipe propriétaire de ces zones quoi corriger, dans quel ordre, et quelle
preuve pixel/texte clôt chaque point. Sources : `docs/revue-bugs.md` (bugs
n°1, 2, 5), `docs/captures-linux/RAPPORT-CLAIR-SOMBRE.md` (mesures du
2026-12-21 12:53), lecture du code à HEAD `1709a71` + arbre de travail du
moment (d'autres agents modifient `craft/` en parallèle : revérifier les
numéros de ligne avant de patcher).

## 1. État prouvé (pas d'opinion, des mesures)

| Point | Preuve | Verdict |
|---|---|---|
| Montage clair | capture `11-montage-clair.png` : luminance moy. 34,0 vs sombre 28,6 (Δ +5,4), 2,2 % de pixels > 180, `appearanceMode: "light"` pourtant persisté | **cassé** : persisté ≠ rendu |
| Effets clair | 21,3 → 192,3 (Δ +171,0), 79,9 % de pixels clairs | OK |
| Audio clair | 50,8 → 208,4 (Δ +157,6), 86,4 % de pixels clairs | OK |
| Thème clair Montage | `quantum-royal.json` contient une vraie variante `light` (`surface.background #e8effc`, `text.normal #0f172a`, contrastes AA vérifiés par test pur) | le thème existe, le câblage perd le mode |
| FR Montage | catalogue `fr.tsv` 4 482 lignes, défaut `interfaceLanguage: "system"` | FR possible, jamais prouvé actif en locale `fr_BE` |
| FR Audio | aucun catalogue fr dans `craft/soundcraft/crates/ui-egui/src/i18n/` (seul `zh-hans.tsv`) | trou probable |
| Identité | versions amont affichées (Montage 0.21.1, Effets 0.27.1, Audio 0.21.0), liens `storytold/…`, `.fcproj`, dossiers/env amont (revue-bugs n°2) | l'utilisateur ne voit pas YourCut |

## 2. Thème clair Montage — causes et correction

Deux mécanismes se cumulent (revue-bugs n°1, confirmé à la lecture) :

1. **Deux sources de vérité.** La préférence `appearance.appearanceMode` et le
   *suite theme store* (`craft/filmcraft/crates/ui-egui/src/appearance.rs` :
   `open_store`, `save_accepted`, `follow_mode_pref`, `seed_change`). Les
   vieilles prefs ne sèment le store qu'une fois, quand il est vide ; ensuite
   le store gagne. Un `prefs.set … light` headless ou une édition de
   `preferences.json` après un premier lancement peut donc être silencieusement
   ignoré par la GUI — exactement le symptôme mesuré (light persisté, rendu
   sombre). Au moment d'écrire, un correctif non commité circule déjà dans
   `appearance.rs`/`prefs.rs` (miroir du mode accepté dans la pref +
   `follow_mode_pref` au premier frame) : le relire avant d'en écrire un autre,
   ne pas empiler deux logiques.
2. **Le mode doit survivre jusqu'aux tokens.** `defaults()` met
   `ThemePair { light: quantum.royal, dark: quantum.royal }` : normal *si* le
   résolveur choisit la variante par mode (`root_env` : `chosen.theme.slot(mode)`,
   `app_root_env` : `library_theme(quantum_theme())`). Le fond royal
   (`appearance/background_render.rs::paint`) lit aussi `chosen.mode`. Un seul
   maillon qui retombe sur `ModeChoice::Dark` (défaut de `defaults()`) ou sur
   les seeds sombres du JSON (`seeds.neutral #0b1222`) suffit à repeindre
   sombre par-dessus un mode clair correct.

Correction demandée (zone `craft/`, par son propriétaire) :

- **Une seule source** : `prefs.set appearance.appearanceMode` écrit dans le
  suite store (ou la pref disparaît de l'API et des réglages). Pas de troisième
  état : store = vérité, pref = miroir en lecture, jamais l'inverse en silence.
- **Migration des profils déjà cassés** : un profil où `appearanceMode=light`
  mais le store dit sombre (le cas QA réel) doit converger au premier lancement
  corrigé, sans que l'utilisateur touche aux réglages. Tester ce profil précis,
  pas seulement un HOME vierge.
- **Bascule en session** clair → sombre → clair depuis Réglages ▸ Apparence,
  sans redémarrage, fond royal et panneaux suivant le même mode (pas de fond
  clair sous panneaux sombres).
- Même aller-retour headless → GUI vérifié pour Effets et Audio (leur clair
  marche en prefs fichier ; le `prefs.set` headless n'est pas prouvé).
- Ne pas « corriger » en éclaircissant les tokens sombres : la variante
  `light` du JSON est bonne (test pur AA), c'est la sélection du mode qui casse.

## 3. FR actif — prouver, puis combler les trous réels

Le rapport QA en locale vide/POSIX donne de l'anglais : comportement attendu
avec `interfaceLanguage: "system"`, pas un bug (revue-bugs n°5). Le vrai
travail, dans l'ordre :

1. **Retest en locale FR** : `LANG=fr_BE.UTF-8` (et pref forcée `fr`), captures
   des 3 apps, même protocole pixel qu'au §4. Critère : menus/panneaux en
   français sur la capture, pas seulement le catalogue présent sur disque.
2. **Inventaire des restes anglais** par app : chaînes visibles non traduites
   listées depuis les captures + bilan du catalogue (`bilan_tsv` du gate :
   entrées, vides, doublons, identiques à la source). Audio d'abord (pas de
   catalogue fr), puis Effets (catalogue partiel à mesurer), puis Montage.
3. **Défaut produit à trancher par Nlox** : `system` (suit l'OS) ou `fr` forcé
   au premier lancement pour le public francophone visé ? Ne pas décider dans
   le code sans lui ; le modèle pur `langue_effective` couvre les deux.
4. Accents/emoji dans les titres de projet (« Été à Bruxelles 🎬 ») : cas de
   test obligatoire de la même série QA.

## 4. Preuve pixel — protocole et seuils (le gate)

Gate pur : `yourcut/catalogue/p1_interface/preuves.py`, tests
`tests/test_p1_interface.py` (verts, sans GUI). Il juge des mesures ; l'outil
de capture (Xvfb ou appareil réel) produit les mesures. Seuils :

- **Δ luminance moyenne clair − sombre ≥ 30** (échelle 0–255) et
  **≥ 40 % de pixels de luminance > 180** en capture claire
  (`verdict_clair_sombre`). Montage cassé mesuré : Δ +5,4 / 2,2 % → échec ;
  Effets/Audio mesurés : Δ +171/+158, 80/86 % → passe. 40 % laisse la place
  aux moniteurs et à la timeline légitimement sombres.
- **Hash SHA256 clair ≠ sombre**, et **retour sombre prouvé**
  (`verdict_retour_sombre`) : l'aller-retour, pas un aller simple. Deux
  captures identiques ne comptent jamais comme deux preuves.
- **Échantillons de tokens** : au moins un pixel de fond/panneau proche de
  `surface.background`/`surface.panel` de la variante affichée
  (`pixel_proche`, tolérance ±24/canal pour orbes/voile/translucidité), et
  aucun échantillon de fond sombre (`#060a14`) en mode clair hors moniteurs.
- **Contraste AA** des paires texte/fond des deux variantes ≥ 4,5:1
  (`problemes_tokens`, déjà vert sur `yourcut/theme/quantum.royal.json`).

Matrice minimale par app (Montage, Effets, Audio), HOME/config isolés,
binaire de la release testée nommé avec son commit :

| Axe | Valeurs |
|---|---|
| Mode | sombre → clair (pref fichier) → sombre ; clair via `prefs.set` headless puis GUI ; système (OS clair puis sombre si dispo) |
| Profil | vierge ; profil cassé existant (`appearanceMode=light`, store sombre) |
| Taille | 1600×1000 (comparable au rapport QA) + 1366×768 |
| Langue | `fr_BE.UTF-8` + pref `fr` (captures FR du §3, mêmes écrans) |
| Écrans | accueil/projet démo, Réglages ▸ Apparence, un menu ouvert |
| Joints | prefs relues après chaque capture, stderr du lancement, SHA256 de chaque PNG |

## 5. Identité — YourCut visible, amont en attribution seulement

Correction demandée (revue-bugs n°2) : injecter la version YourCut à la
compilation (env de build) dans les 3 apps + 3 CLI ; balayer les chaînes
visibles — noms (FilmCraft/EffectCraft/SoundCraft), URLs `storytold/…`
(dont le message d'erreur Effets qui envoie chez l'amont), extension
`.fcproj` et « Untitled.fcproj », dossier de prefs `~/.local/share/filmcraft/`,
variables `FILMCRAFT_*`/`EFFECTCRAFT_*` dans les messages, démos
« EFFECTCRAFT » / « FilmCraft – Demo Project ». Liste blanche explicite :
attribution licence dans À propos/NOTICE et dépendances (`craft-libs`), jamais
l'usage courant. Attention migration : renommer dossier de prefs/extension
sans reprise des anciens profils/projets casse les utilisateurs existants —
prévoir lecture de l'ancien nom.

Preuve : `--version` des 6 binaires = version de la release
(`version_coherente`), grep des chaînes amont dans les binaires livrés et sur
les captures du §4 = liste blanche seule (`fuites_identite`), titre de fenêtre
et À propos en YourCut sur capture.

## 6. Acceptation

Chaque point n'est « fait » que sur l'artefact livré (pas seulement `main`) :

1. Montage : matrice §4 verte, y compris profil cassé migré et aller-retour
   headless `prefs.set light` → GUI claire → `dark` → GUI sombre.
2. Effets/Audio : même aller-retour headless prouvé (pas seulement prefs fichier).
3. FR : captures `fr_BE` des 3 apps + liste des restes anglais par app ;
   décision Nlox sur le défaut `system`/`fr` appliquée.
4. Identité : 6 `--version` = release, grep binaires + captures = liste blanche.
5. Aucune régression sombre : captures sombres Δ et hash comparés à l'avant,
   stderr de lancement sans nouveau warning.

## 7. Non vérifié

- Le correctif thème non commité vu dans l'arbre (`appearance.rs`/`prefs.rs`)
  n'a pas été exécuté ni capturé ici : son effet pixel reste à prouver par la
  matrice §4. Idem FR en locale réelle et identité des binaires livrés.
- GPU réel, Wayland, tablette/téléphone, interaction souris/clavier : hors de
  ce plan (Xvfb + mesures seulement, comme le rapport QA source).
- Seuils 30/40 % calibrés sur 3 apps × 1 taille : à resserrer si une app
  légitimement plus sombre (Audio) passe trop juste sur une autre taille.

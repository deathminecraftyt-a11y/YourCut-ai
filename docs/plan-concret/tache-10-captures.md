# Tâche 10/13 — Captures finales clair/sombre, thème clair, français, identité YourCut

Date : 2026-12-21 (soir, Europe/Brussels) · Zone exclusive respectée :
`yourcut/web` hors connexion (tâche 2), `docs/captures*`, i18n en lecture.
Aucun commit/push. Zones Craft/MCP (tâche 1) et connexion (tâche 2) non écrasées.

## Fait prouvé

### Captures PWA clair/sombre téléphone + bureau (14, relues visuellement)
- Dossier : `docs/captures-finales-2026-12-21/` — script `captures.cjs`,
  résultats bruts `resultats.json`.
- Reproduction : servir `yourcut/web` sur `127.0.0.1:8147`, puis
  `node docs/captures-finales-2026-12-21/captures.cjs` (Playwright local,
  Chromium émulé, locale fr-FR, `prefers-reduced-motion`).
- Exercice réel : clic « Projets » (le 1er lancement ouvre l'accueil
  Connexion de la tâche 2), ouverture du 1er projet → vue Montage, clic
  bouton thème clair→sombre→clair, nav Modèles/À propos, rechargement
  (persistance `localStorage yourcut-theme` prouvée), fermeture snackbar.
- **27 checks, 0 FAIL** : thème clair initial, `lang="fr"`, identité
  « YourCut AI by Quantum » (marque + titre), nav française
  (Projets, Montage, Modèles, Quantum, À propos), aucun débordement
  horizontal ni élément coupé à 390×844 et 1280×800, 0 erreur console,
  0 erreur page, 0 réponse HTTP ≥ 400.
- Luminance moyenne mesurée (0–255) : clair 160–222, sombre 31–55.
  Montage clair : téléphone 160,3 (aperçu vidéo bleu royal dominant),
  bureau 204,8 ; Montage sombre : 55,4 / 42,4. Vrai thème clair bleu
  royal translucide (#1D4ED8, fond #E8EFFC, texte #0F172A), sombre
  #3B82F6 sur bleu nuit — conforme au skill quantum-royal-glass-style.
- Relecture visuelle (8 captures ouvertes) : logo « Y Nova Cut » blanc
  sur noir présent partout, textes français lisibles, pistes V2/V1/A1 et
  clips en français, aucun élément coupé. Snackbar transitoire fermé
  avant capture finale (il couvrait le transport sur téléphone).

| Capture | Taille | Luminance | SHA256 (16) |
|---|---|---|---|
| `bureau-1280-apropos-clair.png` | 1280×800 | 219.3 | 4ae8385646265ce5 |
| `bureau-1280-modeles-clair.png` | 1280×800 | 196.4 | 1a8cec57a8d7ded9 |
| `bureau-1280-modeles-sombre.png` | 1280×800 | 34.3 | 4b15e57d5353fb84 |
| `bureau-1280-montage-clair.png` | 1280×800 | 204.8 | 4104b8445d23f429 |
| `bureau-1280-montage-sombre.png` | 1280×800 | 42.4 | 465a6aec8ab6e85e |
| `bureau-1280-projets-clair.png` | 1280×800 | 204.6 | ccad1eac06ba78fd |
| `bureau-1280-projets-sombre.png` | 1280×800 | 43.9 | aede06162b8540ed |
| `telephone-390-apropos-clair.png` | 390×844 | 221.8 | 9dc96540d29bc7ca |
| `telephone-390-modeles-clair.png` | 390×844 | 191.2 | 5af4915cfda313ad |
| `telephone-390-modeles-sombre.png` | 390×844 | 31.5 | fb1b8c2fe8f51ba5 |
| `telephone-390-montage-clair.png` | 390×844 | 160.3 | c9f074e22a67f7d7 |
| `telephone-390-montage-sombre.png` | 390×844 | 55.4 | 2a4633ee92b8dad9 |
| `telephone-390-projets-clair.png` | 390×844 | 203.7 | 41975b6738a5c76c |
| `telephone-390-projets-sombre.png` | 390×844 | 43.2 | 25c8b0837f985a04 |

### Correction français (zone web, hors connexion)
- `yourcut/web/index.html` vue Modèles : « Templates Quantum Effets
  (titres, lower-thirds, outros) » → « Modèles Quantum Effets (titres,
  bandeaux bas, outros) » ; chip « Lower-thirds » → « Bandeaux bas »
  (id `data-template-category="lower-third"` inchangé, tests intacts).
- Mention « Based on YourCut AI by Quantum, created by Nlox » conservée
  telle quelle : c'est la phrase exacte de la licence (§2/NOTICE),
  pas un oubli de traduction.
- Tests : `python3 -m unittest yourcut.web.tests.test_web` → 34 OK ;
  `node --test yourcut/web/tests/test_app_js.mjs` → 20/20.

### Identité vérifiée
- Marque « YourCut AI by Quantum », logo Y Nova Cut blanc sur noir
  (`icons/icon.svg`, titre SVG FR), manifest `lang: fr`,
  `theme_color #1d4ed8`, `background_color #000000`, nom/short_name
  YourCut. Français actif par défaut (`<html lang="fr">`, aucun sélecteur
  de langue dans la PWA : français seul, assumé).

### i18n natif (lecture seule, zones Craft)
- Montage : `fr.tsv` présent, langues par défaut en+fr, fr embarqué en
  premier (`default_build_offers_french_and_english_only`).
- Audio : `locales/fr` présent. Effets : `i18n/ui.rs` présent.

## Blocage exact — thème clair Montage natif (hors zone)
- Le bug connu est dans la zone Craft (tâche 1), donc **non corrigé ici**
  conformément au découpage : `craft/filmcraft/crates/ui-egui/src/appearance.rs`
  `defaults()` sert `quantum.royal` aux deux modes.
- État lu le 2026-12-21 au soir : `quantum-royal.json` contient bien un
  vrai clair (`surface.background #e8effc`, texte `#0f172a`) et un sombre
  (`#060a14` / `#f8fafc`) — la définition est prête, c'est la résolution
  du mode qui restait en échec sur la capture existante
  `docs/captures-linux/11-montage-clair.png` (luminance 34,0 vs sombre
  28,6 ; Effets clair 192,3 et Audio clair 208,4 PASS).
- À refaire par la tâche 1 / intégration (tâche 11) : recompiler Montage,
  re-capturer clair/sombre natifs, viser luminance clair ≥ sombre + 30.
  La PWA, elle, a un Montage clair prouvé (ci-dessus).

## Non vérifié
- Appareil réel (téléphone/tablette de Nlox), GPU réel, Wayland.
- Captures natives Montage/Effets/Audio après correction Craft (binaires
  locaux antérieurs, pas de rebuild dans cette zone).
- Vue Connexion (tâche 2) : non capturée ici, accueil 1er lancement vu
  en passant (français, identité OK) mais non audité.
- Données du catalogue modèles : « Lower-third verre royal » subsiste
  dans `templates-catalogue.json` (généré depuis `yourcut/templates/`,
  autre zone) — à franciser à la source puis régénérer.

## Reste pour la tâche 11 (intégration)
1. Intégrer ce dossier de captures + la correction FR (2 lignes).
2. Après fix Craft Montage clair : captures natives finales clair/sombre
   des 3 apps dans `docs/captures-linux/` + rapport luminance.
3. Franciser « Lower-third » à la source templates si Nlox valide.

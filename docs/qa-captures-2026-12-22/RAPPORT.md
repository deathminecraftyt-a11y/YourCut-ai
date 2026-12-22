# QA captures clair/sombre bureau/téléphone — Agent 20/20 (2026-12-22)

Skills : `browser-qa-audit` + `quantum-royal-glass-style`. Zone exclusive
QA : aucun code produit touché, aucun commit/push. HEAD `1c945eb`,
`yourcut/web` propre pendant l'audit. PWA servie en local
(127.0.0.1, serveur intégré aux scripts), Chromium Playwright 1.65.2,
`prefers-reduced-motion: reduce`, locale fr-FR.

## Preuves produites (ce dossier, 11 Mo)

- **32 captures** : 6 vues (Projets, Montage, Modèles, Ajouts, Quantum,
  À propos) × clair/sombre × téléphone 390×844 + bureau 1280×800
  (= 24), + Ajouts forcée QA clair/sombre ×2 tailles (4), + Ajouts vide
  bug ×2, + tablette 768 et téléphone 360 sombre (2).
- Scripts reproductibles : `captures.cjs` (parcours complet, contrôles
  exercés, `ONLY=telephone-390|bureau-1280|tablette-768,telephone-360`)
  et `captures-rapides.cjs` (bureau par lots `THEME`/`VIEWS`, voir §4).
- Résultats machine : `resultats-telephone-390.json` (39 checks, 33 OK),
  `resultats-tablette-768-telephone-360.json` (18 checks, 16 OK),
  `resultats-bureau-1280.json` + `resultats-bureau-rapide-*.json`.
  **0 erreur console, 0 erreur page, 0 réponse ≥400, 0 requête externe**
  sur tous les runs.

## 1. Manquants priorisés

### P0 — Vue « Ajouts » totalement inaccessible (écran vide)
Cliquer **Ajouts** (téléphone et bureau, clair et sombre) masque toutes
les vues : `vue active=null`, fond royal seul
(`telephone-390-ajouts-vide-bug.png`, `bureau-1280-ajouts-vide-bug.png`,
`*-ajouts-clair/sombre.png`). Le lien profond `#community` donne le même
écran vide. Cause racine : `showView()` dans `yourcut/web/app.js:847`
liste `["projects","timeline","templates","connexion","about"]` —
**`community` absent**, alors que la nav (index.html:73), la section
`#view-community` et le routage hash (app.js:1975) le connaissent.
Correction d'un mot (ajouter `"community"` à la liste) + re-test nav,
hash et sortie de vue (sans elle, une vue community démasquée resterait
visible par-dessus Quantum/À propos — observé en QA forcée).
Le contenu lui-même fonctionne une fois démasqué en QA forcée
(`*-ajouts-forcee-qa-*.png` : filtres, cartes, création locale OK) —
c'est un bug de navigation, pas de contenu. **Bloque l'espace ajouts
communautaires public exigé sur tous les projets Quantum.**

### P1 — Consentement : case YourCut cochée en silence
« Lecture seule (défaut) » coche aussi `yourcut:read` pourtant
`disabled` et « Bientôt » (app.js:1622-1625, journal « 5 services »
alors que 6 cases sont cochées). `requestedScopes()` exclut les cases
désactivées (app.js:1310) donc rien n'est demandé au serveur — mais
l'UI affiche un accès YourCut coché, contraire à « jamais demandé »
(README web). Exclure les cases `disabled` des deux boutons
consentement. Même famille : « Tout décocher » décoche aussi les
désactivées (invisible, incohérent).

### P1 — Cibles tactiles < 44 px (téléphone)
Mesuré sur captures/checks : `search-input` 268×**26 px** (Projets,
clair+sombre ; le champ parent fait 52 px mais l'input seul est la zone
de saisie), cases à cocher consentement **22×22 px** (Quantum,
clair+sombre). Le reste des contrôles visibles ≥ 44 px. Porter
l'input à pleine hauteur du champ et les labels de consentement à
≥ 44 px de hauteur cliquable.

### P2 — Chips Ajouts en colonne pleine largeur sur téléphone
La toolbar communauté n'utilise pas `.chips` (flex-wrap) : les 7 filtres
s'empilent en pleine largeur et remplissent l'écran avant le contenu
(`telephone-390-ajouts-forcee-qa-sombre.png`). Bureau OK (rangée).
Envelopper dans `.chips` comme Modèles/Projets.

### P2 — Montage téléphone : contrôles lecture sous le pli
L'aperçu 9:16 pousse play/scrub/timecodes à moitié sous la barre de
navigation basse au premier écran 390×844
(`telephone-390-montage-sombre.png`) ; il faut scroller pour scrubber.
Plafonner la hauteur d'aperçu en compact (ex. `max-height: 52vh`).

### P2 — Contrôles désactivés sans explication au point de contact
Inventaire visible (Quantum) : `accueil-create`, `accueil-signin`,
`oauth-open`, `link-continue`, `link-pause`, `link-revoke`, `link-scan`,
`revoke-device` + cases YourCut. L'explication existe dans la page
(client officiel non pré-enregistré, relais non câblé) mais les boutons
désactivés n'ont ni `title` ni `aria-describedby` : au doigt/clavier,
ils sont inertes sans raison annoncée. Cohérent avec l'état honnête
« Bientôt », à rendre explicite par contrôle.

### P3 — Étiquettes techniques visibles dans Ajouts
Badges `effet_visuel` / `transition` / `preset` en snake_case anglais
sur les cartes (`bureau-1280-ajouts-forcee-qa-clair.png`) alors que les
filtres sont en français. Mapper vers les libellés FR.

## 2. Vérifié OK (preuves)

- **Style royal** : `--primary` = `#1d4ed8` clair / `#3b82f6` sombre
  (mesuré, les deux tailles), `backdrop-filter: blur(16px)
  saturate(1.55)` sur les surfaces verre, fond `#quantum-bg-stage`
  `pointer-events:none`, 5 orbes, aucune mascotte/néon, texte lisible
  sur les 32 captures relues visuellement (échantillon : projets clair,
  montage sombre tél+bureau, quantum clair, ajouts forcée).
- **Aucun débordement horizontal ni élément coupé** : 5 vues
  accessibles × clair/sombre × 390/1280, + 6 vues (Ajouts forcée) en
  768×1024 et 360×640 sombre-système.
- **Contrôles exercés téléphone** (clics réels) : recherche sans
  résultat → état vide, réinitialiser, filtre Shorts 2/4, ouverture
  projet → Montage, play/pause (aria-label bascule), scrub à 500,
  catégorie « Bandeaux bas », filtre Ajouts (forcé) + création locale
  avec statut, consentement tout décocher / lecture seule, apparence
  cristal+saphir+animation coupée **appliquée et persistante après
  rechargement**, retour défauts, bascule thème sombre mémorisée et
  persistante, focus clavier visible (outline solid 2px).
- **Bureau** : mêmes vues/thèmes sans débordement, accent mesuré,
  focus visible, contrôles principaux exercés avant saturation (§4).
- Nav française 6 libellés, accueil premier lancement = Connexion,
  identité « YourCut AI by Quantum », mention licence en pied de nav.

## 3. Non vérifié

- Appareil réel de Nlox (téléphone/tablette), GPU réel, Wayland,
  installation PWA, hors-ligne service worker, zoom 200 %, lecteur
  d'écran, contraste sur pixels réels (le calcul tokens reste
  `docs/qa-fond-royal.md` : muted clair sur verre balanced et texte
  direct sur fond photo restent les points faibles connus).
- Parcours OAuth/appairage réels : client officiel `null`, relais
  `wired=false` — boutons désactivés, rien à exercer sans serveur.
- Captures natives Craft (Film/Effect/Sound) : hors zone, autre agent.
- Re-test après correction P0 : à faire par l'agent qui corrige
  (relancer `captures.cjs`, les checks Ajouts doivent passer).

## 4. Limite d'environnement (honnête)

La machine était saturée par les 20 agents en parallèle (load moyen
jusqu'à ~35 pour 1,5 CPU) : dispatch de clics Playwright et captures
bureau 1280 dépassaient régulièrement les timeouts. Contournement
documenté dans les scripts : repli clic DOM **signalé comme FAIL**
(`clic replie DOM`), bureau capturé par lots via
`captures-rapides.cjs`, résultats écrits en incrémental. Ce n'est pas
un défaut produit prouvé — mais la lourdeur du rendu verre+orbes en
software rendering mérite une mesure fps sur appareil réel (§3).

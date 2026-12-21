# QA UI / connexion / thème — 2026-12-21

Zone : `yourcut/web`, `yourcut/connexion` (aucun commit). Skills :
`quantum-royal-glass-style`, `browser-qa-audit`. Captures régénérables :
`node docs/captures/ui-connexion-2026-12-21/captures.mjs` (Playwright local,
serveur statique éphémère, aucun appel externe).

## Captures

| Fichier | Vue | Taille | Thème |
|---|---|---|---|
| `01-accueil-clair-desktop.png` | Accueil compte Quantum | 1440×900 | clair |
| `02-accueil-sombre-desktop.png` | Accueil compte Quantum | 1440×900 | sombre |
| `03-accueil-clair-mobile.png` | Accueil compte Quantum | 390×844 | clair |
| `04-accueil-sombre-mobile.png` | Accueil compte Quantum | 390×844 | sombre |
| `05-montage-clair-desktop.png` | Montage | 1440×900 | clair |
| `06-montage-sombre-desktop.png` | Montage | 1440×900 | sombre |
| `07-montage-clair-mobile.png` | Montage | 390×844 | clair |
| `08-accueil-clair-tablette.png` | Accueil compte Quantum | 768×1024 | clair |

Mesures (toutes captures) : `lang="fr"`, débordement horizontal 0,
0 erreur console, 0 requête externe. Premier lancement mobile 390×844 :
les trois choix tiennent dans le premier écran (Créer 521–569 px,
Continuer local 637–685 px, barre de navigation vers 768 px).

## État vérifié

- Accueil premier lancement (vue Quantum) : Créer un compte Quantum /
  Se connecter / Continuer sans compte en local. E-mail pré-rempli
  `nloxyt.official@gmail.com` = suggestion modifiable (`login_hint`),
  ni conservée ni privilège ; rôle admin uniquement si confirmé par le
  serveur Quantum (`resolveAccountRole` ignore l'e-mail ; modèle Python
  `yourcut/connexion/accueil.py` identique, tests dédiés).
- Créer/Se connecter restent **désactivés et dits comme tels** : le client
  officiel YourCut Web n'est pas encore pré-enregistré côté Quantum
  (`clientId: null`, aucun appel réseau). Activation = poser l'identifiant
  pré-enregistré dans `QUANTUM_OAUTH` (OAuth 2.1 PKCE déjà câblé, scopes
  lecture par défaut des 5 services, YourCut « Bientôt » jamais demandé,
  tokens mémoire seule, révocation `/revoke`).
- Continuer local : choix mémorisé (affichage seul), ouvre Projets,
  aucun envoi. Exercé en navigateur réel.
- Audit contrôles (navigateur réel) : navigation 5 vues, recherche +
  filtres projets, lecture/pause/scrub Montage, filtres Modèles,
  consentements (lecture défaut, écrire⇒lire, tout décocher), code
  d'appairage (forme seule, non envoyé), verre/nuance/animation et thème
  clair/sombre persistés après rechargement, cibles ≥ 44 px.
- FR actif : `lang="fr"`, interface française, vue « Timeline » renommée
  « Montage » (id interne `timeline` et lien `#timeline` conservés).
  Mention licence « Based on YourCut AI by Quantum, created by Nlox »
  conservée telle quelle.
- Thème clair Montage (web) : surfaces verre bleu royal lisibles,
  pistes contrastées ; en sombre, piste vidéo `#2563eb` / audio
  `#1d4ed8` (texte blanc AA, avant `#3b82f6` ≈ 3,7:1) et libellés de
  clips tronqués en ellipse (libellé complet en `title` + liste Clips).
- Thème clair Montage natif (FilmCraft) : déjà dans HEAD
  (`quantum.royal` clair `#1D4ED8`, `theme_for("light")` → mode Light,
  tests `light_theme_has_light_chrome_and_plot_surfaces` et
  `a_light_appearance_mode_seeds_and_is_followed` relus, tokens
  `quantum-royal.json` vérifiés). **Non recompilé ici : pas de cargo
  sur cette VM.** FR natif : catalogue `fr.tsv` embarqué dans le build
  par défaut FR+EN (assertions `i18n/tests.rs` relues), langue par
  défaut `system` — aucun changement craft dans cette zone.

## Correctifs de cette passe (`yourcut/web` uniquement)

1. Premier lancement resserré (`body[data-welcome="1"]` posé par
   `renderConnexion`) : chapeau dupliqué masqué, en compact logo +
   titre + état sur une ligne, textes d'accueil raccourcis — les trois
   choix sont visibles sans défiler sur téléphone.
2. « Timeline » → « Montage » (nav, titre, boutons, aria-labels).
3. Contraste AA des pistes en thème sombre + ellipse des clips.
4. Test de non-régression `test_accueil_premier_ecran_et_montage_fr`.

## Tests

- `python3 -m unittest yourcut.web.tests.test_web` : 34 OK.
- `node --test yourcut/web/tests/test_app_js.mjs
  yourcut/web/tests/test_service_worker.mjs` : 30/30.
- `python3 -m unittest discover -s yourcut/connexion/tests` :
  63 OK (2 échecs attendus préexistants).

Non vérifié : connexion Quantum réelle (client non enregistré),
compilation/capture FilmCraft natif (pas de cargo), appareil réel.

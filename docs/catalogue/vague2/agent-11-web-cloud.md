# Agent 11/15 vague 2 — Web / cloud / docs connexion

Date : 2026-12-23 ~03:03 CET. Zone : `yourcut/web/`, `docs/connexion/`
(relais + cloud). Base : rapport agent 10
(`docs/catalogue/agents-20261223/agent-10-web-cloud-relais.md`).
Arbre partagé : aucun commit/push, aucun fichier hors zone touché
(les modifications d'autres agents présentes au `git status` initial
sont intactes).

## Corrigé

1. **Compteurs de capacités faux (P0 agent 10)** — « 74 capacités »
   supprimé de `docs/connexion/relais-toujours-actif.md` et
   `docs/connexion/yourcut-cloud-sans-machine.md`. Remplacé par la
   source qui fait foi (`TOOL_SCOPES` dans `yourcut/mcp/scopes.py`,
   jamais recopié) + instantané daté : **83 outils au 2026-12-23,
   38 lecture + 45 écriture** (vérifié par import, ci-dessous ; HEAD
   `3564f4c` annonce déjà 83, donc plus d'écart arbre sale sur ce
   chiffre). Les compteurs anciens de `docs/connexion/systeme.md`
   (38/71/12) sont des preuves datées du 2026-12-21, laissés tels
   quels comme historique.
2. **Badge « Démo locale · lecture seule » périmé (P1)** — badge
   d'état réel : fonction pure `resolveStateBadge` (appairé en ligne /
   en pause / heartbeat en cours > connecté Quantum > local sans
   compte > démo locale), branchée dans `renderConnexion()` et
   `renderLink()` (`#state-badge` / `#state-badge-text`, `role=status`).
   `brand-sub` → « Projets démo locaux · Quantum optionnel » ; titre
   d'onglet et nom du manifest sans « Projets démo » (description
   manifest/meta honnête : démo locale + ajouts/preuves sur l'appareil
   + connexion optionnelle). `CACHE_NAME` SW bumpé v16 → **v17**.
3. **« Seule origine tierce » faux (P1)** — README web : les 3 origines
   listées avec déclencheur (auth/relais Quantum, `api.openverse.org`,
   `commons.wikimedia.org`, uniquement sur action explicite) + hôtes
   de fichiers d'assets choisis en https.
4. **En-têtes CSP/sécurité (P2)** — `yourcut/web/vercel.json` : règle
   globale `/(.*)` avec CSP (`script-src 'self'`, `object-src 'none'`,
   `frame-ancestors 'none'`, `base-uri/form-action 'self'` ;
   `img/media/connect-src https:` assumé et documenté pour aperçus +
   téléchargement d'assets choisis, `style-src 'unsafe-inline'`),
   `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
   `Permissions-Policy` (caméra/micro/géo/paiement coupés,
   `screen-wake-lock=(self)`), `X-Frame-Options: DENY`,
   `Cross-Origin-Opener-Policy: same-origin`.
5. **Bouton QR inerte (P2, partiel)** — explication en texte visible
   (`#link-scan-note`, `aria-describedby`), plus seulement un
   `title` invisible au tactile. Le scan lui-même reste non branché
   (bouton désactivé, dit honnêtement ; rouvrir `camera` dans la CSP
   le jour où il marche).
6. **Cloud Render honnête** — `docs/connexion/yourcut-cloud-sans-machine.md`
   §« État réel au 2026-12-23 » : `waiting_pairing`, **0 capacité
   cloud aujourd'hui**, `device_id: null` public (et futur
   `device_id` non secret visible une fois appairé, assumé).
   Appairage = **geste parent/Nlox uniquement** (code
   `yourcut.pairing_start` collé comme secret `YOURCUT_PAIRING_CODE`
   dans Render, redéploiement immédiat) : aucun code généré, aucun
   secret manipulé par cet agent.

Tests ajoutés/mis à jour : `resolveStateBadge` (Node), badge/QR/
origines/en-têtes Vercel (Python), test SW qui lit `CACHE_NAME`
depuis la source au lieu de le coder en dur (cassait à chaque bump).

## Preuves (commandes, sorties réelles)

- `grep -rn '74 capacités' docs/connexion/*.md yourcut/web/README.md`
  → aucune occurrence (exit 1).
- Compte réel : `python3 -c "from yourcut.mcp.scopes import
  TOOL_SCOPES,SCOPE_READ; …"` → `83 38 45` ; HEAD
  `3564f4c registre: voice/render/export branches (83/83 …)`.
- Cloud lecture seule : `curl https://yourcut-cloud.onrender.com/health`
  → HTTP 200
  `{"service":"yourcut-cloud","status":"waiting_pairing","paired":false,"device_id":null,"relay_alive":false,"heartbeat_age_s":null,"error":null}`
  (deux fois, ~03:03 CET).
- Web live : `curl -I https://yourcut-web.vercel.app/` → 200, mais
  **aucun en-tête CSP/nosniff/referrer/permissions encore** : le
  `vercel.json` corrigé n'est pas déployé (pas de push dans cette
  vague). À re-vérifier après déploiement.
- `python3 yourcut/web/tests/test_web.py` → **42 tests OK**
  (41 avant + en-têtes ; badge/QR/origines dans le test existant).
- `node --test yourcut/web/tests/test_app_js.mjs
  yourcut/web/tests/test_service_worker.mjs` → **52/52 pass**
  (dont nouveau test `resolveStateBadge`, 6 états + priorité pause).
- `node --check yourcut/web/app.js` OK ; `vercel.json` et
  `manifest.webmanifest` JSON valides.
- Diff zone : 11 fichiers, +203/−16 (`git diff --stat -- yourcut/web
  docs/connexion`).

## Non vérifiés

- Rendu navigateur live (interdit pour cet agent) : badge dans les
  6 états au clic, 390/768/1280 px, console/réseau, OAuth et
  appairage PWA réels, installation PWA après bump SW v17.
- CSP en conditions réelles : page fonctionnelle + recherches
  Openverse/Wikimedia + aperçu/téléchargement d'asset sous la
  nouvelle CSP, **après déploiement Vercel** (non fait ici).
- Appairage cloud Render : geste secret parent/Nlox, non fait,
  aucun code généré ; `yourcut.device_status` via MCP non appelé
  (hors zone).
- Premier lancement sur `#connexion` (P3 agent 10) : choix produit,
  inchangé, à valider par Nlox.

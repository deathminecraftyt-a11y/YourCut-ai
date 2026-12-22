# Correction P0 Ajouts + préparation Vercel (2026-12-22)

## Cause racine
`showView()` dans `yourcut/web/app.js` listait
`["projects","timeline","templates","connexion","about"]` — **`community`
absent** — alors que la nav (`data-view="community"`), la section
`#view-community` et le routage hash `#community` le connaissaient.
Cliquer Ajouts masquait donc toutes les vues (écran vide, P0 du
`../RAPPORT.md`).

## Correction (zone `yourcut/web/**` uniquement, aucun commit/push)
- `yourcut/web/app.js` : ajout de `"community"` à la liste de `showView()`
  (ordre de la nav).
- `yourcut/web/service-worker.js` : `CACHE_NAME` `yourcut-web-v7` → `v8`
  (règle README : incrémenter à chaque fichier mis en cache modifié).
- `yourcut/web/tests/test_web.py` : nouveau test de régression
  `test_showview_couvre_toutes_les_vues_nav` (liste showView == nav,
  section présente pour chaque vue).
- `yourcut/web/tests/test_service_worker.mjs` : seeds de cache v7 → v8.
- `yourcut/web/vercel.json` (nouveau) : PWA statique, headers
  service worker (`no-cache` + `Service-Worker-Allowed: /`), manifest
  (`application/manifest+json`), index/js/css/json en revalidation,
  icônes 1 jour. Pas de `cleanUrls` (le SW précache `index.html`, une
  redirection casserait le repli navigation hors-ligne).
- `yourcut/web/.vercelignore` (nouveau) : exclut tests/README/générateur
  d'icônes du déploiement.

## Tests réels
- `python3 yourcut/web/tests/test_web.py` : **36 tests OK**.
- `node --test yourcut/web/tests/test_app_js.mjs` : **29/29**.
- `node --test yourcut/web/tests/test_service_worker.mjs` : **13/13**.

## Captures (ce dossier, `captures-ajouts-fix.cjs`, Chromium Playwright)
8 captures : Ajouts + À propos après sortie de vue, × téléphone 390×844 /
bureau 1280×800 × clair/sombre. **26 checks, 0 FAIL** : clic réel nav
Ajouts → `view-community` seule visible (3 cartes), sortie → `view-about`
seule, lien profond `#community` OK aux deux tailles, pas de débordement
horizontal, **0 erreur console, 0 erreur page, 0 réponse ≥400,
0 requête externe**. Détail : `resultats-ajouts-fix.json`.
Non corrigé ici (hors P0, déjà au rapport QA) : chips Ajouts pleine
largeur sur téléphone (P2), badges snake_case (P3).

## Vercel — préparé, NON déployé
Vérifié via le connecteur (`/opt/hatch/bin/vercel`) : connecté, équipe
« Nlox » (slug `nlox`), 2 projets (`quantum-mcp`, `quantum-search`),
**aucun projet YourCut**. Le connecteur exige une approbation interactive
pour tout changement et la CLI Vercel officielle n'est pas installée/
connectée localement : aucun déploiement fait, aucun secret, aucun achat.

Commande exacte prête (génère le payload puis déploie après approbation) :

```sh
python3 docs/qa-captures-2026-12-22/ajouts-fix/preparer-deploiement-vercel.py
/opt/hatch/bin/vercel call-tool --name create_deployment \
  --arguments-json "$(cat /tmp/yourcut-vercel-deployment-args.json)"
```

Payload validé en dry-run : projet `yourcut-web`, cible `production`,
framework `null` (statique), 15 fichiers servis (231 481 octets),
`app.js` du payload identique au disque et contenant la correction.
Alternative CLI officielle si Nlox la connecte :
`cd ~/workspace/YourCut-ai/yourcut/web && vercel deploy --prod --name yourcut-web --yes`
L'URL finale est celle retournée par le déploiement (attendue
`https://yourcut-web.vercel.app`, à confirmer) ; vérifier ensuite
`curl -sI <url>/`, le `<title>` et le `Cache-Control` de
`/service-worker.js` (commandes affichées par le script).

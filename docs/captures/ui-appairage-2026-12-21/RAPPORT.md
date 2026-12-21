# Captures UI appairage — tâche 12d (2026-12-21)

100 % local : `yourcut/web` servi sur 127.0.0.1, Playwright local,
aucune requête externe (vérifié par écoute `request`), aucune erreur
console/page. Script : `captures.mjs` (relançable tel quel).

- `01-appairage-clair-desktop.png` — 1440×900 clair
- `02-appairage-sombre-desktop.png` — 1440×900 sombre
- `03-appairage-clair-mobile.png` — 390×844 clair (relue visuellement)
- `04-appairage-sombre-mobile.png` — 390×844 sombre

Scénario joué sur chaque capture : vue `#connexion`, saisie du code
factice `ABCD-EFGH` (bouton Appairer s'active), clic Appairer →
note « Appairage pas encore branché… Code non envoyé, non conservé,
non brûlé », champ code effacé, état « ○ Non appairé », journal
« Appairage non fait (relay_not_wired) : aucun état créé », Pause et
Révoquer désactivés, débordement horizontal 0, requêtes externes 0.

Non prouvé par ces captures : appairage réel (serveur non déployé,
décision Nlox — MCP YourCut en toute dernière étape), rendu sur
l'appareil réel de Nlox.

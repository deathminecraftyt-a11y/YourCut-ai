# wave20/10 — Vue live lecture seule (isolée, non publiée)

Zone : `yourcut/wave20/10-live-view-ui/` — aucun fichier existant modifié,
aucune publication, aucun réseau. À intégrer plus tard par le coordinateur.

## Contenu
- `live-view.js` — machine à états + ingestion validée (navigateur et Node).
- `index.html` + `live-view.css` — démo locale autonome (données fictives étiquetées « démo »).
- `test_live_view.mjs` — `node --test test_live_view.mjs`

## Contrat
- **Lecture seule invariant** : `controlsFor(state).editable === false` toujours.
  Seules intentions émises : `pause` (annulable par reprise), `resume`, `stop`
  (confirmation UI, session terminée). L'hôte exécute et confirme par `transition()`.
- États : `idle, connecting, live, waiting-approval, paused, reconnecting,
  offline, stopping, stopped, completed, error`. Transitions illégales refusées.
- Événements hôte : `{seq, kind, text, at?, x?, y?, visible?}`,
  kind ∈ `narration|action|approval|system|warning|error|cursor`.
  `seq` entier croissant : doublons et hors-ordre rejetés, trous comptés (`gapCount`),
  journal borné (500 par défaut), curseur borné 0..1 et hors journal.
- Rendu : `textContent` uniquement (aucune injection HTML), `aria-live` narration/journal.

## Design Premium appliqué
Feedback au toucher (`:active`), mouvement en petites étapes 150–300 ms avec
stagger 40 ms, `prefers-reduced-motion`, une seule famille d'icônes SVG trait 1.8
(aucune emoji-icône), cibles ≥48 px, tokens Quantum royal `#1D4ED8/#3B82F6`
clair/sombre, haptique rare (stop seulement, après geste), pires moments conçus :
hors-ligne, erreur, approbation requise, pause, arrêté, journal vide.

## Non vérifié
Rendu navigateur réel / captures téléphone-tablette-bureau, branchement hôte réel
(appareil, MCP), lecteur d'écran. Démo locale uniquement.

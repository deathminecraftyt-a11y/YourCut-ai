# Audit critic-loop — préparation MCP Quantum YourCut (2026-12-22, agent 19/20)

> **Historique daté — ne décrit plus l'état.** Depuis, `yourcut.*` est
> déployé dans le MCP Quantum unique (au 2026-12-23 19:09 CET,
> sonde agent 38 : guide v1.51.0, 199 outils,
> 92 `yourcut.*` = 85 dispatch + 7 méta). État courant, erreurs,
> pagination et régénérations : `README.md` et
> `ERREURS-PAGINATION.md` de ce dossier (2026-12-23).

Revue adversariale de la zone « manifeste / guide / scopes, aucun
déploiement ». Chaque faille est corrigée avec preuve ou documentée
comme limite assumée.

## Failles trouvées et corrigées

1. **Patch de préparation périmé et dangereux.** 
   `docs/mcp-quantum-yourcut-preparation.patch` (et sa copie
   `…-staged.patch`, non suivie par git) intègrent 12 outils et un
   guide v1.6/v1.7, alors que le serveur local expose 68 outils et
   que le MCP live a depuis beaucoup évolué (0 `yourcut.*`).
   Appliqué tel quel, il déploierait une surface fausse.
   → Manifeste régénéré depuis les sources de vérité + avertissement
   explicite dans `README.md` de ce dossier. Les patchs n'ont pas été
   supprimés (décision du coordinateur/Nlox).
2. **Chapitre guide IA périmé.** `docs/guide-ia/06-yourcut-montage.md`
   décrit 41 outils et des écarts déjà résolus (ex. `keyframe_set`
   « n'existe pas » : il est branché depuis le 2026-12-22).
   → Porte n°3 du README : régénération depuis le manifeste avant
   déploiement. Non réécrit ici : il appartient au guide obligatoire
   côté MCP, pas à ce dépôt seul.
3. **`job_start`/`job_cancel` en write sans approbation de plan.**
   Trouvé par le test `scope≠approbation`. Intentionnel et documenté
   dans `scopes.py` (kinds sensibles gardés par le gestionnaire de
   jobs, cancel arrête du travail), mais invisible pour un intégrateur
   MCP qui lirait « approval=none » comme « écriture libre ».
   → Champ `approval_exceptions` explicite dans le manifeste + test
   d'exactitude (toute nouvelle exception casse le test).
4. **Statut registre trompeur.** `voice_generate`, `render_create`,
   `export_interchange` : `declare_non_branche` au registre mais
   routés en approbation renforcée par le serveur. Compteur
   « branche_reel=65 » vs 68 exposés : écart expliqué, pas masqué
   (README, section pièges).
5. **Dérive silencieuse possible entre 4 sources** (registre, scopes,
   specs serveur, capacités relais). → Le générateur échoue
   (fail-closed) sur toute divergence ; `--check` détecte un
   manifeste périmé. Prouvé : génération + `--check` verts,
   8/8 tests verts.

## Passes sécurité / performance

- Sécurité : aucun secret, chemin local ni jeton dans le manifeste
  (test par motifs) ; `feature_flag_default=false`,
  `status=not_deployed` testés ; scope≠approbation testé outil par
  outil ; exclus jamais exposés testés nommément.
- Performance : génération ~18 s (import du serveur local), acceptable
  pour un outil de préparation ; manifeste ~68 outils, hashes courts.
  Pas de réseau, aucune écriture hors `manifeste.json`.

## Limites assumées / non vérifié

- Rien n'est déployé ni testé contre le MCP Quantum live : c'est la
  consigne (dernière étape, décision Nlox). Les portes 1–7 du README
  restent à franchir alors.
- Le contrat d'erreurs du manifeste (`insufficient_scope`,
  `yourcut_not_linked`, `tool_not_available`, `approval_required`)
  est celui documenté localement ; sa parité exacte avec le serveur
  MCP Quantum reste à prouver par les tests de la porte n°5.
- Rendu visuel transitions/titres/keyframes non prouvé : le guide
  futur ne doit pas le promettre (piège documenté).
- « Qu'est-ce qui ferait échouer ceci chez Nlox ? » : appliquer le
  vieux patch, ou annoncer `yourcut.*` live avant la preuve
  `tools/list` authentifiée sur son appareil. Les deux sont barrés
  par le README et la porte n°6.

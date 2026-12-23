# Agent 15/15 — Intégration, protocole Claude, journal de progression

Vague YourCut Craft MCP CLI, 2026-12-23. Zone : plan d'intégration + protocole
de revérification Claude à chaque lot + journal de progression. Aucun autre
code, aucun push (conformément à la mission).

Skill suivi : `route_work_to_other_ais`
(`~/workspace/custom-skills/route_work_to_other_ais/SKILL.md`, présent et lu).

## Livrable

- Journal initial créé :
  `docs/catalogue/PROGRESS-CRAFT-MCP-CLI.md` — source unique d'état de la vague,
  pensée pour survivre aux compactions/remplacements de VM et servir de point de
  reprise à chaque tick du schedule et à chaque nouvel agent.

## Contenu du journal

1. **État au 2026-12-23** tel que transmis au lancement : 74 capacités en ligne,
   SoundCraft non branché MCP (écart prioritaire), matrice 33/1320 prouvées,
   15 agents permanents jusqu'à terminer totalement, Claude revérifie à chaque
   lot, schedule 10 min déjà créé `yourcut-craft-mcp-cli-10min`. Contexte
   honnête rappelé : MCP Quantum unique seule porte, appareils vus hors ligne
   au dernier retest Claude rapporté — relais appareil non prouvé.
2. **Plan d'intégration lots A–H** : A FilmCraft MCP/CLI, B EffectCraft,
   C SoundCraft (priorité, non branché), D registre/scopes/parité CLI,
   E preuves et matrice 1320, F sécurité/approbations, G guide MCP/doc,
   H intégration finale/déploiement. Chaque lot a une zone, un contenu et une
   sortie prouvée exigée ; dépendances explicites (H attend A–G, G attend D,
   E et F accompagnent chaque lot).
3. **Organisation des 15 agents** (selon le skill) : zones étroites, un agent
   par zone, écritures partagées sérialisées chez un intégrateur unique, montée
   en vagues contrôlées avec vérification de fluidité malgré le nombre demandé,
   réduction immédiate si saturation, inventaire running/finished/lost avant
   toute relance, checkpoint par zone, agent debug séparé après intégration.
4. **Protocole revérification Claude à chaque lot** : surface exacte nommée et
   consignée ; pack de passation par lot avec manifeste inclus/exclu, sans
   secret, lecture prouvée par Claude (nombre de fichiers, noms, détail connu)
   avant transfert complet ; annonce du test live à Nlox ; retest live minimal
   (guide d'abord, `tools/list` concordant, `whoami` honnête, lecture réelle,
   écriture approuvée + relecture, test négatif, état appareils dit tel quel) ;
   verdict écrit consigné (accepté / réserves / refusé) ; compteurs mis à jour
   uniquement sur verdict + preuves ; timebox et bascule tôt si stall, arrêt du
   reconditionnement après deux échecs de lecture. Aucun lot clos sans verdict
   Claude. Nlox se connecte lui-même à son compte Claude ; pas d'automatisation
   de cette connexion.
5. **Rythme schedule 10 min** : à chaque tick, relecture du journal, inventaire
   des agents, progression vérifiée par dernière activité/sortie réelle,
   relance des zones finies, blocages signalés avec l'action qui débloque ;
   rapports à Nlox sur fait nouveau, pas de check-in vide.
6. **Critères d'arrêt du schedule** : lots A–H clos avec verdicts Claude sans
   réserve ouverte ; SoundCraft branché et prouvé live ; parité CLI démontrée ;
   matrice prouvée ou classée hors périmètre avec raison ; guide live
   concordant ; tests sécurité négatifs verts ; verdict Nlox sur appareil réel ;
   journal final complété. Arrêt anticipé : ordre de Nlox, règle crédits
   (checkpoint d'abord), ou blocage externe rendant les ticks inutiles — dit une
   fois plainement plutôt que bouclé en silence.
7. **Journal des lots** (tableau à remplir à chaque tick/verdict, première ligne
   = création du journal) et **non-vérifiés assumés** : relais appareil écran
   verrouillé, rendu visuel effets, parité CLI exhaustive, 1287 lignes de
   matrice non prouvées, verdict appareil réel.

## Preuves et limites

- Preuve d'exécution : les deux fichiers écrits (journal + ce rapport) ;
  répertoire `docs/catalogue/agents-20261223/` créé pour les rapports de la
  vague. Aucun code touché, aucun push.
- Arbre de travail déjà modifié par d'autres agents au moment de l'écriture
  (registre/scopes MCP, fichier SoundCraft non suivi, etc.) : non touché, non
  jugé ici — c'est le travail des zones concernées, à prouver dans leurs lots.
- Les chiffres de départ (74, 33/1320) sont ceux transmis dans la mission, pas
  recomptés par cet agent ; le protocole impose de ne les faire évoluer que sur
  preuve + verdict Claude.
- Non vérifié par cet agent : existence/état live du schedule
  `yourcut-craft-mcp-cli-10min` (annoncé déjà créé dans la mission), état réel
  des 14 autres agents, et tout comportement live du MCP.

## Prochaine étape recommandée

Lancer les zones A–D en vagues contrôlées avec priorité au lot C (SoundCraft),
chaque zone rapportant dans `agents-20261223/` et l'intégrateur tenant le
journal à jour à chaque tick de 10 minutes ; premier verdict Claude attendu sur
le lot C.

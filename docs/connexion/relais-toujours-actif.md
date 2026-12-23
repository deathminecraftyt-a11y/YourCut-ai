# YourCut toujours actif (écran verrouillé, pas éteint)

Objectif : que Claude / le MCP Quantum unique voie un appareil
YourCut **en ligne**, avec ses capacités annoncées, et que
`yourcut.project_list` réponde — même téléphone verrouillé.

## Réalité technique (honnête)

- **PWA navigateur** (`yourcut-web.vercel.app`) : depuis le
  2026-12-23 elle poll le relais toutes les 5 s après appairage
  (heartbeat : en ligne serveur si dernier poll < 90 s), annonce
  ses lectures web réelles (`project_list`, `project_get`,
  `timeline_get`, `template_list`, projets démo étiquetés), reprend
  immédiatement sur `visibilitychange` visible / `online` / focus,
  backoff réseau plafonné à 60 s, WakeLock écran quand visible.
  **Mais** un navigateur écran verrouillé peut être suspendu
  (iOS surtout, Android tue les onglets) : hors ligne après ~90 s,
  jeton en mémoire seule perdu au rechargement. Aucune PWA ne
  garantit le fond écran verrouillé.
- **App Android native** avec service de premier plan : la vraie
  solution téléphone, plus tard.
- **Relais sur machine toujours allumée** (machine Muse, serveur
  maison) : la solution fiable immédiate, ci-dessous. C'est elle
  qui annonce les capacités branchées du moteur local, dérivées de
  `yourcut/mcp/scopes.py` (`TOOL_SCOPES`, jamais recopiées ici :
  85 outils au 2026-12-23, 40 lecture + 45 écriture ; le compte qui
  fait foi est celui annoncé par l'appareil, `yourcut.device_status`,
  pas cette prose).

## Relais machine (`yourcut-relay`)

Un seul MCP à connecter côté IA :
`https://quantum-mcp-nlox.vercel.app/mcp`. Le relais est sortant
uniquement (poll/result), aucun port entrant. Les approbations
plan/enhanced restent enforced par le serveur local YourCut :
premier appel d'écriture = demande déposée, exécution seulement
après approbation locale exacte.

```bash
# 1. Dans Claude / le MCP Quantum : yourcut.pairing_start
#    -> code XXXX-XXXX (10 min, usage unique)
# 2. Appairer la machine (code lu sur stdin, jamais en argv/chat) :
printf '%s' 'XXXX-XXXX' | yourcut-relay \
  --root ~/workspace/yourcut-projects \
  pair --device-name "YourCut (machine Muse)"
# 3. Lancer en continu (relance auto intégrée, sans systemd) :
yourcut-relay --root ~/workspace/yourcut-projects \
  supervise --init-if-empty
# État sans secret :
yourcut-relay --root ~/workspace/yourcut-projects status
```

- Poll toutes les 3 s par défaut (`--idle-delay`), en ligne
  serveur < 90 s, capacités ré-annoncées à chaque poll.
- `--init-if-empty` crée un vrai projet local si la racine est
  vide (sinon `project_list` répond honnêtement
  `yourcut_not_linked`).
- `--read-only` : session locale lecture seule (les écritures
  dispatchées refusent `missing_scope`).
- Jeton d'appareil : coffre système si disponible, sinon fichier
  `0600` dans `~/.local/state/yourcut-relay` (`0700`, machine
  headless sans Secret Service) ; jamais dans le dépôt, le chat,
  argv ou les journaux. `status` affiche `vault_backend`.
- Un seul relais par dossier d'état (verrou `flock`) ; journaux
  horodatés sans secret ; `heartbeat.json` dans le dossier d'état.
- `pause` / `resume` / `revoke` : pause locale ≠ révocation ;
  révocation jamais affirmée sans réponse serveur.

### systemd (machine Linux classique)

Unité utilisateur fournie : `packaging/yourcut-relay.service`
(adapter chemins, puis `systemctl --user enable --now
yourcut-relay`). Sans systemd utilisateur ni cron (VM Muse),
`supervise` relance `run` avec backoff 2→60 s ; il s'arrête
proprement si non appairé / en pause / déjà actif au lieu de
boucler. Un redémarrage de la machine exige de relancer
`supervise` (ou l'unité systemd).

## Vérification

1. `yourcut.device_status` : appareil `online: true`, capacités
   non vides.
2. `yourcut.project_list` : `status: "done"` avec les projets de
   la racine du relais.
3. Téléphone verrouillé : rien à faire, c'est la machine qui
   répond. L'ancien appareil PWA hors ligne peut être révoqué
   (`yourcut.device_revoke`, approbation explicite) pour ne pas
   confondre les dispatchs : le serveur choisit un appareil qui
   annonce la capacité demandée.

# Étape 2 — Audit EffectCraft : contrôle agent/MCP et échange avec FilmCraft

Audit lecture seule via `gh api` le 2026-12-21, méthode critic-loop
(passe adversariale : exactitude, sécurité, cas limites, échec chez
l'utilisateur). Aucun code exécuté, aucun push.

## État vérifié

- `storytold/effectcraft` : Rust, **Apache-2.0**, ~10 011 étoiles,
  dernier push 2026-12-20, release **v0.27.0** avec installeurs
  Windows/macOS/Linux/FreeBSD et CLI incluse dans les paquets.
- Alpha jeune et très actif : les docs de parité sont datées et honnêtes
  sur les manques (fidélité After Effects non mesurée contre AE, G1).

## Contrôle agent : trois portes, un seul moteur de commandes

Tout passe par des **commandes moteur à id stable + params JSON**
(`comp.new`, `file.import`, `renderQueue.render`…) : menus, raccourcis,
CLI, canal de contrôle et MCP exécutent exactement les mêmes commandes.
C'est le point fort pour YourCut : aucune fonction réservée à la souris.

| Porte | Usage | Fenêtre requise |
|---|---|---|
| MCP `effectcraft-cli mcp` | clients MCP (Claude Code…) | non (headless) ou fenêtre ouverte si le switch agents du Launcher l'autorise |
| CLI `effectcraft-cli exec/get/set` | scripts, CI, JSON | non |
| Canal de contrôle `effectcraft --control 9877` | piloter et voir l'UI en direct | oui |

### MCP

- Outils cœur alignés sur les conventions FilmCraft : `command_list`,
  `command_run`, `command_batch`, `doc_inspect`, `render_preview`
  (PNG, planche-contact multi-temps, option `transparent`).
- Ressources `effectcraft://document` et `effectcraft://commands`.
- Annotations read-only/destructive/idempotent, erreurs JSON-RPC propres
  (`-32602` clé inconnue nommée, `-32700` JSON malformé sans tuer la session).
- Rendu long : progression MCP (`notifications/progress`, ≤10/s),
  annulation propre avec nettoyage des fichiers ouverts, snapshot du projet
  au départ (les éditions pendant le rendu n'affectent pas le job).
- Headless CPU par défaut, `--gpu` optionnel avec échec explicite si aucun
  adaptateur ; le backend actif est rapporté dans `get_project`.

### Sécurité (passe adversariale)

Points solides, au-dessus de la moyenne des MCP vidéo :

- Canal de contrôle **loopback uniquement + token 256 bits par lancement**,
  fichier `0600`/dossier `0700`, handshake HMAC (le token ne traverse pas
  le fil), fermeture si non authentifié sous 10 s, 16 connexions max,
  lignes bornées (1–4 Mio), rejet des requêtes HTTP déguisées.
- **Confinement fichiers des agents** : dossiers lecture/écriture
  (`--automation-read-root` / `--automation-write-root`, agent folders),
  chemins absolus vérifiés, symlinks résolus, scripts et outils UI refusés
  en mode confiné, footage hors racines montré comme manquant.
- Protection rendu : la file de rendu refuse d'écraser footage, proxies ou
  le fichier projet, sans paramètre de contournement.

Failles / limites à documenter pour YourCut :

1. Le mode `--bridge` sans racines laisse l'accès fichiers **non confiné**
   (déprécié, suppression annoncée) : YourCut ne doit jamais l'utiliser.
2. Le confinement fenêtre ouverte ne couvre pas les chemins footage que
   l'app découvre elle-même : pour ouvrir/importer un projet non fiable,
   passer en headless confiné (doc explicite).
3. Une commande dont la réponse se perd a un **résultat inconnu** (peut
   déjà être appliquée) : inspecter avant de réessayer, jamais de renvoi
   automatique. YourCut doit journaliser cet état « inconnu ».
4. Le token vit dans le dossier de réglages : tout processus du même
   utilisateur peut le lire. Acceptable en local, à ne pas exposer via le
   MCP Quantum sans la couche d'approbation YourCut.
5. `agents.settings` est refusé aux agents (bien), mais le switch
   Launcher `AI-MCP` est un flag global suite : vérifier qu'il ne
   réactive pas EffectCraft quand YourCut veut le garder fermé.

## Échange avec FilmCraft : pas de Dynamic Link, du fichier propre

Aucun équivalent Dynamic Link Premiere↔After Effects n'est documenté :
l'échange est **par fichiers rendus**, ce qui convient à l'orchestrateur
YourCut (journal + QA entre les deux). Les codecs vidéo d'EffectCraft
viennent des crates Rust de FilmCraft, donc les deux lisent/écrivent les
mêmes formats sans FFmpeg.

### EffectCraft → FilmCraft (effet/motion vers montage)

Sorties file de rendu (14 formats) utiles avec alpha :

- **ProRes 4444 MOV** : le candidat principal (un fichier, alpha, lu par
  FilmCraft). Vigilance : bug connu « 4444 colour tag wrong » (#340) et
  vérification alpha seulement syntaxique, Resolve non vérifié (#293).
  Tester l'interprétation alpha (straight vs premultiplied) dans
  FilmCraft avant de verrouiller.
- **Séquences PNG / TIFF / OpenEXR / Targa** : alpha fiable, EXR half/float
  pour le HDR et le compositing pro ; lourdes mais parfaites en QA
  (image par image vérifiable). FilmCraft importe les séquences numérotées.
- **MOV non compressé RGB + Alpha** (`raw`) : simple et sans perte, gros.
- **WebM VP9 alpha** : léger, mais qualité/codec à valider côté FilmCraft.
- À éviter pour l'alpha : H.264/HEVC/AV1 MP4 (pas d'alpha), GIF (1 bit).

### FilmCraft → EffectCraft (plan vers effet)

- Export du plan en ProRes ou séquence PNG/EXR depuis FilmCraft, import
  `file.import` dans EffectCraft (séquences collapsées, fps réglable).
- Interchange timeline : FCP7 XML, FCPXML, OTIO, EDL, AAF, OMF côté
  EffectCraft (au-delà d'AE) ; `.prproj` non lu (hors périmètre clean-room).
- Lottie JSON/dotLottie en lecture/écriture pour le motion vectoriel,
  avec liste d'avertissements de ce que Lottie ne sait pas exprimer.

### Rendu

- File de rendu avec snapshot, progression, annulation nettoyante,
  protection anti-écrasement des sources, logs partagés.
- Manques assumés : pas d'encodeurs matériels, pas de DNxHR/MXF en sortie,
  pas de 16-bpc non compressé, pas de DPX, écrasement sûr d'un fichier
  existant non géré (#325) → YourCut doit rendre vers des noms versionnés
  uniques, jamais réécrire en place.
- CPU par défaut : prévoir des temps de rendu longs sur tablette/petit PC,
  proxies et rendu serveur opt-in dans le plan YourCut.

## Recommandations pour YourCut

1. Brancher EffectCraft comme **moteur séparé piloté en MCP headless
   confiné** (racines lecture/écriture du projet YourCut), jamais en
   `--bridge` non confiné ; la fenêtre live seulement pour la démo/QA.
2. Pipeline d'échange par défaut : **ProRes 4444 MOV** pour l'usage
   courant, **séquence PNG/EXR** pour la QA et le HDR, noms versionnés
   (`plan_v003.mov`), jamais d'écrasement.
3. Test alpha obligatoire avant verrouillage : mire semi-transparente
   rendue par EffectCraft, importée dans FilmCraft sur fond coloré,
   capture comparée (straight/premultiplied, tag couleur #340).
4. Mapper les outils MCP EffectCraft dans les outils `yourcut.*` du MCP
   Quantum avec approbation du plan ; journaliser les résultats
   « inconnus » après perte de connexion au lieu de réessayer.
5. Suivre les releases de près (alpha, breaking changes possibles du
   protocole) : épingler une version, tester à chaque montée.

## Ce qui ferait échouer ceci chez l'utilisateur

- Rendre un effet alpha qui arrive **noir ou bordé de noir** dans
  FilmCraft (premultiplied mal interprété) : d'où le test mire n°3.
- Un rendu CPU de plusieurs minutes sans progression visible sur
  tablette : brancher `notifications/progress` dans l'UI Quantum.
- Le switch agents du Launcher qui rouvre l'accès sans que Nlox l'ait
  demandé dans YourCut : YourCut garde sa propre porte d'approbation.

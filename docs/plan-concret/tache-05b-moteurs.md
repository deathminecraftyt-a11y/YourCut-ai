# Tâche 5b/13 — Moteurs : descendant setsid, symlink job dir, bornes restantes (checkpoint 2026-12-21)

Suite de `tache-05-moteurs.md`. Zone exclusive respectée :
`yourcut/engines/` + ce checkpoint. Aucun commit/push. Arbre déjà
très modifié à l'arrivée (autres agents) : préservé.

## Trous de la tâche 5 reproduits puis corrigés

1. **Descendant `setsid()` survivant (Linux)** — reproduit : petit-fils
   en nouvelle session, pipes fermés, marqueur écrit 1 s après le
   retour de `run_bounded`. → Le job tourne sous un superviseur
   minimal (`sys.executable -c`, stdlib seule) qui s'enregistre
   subreaper (`PR_SET_CHILD_SUBREAPER`) avant le fork : tout orphelin
   (setsid, double-fork) lui est reparenté, tout non-orphelin est
   chaîné sous l'enfant ; à la fin (sortie propre, timeout, cap,
   confinement, exception hôte) le superviseur scanne /proc
   (pid + starttime, immunisé contre la réutilisation de pid), tue
   tous les descendants en rondes répétées (reparentage/fork de
   dernière seconde rattrapés) et rapporte le vrai code retour
   (signal inclus, ex. -15) ou l'erreur de spawn (errno/fichier
   préservés, `OSError` inchangée pour les appelants) sur un fd de
   contrôle non héritable par le job. `PR_SET_PDEATHSIG` des deux
   côtés : si l'hôte meurt, le superviseur tue l'arbre ; si le
   superviseur meurt, l'enfant reçoit SIGKILL. Pas de scan périodique
   (le subreaper rend le scan final suffisant) : surcoût = un
   démarrage Python. Repli direct (groupe) si frozen/pas de /proc ;
   macOS/autre POSIX : garantie groupe seulement, setsid non couvert.
2. **Écriture symlink dans le job dir** — reproduit : worker créant
   `job/link -> ../outside.bin` puis écrivant 50 Mio au travers,
   rc=0, aucune erreur (`watch_dirs` ne suivait pas le symlink).
   → Nouveau `ProcConfinementError(ProcError)` : symlink, hardlink
   (nlink > 1), FIFO/device/socket dans un `watch_dirs`, racine
   symlinkée, ou `watch_files` remplacé par symlink/hardlink/spécial
   = échec + kill du job, vérifié **avant** spawn (refus sans lancer
   le worker), pendant (poll 50 ms) et après (symlink créé puis
   sortie propre refusé). Les dossiers comptent dans le cap
   d'entrées (flood d'inodes sans fichiers). Limite honnête : la
   détection est pollée, une écriture au travers d'un symlink frais
   est bornée en temps (~1 poll + kill), pas empêchée à l'octet —
   pas de mount namespace/Landlock ici (risque de casser
   Blender/ffmpeg qui écrivent hors job dir : config, temp).
3. **Windows : descendant survivant à une sortie propre** → Job
   Object ctypes : enfant créé `CREATE_SUSPENDED`, assigné au job
   `KILL_ON_JOB_CLOSE`, repris via `NtResumeProcess` (reprise
   inconditionnelle même si l'assignation échoue, sinon hang) ;
   fermeture du handle après le run = reap des survivants.
   `taskkill /T` reste le chemin timeout/cap. Tout échec de création
   du job retombe sur l'ancien comportement.
4. **Bornes restantes** : args ≤ 4 096 / ≤ 1 Mio, `env_extra` ≤ 128
   entrées, `input_text` str obligatoire, args str refusés ;
   PNG Blender : fichier ≤ 256 Mio en lecture bornée, symlink refusé,
   produit largeur×hauteur ≤ 64 Mpx (16384×16384 = 1 Gio RGBA passait
   les caps par côté), longueur de chunk sanity ; template Blender
   ≤ 1 Mio avant lecture ; `params.json` des templates bpy ≤ 64 Kio
   (hash épinglés mis à jour dans `templates.py`) ; MLT runner et
   `captions.json` en lecture bornée (ferme le TOCTOU stat/read,
   symlink captions refusé) ; `parse_message` OBS ≤ 16 Mio même en
   appel direct.

Fichiers touchés : `engines/_proc.py` (superviseur, confinement,
Job Object, bornes), `blender/{engine,templates}.py`,
`blender/bpy_templates/{lower_third,title_3d}_alpha_v1.py`,
`mlt/runner.py`, `captions/engine.py`, `obs/protocol.py`,
`engines/tests/test_task05b_bounds.py` (nouveau, 16 tests).

## Preuves (exécutions réelles locales, 2026-12-21)

- Nouveau `test_task05b_bounds.py` : **16/16 OK** — setsid sortie
  propre tué, double-fork+setsid tué, setsid tué sur timeout, fd de
  contrôle non hérité, symlink write-through tué pendant le run
  (fichier extérieur borné), symlink + sortie propre refusé,
  symlink préexistant refusé avant spawn (marqueur absent),
  hardlink/FIFO refusés, watch_file remplacé par symlink refusé,
  flood de dossiers capé, Job Object mocké (flags/class/assign/
  resume/close vérifiés), args/env/input bornés, PNG 16384×16384
  refusé, message OBS géant refusé.
- Régressions relancées après correctifs, toutes OK :
  proc_bounds + task05_bounds 29, hls/mlt_security/mlt_interchange/
  obs_client/obs_protocol 67 (1 skip melt), voix complète 59
  (1 skip kokoro), ffmpeg/scenes/silences/captions réels 31,
  **Blender réel 10** (templates re-hashés + watch confinement OK),
  timeline scenes/silences 7.
- Code retour/signal/spawn vérifiés à la main via superviseur :
  exit 3 → 3, SIGTERM → -15, binaire absent → `OSError` errno 2
  avec nom de fichier, stdin roundtrip OK.

## Non vérifié / limites honnêtes

- **melt absent** (`which melt melt-7` vide) : rendu MLT réel toujours
  non prouvé ; bornes MLT prouvées par tests sécurité/interchange
  (1 skip) + lecture bornée ci-dessus.
- **Windows non testé** : Job Object seulement mocké (ctypes jamais
  exécuté sur Windows ici) ; `NtResumeProcess` non documenté par
  Microsoft, à valider sur un vrai Windows avant de prétendre le
  reap prouvé. Repli taskkill inchangé si le job échoue.
- macOS/autre POSIX sans subreaper : descendant setsid toujours non
  couvert (groupe seulement). Linux frozen (sys.executable = app) :
  repli groupe, setsid non couvert.
- Écriture au travers d'un symlink frais : bornée en temps, pas
  empêchée (voir §2) ; le fichier extérieur déjà écrit n'est pas
  nettoyé (impossible de distinguer un fichier préexistant écrasé).
- Superviseur SIGKILLé (repli après 10 s sans réponse) : l'enfant
  meurt (PDEATHSIG) mais un petit-fils setsid peut échapper.
- Surcoût superviseur : un démarrage Python par `run_bounded`
  (~0,2 s machine chargée) ; acceptable devant ffmpeg/Blender,
  visible sur les ffprobe en rafale.
- Qualité visuelle/audio non jugée (QA numériques seulement).

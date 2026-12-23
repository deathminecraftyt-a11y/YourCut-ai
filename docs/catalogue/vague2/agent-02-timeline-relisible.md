# Agent 02/15 vague 2 — Timeline relisible (`timeline_get`) + description MCP transitions

Date : 2026-12-23. Base : `main 3564f4c`. Aucun commit/push. Zones interdites
respectées : `soundcraft_tools.py`, registre (`registry.py`/`registry_tools.py`),
manifeste, journal non touchés (changements partagés nécessaires signalés §5).

## 1. Verdict

- **`timeline_get` renvoie désormais `transitions`, `effects` et `texts`**
  (sections du bundle), en plus des clips : l'IA peut relire le montage
  qu'elle a posé sans rendre. Prouvé bout en bout : poser transition + effet
  en plan approuvé → `timeline_get` les relit avec valeurs exactes (test MCP
  + preuve CLI one-shot, §4).
- **Description MCP de `transition_set` corrigée** : elle disait « le rendu
  local n'applique pas encore les transitions » alors que le xfade FFmpeg est
  branché depuis `601e5ba`. Elle dit maintenant le réel, refus
  `dip_to_color`/non-adjacents inclus, et renvoie vers `timeline_get`.

## 2. Attribution honnête (chantier concurrent dans le même arbre)

L'implémentation `read_tools.py` + ses tests unitaires sont apparus **non
commités dans l'arbre partagé pendant cette mission** (commentaire « lot A
FilmCraft P0 », mtime 2026-12-23 01:38 UTC, au moment où j'allais écrire la
même chose). Je ne l'ai pas écrasée : je l'ai relue, vérifiée par les tests
et la preuve CLI ci-dessous, et j'ai ajouté ce qui manquait dans ma zone
(description serveur, test bout en bout poser→relire, garde anti-régression
description). Le coordinateur doit savoir que `yourcut/core/read_tools.py`
et `yourcut/core/tests/test_read_tools.py` portent le travail de cet autre
agent, pas le mien.

## 3. Changements

### 3.1 Lecture timeline — `yourcut/core/read_tools.py` (agent concurrent, vérifié ici)

- `ReadTools.timeline_get` renvoie en plus, toujours présents (listes vides
  explicites si rien n'est posé, l'IA distingue « rien posé » de « aveugle ») :
  - `transitions` : filtrées sur les clips de **cette** timeline
    (`from_clip`/`to_clip`), triées par début du clip source ; champs bundle
    tels quels (`id`, `from_clip`, `to_clip`, `kind`, `direction?`,
    `duration_ticks`).
  - `effects` : filtrés par `entry.clip` dans la timeline **ou** id référencé
    par `clip.effects[]` ; champs tels quels (`id`, `clip`, `effect`,
    `effect_kind`, `intensity`, `params` dont keyframes, `engine`).
  - `texts` : section projet (le modèle bundle n'a pas de `timeline_id` sur
    les textes), triée piste/début.
  - `transitions_total/_truncated`, `effects_total/_truncated`,
    `texts_total/_truncated` : même pagination `limit` (défaut 100, max 200)
    que les clips ; `total/limit/truncated` historiques restent ceux des
    clips (rétro-compatible, additif seulement).
  - Sanitisation chemins/secrets récursive appliquée aux trois sections
    (testé : un `path` dans un effet ne fuit pas).
- Spec MCP `yourcut.timeline_get` alignée : description mentionne
  transitions/effets/textes, `outputSchema` déclare les 9 clés.

Limite assumée de cette implémentation : pas d'alias `duration_ms` /
`from_clip_id` — la durée se relit en `duration_ticks` (unité documentée de
`timeline_get`, comme les clips ; 500 ms posés = 127 008 000 000 ticks relus,
division exacte par 254 016 000). Si le coordinateur veut l'alias ms, c'est
un ajout additif de quelques lignes dans `timeline_get`, non fait ici pour ne
pas entrer en collision avec l'agent concurrent encore actif sur le fichier.

### 3.2 Description transitions — `yourcut/mcp/server.py` (cette mission)

- `yourcut.transition_set` : nouvelle description (visible via
  `tools list`/`tools show` CLI et MCP) :

  > Pose/modifie (upsert par transition_id) une transition entre deux clips
  > adjacents de la même piste (transition.set ; direction requise ssi
  > wipe/slide, cut => duration_ms 0, durée ≤ plus petit clip). Relisible
  > ensuite via timeline_get (section transitions). Rendu local : appliquée
  > en xfade FFmpeg (fenêtre centrée sur le cut, durée de timeline
  > préservée, handles = frames clonées, fondu audio symétrique) pour
  > crossfade, fade_to_black, fade_to_white, wipe/slide et zoom ;
  > dip_to_color (aucune couleur modélisée), clips non adjacents ou durée
  > invalide = coupe franche + warning et transitions.refused dans le
  > résultat du rendu, jamais une perte silencieuse. (+ note plan approuvé)

  Vérité vérifiée dans `yourcut/mcp/jobs_render.py` (`_XFADE_BY_KIND` :
  crossfade→fade, fade_to_black→fadeblack, fade_to_white→fadewhite,
  zoom→zoomin ; wipe/slide+direction ; refus explicites `_plan_transitions`).
- Docstring du module `server.py` : même mensonge corrigé (« le rendu local
  ne les applique pas encore visuellement » → applique xfade/titres/keyframes
  depuis `601e5ba`, refus déclarés).

### 3.3 Tests — `yourcut/mcp/tests/test_transition_keyframe_text.py` (cette mission)

- `test_poser_transition_et_effet_puis_timeline_get_relit` : pose
  `transition_set` wipe 600 ms direction right + `effect_add` shake 0,7 sur
  clip_2, chacun en plan approuvé (preview → approbation CLI réelle →
  apply), puis `timeline_get` (scope read) relit : transition exacte
  (`from_clip/to_clip/kind/direction/duration_ticks = 600 × 254 016 000`),
  effet exact (`clip/effect_kind/intensity`), totaux (1, 2), `texts == []`,
  révision 5.
- `test_description_transition_set_dit_le_rendu_xfade` : garde
  anti-régression — description sans « n'applique pas encore », avec
  `xfade`, `dip_to_color`, `transitions.refused`, `timeline_get`.
- Docstring du fichier de test corrigée (même texte périmé).

## 4. Preuves exécutées (2026-12-23, machine Muse, arbre partagé sale)

- `python3 -m unittest yourcut.core.tests.test_read_tools` : **16/16 OK**
  (dont `test_timeline_get_returns_transitions_effects_texts` de l'agent
  concurrent : filtrage par timeline prouvé sur 2 timelines, sections vides
  explicites, non-fuite de chemin, spec alignée).
- `python3 -m unittest yourcut.mcp.tests.test_transition_keyframe_text` :
  **7/7 OK** (dont les 2 nouveaux tests ci-dessus).
- Non-régression : `yourcut.mcp.tests.test_server` **28/28 OK** ;
  `yourcut.mcp.tests.test_transition_render` **11/11 OK** (rendus xfade
  réels, la description dit donc vrai).
- **Preuve CLI one-shot** (processus séparés, script `/tmp/preuve_agent02_timeline.py`,
  bundle synthétique révision 3, 2 clips V1 adjacents) :
  `plan preview` (transition.set crossfade 500 ms + effect.add zoom 0,6) →
  `approve show/approve` (hash exact) → `timeline apply_operations`
  (`result_revision = 4`) → `timeline get` relit :

  ```json
  transitions = [{"duration_ticks": 127008000000, "from_clip": "clip_1",
                  "id": "tr_cli", "kind": "crossfade", "to_clip": "clip_2"}]
  effects = [{"clip": "clip_2", "effect": "zoom", "effect_kind": "zoom",
              "engine": "yourcut", "id": "fx_cli", "intensity": 0.6,
              "params": {"intensity": 0.6}}]
  texts = [] | totaux: 1 1 0
  PREUVE CLI OK : transition + effet posés puis relus par timeline_get
  ```

- Description visible : `python3 -m yourcut.cli --scope quantum:yourcut:write
  --json tools show yourcut.transition_set` renvoie la nouvelle description
  xfade complète.
- Incident transitoire noté : pendant la mission, l'import de
  `yourcut.mcp.server` a échoué quelques minutes (`KeyError: 'blur_radius'`,
  chantier effets concurrent dans `core/operations.py` sans schéma serveur
  encore aligné), puis s'est rétabli seul. Aucun rapport avec cette zone.

## 5. Changements partagés nécessaires (non faits : zones interdites)

1. **Manifeste MCP Quantum** : `docs/mcp-quantum/manifeste.json:1755`
   contient encore l'ancienne description `transition_set` (« n'applique pas
   encore »). Régénérer via `docs/mcp-quantum/generer_manifeste.py` après
   merge, et vérifier que la sortie `timeline_get` du manifeste déclare
   transitions/effects/texts. Tant que ce n'est pas régénéré/déployé, le MCP
   Quantum en ligne continue de dire le contraire du réel.
2. **Registre** : `yourcut/mcp/registry_tools.py:58-63` (docstring module)
   dit encore « le rendu local n'incruste pas encore les titres » pour
   `text_update`, alors que sa propre spec (ligne ~779) dit « titre
   incrusté (title_render) ». Remplacement proposé, à faire par le
   propriétaire du registre : « Rendu local : titre incrusté (title_render,
   style fermé du template), relisible via timeline_get (section texts). »
3. **Doc manifeste** : `docs/mcp-quantum/README.md:114` : « Le rendu local
   n'applique pas encore visuellement transitions/… » — même correction.
4. `build/lib/yourcut/…` contient une copie périmée du code (dont l'ancienne
   description) : ne pas la considérer comme source ; à régénérer/nettoyer
   par le coordinateur si elle sert à un packaging.
5. Guide MCP Quantum (v1.24.0) : mentionner que `timeline_get` renvoie
   transitions/effets/textes (boucle relire-avant-rendu) lors du prochain
   bump de guide, avec le manifeste régénéré.

## 6. Non vérifié explicitement

- MCP Quantum **en ligne** (guide v1.24.0, 83 dispatch) : aucun appel distant
  fait ; la relecture et la description ne seront vraies en ligne qu'après
  merge + régénération manifeste + redéploiement du relais.
- Appareil réel de Nlox, bundle réel (preuves sur bundles synthétiques).
- Pagination au-delà de 100 transitions/effets (code relu, non exercé à
  cette échelle ; totaux/troncature présents).
- Textes multi-timelines : renvoyés au niveau projet (limite du modèle,
  §3.1), pas filtrés par timeline.
- Suite de tests complète du repo : non lancée (arbre partagé avec ~15
  agents actifs, fichiers modifiés en continu) ; seuls les fichiers ciblés
  ci-dessus ont été exécutés, tous verts au moment du lancement.

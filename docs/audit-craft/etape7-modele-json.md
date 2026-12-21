# Étape 7 — Modèle de projet JSON YourCut versionné

Agent 1/3, skill `evidence-based-completion`. Préparation seulement, aucun push.
Base : décision Nlox du 2026-12-21, les Craft en premier, les autres moteurs
en rajout, style Quantum. Objectif : un format maître YourCut **au-dessus**
des formats Craft, sans casser leurs documents natifs.

## 1. Ce que les Craft font déjà (preuves dans le code cloné)

| Format | Preuve | Propriétés utiles |
|---|---|---|
| FilmCraft `.fcproj` | `filmcraft/docs/project-files.md`, `crates/project/src/lib.rs`, `crates/format` | JSON UTF-8, enveloppe `{format: "filmcraft.project", schema_version, generator, project, view}` ; schéma courant **v22** dans le code cloné (la release 0.21.1 écrivait v19) ; médias référencés par chemin, jamais embarqués ; sauvegarde atomique ; migrations en chaîne `MIGRATIONS` pas à pas, fixtures par version, fichier plus récent **refusé** plutôt que lu partiellement, backup `(schema vN backup).fcproj` à la première sauvegarde |
| EffectCraft `.ecproj` | `effectcraft/README.md` (« versioned JSON »), `crates/project/src/lib.rs` (`Project { schema, settings, items, next_id, render_queue… }`, `SCHEMA_VERSION` réexporté depuis `craft_ecproj_format`) | JSON versionné lisible, ids numériques monotones `next_id`, file de rendu dans le projet |
| SoundCraft | clone local incomplet au moment de l'audit (dossier quasi vide) | **Non vérifié** : extension et schéma à confirmer dans le code avant de figer le modèle ; l'hypothèse `.scproj` JSON versionné suit le motif des deux autres, à prouver |
| Temps | `filmcraft/crates/time` : `TICKS_PER_SECOND = 254 016 000 000` | Temps entier en ticks, divisible par tous les fps et sample rates courants : à reprendre tel quel dans YourCut, jamais de secondes flottantes |
| Captions | `filmcraft/crates/project/src/caption.rs` : `CaptionTrack { id, name, format, language (BCP-47), style, enabled, locked, sync_lock, captions triées non chevauchantes }` | Pistes de sous-titres natives dans le `.fcproj` |
| Modèle | `filmcraft/crates/project/src/lib.rs` : `Project { name, settings, root (bins), items, next_id, luts, transcripts, search_bins, source_graphics, narrations, notes, saved_media_paths }`, serde partout, `#[serde(default, skip_serializing_if)]` systématique | Champs optionnels rétrocompatibles, ids `u64` transparents par type |

Conclusion : les documents Craft sont déjà du JSON versionné propre. YourCut
ne doit **pas** les réécrire dans un format concurrent : il les enveloppe.

## 2. Décision de modèle : bundle YourCut + overlay JSON

Un projet YourCut est un **dossier** `mon-projet.yourcut/` (exportable en
archive unique pour le partage) :

```text
mon-projet.yourcut/
  yourcut.json            ← document maître versionné (ce modèle)
  documents/
    main.fcproj           ← FilmCraft, intact, schéma natif
    titre.ecproj          ← EffectCraft, intact
    mix.scproj            ← SoundCraft (à confirmer)
  media/                  ← médias ou liens, jamais forcés dans le JSON
  history/                ← journal d'opérations YourCut (append-only)
  previews/               ← planches-contact, waveforms, QA
```

Règles :

1. `yourcut.json` est la **source de vérité YourCut** : identité du projet,
   registre d'assets, correspondance des timelines/effets/captions entre
   documents, générations IA, droits, historique. Les documents Craft
   restent la source de vérité de leur moteur (timeline FilmCraft, comps
   EffectCraft, mix SoundCraft).
2. Chaque document Craft est référencé par `path` relatif + `sha256` +
   `schema_version` natif + version du moteur : toute modification hors
   YourCut est détectée, jamais écrasée en silence.
3. Temps en **ticks entiers** `254016000000/s`, identique aux Craft.
4. Ids YourCut **stables et opaques** (`asset_…`, `tl_…`, `fx_…`, `gen_…`),
   jamais les ids numériques Craft seuls : chaque objet YourCut porte ses
   `craft_refs` (document + id natif) pour retrouver l'objet dans le moteur.
5. Médias référencés par **hash SHA-256 + chemins candidats**, jamais par
   chemin libre fourni par l'IA ; l'IA manipule des `asset_id`.
6. Champs inconnus préservés (`extensions`, et tout champ non reconnu est
   relu et réécrit tel quel), comme le `view` de FilmCraft.

## 3. Schéma `yourcut.json` v1

```json
{
  "format": "yourcut.project",
  "schema_version": 1,
  "generator": "YourCut AI by Quantum 0.1.0",
  "project_id": "yc_01JEXAMPLE",
  "revision": 42,
  "parent_revision_hash": "sha256:…",
  "settings": {
    "width": 1080, "height": 1920,
    "fps": {"num": 30, "den": 1},
    "color": {"working": "ACEScg", "output": "Rec.709"}
  },
  "documents": [
    {"id": "doc_film", "engine": "filmcraft", "path": "documents/main.fcproj",
     "schema_version": 22, "sha256": "…", "role": "timeline-principale"},
    {"id": "doc_fx", "engine": "effectcraft", "path": "documents/titre.ecproj",
     "sha256": "…", "role": "motion"},
    {"id": "doc_audio", "engine": "soundcraft", "path": "documents/mix.scproj",
     "sha256": "…", "role": "mixage"}
  ],
  "assets": [
    {"id": "asset_01", "kind": "video", "sha256": "…",
     "paths": ["media/rush.mp4"],
     "probe": {"duration_ticks": 2540160000000, "width": 1920, "height": 1080},
     "rights": {"source": "utilisateur", "license": "propriétaire", "consent": true},
     "craft_refs": [{"document": "doc_film", "item_id": 12}]}
  ],
  "timelines": [
    {"id": "tl_main", "document": "doc_film", "sequence_id": 21,
     "name": "Short principal",
     "clips": [{"id": "clip_01", "asset": "asset_01", "track": "V1",
                "start_ticks": 0, "source_in_ticks": 0,
                "duration_ticks": 762048000000, "effects": ["fx_01"]}]}
  ],
  "effects": [
    {"id": "fx_01", "engine": "filmcraft", "document": "doc_film",
     "clip": "clip_01", "effect": "Gaussian Blur",
     "params": {"blurriness": {"value": 12.0, "keyframes": []}}}
  ],
  "captions": [
    {"id": "cap_fr", "language": "fr", "document": "doc_film", "track_id": 7,
     "cues": [{"id": "cue_01", "start_ticks": 0, "end_ticks": 254016000000,
               "text": "Bonjour",
               "words": [{"text": "Bonjour", "start_ticks": 0,
                          "end_ticks": 254016000000, "confidence": 0.98}]}]}
  ],
  "ai_generations": [
    {"id": "gen_01", "kind": "voice", "provider": "kokoro",
     "model": "Kokoro-82M", "prompt_hash": "sha256:…", "seed": 42,
     "output_asset": "asset_01", "approved_by": "utilisateur",
     "created_at": "2026-12-21T01:00:00Z"}
  ],
  "history": {"head": "op_42", "operations": []},
  "extensions": {}
}
```

Exemple validé par `python3 -m json.tool` le 2026-12-21 (JSON valide).

### Sections

- **assets** : registre unique tous moteurs. `kind`
  (video/audio/image/texte/lut/police), hash, chemins candidats (relatif
  d'abord, absolu en secours comme `saved_media_paths` de FilmCraft),
  probe (durée ticks, dimensions, fps rationnel, canaux), proxy éventuel,
  **droits** (source, licence, consentement voix/visage, attribution),
  `craft_refs` vers chaque document qui l'utilise.
- **timelines** : vue YourCut des séquences FilmCraft (et comps
  EffectCraft exposées comme timelines) : clips avec asset, piste, ticks,
  vitesse, effets liés. C'est un **index synchronisé**, régénérable depuis
  les documents Craft ; en cas de divergence, le document Craft gagne et
  l'index est reconstruit avec un rapport.
- **effects** : instances adressables par l'IA (id stable, moteur, document,
  cible clip/piste, nom d'effet natif, paramètres typés + keyframes en
  ticks). Les paramètres inconnus d'un moteur futur sont conservés bruts.
- **captions** : pistes par langue BCP-47, cues et mots horodatés en ticks
  avec confiance (sortie faster-whisper/WhisperX), style référencé,
  lien vers la `CaptionTrack` FilmCraft quand elle est incrustée.
- **ai_generations** : provenance complète de tout contenu généré : type
  (voix, image, vidéo, musique, sous-titres, détourage), fournisseur/modèle
  et version, hash du prompt (le prompt clair seulement si l'utilisateur
  l'autorise), seed, paramètres, asset de sortie, approbation, date.
  Aucune clé API personnelle dans le projet, jamais.
- **history** : tête du journal d'opérations (étape journal/undo) ; chaque
  opération porte auteur (humain/IA), plan approuvé et son hash, révision
  de départ et d'arrivée, diff résumé. Le journal complet vit dans
  `history/` en append-only, `yourcut.json` n'en garde que la tête.
- **settings** : format de sortie par défaut, couleur (OCIO), langue,
  presets d'export, style Quantum choisi (fond modifiable, translucidité)
  en préférence d'interface, jamais dans le rendu vidéo.

## 4. Migrations et compatibilité

Même discipline que FilmCraft, prouvée dans leur code :

1. `schema_version` entier, chaîne de migrations **pas à pas**
   `vN → vN+1` sur le document JSON, jamais de migration livrée modifiée.
2. Chaque migration arrive avec une **fixture** de l'ancien format et un
   test de chargement (modèle `crates/format/tests/fixtures/`).
3. Champs ajoutés en optionnel avec défaut : pas de bump nécessaire.
   Bump obligatoire si un ancien build perdrait des données en silence ou
   ne saurait pas lire la nouvelle forme : il doit **refuser** le fichier
   avec un message clair, jamais le lire partiellement.
4. Première sauvegarde après migration : backup de l'original à côté
   (`yourcut (schema vN backup).json`), comme FilmCraft.
5. Les schémas natifs Craft évoluent de leur côté (FilmCraft v1→v22 déjà) :
   YourCut enregistre le `schema_version` de chaque document et laisse le
   moteur migrer son document ; l'overlay ne casse pas si les ids natifs
   survivent, sinon reconstruction de l'index + rapport de pertes.
6. Révision optimiste : `revision` + `parent_revision_hash` ; une écriture
   sur une révision périmée est refusée (conflit humain/IA), jamais
   d'écrasement silencieux. Sauvegarde atomique (fichier temporaire +
   rename), comme les Craft.
7. Validation à l'ouverture : schéma JSON publié dans le dépôt, invariants
   (ids uniques, références existantes, ticks ≥ 0, cues non chevauchantes),
   rapport d'erreurs lisible par l'IA et par l'humain.

## 5. Ce que ce modèle permet aux étapes suivantes

- MCP Quantum `yourcut.*` : l'IA lit/écrit l'overlay et appelle les
  commandes natives Craft (748 commandes FilmCraft prouvées en CLI) sans
  jamais toucher aux fichiers bruts.
- Rajouts moteurs séparés (Blender, Ardour, OBS, modèles IA) : un nouveau
  type de `documents[]` + des assets/effets référencés, sans changer le cœur.
- Interchange OTIO/EDL/FCP XML : export depuis `timelines[]`, import en
  nouveau document + index, rapport de pertes.

## 6. Non vérifié / à prouver

- Format et extension SoundCraft : clone local incomplet pendant l'audit,
  à confirmer dans le code (hypothèse `.scproj` JSON versionné non prouvée).
- Stabilité des ids natifs Craft après migration de schéma de leur côté :
  à tester avec un vrai `.fcproj` v19 ouvert par un build v22.
- Aucun code YourCut écrit à cette étape : modèle préparé et exemple JSON
  validé syntaxiquement seulement ; implémentation Rust + schéma JSON +
  fixtures = étape noyau.
- Taille réelle sur gros projet : FilmCraft annonce ~1,4 Mo pour 2 000
  clips en compact ; l'overlay YourCut doit rester du même ordre, à mesurer.

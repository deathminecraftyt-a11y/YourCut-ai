# Moteur Blender — templates allowlistés (titre 3D, alpha)

Blender (GPL) tourne en **processus séparé**, jamais lié, importé ni
copié dans YourCut. Aucun code Blender n'est repris : les templates
`bpy_templates/*.py` sont du code YourCut original qui appelle l'API
publique `bpy` du processus enfant.

## Contrat IA : des ids, jamais du code

`BlenderJob(template_id, title, output_name, subtitle="", palette_id=…,
resolution_id=…, frames=…, fps=…)` — aucun chemin, aucun script, aucun
`.blend`, aucune couleur libre. Palettes (`royal-blue`, `blanc`, `noir`,
`or`), résolutions (320×180 → 1920×1080, vertical, carré), fps
(24/25/30/60) et frames (1–240) sont des catalogues fermés
(`types.py`). Le titre est borné (60 car., aucun caractère de contrôle
ou bidi). Les paramètres voyagent en JSON borné, jamais en code.

## Templates versionnés et épinglés

| id | version | rendu |
|---|---|---|
| `title-3d-alpha` | 1 | Titre 3D extrudé animé (swing + settle), fond transparent |
| `lower-third-alpha` | 1 | Bandeau nom/fonction qui glisse, fond transparent |

Chaque template est épinglé par SHA-256 dans `templates.py` et audité
statiquement (AST) avant chaque lancement : imports limités à
`bpy/json/math/sys/pathlib`, `eval/exec/subprocess/socket/handlers/
open_mainfile` interdits, seuls deux opérateurs `bpy.ops` autorisés,
aucune référence `.blend`. Modifier un template sans bump de version +
nouveau hash fait échouer la vérification. Le template revalide ses
paramètres JSON (clés exactes, bornes) côté Blender.

## Lancement unique, auto-run désactivé

```
blender --background --factory-startup --disable-autoexec -noaudio \
        --python-exit-code 1 --python <template allowlisté> \
        -- <params.json> <output_dir>
```

Pas de shell, pas de `--python-expr/-text/-console`, pas de fichier
`.blend` ouvert. `--disable-autoexec` coupe pydrivers et scripts de
démarrage, `--factory-startup` ignore le `startup.blend` utilisateur,
et l'environnement enfant est minimal avec HOME/config/scripts isolés
dans le dossier de job (aucun add-on ni préférence utilisateur).
Sortie dans un dossier de job isolé ; échec ou QA ratée = dossier
supprimé, aucun partiel accepté.

## Rendu et QA

Cycles CPU (EEVEE/Workbench exigent un GPU/GL, absent en headless —
vérifié sur cette machine), échantillonnage adaptatif, film
transparent, séquence PNG RGBA 8 bits `frame_0001.png…`. QA stdlib
obligatoire : nombre de frames exact, dimensions du preset, décodage
PNG réel prouvant l'alpha (pixels transparents **et** opaques).

Détection du binaire : paramètre explicite, `YOURCUT_BLENDER_BIN`,
PATH, puis `~/workspace/tools/blender/blender-*/blender`. Versions
supportées : 3.6 → 4.5 (testé : 4.0.2).

## Tests

```
python3 -m unittest discover -s yourcut/engines/blender/tests
```

Validation (allowlist, bornes, audit AST, forme de lancement) toujours ;
rendus réels légers 320×180 si Blender est présent, sinon sautés.

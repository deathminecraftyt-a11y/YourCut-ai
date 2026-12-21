# Prototype normaliseur `spec.json` v1 — logique pure, extra préservé

> Statut : **prototype non appliqué**. Aucun `spec.json` réel modifié,
> aucun commit. Zone exclusive : `yourcut/catalogue/spec_normalizer/` +
> ce document.
> Référence : `docs/catalogue/plan-normalisation.md` §3.3 (schéma
> canonique), §2.3 (inventaire : 149 spec, 88 variantes, 75 clés),
> §2.4/§3.4 (agent_045), §3.2.5 (segment numérique).

## Ce que fait le prototype

`spec_normalizer/normalizer.py` — logique pure stdlib, **aucune I/O** :
`normalize_spec(dict) -> dict`, entrée jamais mutée (copie profonde),
sortie = enveloppe v1 unique, idempotente (normaliser une sortie la
rend identique, prouvé par test et par balayage réel ci-dessous).

```json
{"schema_version": 1, "agent": 45, "domain": "…|null",
 "skills": [], "feature_ids": [], "module": "…|null",
 "tools": [{"feature_id": 388, "name": "yourcut.…|null",
            "label_fr": null, "description": null, "parameters": null,
            "approval": null, "engine": null, "status": null,
            "constraints": null, "ai_tool_raw": "…|null", "extra": {}}],
 "notes": [], "rules": [], "constraints": [], "security": [],
 "unverified": [], "tests": null, "extra": {}}
```

Principe du plan : **rien n'est jeté**. Clé inconnue (racine ou outil)
→ `extra` **verbatim** ; nom d'origine → `ai_tool_raw` ; annotation
→ `extra.ai_tool_note`.

## Alias normalisés (valeur conservée, seul le nom change)

| Canonique | Alias acceptés | Notes |
|---|---|---|
| `skills` | `skill`+`skill2`, `skills_lus`, `skills_read` | source lus/read consignée `extra.skills_source` |
| `notes` | `note`, `note_fr`, `notes_fr` | str → liste à 1 |
| `rules` | `regles` | dict conservé dict, str → liste à 1 |
| `domain` | `domaine` | `domains` (liste) → `extra.domains`, `domain: null` (pas de choix arbitraire) |
| `feature_ids` | `ids` | complété par `features[]` et les `feature_id` des outils, dédupliqué ordre gardé |
| `security` | `security_notes`, `security_note` | str → liste ; dict conservé dict (cas réel agent_041) |
| `unverified` | `non_verifie`, `not_verified` | |
| `tools` | `outils` | **écart au plan** (voir ci-dessous) ; dict indexé par id → liste, `feature_id` = clé |
| outil `parameters` | `params` | type préservé (dict ou liste) |
| outil `approval` | `approbation`, `approval_required: bool` | bool → `"required"/"none"` + original dans `extra` |
| outil `engine` | `moteur`, `motor` | |
| outil `status` | `state` | |
| outil `constraints` | `contraintes` | |
| outil `feature_id` | `id`, `feature` **entier** | `feature` **chaîne** (71 cas réels) = libellé → `label_fr` |
| outil `label_fr` | `feature_name`, `feature` chaîne, libellé FR dans `name` quand le vrai outil est dans `tool`/`ai_tool` | `name` absent (agents 017/069) → `name = tool` |
| `features[]` | int → `feature_ids` ; dict `ai_tool`/`tool`/`tools[]` → items `tools` ; dict sans outil → item `name: null` | name/domain/status de la feature préservés (`label_fr`, `status`, `extra.feature_domain`), jamais perdus |

Nom annoté (cas réel agent_051, 8 noms) :
`yourcut.color_update sections.wheels (propose)` →
`name: yourcut.color_update`, `ai_tool_raw` verbatim,
`extra.ai_tool_note: "sections.wheels (propose)"`.
Segment numérique (`yourcut.animation.2d/3d`, agent_039) : décision
humaine en attente (plan §3.2.5) → `name: null`, raw préservé,
`extra.ai_tool_note: "a_trancher"`, aucun alias inventé.

## Conflits = échec explicite, jamais d'écrasement

`SpecConflictError` (sous-classe `ValueError`) si alias co-présents,
même à valeurs égales : `note`+`notes`, `rules`+`regles`,
`domain`+`domaine`, `ids`+`feature_ids`, `skills`+`skill`,
`skill2` orphelin, `tools`+`outils`, et côté outil `params`+
`parameters`, `status`+`state`, `engine`+`moteur`, `approval`+
`approval_required`, deux noms canoniques divergents (`name` vs
`tool`), `feature_id` divergent de la clé du dict / de l'id de la
feature, collision dans `extra`. Exceptions documentées : paire
`skill`+`skill2`, libellé FR + vrai outil, clé dict = `feature_id`.
`SpecError` si type inattendu, `agent` absent/non int,
`schema_version ≠ 1`, feature sans id.

## Agent 045 : reconstruction mémoire seulement

`reconstruct_agent_045(slice, rapport)` transcrit slice 45 + rapport
`agent-45.json` (plan §2.4) : skills `video-sound-design` +
`critic-loop`, ids 388–396, 9 outils canoniques, statuts et libellés
du rapport, `evidence`/`next_action`/`created_files` dans
`extra` de chaque outil, `parameters: {}` +
`extra.parameters_status: "non_specifie"` (aucun paramètre inventé),
`extra.reconstructed: true`, `module: text_overlays.py`.
Divergence ids slice/rapport = conflit. **Aucun fichier écrit** :
`agent_045/spec.json` reste absent (test de garde, à retirer le jour
de la migration §3.4 qui le créera pour de bon).

## Écarts raisonnés par rapport à l'exemple du plan §3.3

1. `outils` → `tools` : alias réel agent_036 absent du plan ; sans lui
   ses 8 outils finiraient dans `extra` et `tools` resterait vide.
2. `parameters: null` quand non spécifié (plan : `{}`) : distingue
   « non spécifié » de « spécifié vide » ; `{}` réservé à l'entrée
   explicite et à la reconstruction 045 marquée `parameters_status`.
3. `unverified: []` ajouté à l'enveloppe : c'est la cible du mapping
   `non_verifie`/`not_verified` du plan, absente de son exemple.
4. `constraints` ajouté à l'item outil : cible du mapping
   `contraintes` du plan, absente de son exemple d'item.
5. `security` dict conservé tel quel (agent_041), par la règle du plan
   « normaliser le nom, pas forcer le type » déjà prévue pour
   `rules`/`constraints`.

## Preuves exécutées (2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.spec_normalizer.test_spec_normalizer
Ran 24 tests in 0.013s — OK
```
Couverture : alias racine/outil/FR, `skill`+`skill2`, `skills_lus`,
`domains`→extra, `outils` dict, `feature` str/int, `security` dict,
`approval_required`, libellé FR, nom annoté agent_051, segment
numérique, 4 variantes `features[]`, extra verbatim racine+outil,
non-mutation/copie profonde, idempotence, 8 conflits racine +
6 conflits outil + divergences `feature_id` + collision extra,
erreurs de schéma, reconstruction 045 complète + refus de divergence
+ absence du fichier réel.

Balayage **lecture seule** des 149 spec réels (script jetable, pas
dans la suite de tests) :

```
specs=149 ok=149 echecs=0 outils=1151 noms_canoniques=1149
sans_nom=2 (yourcut.animation.2d / .3d, a_trancher) non_idempotents=[]
extra: 48 clés distinctes préservées (branched ×6, qa ×4, zone ×3…)
reconstruction 045 depuis slice+rapport réels : ids 388-396, 9 outils
hashes des 149 spec inchangés avant/après : True
agent_045/spec.json existe : False
empreinte globale sha256sum des 149 spec, avant = après :
80f20dbeb4fd0f174f67422b6d747b37b054463844551be740d0a6d154f4be2c
```

Le balayage a trouvé et fait corriger 3 cas réels absents du plan :
`feature` chaîne = libellé (71 items, 8 fichiers en conflit apparent),
`security` dict (agent_041), et un bug d'idempotence (`name: null`
de la sortie v1 rejeté au 2e passage).

## Non vérifié / hors périmètre

- Aucune migration appliquée : les 149 spec gardent leurs 88
  variantes ; l'applicateur (manifeste, sauvegarde, `--apply`,
  rollback — plan §4) reste à construire et décider.
- `p1_connexion/spec.json` exclu, comme le plan l'exige (schéma
  étranger) : non balayé.
- Existence réelle des 1149 noms canoniques dans le MCP YourCut :
  non confrontée (« canonique » = forme du nom, pas existence).
- Décisions humaines toujours en attente : alias `animation_2d/3d`,
  promotion éventuelle des 48 clés `extra` récurrentes,
  `__init__.py` pour agent_045.
- Aucun commit fait par ce prototype.

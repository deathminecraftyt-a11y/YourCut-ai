# Prototype `spec_normalizer_v2` — normaliseur spec réconcilié

Date : 2026-12-21. Zone exclusive de cette mission :
`yourcut/catalogue/spec_normalizer_v2/` (`normalizer.py`,
`test_spec_normalizer_v2.py`, `__init__.py`) + ce document.
**Aucun spec réel modifié, aucun commit/push, aucun applicateur.**
Le prototype v1 (`spec_normalizer/`) est inchangé et reste la
référence historique ; la v2 est un nouveau paquet, pas un
remplacement appliqué.

Sources : `plan-spec-v1.md` (schéma), `qa-spec-normalizer.md`
(P1-1 pertes, P1-2 divergences, P2 types/bornes),
`plan-corrections-spec-normalizer.md` (arbitrages hybrides
recommandés §2, corrections §1/§3) et
`qa-plan-corrections-spec.md` (6 bloquants mesurés sur le réel).
Méthode : skill `root-cause-debugger` — reproduction par les sondes
QA déjà exécutées, correction au premier point de divergence
(comptabilité « clé présente ⇒ consommée, préservée ou rejetée »),
test de non-régression par faille.

**Statut des arbitrages** : la porte D0 du plan de corrections
(coordinateur) n'est pas tranchée par ce prototype. La v2 implémente
le paquet hybride recommandé, amendé par les 6 bloquants QA-plan,
pour le rendre mesurable ; chaque arbitrage ci-dessous reste
renversable ligne par ligne avant tout applicateur `--apply`.

## 1. Arbitrages implémentés (plan-spec-v1 ↔ prototype v1)

| # | Point | v2 | Preuve réelle |
|---|---|---|---|
| 1 | `name` | canonique (regex plan §2.2) ou `null` **marqué** `extra.ai_tool_note: "a_trancher"` + `ai_tool_raw` str | 1149 canoniques, 2 sans nom (agent_039) |
| 2 | `parameters` | `null` = non spécifié, `{}` = spécifié vide / reconstruction marquée, dict/liste préservés | 105 `null` conservés |
| 3 | `security` | toujours liste ; str → `[str]`, dict → `[dict]` | 149 listes (1 dict réel converti) |
| 4 | `description_fr` outil | → `label_fr` ; co-présence label = conflit, non-str = erreur, `null` = absent | 44 items, 0 conflit au balayage |
| 5 | Feature sans outil | item **verbatim** accumulé en `extra.features_sans_outil` (liste, fusion reprise partielle dédupliquée, non-liste préexistante = erreur), id dans `feature_ids`, aucun outil inventé | 0 cas réel, tests synthétiques |
| 6 | `ai_tool_raw` | str toujours présente sur tout item `tools` ; cohérence : égal à un candidat, ou extraction donnant `name`, ou égal à `label_fr`, ou marqueur `a_trancher` avec `name: null` ; sinon conflit. Item sans candidat ni raw (`tools[{}]`) = `SpecError` (asymétrie assumée vs feature sans outil) | idempotence annoté/numérique/libellé testée par forme |
| 7 | `constraints` d'item | clé d'item ; **str → `[str]`** (26 items réels), liste/dict préservés, `null` = non spécifié ; racine même règle (`contraintes` alias racine ajouté) | 183 listes en sortie (157 + 26), 968 `null` |
| 8 | Tri `tools` | **stable sur `feature_id` seul**, `null` en dernier, ordre source à égalité ; `feature_ids` collectés avant tri (explicites, ids nus/sans-outil, ids d'outils ordre source) ; union `tools`+`features` sanctionnée (agent_018) | 0 fichier / 0 position vs ordre v1 au balayage (le tri complet par `name` changerait 18 fichiers / 126 positions, mesuré QA-plan) |
| 9 | Doublons | déduplication des seuls items strictement identiques (égalité profonde stricte, `1 ≠ True ≠ 1.0`) | 0 doublon réel, 1151 outils inchangés |
| 10 | Collision `extra` | valeurs profondément égales acceptées, différentes = conflit (racine, outil, métadonnées, clés générées) | tests |
| 11–13 | agent_045 | `reconstructed: true` + `reconstructed_from: ["slices-150.json#45", "agents/agent-45.json", "text_overlays.py"]`, `tests: null`, `label_fr` = nom de la **slice** croisé au rapport (divergence = conflit), `parameters: {}` + `parameters_status: "non_specifie"` | reconstruction réelle §4 |
| 14 | `module` | **verbatim `str\|null`** (chemin et annotation préservés), rejet non-str/vide/NUL seulement. Le plan §2.1 « nom de fichier seul » est contredit par 19/35 modules réels avec `/` ; extraire perdrait l'information. Le normaliseur n'ouvre aucun chemin : un lecteur joignant ce champ à un chemin doit le valider | 35 modules réels acceptés |

Alias hors tableau QA inscrits : `outils`, `approbation`, `motor`,
`feature_name`, `skills_lus`/`skills_read` (+ `skills_source` généré),
`note_fr`/`notes_fr`, `security_notes`/`security_note`,
`non_verifie`/`not_verified`, `params`, `state`, `moteur`,
`contraintes`, `id`/`feature` (int = id, str = libellé).
Clés `extra` générées sanctionnées : `ai_tool_note`,
`skills_source`, `approval_required` (original), `label_from_*`,
`name_from_*`, `feature_*`, `parameters_status`,
`features_sans_outil`, `domains` (routée), `reconstructed*`.

## 2. P1-1 — pertes silencieuses fermées

Cause racine v1 : dispatch `if/elif` sur la forme de
`ai_tool`/`tool`/`tools` avec les trois clés exclues des
métadonnées. v2 : validation explicite avant dispatch, par feature —
plus d'une clé présente (`null` compris) = `SpecConflictError`
nommant id et clés ; une seule de forme non admise = `SpecError`
nommant id, clé et type (jamais la valeur). Formes admises :
`ai_tool`/`tool` dict **ou str**, `tools` liste non vide de dicts.
`feature` booléen/float/autre = `SpecError` (garde `_is_int` ;
`isinstance(…, int)` ne subsiste que dans `_is_int` et après le test
`bool` dans le contrôle JSON-like / l'égalité stricte).
Comptabilité des candidats nom : chacun finit égal à `name`,
`ai_tool_raw`, `label_fr`, ou préservé en `extra.name_from_*` /
`label_from_*` (deux candidats annotés à notes divergentes =
conflit explicite ; notes identiques à séparateurs différents =
raw déterministe par priorité `name` > `tool` > `ai_tool`, autre
candidat préservé).

## 3. Types, bornes, `null`, contrat d'entrée

- `agent` int 1–150 ; `schema_version` int strict `1` (`true`/`1.0`
  rejetés) ; `feature_id`/`feature_ids`/ids de feature int ≥ 1 ;
  clés `tools` dict regex stricte `^(0|[1-9][0-9]*)$` puis ≥ 1
  (`"01"`, `" +2 "`, `"+2"`, `"0"` rejetés).
- `notes`/`unverified` listes de str ; `skills` liste de str non
  vides dédupliquée ordre gardé ; `rules`/`constraints` liste|dict
  préservés (str → `[str]`) ; outil : `label_fr`, `description`,
  `approval`, `engine`, `status`, `ai_tool_raw` str|null,
  `parameters` dict|liste|null, `constraints` liste|dict|null.
  Énumérations `approval`/`status` non fixées (décision v1.1 plan §8).
- Nom annoté : séparateur = tout blanc (`split(None, 1)`),
  tabulation incluse.
- **Table `null`** (règle unique écrite) : groupes d'alias
  (`_pick`) — la présence compte, `null` compris, co-présence =
  conflit même si l'un est `null` (y compris `approval: null` +
  `approval_required`, exception v1 retirée) ; valeur unique `null`
  = défaut du champ. Exceptions d'extraction : candidats
  `name`/`tool`/`ai_tool` et alias de label (`label_fr`,
  `feature_name`, `description_fr`, `feature` str) — `null` = absent,
  nécessaire à l'idempotence de la sortie v1. Conteneurs racine
  `null` = absent → défaut (`skills`, `feature_ids`, `tools`,
  `features`, `notes`, `rules`, `constraints`, `security`,
  `unverified`, `extra`, `domain`, `module`, `tests`, `domains`) ;
  mais dans une feature, `ai_tool`/`tool`/`tools: null` = forme non
  admise = erreur (l'item feature n'est pas une enveloppe v1), et
  `skill: null` = erreur (str requis). Clés inconnues à valeur
  `null` : préservées verbatim dans `extra`.
- Contrat d'entrée **JSON-like uniquement** : dict à clés str,
  liste, str, int, float fini, bool, `null`. Cycles, tuples, clés
  non-str, floats non finis rejetés ; profondeur ≤ 100 contrôlée
  itérativement (réel max mesuré QA-plan : 11) → `SpecError`, jamais
  `RecursionError` brute. Messages : clé/type/longueur seulement,
  aucune valeur recopiée.
- Imports : `copy`, `math`, `re` — logique pure, aucune I/O.
  Performance : déduplication par clé canonique O(n), balayage
  complet < 1 s mesuré ; pas de budget MCP énoncé (hors périmètre).

## 4. Preuves exécutées (2026-12-21)

```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    yourcut.catalogue.spec_normalizer_v2.test_spec_normalizer_v2 -v
Ran 39 tests — OK
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    yourcut.catalogue.spec_normalizer.test_spec_normalizer
Ran 24 tests — OK   (v1 inchangé)
```

Balayage lecture seule des 149 spec réels (script jetable, rien
conservé dans le dépôt ; commande rejouable ci-dessous) :

```
specs=149 outils=1151 noms_canoniques=1149 sans_nom=2 non_idempotents=[]
parameters_null=105 constraints_liste=183
extra racine distinctes 48 · extra outil distinctes 31
security types Counter({'list': 149})
description_fr brut 44 · tri v2 vs ordre v1: fichiers 0 positions 0
045 ids [388..396] outils 9 skills [video-sound-design, critic-loop]
045 point fixe True tests None
agent_045/spec.json existe False
empreinte avant = après =
  80f20dbeb4fd0f174f67422b6d747b37b054463844551be740d0a6d154f4be2c
```

Empreinte globale = SHA-256 des lignes
`<sha256 du fichier>  <chemin relatif à la racine du dépôt>\n`
triées par chemin — identique à celle des QA v1, hashes des spec
inchangés avant/après le balayage, `agent_045/spec.json` toujours
absent. Reconstruction 045 depuis slice + rapport réels : 9 outils,
labels slice, provenance présente, point fixe du normaliseur.

Commande de balayage exacte (depuis la racine du dépôt) :

```bash
PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import json, hashlib, pathlib
from yourcut.catalogue.spec_normalizer_v2 import (
    normalize_spec, reconstruct_agent_045)
specs = sorted(pathlib.Path('.').glob('yourcut/catalogue/agent_*/spec.json'))
def empreinte():
    h = hashlib.sha256()
    for p in specs:
        h.update(f"{hashlib.sha256(p.read_bytes()).hexdigest()}"
                 f"  {p.as_posix()}\n".encode())
    return h.hexdigest()
avant = empreinte(); ok = outils = canon = 0; nonidem = []
for p in specs:
    out = normalize_spec(json.load(open(p))); ok += 1
    outils += len(out['tools'])
    canon += sum(1 for t in out['tools'] if t['name'])
    if normalize_spec(out) != out: nonidem.append(str(p))
s45 = [s for s in json.load(open('docs/catalogue/slices-150.json'))
       if s['agent'] == 45][0]
spec45 = reconstruct_agent_045(
    s45, json.load(open('docs/catalogue/agents/agent-45.json')))
print(ok, outils, canon, nonidem, spec45['feature_ids'],
      normalize_spec(spec45) == spec45)
print(avant, empreinte(), avant == empreinte(),
      pathlib.Path('yourcut/catalogue/agent_045/spec.json').exists())
PY
```

## 5. Non vérifié / décisions restantes

- Porte D0 et arbitrages ligne par ligne : au coordinateur ; ce
  prototype ne les tranche pas et n'autorise ni applicateur
  `--apply`, ni validateur permanent, ni migration d'un spec réel
  (manifeste/sauvegarde/rollback = plan-spec-v1 §6–7).
- Existence des 1149 noms canoniques dans le MCP YourCut ;
  alias humain `animation_2d/3d` (plan §8.1) ; promotion des clés
  `extra` récurrentes ; énumérations `approval`/`status` ;
  `__init__.py` agent_045.
- `p1_connexion/spec.json` et dossiers `p0_*`/`p1_*` exclus, comme
  au plan. Sérialisation fichier (ordre de clés, indent) : hors
  prototype, l'ordre d'insertion des dicts suit plan §2.1/§2.2
  (+ `constraints` d'item après `status`).

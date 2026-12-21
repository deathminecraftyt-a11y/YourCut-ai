# Prototype — Champ `tool` au journal d'audit (G1(a))

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/journal_audit_sim/` (`journal.py`, `__init__.py`,
`tests/test_journal.py`). **Logique pure, aucun câblage produit,
aucun commit/push.** Skill : `evidence-based-completion` (preuves
ci-dessous, non-vérifié explicite).

## Problème (plan-corrections-qa-a1.md §4 G1)

T1 tient en sécurité, mais la justification audit était fausse : le
nom d'outil n'est **pas** dans le journal. Vérifié au code actuel :
label générique `Montage MCP (<n> opération(s))`
(`write_path.py`, `plan_preview`), payload `timeline_apply` sans
champ `tool` (`write_path.py`, `apply`), et
`label=f"Montage MCP ({name})"` construit par `server.py` reçu par
`apply_plan` puis jamais journalisé. Option G1(a) recommandée :
ajouter le champ outil d'écriture au journal dans A1 + test de
journal. Ce prototype simule ce contrat avant branchement.

## Contrat simulé

Deux outils distincts, jamais confondus (cœur de G1/T1) :

| Champ | Valeur | Rôle |
|---|---|---|
| `approval_tool` | `yourcut.plan_preview`, figé | outil d'origine du plan approuvé ; c'est lui que les claims lient — un outil d'écriture dans les claims reste refusé côté vérificateur |
| `tool` | outil d'écriture appliqué | audit : qui a réellement modifié la timeline |

- **`tool` en allowlist fermée** : les 9 outils plan branchés
  (`server.py:_PLAN_TOOLS` recopiés, aucun import produit) —
  `timeline_apply_operations`, `clip_split/trim/move`,
  `effect_add/update`, `audio_mix_update`, `captions_update`,
  `color_update`. Lecture, action (`history_undo`…), job, renforcé
  ou plan non branché (`render_create`, `transition_set`…),
  nom d'opération (`clip.trim`), non-chaîne : refus
  `unknown_write_tool`. `yourcut.plan_preview` comme `tool` d'un
  apply : refus `tool_not_write` (un aperçu n'applique rien).
  Brancher un nouvel outil plan exigera d'étendre l'allowlist au
  branchement — fail-closed, pas d'audit muet.
- **Aucun secret journalisé** : scan récursif des clés à l'écriture
  et à la relecture (`token`, `secret`, `password`, `api_key`,
  `approval_key`, `proof`, `credential`, `authorization`,
  `idempotency_key` brute…), refus `secret_in_journal`. Les
  empreintes `*_hash` restent admises. Aucun paramètre `summary` :
  le résumé IA (non fiable, hors hash) ne peut devenir ni label ni
  champ d'audit. Les refus ne rééchoent jamais la valeur fournie
  (un `tool`/label forgé peut porter un secret).
- **Label dérivé serveur uniquement** :
  `Montage MCP (<tool>, <n> opération(s))`, avec `audit_v=1` et
  `operation_count`. Champs réservés (`kind`, `tool`, `label`,
  `operations`…) refusés dans `fields`, y compris en variante de
  casse.
- **`plan_preview`** : `build_plan_preview_record` produit
  `kind="plan_preview"`, `tool="yourcut.plan_preview"`, sans résumé
  ni secret — jamais un `timeline_apply` ; relu comme apply, refusé.
- **Rétrocompatibilité** : entrée legacy (sans `tool` ni `audit_v`,
  label générique exact, compte cohérent avec `operations`) relue
  avec `tool=None`, `legacy=True` — aucun outil inventé pour
  l'historique. Entrée partiellement migrée (`tool` sans `audit_v`
  ou l'inverse), `audit_v` inconnu ou `1.0`, `approval_tool`
  journalisé ≠ `plan_preview` : refus fail-closed.
- **Refus label forgé** : à l'écriture, tout `supplied_label` ≠ label
  dérivé (autre outil, autre compte, format `server.py` actuel,
  format legacy, résumé trompeur) → `forged_label` ; un label déjà
  conforme est accepté puis re-dérivé. À la relecture, label stocké
  incohérent avec `tool`/opérations (ou `tool` altéré seul, ou
  label legacy non générique/compte faux) → `forged_label`. C'est
  la garde qui manque à `_restore_commit`, qui rejoue aujourd'hui
  `prepared.get("label")` sans validation.

## Branchement produit proposé (hors périmètre, pour A1)

1. `write_path.py` : porter `tool` du pending/apply dans le payload
   `timeline_apply` (champ + `approval_tool` + `audit_v`), label
   dérivé comme ci-dessus ; retirer le paramètre `tool` mort de
   `_ingest_plan_approval` (G1) sans le confondre avec ce champ.
2. `agent_loop.py`/`server.py` : transmettre le `name` déjà connu
   de `_dispatch_write` jusqu'à `wp.apply` ; supprimer le label
   `Montage MCP ({name})` jamais utilisé ou le remplacer par le
   label dérivé — un seul format.
3. Relecture journal : valider via l'équivalent de `read_entry`
   avant `_restore_commit` (legacy accepté, forgé refusé en
   `journal_inconsistent`/`forged_label`).
4. Test de journal produit : apply via `clip_trim` → payload
   journalisé porte `tool="yourcut.clip_trim"` ; rejeu après
   redémarrage sur journal legacy sans `tool` inchangé.

## Preuves

```
python3 -m unittest discover -s yourcut/catalogue/journal_audit_sim/tests -v
→ Ran 23 tests in 0.008s — OK
```

Couverture : tool/approval_tool distincts journalisés et relus ;
9 outils plan acceptés ; `plan_preview`/lecture/action/job/non
branché/inconnu refusés ; secrets (plat, imbriqué, liste, casse,
clé d'idempotence brute) refusés, `*_hash` admis, valeur secrète
jamais rééchoée ; champs réservés et variantes de casse refusés ;
record `plan_preview` distinct ; labels forgés refusés à l'écriture
et à la relecture (autre outil, compte, formats actuels, résumé) ;
legacy relu sans outil inventé, legacy forgé et migration
partielle refusés ; bornes opérations ; isolation (aucun import
produit dans `journal.py`, garde par test sur la source).

## Non vérifié / limites

- Aucun branchement : `write_path.py`/`agent_loop.py`/`server.py`
  non modifiés, comportement produit inchangé ; le test de journal
  produit reste à écrire au branchement A1.
- Allowlist recopiée à la main depuis `_PLAN_TOOLS` (2026-12-21) :
  aucune garde automatique de synchronisation tant que non câblé.
- Borne 1 000 opérations : valeur prototype, à aligner sur le
  plafond produit réel au branchement.
- Le scan secret porte sur les clés, pas sur les valeurs libres des
  paramètres d'opérations (déjà typés/bornés côté produit) ; un
  secret collé dans un paramètre texte légitime n'est pas détecté.
- Format de label nouveau non confronté à l'affichage historique
  (undo/GUI) ni aux tests produit existants.

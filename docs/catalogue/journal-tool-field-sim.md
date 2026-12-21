# Prototype — Champ `tool` du journal `timeline_apply` (restauration)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/journal_tool_field_sim/` (`sim.py`, `__init__.py`,
`__main__.py`, `tests/test_journal_tool_field.py`). **Logique pure,
aucun câblage produit/MCP, aucun commit/push.** Skills :
`evidence-based-completion` (preuves ci-dessous, non-vérifié
explicite), `critic-loop` (passe adversariale : forgés cohérents,
null explicite, variantes de casse/invisibles, réécho de secret).

Complémentaire de `journal-audit-sim.md` (G1(a), plus large :
`approval_tool`, scan secret, record `plan_preview`) : ici le contrat
est isolé sur l'écriture du champ et surtout sa **validation à la
restauration**, le point faible actuel — `_restore_commit`
(`write_path.py`) rejoue `prepared.get("label")` sans validation, et
le payload `timeline_apply` ne porte aucun champ `tool` (label
générique `Montage MCP (<n> opération(s))`).

## Contrat simulé

- **Allowlist fermée à l'écriture** : `build_timeline_apply_payload`
  n'accepte que les 9 outils plan branchés (recopiés de
  `server.py:_PLAN_TOOLS` au 2026-12-21, aucun import produit) —
  `timeline_apply_operations`, `clip_split/trim/move`,
  `effect_add/update`, `audio_mix_update`, `captions_update`,
  `color_update`. Comparaison exacte : lecture, action
  (`history_undo`…), plan non branché (`render_create`,
  `transition_set`…), nom d'opération (`clip.trim`), casse, espace,
  caractère invisible, non-chaîne → `unknown_write_tool`.
  `yourcut.plan_preview` → `tool_not_write` (un aperçu n'applique
  rien ; il reste l'outil d'origine du plan, jamais l'outil appliqué).
  Brancher un nouvel outil plan exigera d'étendre l'allowlist —
  fail-closed, pas d'audit muet.
- **Label dérivé serveur uniquement** :
  `Montage MCP (<tool>, <n> opération(s))`. Les champs réservés
  (`kind`, `tool`, `label`, `operations`, variantes de casse) sont
  refusés dans les champs de base, donc aucun appelant ne peut
  écraser `tool`/`label` après dérivation. Opérations copiées en
  profondeur (pas d'alias mutable avec l'appelant).
- **Legacy = clé absente, `tool=None`** : un payload d'avant ce champ
  est relu avec `tool=None`, `legacy=True` — aucun outil inventé,
  même si une opération `clip.trim` suggère `clip_trim`
  (`timeline_apply_operations` peut la contenir). Condition : label
  exactement générique et compte cohérent avec `operations`.
  `tool: null` explicite → `tool_null_not_legacy` (migration
  partielle ambiguë, pas du legacy) ; clé `Tool`/`TOOL` →
  `ambiguous_tool_key`, jamais interprétée.
- **Validation restauration, refus forgé** :
  `validate_for_restore` exige `kind="timeline_apply"`, opérations
  en forme journalisée (`[{op, params}]`, 1 à 1 000), puis :
  `tool` présent hors allowlist → refus ; label stocké ≠ label
  dérivé de `tool` + compte (autre outil, `tool` altéré seul, compte
  faux, format legacy avec `tool`, format actuel
  `Montage MCP (<name>)`, résumé trompeur) → `forged_label` ; label
  legacy nommant un outil → `forged_label` (l'historique n'acquiert
  pas d'outil après coup). Le label rendu pour le rejeu est
  **re-dérivé**, jamais repris du journal. Les refus ne rééchoent
  jamais la valeur fournie (un forgé peut porter un secret).

## Branchement produit proposé (hors périmètre)

1. `write_path.py` : porter `tool` dans le payload `timeline_apply`,
   label dérivé comme ci-dessus ; transmettre le `name` déjà connu
   de `_dispatch_write` (`server.py`) jusqu'à l'apply.
2. `_restore_commit` : valider via l'équivalent de
   `validate_for_restore` avant rejeu (legacy accepté `tool=None`,
   forgé refusé en `journal_inconsistent`), label rejoué re-dérivé.
3. Test produit : apply via `clip_trim` → payload journalisé porte
   `tool="yourcut.clip_trim"` ; redémarrage sur journal legacy sans
   `tool` inchangé ; label altéré dans le journal → refus au
   démarrage, pas rejeu silencieux.

## Preuves

```
python3 -m unittest discover -s yourcut/catalogue/journal_tool_field_sim/tests
→ Ran 20 tests in 0.003s — OK
python3 -m yourcut.catalogue.journal_tool_field_sim
→ nouveau : yourcut.clip_trim | Montage MCP (yourcut.clip_trim, 1 opération(s))
  restore : RestoreView(tool='yourcut.clip_trim', legacy=False, …)
  legacy  : RestoreView(tool=None, legacy=True, …)
  label forgé : refusé forged_label
  tool forgé : refusé unknown_write_tool
  plan_preview : refusé tool_not_write
  tool null : refusé tool_null_not_legacy
  legacy nommé : refusé forged_label
python3 -m py_compile sim.py __init__.py __main__.py tests/… → OK
```

Couverture : 9 outils acceptés et relus ; hors allowlist (non
branché, action, lecture, nom d'opération, casse, espace, invisible,
non-chaîne) et `plan_preview` refusés ; champs réservés refusés ;
legacy `None` sans inférence, multi-opérations, null explicite et
variantes de casse refusés ; forgés à la restauration (label autre
outil/compte/format/résumé, `tool` altéré seul, legacy nommé) ;
opérations malformées et borne ; secret jamais rééchoé ; isolation
(aucun import produit, garde par test sur la source).

## Non vérifié / limites

- **Cohérence, pas authenticité** : qui peut réécrire le journal peut
  écrire un couple `tool`+label cohérent ; la validation refuse les
  incohérences et les labels libres, elle ne prouve pas l'origine.
  L'authenticité exigerait signature/ancrage du journal (hors
  périmètre, cf. limite de queue de `journal-undo-sim.md`).
- **Périmètre étroit assumé** : ni `plan_hash`/révision/hash d'état,
  ni décodage sémantique des opérations, ni scan secret des autres
  champs (couvert par `journal-audit-sim.md`) ; les champs produit
  supplémentaires sont ignorés à la relecture (compatibilité
  ascendante) et les contrôles produit existants restent requis.
- Allowlist recopiée à la main (2026-12-21) : aucune garde
  automatique de synchronisation avec `_PLAN_TOOLS` tant que non
  câblé. Borne 1 000 opérations : valeur prototype, à aligner sur le
  plafond produit réel.
- Aucun branchement : `write_path.py`/`server.py` non modifiés,
  comportement produit inchangé, aucun outil MCP exposé ; format de
  label nouveau non confronté à l'affichage historique (undo/GUI).

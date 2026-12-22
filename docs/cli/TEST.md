# CLI YourCut — plan et résultats de tests

Plan (méthode CLI-Anything) : unitaires sur dispatcher réel,
refus bruts/inconnus/non-enregistrés, registre 72, JSON stable,
délégation approbation, SKILL.md généré, parité
catalogue/serveur/registre, session JSONL persistante, entry point
console installé, e2e montage complet via CLI seule.

## Résultats 2026-12-22 (audit parité CLI)

```bash
python3 -m unittest yourcut.cli.tests.test_cli yourcut.cli.tests.test_cli_e2e
# Ran 25 tests in 83.396s — OK
python3 -m yourcut.cli --json registry --check
# compteur coeur 72, branche_reel 70, declare_non_branche 3, erreurs []
python3 packaging/validate.py   # OK, exit 0
```

- Parité : catalogue CLI 73 entrées (72 cœur + `music_analyze`),
  serveur 73 outils en lecture+écriture / 31 en lecture seule,
  exactement les entrées enregistrées du registre ; tout écart
  serait refusé `not_registered_yet` (test dynamique, pas de
  chiffre figé).
- E2E montage complet (`test_cli_e2e.py`, processus CLI seulement,
  média FFmpeg réel 180×320) : session JSONL + approbations
  humaines en processus séparé (hash exact) → création projet,
  dépôt/import asset, plan clip+sous-titre, coupe typée
  `clip_split`, transition+titre+gain, rendu `wait` dans la
  session (artefact MP4 vérifié par sha256 + ffprobe h264, QA
  pass/warn), QA relue, exports OTIO/SRT (texte du sous-titre
  présent), historique journalisé.
- P1-6 prouvé par test : plan one-shot inter-processus appliqué
  (preview/approve/apply = 3 processus, plan réhydraté depuis
  `.yourcut-mcp/pending/`, hash recalculé) ; anti-rejeu, altération,
  symlink et expiration refusés (`test_plan_persistant_cli.py`) ;
  `--wait` couvre le job one-shot, la session le suivi de jobs.
- Entry point : `pip install .` en venv, commande `yourcut`
  hors dépôt prouvée (`--version` 0.2.0, catalogue 73, tools
  31/73, `template_list` réel avec données embarquées,
  `yourcut.catalogue` absent du paquet).
- `approve --help` / `approve show --help` délégués à l'aide
  d'approbation ; `--wait -1` = code 2 sans traceback.

Historique : 2026-12-21, 10 tests OK, e2e montage pas encore fait.
Non vérifié : CLI embarquée dans les installeurs Craft, appareil
réel, déploiement MCP Quantum (dernière étape, non fait).

## P0-3 QA sync (2026-12-22, edit Gojo v2)

Nouveaux outils lecture hors cœur I (budget I) :
`yourcut.qa_sync`, `yourcut.qa_freeze_check`,
`yourcut.qa_contact_sheet_generate` — CLI `yourcut qa sync|freeze_check|contact_sheet_generate --args '{…}'`,
même surface MCP local. Catalogue 77 entrées (72 cœur + 5 hors I avec scènes P2-9),
35 lecture / 42 écriture, manifeste régénéré `not_deployed`.

Acceptation sur le vrai rendu Gojo v2 (52 cuts planifiés, beats
96,1 BPM phase 0,078 s, demi-beats inclus, crop centre carré) :
cuts réels **52/52 appariés, écart max 0,3 ms / moyenne 0,2 ms**
(frame exacte), planifié vs beats **52/52 à ±1 frame** (max 23 ms),
1 détection extra à 19,067 s rapportée (flash interne, statut
`warn` honnête), `qa_freeze_check` : 0 gel, `pass`.
Tests synthétiques : `python3 -m unittest yourcut.qa.tests.test_sync`.

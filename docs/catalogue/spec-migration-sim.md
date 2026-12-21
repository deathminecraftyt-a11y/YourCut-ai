# Simulateur dry-run — migration spec v1 (mémoire uniquement)

Date : 2026-12-21. Zone exclusive de cette mission :
`yourcut/catalogue/spec_migration_sim/` (`simulator.py`,
`test_spec_migration_sim.py`, `__init__.py`, `__main__.py`) + ce
document. **Aucun spec réel créé ni modifié, aucun commit/push,
aucun applicateur, aucun mode `--apply`** — le module ne contient
aucune écriture disque. Sources : `plan-spec-v1.md` (§2 schéma,
§2.3 sérialisation, §5 reconstruction 045, §6 validation, §7
rollback), `spec-normalizer-v2.md` (normaliseur réconcilié utilisé
tel quel, non modifié), `qa-plan-corrections-spec.md` (6 bloquants
déjà amendés dans la v2). Porte D0 et décisions humaines du plan §8 :
non tranchées ici, le simulateur rend la migration mesurable avant
toute décision d'appliquer.

## 1. Ce que simule le dry-run

`run_dry_run(root)` (lecture seule) :

1. Lit en octets les 149 `yourcut/catalogue/agent_*/spec.json` +
   les 2 sources de reconstruction (`docs/catalogue/slices-150.json`,
   `docs/catalogue/agents/agent-45.json`). Refus si le compte ≠ 149
   ou si `agent_045/spec.json` existe déjà.
2. Empreinte globale **avant** : définition QA v1/v2 inchangée,
   SHA-256 des lignes `<sha256 fichier>  <chemin relatif>\n` triées
   par chemin. Une empreinte attendue peut être imposée
   (`--expected-fingerprint`) : divergence = refus avant simulation.
3. Normalise les 149 spec en mémoire (`spec_normalizer_v2`),
   reconstruit agent_045 (slice + rapport croisés), vérifie
   `agent` = numéro de dossier pour chaque fichier.
4. Sérialise chaque spec simulé en mémoire selon le plan §2.3
   (UTF-8, indent 2, ordre d'insertion, newline final) et calcule
   le diff **par fichier** (`per_file` : action modify/create,
   SHA-256 avant/après simulé, octets avant/après, clés ajoutées/
   retirées de la racine, `extra` racine, outils, `feature_ids`,
   idempotence) et **par champ** (`field_stats_existing` :
   added/changed/unchanged par champ canonique §2.1 sur les 149
   existants ; un alias consommé, ex. `note` → `notes`, compte
   `notes: added` et apparaît dans `keys_removed` ; égalité stricte
   `1 ≠ True ≠ 1.0`).
5. **Idempotence** des 150 : second passage du normaliseur
   strictement égal **et** octets sérialisés stables.
6. **Application + rollback virtuels** (plan §7 en mémoire) : les
   150 fichiers simulés sont appliqués dans un arbre
   `dict[chemin, bytes]`, vérifiés par hashes, puis rollback —
   création agent_045 supprimée, 149 fichiers restaurés octet pour
   octet depuis le snapshot, empreinte restaurée = empreinte avant
   exigée.
7. **Garde finale** : relecture complète des sources.
   **Refus si l'empreinte globale après ≠ avant** (spec modifié,
   ajouté ou supprimé pendant la simulation), si une source
   auxiliaire a changé, ou si `agent_045/spec.json` est apparu :
   `SimulationRefused`, rapport jeté, jamais de rapport partiel.
   Même refus total sur spec illisible, conflit du normaliseur,
   agent incohérent avec le dossier, reconstruction divergente ou
   idempotence en échec (plan §6 : un seul échec = pas d'écriture ;
   ici, pas de rapport). Messages : chemin/type/compte seulement,
   aucune valeur de spec recopiée.

API pure réutilisable sans disque : `simulate_snapshot(snapshot,
slice_45, report_45)`, `virtual_apply_and_rollback(snapshot,
simulated)`, `diff_stats`, `serialize_spec`, `global_fingerprint`.

## 2. Preuves exécutées (2026-12-21, dépôt réel, lecture seule)

```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m yourcut.catalogue.spec_migration_sim --root .
spec-migration-sim dry-run (mémoire uniquement, 0 écriture)
specs_source=149 reconstructed=1 specs_simulated=150 changed=149 unchanged=0 created=1
bytes before=717704 after_simulated=952242
tools total=1160 canonical=1158 name_null=2 parameters_null=105
extra distinct root=50 tool=34
idempotence checked=150 failures=0
agent_045 feature_ids=[388, 389, 390, 391, 392, 393, 394, 395, 396] tools=9
  sha256_simulated=ae9d4dfba464618e564e1ce2ffe2dd4c5810e8df92403763acfa754aa44223ca
rollback applied_virtual=150 restored=149
  created_removed=['yourcut/catalogue/agent_045/spec.json'] verified=True
fingerprint_before=80f20dbeb4fd0f174f67422b6d747b37b054463844551be740d0a6d154f4be2c
fingerprint_after =80f20dbeb4fd0f174f67422b6d747b37b054463844551be740d0a6d154f4be2c
sources_unchanged=True
```

Lecture des chiffres, tous recalculés par le simulateur :

- **149/149 fichiers changeraient** (octets et sémantique), 0 déjà
  au format v1, + 1 création (agent_045, 7 810 octets simulés).
  Taille totale simulée 952 242 octets contre 717 704 actuels
  (+234 538, enveloppe canonique + `extra` préservé + indent 2).
  Plus forte croissance unitaire : `agent_081` 5 928 → 12 559.
- **Outils : 1 160** au total simulé = 1 151 existants (v2 §4) + 9
  reconstruits ; 1 158 noms canoniques, 2 `name: null` marqués
  `a_trancher` (agent_039, inchangé), 105 `parameters: null`
  conservés (les 9 de 045 sont `{}` + `parameters_status`).
- **`extra` distinctes : 50 racine / 34 outil** = 48/31 mesurées
  par la v2 sur les 149, + apport 045 (`reconstructed`,
  `reconstructed_from` ; `created_files`, `next_action`,
  `parameters_status` — `evidence` existait déjà ailleurs).
- Clés racine non canoniques retirées de la tête : 228 occurrences,
  63 distinctes (alias consommés + inconnues routées en `extra`,
  rien jeté) ; clés canoniques ajoutées : 1 512 occurrences.
- Diff par champ sur les 149 (added/changed/unchanged) :

  | Champ | +/~/= | Champ | +/~/= |
  |---|---|---|---|
  | `schema_version` | 149/0/0 | `notes` | 129/18/2 |
  | `agent` | 0/0/149 | `rules` | 103/1/45 |
  | `domain` | 105/0/44 | `constraints` | 136/0/13 |
  | `skills` | 25/0/124 | `security` | 143/6/0 |
  | `feature_ids` | 147/0/2 | `unverified` | 148/0/1 |
  | `module` | 114/0/35 | `tests` | 121/0/28 |
  | `tools` | 43/106/0 | `extra` | 149/0/0 |

  (`tools: added` 43 = fichiers sans clé `tools` à la source —
  `features`-only ou ni l'un ni l'autre ; `security: changed` 6 =
  les 6 `security` sources re-formées en liste.)
- **Hashes sources inchangés** : empreinte globale avant = après =
  `80f20dbe…4be2c` (identique à celle consignée par les QA v1/v2 :
  les spec n'ont pas bougé entre les missions). Sources
  auxiliaires avant = après : `slices-150.json`
  `c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4`,
  `agents/agent-45.json`
  `372356a2eef45b590482a2113ae5a949bc7febd71d8fca0615e4a6f70a9037d7`.
  `agent_045/spec.json` toujours absent après le run.
- Rapport complet rejouable : ajouter `--json` (per_file des 150,
  hashes avant/après des 149 + auxiliaires). Refus CLI : code de
  sortie 2, message `REFUS: …` sur stderr.

Tests (chiffres exacts) :

```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    yourcut.catalogue.spec_migration_sim.test_spec_migration_sim -v
Ran 18 tests in 0.907s — OK
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    yourcut.catalogue.spec_normalizer_v2.test_spec_normalizer_v2 \
    yourcut.catalogue.spec_normalizer.test_spec_normalizer
Ran 63 tests — OK   (v1 et v2 inchangés)
```

Les 18 tests couvrent : sérialisation §2.3, définition d'empreinte,
diff exact (alias, égalité stricte, création), simulation
synthétique complète (compteurs, sommes par champ, hashes per_file,
snapshot non muté), refus 045 déjà présent / spec illisible ou
invalide / agent ≠ dossier / reconstruction divergente, rollback
virtuel direct, arbre temporaire réel (0 écriture vérifiée par
comparaison d'arbres, empreinte attendue, **empreinte modifiée
pendant = refus**, source auxiliaire modifiée pendant = refus,
045 apparu pendant = refus, compte ≠ attendu, CLI refus code 2),
et balayage du dépôt réel (149 + 045, compteurs ci-dessus verrouillés,
hashes avant = après fichier par fichier, 045 absent après).

## 3. Non vérifié / hors périmètre

- **Aucun applicateur** : écriture atomique par fichier, manifeste-
  avant/après archivé, sauvegarde tar, gel des zones, validateur
  permanent CI/pré-commit (plan §6.1–6.4) restent à construire
  après porte D0 et décisions §8 (`animation_2d/3d`, énumérations
  `approval`/`status`, `__init__.py` agent_045, couplage rapports).
  Le rollback prouvé ici est virtuel (mémoire) ; le rollback disque
  du plan §7 n'est pas exercé — par construction, rien n'est écrit.
- Le test dépôt réel verrouille les compteurs du 2026-12-21 ; le
  jour où la migration réelle créera `agent_045/spec.json`, le
  simulateur refusera (voulu) et ce test devra être retiré/adapté.
- Existence des 1 158 noms canoniques dans le MCP YourCut, vérité
  sémantique des `status`/`parameters`, cohérence lecteurs
  (`queue_manager.py`, `build_matrix.py` — scripts écrivains, non
  lancés) : hors périmètre, comme au plan §9.
- Performance : balayage complet + tests dépôt réel < 1 s mesuré
  sur cette machine ; aucun budget MCP énoncé.

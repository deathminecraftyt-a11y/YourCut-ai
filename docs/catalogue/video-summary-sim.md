# Contrat résumé vidéo IA — prototype simulé

Zone exclusive : `yourcut/catalogue/video_summary_sim/`
(`contract.py`, `fixtures.py`, `__init__.py`,
`tests/test_video_summary_sim.py`) + ce document.
Logique pure : aucun modèle téléchargé ou exécuté, aucune transcription,
aucun fichier média lu, aucun réseau, aucune intégration MCP (dernière
étape, hors zone), aucun commit/push par cet agent.

Contexte catalogue : fonctionnalité **633 « Résumé automatique d'une
vidéo »** (`yourcut.ai_video_summarize`, statut `a_creer` dans
`MATRICE-1320.md`). L'extractif existant
`yourcut/catalogue/agent_072/analysis_logic.py::summarize_segments`
(sélection par centralité, secondes flottantes, résumé vide accepté)
n'est ni modifié ni remplacé : ce prototype ajoute le **contrat**
borné/préparé/aperçu/fail-closed qui manquait autour.

## Contrat simulé

- **Segments bornés** : `asset_id` opaque
  (`[A-Za-z0-9][A-Za-z0-9_-]{2,127}` ; chemins et URL refusés), durée
  ≤ 24 h, 1 à 5 000 segments, temps entiers en ms (flottants et `bool`
  refusés), `0 ≤ start < end ≤ duration_ms`, starts monotones,
  **chevauchement refusé** (`segment_chevauchement`), segments qui se
  touchent autorisés, identifiants uniques. Texte normalisé sur une
  ligne, non vide, ≤ 500 caractères, caractères de contrôle/bidi
  refusés. Langue déclarée type `fr` / `fr-BE` (`und` refusé).
  `importance_milli` déclarée par l'appelant, entier 0–1000.
- **Résumé préparé seulement** : `prepare_summary` sélectionne de façon
  déterministe et extractive (importance décroissante, puis
  chronologie, puis identifiant) sous budget `max_points` (1–20) et
  `max_total_chars` (50–5 000), styles en liste fermée `points` /
  `paragraphe`. Aucun texte n'est inventé : chaque point cite un
  `segment_id`, reprend ses horodatages exacts et cite le texte du
  segment. Segment > 300 caractères ignoré avec avertissement
  `segments_trop_longs_ignores` ; budget qui réduit le nombre de points
  signalé par `points_reduits_budget` ; aucun segment dans le budget =
  refus `budget_inatteignable`, jamais de contenu fabriqué. Il n'existe
  volontairement **aucune fonction de publication, d'application ou
  d'export** dans le module (testé).
- **Aperçu** : `render_preview_fr` produit l'aperçu français (en-tête
  « Résumé préparé (simulation, non publié) », points horodatés
  `[MM:SS–MM:SS]` avec citation, empreinte du résumé).
  `attach_preview` lie l'aperçu au `summary_hash` exact
  (`preview_hash` = sha256 du texte d'aperçu), durée de vie bornée
  (1–3 600 s), instants injectés par l'appelant (aucune horloge).
- **Approbation** : `SummaryGate.approve` exige l'aperçu lié à ce
  résumé, l'empreinte de l'aperçu effectivement vu
  (`apercu_non_vu` sinon) et un aperçu non expiré ; le reçu émis a pour
  portée unique `prepared_only` et est à **usage unique**
  (`verify_and_consume`, réutilisation et reçu inconnu refusés).
  Approuver ne publie rien : le reçu ne sert qu'à un usage futur hors
  prototype.
- **Refus fail-closed** : `summary_from_dict` revalide toute charge non
  fiable contre le transcript source — clés inconnues/manquantes
  (`cles_invalides`, ex. une clé `command`), version inconnue,
  `asset_id`/langue/`source_hash` divergents, segment cité inconnu,
  horodatage différent du segment (booléen compris), citation absente
  du texte du segment (`citation_hallucinee`), citation dupliquée,
  ordre non chronologique, `summary_hash` falsifié. Erreurs :
  `SummaryError(ValueError)` avec attribut `code` stable.

## Fixture déterministe

`fixture_transcript()` : `asset_demo_001`, 60 000 ms, `fr-BE`,
5 segments fictifs (importances 400/900/700/200/850) ;
`fixture_request()` : 3 points max, 1 200 caractères, style `points`.
Sélection attendue `seg_002, seg_003, seg_005` (162 caractères).

Aperçu produit (preuve d'exécution, 2026-12-21) :

```text
Résumé préparé (simulation, non publié)
Asset : asset_demo_001 · Langue : fr-BE · Style : points
- [00:08–00:20] On commence par retirer les silences et les hésitations. (seg_002)
- [00:20–00:32] Ensuite on ajoute des sous-titres lisibles sur mobile. (seg_003)
- [00:45–01:00] On exporte en vertical et on vérifie le rendu final. (seg_005)
Empreinte du résumé : 87fe8ee4359f97028e81fa138382d7ff0cb81da61857404ec3e0a71846ef6a8a
```

Empreintes : `source_hash`
`06305d1f20b4131d789882d0ce967fd44a509542401f58d118c00cfe53f8042f`,
`summary_hash`
`87fe8ee4359f97028e81fa138382d7ff0cb81da61857404ec3e0a71846ef6a8a`,
`preview_hash` (aperçu créé à 1 000 s, TTL 600 s)
`e78eea388b5bd9ec0e88a317121b4412eb02cb72bb7611d7d6026098c67e0c52`.

## Preuves exactes (2026-12-21)

```sh
cd ~/workspace/YourCut-ai && python3 -B -m unittest \
  yourcut.catalogue.video_summary_sim.tests.test_video_summary_sim
# Ran 29 tests in 0.027s — OK (EXIT=0)
```

29 tests : sélection extractive chronologique sans texte inventé,
déterminisme, budget caractères, budget inatteignable refusé, segment
trop long ignoré avec avertissement, absence d'API de
publication/application, aperçu français lié au hash, style
paragraphe, approbation + reçu à usage unique, refus aperçu non
vu/expiré/d'un autre résumé, reçu inconnu, aller-retour dict, refus
clé inconnue/citation hallucinée/horodatage divergent/segment
inconnu/hash falsifié/source divergente/duplication/ordre, bornes
segments (chevauchement, hors durée, vide, flottant/bool, chemin/URL,
contrôle bidi, langue, importance, style, > 5 000 segments).

Passe critic-loop : un premier sondage adversarial a montré que des
types non hashables (`style=["points"]`, `warnings=[["x"]]`) laissaient
fuir un `TypeError` au lieu d'un refus typé ; corrigé (contrôles
`isinstance(str)` + horodatage booléen refusé en relecture) avec test
de régression, puis 29/29 verts.

## Limites de la simulation (critic-loop)

- Sélection extractive seulement : pas de réécriture générative ; un
  futur moteur LLM séparé approuvé devra produire des citations
  vérifiables par `summary_from_dict` ou étendre le contrat.
- `importance_milli` est déclarée par l'appelant : sa pertinence
  (analyse réelle, centralité type agent_072) n'est pas prouvée ici.
- Une citation peut contenir un faux horodatage en texte libre
  (`[00:00]`) : cosmétique, la citation `(segment_id)` et les temps du
  contrat restent la référence.
- `summary_from_dict` borne le total à 5 000 caractères (borne du
  contrat) mais ne connaît pas le budget de la requête d'origine.
- Le gate accepte plusieurs approbations du même résumé à des instants
  différents (reçus distincts, chacun à usage unique) : décision à
  confirmer avant intégration.
- Bornes 24 h / 5 000 segments / 500 caractères / 20 points :
  garde-fous de simulation, pas des limites produit validées.
- Langues à sous-tag script (`zh-Hans`) refusées par la regex simple.

## Non-vérifiés

- Modèle réel (transcription, LLM de résumé) : aucun téléchargement,
  aucune exécution, aucune qualité éditoriale mesurée.
- Branchement à un transcript réel (contrat transcription, captions),
  à l'extractif agent_072, à l'UI et au MCP Quantum : hors zone, MCP
  en toute dernière étape.
- Rendu de l'aperçu dans l'interface réelle et sur l'appareil de Nlox :
  non vérifié ; seul le texte d'aperçu est prouvé.
- Statut catalogue 633 inchangé par cet agent (matrice non touchée,
  zone exclusive) : l'intégration reste à décider/prouver bout en bout.

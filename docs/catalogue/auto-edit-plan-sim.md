# Prototype contrat plan auto-edit IA — déterministe, aperçu+approbation obligatoires (simulation)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/auto_edit_plan_sim/` (`contract.py`, `fixtures.py`,
`__init__.py`, `tests/test_auto_edit_plan_sim.py`). **Aucun câblage
produit, aucun commit/push** : logique pure, bibliothèque standard
seule, aucune E/S, aucun média lu, instants injectés par l'appelant.

## Contexte

L'auto-edit bout en bout n'existe pas encore dans YourCut : ce
prototype simule le **contrat** qu'un plan de montage proposé par une
IA devra respecter avant tout branchement moteur — plan déterministe
depuis une analyse (scènes/silences/sous-titres, ici des fixtures),
opérations typées seulement, aperçu et approbation obligatoires,
budget de durée cible, refus fail-closed, diff lisible en français
pour l'humain qui approuve. Distinct de `preview_contract_sim`
(livraison serveur des images d'aperçu) et de
`transcription_contract_sim` (forme d'une transcription) : ici on lie
plan ↔ aperçu ↔ approbation ↔ application simulée.

## Contrat livré (`contract.py`)

- **Entrées fixtures** (`AnalysisBundle`) : assets (id opaque, durée,
  licence déclarée ou `None`), scènes (importance en millièmes,
  entier, pas de flottant), silences, sous-titres. Bornes strictes :
  entiers exacts (`True`/`1.0`/`"1000"` refusés), plages dans
  l'asset, scènes et sous-titres sans chevauchement par asset,
  identifiants opaques (jamais chemin/URL), texte de sous-titre sans
  caractère de contrôle ni bidi, plafonds de volume.
- **Licence obligatoire** : tout asset du périmètre déclaré — même
  inutilisé — doit porter une licence de la liste fermée simulée
  (`CC0-1.0`, `CC-BY-4.0`, `CC-BY-SA-4.0`, `MIT`, `Apache-2.0`,
  `propriete-utilisateur`, `licence-commerciale-declaree`), sinon
  `licence_missing` / `licence_unknown`. Déclarée ≠ vérifiée : aucun
  registre consulté, aucune valeur juridique.
- **Planificateur déterministe** (`build_plan`) : scènes triées par
  (asset, début) — l'ordre d'entrée ne change ni le plan ni son hash ;
  silences ≥ seuil retirés en gardant un padding de chaque côté ;
  segments trop courts écartés avec avertissement codé ; sous-titres
  remappés sur la timeline (découpés aux coupes, écartés avec
  avertissement s'ils tombent hors plan ou se chevauchent après
  remappage multi-assets). `input_digest` lie le plan aux entrées
  exactes ; `plan_hash` (sha256 du JSON canonique, domaine séparé)
  couvre brief, assets, opérations et avertissements.
- **Budget durée cible** (`Brief.target_duration_ms ± tolerance_ms`) :
  dans le budget, rien n'est raccourci ; au-dessus, raccourcissement
  ou retrait déterministe des segments les moins importants d'abord
  (à importance égale : le plus long, puis le plus tardif) en visant
  la cible exacte, sans jamais laisser de segment sous
  `min_segment_ms` ni passer sous le budget minimal ; matière
  insuffisante ou budget intenable → `budget_unreachable`, aucun
  contenu inventé. Un plan dict hors budget → `budget_exceeded`.
- **Opérations typées en liste fermée** : `keep_segment`,
  `remove_silence`, `add_caption`, `insert_asset` (le planificateur
  n'émet pas d'insertion ; un plan proposé peut en contenir, asset
  licencié et plage source exigés). Lecture non fiable stricte
  (`plan_from_dict`) : clés exactes par opération, clés
  `command/path/url/script/data/base64/…` refusées, opération
  inconnue → `unknown_operation`, hash re-dérivé
  (`plan_hash_mismatch` si altéré), timeline pavée sans trou ni
  chevauchement depuis 0, silence retiré ne recoupant aucun segment
  conservé, sous-titres planifiés sans chevauchement, licences et
  budget re-vérifiés. Les objets forgés sans `__init__`
  (`object.__new__`) sont re-validés à chaque gate.
- **Aperçu + approbation obligatoires** : le plan naît **sans
  aperçu** ; `attach_preview` exige un aperçu lié au `plan_hash`
  exact (références `pv_<sha256>` opaques, avant ≠ après, TTL
  1–3600 s). `AutoEditGate.approve` refuse un plan sans aperçu
  (`preview_absent`), un hash d'aperçu vu absent/divergent, un aperçu
  expiré à la borne ou futur, un rejeu d'`approval_id` ou du même
  aperçu, et se ferme si le registre anti-rejeu est plein
  (`gate_saturated`, aucune éviction). `simulate_apply` refuse le
  plan brut (`approval_required`), un reçu non émis par le gate
  (`approval_unknown`) et une seconde application
  (`approval_replayed`) ; contrôle-et-consommation atomiques sous
  verrou. Le résultat est un résumé marqué `simulated=True` : rien
  n'est monté ni écrit.
- **Diff lisible FR** (`render_diff_fr`) : durées analysée →
  planifiée, budget et respect, total retiré dont silences,
  segments/silences/sous-titres ligne par ligne avec timecodes,
  avertissements, statut d'aperçu et d'approbation. Le texte d'un
  sous-titre est normalisé (espaces) et cité entre guillemets : il ne
  peut pas forger une ligne « Aperçu : présent ».

Exemple fixture prouvé : asset 60 000 ms, 3 scènes, 3 silences,
5 sous-titres, cible 45 000 ± 3 000 ms → planifié **45 000 ms
exact**, silences retirés 6 600 ms, segment le moins important
raccourci de 8 400 ms, sous-titre enjambant un silence découpé en
deux, un sous-titre hors plan signalé.

## Preuves exactes

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.auto_edit_plan_sim.tests.test_auto_edit_plan_sim
# Ran 49 tests in 0.058s — OK
# test_concurrence_une_seule_approbation relancé 20× : 20 OK
# (32 approbations simultanées du même aperçu → 1 reçu + 31 rejeux)
python3 -m py_compile yourcut/catalogue/auto_edit_plan_sim/*.py \
  yourcut/catalogue/auto_edit_plan_sim/tests/*.py   # OK
```

49 tests : 7 planificateur (fixture exacte au ms, déterminisme
ordre-indifférent, budget sans raccourcir, options off, seuil/padding
silence, retrait entier, gel), 4 refus budget/licence (dont asset
inutilisé sans licence), 11 gate (sans aperçu, sans approbation,
chaîne complète usage unique, aperçu d'un autre plan, hash vu
divergent, expiration à la borne, rejeux, reçu forgé, plan forgé,
saturation, concurrence), 12 plan dict non fiable (opération
inconnue ×6 formes, clés commande/chemin, altération hash, licence,
budget, types stricts, trou timeline, silence recoupant, insertion
sans/avec licence), 6 entrées invalides, 3 diff FR (dont
non-forgeabilité), 6 régressions de passe critique (IDs majuscules
dans les warnings, objets forgés → refus typés et non
`AttributeError`, scène entièrement silence, captions multi-assets,
borne max exacte, insertion hors asset).

Passe critique intégrée : la première version cassait sur des IDs
majuscules (warnings en minuscules seulement) et laissait des objets
forgés lever `AttributeError` au lieu d'un refus typé — trouvés par
exécution adversariale, corrigés, couverts par tests de régression.
`insert_asset` a aussi gagné un `source_start_ms` explicite (sinon
plage source ambiguë pour un futur moteur).

## Limites assumées / non vérifié (explicite)

- **Qualité de montage réelle non vérifiée** : les règles
  (importance d'abord, raccourcir par la fin du segment) sont des
  choix de simulation déterministes, pas un jugement éditorial ;
  aucun humain n'a jugé le plan fixture sur un vrai média.
- **Analyse non vérifiée** : scènes, silences et sous-titres sont
  des fixtures écrites à la main ; aucune détection réelle
  (PySceneDetect, VAD, Whisper…) n'a produit ni validé ces entrées,
  et leurs erreurs réelles (faux silences, scènes ratées) ne sont
  pas simulées.
- **Moteurs non vérifiés** : aucun rendu d'aperçu, aucune
  application Craft/MLT/FFmpeg, aucun export ; `simulate_apply` ne
  produit qu'un résumé. Que les opérations suffisent à exprimer un
  vrai montage (transitions, audio, effets, titres) n'est pas
  démontré — la liste fermée devra grandir par le catalogue, pas par
  des champs libres.
- **Licences déclarées seulement** : liste fermée simulée, aucune
  vérification de provenance ni avis juridique ; un asset
  « propriete-utilisateur » mensonger passerait ce gate.
- **État du gate en mémoire** : registre anti-rejeu perdu au
  redémarrage, concurrence intra-processus seulement ; persistance =
  socle jobs/aperçus P0 à brancher. Le gate prouve l'approbation
  d'un hash vu, pas que l'humain a regardé les pixels (c'est le rôle
  de la livraison serveur de `preview_contract_sim`, non câblée ici).
- Bornes (plafonds, TTL aperçu, seuils par défaut) simulées, à
  valider sur médias et client réels. Intégration : après le socle
  jobs/aperçus ; MCP `yourcut.*` en toute dernière étape, comme
  décidé — rien n'est exposé ici.

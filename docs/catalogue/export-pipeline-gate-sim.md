# Prototype pur — gate pipeline export unique (simulation)

Date : 2026-12-21. Zone exclusive de ce lot :
`yourcut/catalogue/export_pipeline_gate_sim/` (`gate.py`, `demo.py`,
`__init__.py`, `tests/test_export_pipeline_gate.py`) et ce document.
Aucun commit/push, aucun branchement produit, aucun MCP (dernière
étape, règle Nlox), **aucun encodage** : grep vérifié, 0 référence à
`export_pipeline_gate_sim` hors de sa zone, et aucun
processus/E-S/réseau dans le code du prototype.

Différence avec les lots voisins : `export_route_sim` juge une route,
`batch_export_sim` juge une file multi-formats ; ici, **une seule
porte séquencée pour un export unique**, qui enchaîne route, FFmpeg
déclaré, licences, décision qualité marquée, puis job, aperçu et
approbation — dans cet ordre, sans sauter d'étape.

## Ce qui est livré

`gate.py`, logique pure : `evaluate(request) -> GateReport` (étapes
1–4, sans créer de job) et `ExportPipelineGate` (`submit`,
`record_preview`, `approve`, `cancel`, `close`, `snapshot`). Chaque
rapport porte les 7 étapes (`route`, `ffmpeg_declared`, `licences`,
`quality_decision`, `job`, `preview`, `approval`) en
`pass`/`blocked`/`pending`, des codes de raison stables, des
avertissements, et le marqueur qualité id 856.

1. **Route** : déléguée au validateur existant
   `export_route_sim.validate_route` (réutilisé, pas dupliqué) ;
   ses raisons sont classées par étape de la porte.
2. **FFmpeg déclaré présent/absent** : l'appelant déclare
   `declared_present` (booléen strict, `1`/`"yes"` refusés) et, si
   présent, une `declared_version` bornée (`7.1`, jamais un chemin
   ni une chaîne libre) plus le descripteur de build. **Rien n'est
   sondé** : aucun binaire cherché, aucune version lue. Déclaré
   absent = `ffmpeg_declared_absent_no_fallback`, bloqué, aucun
   repli inventé ; présent sans version ou sans descripteur =
   bloqué ; absent avec version = incohérence bloquée.
3. **Licences** : encodeur et licence du binaire nommés par le
   validateur, notices/sources GPL exigées, brevets H.264/HEVC en
   avertissement (`patent_review_required_not_covered_by_licence`,
   non bloquant, non tranché). **`--enable-nonfree` toujours
   refusé**, sous toute variante (casse, `_`, sans `--`, `=valeur`,
   espaces) — **y compris si FFmpeg est déclaré absent** : un
   descripteur nonfree fourni avec une déclaration d'absence donne
   les deux motifs, l'absence ne masque pas le build non
   redistribuable. Sans descripteur, les licences sont
   `licences_unverifiable_no_build_descriptor` (jamais un build de
   référence qui prétendrait les encodeurs présents).
4. **CRF/CQP, décision marquée** : id 856 **non tranchée**. Le mode
   doit être déclaré explicitement par l'appelant (absent, `cbr`,
   CRF+QP, valeur booléenne/hors bornes = bloqué, aucun défaut) ;
   chaque rapport — même bloqué, même hostile — porte
   `quality_decision = {decision_id: "856", mode, value, declared,
   status: "product_decision_pending_id856"}` et l'avertissement
   correspondant. ProRes : `not_applicable_prores_profile_fixed`,
   toujours marqué. Une valeur invalide est marquée
   `caller_declared_*_invalid_value`, jamais présentée comme valide
   (trou trouvé par la passe critique, couvert par test).
5. **Job unique** : créé seulement si les étapes 1–4 passent
   (`awaiting_preview`), un seul job actif — une autre demande
   pendant qu'un job vit = `pipeline_busy_single_export`, état
   inchangé ; resoumettre la même demande (même empreinte SHA-256
   canonique, `60` ≡ `60.0`) = doublon ignoré avec avertissement,
   même `job_id`. Un submit bloqué ne crée rien et laisse le
   pipeline libre. Muter la demande après submit n'a aucun effet
   (empreinte et rapport figés à la création).
6. **Aperçu requis** : `preview_id` (slug, jamais un chemin),
   `preview_kind` fermé (`poster_frame`, `thumbnail_strip`,
   `proxy_clip`) et empreinte égale à celle du job, sinon
   `preview_fingerprint_mismatch_stale`. Un nouvel aperçu avant
   approbation remplace l'ancien, qui ne peut plus approuver ;
   après approbation, changer d'aperçu est refusé.
7. **Approbation requise** : après l'aperçu seulement
   (`approval_before_preview_refused` sinon), liée au job, à
   l'aperçu courant et à la même empreinte. Seulement alors
   `ready=True`, statut `ready_simulated_not_encoded` — qui ne
   signifie ni encodé, ni publié. Approbation en double identique
   ignorée ; un autre approbateur après coup est refusé.
   `cancel`/`close` libèrent le pipeline ; les références périmées
   sont refusées (`no_active_job`, `job_not_active_or_unknown`).

Fail-closed partout : clés libres (`output_path`, `command`,
`ffmpeg_path`, filtre…) refusées et nommées, slugs bornés sans
`/` ni `..`, entrées hostiles non hachables ou non-mapping =
refus typé, jamais d'exception, état inchangé après tout refus.

## Démo

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m yourcut.catalogue.export_pipeline_gate_sim.demo
```

8 lignes déterministes : job créé, approbation avant aperçu refusée,
aperçu, approuvé (`ready_simulated_not_encoded`), FFmpeg déclaré
absent bloqué, build nonfree refusé, CRF/CQP non décidé bloqué,
CQP déclaré par l'appelant éligible mais toujours marqué id 856.

## Preuves exactes (2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.export_pipeline_gate_sim.tests.test_export_pipeline_gate \
  yourcut.catalogue.export_route_sim.test_export_route_sim \
  yourcut.catalogue.batch_export_sim.test_batch_export_sim
# Ran 76 tests in 0.111s — OK
# (27 nouveaux : éligibilité sans prêt, FFmpeg absent/présent/version,
#  nonfree toutes variantes + absent, licences GPL/encodeur, route,
#  marqueur id 856 crf/cqp/non-décidé/invalide/ProRes, hostile,
#  empreinte, chemin complet, pipeline unique, ordre aperçu/
#  approbation, péremption, cancel/close, mutation appelant, démo ;
#  + régressions routes et batch inchangées)
```

## Limites / non vérifié (explicite)

- **Tout est déclaré, rien n'est prouvé** : présence et version de
  FFmpeg, descripteur de build, aperçu et approbateur sont des
  déclarations de l'appelant. Aucun binaire n'est sondé, aucune
  image d'aperçu n'est regardée, l'`approver_id` est un slug sans
  preuve d'identité ni signature, et l'empreinte est un lien de
  cohérence (qui la connaît peut la recopier), pas une
  authentification. Le branchement réel devra prouver ces quatre
  choses sur la surface produit.
- **Aucun encodage réel** dans ce lot ; `ready` ne prouve ni qu'un
  muxage/encodage réussirait, ni que l'estimation de taille
  (intervalle du validateur de routes) tient sur du contenu réel.
- Licences d'encodeurs reprises du validateur existant, posées de
  connaissance générale, **non revérifiées sur sources officielles
  datées** ici ; validation juridique licences/brevets en attente.
- Décision id 856 (CRF vs CQP) toujours à trancher par Nlox : ce
  prototype la marque dans chaque rapport, il ne la prend pas.
- État en mémoire, mono-thread, un seul job : ni persistance, ni
  reprise après redémarrage, ni verrou, ni file (c'est le lot
  batch), ni idempotence au-delà du doublon exact pendant que le
  job vit. Non branché au moteur, à l'UI ni au MCP.

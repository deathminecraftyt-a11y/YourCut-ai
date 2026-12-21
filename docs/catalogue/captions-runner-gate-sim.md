# Gate runner captions + voix — prototype pur (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/captions_runner_gate_sim/` (`gate.py`, `fixtures.py`,
`demo.py`, tests) + ce document. Aucun commit/push, aucun MCP, aucun
produit, aucun modèle. **Aucun rendu** : le gate valide des déclarations
et rend un verdict ; il ne transcrit rien, ne grave rien, ne synthétise
aucune voix, n'écrit aucun fichier (vérifié par grep : ni `subprocess`,
ni réseau, ni `open(`).

## Verdict

Quatre verrous fail-closed, **27 tests verts**, démo exécutée
(plan conforme `passed=True`, plan cassé refusé avec 6 violations,
`render_performed=False` dans les deux cas). Un verdict favorable est
une autorisation *simulée*, pas un job lancé.

## Les quatre verrous (`gate.evaluate(plan, now=...)`)

`now` est injecté, jamais lu depuis l'horloge : verdicts déterministes.
Structure invalide (types, NaN/infini, booléen déguisé en nombre,
datetime naïf, empreinte mal formée, énumération inconnue) =
`TypeError`/`ValueError`. Plan valide mais non conforme = violations
triées (code, détail), jamais silencieuses.

1. **Transcription déclarée** — provenance obligatoire (`manual`,
   `asr_declared` avec moteur+version déclarés, `imported`), langue
   type `fr`/`fr-BE`, segments non vides, monotones, non chevauchants,
   dans la durée (≤ 180 s). Source automatique/importée sans relecture
   humaine déclarée = refus. Le gate ne transcrit pas : il exige qu'on
   déclare d'où vient le texte.
2. **Burn-in en zone sûre** — boîte entièrement dans la zone sûre
   relative (haut ≥ 8 %, bas ≤ 75 %, côtés ≥ 16 % ; constantes Shorts
   du contrat captions voisin, recopiées pour garder la zone autonome,
   aucun import croisé), police 44–64 px à 1920 px de haut mise à
   l'échelle proportionnellement, contraste déclaré ≥ 4,5 (WCAG AA).
   Bords exactement sur la zone = acceptés (testé).
3. **Voix et consentement** — `none`/`original` libres ;
   `tts_synthetic` exige une divulgation déclarée ; `cloned` exige en
   plus un consentement structuré : portée couvrant le clonage (et le
   commercial si usage commercial), preuve référencée, accordé avant
   `now`, non expiré à `now` (expiration == `now` = expiré), révocable.
   Clonage de voix de mineur = refus systématique. Imitation d'une
   personne réelle = consentement couvrant `impersonation`, en cours de
   validité, révocable, sujet majeur, sinon refus.
4. **Aperçu obligatoire** — aperçu présent, couvrant toute la durée,
   approuvé par un humain identifié après génération, ni généré ni
   approuvé dans le futur, et **empreinte SHA-256 du plan approuvé ==
   empreinte du plan courant** (`plan_fingerprint`, JSON canonique ;
   `61` et `61.0` donnent la même empreinte). Tout changement du plan
   après l'aperçu rend l'approbation périmée
   (`preview_stale_plan_changed`).

## Preuves

```
python3 -m unittest yourcut.catalogue.captions_runner_gate_sim.tests.test_captions_runner_gate
→ Ran 27 tests … OK
python3 -m yourcut.catalogue.captions_runner_gate_sim.demo
→ [conforme] passed=True render_performed=False
→ [refusé]  passed=False, 6 violations (une par verrou au moins)
```

Passe critic-loop effectuée : 3 failles trouvées et corrigées avec
tests (empreinte sensible à int/float, approbation dans le futur non
détectée, couverture d'imitation moins stricte que le clonage).

## Limites assumées / non vérifié

- **Déclarations, pas des preuves** : le gate croit `human_reviewed`,
  `disclosure_declared`, `declared_contrast`, `covers_full_duration`
  et `proof_ref` sur parole. Il ne vérifie ni la relecture réelle, ni
  la divulgation dans la vidéo, ni le contraste mesuré sur image, ni
  l'existence de l'aperçu ou de la preuve de consentement. Le
  branchement réel devra lier ces champs à des artefacts vérifiables.
- **Identité non authentifiée** : `approved_by` et `subject_id` sont
  des identifiants déclarés ; aucune signature, aucun contrôle que
  l'approbateur est bien un humain distinct de l'agent demandeur.
- **Géométrie déclarative** : la boîte est déclarée, pas mesurée sur
  un rendu ; l'encombrement réel du texte (police, pop, contour) reste
  du ressort du contrat burn-in voisin et d'un rendu réel non fait ici.
  Le ratio du cadre n'est pas contraint (fractions génériques).
- **Texte des segments** : pas de contrôle d'injection ASS/SRT ni de
  CPS ici (couverts par `captions_burnin_sim`, non réimporté) ; les
  trous entre segments sont tolérés, la couverture totale du discours
  n'est pas exigée.
- **Consentement** : modèle minimal (portées fixes, pas de territoire,
  pas de révocation effective, pas de journal). La conformité juridique
  (droit à la voix, mineurs, divulgation IA) n'est pas établie par ce
  prototype.
- Aucun branchement produit/MCP/runner réel ; aucun test sur appareil,
  aucun rendu FFmpeg/Craft, aucune transcription ni voix réelles.

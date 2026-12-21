# Garde licence IA média — prototype pur fail-closed (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/ia_media_licence_gate_sim/` + ce document.
Aucun commit/push, aucun téléchargement de modèle, aucun moteur branché,
aucun outil MCP exposé (MCP = dernière étape, règle Nlox).
Sources relues : `synthese-p0-p1.md` (§ IA média, incohérence 4
« licences en chaîne »), `plan-lots-hk.md` §4 lot I / I0,
`p1-ia-media.md` (pistes et règle NLLB/CC-BY-NC).

## Verdict

**La garde refuse tout par défaut et n'autorise qu'une chaîne complète,
cohérente et épinglée.** Le registre par défaut contient les 6 pistes
citées par `p1-ia-media.md` (Argos, OPUS-MT, NLLB, Pexels, rembg,
Real-ESRGAN) avec **aucun statut inventé** : licence inconnue,
`verified=False`, pas de version ni de hash affirmés → 6/6 refusées.
Les seules entrées « vérifiées » sont des fixtures de test `sim-*`
(sources `example.invalid`) qui ne décrivent aucun moteur réel.

## Modèle

Par moteur (`EngineEntry`) : `engine_id`, fonction fermée
(`translate|broll|background|upscale`), distribution fermée
(`bundled|download|separate_process|cloud_byok|stock_api`), version
épinglée, et **exactement trois maillons séparés** :

| Maillon | Couvre |
|---|---|
| `code` | licence du code du moteur |
| `weights` | licence des poids du modèle |
| `data` | données d'entraînement ou média stock (B-roll) |

Chaque maillon (`LicenceLink`, tout inconnu par défaut) : `licence_id`,
`verified` (doit valoir exactement `True`, pas `1`/`"yes"`),
`source_url` https sans identifiants, `verified_on` (date, pas future),
`commercial_video_use` (`allowed|forbidden|unknown`),
`attribution_required` (`None` = inconnu = refus) + texte,
`restrictions` (`None` = inconnu = refus ; non vide = accusé requis),
version épinglée (jamais `latest`/`*`/`>=`/`1.x`) et `sha256` épinglé
(64 hex minuscules, pas que des zéros).

## Règles de refus (fail-closed, toutes les raisons collectées)

- Un seul maillon non vérifié/inconnu/mal formé ⇒ refus complet.
- Intention par défaut **monétisée** (YourCut autorise la monétisation
  des vidéos) : chaque maillon doit déclarer
  `commercial_video_use=allowed`.
- **CC-BY-NC / NonCommercial écartés par défaut** en monétisé, même si
  le registre les déclare `allowed` (incohérence détectée par les
  tokens de l'identifiant). **NLLB écarté par défaut** par nom
  (consigne lot I ; ce n'est pas une licence vérifiée dans le registre).
- Exception NC/NLLB possible uniquement via décision explicite
  consignée (`NcException`) à portée exacte : même moteur, même
  version, mêmes hash des 3 maillons, scope `monetized_video`, date
  non future. Elle ne lève **jamais** un maillon non vérifié, une
  attribution manquante, le copyleft ou l'épinglage. En simulation son
  authenticité n'est pas prouvée (pas de signature) : à brancher sur
  l'approbation signée avant tout usage réel.
- Attribution : requise ⇒ texte non vide **et**
  `attribution_will_be_shown=True` ; `CC-BY-*` avec
  `attribution_required=False` = incohérence refusée.
  `attribution_bundle()` fournit les textes dédupliqués/triés pour
  UI/export.
- Copyleft (GPL/AGPL/LGPL) en maillon `code` ⇒ `separate_process`
  uniquement (jamais embarqué/téléchargé lié).
- `CC-*-ND-*` et `CC-*-SA-*` : refus « en attente de revue »
  (politique fail-closed de la simulation, **pas un avis juridique** ;
  la compatibilité vidéo reste à trancher par un juriste).
- Cloud BYOK sans consentement explicite ⇒ refus.
- Doublon d'`engine_id` dans le registre ⇒ refus des deux entrées.
- `verify_presented_hashes()` : hash présenté au runtime ≠ épinglé
  (ou maillon manquant/en trop) ⇒ refus.
- Chaque décision porte `entry_fingerprint` (SHA-256 canonique de
  l'entrée exacte) pour lier l'audit/approbation à ce qui a été évalué.
- Ancienneté de vérification : plafond optionnel
  `max_verification_age_days` choisi par l'appelant ; aucun délai
  juridique inventé par défaut.

## Preuve exacte

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.ia_media_licence_gate_sim.tests.test_gate
# Ran 30 tests in 0.087s — OK
```

30 tests, majoritairement négatifs : registre par défaut 6/6 refusé ;
chaque maillon non vérifié casse la chaîne ; `verified` truthy refusé ;
maillon manquant/en trop/doublon ; licence inconnue/mal formée/
homoglyphe non-ASCII ; source http/avec identifiants/`javascript:` ;
date future/`datetime`/périmée (avec plafond) ; commercial
inconnu/interdit ; NC même marqué `allowed`, variantes NC ; NLLB par
nom ; exception NC à portée exacte acceptée, rejeu (version/hash/
moteur/scope/date) refusé, exception ne levant ni non-vérifié ni
attribution ; attribution inconnue/texte vide/non montrée, CC-BY
incohérent ; restrictions inconnues/non accusées ; copyleft hors
processus séparé ; ND/SA ; versions flottantes dont `1.x` ; hash non
épinglé ; hash présenté divergent ; fonction/distribution inconnues ;
cloud sans consentement ; flags d'intention non booléens ; doublon de
registre ; bundle d'attribution ; empreinte sensible à chaque maillon.

Passe critic-loop : deux failles trouvées et corrigées avec tests
(version `1.x` acceptée comme épinglée ; `today` en `datetime` qui
aurait levé une `TypeError` au lieu d'un refus propre).

## Limites assumées (la garde n'est pas un oracle juridique)

- Elle vérifie la **cohérence** d'une entrée de registre, pas sa
  vérité : une entrée qui ment (`verified=True` sur une licence NC
  rebaptisée, licence custom `LicenseRef-*`, source https non
  officielle, hash calculé sur un autre artefact) passe si elle est
  cohérente. La vérification réelle (source officielle datée, I0)
  reste un processus humain/juriste en amont.
- `attribution_will_be_shown`, `restrictions_acknowledged` et
  `cloud_consent` sont des assertions de l'appelant, pas des preuves
  UI/export.
- L'exception NC n'est pas signée en simulation (voir plus haut).
- Entrées typées attendues : une entrée structurellement invalide lève
  une exception plutôt que de renvoyer `allowed` (fail-closed, mais
  l'appelant doit traiter l'erreur).
- ND/SA peuvent sur-refuser des cas licites ; c'est le choix
  fail-closed en attente de revue, à lever moteur par moteur.

## Non vérifié (explicite)

- **Licences réelles de tous les modèles/moteurs** (Argos, OPUS-MT,
  NLLB, Pexels, rembg/U2Net, Real-ESRGAN, poids et données) : aucune
  source officielle relue dans ce lot, aucun statut affirmé.
- Valeur juridique : compatibilité NC/ND/SA/copyleft avec la licence
  source-available permanente de YourCut et la monétisation des
  vidéos — juriste requis, rien n'est tranché ici.
- Aucun branchement produit : pas d'exécuteur, pas d'UI licences/
  attributions, pas d'export, pas de MCP, aucun média réel, aucun
  téléchargement. Le lot I0 (fiche licence datée par moteur, un moteur
  par fonction d'abord) reste le prérequis avant I1–I4.

## Intégration ultérieure (hors lot)

Brancher `evaluate()` avant tout téléchargement/installation et avant
chaque job IA média (avec `job_hash` approuvé), afficher
licences/restrictions avant téléchargement et attributions à l'export,
signer les exceptions NC via l'approbation Quantum, puis seulement
passer un moteur à `verified=True` sur fiche I0 datée.

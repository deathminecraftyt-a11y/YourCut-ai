# Contrat génération d'image IA — prototype pur fail-closed (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/image_generate_sim/` + ce document.
Aucun commit/push, aucune génération réelle, aucun modèle téléchargé,
aucun réseau, aucun outil MCP exposé (MCP = dernière étape, règle Nlox).
Ligne matrice 1320 : **600** « Génération d'images »
(`yourcut.image_generate`, `materiel_cloud_licence`) — aucun moteur
image dans YourCut, décision moteur (BYOK cloud ou modèle libre GPU en
processus séparé) en attente de Nlox.

## Verdict

**Le contrat refuse tout par défaut et ne rend qu'un plan d'aperçu,
jamais une image.** `default_registry()` est vide (aucun modèle réel
affirmé licencié) → toute demande est refusée `unknown_model` tant
qu'une entrée vérifiée n'est pas ajoutée par un processus humain. Les
seules entrées « vérifiées » sont des fixtures de test `sim-*`
(sources `example.invalid`) qui ne décrivent aucun modèle réel. Un plan
accepté porte `status: simulated_plan_only`,
`generation_performed: False`, `asset_id: None`.

## Modèle

Demande (mapping, champs stricts, schéma `yourcut.image-generate-sim/1`) :
`model_id`, `model_version`, `model_sha256`, `prompt`,
`negative_prompt` (optionnel), `width`, `height`, `count`, `seed`
(optionnelle), `output_format` (`png|jpeg|webp`), `commercial_use`,
`ai_disclosure`, `attribution_will_be_shown`, `cloud_consent`
(optionnel). Tout champ inconnu (chemin, commande, secret, image
d'entrée type img2img) = refus.

Entrée registre (`ModelEntry`, tout inconnu par défaut) : licence
modèle (`licence_id` ASCII, `licence_verified` exactement `True`,
source HTTPS sans identifiants, `verified_on` date non future,
`commercial_use` tranché, `attribution_required` tranché + texte),
version épinglée (jamais `latest`/`main`/`*`/plage/`1.x`), SHA-256
épinglé (64 hex minuscules, pas que des zéros), distribution
`local_separate|cloud_byok` uniquement (poids jamais embarqués dans ce
prototype), maxima `max_width/max_height/max_pixels` du modèle. La
demande doit présenter exactement le couple version+hash du registre.

## Règles de refus (fail-closed, codes stables sans écho de la valeur)

- Registre vide/inconnu/doublon d'`model_id` ⇒ refus (jamais « le
  premier gagne »).
- Licence : non vérifiée (y compris truthy `1`/`"yes"`), source
  http/avec identifiants/`javascript:`/IPv6 invalide, date
  future/`datetime`/absente, commercial ou attribution inconnus,
  identifiant non-ASCII (homoglyphe) ⇒ refus.
- **NC + usage commercial ⇒ refus**, même si le registre déclare
  `allowed` (incohérence détectée par les tokens). Commercial interdit
  par la licence ⇒ refus en intention commerciale.
- Attribution requise ⇒ texte non vide **et**
  `attribution_will_be_shown=True` ; `CC-BY-*` avec
  `attribution_required=False` = incohérence refusée.
- `ND`/`SA` ⇒ refus « en attente de revue » (politique fail-closed de
  la simulation, **pas un avis juridique**).
- Cloud BYOK sans `cloud_consent=True` ⇒ refus ; drapeaux non
  booléens stricts ⇒ refus.
- **Divulgation IA obligatoire** : `ai_disclosure` doit valoir
  exactement `True`, sinon refus. Le plan porte le libellé
  « Image générée par IA », `visible_label_required` et les
  métadonnées de provenance à embarquer (modèle, version, empreinte du
  prompt — jamais le prompt brut).
- **Prompt borné** : 2 000 caractères / 6 000 octets UTF-8 (négatif :
  1 000 / 3 000), non vide, contrôles/bidi/zero-width/surrogates
  refusés, gabarits `{{`/`${`/`$(`/backtick refusés. Le contenu n'est
  pas censuré ici (modération = décision produit séparée, avertissement
  `content_moderation_not_in_scope` dans le plan).
- **Dimensions bornées** : entiers stricts (booléen/flottant/chaîne
  refusés), multiples de 8, [256, 2048] par côté, ratio [1:4, 4:1]
  (arithmétique entière), ≤ maxima du modèle, ≤ 4 194 304 px/image,
  `count` ∈ [1, 4], lot ≤ 8 388 608 px. `seed` ∈ [0, 2³¹−1].
- Chaque plan porte `model_entry_fingerprint` (SHA-256 canonique de
  l'entrée exacte) pour lier audit/approbation à ce qui a été évalué.

## Aperçu (preview)

Orientation, ratio réduit (ex. `16:9`), mégapixels/image, pixels
totaux, taille estimée en **intervalle** heuristique par format
(octets/pixel volontairement larges, avertissement
`size_estimate_heuristic_not_guaranteed`), taille RGBA non compressée.
Aucun temps de génération estimé (dépend du moteur/GPU, non inventé).

## Preuve exacte

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.image_generate_sim.tests.test_contrat
# Ran 19 tests in 0.063s — OK
```

19 tests, majoritairement négatifs : plan nominal sans génération ni
prompt brut ; registre par défaut vide 100 % refusé ; champ
inconnu/manquant/schéma ; modèle inconnu/doublon/id invalide ; licence
non vérifiée/truthy ; source http/identifiants/`javascript:`/sans
hôte/IPv6 invalide ; date future/`datetime`/absente ; inconnus
commercial/attribution ; homoglyphe non-ASCII ; NC commercial même
marqué `allowed`, NC non-commercial accepté avec attribution ;
commercial interdit ; attribution non montrée/incohérente/texte
vide/surrogate ; ND/SA ; versions flottantes dont `1.x` ; hash non
épinglé/divergent ; distribution embarquée refusée ; cloud sans
consentement ; divulgation absente ; drapeaux non booléens ; prompt
vide/non-texte/trop long (caractères et octets)/bidi/zero-width/
surrogate/gabarit, contenu « instruction » non censuré ; dimensions
types/bornes/multiple de 8/ratio/maxima modèle/plafond pixels ;
count/seed/format ; plafond total au pixel exact accepté, dépassé
refusé ; entrée malformée ; `today` en `datetime` ; empreinte sensible
aux champs.

Passe critic-loop : trois crashs trouvés par sonde puis corrigés avec
tests (prompt avec surrogate Unicode → `UnicodeEncodeError` au lieu
d'un refus propre ; source `https://[::1` → `ValueError` d'`urlparse` ;
texte d'attribution surrogate → crash dans l'empreinte). Un plafond
octets redondant (2 000 car. × 4 = plafond) a été resserré
(6 000/3 000) pour borner réellement.

## Limites assumées (le contrat n'est pas un oracle juridique)

- Il vérifie la **cohérence** d'une entrée de registre, pas sa vérité :
  une entrée qui ment (`verified=True` sur une licence rebaptisée,
  source HTTPS non officielle, hash d'un autre artefact) passe si elle
  est cohérente. La vérification réelle (source officielle datée)
  reste un processus humain/juriste en amont.
- `attribution_will_be_shown`, `cloud_consent` et `ai_disclosure` sont
  des assertions de l'appelant, pas des preuves UI/export/métadonnées.
- Aucune modération de contenu, aucun contrôle d'image d'entrée
  (img2img/inpainting hors périmètre : champ inconnu = refus), aucun
  coût/quota cloud, aucun paramètre d'échantillonnage (steps/guidance
  = hôte moteur, non inventés ici).
- L'intervalle de taille est une heuristique d'aperçu, pas une mesure.

## Non vérifiés

- Aucun moteur réel (local GPU ou cloud BYOK) branché, aucune image
  générée, aucune licence de modèle réel vérifiée : décision Nlox
  (ligne 600) toujours en attente.
- Pas d'UI, pas d'export, pas d'embarquement réel des métadonnées de
  divulgation, pas d'outil MCP (dernière étape), pas de test sur
  appareil réel.
- Compatibilité juridique des licences (NC/ND/SA, sorties commerciales)
  non tranchée : revue juriste requise avant tout usage réel.

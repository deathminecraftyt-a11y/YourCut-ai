# Contrat génération d'effets sonores IA — prototype pur fail-closed (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/sfx_generate_sim/` + ce document.
Aucun commit/push, **aucune génération réelle** (aucun modèle chargé,
aucun réseau, aucun fichier audio), aucun outil MCP exposé (MCP =
dernière étape, règle Nlox). Entrée catalogue visée : n°603
« Génération de bruitages » (`yourcut.sfx_generate`, matrice 1320),
sans toucher au prototype existant `agent_069`.

## Verdict

**Le contrat refuse tout par défaut et n'autorise qu'un aperçu de plan
non exécutable.** Le modèle par défaut est un placeholder non vérifié
(`unverified_placeholder_model()`) → refusé. La seule entrée
« vérifiée » est une fixture de test `sim-sfx-model`
(source `example.invalid`) qui ne décrit aucun modèle réel et
n'affirme aucune licence réelle. Même autorisé, l'aperçu porte
`status="preview_only_no_generation"`, `executable=False`,
`audio=None` : rien n'est généré, jamais, dans ce prototype.

## Bornes (choix de simulation, pas des limites de modèle réel)

| Champ | Borne |
|---|---|
| `prompt` | 3–300 caractères après normalisation NFKC/espaces, au moins un alphanumérique, aucun caractère de contrôle/format (Cc/Cf, zéro-largeur inclus) |
| `negative_prompt` | optionnel, ≤ 200 caractères, mêmes règles |
| `duration_s` | 0,1–30,0 s, fini, `bool`/`str`/`NaN`/`inf` refusés |
| `variations` | entier strict 1–4 |
| `seed` | optionnel, entier strict 0–2³¹−1 |
| `sample_rate` / `channels` | {22050, 44100, 48000} / {1, 2}, types stricts (`44100.0` refusé) |
| `distribution` | `local` ou `cloud_byok` (consentement explicite exigé en cloud) |
| format de sortie | `wav_pcm16` uniquement (contrat sim) |

## Licence du modèle (épinglée, vérifiée, cohérente)

`ModelLicence`, tout inconnu par défaut : `model_id` et `version` à
charset fermé (pas d'injection dans le texte de divulgation), version
épinglée (jamais `latest`/`1.x`/`>=`), `verified` exactement `True`
(pas `1`), `licence_id` ASCII au format fermé (homoglyphes refusés),
`source_url` https sans identifiants, `verified_on` date réelle non
future (plafond d'ancienneté optionnel choisi par l'appelant, aucun
délai juridique inventé), `weights_sha256` épinglé (64 hex minuscules,
pas que des zéros).

- Intention par défaut **monétisée** (YourCut autorise la monétisation
  des vidéos) : `commercial_video_use` doit valoir `allowed` ;
  inconnu = refus dans tous les cas, interdit = refus en monétisé.
- **CC-BY-NC / NonCommercial refusé en monétisé** même si déclaré
  `allowed` (incohérence détectée par les tokens). En non-monétisé
  explicite (`monetized=False`, booléen strict), NC connu peut passer.
- `CC-*-ND-*`, `CC-*-SA-*` et copyleft (GPL/AGPL/LGPL) : refus
  « en attente de revue » (politique fail-closed de la simulation,
  **pas un avis juridique**).
- Attribution tri-état : `None` = inconnu = refus ; requise ⇒ texte
  non vide ; `CC-BY-*` avec `attribution_required=False` = incohérence.
- Restrictions : `None` = inconnu = refus ; non vides ⇒ accusé explicite.
- `imitates_real_voice` doit valoir exactement `False` (assertion de
  l'appelant, pas une détection : voir limites).

## Divulgation IA obligatoire

Jamais optionnelle dans ce contrat : `disclosure_acknowledged`
exactement `True`, au moins un placement parmi `metadata` /
`description` (sans doublon, tuple strict), langue `fr` ou `en`.
L'aperçu fournit le texte prêt à afficher/embarquer, par ex. :
« Effet sonore généré par intelligence artificielle (modèle
sim-sfx-model version 1.2.3). » — plus des `metadata_tags` triés
(`ai_generated=true`, `ai_disclosure`, modèle, version, licence,
empreinte de la demande) à embarquer dans le fichier si un moteur
réel est un jour branché.

## Aperçu (aperçu de plan uniquement)

Autorisé seulement si zéro raison de refus ; sinon `preview=None` et
toutes les raisons sont collectées en une passe. Contenu : prompt
normalisé, durée, sample rate/canaux/variations, frames estimées et
octets PCM16 estimés (arithmétique pure, pas un fichier), texte de
divulgation + placements, attribution éventuelle, tags métadonnées,
`request_fingerprint` (SHA-256 canonique de la demande exacte, pour
lier audit/approbation à ce qui a été évalué). Entrées mal typées
(`None`, chaîne, modèle non typé, `today` en `datetime`) : refus
propre, jamais d'exception, jamais d'autorisation.

## Preuve exacte

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.sfx_generate_sim.tests.test_contract
# Ran 13 tests in 0.008s — OK
```

13 tests, majoritairement négatifs : aperçu valide sans audio
(frames/octets exacts, divulgation FR, tags) ; bornes inclusives
(30 s, 0,1 s, prompt 3 car., divulgation EN) ; empreinte déterministe
et sensible à durée/version ; placeholder et demande par défaut
refusés ; prompt vide/court/long/contrôle/zéro-largeur/ponctuation
seule ; durée hors bornes/`NaN`/`inf`/`bool`/`str` ; seed/variations/
sample rate/canaux types stricts ; divulgation non accusée (`1`
refusé), placements vides/doublons/inconnus/chaîne, langue inconnue ;
chaîne licence complète (non vérifié, homoglyphe, versions flottantes
dont `1.x` et saut de ligne, http/identifiants/`javascript:`, date
future/`datetime`, commercial inconnu/chaîne, attribution
inconnue/vide, restrictions inconnues/chaîne, hash absent/zéros/
majuscules, `model_id` vide/avec saut de ligne) ; NC/interdit/ND/SA/
copyleft/CC-BY incohérent en monétisé, NC connu accepté en
non-monétisé explicite ; restrictions non accusées ; cloud sans
consentement ; imitation de voix ; péremption seulement avec plafond
de l'appelant ; entrées malformées refusées sans exception, raisons
multiples collectées.

Passe critic-loop : deux failles trouvées et corrigées avec tests
(`model_id`/version sans charset fermé = injection possible dans le
texte de divulgation ; prompt de ponctuation seule accepté). Contrôle
d'absence d'effet de bord : aucun import réseau/fichier/processus dans
`contract.py` (grep vérifié).

## Limites assumées (le contrat n'est pas un oracle)

- Il vérifie la **cohérence** d'une entrée, pas sa vérité : une entrée
  qui ment (`verified=True` sur une licence rebaptisée, source https
  non officielle ou `example.invalid`, hash d'un autre artefact) passe
  si elle est cohérente. La vérification réelle (source officielle
  datée, fiche licence par modèle) reste un processus humain/juriste.
- `disclosure_acknowledged`, `restrictions_acknowledged`,
  `cloud_consent` et `imitates_real_voice` sont des assertions de
  l'appelant, pas des preuves UI/export ni une détection de contenu :
  un prompt demandant textuellement d'imiter une voix réelle avec le
  flag à `False` n'est pas détecté (aucune analyse NLP revendiquée).
- Les bornes (300 car., 30 s, 4 variations) sont des choix de
  simulation à revalider contre le modèle réel retenu.
- ND/SA/copyleft peuvent sur-refuser des cas licites ; choix
  fail-closed en attente de revue, à lever modèle par modèle.

## Non vérifié (explicite)

- **Licences réelles de tout modèle de génération SFX** (code, poids,
  données d'entraînement) : aucune source officielle relue dans ce
  lot, aucun modèle nommé, aucun statut affirmé.
- Valeur juridique : compatibilité NC/ND/SA/copyleft et obligations
  de divulgation IA (métadonnées, description, filigrane audio) avec
  la licence source-available de YourCut et la monétisation — juriste
  requis, rien n'est tranché ici.
- Aucun branchement produit : pas de moteur, pas d'UI prompt/aperçu
  audio, pas d'écoute, pas d'export, pas de placement timeline, pas
  de MCP, aucun média réel. Qualité audio, latence, coût et limites
  réelles d'un modèle : non mesurés.

## Intégration ultérieure (hors lot)

Fiche licence datée par modèle candidat d'abord, puis brancher
`evaluate()` avant tout job SFX (avec approbation du plan/empreinte),
générer en moteur séparé ou cloud BYOK consenti, embarquer les
`metadata_tags` et afficher la divulgation à l'export, écoute/aperçu
audio réel avant placement — MCP seulement en toute dernière étape.

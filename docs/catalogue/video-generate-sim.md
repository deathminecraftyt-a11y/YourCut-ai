# Contrat génération vidéo IA — prototype pur (`video_generate_sim`)

Prototype **logique pure, non câblé, aucune génération réelle** : aucun modèle
appelé, aucun réseau, aucun média lu/écrit, aucun outil MCP exposé (le MCP
reste la dernière étape). Zone exclusive :
`yourcut/catalogue/video_generate_sim/` + ce document. Aucun commit/push.

Couvre les lignes 594-598 de `MATRICE-1320.md` (classe
`materiel_cloud_licence`) : les cinq modes `text_to_video`,
`image_to_video`, `video_to_video`, `complementary` (séquence
complémentaire), `extend` (extension). Distinct de `broll_generate_sim`
(plan d'illustration unique) : ici source média épinglée, dimensions
explicites et capacités modèle déclarées sont au cœur du contrat.

## Contrat

- **Prompt/durée/dimensions bornés** (`GenerationSpec`) : prompt 10-2000
  caractères (jamais tronqué, contrôle/bidi refusés), prompt négatif ≤ 500,
  durée générée 1-30 s, largeur 256-3840, hauteur 256-2160, multiples de 8
  (jamais arrondis ; 1080 % 8 = 0), pixels ≤ 3840×2160, ratio 0,4-2,4,
  fps ∈ {24,25,30,60}, variantes 1-4, seed borné. Paramètres de mode
  stricts : `strength` ∈ (0,1] uniquement en `video_to_video`,
  `insert_at_seconds` uniquement en `complementary` — présents hors mode =
  erreur, jamais ignorés en silence.
- **Source épinglée** (`SourceMedia`, modes image/vidéo) : interdite en
  `text_to_video`, type imposé par le mode, sha256 non nul, droits attestés,
  provenance IA déclarée et divulguée si la source est générée, ratio source
  ≈ ratio sortie à 2 % près (recadrage silencieux refusé), `extend` :
  source + extension ≤ 600 s, `complementary` : insertion dans la source.
- **Licence + capacités modèle** (`ModelLicence`) : version épinglée
  (semver, `latest` refusé), licence identifiée et vérifiée (URL https sans
  identifiants, date non future), sha256 des poids hors cloud, modes
  supportés déclarés, plafonds déclarés durée/largeur/hauteur couvrant la
  demande, usage commercial explicite si monétisé (incohérence NC détectée
  même si déclaré `allowed`), CC ND/SA en revue, attribution cohérente
  (BY), restrictions accusées, cloud BYOK = consentement explicite,
  plafond de coût obligatoire et respecté.
- **Divulgation IA non désactivable** (`Disclosure`) : libellé explicite
  (mention IA/génération, termes « 100 % réel / sans IA » refusés), affiché
  tout le clip, marquage métadonnées, divulgation plateforme — exigée même
  hors monétisation.
- **Risques tri-état** (`RiskDeclaration`) : `None` = inconnu = refus ;
  mineur/marque/personnage protégé/données personnelles déclarés = refus ;
  personne réelle seulement avec consentement déclaré ; droits prompt.
- **Aperçu humain** (`PreviewReceipt`) : lié à l'empreinte SHA-256 exacte
  de la demande (toute modification après aperçu = `PREVIEW_STALE`),
  storyboard ≥ 1 frame/seconde, revues prompt/source/licence/divulgation
  confirmées. L'aperçu ne se transporte jamais en dict
  (`request_from_dict` strict : clés inconnues/secrètes refusées).

## Frontière erreurs / refus

Structurellement invalide (types, booléen comme nombre, NaN/infini, bornes,
clés secrètes/inconnues, contrôle/bidi) → `ValueError`/`TypeError`. Valide
mais non sûr → `Decision(allowed=False, refusals=...)`, toutes raisons
collectées et triées, jamais d'autorisation partielle. `allowed=True`
signifie seulement « contrat complet pour un futur moteur » ; seul artefact
possible : `placeholder_manifest()` → `SIMULATED_NO_MEDIA`,
`media_generated=False`, sans URL ni secret ; lève `ValueError` sinon.

## Limites assumées / non vérifiés

- Aucune analyse sémantique du prompt ni de la source (pas de classifieur) :
  les risques reposent sur les déclarations et l'aperçu humain.
- Aucun modèle réel, aucune licence réelle vérifiée (fixtures fictives
  `sim-video`, `example.invalid`), aucun moteur, aucun clip produit.
- Pas un avis juridique (licences, droit à l'image, divulgation plateforme).
- Non câblé au produit, non exposé en MCP, pas d'UI, pas de test appareil.
- Reste à décider (Nlox) : moteur BYOK cloud (coût) vs modèle libre GPU en
  processus séparé, puis preuve clip réel — hors de ce prototype.

## Preuves

```
python3 -m unittest yourcut.catalogue.video_generate_sim.tests.test_video_generate_sim -v
# 28 tests, OK (voir rapport de l'agent pour la sortie exacte)
```

Premier run en échec réel (24 erreurs) : alignement multiple de 16
incompatible avec 1080 ; corrigé à la racine en multiple de 8, puis un
test de borne prompt corrigé (« trop court » = 10 caractères = minimum).

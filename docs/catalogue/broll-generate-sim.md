# Contrat génération B-roll IA — prototype pur fail-closed (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/broll_generate_sim/` + ce document.
Aucun commit/push, **aucune génération réelle** (aucun modèle appelé,
aucun réseau, aucun média lu/écrit), aucun outil MCP exposé
(MCP = dernière étape, règle Nlox). Catalogue 1320 : prototype de
logique pure, pas une fonctionnalité prouvée du produit.

## Verdict

**Le contrat refuse tout par défaut et n'autorise qu'une demande
complète, épinglée et relue.** `allowed=True` signifie seulement
« contrat complet pour un futur moteur » ; `media_generated` vaut
toujours `False` et le seul artefact est un manifeste placeholder
`SIMULATED_NO_MEDIA` (dimensions, frames, licence, divulgation).
La fixture valide utilise un modèle fictif `sim-broll`
(`example.invalid`) : aucune licence réelle n'est affirmée.

## Modèle

- **Prompt borné** (`PromptSpec`) : 10–1000 caractères (négatif ≤ 500),
  normalisé, caractères de contrôle/format/bidi refusés, jamais tronqué
  en silence ; durée 1–15 s, ratio/résolution/fps en listes fermées,
  1–4 variantes, seed borné **requis** (reproductibilité), URL/adresse
  dans le prompt refusées.
- **Risques déclarés tri-état** (`None` = inconnu = refus) : personne
  réelle (consentement requis), mineur / marque / personnage protégé /
  données personnelles déclarés = refus, droits sur le prompt attestés.
  Aucune analyse sémantique : la déclaration + l'aperçu humain portent
  la garantie, explicitement.
- **Licence modèle** (`ModelLicence`, tout inconnu par défaut) : version
  épinglée (`latest`/`*`/plages refusés), `verified` exactement `True`,
  source https sans identifiants, date de vérification non future,
  sha256 des poids épinglé (64 hex, pas que des zéros), usage
  commercial, attribution (incohérence `CC-BY` détectée), restrictions
  accusées, consentement cloud BYOK, plafond de coût obligatoire et
  respecté. Intention par défaut **monétisée** : NC/NonCommercial
  refusés même si déclarés `allowed` ; ND/SA = « en attente de revue »
  (pas un avis juridique) ; copyleft = processus séparé uniquement.
- **Divulgation IA non désactivable** : libellé explicite (mot « IA/AI »
  ou « généré/synthétique », pas une sous-chaîne comme « diagonale »),
  libellé trompeur (« filmée en vrai », « sans IA »…) refusé, affichage
  pendant tout le clip + marquage métadonnées + divulgation plateforme
  tous requis.
- **Aperçu humain** (`PreviewReceipt`) : lié à l'empreinte SHA-256
  canonique de la demande exacte (tout changement après aperçu =
  `PREVIEW_STALE`), ≥ 1 frame storyboard/seconde, prompt + licence +
  divulgation relus et confirmés. L'aperçu ne se transporte pas en dict
  (`request_from_dict` le rejette : reçu rejoué impossible).
- **Frontière** : structure invalide (types, booléen comme nombre, NaN,
  `datetime` comme date, clés secrètes/inconnues) → `TypeError`/
  `ValueError` ; modèle valide mais non sûr → `Decision(allowed=False)`
  avec **toutes** les raisons collectées et triées, jamais partiel.

## Preuve exacte

Commande exécutée le 2026-12-21 depuis `~/workspace/YourCut-ai/` :

```
$ python3 -m unittest yourcut.catalogue.broll_generate_sim.tests.test_broll_generate_sim
.....................................
----------------------------------------------------------------------
Ran 37 tests in 0.013s
OK
```

Couverture : fixture valide autorisée sans média, fixture cassée
refusée (15+ codes), déterminisme/empreinte, manifeste placeholder
(1920×1080, 125 frames) et son refus fail-closed, bornes prompt
(longueur, bidi, durée/fps/variantes/seed, NaN, booléen), risques
tri-état, licence (épinglage, NC incohérent, BY, ND/SA, hash, source,
date future, cloud, coût, restrictions), divulgation (chaque jambe),
aperçu (périmé, sparse, non confirmé), `from_dict` strict (clés
secrètes/inconnues, aperçu transporté rejeté).
Passe critic-loop : 5 failles trouvées et corrigées avec tests —
« ia » en sous-chaîne (« diagonale » autorisée à tort, reproduit avant
correctif), URL/contact dans le prompt, seed absent, orthographe
« Non-Commercial », copyleft embarqué, `datetime` accepté comme date.
Aucun import du package hors de sa zone (grep, 0 résultat).
`git status` limité à la zone : seul `broll_generate_sim/` nouveau,
aucun commit/push.

## Non-vérifiés / limites assumées

- Aucun moteur réel branché : qualité, latence, coût réel, format de
  sortie et respect effectif de la divulgation par un moteur futur
  non vérifiés.
- Aucune licence de modèle réel vérifiée ; les règles NC/ND/SA/
  copyleft sont une politique fail-closed de simulation, **pas un
  avis juridique** — validation juriste requise avant usage réel.
- Sémantique du prompt non analysée (pas de classifieur) : une
  déclaration fausse n'est rattrapée que par l'aperçu humain, dont
  l'identité du relecteur n'est pas prouvée (pas de signature).
- Marquage métadonnées type C2PA et case plateforme : déclarés
  requis, aucune écriture/vérification réelle implémentée.
- Intégration UI/timeline/export, approbation signée et MCP :
  hors périmètre, étapes ultérieures (MCP en dernier).

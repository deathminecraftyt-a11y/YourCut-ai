# Contrat suppression de fond IA — prototype pur (background_remove_sim)

Zone : `yourcut/catalogue/background_remove_sim/` (`contract.py`,
`__init__.py`, `test_contract.py`) + ce document. Aucun commit/push,
aucune exposition MCP (dernière étape du projet), matrice 1320 non
modifiée.

## Objet

Lignes matrice concernées : **310** « Suppression d'arrière-plan »
(`yourcut.mask.remove_background`, statut `materiel_cloud_licence`)
et **640** « Détourage automatique » (`yourcut.ai_background_remove`,
statut `moteur_separe`). Dans les deux cas, aucun modèle n'existe
dans le dépôt : ce prototype définit le **contrat** qu'une IA devra
satisfaire avant qu'un moteur de matting/segmentation en processus
séparé soit branché. Logique pure : aucun modèle exécuté, aucun poids
téléchargé ou lu, aucun média lu, aucun réseau (imports stdlib
seulement : `hashlib`, `json`, `math`, `re`, `threading`).

## Flux obligatoire en deux temps (aperçu obligatoire, fail-closed)

1. `BackgroundRemoveContract.create_preview(request)` — clés fermées,
   aucun défaut implicite. Valide l'asset/les frames, le sujet, la
   licence du modèle, les paramètres bornés et un échantillon de
   masque alpha synthétique borné ; calcule les statistiques après
   seuil/feather ; enregistre l'aperçu (registre mémoire, plafond
   64, verrou thread).
2. `build_apply_plan(request)` — exige `preview_id` connu et
   `preview_reviewed is True`, puis une identité strictement
   identique à l'aperçu (asset, frames, sujet/consentement,
   modèle+licence re-jugés, paramètres). L'aperçu est à **usage
   unique** : dès la revue déclarée, toute tentative le consomme,
   réussie ou refusée (dérive, gates). Sans aperçu : refus
   `preview_required`. Un refus « pas encore revu » ne consomme pas
   l'aperçu.
3. Le résultat est un **plan** (`model_executed: False`,
   `render_executed: False`, `human_approval_required: True`),
   jamais un rendu ni une inférence.

## Licence modèle (gate avant même l'aperçu)

- Allowlist SPDX permissive uniquement : `Apache-2.0`, `MIT`,
  `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `CC0-1.0`. GPL/AGPL/LGPL,
  non-commercial (`CC-BY-NC-*`), propriétaire, inconnu, casse
  différente : refus `licence_refused`. Un moteur copyleft exigerait
  un processus séparé audité que ce prototype ne prouve pas.
- `licence_verified is True` et `commercial_output_allowed is True`
  exigés (la monétisation des vidéos YourCut l'impose).
- Poids épinglés : `weights_sha256` hex 64 minuscule obligatoire
  (jamais « latest ») ; `weights_bundled is False` (poids hors
  dépôt) ; `execution_mode` = `separate_process_local` uniquement
  (cloud refusé : aucun média envoyé hors machine dans ce contrat).
- Attribution cohérente : si la licence l'exige, texte borné
  (1–200 caractères, sans caractères de contrôle) obligatoire ;
  sinon `attribution_text` doit valoir `null`.
- Sujet `person` : `consent_confirmed is True` exigé.

## Masque borné et paramètres bornés

- Masque d'aperçu : `width`/`height` ≤ 256, ≤ 16 384 pixels,
  longueur exacte `width*height`, alpha finis dans [0, 1]
  (booléens, NaN/Inf, chaînes refusés). Le masque n'est jamais
  réémis ; seul son SHA-256 canonique lie l'aperçu (payload borné,
  testé < 4 Ko au plafond).
- Paramètres sans défaut : `threshold` ∈ [0,05 ; 0,95],
  `feather` (bande alpha) ∈ [0 ; 0,4], `invert is False` imposé
  (ce contrat supprime le fond, il n'efface pas le sujet),
  `output_format` ∈ {`rgba_alpha`, `alpha_matte`}. Normalisation
  (arrondi 6 décimales) **avant** bornes et calcul : l'aperçu et
  l'application voient exactement les mêmes valeurs.
- Modèle de référence : alpha' = 0 sous `threshold − feather/2`,
  1 au-dessus de `threshold + feather/2`, smoothstep entre les deux
  (`feather = 0` = bord binaire). Statistiques : fractions
  transparent/opaque/partiel/sujet, alpha moyen, boîte englobante
  du sujet. Avertissements : bord dur, partiel élevé (> 35 %),
  sujet très petit (< 5 %) ou plein cadre (> 90 %), cohérence
  temporelle non vérifiée si plage > 1 frame, attribution à montrer.

## Gates d'application (valeurs brutes, pas arrondies)

- Sujet < 1 % → `subject_lost` (le détourage perdrait le sujet).
- Partiel > 80 % → `mask_too_soft` (jugé avant le gate suivant :
  un masque 100 % partiel est aussi 100 % sujet, mais le diagnostic
  utile est le raffinement).
- Sujet > 95 % ou transparent < 1 % → `background_not_removed`.

## Preuves exécutées

- `python3 -m unittest yourcut.catalogue.background_remove_sim.test_contract`
  → **30 tests, OK** (0,058 s), après 2 échecs réels corrigés :
  ordre des gates (`mask_too_soft` masqué par
  `background_not_removed`) et moyenne alpha rapportée arrondie
  (0,414062 pour 0,4140625 exact).
- Couverture : calculs de référence (moitié sujet, smoothstep
  0,15625/0,5 aux points de bande, bord binaire), aperçu
  obligatoire/usage unique/dérives (7 variantes)/plafond 64/
  concurrence (8 threads, 1 seul gagnant), licence (allowlist,
  copyleft refusé, non vérifiée, non commerciale, poids non
  épinglés/embarqués, cloud refusé, attribution, identité bornée),
  bornes masque/paramètres (plafond pixels exact 256×64 accepté,
  256×65 refusé), clés fermées, consentement personne, gates
  d'application et leurs frontières (sujet 5 % et 95 % acceptés).
- `py_compile` OK sur les 3 fichiers ; aucun import réseau/processus.

## Critic-loop (passe adversariale)

Corrigé : ordre des gates ci-dessus ; caractères de contrôle
refusés dans le texte d'attribution (injection dans des crédits) ;
gates jugés sur fractions brutes ; registre sous verrou (concurrence
testée). Assumé/documenté : `preview_id` semi-prévisible
(compteur + préfixe du hash du masque) — acceptable pour un registre
mémoire mono-processus, à remplacer par un identifiant aléatoire si
l'aperçu devient persistant ou multi-utilisateur ; normalisation
avant bornes signifie qu'un seuil 0,0499999 devient 0,05 accepté —
cohérent aperçu/application, mais à connaître.

## Non vérifié / hors périmètre (explicite)

- **Aucun modèle réel** : ni matting, ni segmentation, ni GPU/cloud ;
  aucun poids confronté au SHA-256 déclaré (déclaration épinglée
  seulement), aucune licence réelle lue — `licence_verified` est une
  assertion de l'appelant, pas une preuve. Le choix d'un modèle
  (poids, licence des poids **et** des données d'entraînement,
  qualité cheveux/verre/voile, temporel) reste entier.
- **Aucun média réel** : masque synthétique fourni par l'appelant,
  un seul échantillon statique ; rien ne prouve que le masque vient
  de `asset_id` ni des frames déclarées, ni la cohérence temporelle
  (scintillement des bords) sur une plage vidéo.
- **Aucune approbation humaine réelle** : `preview_reviewed` est une
  assertion ; l'UI d'aperçu alpha (avant/après, damier), la carte
  d'approbation et la persistance des aperçus entre processus
  restent à construire. Le registre mémoire ne survit ni au
  redémarrage ni au multi-processus.
- Seuils et gates (1 %/95 %/80 %, avertissements) : conventions du
  prototype, à calibrer sur footage réel.
- Aucune exposition MCP, aucun branchement aux lignes 310/640 de la
  matrice (non modifiée) ; remplacement de fond (lignes 317/644) et
  flou d'arrière-plan (670) hors périmètre.

## Suite recommandée

Choisir/licencier un modèle de matting (poids + licence vérifiés
sur pièces), le brancher en processus séparé local derrière ce
contrat, prouver l'alpha sur clip réel (sujet, cheveux, temporel)
avec capture avant/après, puis seulement exposer l'outil typé via
le MCP unique, en toute dernière étape.

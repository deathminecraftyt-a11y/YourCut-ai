# Contrat tracking/masque IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/tracking_masque_sim/`
(code + tests) et ce document. Aucun commit/push, aucun `craft/` touché,
aucun modèle téléchargé, aucun outil MCP exposé (le MCP reste la
dernière étape).

Contexte catalogue 1320 : suivi automatique du sujet (#233), suivi de
masque (#304), détourage personnes/objets (#319/#320), suivi IA de sujet
et rotoscopie IA (#639/#641) sont « codés non prouvés » ou « moteur
séparé ». La piste moteur est SAM 2 (Apache-2.0 annoncé) ; ce prototype
définit **le contrat avant le moteur** : ce qu'une IA doit déclarer pour
un tracking/masque, et ce qui est refusé en bloc, avant tout branchement.
Il ne prouve rien sur SAM 2 lui-même (voir Non vérifié).

## Principe : borné, monotone, jamais « sûr » sans confiance

Schéma fermé `yourcut.tracking-mask/1` (clés inconnues ou manquantes =
refus). Aucun pixel, aucun chemin, aucune donnée personnelle : clip et
consentement sont référencés par hash SHA-256 uniquement.

| Élément | Borne |
|---|---|
| Durée du clip déclaré | entier ms dans [1, 3 600 000] |
| Frames | 1..900, `t_ms` entiers **strictement croissants**, dans [0, durée] |
| Points d'amorce (prompts) | 1..32, ≥ 1 positif, temps non décroissants, coordonnées [0, 1] |
| Masque par frame | polygone 3..128 sommets [0, 1], fermeture implicite (ne pas répéter le 1er sommet), aire ≥ 1e-8 du cadre, non auto-intersectant |
| Sommets de masque au total | ≤ 8 192 |
| Points suivis | ≤ 32/frame, ≤ 8 192 au total, `point_id` unique par frame, coordonnées [0, 1] |
| Aperçu | ≤ 24 frames, temps strictement croissants, chacun = temps d'une frame déclarée |

Le plan produit ne réémet ni masques ni points : résumé borné (comptes,
confiance min/moyenne, statut dérivé, frames à revoir) + empreinte
SHA-256 de la demande normalisée, qui lie l'aperçu à la demande exacte.
Exemple synthétique des tests (3 frames) : plan JSON de 1 236 octets.

## Confiance : la faible ne peut pas être présentée sûre

Confiance déclarée par frame et par point suivi, dans [0, 1]. Seuils du
prototype (conventions, **non calibrées** sur un moteur réel) :

- `safe` exige confiance ≥ 0,75 (frame et chaque point suivi) ;
- `uncertain` exige ≥ 0,40 ; en dessous, le statut doit être `lost`,
  avec `mask=null` et `points=[]` ;
- `lost` avec confiance ≥ 0,40 = incohérent, refusé ;
- un point suivi à confiance < 0,40 ne peut pas être présenté comme
  suivi : l'omettre ou déclarer la frame `lost` ;
- `claimed_overall_status` (optionnel) ne peut pas être meilleur que le
  pire statut de frame ; revendiquer moins bien (déclasser) est permis ;
- déclasser une frame (confiance élevée déclarée `uncertain`) est permis.

Toute violation = refus `low_confidence_presented_safe` (ou
`status_inconsistent`), jamais de correction silencieuse. NaN/±Inf
partout (confiance, coordonnées, prompts, points) = `nan_or_inf` ;
booléens là où un nombre est attendu, coordonnées hors [0, 1] et
confiances hors [0, 1] sont refusés de même.

Signal supplémentaire : un saut du centre de la boîte du masque > 0,5
du cadre entre deux frames masquées consécutives force
`review_required` + avertissement `large_mask_jump_between_frames`,
même à confiance déclarée élevée (perte/échange d'identité possible ;
un cut peut l'expliquer, donc revue, pas refus).

## Modèle épinglé, licences code ET poids

`model` obligatoire, schéma fermé :

- `model_id` borné, `version` **numérique exacte** (`2.1`, `v2.1.0`,
  `1.0-rc1`) : `latest`, `main`, `master`, `*`, `>=2.1`, `^2.1`,
  `2.x`, `sam2` = `model_unpinned` ;
- `weights_sha256` : 64 hexadécimaux (l'empreinte des poids épinglés) ;
- `code_licence` **et** `weights_licence`, deux champs distincts (la
  licence du code ne dit rien de celle des poids), chacun dans la liste
  fermée `Apache-2.0`, `MIT`, `BSD-3-Clause`, `CC0-1.0` ;
- `licence_verified` strictement `true`, `attribution` bornée
  obligatoire hors CC0-1.0 des deux côtés ;
- aucun chemin/URL accepté (clé `path` = `unknown_keys`).

L'exemple des tests (`sam2.1-hiera-large`, version `2.1`, Apache-2.0
des deux côtés) est **synthétique** : il illustre la forme attendue
pour la piste SAM 2, il ne certifie ni la licence réelle des poids
SAM 2 ni l'existence d'un hash correspondant.

## Aperçu obligatoire, application en deux temps

1. `build_tracking_mask_plan(request)` valide et produit toujours
   `status="preview_required"`, `apply_allowed=False`. L'aperçu déclaré
   doit avoir `required=true`, `show_mask=true`,
   `show_confidence=true` (la confiance faible doit être visible),
   un overlay dans un ensemble fermé, et couvrir **la première frame,
   la dernière et la frame de plus faible confiance** — impossible de
   ne montrer que les frames flatteuses. Aperçu absent/incomplet =
   `preview_required` / `preview_incomplete`.
2. `confirm_tracking_mask_preview(request, confirmation)` **revalide
   toute la demande** (un plan forgé ne suffit pas), exige
   `plan_fingerprint` exacte (demande modifiée après aperçu =
   `preview_fingerprint_mismatch`), `preview_seen=true`, la liste
   exacte et ordonnée des frames d'aperçu vues, un `reviewer_ref`
   borné et `decision="approve"` → `approved_for_apply`,
   `apply_allowed=True`. `decision="reject"` produit un refus propre
   (`rejected`, `apply_allowed=False`), pas une erreur.

## Consentement si visage signalé

Dès que `subject.contains_face=true` **ou** qu'une frame a
`face_flagged=true` (un visage de frame ne peut pas être masqué par un
`contains_face=false`), un consentement est obligatoire :
`granted=true`, `covers_face_tracking=true`,
`scope="tracking_mask"` exactement, `consent_ref_sha256` (référence
par hash, aucun nom). Absent, refusé ou d'un autre périmètre =
`face_consent_required`. Un consentement fourni sans visage est validé
en forme quand même, jamais ignoré s'il est mal formé.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.tracking_masque_sim.test_contract
# Ran 22 tests in 0.031s — OK
```

22 tests : plan sûr (aperçu requis, jamais `apply_allowed`), frames
`uncertain`/`lost` forçant la revue, bornes de seuils (0,75 accepté,
0,749 refusé ; 0,399 en `lost` accepté), confirmation approbation/rejet,
visage avec consentement, déterminisme et non-mutation de l'entrée,
saut de masque forçant la revue ; et tests négatifs : confiance faible
présentée sûre (frame, point, statut global revendiqué), incohérences
`lost`, NaN/Inf aux quatre emplacements, booléens, hors-bornes, temps
non monotone/doublon/hors durée/non entier, dépassements de comptes
(prompts, frames, points), géométrie de masque (2 sommets, dégénéré,
nœud papillon auto-intersectant, fermeture répétée), modèle non épinglé
(9 formes de version, hash court/absent, chemin), modèle non licencié
(non vérifié, poids propriétaires, code GPL, attribution absente),
aperçu absent/désactivé/sans confiance/incomplet (première frame ou
pire frame évitée)/temps hors frames, contournements de confirmation
(aperçu non vu, frames vues partielles ou booléennes, empreinte fausse,
demande modifiée après aperçu, décision inconnue), visage sans
consentement (sujet, frame masquée, accord faux, mauvais périmètre,
hash invalide), schéma fermé (schéma inconnu, clés en trop, statut non
hashable, frames vides, hash de clip invalide).

Passe critique appliquée avant livraison, failles trouvées et corrigées
avec tests : l'aire signée d'un nœud papillon s'annule → contrôle
d'auto-intersection avant l'aire ; `sam2` passait comme « version » →
version numérique exacte exigée ; `points=0` (falsy) passait comme
liste vide sur frame `lost` → type liste exigé ; `preview_frame_times`
booléens (`False == 0`) acceptés en confirmation → entiers stricts ;
masque « téléporté » à haute confiance sans signal → revue forcée.
Sonde adversariale de types (16 entrées mal typées : dicts/listes/
chaînes/huge ints/clés non-texte) : 16 refus propres avec code, aucun
crash.

## Non vérifié / hors périmètre (explicite)

- **Aucun moteur réel** : SAM 2 n'est ni téléchargé, ni chargé, ni
  exécuté ; aucune inférence, aucun GPU, aucune propagation temporelle,
  aucune précision de tracking/masque mesurée sur clip réel. Les lignes
  #233/#304/#319/#320/#639/#641 de la matrice restent à prouver côté
  moteur.
- **Licences non vérifiées juridiquement** : `licence_verified`,
  `code_licence` et `weights_licence` sont des assertions de l'appelant ;
  rien ne prouve que le hash correspond à des poids réels ni que les
  poids SAM 2 visés sont bien Apache-2.0. À brancher sur le chantier
  licence et un registre de modèles épinglés.
- **Confiance non calibrée** : les seuils 0,75/0,40 sont des conventions
  du prototype ; la sémantique d'un score SAM 2 (IoU prédit) et son
  étalonnage restent à mesurer. Un moteur qui ment sur sa confiance
  n'est rattrapé que par l'aperçu humain obligatoire.
- **Visage : signalement affirmé, pas détecté** : aucun détecteur de
  visage ici ; un visage non signalé contourne le consentement. De même
  `consent_ref_sha256` ne prouve ni l'authenticité du consentement, ni
  son lien à la personne/clip, ni son expiration ; `preview_seen` et
  `reviewer_ref` sont des assertions, pas une authentification.
- **Masque polygonal seulement** : pas de masque raster, pas d'IoU
  contre une vérité terrain, pas de feather/expansion/opacité, pas de
  conversion coordonnées normalisées ↔ pixels (crop, rotation, aspect
  du clip non traités), pas de cohérence temporelle au-delà du saut de
  boîte signalé.
- Aucune exposition MCP, aucun branchement Craft/FilmCraft/EffectCraft,
  aucune UI d'aperçu : le rendu de l'overlay et la capture de la
  décision restent à construire et à prouver sur surface réelle.

## Suite recommandée

1. Brancher un moteur séparé (piste SAM 2) derrière ce contrat : le
   moteur produit frames/confiances, le contrat refuse ou met en
   aperçu, jamais d'application directe.
2. Faire porter modèle épinglé + licences par le registre du chantier
   licence (hash vérifié contre les poids installés), pas l'appelant.
3. Calibrer les seuils de confiance sur des clips réels annotés avant
   de les figer, et décider du détecteur de visage qui alimentera
   `face_flagged`.
4. N'exposer en MCP qu'en dernière étape, derrière plan + approbation,
   comme le reste de `yourcut.*`.

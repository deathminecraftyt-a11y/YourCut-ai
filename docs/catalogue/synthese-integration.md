# Synthèse intégration A–G — ordre global, dépendances, outils cible, bloquants

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier. Aucun code
touché, aucun commit. Sources lues : `integration-a.md`, `integration-b.md`,
`integration-c.md`, `integration-d.md`, `integration-e.md`,
`integration-f.md`, `integration-g-securite.md`, `synthese-p0-p1.md`,
`decisions-nlox-v2.md` (tous dans `docs/catalogue/`).

## 1. Vagues présentes / absentes (constat, pas promesse)

| Document | Présent ? | Périmètre |
|---|---|---|
| `integration-a.md` | oui | Montage IA : transitions, keyframes, texte, vitesse |
| `integration-b.md` | oui | Couleur : scopes vidéo, LUT, match (ids 432–475) |
| `integration-c.md` | oui | Audio MCP : meters, ducking, restauration (ids 500, 521–531, 537, 551–553) |
| `integration-d.md` | oui | Effets 308 EffectCraft + motion templates |
| `integration-e.md` | oui | Export / publication / QA (193 ids : 771–830, 831–890, 891–930, 1226–1258) |
| `integration-f.md` | oui | Interface / connexion / natif (85 ids : 1026–1110) |
| `integration-g-securite.md` | oui (nom suffixé `-securite`, pas `integration-g.md`) | Sécurité : lots G0–G7 fermant les 4 P0 (deux-chemins, approbation, MLT, consentement voix) |
| `synthese-p0-p1.md` | oui | 8 P0 + 5 P1 livrés en logique pure, **aucun branché bout en bout** ; 311 tests purs relancés verts par cette synthèse |
| `decisions-nlox-v2.md` | oui | 20 décisions : 9 P0 + 11 P1, recommandation = option A partout |

Absences et écarts constatés :

- Aucune vague A–G absente. `synthese-integration.md` (ce fichier) était le
  seul manquant de la série au début de cette tâche.
- `synthese-p0-p1.md` déclare `p1-licence.md` absent ; il est **présent sur
  le disque** au moment de cette synthèse et déjà intégré par
  `decisions-nlox-v2.md` (P0-6). La synthèse P0/P1 est donc périmée sur ce
  seul point ; le reste de son verdict (rien de branché) n'est contredit par
  aucun document A–G.
- Tous les documents A–G sont des **plans** : aucun ne prouve un branchement.
  Le verdict commun, cohérent partout : moteurs et logiques pures existent,
  l'exposition IA bout en bout (plan → approbation → apply/job → relecture →
  undo, sur surface réelle) reste à faire et à prouver vague par vague.

## 2. Ordre global recommandé

Fusion de l'ordre « sécurité d'abord » de `synthese-p0-p1.md` (étapes 0–7),
des lots G0–G7 et des dépendances internes A–F. Règle déjà décidée par Nlox,
rappelée par les 7 vagues : **`yourcut.*` dans le MCP Quantum unique = toute
dernière étape**, jamais un second MCP.

### Étape 0 — Sauvegarde, décisions, gel des noms (bloque tout le reste)

1. **P0-1** : commits découpés + push du travail local (211 modifiés,
   904 non suivis à l'instantané du manifeste ; compteurs à régénérer, ils
   bougent). Sans cela, tout le catalogue n'existe que sur cette machine.
2. **P0-9** : appliquer les 7 rétrogradations + 2 renommages du compteur IA
   (23 → 16 `disponible_prouvee_ia`) avant d'ajouter le moindre outil, sinon
   chaque vague hérite d'un compteur faux.
3. **P0-7** : valider le registre canonique des outils (38 actuels, ~72 V2,
   ~103 maturité, plafond dur 120) et **geler les noms** des outils A–F
   contre lui avant codage (voir §4 : les compteurs des vagues se
   contredisent si on les additionne tels quels).
4. **G0 + G6 (première passe)** : baseline de tests datée, zones réservées,
   docs bornées à la garantie réelle (canal MCP unique) dès maintenant.

### Étape 1 — Fermer les portes d'exécution (vague G, avant tout branchement)

- **G1** confinement processus (MLT/`_proc`, trou `NaN`, drains bornés, env
  minimal) : aucun bloquant décision, parallélisable dès G0.
- **G4a → G4b/c/d → G4e** fermeture CLI/MCP Craft, puis **G5** isolation
  packaging. Bloqué par **P0-2** (= D1+D2 de G). Preuves sur **binaires
  release**, pas sur tests purs.
- Justification (synthèse P0/P1) : sans cette étape, chaque fonction branchée
  ensuite reste contournable ; la garantie « toute écriture IA approuvée »
  reste fausse pour le produit livré.

### Étape 2 — Identité, approbation unique, connexion (G2 + F5 préparé + F6)

- **G2a** vérification d'approbation authentifiée côté YourCut (sans attendre
  le serveur), puis **G2b** émission serveur Quantum + JWKS + step-up
  (chemin critique externe : lancer tôt dès P0-3/P0-8 tranchées).
- **P0-3** : une seule assertion signée (`plan_hash` + `pair_hash` /
  `output_sha256` selon le geste), un seul magasin `jti` durable — pas les
  4 mécanismes actuels. **P0-8** : pré-enregistrer le client OAuth officiel
  (débloque F5 et le provisionnement du registre voix).
- **F6** sécurité locale (coffre OS, chiffrement, import hostile) et
  **F1–F4** interface/accessibilité avancent en parallèle dès l'étape 1
  (zones disjointes, ne dépendent pas de G2) ; **F5** se prépare mais son
  activation live attend la fin de vague F.

### Étape 3 — Consentement voix v3 (G3)

Après identité compte (G2b) : **P0-4** v3 seul + ré-attestation, gate
captions alignée v3, une seule empreinte audio. Aucun clonage branché avant.
Kokoro (sans clonage) peut avancer sans attendre.

### Étape 4 — Socle jobs + aperçus (prérequis transverse C/E/templates)

Store de jobs persistant unique (P0 aperçus) remplaçant le `JobManager`
mémoire, lien **plan approuvé → job** (lot C0 de la vague C, réutilisé par
E1), aperçus avant/après réels liés au plan (`pair_hash`). Sans ce socle :
ducking/restauration (C2/C3), rendus longs (E1), templates (D) et IA média
réinventent chacun idempotence/reprise/anti-rejeu.

### Étape 5 — Branchements fonctionnels A, B, C, D (ordre interne contraint)

1. **Vague A d'abord** (après P1-1) : transitions/keyframes/texte/vitesse.
   Elle pose le shim de compatibilité d'état (`transitions`/`texts`) et
   l'encodage sans flottant des keyframes dont **D dépend explicitement**
   (D §5.4 : keyframes A avant extension aux paramètres `ec.*`).
2. **Vague B** : B0 réconcilier `color_update` (changement cassant de schéma
   et de hash de plan, à documenter) → B1 `scope_read` (lecture seule, peut
   partir tôt, dès l'étape 0/1, valeur immédiate) → B2 LUT confiné → B3
   match → B4 clôture. B1 sert de preuve à B2/B3 (mesure avant/après).
3. **Vague C** : C0 (étape 4) → C1 meters (lecture) → C2 ducking → C3
   restauration (après P1-2). C4 différé (lane SoundCraft, meters temps
   réel, stems : décisions séparées).
4. **Vague D** après A : catalogue 308 généré + classification P1/P2/P3 →
   `effect_catalog` filtré → opérations pile/params typés → pont clip→comp
   hôte + rendu templates. C'est la vague la plus lourde : le rendu réel
   (10 effets de référence, 6 templates 16:9/9:16) est sa preuve de sortie,
   pas le catalogue.

### Étape 6 — Export, QA, publication (vague E) et natif (F7/F8)

- **E0** après **P0-5** (CRF recommandé) : 7 routes `ready`, un export réel
  par route (fichier + ffprobe + QA + manifeste SHA). Aucune route n'est
  `ready` aujourd'hui (7/7 `blocked`).
- **E1** jobs persistants (étape 4) → **E2** formats par famille →
  **E3** QA avant/après (la porte, corrections réversibles, validation
  humaine 1258) → **E5** multi-versions → **E4** publication : gardes
  d'abord, plateformes ensuite, paquet préparé d'abord (**P1-10**), rien
  publié sans approbation sur le SHA exact.
- **E6** FFmpeg/licences (**P0-6**) : bloquant **distribution**, pas
  bloquant développement local ; à fermer avant tout installeur public.
- **F7/F8** natif et matériel : dépendent de machines/appareils réels et de
  P1-5/P1-6/P1-7 ; ne bloquent pas F1–F6.

### Étape 7 — Preuves finales, puis MCP Quantum unique (G7 + E7)

Rejouer oracles et suites, boucle complète réelle (preview → approbation
serveur → apply/publish → rendu borné → consentement si voix), audit
27 points, binaires release re-vérifiés, appareil réel de Nlox. **Seulement
ensuite** : branchement `yourcut.*` dans le MCP Quantum unique et retest
live. Aucune annonce publique de la garantie d'approbation avant (D7).

## 3. Dépendances (qui bloque qui)

| Dépendance | Sens | Source |
|---|---|---|
| Sauvegarde git (P0-1) | bloque la sécurité de tout le travail | decisions v2 |
| Registre outils gelé (P0-7) | bloque les noms/compteurs A–F | decisions v2, §4 ci-dessous |
| G4/G5 portes fermées | bloque la garantie de toutes les écritures IA A–E | G, synthèse P0/P1 étape 1 |
| G2a approbation vérifiée | débloque mutants G4, identité G3, écritures A–E approuvables | G §1 |
| G2b serveur Quantum | chemin critique externe ; sans lui G2 fail-closed mais fermé, G3 sans possession de compte | G §12 |
| OAuth pré-enregistré (P0-8) | débloque F5 live, P0-3, registre voix P0-4 | decisions v2, F §6 |
| Socle jobs + plan→job (C0/E1) | bloque C2/C3, E1/E4/E5, rendu templates D | C §1.2, E §4, synthèse incohérence 3 |
| Aperçus `pair_hash` | approbation éclairée B3 (optionnel), E3/E4, corrections 1254/1258 | B §3, E §4 |
| Vague A (état + keyframes) | bloque l'extension params de D ; un seul shim d'état pour A+D | D §1, §5.4 |
| B1 `scope_read` | instrument de preuve de B2/B3 | B §3 |
| Asset confiné (`asset_import`) | bloque LUT B2 et pont bundle→FFmpeg C0 | B §3 B2, C §1.2 |
| P0-5 CRF/Mbps | bloque les 7 routes E0 | E §6, decisions v2 |
| P0-6 licences/FFmpeg | bloque distribution E6, IA média, marketplace P1-11 | E §6, synthèse incohérence 4 |
| Matériel réel (F8, GPU, HDR) | bloque la preuve, pas le code ; statuts honnêtes en attendant | F §4 F8, E §5 |
| Minutes GitHub épuisées | local d'abord partout ; un run de confirmation quand elles reviennent | E §5, F §2 |

Parallélisable sans risque (zones disjointes, un propriétaire par zone) :
G1, G2a, G3 (partie moteur), G6 première passe ; F1–F4 et F6 ; B1 lecture
seule ; G4b/c/d entre eux après G4a. Sérialiser les écritures sur les
fichiers partagés (`yourcut/mcp/server.py`, `scopes.py`, `semantic.toml`,
`rules.toml`, `core/operations.py`, `core/bundle.py`) : A, B, C, D les
touchent tous — un seul agent à la fois sur chacun, compteurs d'outils
recomptés à chaque atterrissage.

## 4. Outils cible par vague (surface IA locale, avant MCP Quantum)

Convention commune : lecture = scope read sans approbation ; écriture =
plan_preview → approbation hors MCP sur le hash exact → apply/job
journalisé, undo. Aucun `command_run` brut, aucun chemin libre, aucune
publication sans approbation sur SHA.

| Vague | Nouveaux outils `yourcut.*` | Existants branchés/étendus | Delta annoncé |
|---|---|---|---|
| A | `text_update`, `clip_speed_set` (write/plan) | `transition_set`, `keyframe_set` sortent de `_NOT_WIRED` | 38 → 40 |
| B | `scope_read`, `lut_list`, `lut_compare` (read) ; `lut_apply`, `color_match_shots` (write/plan) | `color_update` étendu (B0) | +5 réels (voir écart ci-dessous) |
| C | `audio_meters_read` (read) ; `audio_ducking`, `audio_dialogue_restore` (write/plan, jobs) | `audio_mix_update`, `qa_report` inchangés | 38 → 41 |
| D | `template_catalog` (read), `template_render` (write/plan) | `effect_catalog` filtré/paginé 308, `effect_add`/`effect_update` params typés bornés | +2 |
| E | famille publication/QA du registre (7 + 3 selon P0-7, noms à geler) | `render_create` branché (E7), `job_status`/`job_cancel` | à geler P0-7 |
| F | surtout `ui_only` ; `share_link_create` (expiration obligatoire) seulement après P1-4/P1-9 | — | à geler P0-7 |
| G | aucun outil nouveau : fermeture des surfaces Craft, approbation authentifiée | — | 0 |

Écarts à corriger avant codage (constatés en croisant les documents) :

1. **Compteurs incompatibles tels quels** : A annonce 38→40, C annonce
   38→41 ; chacun suppose la base 38. En séquence réelle : 38 +2 (A) +5 (B)
   +3 (C) +2 (D) = **50 outils** avant E/F/collaboration/publication —
   compatible avec la cible V2 ~72 et le plafond 120 de P0-7, mais chaque
   vague doit recompter le compteur à son atterrissage, pas recopier le sien.
2. **B §4 dit « 4 nouveaux outils (2 read, 2 write) »** alors que B §2/§3 en
   définissent 5 nouveaux (3 read dont `lut_compare`, 2 write). Corriger B4
   ou retirer `lut_compare` de la vague — à trancher par le coordinateur.
3. **Noms à valider contre le registre P0-7** (convention
   `yourcut.<objet>[_<qualificatif>]_<verbe>`, `_plan` banni) : la plupart
   des noms A–D la suivent déjà ; `color_match_shots` (verbe + nom pluriel)
   et `audio_meters_read` sont les plus exposés à un renommage. Le plan de
   registre lui-même n'a pas été relu dans cette tâche (hors périmètre) :
   validation à faire, pas supposée.
4. Familles **collaboration (13), publication (7), marketplace** du registre
   : pas d'outils branchés tant que P1-9/P1-10/P1-11 ne sont pas tranchées
   (recommandations : `ui_only` / paquet préparé / `ui_only` d'abord).

## 5. Bloquants et décisions (par ordre de déblocage)

### Bloquants P0 (decisions-nlox-v2, recommandation = A)

| Id | Décision | Bloque |
|---|---|---|
| P0-1 | Commits découpés + push maintenant | survie de tout le travail |
| P0-2 | Helper privé hors PATH + MCP Craft retirés du livré (= G D1+D2) | G4/G5, garantie d'approbation |
| P0-3 | Assertion signée unique + hors-ligne clé d'appareil (= G D3, en partie D4) | G2, écritures A–E, jobs |
| P0-4 | Consentement voix v3 seul + ré-attestation (= G D5 ; D6 juridique séparé) | G3, clonage, gate captions |
| P0-5 | CRF, promesse Mbps retirée | E0, les 7 routes |
| P0-6 | FFmpeg épinglé + programme licence validé | E6, distribution, IA média, P1-11 |
| P0-7 | Registre canonique + 4 arbitrages | noms/compteurs de toutes les vagues |
| P0-8 | Client OAuth officiel pré-enregistré | F5 live, P0-3, P0-4 |
| P0-9 | 7 rétrogradations + 2 renommages du compteur IA | honnêteté matrice avant branchements |

### Bloquants P1 (par vague)

P1-1 vague A (adjacence stricte, `at_ms` relatif, vitesse sans ripple, texte
template seul) · P1-2 vague C (approbation plan, presets, meters d'abord) ·
P1-3 langue par défaut `system`+repli fr (F3) · P1-4 cloud/liens (F5/F6,
défaut : pas de cloud) · P1-5 signatures payantes (F7, défaut : non signés
pour tests) · P1-6 PWA-only vs natif (F7) · P1-7 matériel de preuve F8 ·
P1-8 binaires git + patch orphelin · P1-9 collaboration `ui_only` d'abord ·
P1-10 publication = paquet préparé d'abord (E4) · P1-11 marketplace
installation `ui_only` d'abord.

### Décisions de vague non couvertes par decisions-v2 (coordinateur)

- **B** : sort du `.3dl` à l'import LUT, exposition des LUT `builtin:`,
  écart compteur B4 (§4.2 ci-dessus).
- **D** : comp hôte par clip (proposé), quantification milli des paramètres
  `ec.*`, palier P2 différé en bloc.
- **E** : formats propriétaires à promettre/différer/refuser (ProRes RAW,
  CineForm, Dolby Atmos), plateformes après YouTube/TikTok/Reels, seuils QA
  bloquants vs avertissements, corrections automatiques sans validation.
- **F** : fournisseur cloud et hébergement des liens (= P1-4), relecture
  juridique droits/registre d'assets (1080).
- **G** : D7 déjà décidé de fait (rien annoncé, MCP Quantum en dernier) ;
  plafonds processus G1 = ceux de l'oracle, les changer est une décision
  produit à consigner.

### Bloquants non décisionnels (faits)

Serveur Quantum émetteur/JWKS/step-up : existence non vérifiée dans ce dépôt
(chemin critique G2b) · binaire `melt` réel, Windows/macOS réels, appareil
réel de Nlox, matériel F8/GPU/HDR : preuves impossibles sans les machines ·
arbre de travail sale et agents parallèles : re-vérifier lignes et compteurs
au début de chaque lot (G0), intégrer par lots relus, jamais de commit
global · minutes GitHub Actions épuisées : local d'abord.

## 6. Preuves exigées (règle commune, evidence-based-completion)

- Aucun statut matrice ne passe à `disponible_prouvee_ia` sur logique pure :
  bout en bout MCP réel par domaine, refus typés prouvés, undo exact,
  idempotence rejouée ; rendu/fichier réel + ffprobe/QA/manifeste pour
  D/E ; captures clair/sombre multi-tailles pour F ; binaires release pour
  G4/G5.
- Chaque lot livre : commande exacte + sortie réelle, surface exercée,
  liste explicite du non-vérifié. « Tests verts » seuls ne ferment aucun lot
  dont la surface est un binaire, un média ou un appareil.
- Preuves déjà relancées par les documents sources (pas par cette tâche) :
  311 tests purs P0/P1 verts (synthèse P0/P1) ; ducking/restauration
  8 tests OK avec mesures synthétiques (C §1.1).

## 7. Non vérifié par cette synthèse (explicite)

- Aucun code lu ligne à ligne, aucun test relancé, aucun binaire, serveur,
  média ou appareil exercé ici : synthèse documentaire des 9 fichiers
  listés en tête, rien de plus.
- `plan-registre-outils.md`, `p1-licence.md`, `qa-prouvees-ia.md` et les
  documents P0/P1 individuels n'ont pas été relus (hors périmètre assigné) :
  leurs contenus sont rapportés via `synthese-p0-p1.md` et
  `decisions-nlox-v2.md`, qui peuvent être périmés sur les compteurs
  (l'arbre bouge en parallèle).
- Les deltas d'outils du §4 sont arithmétiques à partir des plans ; le
  compteur réel du serveur MCP au moment du codage fera foi.

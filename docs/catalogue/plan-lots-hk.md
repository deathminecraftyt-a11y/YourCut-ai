# Plan lots H–K — captions/voix, IA média, collaboration et marketplace `ui_only`

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
Aucun code, aucun commit, aucun outil enregistré par ce document.

Source d'ordre : `synthese-integration-v2.md` (§0 hypothèses, §3 étapes
0–7, §5 compteurs, §6 `pair_hash`, §7 lots H–K, §8 migrations, §9 reste
honnête). Contrats relus : `p0-captions-voix.md` (job
`yourcut.p0-captions-voix/1`, runner 12 étapes, 26 tests purs),
`p1-audio.md` §3 (transcription fail-closed), `p1-ia-media.md`
(4 fonctions, 26 tests purs, licences toutes `licence_verified=False`),
`decisions-nlox-v2.md` (P0-4, P0-6, P1-4, P1-9, P1-11),
`plan-registre-outils.md` (budgets, `captions_generate`, familles
collab/marketplace). Méthode de preuve : skill
`evidence-based-completion` — aucun lot « terminé » sans sortie réelle
sur la surface que Nlox verra ; le non-vérifié est listé, pas tu.

Règle inchangée (Nlox) : **`yourcut.*` dans le MCP Quantum unique =
toute dernière étape** (étape 7 de la v2), jamais un second MCP. Tous
les lots H–K se prouvent en **local** avant ; ce plan ne branche rien
dans le MCP Quantum.

## 0. Hypothèses et décisions supposées (pas prises ici)

- Recommandations **A** de `decisions-nlox-v2.md`, comme la v2 §0 :
  P0-4 = A (consentement voix **v3 seul**, ré-attestation, gate
  captions alignée v3), P1-9 = A (collaboration `ui_only` d'abord),
  P1-11 = A (installation marketplace/plugins `ui_only`, lecture MCP
  possible), P1-4 = A (pas de cloud pour l'instant), P0-6 = A
  (programme licence/juridique, dont D6).
- Branches B écrites là où l'ordre en dépend (§7) : P1-9 = B ou
  P1-11 = B ne s'ouvrent qu'après identité + approbation signée +
  cloud/modèle de confiance, comptés **hors cœur** (v2 §5).
- Aucun nom d'outil nouveau n'est enregistré avant la sortie d'étape 0
  (règle R0, gel P0-7). Les noms ci-dessous marqués « candidat » sont
  des propositions à geler, pas des noms existants. Seuls
  `captions_generate` (à côté de `captions_get`/`captions_update`
  existants), `marketplace_item_list` et `plugin_list` figurent déjà
  au plan de registre ; voix, transcription et IA média n'y ont **pas**
  encore de nom gelé — c'est un livrable de l'étape 0, pas du
  branchement.

## 1. Carte des dépendances H–K (rapport)

| Lot | Dépend de (entrée bloquante) | Bloque | Étape v2 |
|---|---|---|---|
| H1 transcription + captions | Étape 0 (gel noms) ; étape 4 (jobs persistants, socle assets `asset_import` branché, aperçus/`pair_hash`) ; G1 confinement FFmpeg | I1 traduction (consomme l'asset captions), H burn-in | 5, parallèle A–D |
| H2 Kokoro | Étape 0 ; étape 4 (jobs/assets) ; route `qa_check(kind=loudness)` (C, étape 5) pour la mesure | Rien de bloquant pour H1/H3 ; mix final commun | 5, **sans attendre G3/étape 3** |
| H3 Pocket (clonage) | **Étape 3 close** (G3 v3, 27 cas, v1/v2 refusés partout) **et D6 validé** via P0-6 ; migration M1 | Tout clonage réel ; aucun repli | 5, après étape 3 |
| I0 licences | P0-6 (inventaire, sources officielles datées) | I1–I4, moteur par moteur | 6 (peut préparer en lecture dès l'étape 0) |
| I1 traduction captions | I0 (moteur choisi) + H1 (asset captions, ids/timecodes) | — | 6 |
| I2 B-roll | I0 + socle assets étape 4 + E3/E4 (attributions à l'export/publication) | Insertion timeline sans `licence_record` interdite | 6 |
| I3 fond IA | I0 + socle assets + aperçus `pair_hash` (étape 4) | — | 6 |
| I4 upscale | I0 + socle assets + bornes job (étape 4) | — | 6 |
| J collaboration `ui_only` | Étape 0 ; pour le **live** : P1-4 hébergement + G2b/P0-8 sessions réelles (sinon local/désactivé assumé, plan B étape 2) | F5 live ; groupe opt-in MCP éventuel | 6 (UI), live conditionnel |
| K marketplace `ui_only` | Étape 0 (gel des 2 lectures) ; P0-6 licences ; modèle de confiance (signature/sandbox) avant toute installation IA | `marketplace_item_install`/`plugin_install` côté IA : **interdits** tant que P1-11 = A | 6 |

Dépendances transverses à ne pas redécouvrir en cours de lot :

- **Socle assets (étape 4) avant H burn-in et I2/I3/I4** : tant qu'il
  n'est pas prouvé, `asset_import` est réputé non branché (v2 QA 5) et
  tout flux « fichier → moteur → timeline » est une hypothèse.
- **Jobs persistants + lien plan approuvé → job (étape 4)** : H et I
  sont des jobs longs ; pas de second gestionnaire de jobs par lot,
  pas d'idempotence mémoire.
- **Approbation signée (étapes 1–2)** : H3, I (sur `job_hash` exact),
  J live et K installation humaine vérifiée supposent l'approbation
  authentifiée ; en plan B (clé d'appareil locale), publish et
  approbation renforcée restent refusés hors-ligne — H/I locaux
  restent possibles, J live et l'étape 7 non.
- **Budget d'outils (v2 §5)** : H et I tiennent dans l'enveloppe
  maturité « audio/captions/voix/immersif/automatisation/système/
  sécurité +15 » du registre, dont la vague C consomme déjà 3. J = 0
  outil MCP d'écriture ; K ≤ 2 lectures, comptées dans l'enveloppe
  « média/métadonnées/templates/plugins/marketplace +10 ». Plafond dur
  120, cœur V2 ≤ ~72 : tout outil H/I au-delà de l'enveloppe §2
  fusionne (arguments) ou passe `ui_only`/opt-in, décidé à l'étape 0.

## 2. Enveloppe d'outils proposée à geler (étape 0)

Proposition du coordinateur à valider au gel P0-7 — pas un acquis :

| Lot | Outils MCP locaux proposés | Delta |
|---|---|---:|
| H | `captions_generate` (registre ; transcription + alignement + chunk, arguments `mode`/langue/modèle) ; candidat `voice_synthesize` (argument `engine=kokoro\|pocket`, gate consentement interne pour Pocket) ; export SRT/VTT par `export_interchange(format=srt\|vtt)` existant étendu, pas de nouvel outil | **+2** |
| I | Candidats, un par fonction **ou** fusionnés en un seul candidat `media_ai_plan_create(kind=translate\|broll\|background\|upscale)` + apply sur `job_hash` approuvé : à trancher au gel selon lisibilité IA ; enveloppe maximale | **≤ +4** |
| J | Aucun `collab_*`/`comment_*`/`share_link_*` enregistré (P1-9 = A). Présence/notifications déjà `ui_only` au registre | **0** |
| K | `marketplace_item_list(kind=plugin\|template)`, `plugin_list` (lecture seule, registre). Aucun `*_install`/`plugin_update`/`plugin_remove` côté IA | **≤ +2** (hors enveloppe H/I) |

Total H+I ≤ +6, plus C +3 = 9 sur l'enveloppe +15 : il reste une marge
pour immersif/automatisation/système/sécurité. Si le gel choisit des
outils séparés transcription/voix/captions au-delà, le dépassement se
justifie dans la même proposition par fusion ou retrait ailleurs
(v2 §5), jamais par dépassement silencieux. Chaque atterrissage de
lot **recompte le compteur réel du serveur** ; aucun delta de plan ne
fait foi.

## 3. Lot H — Captions, transcription, Kokoro, Pocket

Propriétaire : captions/voix (un seul agent par zone de fichiers ;
écritures sérialisées sur `server.py`, `scopes.py`, `semantic.toml`,
`rules.toml`, `core/operations.py`, `core/bundle.py`).

État de départ honnête : contrat + gates + 26 tests purs
(`p0-captions-voix.md`), transcription = contrat fail-closed
(`p1-audio.md` §3) avec faster-whisper réel côté `yourcut/captions/`
mais coquille SoundCraft `{enabled, language}` ; gate consentement du
contrat captions encore en **v2** alors que le lot voix livre la v3.
Rien n'est branché bout en bout, aucune synthèse/transcription/gravure
réelle prouvée par ces documents.

### H1 — Transcription + captions sans synthèse (étape 5, après étape 4)

Tâches, dans l'ordre :

1. Adaptateur faster-whisper derrière le contrat transcription
   (`TranscriptionRequest` par `asset_id` + `asset_sha256`, modèle en
   liste fermée `tiny|base|small|medium|large-v3`, `word_timestamps`
   obligatoire, local par défaut, cloud seulement si `allow_cloud`
   explicite) ; résolution `asset_id → chemin confiné` dans la couche
   job/socle assets, jamais dans le contrat ni exposée à l'IA.
2. Validation du document `yourcut.words/1` avant toute entrée en
   lane : mots monotones, probabilités bornées, ids uniques, **source
   provisoire refusée** (timings estimés ≠ transcription), clés
   `path/url/token/secret` refusées récursivement, langue/modèle
   rendus = demandés, durée cohérente avec l'asset.
3. `captions_generate` branché à côté de `captions_get`/
   `captions_update` : alignement script (ratio ≥ 0,55), chunk 2–3
   mots jamais à cheval sur phrase/virgule/pause ni finissant sur un
   mot de liaison, quantification frames, zéro chevauchement.
4. Zone sûre Shorts appliquée et QA : centre des capitales à 71,5 %
   de la hauteur, police 3,2 %, encre ≤ 68 % de la largeur **au pic du
   pop 1,06**, haut ≥ 8 %, bas ≤ 75 %, réduction de police bornée à
   −25 % puis blocage `caption_too_wide_resplit` ; **zéro warning,
   zéro chevauchement** sinon pas de burn-in.
5. ASS échappé (`{`, `}`, `\`, sauts de ligne : aucune injection de
   balise de style), burn-in FFmpeg confiné (G1 + socle assets, argv
   en liste à placeholders d'ids, jamais de chaîne shell), sortie
   réenregistrée comme asset avec provenance `derived_from`.
6. Produits dérivés : cues/SRT/VTT assainis (le texte transcrit est
   une donnée, jamais du balisage), recherche accent-insensible,
   `low_confidence_words`, `cut_plan(word_ids)` en plan approuvable —
   pas d'outil supplémentaire sans passer le gel (§2).

**Sortie H1 (preuves, pas tests purs)** : média réel FR (voix
téléphone ou Short réel) transcrit avec le modèle annoncé ; captions
gravées **visibles** sur frames extraites de la vidéo produite
(captures jointes au rapport) ; QA zone sûre zéro warning sur cette
piste ; SRT/VTT relus et concordants avec les timecodes ; refus typés
démontrés (source provisoire, asset d'un autre projet, caption trop
large non re-découpée) ; idempotence rejouée (même clé = même job,
y compris après redémarrage du serveur, étape 4). Si un repli
timings estimés existe quelque part, il est étiqueté comme tel dans
l'UI et le rapport — jamais présenté comme transcription.

### H2 — Voix Kokoro, sans clonage (étape 5, dès étape 4, sans attendre G3)

1. Catalogue fermé de voix prédéfinies (`ff_siwis`, `af_heart`,
   `am_michael`, `am_adam` selon le contrat) ; tout champ de clonage
   (`voice_profile_id`, `reference_asset_id`,
   `reference_audio_sha256`, `consent`) refusé
   (`cloning_forbidden`) : structurellement impossible, pas
   seulement déconseillé.
2. `ai_disclosure: true` obligatoire dès qu'une voix synthétique est
   produite ; texte ≤ 10 000 caractères sans caractères de contrôle,
   `text` xor `script_asset_id`, ids d'assets seulement.
3. QA voix fail-closed : **−16 LUFS ±1, true peak ≤ −1 dBTP** ;
   mesure absente = échec (`loudness_unmeasurable`), jamais passage
   silencieux ; mesure via `qa_check(kind=loudness)` (route unique,
   v2 étape 5 C), normalisation = écriture bornée séparée.
4. Mix final : ducking + loudnorm 2 passes mesuré, **−14 LUFS ±1,
   TP ≤ −1 dBTP**, verdict exposant `gain_needed_db`/
   `limiter_required` (pas un simple gain qui écrêterait).

**Sortie H2** : synthèse réelle FR écoutée par un humain (rapport
d'écoute daté : intelligibilité, artefacts, rythme) ; mesures LUFS/TP
avant/après jointes (sortie de l'outil de mesure, pas valeurs
recopiées) ; refus démontrés (job Kokoro avec champ de clonage,
`ai_disclosure` absent, mesure impossible) ; divulgation IA présente
dans le livrable. Les 26 tests purs du contrat sont un indice, pas
la preuve.

### H3 — Clonage Pocket (étape 5, seulement après étape 3 + D6)

Entrée bloquante double, sans raccourci :

- **Étape 3 close** : consentement **v3 seul** (P0-4 = A),
  ré-attestation des voix existantes (migration M1, §6), gate
  captions alignée v3 y compris **empreinte audio unique** (le
  SHA-256 brut côté captions et l'empreinte du lot voix convergent en
  une seule définition), 27 cas G3 verts contre `engines/voice`,
  v1/v2 refusés partout y compris gate captions.
- **D6 validé** : texte juridique du consentement (déclaration,
  RGPD/droit à la voix) validé dans le programme P0-6. D6 bloque
  l'**usage réel**, pas le code : code prouvé + D6 non validé =
  clonage réel maintenu fermé, écrit tel quel.

Tâches : mise à jour du contrat captions v2 → v3 (partie du lot, pas
un préalable implicite) ; vérification **cryptographique** par
`engines/voice/consent.py` avant synthèse (le `consent_gate` du
contrat vérifie forme et portée, il ne remplace pas la signature) ;
portée exacte (profil, empreinte de **cet** enregistrement, langue,
finalité, commercial), fenêtre de validité, révocations fraîches,
3 attestations ; zéro audio et **aucun repli silencieux** vers une
autre voix si refus ; provenance sans donnée personnelle.

**Sortie H3** : clonage réel consenti de bout en bout (synthèse +
écoute humaine + mesures LUFS + divulgation) **et** refus prouvés un
par un : expiré, révoqué, hors portée langue/finalité/commercial,
v1/v2 présentés à la gate captions, empreinte ne correspondant pas à
l'enregistrement. Un seul refus non démontré = lot non fermé.

## 4. Lot I — IA média et licences (étape 6)

Propriétaire : IA média. Après E3/E7 local ou en parallèle borné
(v2 §7) ; I0 peut préparer en lecture dès l'étape 0, aucun
téléchargement avant.

État de départ honnête : contrat + plans seulement, 26 tests purs,
**toutes licences `licence_verified=False` ⇒ exécution bloquée par
design** (`execution_blocked`). Aucun moteur branché, aucun outil MCP
exposé, rien prouvé sur un vrai média.

Règles communes (imposées par le contrat, à conserver au branchement) :
moteurs séparés jamais liés (copyleft = processus séparé installé par
l'utilisateur, jamais importé/embarqué/copié) ; **code et poids = deux
licences** déclarées et validées séparément ; cloud = BYOK +
consentement par job avec `data_sent` exact ; approbation humaine sur
`job_hash` exact, aucun chemin/URL/secret dans un plan, `asset_id`
seulement ; provenance de sortie obligatoire ; modes de distribution
et classes de licence fermés, licence inconnue = erreur.

### I0 — Licences d'abord (bloque I1–I4, moteur par moteur)

1. Revérifier chaque licence sur la **source officielle**, dater la
   vérification, passer `licence_verified=True` moteur par moteur —
   **un seul moteur par fonction d'abord** (suggestion du contrat :
   Argos ou OPUS-MT fr↔en, Pexels, rembg, Real-ESRGAN). Les pistes
   actuelles (Argos MIT/modèles à revérifier, OPUS-MT par paire,
   Pexels stock, rembg/U2Net, Real-ESRGAN BSD-3/poids par modèle)
   sont **non revérifiées** : ce plan ne les déclare pas libres.
2. **NLLB écarté par défaut** : poids CC-BY-NC contre des vidéos
   monétisées (YourCut autorise la monétisation) ; idem média B-roll
   CC-BY-NC. Toute exception = décision explicite de Nlox consignée,
   pas un réglage du lot.
3. Restrictions affichées **avant** téléchargement (Open RAIL-M,
   CC-BY) et attributions à l'export ; aucun moteur
   embarqué/téléchargé au premier lancement avant I0 pour ce moteur
   (P0-6). LibreTranslate (AGPL) = processus séparé auto-hébergé
   uniquement, si retenu.

**Sortie I0 (par moteur)** : fiche licence datée avec source
officielle citée (URL + date de lecture), licences code **et** poids
séparées, mode de distribution, restrictions UI ; moteur sans fiche =
reste `licence_verified=False` et bloqué, dit tel quel. I0 n'est pas
« global » : chaque fonction démarre quand **son** moteur est vérifié.

### I1–I4 — Une fonction, un vrai média, puis seulement élargir

Exécuteurs en processus séparé (patron captions/engines : binaire/
modèle résolu hors plan, timeout, annulation coopérative étape 4),
approbation sur `job_hash` exact, aperçu avant/après (`pair_hash`,
v2 §6 : obligatoire pour fond/upscale/B-roll inséré, effet visuel),
sortie en `asset_id` + provenance, jamais de chemin exposé.

- **I1 Traduction captions** (après H1) : consomme l'asset captions,
  rend **mêmes ids et mêmes timecodes**, texte traduit seul ;
  segments > 25 caractères/seconde signalés en avertissement avant
  approbation. Preuve : piste FR réelle traduite fr↔en relue segment
  par segment, avertissements montrés, timecodes inchangés vérifiés
  par diff.
- **I2 B-roll** : slots non chevauchants ; `licence_record` (source +
  licence classée + attribution si CC-BY) exigé **au choix du média,
  avant insertion** ; attributions CC-BY présentes à l'export
  (description/paquet E4). Preuve : média réel inséré avec son
  `licence_record`, export montrant l'attribution, refus démontré
  d'un média sans record ou CC-BY-NC.
- **I3 Fond IA** : modes fermés `remove` (alpha, aucun fond inventé),
  `replace` (fond en `background_asset_id`), `generate` (prompt
  ≤ 500 caractères, **`seed` obligatoire** = reproductible donc
  approuvable). Preuve : avant/après réels (`pair_hash` dans
  l'assertion), seed rejouée = même sortie ou écart expliqué,
  restrictions du modèle affichées avant téléchargement.
- **I4 Upscale** : facteurs fermés ×1,5/×2/×4, dimensions paires,
  plafond 7680 px de côté, pas de facteur libre. Preuve : média réel
  upscalé, dimensions/ffprobe joints, avant/après, job borné
  (timeout/annulation démontrés), refus d'un facteur hors liste.

**Sortie lot I** : par fonction, un vrai média de bout en bout
(plan → approbation `job_hash` → aperçu `pair_hash` → apply →
relecture → undo exact), licences affichées UI au téléchargement et
à l'export (captures), compteur d'outils recompté (§2). Sans I0 pour
une fonction, elle reste un contrat — pas « presque branchée ».

## 5. Lots J/K — `ui_only` assumés (étape 6)

### Lot J — Collaboration `ui_only` (propriétaire : interface/connexion)

P1-9 = A : **construire l'interface, pas les 13 outils MCP**
(`collab_*`/`comment_*`/`share_link_*` du registre). Présence,
commentaires, rôles, verrous, revues et liens partagés en UI
d'abord ; aucun de ces noms enregistré côté MCP, compteur cœur
inchangé. Le lien partagé UI exige quand même, pour être **live** :
hébergement tranché (P1-4) + sessions réelles (G2b + P0-8) — c'est
aussi la condition F5 live (P0-8 + G2b + P1-4, v2 QA 8). En plan B
(pas de G2b, P1-4 = A) : collaboration locale/désactivée **assumée et
visible dans l'UI**, pas un bouton qui échoue en silence.

`share_link_create` côté MCP : P1-9 n'est pas un bloquant technique,
c'est la décision de politique (v2 §4). Si P1-9 = B un jour : groupe
opt-in hors cœur avec `share_link_list`/`share_link_revoke`,
expiration obligatoire, scope renforcé rôles/liens, seulement après
identité + approbation signée + cloud tranchés.

**Sortie J** : parcours UI **2 appareils réels** (invitation, rôle
viewer/editor, commentaire ancré, verrou, revue) ; révocation =
accès refusé **sans oracle** (pas de différence observable entre
« révoqué » et « inexistant » pour un tiers) ; projets locaux intacts
après révocation ; captures clair/sombre téléphone/tablette/bureau.
Sans hébergement/sessions, la sortie honnête est « UI construite,
live fermé » — pas « collaboration fonctionnelle ».

### Lot K — Marketplace/plugins `ui_only` (propriétaire : interface/licences)

P1-11 = A : lecture possible (`marketplace_item_list`/`plugin_list`
si gelés à l'étape 0, §2), **installation par l'humain en UI
uniquement**. Aucun `marketplace_item_install`/`plugin_install` côté
IA avant modèle de confiance plugins : signature, sandbox, licences
vérifiées (P0-6). Le lot construit : catalogue UI, affichage
licences/restrictions avant installation, installation humaine
vérifiée (hash/signature), désinstallation propre (fichiers et
réglages retirés, projet intact), refus d'un artefact non signé ou
altéré.

**Sortie K** : plugin/template réel installé par UI puis utilisé dans
un projet réel ; refus démontré d'un artefact non signé/altéré
(message et journal joints) ; désinstallation prouvée par listing
avant/après ; licences affichées (captures). Si P1-11 = B un jour :
groupe opt-in hors cœur, approbation renforcée, seulement après
signature + sandbox + licences — jamais avant.

## 6. Migrations et rollback H–K

| Lot | Migration | Rollback |
|---|---|---|
| M1 (étape 3, avant H3) | Ré-attestation voix v2→v3, gate captions alignée v3, empreinte audio unique | v2 reste refusée pour tout nouveau clonage ; voix non ré-attestées = clonage fermé, Kokoro (H2) inchangé ; pas de retour v2 silencieux |
| H1 | Lane transcription SoundCraft : coquille `{enabled, language}` → `TranscriptionSettings` typé ; documents `yourcut.words/1` existants relus | Ancienne coquille relue sans perte ou refus typé ; lane désactivée = refus typé, pas silence ; jamais conversion silencieuse |
| I0 | Registre moteurs : `licence_verified` False→True moteur par moteur, daté | Retour à False = exécution re-bloquée (`execution_blocked`) sans casser les assets déjà produits (provenance conservée) |
| J | Rôles/liens UI : aucun format MCP à migrer tant que `ui_only` | Révocation totale = retour local ; projets locaux intacts (preuve J) |
| K | Catalogue/installations UI : manifeste hash/signature par artefact | Désinstallation propre prouvée ; artefact refusé ne laisse aucun fichier partiel |

M2 (store jobs, étape 4) et M5 (renommages registre, étape 0) sont
des prérequis H–K, détaillés dans la v2 §8 ; ils ne se refont pas
dans ces lots.

## 7. Ordre d'exécution et parallélismes

1. **Étape 0** : gel des noms H/I/J/K (§2) + arbitrages P0-7 ; avant
   la sortie, lecture/prototype seulement (R0) — I0 peut relire des
   licences, rien ne se télécharge, rien ne s'enregistre.
2. **Étapes 1–2** : portes d'exécution et approbation ; H/I/J/K ne
   codent pas de surface qui suppose l'approbation authentifiée avant
   `test_agent_loop` vert (v2 §2). Plan B connu tôt : J live fermé,
   dit à Nlox dès l'étape 2, pas découvert à l'étape 6.
3. **Étape 3** : G3 v3 + D6 (bloque H3 seulement ; H1/H2 n'attendent
   pas).
4. **Étape 4** : jobs persistants, socle assets, aperçus — prérequis
   H1 burn-in, H2/H3 jobs, I2/I3/I4.
5. **Étape 5** : H1 et H2 en parallèle de A–D (zones disjointes),
   H3 après étape 3 ; mesure loudness via la route C
   `qa_check(kind=loudness)`.
6. **Étape 6** : I0→I1–I4 (une fonction à la fois), J/K UI ; F5 live
   seulement si P0-8 + G2b + P1-4 ; E7 local prouvé avant l'étape 7
   (les exports H/I passent par cette route, pas une parallèle).
7. **Étape 7** : preuves finales rejouées (oracles, boucle complète
   réelle avec consentement si voix, appareil réel de Nlox), puis
   seulement `yourcut.*` dans le MCP Quantum unique. Si G2b n'existe
   toujours pas, l'étape 7 ne se ferme pas et H–K restent locaux,
   dits tels quels.

## 8. Critères de sortie communs et preuves à archiver

Chaque sous-lot (H1, H2, H3, I0 par moteur, I1–I4, J, K) se ferme
sur le même gabarit, archivé daté avec le rapport du lot :

- **Surface réelle** : média/appareil/UI que Nlox verra (frames
  extraites, captures clair/sombre multi-écrans, écoute humaine
  datée, mesures jointes). Tests purs verts = indice, jamais preuve
  de fermeture (skill `evidence-based-completion`).
- **Bout en bout local** : plan → approbation (hash exact,
  `pair_hash` quand l'effet est visuel, v2 §6) → apply/job →
  relecture → **undo exact** ; idempotence rejouée ; refus typés
  démontrés un par un (pas seulement codés).
- **Compteur recompté** sur le serveur réel à l'atterrissage et
  comparé à l'enveloppe §2 ; écart = fusion/retrait dans la même
  proposition ou lot non fermé.
- **Licences/provenance** : fiche datée (I), `licence_record` (I2),
  consentement v3 + D6 (H3), divulgation IA (H2/H3) — affichées là où
  l'utilisateur les voit, captures jointes.
- **Non-vérifié explicite** : ce qui n'a pas pu l'être (appareil,
  session connectée, service tiers, qualité perceptuelle) est listé
  dans le rapport du lot ; un lot « vert » sans sa surface est un lot
  non fermé, écrit comme tel.
- **Reste honnête** (v2 §9) : qualité transcription FR réelle,
  écoute voix, rendu pop captions = QA humaine/appareil ; toute
  fonction I sans I0 et tout moteur supplémentaire après le premier
  prouvé restent hors promesse ; opt-in MCP J et installation IA K
  hors surface tant que P1-9/P1-11 = A.

## 9. Critic-loop — ce qui peut échouer chez Nlox

- **H3 ouvert trop tôt** : gate captions restée v2 ou D6 « en cours »
  et clonage branché quand même. Parade : entrée double §3 H3,
  refus v1/v2 démontrés à la gate captions elle-même, pas seulement
  côté voix.
- **Licence NC glissée dans I** (poids NLLB, B-roll CC-BY-NC, modèle
  par paire OPUS-MT) sur des vidéos monétisées. Parade : I0 code/poids
  séparés, daté, par moteur ; inconnu = bloqué.
- **Compteur qui déborde en silence** : transcription + voix +
  captions + 4 outils I + lectures K « petits outils en plus ».
  Parade : enveloppe §2 gelée à l'étape 0, recompte réel à chaque
  atterrissage.
- **J/K présentés comme fonctionnels** alors que live/installation IA
  sont fermés. Parade : sorties honnêtes §5, état visible dans l'UI,
  aucun nom MCP enregistré pour simuler la surface.
- **Preuve en tests purs** : 26 + 26 tests des contrats H/I ne
  prouvent ni une voix écoutable, ni une caption lisible, ni un
  upscale propre. Parade : gabarit §8, surface réelle ou lot ouvert.
- **G2b absent découvert tard** : J live et étape 7 fermés. Parade :
  plan B annoncé dès l'étape 2 avec ce qu'il donne (H/I locaux) et ne
  donne pas (J live, MCP Quantum).

## 10. Non vérifié par ce plan (explicite)

Lecture documentaire croisée uniquement : aucun code relu ligne à
ligne, aucun test relancé, aucun moteur/modèle/média/appareil exercé,
aucune licence revérifiée sur source officielle (I0 reste à faire),
aucun nom d'outil gelé ou enregistré, aucune décision P0/P1 prise.
Les compteurs (outils, tests, fichiers) bougent en parallèle :
re-vérifier au début de chaque lot (G0, v2 §11). Les enveloppes §2
sont des propositions pour le gel d'étape 0, pas des arbitrages.

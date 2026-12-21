# Synthèse P0/P1 catalogue — livrés, branchés ou non, reste exact, ordre d'intégration

Date : 2026-12-21 (~15:53 CET). Périmètre lu : les 8 `p0-*.md` et les
5 `p1-*.md` présents dans `docs/catalogue/`. Aucun commit, aucun
déploiement, aucune modification hors de ce document.

## Verdict en une phrase

**13 chantiers livrés en logique pure/contrat testé, aucun branché de
bout en bout dans le produit.** Ce qui existe déjà dans le produit est
partiel et, pour plusieurs P0, encore contournable ou mort faute de
câblage. Rien ici ne permet de déclarer un P0 « fermé » ni une fonction
P1 « disponible » : les preuves sont des tests purs, pas des binaires,
des médias réels, un serveur ou un appareil.

⚠️ **`p1-licence.md` est absent** à l'heure de cette synthèse. Du code
`yourcut/catalogue/p1_licence/` existe et bougeait encore
(14:49–14:52 CET) : chantier en cours, **non compté, non synthétisé**
ici. Il faudra relire son document quand il paraîtra — d'autant qu'il
conditionne l'installeur FFmpeg (P0 export §7) et les licences IA média.

## Preuve relancée pour cette synthèse

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.p0_approbation.test_approval \
  yourcut.catalogue.p0_mcp.test_policy \
  yourcut.catalogue.p0_mlt.test_policy \
  yourcut.catalogue.p0_voix.test_consentement \
  yourcut.catalogue.p0_apercus.tests.test_p0_apercus_jobs \
  yourcut.catalogue.p0_captions_voix.test_pipeline \
  yourcut.catalogue.p0_export.test_p0_export \
  yourcut.catalogue.p0_templates.test_contract \
  yourcut.catalogue.p1_audio.tests.test_p1_audio \
  yourcut.catalogue.p1_connexion.tests.test_revocation \
  yourcut.catalogue.p1_connexion.tests.test_approbation \
  yourcut.catalogue.p1_connexion.tests.test_appairage_qr \
  yourcut.catalogue.p1_couleur.test_couleur \
  yourcut.catalogue.p1_ia_media.tests.test_p1_ia_media \
  yourcut.catalogue.p1_interface.tests.test_p1_interface
# Ran 311 tests in 14.388s — OK
```

184 tests P0 + 127 tests P1 = **311 verts**. Trois documents ne
donnaient pas leur compte ; mesuré au loader : templates **22**,
couleur **32**, interface **14**. Tous les autres comptes annoncés
dans les documents correspondent.

## Tableau par chantier

« Branché » = le livrable catalogue est consommé par le produit réel
(moteur, MCP, UI, serveur). « Préexistant partiel » = du code produit
existe déjà, mais ce n'est pas le branchement du contrat livré.

### P0 (8)

| Chantier | Livré | Tests | Branché ? |
|---|---|---|---|
| Approbation/auth (`p0-approbation-auth.md`) | Contrat d'assertion signée serveur Quantum (Ed25519/JWKS, `sub`/`sid`, step-up, `jti` usage unique) + vérificateur pur `p0_approbation/` | 16 | **Non.** Préexistant : preuve HMAC dans `mcp/write_path.py`/`export/publish.py`, référencée **que par les tests** ; `agent_loop` sans clé ⇒ chemin réel mort en `approval_unverified` ; identité encore déclarative (`approver_id` libre, `getpass.getuser()` spoofable via `LOGNAME`), boîte locale non signée, révocation déclarative, jeton export en clair au journal |
| Deux chemins MCP (`p0-deux-chemins-mcp.md`) | Audit prouvé des portes CLI/MCP Craft + politique pure `p0_mcp/policy.py` (surface IA unique, brut interdit en livré, audit packaging) | 24 | **Non.** Préexistant : brut des MCP internes désactivé par défaut (opt-in env `YOURCUT_CRAFT_RAW_COMMANDS=1`), mais les 3 CLI livrées (`exec`/`run`/`script`/`mcp` à id libre) et les outils typés mutants contournent toujours scope + plan + approbation. La garantie « toute écriture IA approuvée » est fausse pour le produit livré, vraie pour le seul canal MCP unique |
| MLT/processus (`p0-mlt-processus.md`) | Politique pure `p0_mlt/` (asset_id/registre, allowlist média, env minimal, limites processus, drain borné) | 35 | **Non** (`engines/` non touché). Préexistant réel : confinement ressources MLT, XML fermé, env melt en allowlist, lanceur borné `_proc` pour ffmpeg/scènes/etc. Trous ouverts : `melt` hors lanceur borné (sortie non plafonnée, pas de kill de groupe, fichier non surveillé), timeout sans plafond et **`NaN` désactive timeout et plafonds dans `_proc`** (vérifié par exécution), plafonds après `communicate()` (craft_adapter, previews), env parent complet vers le coffre système, extension MLT en denylist |
| Consentement voix (`p0-consentement-voix.md`) | Schéma v3 signé `p0_voix/` : liaison compte Quantum `qacct_…`, registre de clés par compte, portée/expiration 366 j, révocation signée, empreinte audio définie (domaine séparé) | 27 | **Non** (`engines/voice/` non touché). Préexistant : v2 signé Ed25519/HMAC dans le moteur, mais sans identité compte (rejeu inter-comptes), empreinte non définie, révocation par listes hôte non authentifiée |
| Aperçus + jobs (`p0-apercus-jobs.md`) | Contrat paire avant/après liée au plan (`pair_hash`, blocs image MCP) + store de jobs persistants (idempotence durable, reprise, bail) `p0_apercus/` | 19 | **Non.** Produit actuel : aperçus = références seulement, jamais d'image renvoyée à l'IA ; jobs MCP en mémoire, perdus au redémarrage |
| Captions + voix (`p0-captions-voix.md`) | Contrat de job + gates (consentement avant synthèse, zone sûre Shorts, QA LUFS −16/−14, plan runner 12 étapes) `p0_captions_voix/` | 26 | **Non.** Moteurs préexistants (faster-whisper, Kokoro/Pocket, ffmpeg ducking/loudnorm) non branchés à ce contrat ; aucune synthèse/transcription/gravure réelle exécutée dans le lot |
| Export pipeline (`p0-export-pipeline.md`) | Contrat unique preset→moteur→QA→manifeste SHA + porte licence FFmpeg installeur `p0_export/` ; table des 7 routes | 15 | **Non, et aucune route n'est `ready`** : 7/7 `blocked` (fps séquence vs 30 figé, débit Mbps promis vs CRF livré, presets moteur TikTok/Reels/ProRes/aperçu absents, presets QA absents 6/7, `render_create` refusé comme non branché, FFmpeg absent de `packaging/` ⇒ dépendance système non déclarée) |
| Templates (`p0-templates.md`) | Contrat de rendu des 6 templates Quantum (demande bornée, fingerprint, plan QA frame, ressorts) `p0_templates/` | 22 | **Non.** Préexistant : 6 JSON validés + catalogue UI branché, mais aucun moteur ne les consomme, aucune frame/vidéo produite |

### P1 (5 présents + 1 absent)

| Chantier | Livré | Tests | Branché ? |
|---|---|---|---|
| Audio (`p1-audio.md`) | DSP de référence pur `p1_audio/` : sidechain sur signal réel (duck/compress/gate), restauration dialogue 7 étages, contrat transcription fail-closed + cues/SRT/VTT/plan de coupe | 26 | **Non.** Préexistant : ducking par plages de clips (faux sur clip silencieux), faster-whisper réel côté captions ; restauration = rien, transcription SoundCraft = coquille `{enabled, language}`. DSP Python non temps réel : portage Rust = production |
| Connexion (`p1-connexion.md`) | Contrats purs `p1_connexion/` : révocation serveur fail-closed + file hors-ligne + epoch, pont d'approbation appareil (scope ≠ approbation, timeout = refus), appairage QR sans secret | 29 (11+9+9) | **Non.** Aucun transport, jeton, coffre OS, signature d'appareil ni serveur déployé dans ce lot ; `quantum-mcp` reste à prouver dans son dépôt |
| Couleur (`p1-couleur.md`) | Contrat `p1_couleur/` : descripteur OCIO fermé + `config_hash`, préréglage ACES 1.3/2.0, plan pipeline ordonné + `plan_hash`, scopes à point de mesure obligatoire, qualifier/matte | 32 | **Non.** Aucun `craft/` touché, aucune lecture `.ocio`, aucun rendu ; s'appuie sur les calculs préexistants agent_053/054 sans les brancher |
| IA média (`p1-ia-media.md`) | Contrats/plans `p1_ia_media/` : traduction captions, B-roll, fond IA, upscale ; moteurs séparés, code/poids = 2 licences, cloud BYOK + consentement, provenance obligatoire | 26 | **Non, exécution bloquée par design** : toutes les licences `licence_verified=False` (pistes non revérifiées) ⇒ aucun moteur embarquable/téléchargeable ; aucun outil MCP exposé, aucun vrai média |
| Interface (`p1-interface.md`) | Plan de correction prouvé pixel + gate pur `p1_interface/` (Δ luminance ≥ 30, ≥ 40 % pixels clairs, aller-retour, tokens AA, identité) | 14 | **Non** (aucun `craft/`/`web/` touché). État mesuré : Montage clair **cassé** (Δ +5,4, 2,2 % pixels clairs malgré `light` persisté — deux sources de vérité pref/store), Effets/Audio clairs OK ; FR jamais prouvé actif (Audio sans catalogue fr) ; identité amont visible (versions/liens/`.fcproj`). Un correctif thème non commité circule, non prouvé pixel |
| Licence (`p1-licence.md`) | ⚠️ **Document absent** ; code `p1_licence/` en cours d'écriture au moment de la synthèse | non comptés | **Inconnu / en cours** — à resynthétiser à parution |

## Incohérences entre lots à trancher avant branchement

1. **Consentement v2 contre v3.** `p0-captions-voix` n'accepte que
   `yourcut.voice-consent/2` ; `p0-consentement-voix` livre la v3 et
   refuse v1/v2. Brancher les deux tels quels = clonage impossible ou
   double schéma. Décision recommandée par le lot voix : v3 seul,
   ré-attestation, et mettre la gate captions à jour (y compris
   l'empreinte : SHA-256 brut côté captions contre empreinte à
   domaine séparé côté v3 — un seul calcul doit survivre).
2. **Quatre approbations, un seul geste humain.** Assertion serveur
   (P0 approbation), pont appareil (P1 connexion, sans preuve crypto),
   nonce d'aperçu en mémoire (P0 aperçus), approbation publish sur
   `output_sha256` (P0 export). Il faut **une** assertion signée
   portant `plan_hash` (+ `pair_hash`/`output_sha256` selon le geste)
   et **un** magasin `jti` durable partagé — pas quatre registres
   anti-rejeu, dont un en mémoire.
3. **Un seul store de jobs.** Aperçus, captions/voix, export, IA média
   et transcription ont chacun leur machine à états ; le store
   persistant P0 aperçus doit devenir le socle commun, sinon chaque
   branchement réinvente idempotence/reprise.
4. **Licences en chaîne.** Export (FFmpeg GPL épinglé + sources),
   IA média (licences non vérifiées), P1 licence (absent) : aucune
   distribution ni aucun téléchargement de moteur avant que ces trois
   se rejoignent, textes et sources dans l'installeur.
5. **Hash partout, même sémantique.** `plan_hash` (MCP, couleur),
   `pair_hash`, `job_hash` (IA média), `config_hash` (OCIO),
   fingerprint (templates) : tous doivent être couverts par
   l'approbation du geste exact, sinon on approuve un plan et on en
   exécute un autre.

## Reste exact, par chantier

- **Approbation/auth** : émission serveur Quantum après session
  authentifiée (+ step-up publish/enhanced, WebAuthn), vérification
  Ed25519/JWKS épinglé avec rotation, magasin `jti` durable partagé,
  retrait de `mint_approval_proof` du code accessible à l'agent,
  câblage `agent_loop`, boîte locale signée ou remplacée, abandon de
  `getpass.getuser()` comme identité, révocation/rejet signés,
  journal sans jeton ; tests d'acceptation sur les vrais
  `write_path.approve`/`publish.approve` (redémarrage, rotation,
  session révoquée, horloge décalée). Mode local hors-ligne à
  étiqueter (clé d'appareil) ou refus publish/enhanced.
- **Deux chemins MCP** : profil compilé fail-closed dans les 3 crates
  automation + CLI (gate central id + clés de paramètres, batch
  pré-validé), retrait du brut et de l'opt-in env des binaires
  livrés, outils typés mutants au même régime ou retirés, gate du
  canal GUI côté app, packaging (helper privé hors PATH, manifeste
  audité en CI), docs bornées au canal MCP unique ; preuves sur
  **binaires release** + non-régression du chemin A. Décisions :
  CLI humaine typée publique ou tout en helper privé ; MCP internes
  Craft retirés ou profil restreint.
- **MLT/processus** : `melt` (probe + rendu) via `run_bounded` avec
  surveillance du fichier de sortie ; validation timeout/caps dans
  `_proc` (ferme le trou `NaN`) et plafond 3600 s partout ;
  `env_extra` en allowlist ; `HOME`/`TMPDIR` de melt confinés au job,
  `PATH` expurgé ; drain borné en streaming pour craft_adapter,
  previews, coffre système (+ env minimal du coffre) ;
  `-protocol_whitelist file` au probe previews ; à terme interface
  MLT en `asset_id` + registre, en attendant allowlist média + probe
  anti-playlist/concat ; contrat TOCTOU/hardlinks (racine de job non
  inscriptible par l'entrée) ; preuves sur binaire `melt` réel et
  Windows/macOS réels.
- **Consentement voix** : consommation v3 par le moteur Pocket
  (`analyser_document` + `autoriser` avant synthèse, empreinte
  recalculée, compte de session), extraction du crypto Ed25519
  partagé (doublon actuel assumé), provisionnement du registre après
  authentification Quantum réelle + fraîcheur maximale des
  révocations, parcours UI de collecte/renouvellement, retrait de
  `signed_name`, sort de v2 tranché ; valeur juridique/RGPD à valider
  séparément.
- **Aperçus + jobs** : rendu réel avant/après (FFmpeg/Craft) au même
  instant, émission des blocs image par le serveur MCP, remplacement
  du `JobManager` mémoire par le store persistant, persistance du
  registre anti-rejeu, concurrence multi-processus (verrou fichier si
  le modèle change), rétention/purge ; preuve avec un vrai client MCP
  vision et sur appareil.
- **Captions + voix** : branchement hôte des moteurs (synthèse,
  faster-whisper, burn-in ASS, ducking/loudnorm mesuré), appel de la
  vérification crypto du consentement à l'étape gate, alignement
  v2→v3 (voir incohérence 1) ; preuve bout en bout sur médias réels,
  rendu visuel des captions gravées, écoute voix.
- **Export** : décision Nlox débit Mbps contre CRF (un seul écrit) ;
  `sequence_fps` borné dans le moteur ; presets moteur
  TikTok/Reels/ProRes/aperçu-scale ; presets QA versionnés 6 routes,
  fps QA = séquence ; branchement `render_create` (job + `plan_hash`) ;
  packaging FFmpeg épinglé par plateforme (version + SHA binaire et
  sources, licences/notices) ou dépendance système déclarée avec
  repli honnête ; critère de sortie : 7 routes `ready`, un export
  réel par route avec QA + manifeste vérifiés.
- **Templates** : traduction des 6 JSON en compositions Effets
  (layouts par format, zones sûres, tokens bleu royal, keyframes
  depuis `spring_progress`), résolution `asset_id` côté hôte, rendu
  3 formats via le gate deux-chemins (jamais `exec` brut), extraction
  des frames QA et mesures réelles ; catégories absentes (stat,
  étapes, avant/après, carte, karaoké, hook) hors lot.
- **Audio** : portage Rust SoundCraft (bus de clé, processeurs,
  chaîne dialogue, bus aux VST3/CLAP/AU, UI Quantum, lane
  transcription), adaptateur faster-whisper derrière le protocole,
  outils MCP derrière plan + approbation ; QA écoute réelle
  (téléphone, mix voix+musique, transcription FR `small`), captures
  clair/sombre.
- **Connexion** : transport réel côté `quantum-mcp` (`POST /revoke`,
  relais du pont, session d'appairage, rate-limits), coffre OS et
  effacement effectif, signature d'appareil + preuve de possession à
  l'appairage, rendu/scan QR et écrans sur appareil réel, cohérence
  avec `yourcut/connexion/`.
- **Couleur** : lecture `.ocio` réelle et mapping des noms normalisés
  vers la config amont, implémentation moteur du plan (IDT/look/view/
  display), scopes GPU, denoise/despill de matte, suivi de masque,
  calibration écran ; preuve que 1.3 et 2.0 rendent différemment et
  que le `config_hash` épingle bien le rendu.
- **IA média** : revérification datée de chaque licence sur source
  officielle (un moteur par fonction d'abord : Argos/OPUS-MT, Pexels,
  rembg, Real-ESRGAN), exécuteurs processus séparé, branchement MCP
  avec approbation sur `job_hash` + aperçu avant/après, affichage des
  licences/attributions UI et export.
- **Interface** : source unique du mode d'apparence + migration des
  profils cassés, bascule en session, aller-retour headless→GUI pour
  les 3 apps ; retest FR `fr_BE` + inventaire des restes anglais
  (Audio d'abord), décision Nlox défaut `system`/`fr` ; identité
  YourCut (version build des 6 binaires, balayage chaînes amont avec
  migration des anciens profils/projets) ; matrice pixel complète sur
  artefact livré, GPU/Wayland/appareil réel en plus de Xvfb.
- **Licence (absent)** : document à paraître, puis relecture croisée
  avec export §7 et IA média avant toute distribution.

## Ordre d'intégration recommandé (sécurité d'abord)

**Étape 0 — Figer les promesses et les décisions.** Borner toute doc
à la garantie réelle (canal MCP unique) tant que l'étape 1 n'est pas
prouvée sur binaires. Trancher : CLI typée ou helper privé ; MCP
internes retirés ou restreints ; débit Mbps ou CRF ; consentement v3
seul ; défaut de langue. Aucune annonce publique de la garantie
d'approbation avant l'étape 1.

**Étape 1 — Fermer les portes d'exécution (P0 deux-chemins + MLT).**
Profil compilé fail-closed dans les binaires livrés, brut et opt-in
env retirés du livré, manifeste packaging audité en CI ; en parallèle
`melt`/`_proc`/craft_adapter/previews/coffre bornés (trou `NaN`,
plafonds streaming, env minimal, `HOME` confiné). Preuves sur
binaires release, pas seulement tests purs. *Bloque tout le reste :
sans cela, chaque fonction branchée ensuite reste contournable.*

**Étape 2 — Identité, approbation, connexion (P0 approbation + P1
connexion).** Assertion signée serveur Quantum (Ed25519/JWKS,
step-up), `jti` durable unique, câblage `agent_loop`/publish,
révocation transport + epoch + signature d'appareil/appairage QR.
Une seule approbation pour tous les gestes (plan, aperçu, publish).
*Dépend de l'auth unique Quantum ; le MCP `yourcut.*` dans le MCP
Quantum unique reste la toute dernière étape (règle Nlox).*

**Étape 3 — Consentement voix v3 (P0 voix, puis gate captions).**
Registre provisionné après authentification Quantum, v3 consommé par
Pocket, gate captions alignée v3, révocations fraîches. *Aucun
clonage branché avant cette étape ; Kokoro (sans clonage) peut
avancer sans elle.*

**Étape 4 — Socle jobs + aperçus (P0 aperçus).** Store persistant
unique pour tous les jobs sensibles, rendu avant/après réel, blocs
image au client MCP, anti-rejeu durable. *Socle requis par export,
captions, templates et IA média pour être approuvables et reprenables.*

**Étape 5 — Pipeline média local prouvé (P0 export, captions/voix,
templates).** Routes export `ready` une à une (fps, presets, QA,
manifeste), FFmpeg épinglé/licences (avec P1 licence paru), captions
+ voix bout en bout sur médias réels, templates rendus via Effets
sous gate. Critère : un export réel par route, QA + manifeste
vérifiés, écoute/œil humain.

**Étape 6 — P1 fonctionnels.** Audio (portage Rust + transcription),
couleur (OCIO réel + scopes), IA média (un moteur par fonction,
licence vérifiée, vrai média), interface (matrice pixel, FR,
identité — à terminer avant toute release publique, même si elle
peut avancer en parallèle dès l'étape 1).

**Étape 7 — Exposition MCP unique, en dernier.** Outils `yourcut.*`
(render, audio, transcription, IA média…) derrière scope +
approbation de l'étape 2, preuve de bout en bout avec un vrai client
(vision comprise), binaires release re-vérifiés (portes fermées,
identité, clair/sombre, FR), appareil réel de Nlox.

## Non vérifié par cette synthèse (explicite)

- Aucun binaire compilé, installeur, serveur Quantum, média réel,
  modèle IA, écoute, capture ou appareil n'a été exercé ici : seuls
  les 311 tests purs ont été relancés et les 13 documents relus.
- L'état du code produit cité (« préexistant partiel ») est celui que
  les documents rapportent au 2026-12-21 ; l'arbre bouge en parallèle
  (autres agents), revérifier les lignes avant de patcher.
- `p1-licence` en cours : son contenu, ses tests et ses conclusions
  sont hors de cette synthèse.

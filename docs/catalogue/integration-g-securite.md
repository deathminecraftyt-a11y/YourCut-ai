# Intégration G — Sécurité : ordre d'implémentation fichier par fichier

Instantané : 2026-12-21 ~15:52 CET. Zone exclusive de cette tranche :
ce fichier. Tout le reste lu en lecture seule, aucun code touché,
aucun commit, aucun déploiement MCP. L'arbre de travail était sale et
bougeait pendant la lecture (agents parallèles) : **re-vérifier chaque
numéro de ligne et chaque « déjà corrigé » au début de chaque lot**
(lot G0), ne jamais appliquer un correctif sur la foi de ce plan seul.

Sources, et elles seules pour le périmètre :

- `docs/catalogue/p0-deux-chemins-mcp.md` — CLI/MCP Craft contournent
  l'approbation ; oracle `yourcut/catalogue/p0_mcp/policy.py` (24 tests).
- `docs/catalogue/p0-approbation-auth.md` — identité approbateur
  déclarative, HMAC non câblé ; oracle
  `yourcut/catalogue/p0_approbation/approval.py` (16 tests).
- `docs/catalogue/p0-mlt-processus.md` — melt hors lanceur borné,
  timeout `NaN`, plafonds après capture, chemins MLT ;
  oracle `yourcut/catalogue/p0_mlt/policy.py` (35 tests).
- `docs/catalogue/p0-consentement-voix.md` — consentement v3 lié au
  compte Quantum ; oracle `yourcut/catalogue/p0_voix/consentement.py`
  (27 tests).
- Skill `vibe-coding-security-audit` (27 points) : appliqué ici comme
  grille de sortie (§9), pas comme audit déjà fait. Points directement
  engagés par les 4 P0 : 1/4 (secrets env/logs/journal), 5/9/10
  (auth, autorisation par ressource), 13/15 (validation serveur,
  uploads/médias), 20 (endpoints/processus coûteux bornés), 26/27
  (données personnelles, consentement). Les autres points (HTTPS,
  headers, CORS, paiements…) relèvent des surfaces web/serveur et ne
  sont **pas** fermés par ce plan ; §9 les classe ⚠️ à auditer
  séparément avant toute annonce publique.

Règles d'ordre non négociables, héritées des 4 documents et des
décisions Nlox déjà actées :

1. **Le branchement de `yourcut.*` dans le MCP Quantum unique reste
   la toute dernière étape** (lot G7, hors de ce plan d'exécution) :
   aucun lot G ne déploie ni n'active le scope `quantum:yourcut:*`.
2. **Fail-closed partout** : surface/action/acteur/claim inconnus =
   refus. Aucune politique de sécurité ne vient d'un flag, d'une
   variable d'environnement ou d'un argument posable par le lanceur.
3. **Les 4 oracles purs sont la spécification exécutable** : le code
   de production doit passer les mêmes cas hostiles, pas une
   réinterprétation. Un lot n'est « fermé » que sur preuves (§10),
   jamais sur tests unitaires seuls quand la surface est un binaire
   livré.
4. **Garantie honnête** : tant que G4+G5 ne sont pas prouvés sur
   binaires release, l'approbation du plan exact n'est annoncée que
   pour le canal MCP unique ; contre une IA locale avec shell, même
   utilisateur OS, aucune garantie absolue n'est promise (journal +
   détection de divergence seulement).

## 1. Vue d'ensemble des lots et dépendances

| Lot | Ferme | Dépend de | Décision Nlox préalable |
|---|---|---|---|
| G0 | Gel, re-vérification, baseline de tests | — | non |
| G1 | Confinement processus Python (MLT P0-1→3, P1 env) | G0 | non (plafonds §3) |
| G2a | Vérification d'approbation authentifiée côté YourCut | G0 | D3 (mode local) |
| G2b | Émission serveur Quantum + JWKS + step-up | G2a, serveur Quantum | D3, D4 |
| G3 | Consentement voix v3 consommé par le moteur | G0 ; identité compte : G2b | D5, D6 |
| G4a | Table d'allowlist générée + gate commun Craft | G0 | D1, D2 |
| G4b/c/d | Restriction compilée Film / Effect / Sound | G4a ; mutants : G2a | D1, D2 |
| G4e | Canal GUI, long jobs, bridge, live | G4b/c/d | D2 |
| G5 | Isolation packaging + manifeste CI | G4 | D1 |
| G6 | Docs : garantie bornée, guide IA sans voie Craft | démarre dès G0, finit après G5 | non |
| G7 | Preuves release bout en bout + audit 27 points | G1→G6 | D7 (annonce / MCP) |

Parallélisable sans risque : G1, G2a, G3 (partie moteur) et G6
(première passe) touchent des zones disjointes. G4b/c/d sont
parallélisables entre eux après G4a, un propriétaire par app Craft,
jamais deux agents dans la même crate automation. Ordre de valeur si
les crédits manquent : G1 (trous exploitables aujourd'hui, aucun
bloquant) → G2a (débloque G4 mutants et G3 identité) → G4 → G5 → G3
→ G2b → G7. G2b est le seul lot qui exige un système hors de ce
dépôt (serveur Quantum) : le lancer tôt en parallèle dès que D3/D4
sont tranchées, car c'est le chemin critique de la garantie complète.

## 2. Lot G0 — Gel et baseline (aucun code de production)

Objectif : transformer les 4 audits (instantanés d'un arbre qui
bouge) en état vérifié daté, avant tout correctif.

1. `docs/securite-command-run.md` (§8, §10) — relire : confirmer que
   le gate brut opt-in décrit existe toujours tel quel dans les
   binaires sources ; noter tout écart dans le journal du lot.
2. Les 4 oracles — exécuter et consigner les compteurs réels :
   `python3 -m unittest yourcut.catalogue.p0_mcp.test_policy`,
   `...p0_approbation.test_approval`, `...p0_mlt.test_policy`,
   `...p0_voix.test_consentement` (attendus 24/16/35/27 ; tout écart
   = l'oracle a bougé, re-lire le document P0 correspondant).
3. Inventaire des surfaces par grep ciblé (pas tout `craft/`, trop
   lent) : `YOURCUT_CRAFT_RAW_COMMANDS` dans les 3 crates automation
   + 3 CLI + `packaging/ scripts/ .github/` (au 2026-12-21 :
   `filmcraft/crates/automation/src/server.rs`,
   `effectcraft/crates/automation/src/{backend,tools,server}.rs`,
   `soundcraft/crates/automation/src/mcp.rs`, 2 tests CLI, le doc
   sécurité ; **rien** dans packaging/scripts/.github — à reconfirmer,
   c'est la preuve « le packaging ne pose jamais l'opt-in »).
4. Baseline des suites touchées ensuite, consignée avant modification :
   `python3 -m unittest discover -s yourcut/mcp/tests -t .`,
   `... -s yourcut/export/tests`, `... -s yourcut/engines/tests`,
   `... -s yourcut/engines/mlt/tests`,
   `... -s yourcut/engines/voice/tests`,
   `... -s yourcut/core/tests` ; côté Rust,
   `cargo test -p filmcraft-automation -p effectcraft-automation
   -p soundcraft-automation` (manifestes `craft/<app>/Cargo.toml`).
   Une suite déjà rouge avant G1–G5 est un fait à rapporter, pas un
   échec du lot.
5. Réservation de zones dans le journal de progression du projet :
   un propriétaire par zone (`engines/`, `mcp/`+`export/`,
   `engines/voice/`, chaque `craft/<app>/`, `packaging/`).

Sortie G0 : compteurs et écarts écrits, zones réservées. Bloquant :
aucun, sauf suite baseline rouge inexpliquée sur une zone à toucher.

## 3. Lot G1 — Confinement processus (p0-mlt-processus §5)

Ferme : inondation mémoire/disque par média hostile, timeout
désactivé par `NaN`, secrets hérités par l'environnement enfant,
lecture de non-média sous la racine MLT. Aucune décision Nlox
requise : les plafonds de référence sont ceux de l'oracle
(timeout `]0, 3600]` s, défaut 600 ; stdout 8 Mio, stderr 16 Mio,
plafond dur 64 Mio/flux ; sortie 8 Gio ; stdin 1 Mio) — les changer
est une décision produit à consigner, pas un choix d'implémenteur.

Ordre fichier par fichier (le lanceur partagé d'abord, les appelants
ensuite, pour ne jamais avoir deux sémantiques en même temps) :

| # | Fichier | Changement |
|---|---|---|
| 1 | `yourcut/engines/_proc.py` | Valider timeout/caps comme `p0_mlt.policy.ProcessLimits` (fini, plafonné, entier, bool refusé — ferme le trou `NaN` P0-2) ; `env_extra` en allowlist type `policy.minimal_env` (valeurs fermées `SDL_*`/`QT_QPA_PLATFORM`/`PYTHONNOUSERSITE`, `HOME`/tmp absolus de job), en conservant les ajouts Blender (`HOME`, `BLENDER_USER_*`, `PYTHONNOUSERSITE=1`) ; `PATH` expurgé (entrées vides/`.`/relatives retirées, dédupliqué) ; kill de groupe Windows complété ou limite documentée et testée comme telle |
| 2 | `yourcut/engines/tests/test_proc_bounds.py` | Ajouter les cas hostiles de l'oracle : `NaN`/`inf`/`10**9`/bool en timeout et en caps, chunk géant unique, `PATH` piégé, hook chargeur et clé API dans `env_extra` refusés |
| 3 | `yourcut/engines/mlt/runner.py` | Remplacer les deux `subprocess.run(capture_output=True)` (probe ~:95, rendu ~:195 au 2026-12-21) par `run_bounded` : probe caps bas (ex. 64 Kio), rendu `watch_files=[(sortie, max_output_file_bytes)]`, cwd inchangé ; valider le timeout du probe ; `HOME`/`TMPDIR` forcés dans le dossier de job (P1), interrupteurs headless en `extra` allowlisté |
| 4 | `yourcut/engines/mlt/interchange.py` | `validate_file_resource` : denylist d'extensions → allowlist média `policy.MEDIA_EXTENSIONS` (élargissable par config hôte seulement, jamais par l'entrée IA) ; refuser extensions imbriquées, `-` initial, `~`, `?#`, UNC/antislash comme `policy.validate_resource_ref` |
| 5 | `yourcut/engines/mlt/tests/test_mlt_security.py` (+ `test_mlt_interchange.py`) | Cas : `.env`/`.json`/clé sous racine refusés, playlist renommée `.mp4` (voir preuve binaire ci-dessous), lien symbolique sortant, préfixe voisin `assets2`, registre/chemin absolu |
| 6 | `yourcut/engines/ffmpeg/engine.py`, `engines/scenes/engine.py`, `engines/silences/engine.py`, `engines/blender/engine.py` | Plafonner le paramètre timeout à 3600 s partout (défauts inchangés) ; passer par la validation de l'étape 1, aucun lanceur local réinventé |
| 7 | `yourcut/mcp/craft_adapter.py` | Drain borné en streaming (sémantique `policy.StreamCap`) au lieu de `communicate()` + plafond après capture (~:430) ; conserver revalidation allowlist, env expurgé, kill de groupe |
| 8 | `yourcut/mcp/previews.py` | Même drain borné + kill de groupe ; `-protocol_whitelist file` dans le probe ffprobe ; timeout déjà plafonné 3600, le prouver par test |
| 9 | `yourcut/mcp/system_vault.py` | Env minimal allowlisté vers `security`/`secret-tool` (fin de l'héritage complet ~:77), capture bornée ; secret toujours par stdin, jamais en argv/env |
| 10 | `yourcut/qa/runner.py` | Vérifier l'alignement sur `run_bounded` corrigé (déjà le cas selon l'audit) ; aucun changement si prouvé, le consigner |
| 11 | `yourcut/mcp/tests/test_craft_adapter.py`, `test_previews.py`, `test_system_vault.py` | Tests d'inondation stdout/stderr (mémoire conservée ≤ cap, refus dès dépassement), timeout effectif, env enfant sans secret sentinelle |

Preuves de sortie G1 : suites des étapes 2/5/11 vertes + baseline G0
sans régression ; test d'inondation réel sur un faux binaire qui
émet > cap (pas seulement l'oracle pur) ; **preuve sur binaire
`melt` réel** pour la playlist/concat renommée et les options
avformat qui la ferment (non vérifié dans l'audit, §6) — si aucun
`melt` n'est disponible sur la machine, le lot reste « code fermé,
binaire non prouvé » et le dit. TOCTOU/hardlinks : pas de parade
code dans ce lot ; le contrat d'appel (racine = dossier de job non
inscriptible par l'entrée, assets figés avant validation) est écrit
dans `yourcut/engines/mlt/README.md` et appliqué par l'appelant.
Interface `asset_id` + registre pour MLT : chantier ultérieur
(P0-4 à terme), hors G1, à ne pas mélanger.

## 4. Lot G2 — Approbation authentifiée (p0-approbation-auth §4)

Ferme : approbateur déclaratif (`LOGNAME=spoof` → `user:spoof`),
HMAC forgeable par tout détenteur de la clé, boîte locale non
signée, révocation déclarative, jeton rejouable stocké en clair
dans le journal d'export, chemin réel mort (`approval_unverified`
faute de câblage — fail-closed mais inutilisable, donc invitation
au contournement « temporaire » : interdire tout contournement,
le chemin reste fermé jusqu'à G2a prouvé).

### G2a — Côté YourCut (vérification), sans attendre le serveur

| # | Fichier | Changement |
|---|---|---|
| 1 | nouveau module production (proposé : `yourcut/mcp/approval_assertion.py`) | Porter le contrat de `p0_approbation/approval.py` : `Challenge` figé à la preview, `verify_approval` (claims obligatoires, aucun champ libre, EdDSA seul, préfixe `yourcut.approval.v1\n`), identité = `sub` signé uniquement ; l'oracle reste la référence de test, pas une copie divergente |
| 2 | magasin `jti` durable (proposé : dans `yourcut/core/journal.py` ou module dédié adossé au journal) | Consommation atomique UNIQUE, partagée entre processus, survit au redémarrage ; `jti` brûlé seulement après signature valide |
| 3 | `yourcut/mcp/write_path.py` | `approve` consomme l'assertion signée, plus de paramètre `approver_id` libre (s'il subsiste et diffère du `sub` : refus) ; retirer `mint_approval_proof` du code accessible à l'agent (double de test étiqueté uniquement) ; re-vérification expiration + liaison hash à l'apply |
| 4 | `yourcut/export/publish.py` | Même bascule : séparation acteur/approbateur, liaison `plan_id`/`project_id`, step-up publish, journal sans jeton ni signature (sub, scope, hash, `jti`, `kid`, `auth_time`, `amr`, empreinte de session seulement) |
| 5 | `yourcut/mcp/agent_loop.py` | Brancher le vérificateur (aujourd'hui absent) ; abandonner `local_approver_id()`/`getpass.getuser()` comme identité ; `ApprovalInbox` signée par clé d'appareil ou remplacée par l'assertion ; révocation/rejet signés (même `sub` ou admin), jamais par paramètre |
| 6 | `yourcut/mcp/approve.py` | CLI d'approbation alignée : elle présente le challenge et relaie l'assertion, elle ne fabrique plus d'identité |
| 7 | `yourcut/mcp/scopes.py`, `yourcut/mcp/guard.py` | Vérifier qu'aucun scope (même `quantum:full`) ne vaut approbation ; cross-scope write/publish refusé |
| 8 | `yourcut/mcp/tests/test_write_path.py`, `test_agent_loop.py`, `test_agent_loop_security.py`, `yourcut/export/tests/test_export.py` | Reprendre les 16 cas de l'oracle contre les vrais `write_path.approve`/`publish.approve` + redémarrage entre approve et apply (rejeu), rotation `kid`, session révoquée, horloge décalée (skew ≤ 30 s), `LOGNAME` spoofé sans effet |

Émetteur de test : un double local clairement étiqueté (clé de test,
jamais livrée) permet de prouver G2a sans serveur. Il ne doit exister
dans aucun artefact release : grep CI sur son nom/marqueur (§8).

### G2b — Côté serveur Quantum (hors ce dépôt, chemin critique)

1. Endpoint d'émission après session authentifiée sur la page
   d'auth unique (OAuth/OIDC + PKCE, `whoami` serveur) ; présentation
   humaine du diff/résumé exact avec hash affiché ; step-up
   (`auth_time` ≤ 300 s, MFA/WebAuthn dans `amr`) pour publish et
   niveau enhanced.
2. Signature Ed25519, clé privée serveur uniquement, `kid` +
   rotation, JWKS public épinglé au domaine d'auth unique côté
   YourCut (étape G2a.1 consomme ce JWKS ; aucun HMAC en production).
3. Liste de révocation courte (session/appareil révoqués ⇒
   assertions du `sid` refusées, vérifiée à l'exécution pour
   publish/enhanced).
4. Côté dépôt : `yourcut/connexion/` (`service.py`, `modele.py`) et
   `yourcut/quantum_connection/contract.py` portent le contrat
   client (challenge, `account_id`/`sub`, fraîcheur) — c'est aussi
   la pièce qui débloque l'identité compte de G3.

Preuves de sortie G2 : 16 cas oracle verts contre le vrai code ;
rejeu après redémarrage refusé ; journal inspecté sans jeton ;
G2b prouvé de bout en bout sur le vrai serveur (émission → apply →
publish), pas sur le double. Non prouvé tant que G2b n'existe pas :
toute annonce « approbation authentifiée » reste interdite ; seul
« fail-closed, chemin fermé » est vrai.

## 5. Lot G3 — Consentement voix v3 (p0-consentement-voix)

Ferme : rejeu inter-comptes d'un consentement signé, empreinte audio
non définie, révocation non authentifiée, donnée personnelle
(`signed_name`) dans un document qui circule, legacy v1/v2 accepté.
Schéma cible unique : `yourcut.voice-consent/3`, fail-closed,
refus typés (`ConsentementError.code`), aucun secret dans le payload.

| # | Fichier | Changement |
|---|---|---|
| 1 | module crypto partagé (proposé : `yourcut/core/ed25519.py` ou équivalent) | Extraire l'Ed25519 pur de `p0_voix/consentement.py` (dupliqué volontairement en zone exclusive) ; vecteur RFC 8032 en test ; supprimer le doublon une fois G2/G3 consommateurs |
| 2 | `yourcut/engines/voice/consent.py` | Consommer v3 : `analyser_document` à la réception, registre de confiance hôte (`CleCompte` : clé ↔ un compte, fenêtre de validité), algorithme et compte épinglés par le registre (anti-downgrade), v1/v2/non signé refusés (`consent_unauthenticated`), migration = ré-attestation + re-signature, jamais de conversion automatique |
| 3 | `yourcut/engines/voice/consent.schema.json` | Schéma v3 strict : `quantum_account_id` (`qacct_…`), `subject_id` pseudonyme, portée signée (purposes, languages, `commercial_use`, `project_ids`, `max_duration_seconds`, profil), validité max 366 jours, `remplace_consent_id` ; retirer `signed_name` |
| 4 | `yourcut/engines/voice/engine.py` (+ `types.py`, `catalog.py` si concernés) | `autoriser` avant toute synthèse Pocket TTS : compte demandeur = compte signataire, empreinte recalculée sur le fichier réel (`empreinte_audio` : domaine ‖ longueur be64 ‖ sha256 brut, streaming, > 512 Mio refusé), portée/expiration/révocations re-contrôlées au moment du job, comparaison à temps constant ; journaliser `provenance()` sans donnée personnelle |
| 5 | révocations (dans `consent.py`, persistance hôte) | `yourcut.voice-consent-revocation/1` signée par une clé du compte propriétaire, `compte_proprietaire` obligatoire, idempotente ; clé révoquée/expirée peut révoquer, jamais autoriser ; fraîcheur maximale du registre côté hôte (un registre périmé autorise encore : borne explicite) |
| 6 | `yourcut/quantum_connection/contract.py`, `yourcut/connexion/service.py` | `account_id` issu de la session authentifiée (G2b) ; enregistrement initial d'une clé uniquement après authentification Quantum réelle — la logique pure ne prouve pas la possession du compte, l'enregistrement si |
| 7 | parcours de collecte UI (surface à désigner par le propriétaire interface) | Génération de clé côté titulaire, déclaration, signature, renouvellement avant expiration ; texte de déclaration et conformité RGPD/droit à la voix validés séparément (hors code, D6) |
| 8 | `yourcut/engines/voice/tests/test_consent_signature.py`, `test_voice_engine.py` | Reprendre les 27 cas de l'oracle contre le moteur réel : rejeu inter-comptes dans les deux sens, falsification de chaque champ critique, downgrade, portée dépassée au job, révocation forgée/autre compte, empreinte d'un octet modifié, ré-encodage exigeant un consentement amendé |

Preuves de sortie G3 : 27 cas verts contre `engines/voice` (pas
seulement l'oracle) ; un job de clonage réel refusé sans consentement
v3 du bon compte, accepté avec ; aucun document v1/v2 accepté.
Limites à écrire dans la doc produit : HMAC de repli prouve le
passage par le service tenant le coffre, pas la signature
personnelle ; Ed25519 pur Python non durci side-channel (signataire
uniquement) ; valeur juridique non établie par ce lot.

## 6. Lot G4 — Fermeture des contournements CLI/MCP Craft

Ferme la porte principale : trois CLI livrées sur le PATH
(`yourcut-montage-cli`, `yourcut-effets-cli`, `yourcut-audio-cli`)
dont `exec`/`run`/`script`/`mcp` exécutent des commandes moteur
libres sans scope, plan ni approbation, plus les outils typés
mutants des MCP internes sans approbation, le canal GUI et l'opt-in
`YOURCUT_CRAFT_RAW_COMMANDS=1` posable par le lanceur. Principe :
la frontière vit **dans le binaire livré** (profil compilé
fail-closed) ; l'isolation packaging (G5) n'est que de la défense
en profondeur. Options écartées, à ne pas rouvrir sans preuve
nouvelle : packaging seul, opt-in env/flag, jeton fichier 0600,
cacher de `tools/list`, interdiction documentaire seule.

### G4a — Table générée et gate commun (avant toute app)

| # | Fichier | Changement |
|---|---|---|
| 1 | `yourcut/core/semantic.toml`, `yourcut/core/rules.toml` | Source unique : pour chaque commande allowlistée, id **et** clés de paramètres, niveau d'accès/approbation ; écriture sans approbation impossible à déclarer (déjà garanti côté `semantic.py`, à étendre à la génération) |
| 2 | `yourcut/core/semantic.py` (+ générateur proposé `scripts/` ou module core) | Générer la table Rust consommée par les 3 crates automation ; génération déterministe, diff vide en CI si la table committée diverge de la source |
| 3 | `yourcut/mcp/craft_adapter.py` | Inchangé fonctionnellement (transport interne déjà allowlisté/confiné/approuvé en amont) ; vérifier par test que ses appels passent le nouveau gate et qu'aucun autre appelant n'est requis |
| 4 | `yourcut/core/tests/test_semantic.py`, `test_securite.py` | Nouvel outil Craft absent de la table = refusé par défaut ; scan récursif des clés brutes ; batch pré-validé en entier (interdit en dernier = rien d'exécuté) |

### G4b — FilmCraft

| # | Fichier | Changement |
|---|---|---|
| 1 | `craft/filmcraft/crates/automation/src/server.rs` (+ `lib.rs`, `bridge.rs`, `live.rs`, `long_job.rs`) | Profil YourCut par défaut injecté à la construction ; gate central unique couvrant MCP, long jobs, bridge, live, one-shot CLI ; brut retiré de `tools/list`, rejeté à `tools/call` et au dispatch (3 couches) ; suppression de l'opt-in env des builds livrés (dev/test non livré uniquement, prouvé en CI) |
| 2 | `craft/filmcraft/apps/filmcraft-cli/src/main.rs` (+ `args.rs`, `probe.rs`) | `exec <id libre>`/`run <script.jsonl\|->`/`mcp [--bridge\|--headless\|--project]` passent par le gate (id + clés allowlistés, batch pré-validé) ou sont retirés du livré selon D1/D2 ; `commands`/`describe` filtrés sur l'allowlist ; CLI humaine typée conservée si D1 le décide (`inspect`, `probe`, rendus typés) |
| 3 | tests : `craft/filmcraft/apps/filmcraft-cli/tests/`, tests de la crate automation | Appels bruts rejetés (alias, casse, batch interdit en dernier, long job), opt-in env sans effet sur binaire release, adaptateur YourCut toujours fonctionnel |

### G4c — EffectCraft (même patron, fichiers propres)

1. `craft/effectcraft/crates/automation/src/{server,tools,backend,lib}.rs`
   (+ `bridge.rs`, `long_job.rs`, `confine.rs`, `control_token.rs`,
   `agents.rs`) : gate central, profil compilé, retrait opt-in
   (`backend.rs`/`tools.rs`/`server.rs` portent l'opt-in au
   2026-12-21), outils typés mutants soumis à l'approbation amont
   ou retirés selon D2.
2. `craft/effectcraft/apps/effectcraft-cli/src/main.rs` :
   `exec`/`run [--commands FILE\|-]`/`script`/`mcp` gated ou retirés ;
   `script` et l'id libre disparaissent du livré dans tous les cas.
3. Tests CLI/automation Effect : mêmes cas hostiles que G4b.3.

### G4d — SoundCraft (même patron, fichiers propres)

1. `craft/soundcraft/crates/automation/src/{mcp,lib,profile,agents,args}.rs`
   (+ `control_token.rs`) : gate central, profil compilé (le
   `profile.rs` existant est le point d'ancrage naturel — vérifier
   qu'il devient fail-closed et non contournable par flag), retrait
   opt-in (`mcp.rs` le porte au 2026-12-21).
2. `craft/soundcraft/apps/soundcraft-cli/src/{args,app,mcp,main}.rs` :
   `run --cmd '<id>=<json>'` répété, `script <fichier>`, `mcp`
   gated ou retirés ; save/bounce typés seulement.
3. Tests CLI/automation Sound : mêmes cas hostiles que G4b.3.

### G4e — Canal GUI et surfaces restantes

1. Apps GUI `craft/<app>/apps/<app>/src/` : gate côté app qui
   exécute `engine.execute`, pas seulement côté client MCP ;
   l'interrupteur « Settings › AI agents » ne vaut ni approbation
   ni frontière (consentement global permanent) et ne doit plus
   être présenté comme tel.
2. API bibliothèque des crates engine/automation : documenter
   qu'elles sont hors produit livré ou les soumettre au même profil ;
   ne pas laisser une quatrième surface non auditée.
3. `yourcut/mcp/craft_adapter.py` : confirmer que le token de
   contrôle GUI n'est jamais hérité (env expurgé, déjà le cas).

Preuves de sortie G4, **sur binaires release** des 3 apps (pas
seulement `cargo test`) : `tools/list` sans brut ni mutant libre ;
appels bruts rejetés sur les 11 surfaces non-GUI de l'oracle même
avec scope full + plan + interrupteur + opt-in ; `exec`/`run`/
`script` à id libre rejetés ou absents ; `YOURCUT_CRAFT_RAW_COMMANDS=1`
sans effet ; boucle chemin A complète (plan → approbation → écriture
via adaptateur, 3 moteurs, confinement et `bundle_diverged`
inchangés) ; les 24 cas de `p0_mcp.test_policy` rejoués comme
spécification. Tant qu'une app n'est pas prouvée, le P0 reste ouvert
pour cette app et l'annonce reste bornée (§6 de G6).

## 7. Lot G5 — Isolation packaging (défense en profondeur)

Ne ferme rien seul ; rend la porte restante moins découvrable et
prouve le manifeste livré. Dépend de D1 (CLI typée publique ou
helper privé).

| # | Fichier | Changement |
|---|---|---|
| 1 | `packaging/identity.json` | Les 3 `*-cli` retirées du PATH public ou reléguées en helper privé (libexec/ressources d'app) invoqué par l'adaptateur ; noms non documentés comme API IA |
| 2 | `packaging/flatpak/io.github.deathminecraftyt_a11y.YourCut.yml`, `packaging/linux/nfpm.yaml`, `packaging/macos/build-dmg.sh`, `packaging/windows/yourcut.wxs` (+ `build-installer.ps1`) | Même relégation dans chaque installeur ; aucun opt-in brut posé par le packaging |
| 3 | `scripts/stage-linux-tarball.sh`, `scripts/validate-packaging.sh`, `packaging/validate.py` | Manifeste des binaires livrés + sous-commandes passé à `audit_shipped_manifest` (oracle `p0_mcp`) : `raw_cli_on_path`/`raw_cli_shipped`/`raw_opt_in_in_packaging` = échec CI ; `private_helper_residual` = avertissement assumé tant que G4 n'est pas prouvé |
| 4 | `.github/workflows/packaging.yml`, `release-test.yml`, `ci-yourcut.yml` | Étape CI manifeste + grep `YOURCUT_CRAFT_RAW_COMMANDS` sur `packaging/ scripts/` (vide hors tests/docs) + absence du double d'émission G2a et de la feature brute dev dans les artefacts |
| 5 | tests packaging existants (`scripts/test-stage-linux-tarball.sh`, `packaging/macos/test-build-dmg.sh`, `packaging/windows/test-build-installer.ps1`) | Mettre à jour les attentes qui exigent aujourd'hui les 3 `*-cli` en binaires produit |

Preuves de sortie G5 : manifeste conforme sur artefacts construits
(tarball, Flatpak, DMG, MSI selon disponibilité machine ; ce qui
n'est pas construit ici est dit non prouvé, pas supposé) ; adaptateur
fonctionnel avec le helper relégué.

## 8. Lot G6 — Documentation et garantie bornée

Démarre dès G0 (borner l'annonce actuelle ne coûte rien et évite
une promesse fausse), se termine après G5 (réalignement final).

1. `docs/guide-ia/06-yourcut-montage.md` : aucune voie Craft
   présentée aux IA ; `command_run` et équivalents interdits
   absolus, contournement par autre serveur/script/CLI interdit ;
   garantie bornée au canal MCP unique tant que G4+G5 non prouvés.
2. `docs/connexion/`, `docs/connexion-quantum.md`, README produit,
   `yourcut/mcp/README.md` : même bornage ; aucune page ne présente
   `*-cli mcp`/`exec` comme voie IA ; notes de release sans « CLI
   headless » comme surface IA.
3. `docs/securite-command-run.md` : mettre à jour §8/§10 à mesure
   que G4 ferme les portes (état par app, preuves datées) ; ne
   jamais déclarer « sécurisé », déclarer ce qui a été vérifié et
   quand (règle du skill).
4. Toute capacité Craft utile aux IA passe par un outil `yourcut.*`
   typé ajouté à l'allowlist avec son niveau d'approbation (G4a),
   jamais par réouverture d'une porte Craft.

## 9. Lot G7 — Preuves finales et grille 27 points

1. Rejouer les 4 oracles (24+16+35+27) et toutes les suites touchées ;
   preuves binaires release G4 et manifeste G5 archivées avec
   versions/hashes des artefacts.
2. Boucle complète réelle : preview → présentation humaine →
   assertion serveur Quantum (G2b) → apply/publish → rendu borné
   (G1) → consentement v3 si voix (G3), sur les 3 moteurs.
3. Audit `vibe-coding-security-audit` complet, tableau 27 points
   ✅ prouvé (fichier:ligne ou sortie) / ❌ faille / ⚠️ non
   vérifiable : les points hors périmètre G (HTTPS/headers/CORS/
   rate-limit web, dépendances, paiements si applicable, mentions
   légales) doivent être audités sur les surfaces web/serveur
   réelles avant annonce publique — ce plan ne les ferme pas.
4. Seulement après 1–3 : décision D7 d'annonce publique de la
   garantie et, en toute dernière étape séparée, branchement
   `yourcut.*` dans le MCP Quantum unique. Aucun lot G ne le fait.

## 10. Preuves par lot — règle commune

- Chaque lot livre : commande exacte, sortie réelle (compteur de
  tests), artefact/binaire exercé quand la surface est livrée,
  liste explicite du non-vérifié. « Tests verts » sans surface
  réelle ne ferme ni G4 ni G5 ni G2b.
- Régression : baseline G0 rejouée ; un échec nouveau bloque le lot,
  un échec préexistant est consigné, pas absorbé en silence.
- Secrets : aucun secret réel dans les tests (sentinelles
  seulement), aucun jeton/signature dans les journaux, grep CI sur
  les marqueurs de doubles de test et l'opt-in brut dans les
  artefacts release.
- Un lot par zone propriétaire ; les lots parallèles ne partagent
  aucun fichier. En cas de conflit d'arbre avec un agent parallèle,
  re-vérifier (G0) plutôt qu'écraser.

## 11. Décisions Nlox (bloquantes là où indiqué)

- **D1 — CLI humaine** (bloque G4b/c/d forme finale, G5) : garder
  une CLI typée publique (inspect/probe/rendu, pilotage IA refusé
  sans plan) ou tout reléguer en helper privé ? L'oracle autorise
  la première pour l'humain.
- **D2 — MCP internes Craft** (bloque G4) : retrait complet du
  livré (plus simple, plus sûr, rend les mutants sans objet) ou
  profil restreint conservé pour compatibilité amont ?
- **D3 — Mode local hors-ligne** (bloque G2a forme finale) : sans
  serveur Quantum, refus pour publish/enhanced, ou domaine de
  confiance local distinct (clé d'appareil coffre OS/WebAuthn,
  `sub` = `device:<empreinte>`, étiqueté comme tel) ? Ne jamais
  présenter un nom de session OS comme identité authentifiée.
- **D4 — Serveur Quantum émetteur** (bloque G2b, donc la garantie
  complète et l'identité compte de G3) : endpoint d'émission, JWKS,
  step-up WebAuthn existent-ils côté Quantum, ou sont-ils à
  construire ? C'est le chemin critique externe.
- **D5 — Sort de v2** (bloque G3) : remplacer par v3 (recommandé
  par l'audit) ou maintenir deux schémas signés ? Et HMAC de repli
  conservé ou Ed25519 seul ?
- **D6 — Texte juridique du consentement** (bloque l'usage réel de
  G3, pas son code) : déclaration, RGPD/droit à la voix à valider ;
  aucune valeur juridique n'est établie par la signature seule.
- **D7 — Annonce et MCP** (bloque G7.4) : le P0 bloque toute annonce
  publique de la garantie d'approbation et le branchement dans le
  MCP Quantum unique tant que les preuves release ne sont pas là ;
  confirmer que rien n'est annoncé avant.

## 12. Bloquants et non-vérifié (explicite)

- Serveur Quantum (émission, JWKS, step-up, révocation de session) :
  existence non vérifiée dans ce dépôt ; sans lui, G2 reste
  fail-closed mais fonctionnellement fermé, et G3 ne prouve pas la
  possession du compte.
- Binaire `melt` réel (playlist/concat renommée, options avformat),
  Windows/macOS réels (kill de groupe, chemins `C:/`, coffre
  système, installeurs DMG/MSI) : à prouver sur machines équipées.
- Canal GUI et API bibliothèque Craft : audités en lecture seule
  seulement ; G4e peut révéler des surfaces supplémentaires.
- TOCTOU/hardlinks sous racine média : contrat d'appel seulement,
  pas de parade code livrée par ce plan.
- Les numéros de ligne cités valent au 2026-12-21 ; l'arbre bouge
  en parallèle, G0 les re-vérifie avant chaque lot.
- Ce document est un plan d'implémentation, pas une preuve de
  fermeture : aucun des 4 P0 n'est fermé par sa rédaction.

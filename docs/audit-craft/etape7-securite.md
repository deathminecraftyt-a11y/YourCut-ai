# Étape 7 — Sécurité YourCut AI by Quantum

Préparation (agent 3/3, skill `vibe-coding-security-audit`) : approbations,
sécurité des fichiers par `asset_id`, sandbox des moteurs, aucun shell
libre, secrets. Aucun push. État au 2026-12-21 : conception, pas encore de
code YourCut ; les preuves citées sont le plan `docs/OBJECTIFS.md` et le
code Craft audité en lecture seule dans `.cache/audit/` (FilmCraft
`c4e987c`, EffectCraft `fac86c5`, SoundCraft clone présent). Rien n'est
déclaré « sécurisé » : ce document fixe les règles et les tests qui
devront prouver chaque point.

## Modèle de menace

YourCut est piloté par des IA via le MCP Quantum. L'attaquant réaliste
n'est pas seulement un humain : c'est une **instruction injectée** dans un
sous-titre, un nom de fichier, une métadonnée, une page web ou un rush
transcrit, qui pousse l'IA à exfiltrer des fichiers, exécuter une commande,
publier une vidéo ou dépenser des crédits. Autres risques : média malveillant
(codec piégé), plugin natif hostile, projet partagé contenant des chemins
absolus ou des scripts, moteur GPL compromis, clé API personnelle volée.

Principe directeur : **l'IA propose, l'utilisateur approuve, le noyau
exécute des opérations typées**. Aucun contenu de média n'est une
instruction. Aucun outil ne donne de pouvoir général (shell, chemin libre,
réseau libre).

## 1. Approbations

### Niveaux
| Niveau | Exemples | Règle |
|---|---|---|
| Lecture | `project_get`, `timeline_get`, `preview_frame`, `qa_report` | Scope `quantum:yourcut:read`, journalisée, pas d'approbation par action. |
| Écriture réversible | coupes, transitions, effets, captions, mixage | `plan_preview` obligatoire : diff lisible, images avant/après, durée, IDs touchés. Approbation du **plan exact**, hash du plan + révision attendue vérifiés à l'exécution. |
| Écriture sensible | import de fichiers, suppression, snapshot écrasé, export vers un dossier utilisateur | Approbation séparée nommant la cible exacte (asset, dossier, fichier). |
| Sortie du poste | envoi serveur (rendu cloud), publication YouTube/TikTok, partage de projet | Approbation séparée par projet et par destination ; jamais incluse dans une approbation de montage. |
| Argent / clés | génération IA payante, usage d'une clé API personnelle | Approbation avec coût estimé et plafond ; quota vérifié côté serveur avant l'appel. |
| Destructif | suppression de média source, révocation d'appareil, purge de l'historique | Confirmation explicite, jamais en lot, journal immuable. |

### Flux d'approbation (écriture)
1. L'IA lit le projet (révision R) et prépare un lot d'opérations typées.
2. `yourcut.plan_preview` renvoie : résumé humain, diff structuré, images
   avant/après aux timecodes touchés, durée/résolution résultantes,
   risques (média offline, loudness, zones sûres), **hash du plan**.
3. L'utilisateur approuve ce contenu exact (carte d'approbation Quantum).
4. L'outil d'écriture reçoit `plan_hash` + `expected_revision` + clé
   d'idempotence. Si le projet a changé (révision ≠ R) ou si le hash ne
   correspond pas, refus sans écriture partielle.
5. Application atomique, journal : auteur (humain/IA + modèle), plan,
   hash, révision avant/après, résultat, moyen d'annuler.
6. `history_undo`/`redo` rejouent le journal ; aucun état caché hors journal.

Règles : une approbation ne couvre qu'un plan et une exécution ; pas
d'approbation « pour la session » sur les niveaux sensible/sortie/argent ;
les annotations MCP (`readOnlyHint`, `destructiveHint`) sont informatives,
elles ne remplacent ni les scopes ni l'approbation.

## 2. Fichiers : `asset_id`, jamais de chemin libre

- L'IA ne manipule que des **`asset_id`** opaques (UUID) et des IDs de
  piste/clip/effet. Aucun paramètre d'outil n'accepte un chemin, une URL
  libre ou un glob.
- Le registre d'assets (noyau, local) mappe `asset_id → chemin réel`,
  hash du fichier, taille, type sondé par ffprobe, provenance (importé par
  qui, quand, licence déclarée). Le chemin réel ne sort jamais vers le MCP :
  les réponses donnent nom d'affichage, durée, format, vignette.
- Import : sélecteur de fichiers de l'utilisateur ou dossier explicitement
  autorisé par projet. Le noyau copie ou référence selon le choix, calcule
  le hash, sonde le type **par contenu** (pas par extension), rejette les
  exécutables et les formats hors liste blanche.
- Résolution de chemin côté noyau uniquement : canonicalisation,
  interdiction des traversées (`..`), des liens symboliques sortant des
  dossiers autorisés, des périphériques et des chemins système. Test
  obligatoire : un asset renommé en lien symbolique vers `~/.ssh` doit être
  refusé à la lecture.
- Projet partagé : le JSON ne contient que des `asset_id` + hash ; à
  l'ouverture chez un autre utilisateur, les médias sont « offline » tant
  qu'ils ne sont pas réimportés et re-hashés. Aucun chemin absolu, aucun
  script embarqué exécuté à l'ouverture.
- Export : dossier de sortie choisi par l'utilisateur, nom de fichier
  généré/validé (pas de séparateur, pas de `..`), écrasement seulement
  après approbation nommant le fichier exact.
- Sous-titres, transcriptions, métadonnées, noms de fichiers = **données
  non fiables** : échappées à l'affichage, jamais interprétées comme
  instructions, jamais insérées dans une commande.

## 3. Aucun shell libre

- Interdits comme outils MCP : `shell`, `exec`, `ffmpeg_raw`,
  `filtergraph_raw`, `python_eval`, `blender_script`, `natron_script`,
  `vapoursynth_script`, `remotion_code` libre.
- Chaque moteur est appelé par un **adaptateur typé** : paramètres énumérés
  et bornés (codec dans une liste blanche, résolution, fps rationnel,
  timecodes en images), arguments passés en tableau (jamais concaténés
  dans une chaîne shell), binaire résolu depuis une liste blanche de
  chemins d'installation, pas depuis le PATH de l'utilisateur.
- Les scripts Blender/Natron/VapourSynth/Manim sont des **gabarits versionnés
  du dépôt YourCut**, paramétrés par des valeurs typées ; l'IA choisit un
  gabarit et ses paramètres, elle n'écrit pas le script.
- Effets et plugins : catalogue fermé (`effect_catalog`), plugins natifs
  (LV2, frei0r, OpenFX) signés ou allowlistés par hash ; un plugin inconnu
  n'est jamais chargé sur demande de l'IA.
- Le protocole de contrôle Craft est un point fort à conserver : FilmCraft
  écoute en loopback seulement et exige un token de 64 caractères hex
  fourni par l'environnement ou un fichier token, sans token le listener
  reste fermé (`docs/control-protocol.md` du clone audité, lignes 4-17).
  YourCut doit générer un token frais par session, le garder hors journal
  et hors réponses MCP, et ne jamais exposer le port de contrôle au réseau
  ni au MCP Quantum directement : seul le noyau YourCut parle aux moteurs.

## 4. Sandbox des moteurs

Chaque moteur (FilmCraft/EffectCraft/SoundCraft modifiés, FFmpeg, MLT,
Blender, Natron, Ardour, OBS, Whisper, TTS, modèles GPU) tourne en
**processus séparé** avec :

- dossier de travail temporaire isolé par job, seuls les assets du job y
  sont montés/copiés en lecture, sortie limitée au dossier du job ;
- **pas d'accès réseau par défaut** (exception explicite et journalisée :
  téléchargement de modèle ou d'asset libre approuvé, domaine allowlisté) ;
- limites CPU, mémoire, durée et taille de sortie ; kill propre au dépassement ;
- environnement épuré : aucune clé API, aucun token MCP, aucun accès au
  coffre dans l'environnement des moteurs ;
- utilisateur système sans privilèges quand la plateforme le permet ;
  sur Linux, durcissement type namespaces/seccomp à évaluer, sur
  Windows/macOS les équivalents (job objects, sandbox) — à prouver par
  plateforme, pas à promettre ;
- média malveillant : le décodage se fait dans le sandbox, jamais dans le
  noyau ; un crash de codec ne doit ni corrompre le projet ni fuiter de fichier ;
- jobs idempotents et reprenables, résultat accepté seulement après QA
  (ffprobe + images + niveaux) ; un rendu « terminé » sans fichier vérifié
  est un échec, pas un succès.

Rendu serveur (optionnel, opt-in par projet) : proxies d'abord, originaux
seulement si nécessaire, URL signées temporaires, chiffrement en transit et
au repos, suppression automatique après rendu, quotas CPU/GPU/temps/taille,
**jamais les clés API personnelles de l'utilisateur sur le serveur**.

## 5. Secrets

- Aucune clé dans le code, le JSON projet, le journal, les logs ou les
  réponses MCP. `.gitignore` couvre `.env*`, tokens, fichiers de session
  (déjà `.cache/` ; à étendre avant le fork : `.env*`, `*.token`,
  `agent-token`, dossiers de données locales).
- Clés API personnelles (OpenRouter, etc.) : coffre sécurisé uniquement,
  utilisées par le noyau au moment de l'appel, jamais transmises aux
  moteurs, jamais affichées, rotation conseillée si un secret a circulé
  dans un chat ou un log (révoquer, pas seulement supprimer).
- Tokens de contrôle Craft et du MCP : générés par session, durée courte,
  scope minimal (`quantum:yourcut:read|write`), révocation immédiate
  possible, comparaison en temps constant côté serveur.
- Scan de secrets avant chaque push (gitleaks ou équivalent) sur le dépôt
  YourCut et sur l'historique importé du fork Craft ; tout secret trouvé =
  révocation + rotation, rapport sans la valeur.
- Logs : IDs, hash, durées, erreurs génériques côté client ; jamais de
  chemins complets de l'utilisateur, de contenu de média, de transcription
  intégrale ni de stack trace exposée au MCP.

## 6. Checklist 27 points adaptée à YourCut

État : conception (C), à prouver par test (T), sans objet actuel (—).
Aucun point n'est ✅ tant que le code correspondant n'existe pas et n'est
pas testé.

| # | Point | État | Preuve exigée |
|---|---|---|---|
| 1 | Clés hors code client | C | grep du dépôt + scan CI, clés serveur/coffre seulement |
| 2 | `.env` non versionné | C/T | `.gitignore` étendu avant fork, test `git check-ignore` |
| 3 | Historique scanné | T | gitleaks sur YourCut + historique Craft importé |
| 4 | Aucun secret en log/réponse | C/T | test : appel MCP avec fausse clé, vérifier absence en sortie |
| 5 | Sessions signées, expiration | C | OAuth MCP Quantum existant + scopes yourcut |
| 6 | Mots de passe hachés | — | compte Quantum, pas de mot de passe YourCut propre |
| 7 | Inscriptions fermées par défaut | C | service lié au compte Quantum, pas d'inscription propre |
| 8 | Reset sans énumération | — | porté par le compte Quantum |
| 9 | Admin verrouillé serveur | C | aucun outil admin MCP ; rôle vérifié côté Quantum |
| 10 | Autorisation par ressource (IDOR) | C/T | test : `asset_id` d'un autre projet/utilisateur refusé |
| 11 | Accès données testé en anonyme | T | appels MCP sans scope refusés |
| 12 | Injections bloquées | C/T | paramètres typés, arguments en tableau, tests d'injection sur titres/captions |
| 13 | Validation serveur des entrées | C | schémas stricts sur chaque outil, bornes numériques |
| 14 | XSS / échappement | C/T | captions et noms échappés UI + export ASS/SRT |
| 15 | Uploads vérifiés | C/T | type par contenu, taille max, jamais exécutés |
| 16 | CSRF | C | actions sensibles par approbation + token, pas de cookie seul |
| 17 | HTTPS partout | C | MCP Quantum HTTPS ; contrôle Craft loopback seulement |
| 18 | Headers de sécurité | T | si interface web servie : CSP, nosniff, frame-ancestors |
| 19 | CORS restreint | T | jamais `*` avec credentials |
| 20 | Rate limiting | C | limites sur rendu, génération IA, import |
| 21 | Debug off, erreurs génériques | C/T | pas de stack trace ni chemin dans les réponses MCP |
| 22 | Dépendances auditées | T | audit Rust (cargo audit) + moteurs, critique = blocage release |
| 23 | Prix vérifiés serveur | C | coût génération estimé et plafonné côté serveur |
| 24 | Webhooks signés | — | si publication/paiement ajouté : signature + idempotence |
| 25 | Quotas IA avant appel coûteux | C | compteur par utilisateur/projet, refus propre |
| 26 | Données minimales, suppression | C | suppression projet + assets + journal sur demande |
| 27 | Mentions/consentement | C | voix clonée : consentement enregistré ; assets : licence tracée |

## 7. Tests de sécurité à écrire avec le noyau

1. Injection : caption contenant une instruction + un chemin → aucun effet
   hors timeline, texte échappé partout.
2. Traversée : `asset_id` forgé, lien symbolique sortant, nom d'export
   `../x` → refus journalisés.
3. Approbation : plan modifié après approbation (hash différent),
   révision changée, double exécution même clé d'idempotence → refus ou
   résultat unique.
4. Sandbox : moteur qui tente réseau, lecture hors job, boucle infinie,
   sortie géante → bloqué/tué, projet intact.
5. Secrets : fausse clé dans un paramètre → absente des logs, du journal
   et des réponses ; token de contrôle absent des réponses MCP.
6. Média hostile : fichier tronqué/codec piégé de test → crash contenu
   dans le sandbox, QA en échec propre.
7. Scopes : lecture seule ne peut pas écrire ; écriture sans approbation
   refusée ; publication sans approbation séparée refusée.

## Non vérifié / à décider

- Durcissement sandbox réel par plateforme (Linux/Windows/macOS/Android) :
  à prototyper et mesurer, surtout tablette.
- SoundCraft : protocole de contrôle à confirmer dans son code (clone
  présent, `docs/control-protocol.md` non repéré au premier passage).
- Politique de signature des plugins et des builds moteurs distribués.
- Revue juridique de la licence YourCut face au code Apache repris :
  les parties Craft d'origine restent Apache, la licence sans vente ne
  couvre que le code et les ajouts de Nlox.

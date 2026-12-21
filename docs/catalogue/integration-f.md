# Vague F — Plan d'intégration interface / connexion / native

Instantané : 2026-12-21 ~15:48 CET. Zone exclusive de cette tranche :
ce fichier. Tout le reste lu en lecture seule, aucun code touché,
aucun commit. Des agents parallèles écrivaient pendant la lecture
(matrice régénérée, `p1_interface/`, `p1_connexion/`) : re-vérifier
les compteurs avant de lancer les lots.

Règle d'ordre héritée, non négociable dans ce plan : le branchement
de `yourcut.*` dans le MCP Quantum unique reste la **toute dernière
étape**, quand tout le reste est fini et prouvé. La vague F prépare
et prouve les surfaces ; elle n'active ni le scope
`quantum:yourcut:*` ni le déploiement MCP.

## 1. Périmètre et état honnête

Ids **1026–1110** du catalogue (domaines 22 Interface et ergonomie,
23 Sécurité et protection des données, 24 Accessibilité et
compatibilité matérielle), soit **85 fonctionnalités**. Comptage
recalculé depuis `agents/*.json` et `MATRICE-1320.md` (cohérents,
1320 lignes, 0 `en_attente_agent`) :

| Domaine | Ids | `codee_non_prouvee` | `a_creer` | `materiel_cloud_licence` | `disponible_prouvee_ia` |
|---|---|---:|---:|---:|---:|
| 22 Interface | 1026–1055 (30) | 19 | 10 | 1 | 0 |
| 23 Sécurité / connexion | 1056–1080 (25) | 15 | 8 | 2 | 0 |
| 24 Accessibilité / natif | 1081–1110 (30) | 21 | 9 | 0 | 0 |
| **Total vague F** | **85** | **55** | **27** | **3** | **0** |

Lecture : rien n'est prouvé bout en bout via l'outil IA dans ce
périmètre. Les 55 `codee_non_prouvee` sont surtout de la logique pure
des agents 117–127 (`yourcut/catalogue/agent_117/` … `agent_127/`,
specs + fonctions testées en isolation) **non branchée** aux surfaces
réelles ; les 27 `a_creer` n'ont même pas cette logique complète.
La vague F est donc une vague de **branchement + preuves sur surface
réelle**, pas une vague de nouvelles specs.

## 2. Surfaces existantes à brancher (pas à réécrire)

- **PWA web** (`yourcut/web/`) : 5 vues (projets démo en lecture
  seule, timeline simulée, templates, Connexion Quantum, à propos),
  responsive 390/768/1280, clair/sombre bleu royal translucide,
  hors-ligne. C'est une coquille de consultation, pas encore
  l'éditeur : tout branchement interface doit dire s'il vise la PWA,
  les apps natives, ou les deux via un modèle partagé.
- **3 apps natives egui** (Montage / Effets / Audio, `craft/`) :
  fond royal et captures Linux clair/sombre existent
  (`docs/captures-linux/`, dont l'échec historique Montage clair
  identique au sombre, corrigé depuis selon les captures 10–15).
  Aucun écran Connexion Quantum natif branché ; les accroches sont
  identifiées dans `docs/connexion/interface.md` §2.
- **Connexion** : prototype local fail-closed
  (`yourcut/connexion/`, modèle + faux backend + accueil premier
  lancement), contrat pur (`yourcut/quantum_connection/`), spec
  complète (`docs/connexion-quantum.md`, `docs/connexion-quantum/`,
  `docs/connexion/`). Bloquant connu et assumé : client OAuth
  officiel **non pré-enregistré** côté Quantum (`clientId: null`
  dans `yourcut/web/app.js`, bouton désactivé, aucun appel réseau) ;
  le DCR libre est refusé pour l'app officielle (usurpable).
- **Packaging** (`packaging/`) : identité unique, Linux
  (desktop/MIME/nfpm/Flatpak), macOS DMG non signé, Windows MSI en
  debug ; release test v0.1.0-test publiée (tarball Linux + DMG).
  Minutes GitHub Actions du mois épuisées : **local d'abord**,
  aucun nouveau run sans décision.
- **En cours en parallèle** (ne pas dupliquer, à intégrer quand
  livrés) : gate pixel/contraste `yourcut/catalogue/p1_interface/`
  et contrat `yourcut/catalogue/p1_connexion/`.

## 3. Principe d'intégration : 6 couches, pas 85 branchements

Chaque fonctionnalité se branche sur une couche partagée ; un lot
livre une couche prouvée sur les surfaces, puis les ids qui en
dépendent changent de statut — jamais l'inverse.

1. **Tokens / thème** : source unique `yourcut/theme/quantum.royal.json`
   projetée vers PWA (CSS) et egui (3 apps) ; clair/sombre,
   personnalisation bornée par garde de contraste WCAG.
2. **Layout / préférences** : modèle de disposition versionné
   (panneaux, onglets, toolbar, zoom, densité), persistance par
   profil/projet, restauration avec repli si écran/panneau absent.
   Jamais de chemin libre ni de secret dans les prefs.
3. **Actions typées** : menus, raccourcis, glisser-déposer,
   recherche — tout passe par des actions nommées et bornées ;
   destructif = approbation du plan exact (un scope accordé ne vaut
   jamais approbation d'écriture).
4. **Connexion / sessions** : OAuth 2.1 + PKCE navigateur système,
   page d'auth Quantum unique, tokens au coffre OS (jamais
   environnement, fichier, journal, bundle), révocation locale
   immédiate même hors-ligne.
5. **Plateforme / native** : détection capacités (écrans, DPR,
   entrées, GPU, stockage) en lecture seule, repli logiciel honnête
   affiché dans l'UI quand le matériel est absent.
6. **Gate accessibilité** : clavier seul, lecteur d'écran, cibles
   ≥ 48 px, contraste, reduced-motion, texte 200 % — appliqué à
   chaque lot, pas en fin de vague.

## 4. Lots, ordre et preuves exigées

Ordre = dépendances réelles. F1–F4 (interface) et F6 (sécurité
locale) peuvent avancer en parallèle par zones exclusives ; F5
prépare tout mais son activation live attend la fin ; F7–F8
dépendent de matériel/décisions et ne bloquent pas F1–F6.

### F1 — Thème clair/sombre et couleurs (1026–1029, 1083–1085)
Brancher `theme_set` / `theme_customize` / `color_set` (agent_117)
sur PWA + 3 apps egui ; sélecteur de couleur libre avec refus si
contraste < 4,5:1 ; contraste élevé (`prefers-contrast`,
forced-colors), taille de texte réglable, réduction des animations.
Preuves : captures clair **et** sombre des 3 apps + PWA
390/768/1280, gate pixel (Δ luminance, part de pixels clairs —
le bug Montage clair ne doit pas régresser), audit ratios de tous
les tokens. Sortie : 1026–1028 prouvées sur surface ; 1029 seulement
si le sélecteur libre est réellement branché.

### F2 — Layout, fenêtres, panneaux, toolbar (1030–1031, 1035–1038, 1046–1047, 1051–1054)
Splitters accessibles clavier/tactile sur `PanelLayout` (agent_118),
groupes d'onglets/dock/flottant, menus contextuels par contexte,
glisser-déposer avec alternative clavier et `validate_drop` avant
application, éditeur toolbar/boutons (connus uniquement),
panneaux repliables, sauvegarde/restauration de disposition
versionnée, DPR réel 1x/2x/3x. Multi-écrans (1053,
`materiel_cloud_licence`) : code fenêtres natives + QA sur matériel
réel seulement, sinon reste honnêtement non prouvé.
Preuves : capture avant/après par surface, redémarrage =
disposition restaurée, écran absent = repli sans perte.

### F3 — Navigation, recherche, prise en main, i18n (1032–1034, 1039–1045, 1050, 1055)
Onglets et recherche globale sur projet réel, registre de paramètres
cherchable (1034, `a_creer`), raccourcis affichés, infobulles,
tutoriels/guides/onboarding, récents, favoris (logique agent_119 à
brancher web + desktop), notifications avec consentement et
permission refusée gérée, interface multilingue FR/EN/NL minimum
(1050, `a_creer` : extraction des chaînes, pluriels, captures par
langue — la parité i18n native a des trous connus, voir
`docs/i18n-parite.md`).
Preuves : parcours clavier seul complet, captures téléphone/bureau
par langue, aucun tutoriel qui promet une fonction non branchée.

### F4 — Tactile, clavier, accessibilité (1048–1049, 1081–1082, 1086–1088)
Mode tactile et zones ≥ 48 px y compris timeline, ordre de focus
visible sans piège modal, noms accessibles partout, test lecteur
d'écran réel + alternative textuelle timeline/clips, sous-titrage
accessible (réglages lecteur, VTT sélectionnable, vitesse/contraste
sur export réel).
Preuves : QA appareil réel téléphone/tablette (pas seulement
émulation), audit clavier seul filmé/capturé, rapport lecteur
d'écran. Sans appareil réel, ces ids restent `codee_non_prouvee`.

### F5 — Connexion, sessions, permissions, liens (1056–1061, 1076–1078)
Brancher l'écran Connexion (PWA déjà maquettée, natif à porter via
les accroches `docs/connexion/interface.md` §2) sur le prototype
`yourcut/connexion/` puis, seulement en toute fin de vague et après
décision d'activation : client OAuth pré-enregistré, sessions
serveur réelles, déconnexion à distance prouvée sur 2 appareils,
rôles par utilisateur **et** par projet appliqués à chaque outil,
liens partagés à expiration obligatoire (jamais perpétuels par
défaut, jeton jamais réaffiché en clair). 2FA (1057) : statut lu du
compte Quantum, enrôlement par l'utilisateur seul, jamais via IA.
Preuves : aucun mot de passe/code à coller dans l'app, domaine
d'auth affiché avant ouverture, révocation = accès refusé sans
oracle, projets locaux intacts après révocation.

### F6 — Sécurité locale, secrets, chiffrement, import (1062–1075, 1079–1080 ; 16 ids)
Coffre OS réel (Keychain / Credential Manager / Secret Service,
refus de persister sans trousseau plutôt que fichier en clair),
chiffrement au repos et des sauvegardes par bibliothèque auditée
avec test de non-lecture et restauration avec/sans clé, contrôle
des transferts branché aux chemins import/export réels, suppression
sécurisée via `asset_id` + confirmation UI, historique d'accès et
journal d'audit exposés en lecture, statut de clé API sans valeur,
vérification d'extensions et de fichiers importés (exécutable
refusé, accepté par contenu), isolation projet testée en IDOR,
médias privés sans fuite de chemin/URL, registre de droits par
asset bloquant l'export commercial sans droits (1080).
Stockage cloud (1065) : seulement avec fournisseur choisi par Nlox
et chiffrement client, sinon reste `materiel_cloud_licence`.
Preuves : import hostile refusé bout en bout, aucun secret dans
logs/bundle/sauvegardes/environnement des moteurs.

### F7 — Natif OS et architectures (1089–1094, 1110)
Windows : MSI installé et lancé sur Windows réel, montage/export
prouvés (signature Authenticode = décision Nlox, payante).
macOS : DMG sur Mac réel Intel + Apple Silicon (notarisation =
décision Nlox). Linux : tarball sur 2–3 distros propres.
Android/iPadOS/tablettes : PWA installée et testée sur appareils
réels — **ne pas annoncer d'app native** tant qu'aucun APK/IPA
n'existe ; décider explicitement PWA-only ou natif. ARM64 : builds
linux aarch64 + windows arm64, matrice arch × OS publiée, pas de
promesse sans artefact.
Preuves : installeur + SHA256 + lancement + export par OS ;
local d'abord (minutes GitHub épuisées), un seul run de
confirmation quand les minutes reviennent.

### F8 — Entrées, matériel, GPU, stockage (1095–1110 hors F7)
Souris/tactile prouvables en QA réelle ; tablette graphique
(pressure/tilt), surface de contrôle MIDI/HID, clavier de montage,
moniteurs externes, cartes d'acquisition, caméras pro, micros USB,
interfaces audio, disques réseau/NAS, GPU NVIDIA/AMD/Intel :
chaque id exige le matériel réel correspondant et une mesure
(latence, canaux, gain d'encodage vérifié ffprobe, reprise après
coupure réseau). Sans matériel : énumération lecture seule +
repli honnête dans l'UI, statut inchangé. Identifiants NAS/réseau
uniquement au coffre, jamais en URL ni log.

Couverture vérifiée par script : F1–F8 forment une partition
disjointe des 85 ids 1026–1110, sans trou ni doublon
(F1: 7, F2: 12, F3: 12, F4: 7, F5: 9, F6: 16, F7: 7, F8: 15).
Le gate accessibilité (couche 6) s'applique à tous les lots sans
compter double dans cette partition.

## 5. Critères de sortie de la vague F

- Un id ne passe `disponible_prouvee_ia` que sur preuve bout en
  bout via l'outil IA sur surface réelle (capture, appareil,
  installeur, ou refus de sécurité démontré) — jamais sur la seule
  logique pure des agents 117–127.
- Matrice régénérée (`build_matrix.py`) seulement après chaque lot
  prouvé, avec la preuve nommée par id ; aucun statut gonflé.
- Outils IA au nom machine-readable pur (corriger au passage
  `yourcut.share_link_create (expires_at obligatoire)`, id 1077) ;
  outils partagés (`a11y_audit`, `compatibility_check`,
  `hardware_list`, `platform_support`) avec paramètre discriminant
  explicite avant tout routage MCP.
- Clair/sombre, 390/768/1280, clavier seul et reduced-motion
  vérifiés à chaque lot d'interface, pas seulement en F4.
- Aucun secret nouveau dans le dépôt, aucun achat, aucune signature
  payante sans décision Nlox ; MCP Quantum toujours en dernier.

## 6. Décisions qui appartiennent à Nlox (bloquantes nommées)

1. Pré-enregistrement du client OAuth officiel YourCut côté Quantum
   (débloque l'activation F5 ; sans lui, bouton désactivé assumé).
2. Fournisseur cloud éventuel (1065) et hébergement des liens
   partagés (1076–1077) — compte et coût éventuel.
3. Signatures payantes : Authenticode Windows, notarisation macOS.
4. Android/iPadOS : PWA-only assumée ou app native à construire.
5. Matériel de preuve F8 : ce qui n'existe pas chez Nlox reste
   non prouvé, sans promesse commerciale correspondante.
6. Relecture juridique licence/droits (1080) avant toute annonce
   de blocage d'export ou de distribution stores.

## 7. Non vérifié par cette tranche

Aucun test exécuté, aucune GUI lancée, aucun appareil réel, aucun
installeur produit : ce plan repose sur la lecture du catalogue,
de la matrice régénérée, des specs connexion/interface/packaging et
de l'état du dépôt au 2026-12-21 ~15:48 CET. Les lots F1–F8 restent
à exécuter et prouver ; les compteurs bougeront avec les agents
parallèles (`p1_interface`, `p1_connexion` notamment).

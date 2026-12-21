# Décisions à trancher par Nlox — YourCut

Date : 2026-12-21. Compilation **en lecture seule** de
`synthese-p0-p1.md`, `integration-a.md`, `integration-c.md`,
`integration-f.md`, `qa-outils-91-150.md` et `checkpoint-git.md`
(dans `docs/catalogue/`). Aucun commit.

**16 décisions : 8 P0 + 8 P1.** Deux P1 sont des validations groupées
(vague A = 4 sous-choix, vague C = 3 sous-choix) pour répondre en une
fois. Réponse possible au format `P0-1 A, P0-2 A, …` ou simplement
« oui aux recommandations P0 ».

- **P0** = bloque la sécurité, la distribution, la sauvegarde du
  travail ou le branchement suivant. À trancher avant de coder la suite.
- **P1** = bloque une vague ou une fonction précise, mais le reste peut
  avancer sans elle.

Déjà décidé, **non redemandé ici** : le MCP `yourcut.*` dans le MCP
Quantum unique reste la toute dernière étape ; aucun achat sans accord ;
style bleu royal translucide.

---

## P0 — À trancher d'abord

### P0-1. Sauvegarder tout le travail local dans git maintenant ?

- **Question** : autoriser les commits découpés proposés par
  `checkpoint-git.md` (licences, CI, Craft par crate, moteurs, web, MCP,
  catalogue code, docs catalogue, packaging), puis le push ?
- **Options** : A) oui, commits découpés + push, captures PNG exclues en
  attendant P1-8 ; B) commits locaux seulement, pas de push ;
  C) attendre.
- **Recommandation** : **A**. Au checkpoint : 211 fichiers modifiés
  (+9 492 lignes) + 899 non suivis (18,1 Mio), 0 stagé, 0 commit
  d'avance — tout le catalogue 1320 n'existe que sur cette machine.
- **Si non tranché** : un remplacement/perte de VM, un `git clean` ou un
  reset efface tout, sans récupération possible. C'est le risque le plus
  urgent de la liste.

### P0-2. Fermer les portes d'exécution : CLI et MCP internes Craft

- **Question** : dans les binaires livrés, que deviennent les 3 CLI
  (`exec`/`run`/`script`/`mcp` à id libre) et les MCP internes Craft,
  qui contournent aujourd'hui scope + plan + approbation ?
- **Options** : A) CLI en helper privé hors PATH + MCP internes retirés
  du livré (brut et opt-in `YOURCUT_CRAFT_RAW_COMMANDS` supprimés) ;
  B) CLI humaine typée publique + MCP internes en profil restreint ;
  C) garder l'existant.
- **Recommandation** : **A** (profil compilé fail-closed, manifeste
  packaging audité en CI, preuves sur binaires release). Une CLI typée
  publique pourra revenir plus tard, bornée.
- **Si non tranché** : la garantie « toute écriture IA est approuvée »
  reste fausse pour le produit livré (vraie pour le seul canal MCP
  unique) et chaque fonction branchée ensuite reste contournable.
  Aucune annonce publique de cette garantie avant preuve sur binaires.

### P0-3. Une seule approbation signée pour tous les gestes + mode hors-ligne

- **Question** : remplacer les 4 mécanismes actuels (assertion serveur,
  pont appareil sans preuve crypto, nonce d'aperçu en mémoire,
  approbation publish sur hash) par **une** assertion signée serveur
  Quantum (Ed25519/JWKS) portant `plan_hash` (+ `pair_hash` /
  `output_sha256` selon le geste) et **un** magasin anti-rejeu `jti`
  durable partagé ? Et hors-ligne : clé d'appareil étiquetée, ou refus ?
- **Options** : A) assertion unique + hors-ligne limité au local par clé
  d'appareil, publish/enhanced refusés hors-ligne ; B) assertion unique
  + tout refusé hors-ligne ; C) garder les 4 mécanismes.
- **Recommandation** : **A**. Même logique pour les jobs : le store
  persistant des aperçus devient le socle unique (export, captions,
  templates, IA média), sinon chaque branchement réinvente
  idempotence/reprise.
- **Si non tranché** : identité déclarative spoofable, chemin réel mort
  en `approval_unverified`, jeton export en clair au journal — et on
  peut approuver un plan puis en exécuter un autre.

### P0-4. Consentement voix : v3 seul, avec ré-attestation ?

- **Question** : le lot captions n'accepte que le consentement v2, le
  lot voix livre la v3 (liée au compte Quantum, révocation signée) et
  refuse v1/v2. Un seul schéma doit survivre, empreinte audio comprise.
- **Options** : A) v3 seul, ré-attestation des voix existantes, gate
  captions alignée v3 ; B) accepter v2 et v3 en parallèle ;
  C) rester en v2.
- **Recommandation** : **A** (recommandation du lot voix). Kokoro, sans
  clonage, peut avancer sans attendre.
- **Si non tranché** : brancher les deux lots tels quels = clonage
  impossible ou double schéma, rejeu inter-comptes possible en v2.
  Aucun clonage branché avant cette décision. Valeur juridique/RGPD à
  valider séparément (voir P0-6).

### P0-5. Export : débit Mbps promis ou qualité CRF livrée ?

- **Question** : les presets promettent un débit en Mbps, le moteur
  livre du CRF. Un seul des deux doit être écrit partout (presets, QA,
  docs).
- **Options** : A) CRF (qualité constante), promesse Mbps retirée, QA
  qui mesure le débit/taille réels ; B) Mbps imposé partout, moteur et
  QA alignés dessus.
- **Recommandation** : **A** — meilleure qualité à taille égale pour les
  Shorts, tailles adaptées au contenu. B seulement si des tailles
  prévisibles avant rendu sont prioritaires.
- **Si non tranché** : 0 route d'export sur 7 n'est `ready` (toutes
  `blocked`) et le pipeline export ne peut pas être prouvé route par
  route.

### P0-6. FFmpeg et licences : quoi embarquer, et relecture avant distribution

- **Question** : FFmpeg est absent de `packaging/` (dépendance système
  non déclarée). L'embarquer épinglé (version + SHA binaire et sources,
  licences/notices GPL dans l'installeur), ou dépendance système
  déclarée avec repli honnête ? Et valider la relecture
  licence/droits (y compris registre de droits par asset, id 1080)
  avant toute distribution ou téléchargement de moteur IA ?
- **Options** : A) FFmpeg embarqué épinglé + sources/notices, aucune
  distribution avant relecture licence complète ; B) FFmpeg système
  déclaré, même relecture ; C) distribuer d'abord, licences après.
- **Recommandation** : **A**. C est à exclure : les licences IA média
  sont toutes `licence_verified=False` (aucun moteur
  embarquable/téléchargeable en l'état) et le document `p1-licence`
  était absent au moment de la synthèse — à relire croisé avec export
  et IA média avant de distribuer.
- **Si non tranché** : pas d'installeur honnête ni de distribution
  défendable ; les moteurs IA média restent bloqués par design.

### P0-7. Registre canonique des outils IA : geler et normaliser les noms

- **Question** : les agents 91–150 proposent 433 noms d'outils distincts
  (dont 114 en `yourcut.<ns>.<nom>`, incompatibles avec le registre réel
  plat de 38 outils), avec homonymes incompatibles (`render_estimate`
  = taille disque **et** temps de rendu ; `qa_report` réclamé par 17
  fonctionnalités). Geler tout nouvel enregistrement `yourcut.*` de
  cette tranche et arbitrer un registre canonique unique ?
- **Options** : A) gel + convention unique plate anglaise
  `yourcut.<domaine>_<verbe>` (verbe obligatoire, `_plan` = simulation
  sans effet, pas de `_manage`, pas de noms français), un outil par
  famille avec valeurs en argument (`export_create(format=…)`,
  `publish_create(platform=…)`, `qa_check(kind=…)`), vocabulaire figé
  `qa` (pas `qc`), `preset` (pas `profile`), `integration_*`, table
  d'alias ancien → canonique, contrôle automatique au générateur de
  matrice ; B) enregistrer au fil de l'eau et renommer plus tard ;
  C) un outil par format/plateforme/genre comme proposé.
- **Recommandation** : **A** (recommandations QA). Objectif : ramener
  433 noms à quelques dizaines.
- **Si non tranché** : le MCP passerait de 38 à ~456 outils
  inchoisissables par une IA, et chaque vague d'agents ré-émettra les
  mêmes doublons. Bloque tout branchement MCP de la tranche 91–150.

### P0-8. Pré-enregistrer le client OAuth officiel YourCut côté Quantum

- **Question** : la connexion est bloquée par `clientId: null` (bouton
  désactivé, aucun appel réseau ; le DCR libre est refusé car
  usurpable). Pré-enregistrer le client officiel (OAuth 2.1 + PKCE,
  page d'auth Quantum unique, tokens au coffre OS) ?
- **Options** : A) oui, pré-enregistrement officiel ; B) attendre, la
  connexion reste une maquette fail-closed ; C) DCR libre.
- **Recommandation** : **A** pour préparer, activation live seulement en
  fin de vague F (et MCP Quantum toujours en dernier). C est à exclure.
- **Si non tranché** : pas de sessions réelles, pas de révocation
  prouvée, pas d'approbation serveur (P0-3) ni de registre de
  consentement voix provisionné (P0-4) — toute la chaîne identité
  attend.

---

## P1 — À trancher par vague

### P1-1. Vague A (montage IA) : valider les 4 propositions ?

- **Question** : (1) transitions à adjacence stricte (lot rejeté si
  non adjacentes, l'IA retire/repose dans le même lot) plutôt que
  tolérance/ripple ; (2) keyframes en `at_ms` relatif au début du clip
  plutôt qu'absolu timeline ; (3) vitesse = durée timeline recalculée
  sans ripple (rejet si le voisin est écrasé) plutôt que métadonnée
  seule ; (4) texte à l'écran limité à `template_id` + `position` en
  vague A (pas de police/couleur/taille libres).
- **Options** : A) valider les 4 ; B) valider avec exceptions à nommer.
- **Recommandation** : **A**.
- **Si non tranché** : transitions, keyframes, texte et vitesse restent
  `write_not_available` côté IA (schémas MCP présents, aucun kind
  catalogue) et la vague A ne peut pas coder.

### P1-2. Vague C (audio IA) : valider approbation, presets et ordre ?

- **Question** : (1) approbation **plan** (pas renforcée) pour ducking
  et restauration — nouvel asset local, original intact, aucun envoi
  externe ; (2) restauration en presets nommés (`dialogue_clean`,
  `noise_reduce`, `declick`, `hum_remove`, `voice_enhance`) +
  paramètres bornés, un seul outil ; (3) ordre meters d'abord
  (lecture seule, sert à choisir les fenêtres voix/bruit), puis
  ducking, puis restauration.
- **Options** : A) valider les 3 ; B) ducking d'abord si la priorité
  produit est le mix voix+musique des Shorts ; C) approbation renforcée.
- **Recommandation** : **A** (B acceptable sans autre changement).
- **Si non tranché** : les moteurs FFmpeg prouvés (ducking, restauration)
  restent sans outil IA ; le lien plan→job et le pont bundle→asset,
  prérequis communs, attendent aussi.

### P1-3. Langue par défaut de l'interface

- **Question** : défaut `system` (langue de l'appareil) ou `fr` forcé ?
  Contexte : FR jamais prouvé actif (Audio sans catalogue fr), Montage
  clair cassé mesuré (deux sources de vérité), parité FR/EN/NL à faire.
- **Options** : A) `system` avec repli `fr`, preuve `fr_BE` exigée ;
  B) `fr` par défaut partout.
- **Recommandation** : **A**.
- **Si non tranché** : l'interface P1 (source unique du mode
  d'apparence, migration des profils cassés, identité YourCut) ne peut
  pas être fermée ni prouvée pixel avant release publique.

### P1-4. Cloud et liens partagés : fournisseur, hébergement, coût

- **Question** : stockage cloud (id 1065) et liens partagés à expiration
  (ids 1076–1077) supposent un fournisseur et un hébergement choisis par
  Nlox, avec coût éventuel et chiffrement client.
- **Options** : A) pas de cloud pour l'instant (local d'abord, ids en
  `materiel_cloud_licence` assumés) ; B) choisir un fournisseur
  maintenant.
- **Recommandation** : **A**.
- **Si non tranché** : ces ids restent non prouvés, sans promesse
  commerciale — le reste de la vague F avance.

### P1-5. Signatures payantes Windows/macOS

- **Question** : Authenticode (Windows) et notarisation (macOS) sont
  payantes ; les installeurs actuels sont non signés (MSI en debug,
  DMG non signé).
- **Options** : A) non signés pour les tests, décision d'achat avant
  distribution publique large ; B) signer dès maintenant.
- **Recommandation** : **A** (cohérent avec « aucun achat sans accord »).
- **Si non tranché** : avertissements SmartScreen/Gatekeeper pour les
  testeurs, pas de distribution stores — les preuves installeur par OS
  restent possibles en local.

### P1-6. Android/iPadOS : PWA seule ou app native ?

- **Question** : aucun APK/IPA n'existe ; la PWA est une coquille de
  consultation responsive, pas encore l'éditeur.
- **Options** : A) PWA-only assumée et testée sur appareils réels, ne
  pas annoncer d'app native ; B) construire une app native.
- **Recommandation** : **A** pour l'instant.
- **Si non tranché** : risque d'annoncer une app qui n'existe pas ; les
  lots interface/accessibilité ne savent pas quelle surface prouver.

### P1-7. Matériel de preuve (vague F8)

- **Question** : tablette graphique, surface MIDI/HID, moniteurs
  externes, cartes d'acquisition, caméras pro, micros USB, NAS, GPU
  NVIDIA/AMD/Intel : chaque id exige le matériel réel et une mesure.
  Qu'est-ce qui existe chez Nlox ?
- **Options** : A) lister le matériel disponible, le reste reste
  honnêtement non prouvé (énumération lecture seule + repli affiché) ;
  B) acheter/emprunter du matériel de test.
- **Recommandation** : **A**.
- **Si non tranché** : ces ids restent `codee_non_prouvee`, sans
  promesse correspondante — rien d'autre n'est bloqué.

### P1-8. Binaires git et patch orphelin

- **Question** : 35 PNG de captures + 1 `.ico` non suivis ; les
  committer gonfle l'historique git définitivement. Et
  `docs/mcp-quantum-yourcut-staged.patch`, patch orphelin non vérifié :
  appliquer ou supprimer ?
- **Options** : A) captures hors dépôt (manifeste + SHA à la place),
  `.ico` committé avec le packaging, patch examiné puis appliqué ou
  supprimé, jamais committé tel quel ; B) git-lfs pour les captures ;
  C) tout committer tel quel.
- **Recommandation** : **A**.
- **Si non tranché** : les captures restent fragiles comme le reste du
  non-suivi (voir P0-1) et le commit docs reste bloqué sur ce point.

---

## Non vérifié par cette compilation (explicite)

- Aucun code, binaire, serveur, média ou appareil n'a été exercé ici :
  seules les 6 sources nommées en tête ont été relues. Les chiffres
  cités (311 tests purs, 433 noms, 211 + 899 fichiers git) sont ceux des
  documents au 2026-12-21 ; des agents parallèles écrivaient pendant
  ces audits, les compteurs ont pu bouger.
- `p1-licence.md` était absent au moment de `synthese-p0-p1.md` : ses
  conclusions ne sont pas compilées ici. P0-6 devra être relu après sa
  parution, croisé avec export §7 et IA média.
- Les recommandations marquées comme telles sont celles des documents
  sources quand ils en donnent une ; sinon (P0-2, P0-5, P1-3 à P1-8)
  c'est la proposition la plus sûre au vu des sources, à confirmer par
  Nlox.

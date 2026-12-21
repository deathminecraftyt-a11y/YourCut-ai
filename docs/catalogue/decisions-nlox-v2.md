# Décisions à trancher par Nlox — YourCut (v2)

Date : 2026-12-21. Remplace `decisions-nlox.md` (v1) en intégrant, en
lecture seule : `p1-licence.md`, `plan-registre-outils.md`,
`qa-prouvees-ia.md` et `manifest-sauvegarde.md` (dans `docs/catalogue/`).
Aucun commit.

**20 décisions : 9 P0 + 11 P1.** La numérotation v1 est conservée ;
nouveaux en v2 : **P0-9** (honnêteté du compteur IA), **P1-9 à P1-11**
(collaboration, publication, marketplace dans le MCP).

**Réponse simple** — copier-coller et changer les lettres voulues :

```
P0-1 A, P0-2 A, P0-3 A, P0-4 A, P0-5 A, P0-6 A, P0-7 A, P0-8 A, P0-9 A,
P1-1 A, P1-2 A, P1-3 A, P1-4 A, P1-5 A, P1-6 A, P1-7 A, P1-8 A,
P1-9 A, P1-10 A, P1-11 A
```

Ou simplement « oui aux recommandations » (= tout en A). Chaque **A est
la recommandation**.

- **P0** = bloque la sécurité, la distribution, la sauvegarde du
  travail ou le branchement suivant. À trancher avant de coder la suite.
- **P1** = bloque une vague ou une fonction précise, mais le reste peut
  avancer sans elle.

Déjà décidé, **non redemandé ici** : le MCP `yourcut.*` dans le MCP
Quantum unique reste la toute dernière étape ; aucun achat sans accord ;
style bleu royal translucide.

## Ce qui change par rapport à la v1

- **P0-1** : chiffres du manifeste (instantané 2026-12-21 15:54:34 CET) :
  211 modifiés, **904 non suivis** (899 au checkpoint, écart = écritures
  concurrentes), HEAD `1709a719…`. Le manifeste contient des empreintes
  SHA-256 vérifiables mais **n'est pas une sauvegarde** ; sa procédure
  d'archive (785 fichiers catalogue à l'instantané) n'a pas été exécutée
  et ne couvrirait ni les 211 modifiés ni les ~120 autres non suivis.
- **P0-3** : preuve concrète ajoutée — `test_agent_loop` relancé :
  12 tests, **3 échecs** `approval_unverified` (fail-closed) ; 6 ids
  « prouvés IA » par plan sont à re-prouver (voir P0-9).
- **P0-5** : les exports H.264/HEVC/AV1 (ids 771–773) ne sont pas
  branchés en IA (`render_create` en `_NOT_WIRED`) : rétrogradation
  proposée en `moteur_separe` (P0-9).
- **P0-6** : `p1-licence.md`, absent en v1, est intégré : inventaire par
  crate mesuré (1 361 crates, 0 copyleft imposé parmi les sources
  retrouvées, 67 sources absentes non vérifiées), trou craft-libs,
  bundle installeurs prouvé par script sur 4 canaux sur 5, metainfo
  honnête (0 erreur, 4 avertissements assumés).
- **P0-7** : le plan de registre remplace la convention proposée en v1 :
  `yourcut.<objet>[_<qualificatif>]_<verbe>` (pas `<domaine>_<verbe>`),
  simulation = `_preview` (`_plan` **banni**), intégrations =
  `integration_handoff_create` (pas `integration_*` nu), route d'export
  unique = `render_create` existant (pas `export_create`), `qa_report`
  resserré au rapport stocké. Cibles chiffrées : 38 outils actuels,
  ~72 en V2, ~103 à maturité, **plafond dur 120** (le plan écrit aussi
  « ~102 » en §9.2 : écart d'une unité à corriger dans le plan).
- **P1-2** : normalisation (528) et mesure LUFS (553) confirmées non
  exposées à l'IA ; le futur `qa_check(kind=loudness)` du plan est la
  route de branchement.
- **Nouveaux** : P0-9 (23 → 16 `disponible_prouvee_ia`), P1-9/10/11
  (arbitrages §9.3/9.4/9.7 du plan de registre).

Actions **sans décision de Nlox** (coordinateur, dès que P0-6/P0-9 sont
tranchés) : copier NOTICE + LICENSE-MIT craft-libs dans `LICENSES/craft/`
(hash vérifiés dans `p1-licence.md` §3) et fermer le « trou connu » ;
documenter le choix permissif `r-efi`/`self_cell` ; renommer les
`ai_tool` fantômes des ids 2 et 74 ; ajouter les tests directs manquants
(135, 138, 139, 819) ; régénérer le manifeste juste avant toute copie.

---

## P0 — À trancher d'abord

### P0-1. Sauvegarder tout le travail local dans git maintenant ?

- **Question** : autoriser les commits découpés proposés par
  `checkpoint-git.md` (licences, CI, Craft par crate, moteurs, web, MCP,
  catalogue code, docs catalogue, packaging), puis le push ?
- **Options** : A) oui, commits découpés + push, captures PNG exclues en
  attendant P1-8 ; B) archive catalogue hors VM immédiate (procédure du
  manifeste, à régénérer : les compteurs bougent en direct) en attendant
  les commits ; C) commits locaux seulement, pas de push ; D) attendre.
- **Recommandation** : **A**. À l'instantané du manifeste : 211 fichiers
  modifiés, 904 non suivis, 0 stagé — tout le catalogue 1320 n'existe
  que sur cette machine. B seul ne couvre que le catalogue (785 fichiers
  à l'instantané), pas les 211 modifiés ni les ~120 autres non suivis :
  filet temporaire, pas un remplacement de A.
- **Si non tranché** : un remplacement/perte de VM, un `git clean` ou un
  reset efface tout, sans récupération possible. Le manifeste ne
  reconstruit rien. C'est le risque le plus urgent de la liste.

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
  en `approval_unverified` — mesuré le 2026-12-21 : 3 tests
  `test_agent_loop` sur 12 échouent exactement là-dessus (fail-closed,
  possiblement durcissement récent non encore adapté dans les tests) —
  jeton export en clair au journal, et on peut approuver un plan puis
  en exécuter un autre. Les ids 135–139 et 585 (P0-9) restent à
  re-prouver tant que cette suite n'est pas verte.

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
  `blocked`), le pipeline export ne peut pas être prouvé route par
  route, et côté IA l'export n'existe pas du tout : `render_create` est
  en `_NOT_WIRED` (refus typé, rien encodé), ids 771–773 à rétrograder
  en `moteur_separe` (P0-9). Le branchement IA suivra la route unique
  `render_create(container=…, video_codec=…)` du plan de registre
  (P0-7), avec `render_estimate_size` / `render_estimate_time` séparés.

### P0-6. FFmpeg et licences : quoi embarquer, et relecture avant distribution

- **Question** : FFmpeg est absent de `packaging/` (dépendance système
  non déclarée). L'embarquer épinglé (version + SHA binaire et sources,
  licences/notices GPL dans l'installeur), ou dépendance système
  déclarée avec repli honnête ? Et valider le programme licence mesuré
  par `p1-licence.md` avant toute distribution ou téléchargement de
  moteur IA ?
- **État mesuré (2026-12-21)** : licence YourCut v1.1 + carve-out Craft,
  `NOTICE` composite, `LICENSES/`, `THIRD-PARTY.md` (2 773 lignes =
  somme des 3 locks) existent, non commités. Inventaire par crate :
  1 361 crates externes uniques — 893 licence + texte présents, 398
  sans texte dans le crate (dont 235 craft-libs + forks egui/cpal/
  winit/winprint/craft-ai-integrations : notices à la racine amont,
  **non reproduites dans `LICENSES/`**), 3 choix permissifs à
  documenter (`r-efi`, `self_cell`), **67 sources absentes localement
  = licence non vérifiée**, 31 exceptions MPL-2.0 nommées, **0 copyleft
  imposé** parmi les sources retrouvées. Bundle licence embarqué par
  script sur 4 canaux (tarball, Flatpak, DMG, MSI) ; **deb/rpm (nfpm) =
  contrat seulement**, aucun script de stage. Metainfo : 0 erreur,
  4 avertissements assumés, dont `project_license` résumé (omet
  l'alternative MIT, les OFL-1.1, les MPL-2.0 — divulgués dans la
  description) et `metadata_license` CC0-1.0 (métadonnées seules).
- **Options** : A) FFmpeg embarqué épinglé + sources/notices, aucune
  distribution avant : copie des notices craft-libs/forks (hash
  vérifiés), choix permissifs documentés, `cargo deny` vert en CI
  (couvre les 67 sources absentes), notices par paquet type
  `cargo about` avant release binaire publique, listing réel de chaque
  artefact installeur, stage nfpm créé ou canal deb/rpm retiré des
  promesses, relecture licence complète (registre de droits par asset,
  id 1080, compris) ; expression store et CC0 tranchés au moment du
  choix de store (P1-5), en ajoutant au minimum `AND OFL-1.1 AND
  MPL-2.0` si le store l'exige. B) FFmpeg système déclaré, même
  programme licence. C) distribuer d'abord, licences après.
- **Recommandation** : **A**. C est à exclure : les licences IA média
  sont toutes `licence_verified=False` (aucun moteur
  embarquable/téléchargeable en l'état).
- **Si non tranché** : pas d'installeur honnête ni de distribution
  défendable ; les moteurs IA média restent bloqués par design ; le
  trou craft-libs (247 lignes de lock) reste ouvert.

### P0-7. Registre canonique des outils IA : valider le plan et ses 4 arbitrages

- **Question** : valider `plan-registre-outils.md` entier ? Il résorbe
  ~1 157 noms proposés sur le catalogue entier (433 pour la seule
  tranche 91–150, dont 114 en `yourcut.<ns>.<nom>`) en : 38 outils
  actuels gelés, ~72 en V2, ~103 à maturité, **plafond dur 120** ;
  convention plate anglaise `yourcut.<objet>[_<qualificatif>]_<verbe>`,
  verbe dans une liste fermée, simulation = `_preview` (`_plan`,
  `_manage`, noms français, suffixes-valeurs bannis) ; une valeur
  (format, codec, plateforme, genre…) = un argument `enum`, jamais un
  outil ; familles : export +9 net autour de `render_create`,
  publication 7 outils, collaboration 13, QA 3 nouveaux (`qa_check`,
  `qa_file_check`, `qa_catalog_list`) ; alias ancien → canonique jamais
  exposés au MCP ; contrôle anti-doublon automatique dans la matrice
  (8 règles, fixtures = les 8 conflits P0 de l'audit) ; divulgation
  progressive (cœur par défaut, groupes opt-in). Les 4 arbitrages
  inclus dans le A : (1) `qa` gagne contre `qc` (alias déprécié
  partout, agents 1–90 compris) ; (2) plafond 120 / cible ~103
  acceptés ; (3) les 7 noms hérités sans verbe final (`qa_report`,
  `render_status`, `effect_catalog`…) sont **gelés**, pas renommés,
  sémantique resserrée ; (4) presets **immuables** (`preset_create` /
  `preset_delete`, modifier = créer une version, pas d'`update`).
- **Options** : A) valider le plan + les 4 arbitrages ci-dessus, gel de
  tout nouvel enregistrement maintenu jusqu'à la mise en place du
  registre et du contrôle matrice ; B) valider avec exceptions à
  nommer (arbitrage par arbitrage) ; C) enregistrer au fil de l'eau et
  renommer plus tard.
- **Recommandation** : **A** (plan et recommandations QA). C est à
  exclure.
- **Si non tranché** : le MCP passerait de 38 à des centaines d'outils
  inchoisissables par une IA, et chaque vague d'agents ré-émettra les
  mêmes doublons. Bloque tout branchement MCP de la tranche 91–150.
  Les arbitrages collaboration / publication / marketplace du plan
  (§9.3/9.4/9.7) sont séparés en P1-9/10/11 : ils ne bloquent pas le
  registre.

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

### P0-9. Honnêteté du compteur IA : appliquer les 7 rétrogradations ? *(nouveau v2)*

- **Question** : `qa-prouvees-ia.md` a confronté les 23
  `disponible_prouvee_ia` au code MCP/core et à des tests relancés
  (52 tests lecture/opérations OK ; `test_agent_loop` 12 tests,
  3 échecs `approval_unverified`, voir P0-3). Verdict : **16 garder**
  (dont 2 sous correction de nom obligatoire : id 2
  `project_open` → `project_get`, id 74 `media_missing_report` →
  `qa_report`, les deux `ai_tool` actuels n'existent pas) et
  **7 rétrograder** : 73 détection de fichiers, 528 normalisation,
  553 LUFS, 819 ratio 16:9 → `codee_non_prouvee` ; 771 H.264,
  772 HEVC, 773 AV1 → `moteur_separe`. Appliquer, avec la règle
  intermédiaire de la QA (équivalent réel prouvé + renommage acceptés,
  preuve indirecte acceptée pour 135/138/139 à charge d'ajouter les
  tests directs manquants, idem 819 trivial à re-promouvoir) ?
- **Options** : A) appliquer les 7 rétrogradations + 2 renommages,
  compteur 23 → 16, tests directs ajoutés, ids 135–139/585 re-prouvés
  dès que `test_agent_loop` repasse au vert (sinon rétrogradés à leur
  tour) ; B) règle stricte : un appel MCP direct réussi par outil
  nommé exigé, compteur 9–11 ; C) garder les 23 tels quels.
- **Recommandation** : **A** (recommandation de la QA). C est à
  exclure : 7 statuts ne correspondent à aucun outil IA branché.
- **Si non tranché** : le catalogue et toute annonce publique
  sur-vendent l'IA réelle (export, LUFS, normalisation inexistants
  côté IA), et les branchements P0-5/P1-2 partent d'une base fausse.
  Aucun JSON n'a encore été modifié : ce sont des recommandations.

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
  prérequis communs, attendent aussi. Confirmé par la QA v2 :
  normalisation (528, rejetée par `effect_add`) et mesure LUFS (553,
  `qa_report` ne mesure rien, `analyze.py` non branché) sont dans le
  même cas — leur route canonique est `qa_check(kind=loudness)` pour
  la mesure (P0-7), un outil d'écriture borné pour la normalisation.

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
- **Recommandation** : **A** (cohérent avec P1-9 : collaboration
  `ui_only` d'abord).
- **Si non tranché** : ces ids restent non prouvés, sans promesse
  commerciale — le reste de la vague F avance.

### P1-5. Signatures payantes Windows/macOS

- **Question** : Authenticode (Windows) et notarisation (macOS) sont
  payantes ; les installeurs actuels sont non signés (MSI en debug,
  DMG non signé).
- **Options** : A) non signés pour les tests, décision d'achat avant
  distribution publique large ; B) signer dès maintenant.
- **Recommandation** : **A** (cohérent avec « aucun achat sans accord »).
  Indépendamment : à chaque release, prouver le **listing réel** de
  chaque artefact (bundle licence inclus, P0-6) — un script qui copie
  n'est pas un installeur qui contient.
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
- **Recommandation** : **A**. Le manifeste de sauvegarde v2 ne couvre
  pas les captures (elles sont dans les ~120 non suivis hors catalogue) :
  il leur faut leur propre manifeste + archive si elles restent hors git.
- **Si non tranché** : les captures restent fragiles comme le reste du
  non-suivi (voir P0-1) et le commit docs reste bloqué sur ce point.

### P1-9. Collaboration dans le MCP : `ui_only` d'abord ou groupe opt-in ? *(nouveau v2)*

- **Question** : le plan de registre prévoit 13 outils
  `collab_*`/`comment_*`/`share_link_*` qui exposent des données
  d'autres personnes (rôles, commentaires, liens partagés, verrous,
  revues). Les brancher en groupe opt-in, ou garder la collaboration
  `ui_only` dans un premier temps (présence/notifications déjà
  `ui_only` dans le plan) ?
- **Options** : A) `ui_only` d'abord, groupe opt-in seulement après
  identité (P0-8), approbation signée (P0-3) et décision cloud (P1-4) ;
  B) groupe opt-in dès la vague collaboration, scope renforcé sur
  rôles et liens.
- **Recommandation** : **A** — sans comptes ni cloud tranchés, ces
  outils n'ont pas de surface réelle à prouver.
- **Si non tranché** : la famille collaboration du registre (13 des
  ~72 outils V2) ne peut pas être branchée ni comptée comme surface IA.

### P1-10. Publication par IA : envoi direct ou préparation du paquet ? *(nouveau v2)*

- **Question** : `publish_create(platform=youtube|tiktok|…,
  visibility=draft|unlisted|public, schedule_at?)` enverrait sur les
  comptes externes de l'utilisateur. Autoriser l'envoi réel par IA
  (approbation renforcée dès `visibility=public` ou programmation), ou
  limiter le MCP à préparer le paquet (métadonnées, miniature, fichier)
  et laisser l'envoi à l'utilisateur ?
- **Options** : A) préparation du paquet d'abord, envoi par
  l'utilisateur ; envoi direct renforcé seulement après preuve sur
  comptes réels et approbation signée (P0-3) ; B) envoi direct avec
  approbation renforcée dès le branchement.
- **Recommandation** : **A** — même nom d'outil dans les deux cas, le
  périmètre s'élargit sans renommage.
- **Si non tranché** : la famille publication (7 outils) reste en
  conception ; aucune promesse « publie depuis YourCut par IA ».

### P1-11. Marketplace/plugins dans le MCP : installation de code tiers par IA ? *(nouveau v2)*

- **Question** : `marketplace_item_install(kind=plugin|template)` et
  `plugin_install` installent du code tiers sur la machine. Groupe
  opt-in avec approbation renforcée, ou `ui_only` (l'IA liste, l'humain
  installe) ?
- **Options** : A) `ui_only` pour l'installation d'abord (lecture
  `marketplace_item_list`/`plugin_list` possible), installation par IA
  seulement après modèle de confiance plugins (signature, sandbox,
  licences vérifiées P0-6) ; B) groupe opt-in avec approbation
  renforcée dès le branchement.
- **Recommandation** : **A** — installer du code est le geste le plus
  sensible du registre après la publication.
- **Si non tranché** : marketplace/plugins restent hors surface IA ;
  aucun outil d'installation n'est enregistré.

---

## Non vérifié par cette compilation (explicite)

- Aucun code, binaire, serveur, média ou appareil n'a été exercé pour
  cette v2 : seules la v1 et les 4 sources nommées en tête ont été
  relues. Les chiffres cités sont ceux des documents au 2026-12-21 ;
  des agents parallèles écrivaient pendant ces audits, les compteurs
  ont pu bouger (le manifeste le montre : 899 → 904 non suivis pendant
  sa propre mesure).
- `p1-licence.md` : 67 crates sans source locale (licence non vérifiée,
  jamais devinée), `cargo deny` non lancé (absent du PATH), aucun
  listing d'artefact installeur réel, aucun avis juridique. L'inventaire
  couvre les locks entiers (sur-ensemble), pas le contenu d'un binaire.
- `plan-registre-outils.md` : aucun outil proposé n'est branché, testé
  ou enregistré ; les schémas d'arguments des `spec.json` agents n'ont
  pas été audités ligne à ligne ; cible écrite ~103 (§4) et ~102 (§9.2).
- `qa-prouvees-ia.md` : tests d'encodage FFmpeg (771–773) et suite QA
  complète (553) non relancés ; verdicts fondés sur l'absence d'outil
  IA branché. Les 3 échecs `test_agent_loop` peuvent venir d'un
  durcissement récent de l'approbation, pas d'une régression — à
  re-prouver sur arbre stabilisé. Aucune rétrogradation appliquée.
- `manifest-sauvegarde.md` : instantané du 2026-12-21 15:54:34 CET,
  pas une sauvegarde ; exactitude du contenu, présence de secrets et
  tests/CI sur cet arbre non vérifiés ; toute copie ultérieure exige un
  manifeste régénéré.
- Les recommandations sont celles des documents sources quand ils en
  donnent une ; sinon (P0-2, P0-5, P1-3 à P1-8, P1-9 à P1-11) c'est la
  proposition la plus sûre au vu des sources, à confirmer par Nlox.

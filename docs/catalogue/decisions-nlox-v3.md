# Décisions à trancher par Nlox — YourCut (v3, courte)

Date : 2026-12-21. Consolidation de `decisions-nlox-v2.md` (20 décisions,
numérotation conservée) avec `synthese-integration-v2.md`,
`qa-synthese-v2.md`, `plan-synthese-v3.md`, `plan-gel-noms-outils.md` et
`plan-corrections-qa-sauvegarde.md`. **Aucune décision ci-dessous n'est
prise** : les A sont des recommandations des documents sources, à valider
par Nlox. Aucun commit.

Déjà décidé, non redemandé : `yourcut.*` dans le MCP Quantum unique =
toute dernière étape ; aucun achat sans accord ; style bleu royal
translucide. Tout choix non-A hors P0-2/P0-3 = replan du lot touché
avant codage (QA synthèse v2 §2.3).

**Réponse copiable** — changer les lettres voulues, ou « oui aux A » :

```
P0-1 A, P0-2 A, P0-3 A, P0-4 A, P0-5 A, P0-6 A, P0-7 A, P0-8 A, P0-9 A,
P1-1 A, P1-2 A, P1-3 A, P1-4 A, P1-5 A, P1-6 A, P1-7 A, P1-8 A,
P1-9 A, P1-10 A, P1-11 A
```

## Conflit de compteurs d'outils — à trancher dans P0-7

« 72 » désigne **trois compositions différentes** ; ne jamais annoncer un
chiffre sans sa formule :

| Chiffre | Formule | Source |
|---|---|---|
| **70** | 38 + export 9 + publication 7 + QA 3, collaboration 13 incluse dans le « ~72 » annoncé, A–D et H/I/K hors compte | decisions-v2 P0-7 |
| **70 → 72** | 38 + A–D 12 = 50, + E strict 20 = 70, + `system_capability_list` + `integration_account_list` = 72 ; collaboration +13 = **85** | plan-gel §5 |
| **72 exact** | 38 + A–D 12 + E 19 + normalisation 1 + H 2 = 72 (cœur) ; I ≤ +4 et K ≤ +2 hors cœur = ≤ 78 ; collaboration +13 hors cœur = ≤ 91 | plan-synthese-v3 §3 |
| **82** | **Absent des 6 sources relues.** Le plus proche dérivable : 69 (38 + A–D + E) + 13 collaboration, sans normalisation ni H. Ne pas l'utiliser sans formule écrite | — |

Autres écarts du même type : cible maturité ~103 (§4) vs ~102 (§9.2) du
plan de registre ; noms hérités gelés : 7 (decisions-v2) vs 15 signalés
par le prototype (plan-gel §9.1). Une seule liste et une seule cible
doivent faire foi au gel.

## P0 — bloquants

### P0 immédiat (avant tout codage, dans cet ordre : P0-1 → P0-7 → P0-9)

**P0-1. Sauvegarde du travail local.**
État mesuré (périssable, l'arbre bouge) : HEAD `1709a719…`, 211 modifiés,
1 053 non suivis, 0 stagé, ~50 600 ignorés non classés. Le manifeste
n'est pas une sauvegarde.
- **A (recommandé)** : commits découpés + push vérifié sur le remote,
  captures PNG exclues (voir P1-8), avec les portes durcies du plan QA
  sauvegarde : instantané figé scanné, égalité mécanique blobs stagés =
  manifeste, inventaire des ignorés par classe avec verdict (régénérable
  justifié / archive privée / abandon signé par Nlox), 3e artefact
  métadonnées, restauration prouvée en projection. Sous-choix inclus
  dans le A, défauts proposés par les sources : filet privé chiffré
  rapide avant le scan complet si le gel dure ; chiffrement `gpg`,
  clé détenue par Nlox hors VM et hors chat ; patch orphelin et archive
  `.cache/` en archive privée, jamais committés tels quels ;
  neutralisation des chemins `/home/…/` et e-mails avant gel.
- **B** : archive privée hors VM seule, commits plus tard.
- **Conséquence** : B ne couvre pas tout (modifiés, ignorés classés) et
  laisse le risque principal ouvert : perte/remplacement de VM =
  perte du catalogue et des vagues. Sans décision : aucun codage dans
  l'arbre (règle R0), lecture/prototype seulement.

**P0-7. Registre canonique des outils + gel des noms + définition du compteur.**
Fusionne decisions-v2 P0-7 et plan-gel entier.
- **A (recommandé)** : valider le registre (convention plate
  `yourcut.<objet>[_<qualificatif>]_<verbe>`, verbe fermé, `_plan`
  banni, une valeur = un argument `enum`, plafond dur 120, cible
  maturité ~103 corrigée partout) et ses 4 arbitrages : `qa` gagne
  contre `qc` ; plafond/cible acceptés ; noms hérités gelés non
  renommés (liste unique 7 ou 15 à harmoniser) ; presets immuables.
  Plus le gel des noms : 8 canoniques A–D (`color_scope_list`,
  `lut_diff_get`, `color_match_apply`, `audio_meter_list`,
  `audio_ducking_create`, `audio_dialogue_restore_create`,
  `template_list`, `template_render_create`), `publish_metric_get` au
  singulier, verbe `_restore` réservé aux archives, alias de migration
  jamais exposés au MCP, B garde `lut_diff_get` (B = +5). **Compteur :
  définition plan-synthese-v3** — cœur 72 exact (formule ci-dessus),
  I/K/collaboration hors cœur, `system_capability_list` et
  `integration_account_list` budgétés à part (+1 chacun si
  enregistrés) ; le palier « 72 » du plan-gel est supersédé comme
  compteur, ses noms sont conservés. Gel de tout nouvel enregistrement
  jusqu'au registre + contrôle anti-doublon matrice.
- **B** : garder la définition decisions-v2/plan-gel du ~72
  (collaboration dedans, ou 72 via les 2 outils système/intégration).
- **Conséquence** : en B, A–D, normalisation, H, I, K deviennent un
  dépassement à réviser explicitement (total réel ≤ 78–91 selon
  inclusions) et les enveloppes sont à replanifier. Sans décision :
  aucun outil enregistré, pas même en lecture seule ; les doublons
  (~1 157 noms proposés) continuent de s'accumuler.

**P0-9. Honnêteté du compteur IA (dépend de P0-7).**
- **A (recommandé)** : 7 rétrogradations (73, 528, 553, 819 →
  `codee_non_prouvee` ; 771–773 → `moteur_separe`) + 2 renommages
  (`project_open` → `project_get`, `media_missing_report` →
  `qa_report`) ; compteur 23 → **16 provisoires, dont 6 à re-prouver**
  (ids 135–139, 585) dès que `test_agent_loop` repasse au vert
  (actuellement 3 échecs `approval_unverified` sur 12), sinon
  rétrogradés à leur tour.
- **B** : règle stricte, un appel MCP direct prouvé par outil nommé,
  compteur 9–11.
- **Conséquence** : garder les 23 (option écartée par les sources)
  sur-vend l'IA réelle (export, LUFS, normalisation non branchés).

### P0 avant le lot concerné

**P0-2. Portes d'exécution CLI/MCP Craft.**
- **A** : CLI en helper privé hors PATH, MCP internes Craft retirés du
  livré (brut et opt-in `YOURCUT_CRAFT_RAW_COMMANDS` supprimés), preuves
  par tests négatifs sur binaires release, pas seulement `tools/list`.
- **B** : CLI typée publique + MCP Craft en profil restreint — alors
  l'approbation authentifiée (P0-3) doit être prouvée **avant** de
  fermer les mutants.
- **Conséquence** : sans décision, la garantie « toute écriture IA est
  approuvée » reste fausse pour le produit livré ; aucune annonce
  publique de cette garantie.

**P0-3. Approbation signée unique + mode hors-ligne (plan B).**
- **A** : une assertion signée serveur Quantum (`plan_hash`, +
  `pair_hash`/`output_sha256` selon le geste), un magasin anti-rejeu
  `jti` durable ; hors-ligne = clé d'appareil étiquetée, local
  uniquement, publish et approbation renforcée refusés, clonage voix
  (H3) fermé sous identité device tant que non tranché. Bornes du
  plan B à écrire avant de le promettre : gestes locaux autorisés
  (liste fermée), enrôlement/expiration/révocation de la clé, sort des
  plans device non appliqués à la bascule serveur.
- **B** : assertion unique + tout refusé hors-ligne — **supprime le
  plan B** : sans serveur Quantum, le produit local est fermé.
- **Conséquence** : garder les 4 mécanismes actuels = identité
  spoofable, chemin réel mort en `approval_unverified`, approuver un
  plan et en exécuter un autre possible.

**P0-8. Client OAuth officiel YourCut pré-enregistré côté Quantum.**
- **A** : pré-enregistrement officiel (OAuth 2.1 + PKCE, page d'auth
  Quantum unique, tokens au coffre OS), activation live seulement en
  fin de vague F ; critère de sortie propre : révocation prouvée.
- **B** : attendre, connexion = maquette fail-closed (`clientId: null`).
- **Conséquence** : en B, pas de sessions réelles, ni approbation
  serveur (P0-3) ni registre de consentement voix provisionné (P0-4).
  DCR libre écarté (usurpable).

**P0-4. Consentement voix v3 seul.**
- **A** : v3 seul (lié au compte Quantum, révocation signée, empreinte
  audio unique), ré-attestation des voix existantes, gate captions
  alignée v3 ; validation juridique/RGPD dans le programme P0-6 avant
  tout clonage réel (le code peut avancer, l'usage non). Kokoro sans
  clonage avance sans attendre.
- **B** : v2 et v3 en parallèle.
- **Conséquence** : en B, double schéma et rejeu inter-comptes possible
  en v2. Aucun clonage branché avant décision.

**P0-5. Export : qualité CRF ou débit Mbps.**
- **A** : CRF, promesse Mbps retirée partout, QA mesure débit/taille
  réels ; branchement IA par la route unique `render_create`.
- **B** : Mbps imposé, moteur et QA alignés dessus (tailles
  prévisibles, qualité moindre à taille égale) — replan du lot E.
- **Conséquence** : sans décision, 0 route d'export sur 7 est `ready`
  et l'export IA n'existe pas (`render_create` en `_NOT_WIRED`).

**P0-6. FFmpeg embarqué + programme licences avant distribution.**
État mesuré : 1 361 crates, 0 copyleft imposé parmi les sources
retrouvées, 67 sources absentes non vérifiées, notices craft-libs/forks
non reproduites, bundle licence prouvé sur 4 canaux sur 5 (deb/rpm =
contrat seul), licences IA média toutes `licence_verified=False`.
- **A** : FFmpeg embarqué épinglé (version + SHA binaire et sources,
  notices dans l'installeur) ; aucune distribution avant : notices
  craft-libs/forks copiées, choix permissifs documentés, `cargo deny`
  vert, notices par paquet, listing réel de chaque artefact, stage
  nfpm créé ou canal deb/rpm retiré, relecture licence complète
  (registre de droits par asset et texte juridique consentement voix
  compris).
- **B** : FFmpeg système déclaré avec repli honnête, même programme
  licence.
- **Conséquence** : distribuer d'abord (écarté) = installeur malhonnête
  et moteurs IA média bloqués par design de toute façon.

## P1 — par vague, le reste peut avancer

**P1-1. Vague A (montage IA).** A : valider les 4 propositions
(transitions à adjacence stricte ; keyframes `at_ms` relatif ; vitesse
= durée recalculée sans ripple ; texte limité à `template_id` +
`position`). B : exceptions à nommer. Sans décision : ces 4 domaines
restent `write_not_available` côté IA.

**P1-2. Vague C (audio IA).** A : approbation plan (pas renforcée),
restauration en presets nommés + paramètres bornés, ordre meters →
ducking → restauration ; mesure LUFS par `qa_check(kind=loudness)`,
normalisation en écriture bornée séparée. B : ducking d'abord
(acceptable sans autre changement). Sans décision : moteurs prouvés
sans outil IA.

**P1-3. Langue par défaut.** A : `system` avec repli `fr`, preuve
`fr_BE` exigée, lot interface propriétaire. B : `fr` forcé partout.
Sans décision : interface non fermable ni prouvable avant release.

**P1-4. Cloud et liens partagés.** A : pas de cloud pour l'instant,
local d'abord — **conséquence explicite : F5 live, lien partagé (UI
comprise) et `share_link_create` sont fermés par décision**, pas
« conditionnels ». B : choisir fournisseur/hébergement/coût
maintenant, ce qui rouvre F5/J live. Sans décision : ids cloud non
prouvés, sans promesse.

**P1-5. Signatures payantes Windows/macOS.** A : non signés pour les
tests, achat décidé avant distribution publique large ; listing réel
de chaque artefact à chaque release dans tous les cas. B : signer dès
maintenant. Conséquence A : avertissements SmartScreen/Gatekeeper,
pas de stores.

**P1-6. Android/iPadOS.** A : PWA-only assumée et testée sur appareils
réels, ne pas annoncer d'app native. B : construire une app native.
Sans décision : risque d'annoncer une app inexistante.

**P1-7. Matériel de preuve.** A : lister le matériel disponible chez
Nlox, le reste honnêtement non prouvé. B : acheter/emprunter. Sans
décision : ids matériel `codee_non_prouvee`, rien d'autre bloqué.

**P1-8. Binaires git et patch orphelin** (à régler dans P0-1, avant le
commit docs). A : captures hors dépôt (manifeste + SHA + archive
privée), `.ico` avec le packaging, patch
`docs/mcp-quantum-yourcut-staged.patch` examiné puis appliqué avant le
gel ou archivé en privé, jamais committé tel quel. B : git-lfs pour
les captures. Conséquence C (tout committer) : historique gonflé
définitivement.

**P1-9. Collaboration dans le MCP.** A : `ui_only` d'abord (compteur
+0), groupe opt-in +13 hors cœur seulement après identité (P0-8),
approbation signée (P0-3) et cloud (P1-4 = B). B : opt-in dès la
vague collaboration. Sans décision : les 13 outils ne sont ni branchés
ni comptés.

**P1-10. Publication par IA.** A : préparation du paquet d'abord
(métadonnées, miniature, fichier), envoi par l'utilisateur ; envoi
direct renforcé seulement après preuve sur comptes réels +
approbation signée. Le « publish » de l'étape finale = paquet préparé,
pas envoi direct. B : envoi direct renforcé dès le branchement.
Sans décision : famille publication en conception, aucune promesse.

**P1-11. Marketplace/plugins dans le MCP.** A : `ui_only` pour
l'installation (lectures possibles, hors cœur), installation par IA
seulement après signature + sandbox + licences vérifiées (P0-6).
B : groupe opt-in renforcé dès le branchement. Sans décision : aucun
outil d'installation enregistré.

## Actions sans nouvelle décision de Nlox

Coordinateur/propriétaires de zone, dès le A correspondant obtenu
(rien n'est enregistré avant la sortie d'étape 0 : push final vérifié
incluant registre, renommages et licences) :

- Copier NOTICE + LICENSE-MIT craft-libs dans `LICENSES/craft/` (hash
  vérifiés), documenter les choix permissifs `r-efi`/`self_cell`.
- Renommer les `ai_tool` fantômes (ids 2, 74 et tables B/D/E) vers les
  noms canoniques gelés, avant tout changement de statut ; alias
  jamais exposés au MCP, supprimés après réécriture mécanique vérifiée
  par diff.
- Ajouter les tests directs manquants (135, 138, 139, 819) ; régénérer
  le manifeste juste avant toute copie ; recompter le compteur réel
  sur `tools/list` à chaque atterrissage de lot.
- Corriger les écarts documentaires : ~102 → ~103, liste unique des
  noms hérités gelés, propagation de `publish_metric_get`, restriction
  du verbe `restore` dans le prototype + tests de non-régression,
  mention du gel en tête de chaque plan de vague.
- `qa_check` : propriétaire d'implémentation E, tranche anticipée
  étape 5 (kind loudness) avant vague C et H2 ; nom de l'outil de
  normalisation proposé au gel, propriétaire C.
- `pair_hash` obligatoire dès que l'approbation repose sur un diff
  visuel (B2 LUT et transitions/texte/vitesse de A inclus), jamais
  optionnel pour publish (`output_sha256` obligatoire).
- Migration des projets existants vers le registre `asset_id`
  (étape 4) ajoutée aux migrations M1–M5, avec rollback ou refus typé.
- Sorties d'étapes par lot : fermé avec preuve, explicitement
  reporté, ou état disjonctif nommé qui suit le produit (« plan B
  actif », « clonage fermé », « distribution fermée »).

## Non vérifié par cette consolidation

Lecture documentaire des 6 sources nommées en tête, rien d'autre :
aucun code, test, binaire, serveur, média ou appareil exercé ici. Les
chiffres cités sont ceux des sources au 2026-12-21 ; les compteurs git
et d'outils bougent en parallèle (agents actifs), à re-mesurer au gel
et à chaque lot. Les recommandations A reprennent celles des sources ;
la définition du compteur cœur 72 (P0-7) et les défauts du plan B
(P0-3) sont des propositions de consolidation à valider, pas des
décisions de Nlox.

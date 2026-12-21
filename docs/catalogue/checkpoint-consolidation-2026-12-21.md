# Checkpoint de consolidation — YourCut AI by Quantum (2026-12-21)

Mesure fraîche en lecture seule : **2026-12-21 16:33:27–16:33:28 CET
(Europe/Brussels)**, dépôt `~/workspace/YourCut-ai`. Seule écriture de
cette tâche : ce fichier (il ajoute +1 `.md` racine aux compteurs
ci-dessous, hors mouvement parallèle). Aucun commit, aucun push, aucun
test exécuté, aucun code importé.

Sources lues intégralement : `decisions-nlox-v3.md` (15 803 o, sha256
`8a7a0f0399f465cd9017c82d2445f1ac63c2a0b1d6ff26d5f0cef68ced08ba7e`),
`synthese-integration-v3.md` — **brouillon, pas une version gelée** —
(61 524 o, sha256
`24333e6141c565222ed5547fb2bcf342a3c17aea08fe4160e92d48aa9dc25e12`),
`checkpoint-vague-3.md` (9 742 o, sha256
`fd6ca32b5cefb26503496d247e68186ec721eed734d449b4db9e8a956e531aa0`),
`manifest-vague-3.md` (16 616 o, sha256
`b4529c3c79c7cf14a9c1a5daa896c92410c2216e4758af4780f18dcf23c86765`).
Skills appliqués : `evidence-based-completion`, `critic-loop`.

> **Aucune décision de Nlox n'est prise ni inventée ici.** Les « A »
> ci-dessous sont les recommandations des documents sources, en attente
> de sa réponse. Déjà décidé, non redemandé : `yourcut.*` dans le MCP
> Quantum unique en toute dernière étape technique, Short officiel
> après le MCP, aucun achat sans accord, style bleu royal translucide.

## 1. État prouvé (mesuré ici) vs rapporté (sources)

### Prouvé par la mesure de 16:33:27 CET

| Élément | Mesure |
|---|---|
| Dossiers `yourcut/catalogue/` | **239** |
| `docs/catalogue/` racine | **194 `.md`** (197 fichiers racine, 348 récursif) |
| Rapports agents | **150/150** (`agent-001.json`…`agent-150.json`, 0 manquant) |
| `MATRICE-1320.md` | 475 250 o, sha256 `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521` — identique au manifeste de 16:27 |
| HEAD git (lecture plain-file, sans blocage) | `main` = `1709a719e73be2a49dd67ceb7f538b074afbe290`, inchangé depuis les vagues précédentes |
| Décisions v3 | 20 décisions (9 P0, 11 P1), **aucune tranchée** dans le fichier relu |

- **Arbre en mouvement, chiffres déjà périmés** : entre le manifeste
  (16:27:25 CET : 202 dossiers, 156 `.md` racine) et cette mesure
  (~6 min) : **+37 dossiers prototypes, +38 `.md` racine**. Recompter
  sur arbre gelé avant tout usage décisionnel.
- Le catalogue 1 320 classé 150/150 et la matrice sont présents et
  stables en empreinte ; leur contenu ligne à ligne n'a **pas** été
  re-audité ici.

### Rapporté par les sources, non re-prouvé ici

- Compteur IA honnête : 23 annoncées → **16 provisoires dont 6 à
  re-prouver** (ids 135–139, 585) si P0-9 = A ; `test_agent_loop`
  rapporté à 3 échecs `approval_unverified` sur 12.
- 311 tests = 184 + 127 relancés par `synthese-p0-p1.md` seulement ;
  oracles « 16 cas G2 » / « 27 cas G3 » rapportés, non re-vérifiés.
- Notices craft-libs 9/9 copiées dans `LICENSES/craft/` (hashes
  conformes au manifeste, classe stable) ; embarquement dans un
  installeur livré **non prouvé** (aucun listing d'artefact relu ici).
- **Aucun MSI, aucun câblage** (`render_create`, MCP, export IA) n'est
  prétendu prouvé par ce checkpoint : rien de tout cela n'a été exercé
  localement dans cette tâche.
- Compteur d'outils en conflit : « 72 » = trois compositions (70 ;
  70→72 ; 72 exact cœur, ≤ 78 local, ≤ 91 avec collaboration) ;
  « 82 » absent des sources, à ne pas utiliser sans formule écrite.
  Aucun total ne doit être annoncé sans sa formule.

## 2. Prototypes par famille (présents sur disque, non branchés)

« Terminé » = dossier livré présent à la mesure ; ce n'est ni un
branchement produit, ni une preuve sur surface réelle. Comptage
statique `def test_` (regex, aucune exécution) : un indice, pas une
preuve de tests verts.

| Famille | Dossiers | Fichiers hors `__pycache__` | `.py` | `def test_` statiques |
|---|---:|---:|---:|---:|
| `agent_001`…`agent_150` | 150 | 537 | 380 | 1 043 |
| `p0_*` | 8 | 26 | 26 | 184 |
| `p1_*` | 6 | 33 | 31 | 148 |
| autres (vagues de consolidation) | 75 | 276 | 268 | 1 698 |
| **Total** | **239** | **872** | **705** | **3 073** |

- `agent_*`, `p0_*`, `p1_*` : inchangés depuis la vague 2 (agrégats
  stables au manifeste). Toute la croissance est dans « autres »
  (34 dossiers à 16:26 → 38 à 16:27 → **75 à 16:33**) : registre et
  alias d'outils, mapping `ai_tool`, approbation/scopes/vérificateurs
  et simulations d'approbation, `jti`, processus G1, normalisation
  d'imports et de specs, notices/bundle, matrice (builder, résolution,
  validateur), clôture managers, index, gates CI/release, simulations
  domaine (export, captions, voix, connexion, publication, Windows,
  thème, `ui_only`…).
- Ces prototypes sont en **logique pure, non commités, non branchés**
  au produit ni au MCP. Aucun nouvel outil ne doit être enregistré
  avant la sortie d'étape 0 (gel + push final vérifié, §4).

## 3. Décisions bloquantes P0 — recommandation A (à trancher par Nlox)

Ordre immédiat imposé par les sources : **P0-1 → P0-7 → P0-9**, puis
chaque P0 avant le lot concerné. Sans décision : défaut fail-closed
(fermé, différé ou hors V2 — jamais enregistré ni promis). Tout choix
non-A hors P0-2/P0-3 = replan du lot touché avant codage.

| # | Décision | A recommandé (source) | Sans décision / si B |
|---|---|---|---|
| P0-1 | Sauvegarde du travail local | Commits découpés + push vérifié sur le remote, captures PNG exclues, portes durcies (instantané figé scanné, égalité blobs = manifeste, inventaire des ignorés classé avec verdict, restauration prouvée en projection) | Aucun codage dans l'arbre (R0), lecture/prototype seulement ; risque de perte ouvert (§6) |
| P0-7 | Registre canonique + gel des noms + définition du compteur | Registre plat `yourcut.<objet>[_<qualificatif>]_<verbe>`, `_plan` banni, plafond 120, cible maturité ~103 ; compteur **cœur 72 exact** (38 + A–D 12 + E 19 + normalisation 1 + H 2), I/K/collaboration hors cœur ; gel de tout enregistrement jusqu'au registre + anti-doublon matrice | Aucun outil enregistré, même en lecture ; les ~1 157 noms proposés continuent de s'accumuler en doublons |
| P0-9 | Honnêteté du compteur IA | 7 rétrogradations + 2 renommages ; 23 → **16 provisoires dont 6 à re-prouver** dès `test_agent_loop` vert, sinon rétrogradés | Garder les 23 sur-vend l'IA réelle (export, LUFS, normalisation non branchés) |
| P0-2 | Portes d'exécution CLI/MCP Craft | CLI helper privé hors PATH, MCP Craft internes retirés du livré (brut et opt-in supprimés), tests négatifs sur binaires release | La garantie « toute écriture IA est approuvée » reste fausse pour le livré ; aucune annonce publique |
| P0-3 | Approbation signée unique + plan B hors-ligne | Assertion signée serveur Quantum (`plan_hash`, `pair_hash`/`output_sha256`), anti-rejeu `jti` durable ; hors-ligne = clé d'appareil étiquetée, local seul, publish/renforcée/clonage fermés | B supprime le plan B : sans serveur, produit local fermé. Garder les 4 mécanismes = identité spoofable, chemin mort en `approval_unverified` |
| P0-8 | Client OAuth officiel pré-enregistré côté Quantum | OAuth 2.1 + PKCE, page d'auth Quantum unique, tokens au coffre OS, révocation prouvée ; activation live en fin de vague F | Pas de sessions réelles, ni approbation serveur (P0-3), ni consentement voix provisionné |
| P0-4 | Consentement voix v3 seul | v3 seul lié au compte, révocation signée, empreinte unique, ré-attestation ; validation juridique/RGPD avant tout clonage réel | Double schéma v2/v3, rejeu inter-comptes possible ; aucun clonage branché avant décision |
| P0-5 | Export CRF ou Mbps | CRF, promesse Mbps retirée partout, QA mesure débit/taille réels, route unique `render_create` | 0 route d'export sur 7 `ready` ; l'export IA n'existe pas (`_NOT_WIRED`) |
| P0-6 | FFmpeg embarqué + programme licences | FFmpeg épinglé (version + SHA, notices dans l'installeur) ; aucune distribution avant notices craft/forks, `cargo deny` vert, listing réel de chaque artefact, relecture licence complète | Distribuer d'abord = installeur malhonnête ; moteurs IA média bloqués de toute façon |

P1-1…P1-11 (vagues A/C, langue, cloud, signatures, PWA, matériel,
binaires git, collaboration, publication, marketplace) restent aussi
en attente ; ils ne bloquent que leur vague. Réponse copiable dans
`decisions-nlox-v3.md` (« oui aux A » ou lettres modifiées).

## 4. Ordre d'application coordonné

**gel → sauvegarde → clôture → normalisation → sécurité →
branchement → release → MCP → Short.** Une étape ne « passe » pas avec
des lots non fermés et non déclarés ; sorties par lot : fermé avec
preuve / explicitement reporté / état disjonctif nommé / fermé par
décision (jamais compté comme preuve fonctionnelle).

1. **Gel.** Arrêt des écritures de vague ; décisions Nlox P0-1 →
   P0-7 → P0-9 ; gel documentaire du registre, des noms et de la
   formule du compteur (une seule liste de noms hérités, cible ~103
   partout) ; manifeste régénéré sur l'arbre gelé. Aucun
   enregistrement d'outil nouveau avant la sortie de l'étape 0.
2. **Sauvegarde.** P0-1 = A exécuté : instantané figé scanné, commits
   découpés, push vérifié sur le remote, ignorés classés avec verdict
   (régénérable justifié / archive privée / abandon signé), patch
   orphelin et `.cache/` en archive privée jamais committés tels
   quels, restauration prouvée en projection. Second push explicite
   incluant registre, renommages P0-9 et copies de licences = sortie
   d'étape 0.
3. **Clôture.** Statuts honnêtes appliqués (P0-9), `INDEX.md`
   régénéré, supersessions portées dans les fichiers sources (ou
   bandeau daté), journal d'écriture v3 et relecteur distinct de
   l'auteur, clôture managers/rapports vérifiée, compteurs recomptés
   sur `tools/list` réel à chaque atterrissage.
4. **Normalisation.** Renommage des `ai_tool` fantômes vers les noms
   gelés (alias jamais exposés au MCP, suppression après diff
   mécanique vérifié), anti-doublon vert sur la matrice entière,
   règle flottants/hash commune avant B0/D, ordre canonique couleur
   (source → effets D → couleur B → scopes → export E), migration
   `asset_id` des projets existants avec rollback ou refus typé,
   `pair_hash` obligatoire dès qu'un diff visuel fonde l'approbation.
5. **Sécurité.** P0-2 (portes CLI/MCP fermées, tests négatifs sur
   binaires release), P0-3 (approbation signée + anti-rejeu, plan B
   borné a–e écrit avant d'être promis), P0-8 (OAuth pré-enregistré,
   révocation prouvée), P0-4 (consentement voix v3, valideur
   juridique D6 nommé ou « clonage fermé »). Porte HK écrite :
   H/I/J/K ne codent aucune surface supposant l'approbation
   authentifiée avant `test_agent_loop` vert.
6. **Branchement.** Vagues A–D et lot H (étape 5, `qa_check`
   anticipé `kind=loudness` avant C et H2), puis E/I/J/K (étape 6) :
   bout en bout MCP local réel par lot (plan → approbation hash exact
   → apply/job → relecture → undo exact, refus typés un par un),
   `render_create` sorti de `_NOT_WIRED` en E7 local, compteur
   recompté comparé à la ligne gelée. Sous P1-4 = A : F5 live, lien
   partagé et `share_link_create` fermés par décision ; J en
   `ui_only` (+0), K lectures hors cœur, installation `ui_only`.
   Publish = paquet préparé par défaut (P1-10 = A), envoi direct
   seulement sur décision B écrite.
7. **Release.** P0-5 (CRF) et P0-6 (FFmpeg épinglé, notices dans
   chaque artefact, listing réel de chaque artefact à chaque
   release, canal deb/rpm créé ou retiré), signatures selon P1-5,
   preuves sur appareils réels (P1-6 PWA, P1-3 `fr_BE`). Distribution
   fermée tant qu'E6 n'est pas fermé. Aucun artefact n'est déclaré
   livré sans listing + hash vérifiés dans la tâche qui le produit.
8. **MCP.** `yourcut.*` dans le MCP Quantum unique, **toute dernière
   étape technique**, jamais un second MCP ; H–K prouvés en local
   avant ; recompte final sur `tools/list` du serveur réel.
9. **Short.** Short officiel seulement après le MCP fini et prouvé.

## 5. Non-vérifiés explicites

- Aucun test exécuté ici : 3 073 `def test_` = comptage statique ;
  qualité/contenu des 194 docs et 239 dossiers non audités ; présence
  de secrets non scannée.
- Aucun MSI/installeur, binaire release, serveur MCP, `tools/list`,
  export, rendu, média, voix ou appareil réel exercé dans cette tâche.
- État git global frais (porcelain, stagés, ignorés ~50 600 rapportés
  datés) et état distant non re-mesurés ici ; seul HEAD a été lu en
  plain-file et le statut du présent fichier vérifié (§7).
- Embarquement des notices dans un artefact livré, complétude
  juridique des licences, réserves forks (egui/CPAL) : ouverts selon
  les sources.
- La synthèse v3 est un brouillon conditionnel tout-en-A : compteurs,
  noms candidats, enveloppes et leads sont des propositions, pas des
  gels ni des décisions. Divergences non tranchées : définitions du
  72, E = 19 ou 20, identité `system_*`, paires de noms, noms hérités
  7 vs 15, inclusion `share_link_*` dans les 13.
- Tout changement postérieur à 16:33:28 CET : l'arbre écrivait encore.

## 6. Risque de perte locale

**Élevé et ouvert.** HEAD n'a pas bougé (`1709a719…`) pendant que le
catalogue, les prototypes et les docs s'accumulaient hors git
(dernier porcelain rapporté, daté et périssable : 211 modifiés,
~1 053 non suivis, 0 stagé, ~50 600 ignorés non classés). Le manifeste
n'est pas une sauvegarde : il vérifie une copie, il ne la reconstruit
pas. Perte ou remplacement de la VM avant P0-1 = perte du catalogue
1 320, des 150 rapports, des 239 dossiers de prototypes et des
notices copiées, à l'exception de ce qui est déjà poussé sur le
remote. Le rythme mesuré (+37 dossiers et +38 docs en ~6 min) aggrave
l'écart entre l'arbre et tout instantané. Parade, dans l'ordre :
gel des écritures, manifeste régénéré, sauvegarde P0-1 = A avec push
vérifié et restauration prouvée — rien d'autre ne ferme ce risque.

## 7. Preuve d'écriture de cette tâche

`git status --porcelain -- docs/catalogue/checkpoint-consolidation-2026-12-21.md`
après écriture, le 2026-12-21 à 16:34:06 CET : sortie unique
`?? docs/catalogue/checkpoint-consolidation-2026-12-21.md` (nouveau,
non suivi) — aucun autre fichier touché par cette tâche, aucun
commit/push.

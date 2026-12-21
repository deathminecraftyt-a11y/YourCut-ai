# Checklist déploiement MCP final — `yourcut.*` dans le MCP Quantum unique

> **Statut au moment de l'écriture (2026-12-21) : RIEN dans cette
> checklist n'est coché, rien n'est vérifié par cette tâche.**
> Aucun déploiement, aucun commit, aucun push n'a été fait pour
> produire ce fichier. Chaque case reste à prouver, le jour venu,
> par une sortie réelle datée (voir §0.3), pas par une affirmation.
>
> Règle de Nlox, non négociable : `yourcut.*` entre dans le MCP
> Quantum **unique** (jamais un second MCP) en **toute dernière
> étape technique**, quand tout le reste est fini et prouvé ; le
> **Short officiel vient seulement après** le MCP fini et prouvé
> (`docs/progress.md`, ordre du 2026-12-21 13:12 ;
> `docs/catalogue/checkpoint-consolidation-2026-12-21.md` §4.8–4.9).

## 0. Mode d'emploi et portes d'arrêt

### 0.1 Ordre strict, sans saut

```text
§1 tout fini/prouvé → §2 gel + sauvegarde → §3 scopes yourcut.*
→ §4 guide ecosystem → §5 déploiement → §6 tools/list live
→ §7 retest Claude → §8 retest Muse → §9 révocation
→ §10 rollback prouvé → §11 signature de clôture → §12 Short officiel
```

- [ ] **NON VÉRIFIÉ** — Aucune section n'est commencée tant que la
  précédente n'est pas fermée avec preuves (§0.3) ou explicitement
  reportée/fermée par décision écrite de Nlox (jamais comptée comme
  preuve fonctionnelle).
- [ ] **NON VÉRIFIÉ** — Un échec à n'importe quelle porte = arrêt,
  état exact rapporté (fait / bloqué / prochaine action), pas de
  contournement silencieux ni de « on verra après le déploiement ».

### 0.2 Ce que « prouvé » veut dire ici

- [ ] **NON VÉRIFIÉ** — Preuve = sortie réelle sur la surface que
  l'utilisateur verra : serveur MCP live, client Claude/Muse réel,
  appareil réel quand c'est l'appareil qui est en jeu. Un build vert
  ou des tests unitaires verts sont des indices, pas des preuves.
- [ ] **NON VÉRIFIÉ** — Chaque preuve est datée (Europe/Brussels),
  nomme l'environnement (local / live, URL, version du guide,
  commit/déploiement) et est conservée (journal, capture, hash).
- [ ] **NON VÉRIFIÉ** — Tout ce qui n'a pas pu être exercé est listé
  explicitement en « non vérifié » dans le rapport de clôture (§11),
  jamais passé sous silence.
- [ ] **NON VÉRIFIÉ** — Aucun secret (token, clé, mot de passe) dans
  les preuves, les journaux ou ce fichier ; les identifiants de
  compte/déploiement sont copiés depuis la sortie réelle, jamais
  devinés.

### 0.3 Fiche de preuve (à remplir pour chaque section fermée)

| Champ | Valeur |
|---|---|
| Section / case | _à remplir_ |
| Date/heure (Europe/Brussels) | _à remplir_ |
| Environnement (local/live, URL, version guide, commit) | _à remplir_ |
| Commande ou geste exact | _à remplir_ |
| Sortie observée (résumé + lien/fichier de preuve) | _à remplir_ |
| Écart vs attendu | _à remplir_ |
| Non vérifié restant | _à remplir_ |
| Vérifié par | _à remplir_ |

---

## 1. Prérequis : tout le reste fini et prouvé AVANT le MCP

> Tant qu'une case de cette section est ouverte, le déploiement MCP
> ne commence pas. État connu à l'écriture, **à re-mesurer au gel**
> (l'arbre bougeait encore le 2026-12-21 à 16:33, checkpoint §1) :
> matrice 1 320 classée (23 `disponible_prouvee_ia` annoncées mais
> compteur contesté : 16 provisoires dont 6 à re-prouver selon le
> checkpoint §1/§3 P0-9 ; 850 codées non prouvées, 316 à créer,
> 79 moteur séparé, 52 matériel/cloud/licence — totaux de
> `docs/catalogue/MATRICE-1320.md`), décisions P0-1…P0-9 en attente
> dans les sources relues, arbre local très en avance sur HEAD
> (`1709a71` au checkpoint). **Rien de tout cela n'est re-prouvé ici.**

### 1.1 Décisions et gel du périmètre

- [ ] **NON VÉRIFIÉ** — Décisions P0 bloquantes tranchées par Nlox
  et consignées (au minimum celles qui touchent le MCP : registre
  canonique des noms + formule du compteur d'outils, portes
  d'exécution CLI/MCP Craft, approbation signée unique, client
  OAuth officiel, consentement voix, export, FFmpeg/licences —
  checkpoint §3). Sans décision : défaut fail-closed, l'outil
  concerné n'est ni enregistré ni promis.
- [ ] **NON VÉRIFIÉ** — Liste finale des outils `yourcut.*` à exposer
  gelée par écrit, avec formule du compteur (aucun total annoncé
  sans sa formule ; les compteurs « 34 » de l'étape 8, « 38 » de
  `yourcut/mcp/scopes.py`, « 72/73 » des checkpoints ne doivent plus
  coexister sans explication écrite au moment du gel).
- [ ] **NON VÉRIFIÉ** — Chaque outil gelé a un statut honnête :
  branché et prouvé en local bout en bout, ou explicitement hors
  périmètre du déploiement (absent de `tools/list`, pas un faux
  succès). Les outils connus non branchés dans le lot local
  (`asset_import`, `transition_set`, `keyframe_set`,
  `voice_generate`, `render_create`, `export_interchange` →
  `write_not_available`, `yourcut/mcp/README.md`) sont soit branchés
  et prouvés, soit retirés de la liste gelée.
- [ ] **NON VÉRIFIÉ** — Matrice 1 320 à jour sur l'arbre gelé :
  statuts honnêtes appliqués, aucun `disponible_prouvee_ia` sans
  preuve rejouable, `INDEX.md` régénéré.

### 1.2 Produit fini avant MCP (ordre du 2026-12-21 13:12)

- [ ] **NON VÉRIFIÉ** — Installeurs finis et prouvés sur chaque OS
  visé (dont Windows MSI), listing + SHA256 de chaque artefact
  vérifiés dans la tâche qui le produit ; signatures/absence de
  signature annoncées honnêtement.
- [ ] **NON VÉRIFIÉ** — Release complète publiée et vérifiée (pas
  seulement une prerelease de test), notes corrigées avant partage.
- [ ] **NON VÉRIFIÉ** — Captures finales des surfaces réelles
  (montage/effets/audio, clair/sombre, tailles téléphone/tablette/
  bureau) relues ; écarts listés.
- [ ] **NON VÉRIFIÉ** — Parité et moteurs réels prouvés en local par
  lot (plan → approbation hash exact → apply/job → relecture → undo
  exact, refus typés un par un), y compris rendu/export réels —
  aucun « terminé » sans `qa_report` joint.
- [ ] **NON VÉRIFIÉ** — GUI d'approbation exercée par un humain (pas
  seulement la CLI locale) ; appareil réel de Nlox testé, verdict
  consigné.
- [ ] **NON VÉRIFIÉ** — Licence et marque : relecture complète,
  notices craft/forks embarquées dans chaque artefact livré
  (listing réel à l'appui), validation juridique obtenue ou risque
  explicitement assumé par écrit par Nlox avant distribution.
- [ ] **NON VÉRIFIÉ** — Sécurité : portes CLI/MCP Craft fermées dans
  le livré (pas de dispatch brut contournant l'approbation), tests
  négatifs sur les binaires release, scan de secrets de l'arbre
  gelé, audit sécurité final fermé ou limites assumées par écrit.

### 1.3 Sauvegarde avant tout geste live

- [ ] **NON VÉRIFIÉ** — Gel des écritures de vague, manifeste
  régénéré sur l'arbre gelé, commits découpés + push vérifié sur le
  remote, restauration prouvée en projection (checkpoint §4.1–4.2).
  Le manifeste seul n'est pas une sauvegarde.
- [ ] **NON VÉRIFIÉ** — État git propre ou écarts nommés un par un ;
  aucun fichier nécessaire au déploiement ne vit uniquement en
  local non sauvegardé (patchs `docs/mcp-quantum-yourcut-*.patch`
  inclus : soit appliqués et prouvés, soit archivés et déclarés
  périmés).

**Porte §1 :** toutes les cases fermées avec preuves, ou reportées
par décision écrite. Sinon : STOP, pas de §2.

---

## 2. Préparation du déploiement (encore rien en live)

- [ ] **NON VÉRIFIÉ** — Branche/lot de déploiement identifié par
  commit exact, relu (diff complet), sans secret, sans code mort
  embarqué « au cas où ».
- [ ] **NON VÉRIFIÉ** — Tests du lot rejoués en local sur le commit
  exact (sortie conservée) : scopes, hash/plan, révision,
  idempotence, atomicité, guide, sécurité (étape 8 §8) — les
  chiffres rapportés par les checkpoints (ex. « 73 outils, guide
  v1.7.0, tests 197/197 », `docs/progress.md` 06:20) sont
  **rapportés, non re-prouvés** : les rejouer, pas les recopier.
- [ ] **NON VÉRIFIÉ** — Plan de rollback écrit AVANT le déploiement
  (§10) et point de retour identifié : commit/déploiement live
  actuel du MCP Quantum, version du guide actuelle, nombre d'outils
  live actuel — mesurés sur le serveur réel, pas supposés.
- [ ] **NON VÉRIFIÉ** — Fenêtre de déploiement et responsable nommés ;
  Nlox informé du geste exact (quoi, où, comment on revient en
  arrière) avant exécution.
- [ ] **NON VÉRIFIÉ** — Aucun achat, aucun nouveau service payant,
  aucun second MCP, aucune nouvelle page d'auth : `yourcut` s'ajoute
  au MCP Quantum unique et à sa page d'auth unique existants.

---

## 3. Scopes `yourcut.*`

> Contrat local de référence : `yourcut/mcp/scopes.py` et
> `docs/audit-craft/etape8-mcp-scopes-guide.md` §1–2.
> `quantum:yourcut:read` lit ; `quantum:yourcut:write` modifie/rend
> et inclut read ; `quantum:full` inclut yourcut.
> **Scope ≠ approbation** : même `quantum:full` ne vaut jamais
> approbation d'une écriture.

- [ ] **NON VÉRIFIÉ** — Scopes `quantum:yourcut:read` et
  `quantum:yourcut:write` déclarés côté serveur live, dans la même
  énumération de services que les services existants
  (hub/releases/chat/wiki/search/ecosystem + yourcut), même écran de
  consentement : Tout accepter / Tout refuser / Choisir (par
  service, lecture ou écriture), jamais au-delà des scopes demandés.
- [ ] **NON VÉRIFIÉ** — Libellés FR du consentement relus sur l'écran
  réel (référence locale : « YourCut AI — lire vos projets de
  montage » / « YourCut AI — modifier et rendre vos projets de
  montage »), à taille téléphone, chaque bouton exercé
  (accepter/refuser/choisir, redirection incluse).
- [ ] **NON VÉRIFIÉ** — Table outil → scope gelée et conforme au code
  déployé. Référence locale actuelle (38 outils, à reconfirmer au
  gel §1.1) :
  - read (16) : `project_list`, `project_get`, `timeline_get`,
    `asset_list`, `asset_probe`, `effect_catalog`,
    `transition_catalog`, `history_list`, `render_status`,
    `qa_report`, `preview_frame`, `preview_contact_sheet`,
    `audio_waveform`, `captions_get`, `job_status`, `job_list`
    (préfixe `yourcut.` partout) ;
  - write (22, `plan_preview` inclus malgré `readOnlyHint=true`) :
    `plan_preview`, `project_create`, `asset_import`,
    `timeline_apply_operations`, `clip_split`, `clip_trim`,
    `clip_move`, `transition_set`, `effect_add`, `effect_update`,
    `keyframe_set`, `audio_mix_update`, `captions_update`,
    `color_update`, `voice_generate`, `render_create`,
    `export_interchange`, `history_undo`, `history_redo`,
    `project_snapshot`, `job_start`, `job_cancel`.
- [ ] **NON VÉRIFIÉ** — Approbation renforcée distincte enforced
  pour `asset_import`, `render_create`, `voice_generate`,
  `export_interchange`, `project_create` (un « oui » au montage ne
  vaut pas « oui » à ces actions) ; jobs sensibles (voix/rendu/
  export) refusés sans plan approuvé lié — les jobs ne contournent
  jamais l'approbation.
- [ ] **NON VÉRIFIÉ** — Défaut = refus : outil `yourcut.*` inconnu
  non listé et non appelable ; scope inconnu/invalide refusé sans
  interprétation bienveillante ; erreur `insufficient_scope` nommant
  le scope manquant.
- [ ] **NON VÉRIFIÉ** — Ordre de vérification côté serveur prouvé :
  scope → plan existant non expiré → hash exact → révision attendue
  → idempotence ; aucun champ « approuvé » qu'une IA peut se donner.
- [ ] **NON VÉRIFIÉ** — Annotations des outils vérifiées une par une
  (`readOnlyHint`, destructif, idempotent, open-world) contre le
  comportement réel, pas contre l'intention.
- [ ] **NON VÉRIFIÉ** — Aucun chemin libre, aucune commande libre,
  aucun `asset_id` d'un autre compte accepté ; contenu des médias/
  sous-titres/transcriptions traité comme donnée non fiable, jamais
  comme instruction (test d'injection inclus).

---

## 4. Guide ecosystem (`ecosystem.guide`)

> Règle existante : allowlist client + test + guide serveur dans le
> même lot, diff guide ↔ `tools/list` = ∅, 1 exemple par outil
> (étape 8 §6–7). Aucun outil annoncé « live » avant preuve
> `list-tools` + guide en ligne.

- [ ] **NON VÉRIFIÉ** — Chapitre YourCut du guide obligatoire en
  ligne dans le même lot que les outils : modèle mental (projet
  JSON, révision, opérations, journal, undo), flux obligatoire
  lecture → `plan_preview` → approbation → écriture hash →
  vérification (aperçu/QA), jamais d'écriture directe.
- [ ] **NON VÉRIFIÉ** — `yourcut` présent dans la liste des services
  du guide, scopes documentés, ordre d'appel inchangé :
  `ecosystem.guide` → `tools/list` → services/status/parity.
- [ ] **NON VÉRIFIÉ** — Interdits YourCut dans le guide : commandes
  libres, chemins, publication sans approbation séparée, clonage de
  voix sans consentement, envoi de médias sans opt-in ; rendu local
  par défaut, serveur seulement opt-in approuvé ; jamais promettre
  un rendu « terminé » sans `qa_report`.
- [ ] **NON VÉRIFIÉ** — Erreurs documentées avec réaction attendue
  (`insufficient_scope`, `plan_hash_mismatch`, `revision_conflict`,
  `plan_consumed`, `plan_expired`, `idempotency_conflict`,
  `asset_not_found`/`asset_offline`, `render_unavailable`,
  `preview_unavailable`…), liste confrontée aux erreurs réellement
  émises par le serveur déployé.
- [ ] **NON VÉRIFIÉ** — 1 exemple placeholder par outil `yourcut.*`
  gelé, exemples rejoués ou au minimum validés contre les schémas
  live (un exemple faux dans le guide = bug bloquant).
- [ ] **NON VÉRIFIÉ** — `ecosystem.parity` liste YourCut avec son
  état réel (préparé / lecture seule / écriture), jamais la parité
  cible annoncée comme acquise.
- [ ] **NON VÉRIFIÉ** — Bump de version du guide + synchronisation du
  `CONNECTOR.md` du connecteur Muse dans le même lot ; ancienne et
  nouvelle version notées pour le rollback (§10).
- [ ] **NON VÉRIFIÉ** — Diff mécanique guide ↔ `tools/list` live = ∅
  (sortie conservée), dans les deux sens : aucun outil listé absent
  du guide, aucun outil du guide absent de la liste (hors filtrage
  par scope, documenté).

---

## 5. Déploiement

- [ ] **NON VÉRIFIÉ** — Déploiement exécuté une fois, depuis le
  commit gelé §2, par la route normale du MCP Quantum unique ;
  identifiant de déploiement et horodatage consignés depuis la
  sortie réelle.
- [ ] **NON VÉRIFIÉ** — Aucun autre service Quantum modifié dans le
  même geste (diff de déploiement relu : yourcut + guide + scopes,
  rien d'autre).
- [ ] **NON VÉRIFIÉ** — Santé immédiate : le serveur répond, les
  services existants (chat/wiki/search/…) fonctionnent toujours —
  un déploiement YourCut qui casse l'existant = rollback §10, pas
  de réparation en place improvisée.
- [ ] **NON VÉRIFIÉ** — Journaux du déploiement relus (erreurs,
  avertissements), aucun secret journalisé en clair.

---

## 6. `tools/list` live — matrice de preuve

> Chaque ligne = un appel réel au serveur live, sortie conservée.
> Compter les outils sur la liste réelle, jamais annoncer un total
> de mémoire.

- [ ] **NON VÉRIFIÉ** — Sans aucun scope yourcut : aucun outil
  `yourcut.*` listé, aucun appelable (appel direct refusé typé).
- [ ] **NON VÉRIFIÉ** — Scope `quantum:yourcut:read` seul : exactement
  les outils read gelés listés ; écritures absentes de la liste ET
  refusées en appel direct (`insufficient_scope`).
- [ ] **NON VÉRIFIÉ** — Scope `quantum:yourcut:write` : read + write
  listés (write inclut read), total = formule gelée §1.1, noms
  exacts diffés contre la table §3.
- [ ] **NON VÉRIFIÉ** — Scope `quantum:full` : yourcut inclus, sans
  outil supplémentaire surprise.
- [ ] **NON VÉRIFIÉ** — Consentement « Choisir » partiel (ex. read
  yourcut accepté, write refusé) : la liste reflète exactement le
  choix ; « Tout refuser » : aucun scope accordé, aucun outil.
- [ ] **NON VÉRIFIÉ** — Escalade read → write : nouvel écran de
  consentement exigé, pas d'élévation silencieuse.
- [ ] **NON VÉRIFIÉ** — Outil `yourcut.*` inconnu/forgé : absent de
  la liste, refusé en appel, erreur typée sans fuite d'information.
- [ ] **NON VÉRIFIÉ** — Schémas d'entrée de chaque outil relus dans
  la liste live (types, requis, limites taille/durée, pagination) ;
  aucun média original renvoyé par un outil de lecture (aperçus
  réduits seulement).
- [ ] **NON VÉRIFIÉ** — Bout en bout live sur projet de démonstration
  jetable : lecture → `plan_preview` (diff + hash, zéro mutation
  prouvée) → approbation humaine → écriture → relecture → undo
  exact ; puis refus rejoués : hash modifié d'un tick, révision
  périmée, plan rejoué, plan expiré, clé d'idempotence réutilisée
  pour un autre plan, lot partiellement invalide (rien appliqué).
- [ ] **NON VÉRIFIÉ** — Concurrence : projet modifié par l'humain
  entre preview et apply → `revision_conflict`, projet intact,
  jamais écrasé.

---

## 7. Retest Claude (client réel)

> Dire toujours quelle route a réellement fait le travail (MCP seul,
> sans navigateur de contournement) ; compte et écran réels, pas une
> simulation.

- [ ] **NON VÉRIFIÉ** — Connexion du MCP Quantum unique dans Claude
  depuis un compte de test : page d'auth unique, consentement
  yourcut affiché en français, aucun identifiant à copier-coller par
  l'utilisateur entre écrans (client enregistré automatiquement).
- [ ] **NON VÉRIFIÉ** — Premier appel = `ecosystem.guide`, puis
  `tools/list` : Claude voit exactement les outils du scope accordé
  (§6), cite la version du guide en ligne.
- [ ] **NON VÉRIFIÉ** — Scénario lecture complet dans Claude (lister,
  lire timeline/catalogues, aperçu/QA) sur le projet de
  démonstration, résultats confrontés à l'état réel du projet.
- [ ] **NON VÉRIFIÉ** — Scénario écriture complet : `plan_preview`
  présenté à l'humain, approbation explicite du plan exact,
  écriture hash, vérification aperçu/QA, undo — et refus prouvé si
  l'humain dit non ou si le plan change après approbation.
- [ ] **NON VÉRIFIÉ** — Claude ne peut ni s'auto-approuver, ni
  contourner par un outil hors liste, ni promettre un rendu terminé
  sans `qa_report` (tentatives adversariales consignées).
- [ ] **NON VÉRIFIÉ** — Erreurs comprises et relayées honnêtement par
  Claude (scope manquant → proposer la reconnexion avec le scope ;
  conflit de révision → relire, nouveau plan).
- [ ] **NON VÉRIFIÉ** — Taille téléphone/tablette si le client y est
  utilisé : consentement et approbation exerçables au doigt, aucun
  bouton mort, aucune redirection cassée.

## 8. Retest Muse (client réel)

- [ ] **NON VÉRIFIÉ** — Allowlist client Muse mise à jour dans le
  même lot (noms exacts gelés §1.1) + test d'allowlist vert rejoué ;
  avant ce lot, le client bloquait les outils (comportement voulu),
  après, il laisse passer exactement la liste gelée.
- [ ] **NON VÉRIFIÉ** — Connexion via le connecteur Quantum MCP :
  `ecosystem.guide` appelé en premier (guide obligatoire), version
  lue = version déployée §4, puis `tools/list` conforme §6.
- [ ] **NON VÉRIFIÉ** — Même scénario lecture + écriture approuvée
  qu'au §7, exécuté par Muse via le MCP seul ; route réelle
  déclarée dans le rapport (aucun navigateur, aucun accès direct au
  dépôt déguisé en MCP).
- [ ] **NON VÉRIFIÉ** — Écritures Muse soumises à approbation du
  contenu exact, comme les autres écritures Quantum ; refus et
  expirations de plan respectés sans réessai en boucle.
- [ ] **NON VÉRIFIÉ** — `CONNECTOR.md` synchronisé (§4) relu contre
  le comportement live : scopes, guide obligatoire, approbations.

---

## 9. Révocation

> Références : `docs/connexion-quantum.md` (OAuth 2.1 + PKCE,
> endpoints `/authorize` `/token` `/register` `/revoke`, révocation
> par appareil, famille de tokens). **Tout est à prouver en live ;
> rien n'est supposé parce que l'endpoint existe.**

- [ ] **NON VÉRIFIÉ** — Révocation d'un accès yourcut depuis la page
  du compte (appareil/client nommé, date, scopes, dernière
  activité) : effet immédiat prouvé — `tools/list` sans yourcut,
  appel direct refusé, les autres services du même compte
  inchangés.
- [ ] **NON VÉRIFIÉ** — `POST /revoke` du refresh token (et de
  l'access token quand applicable) : ancien token rejeté partout,
  pas seulement masqué dans l'interface.
- [ ] **NON VÉRIFIÉ** — Rotation du refresh token : ancien refresh
  rejoué → révocation de toute la famille + alerte/notification,
  prouvé par un rejeu réel sur compte de test.
- [ ] **NON VÉRIFIÉ** — Déconnexion hors-ligne : effacement local
  immédiat (coffre OS), révocation serveur mise en file et rejouée
  à la reconnexion, prouvée des deux côtés.
- [ ] **NON VÉRIFIÉ** — Révocation pendant un travail en cours :
  plan approuvé non encore appliqué invalidé ou comportement
  documenté et prouvé ; job en cours arrêté proprement, aucun
  résultat partiel présenté comme terminé.
- [ ] **NON VÉRIFIÉ** — Révocation de l'appairage relais local (par
  appareil) : l'appareil révoqué ne peut plus rien lire ni écrire,
  un nouvel appairage exige un nouveau code à usage unique.
- [ ] **NON VÉRIFIÉ** — Après révocation, reconnexion propre possible
  (nouveau consentement, scopes redemandés explicitement, aucun
  ancien scope ressuscité en silence).
- [ ] **NON VÉRIFIÉ** — Rate limiting actif sur `/authorize`,
  `/token`, `/register`, `/revoke` (et claim relais) : dépassement
  = refus propre, pas de contournement par répétition.

---

## 10. Rollback

> Le rollback se prépare avant (§2) et se prouve, il ne s'improvise
> pas pendant l'incident. Précédent connu : `yourcut.*` déjà déployé
> puis retiré du live une fois (`docs/progress.md`, revert rapporté
> le 2026-12-21) — **rapporté, non re-prouvé ici** ; ne pas supposer
> que la même manœuvre marchera sans la retester.

### 10.1 Déclencheurs (un seul suffit)

- [ ] **NON VÉRIFIÉ** — Critères écrits et acceptés avant déploiement :
  outil listé hors table gelée, écriture sans approbation possible,
  scope contournable, guide ≠ `tools/list`, service Quantum
  existant cassé, secret journalisé, révocation inefficace, erreur
  live non typée sur le chemin d'écriture.

### 10.2 Manœuvre

- [ ] **NON VÉRIFIÉ** — Point de retour identifié (§2) : commit/
  déploiement, version du guide, nombre d'outils live d'avant.
- [ ] **NON VÉRIFIÉ** — Retrait de l'enregistrement `yourcut.*`
  seulement : les autres services Quantum restent en ligne et sont
  re-vérifiés après retrait.
- [ ] **NON VÉRIFIÉ** — Guide revenu à la version d'avant (ou chapitre
  yourcut retiré proprement), `ecosystem.parity` honnête sur l'état
  retiré, `CONNECTOR.md` resynchronisé.
- [ ] **NON VÉRIFIÉ** — Allowlist client Muse revenue en arrière
  dans le même geste, test d'allowlist rejoué.
- [ ] **NON VÉRIFIÉ** — Tokens/scopes yourcut émis entre-temps :
  invalidés ou devenus sans effet prouvé (appel direct refusé),
  utilisateurs concernés informés de ce qui a été retiré et
  pourquoi.
- [ ] **NON VÉRIFIÉ** — Données intactes : projets/bundles des
  utilisateurs non touchés par le retrait, journaux d'écriture
  conservés, aucun plan en attente appliqué après coup.
- [ ] **NON VÉRIFIÉ** — Preuve post-rollback : `tools/list` live sans
  aucun `yourcut.*`, `ecosystem.guide` cohérent, services existants
  fonctionnels, sortie datée conservée.
- [ ] **NON VÉRIFIÉ** — Exercice à blanc du rollback (sur
  environnement de test ou fenêtre contrôlée) effectué AVANT
  l'annonce publique ; durée mesurée, pas estimée.

---

## 11. Signature de clôture MCP

- [ ] **NON VÉRIFIÉ** — Rapport de clôture écrit : preuves §1–§10
  référencées une par une, écarts et non-vérifiés listés
  explicitement, limites assumées nommées (ex. le serveur ne
  distingue pas un « oui » humain d'un appel IA sans confirmation
  sur appareil lié — étape 8 §9.1 — si cette limite subsiste, elle
  est écrite, pas cachée).
- [ ] **NON VÉRIFIÉ** — Passe critic-loop finale relue : exactitude
  des faits, cas limites (vide, concurrence, expiration, fuseaux),
  sécurité (secrets, permissions, injections via sous-titres/
  transcriptions), performance (planche-contact/waveform sur long
  projet, limites déclarées), « qu'est-ce qui ferait échouer ceci
  chez l'utilisateur, sur son appareil réel ? » — réponses prouvées
  ou limites assumées.
- [ ] **NON VÉRIFIÉ** — Annonce publique seulement après preuves
  live (§6–§8) : aucun outil, total ou parité annoncés au-delà de
  ce que `tools/list` live montre le jour de l'annonce.
- [ ] **NON VÉRIFIÉ** — Validation de Nlox consignée sur le résultat
  live réel (pas sur un rapport) avant de passer au Short.

**Porte §11 :** sans signature, pas de Short. Un MCP « presque
prouvé » = pas de Short.

---

## 12. Short officiel — seulement après, en dernier

- [ ] **NON VÉRIFIÉ** — §11 signé ; le Short est produit avec la
  chaîne réelle annoncée (si le Short prétend montrer le MCP, il
  est monté via le MCP live prouvé, route déclarée honnêtement).
- [ ] **NON VÉRIFIÉ** — QA du Short : visionnage complet, audio
  mesuré (LUFS/peak), sous-titres relus, aucun placeholder, droits
  des assets/musique/voix vérifiés (consentement voix si clonage).
- [ ] **NON VÉRIFIÉ** — Publication = approbation séparée et
  explicite de Nlox (destination, titre, description) ; un Short de
  test en prerelease GitHub n'est pas une publication YouTube.
- [ ] **NON VÉRIFIÉ** — Après publication : lien vérifié en ligne,
  fichier source + hash archivés, écart éventuel entre le Short
  publié et le fichier QA signalé.

---

## Annexe — Non-vérifiés connus à l'écriture de cette checklist

Cette tâche n'a exercé **aucun** serveur, client, appareil ni
installeur ; elle a seulement relu des sources du dépôt. Sont donc
explicitement **non vérifiés ici** : l'état live actuel du MCP
Quantum et de ses outils, les compteurs d'outils (34/38/72/73 selon
les sources), les chiffres de tests rapportés par les checkpoints,
l'état des décisions P0 au-delà des fichiers relus, la révocation et
le rollback en conditions réelles, les retests Claude/Muse, et
tout ce qui concerne l'appareil réel de Nlox. Chaque case ci-dessus
reste à cocher le jour venu, preuve à l'appui (§0.3).

Sources relues pour écrire cette checklist (état au 2026-12-21,
à re-mesurer au gel) : `docs/progress.md` (ordre 13:12, checkpoints
06:20/10:38), `docs/catalogue/checkpoint-consolidation-2026-12-21.md`,
`docs/catalogue/MATRICE-1320.md` (totaux), `yourcut/mcp/scopes.py`,
`yourcut/mcp/README.md`, `docs/audit-craft/etape8-mcp-scopes-guide.md`,
`docs/audit-craft/etape8-mcp-mapping.md`, `docs/connexion-quantum.md`.

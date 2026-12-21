# Plan de gel des écritures catalogue — YourCut AI by Quantum

Date de rédaction : 2026-12-21. **Plan seulement : rien n'est gelé,
arrêté, commité, poussé ni branché par ce document.** Son application
exige un ordre explicite de Nlox (ou du coordinateur qu'il mandate),
avec une heure de début nommée.

Sources relues intégralement :

- `docs/catalogue/brief-decisions-executif.md`
- `docs/catalogue/checkpoint-consolidation-2026-12-21.md`

Skills appliqués : `evidence-based-completion`, `critic-loop`.

## 0. Pourquoi, et ce que le gel ne fait pas

Mesures des sources (2026-12-21 16:33 CET) : 239 dossiers
`yourcut/catalogue/`, 194 `.md` racine `docs/catalogue/`, HEAD git
`1709a719…` inchangé, +37 dossiers et +38 documents en ~6 minutes.
Recomptage en lecture seule à la rédaction de ce plan (16:53 CET) :
368 entrées dans `yourcut/catalogue/`, 331 `.md` racine, HEAD toujours
`1709a719e73be2a49dd67ceb7f538b074afbe290`. L'arbre écrivait donc
encore ; ces chiffres sont un indice de mouvement, pas un inventaire.

Le gel sert à rendre un instantané **mesurable et sauvegardable**
(étape 1 « Gel » puis étape 2 « Sauvegarde » des sources). Il ne
sauvegarde rien par lui-même : un manifeste vérifie une copie, il ne
la reconstruit pas. Tant que le push vérifié de P0-1 n'a pas eu lieu,
le risque de perte (VM perdue/remplacée) reste entier, gel ou pas.

## 1. Périmètre gelé

Gel dur (aucune écriture, création, renommage, suppression) sur :

| Zone | Contenu |
|---|---|
| `docs/catalogue/**` | documents, `INDEX.md`, `MATRICE-1320.md`, rapports `agents/` |
| `yourcut/catalogue/**` | les dossiers prototypes (`agent_*`, `p0_*`, `p1_*`, autres) |
| Registre/noms | toute proposition ou enregistrement de nom d'outil `yourcut.*`, alias, mapping `ai_tool` |
| Copies de licences liées au catalogue | notices craft-libs destinées au second push d'étape 0 |

Hors périmètre (le gel catalogue ne les arrête pas, mais voir §7) :
code produit hors catalogue, routines non-YourCut. En revanche,
**aucun commit/push** pendant la fenêtre sauf ceux de la sauvegarde
P0-1 exécutés par l'intégrateur (§3), car un staging qui bouge casse
l'égalité manifeste = stagé exigée par les sources.

Lecture seule toujours autorisée partout : lire, compter, hasher,
auditer sans écrire de rapport dans l'arbre (rapports en mémoire de
tâche ou hors dépôt, sinon ils violent le gel qu'ils décrivent).

## 2. Déclenchement et fenêtre

Paramètres proposés, à confirmer dans l'ordre de gel — ce plan ne les
impose pas :

1. **Préconditions** : décisions P0-1, P0-7, P0-9 reçues (ordre des
   sources) ou, à défaut, ordre explicite de geler quand même pour
   stopper la dérive. Sans P0-1, le gel ne débouche sur aucune
   sauvegarde : fenêtre courte et reprise (§8) obligatoires.
2. **Annonce T−30 min** : le coordinateur diffuse l'ordre (heure T0
   en Europe/Brussels, périmètre §1, durée cible, canal de retour)
   à tous les agents/tâches en cours et **cesse de lancer** toute
   nouvelle tâche écrivant dans le périmètre.
3. **Drainage T−30 → T0** : chaque tâche en cours soit termine son
   écriture en cours et le déclare, soit s'arrête sans écrire et
   déclare son état partiel. Aucune tâche ne démarre une nouvelle
   écriture après l'annonce. Une tâche sans réponse à T0 est traitée
   comme « écrivain inconnu » (§9), pas comme arrêtée.
4. **T0** : gel effectif. L'intégrateur (§3) est le seul écrivain
   restant, et uniquement pour le manifeste et la sauvegarde.
5. **Durée cible proposée** : manifeste + vérification ≤ 1 h,
   sauvegarde P0-1 dans la même fenêtre si P0-1 = A. Plafond dur
   proposé : 4 h. Au-delà, choix explicite du coordinateur :
   prolonger (annoncé, avec nouvelle heure de fin) ou avorter et
   reprendre (§8) — jamais de dégel silencieux par expiration.
6. **Fin de fenêtre** : uniquement sur critères de sortie (§6),
   annoncée par le coordinateur. Pas de reprise « parce que c'est
   l'heure ».

## 3. Qui arrête quoi

| Rôle | Arrête | Continue |
|---|---|---|
| Nlox | — (décide P0-1/P0-7/P0-9, ordonne gel et reprise) | trancher les exceptions §7 |
| Coordinateur | lancer des vagues, prototypes, synthèses/QA sur docs non gelés, propositions de noms | annonces, suivi des accusés d'arrêt, arbitrage d'avortement |
| Agents de vague / prototypes | toute écriture §1, y compris « petit correctif », régénération d'index/matrice, renommage | lecture, analyse, rapport hors arbre |
| Agents doc/synthèse | nouvelles versions (pas de v4 pendant le gel) | relecture du manifeste (§5) |
| Intégrateur (un seul, nommé) | tout sauf manifeste + sauvegarde P0-1 | générer/vérifier le manifeste, commits découpés + push vérifié si P0-1 = A |
| Relecteur (distinct de l'intégrateur) | écrire dans le périmètre | contre-vérification indépendante du manifeste (§5) |
| Automatisations/crons touchant le périmètre | être désactivées ou mises en pause avant T0 par le coordinateur, liste vérifiée | rien dans le périmètre |

Règle d'accusé : le gel n'est « effectif » que lorsque chaque tâche
connue a accusé l'arrêt **ou** est listée comme sans réponse. Le
coordinateur tient cette liste ; elle fait partie de la preuve (§10).

## 4. Manifeste de l'arbre gelé

Généré par l'intégrateur après T0, une seule fois, sur l'arbre gelé :

- **En-tête** : date/heure Europe/Brussels, HEAD git, périmètre §1,
  outil et commande exacte de génération, nom de l'intégrateur,
  décisions P0 applicables.
- **Une ligne par fichier** : chemin relatif, taille en octets,
  sha256, classe git (suivi non modifié / suivi modifié / non suivi /
  ignoré). Les ignorés (~50 600 rapportés, datés, non classés) sont
  inventoriés avec verdict par classe — régénérable justifié /
  archive privée / abandon signé par Nlox — jamais committés tels
  quels ; `.cache/` et patch orphelin en archive privée (sources).
- **Exclusions explicites** : captures PNG (exclues du dépôt selon
  P0-1 = A), `__pycache__` et régénérables justifiés — listés comme
  exclus, pas omis en silence.
- **Totaux par zone et par classe**, recomptés sur l'arbre gelé
  (les chiffres de 16:33/16:53 ne sont pas réutilisés).
- **Scan secrets** de l'instantané figé avant tout staging : résultat
  (propre / trouvailles par chemin) sans jamais recopier une valeur
  de secret dans le manifeste ou un rapport.
- **Empreinte du manifeste lui-même** calculée et conservée hors du
  manifeste (auto-référence impossible) : annoncée au coordinateur
  et copiée hors VM avec la sauvegarde. Le fichier manifeste est la
  seule écriture autorisée dans le périmètre pendant le gel ; il est
  daté, et toute régénération produit un nouveau manifeste versionné,
  jamais une retouche en place.
- **Égalité mécanique** : ce qui est stagé pour P0-1 doit égaler le
  manifeste (mêmes chemins, mêmes sha256 des blobs). Tout écart =
  arrêt de la sauvegarde et diagnostic (§9), pas d'ajustement manuel.

## 5. Vérification (preuve, pas confiance)

1. Relecteur distinct : recompte indépendant (fichiers, totaux,
   échantillon de sha256 recalculés, au minimum `MATRICE-1320.md`
   et les 150 rapports agents) et comparaison au manifeste.
2. Test de stabilité : second passage de hashage à ≥ 15 min
   d'intervalle ; zéro différence exigée. Une différence = un
   écrivain actif = §9.
3. Si P0-1 = A : push vérifié sur le remote (le commit distant est
   relu, pas seulement le code de sortie local), puis restauration
   prouvée en projection (clone/checkout témoin hors arbre de
   travail, comparaison au manifeste).
4. Second push explicite (registre, renommages P0-9, copies de
   licences) = sortie d'étape 0, selon les sources. Aucun
   enregistrement d'outil nouveau avant cette sortie.

## 6. Critères de sortie du gel

Tous requis, dans l'ordre des sources (gel → sauvegarde) :

- [ ] Accusés d'arrêt complets ou écrivains inconnus résolus (§9)
- [ ] Manifeste généré, contre-vérifié, stabilité prouvée (§5.1–5.2)
- [ ] Scan secrets propre ou trouvailles traitées (§7)
- [ ] Sauvegarde P0-1 exécutée selon la décision de Nlox, push relu
      sur le remote, restauration en projection prouvée — ou, si
      P0-1 ≠ A, risque résiduel écrit et accepté par Nlox
- [ ] Gel du registre, des noms et de la formule du compteur porté
      par écrit (P0-7), compteur annoncé uniquement avec sa formule

## 7. Exceptions sécurité (break-glass)

Seules exceptions au gel, chacune minimale et tracée :

- **Secret exposé** découvert dans l'instantané : ne pas le committer,
  retirer le fichier du staging, prévenir Nlox, révocation/rotation
  par lui via le coffre ; le manifeste est régénéré (nouvelle version)
  après traitement. Jamais de valeur de secret dans un rapport.
- **Perte de données imminente** (VM instable, disque plein) :
  copie d'urgence hors VM de l'arbre gelé avant tout le reste ; c'est
  une lecture, elle ne viole pas le gel.
- **Vulnérabilité ou garantie fausse en cours de publication**
  (ex. portes Craft P0-2) : arrêt de la publication d'abord,
  correctif seulement sur ordre de Nlox, limité au périmètre du
  problème.
- **Obligation légale/licence** bloquant la sauvegarde : signalée à
  Nlox, pas contournée en silence.

Procédure commune : arrêter, prévenir coordinateur + Nlox, écrire le
minimum, journaliser (qui, quoi, quand, pourquoi) hors arbre ou en
annexe datée du manifeste, régénérer le manifeste, re-vérifier §5.
Une exception n'élargit jamais le périmètre et ne vaut pas reprise.

## 8. Reprise (dégel phasé)

1. Annonce du coordinateur citant les critères §6 remplis et
   l'empreinte du manifeste de référence.
2. Dégel par zones, une à la fois, dans l'ordre des étapes des
   sources : d'abord clôture (statuts P0-9, index régénéré,
   supersessions) par l'intégrateur + relecteur, puis normalisation,
   puis seulement les vagues de branchement. Pas de « tout le monde
   réécrit partout » le jour du dégel.
3. Chaque agent qui reprend réserve sa zone par écrit (journal de
   progression partagé) avant d'écrire ; un seul push à la fois.
4. Nouveau manifeste de base après la première vague de reprise, pour
   que l'écart arbre/git ne redevienne pas invisible.
5. Si le gel avorte (plafond dépassé, P0-1 refusé/reporté) : reprise
   annoncée de même, avec l'état exact (manifeste partiel conservé,
   risque de perte toujours ouvert écrit noir sur blanc).

## 9. Échecs et avortement

- **Écrivain détecté pendant le gel** (hash qui change, fichier
  nouveau) : fenêtre suspendue, identification de la tâche,
  manifeste invalidé et régénéré après nouvel arrêt accusé. On ne
  « rattrape » pas un manifeste en cours de route.
- **Écart manifeste ≠ stagé** : sauvegarde arrêtée, cause racine
  avant tout nouveau staging.
- **Push échoué ou remote illisible** : le gel tient jusqu'à décision
  du coordinateur (prolonger ou avorter §8.5) ; aucun « c'est
  probablement poussé ».
- **Secret trouvé** : §7, et l'instantané concerné ne part jamais.
- **Tâche sans réponse à T0** : traitée comme écrivain potentiel ;
  stabilité §5.2 exigée avant de conclure, sinon avortement.

## 10. Preuve attendue à l'exécution (pas encore produite)

Ordre de gel daté + liste des accusés d'arrêt ; manifeste + son
empreinte hors fichier ; rapport du relecteur distinct ; deux
passages de hashage identiques ; résultat du scan secrets (sans
valeurs) ; push relu sur le remote et restauration en projection si
P0-1 = A ; annonce de reprise citant §6. Sans ces pièces, le gel est
« annoncé », pas « prouvé ».

## 11. Critic-loop — failles cherchées dans ce plan

- *Un agent déjà lancé n'a pas vu l'annonce* → accusés + stabilité
  §5.2 ; sans réponse ≠ arrêté (§9).
- *Le manifeste dans l'arbre casse le gel qu'il mesure* → seule
  écriture autorisée, datée, empreinte conservée hors fichier (§4).
- *Les ~50 600 ignorés rendent le manifeste ingérable* → verdict par
  classe, pas fichier par fichier quand la classe est régénérable
  justifiée ; mais aucune classe « divers » sans verdict (§4).
- *Geler le catalogue pendant que le code produit bouge fausse le
  staging* → aucun commit/push hors sauvegarde pendant la fenêtre
  (§1) ; si le code doit bouger, il attend ou le gel avorte.
- *Le gel devient permanent par inertie* → plafond dur + choix
  explicite prolonger/avorter (§2.5).
- *« Gelé » confondu avec « sauvegardé »* → §0 et §6 : seul le push
  vérifié + restauration ferment le risque de perte.
- *Exception sécurité utilisée comme passe-droit* → procédure
  commune, journal, régénération du manifeste (§7).
- Qu'est-ce qui ferait échouer ceci chez Nlox ? Un gel annoncé sans
  accusés, un manifeste jamais contre-vérifié, ou une reprise en
  rafale recréant l'écart arbre/git en quelques minutes — d'où
  §3, §5 et §8.2.

## Limites de ce plan

Rédigé à partir des deux seules sources citées en tête, relues
intégralement ; aucun autre document, code, test, binaire ou serveur
exercé. Les durées (T−30, 1 h, 15 min, plafond 4 h) et le découpage
des rôles sont des propositions à confirmer dans l'ordre de gel, pas
des décisions de Nlox. Les compteurs cités datent des sources
(16:33 CET) et du recomptage de 16:53 CET ; l'arbre bougeait encore,
donc aucun ne vaut inventaire. Aucune décision P0 n'est prise ni
supposée ici : sans P0-1/P0-7/P0-9, ce plan reste inapplicable en
l'état, sauf ordre explicite de gel conservatoire (§2.1).

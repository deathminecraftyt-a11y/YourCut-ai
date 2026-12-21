# Plan de régénération INDEX v3 — sections, doublons, v1/v2, validation des liens

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  `docs/catalogue/plan-index-v3.md`. **`INDEX.md` non modifié, aucun
  autre document modifié, aucun commit.** Ce document est le plan de
  régénération, pas l'index régénéré.
- Sources relues : `INDEX.md` (instantané 16:00 CET, 54 indexés),
  `audit-index-v2.md` (recompte 16:08:44 CET, 81 fichiers, 26
  orphelins), `checkpoint-vague-2.md` (16:10:11 CET, 87 puis 90
  fichiers à 16:10:26 CET). Méthode : skill
  `evidence-based-completion` — chaque total ci-dessous est un
  recompte daté, et la section « Non vérifié » liste ce qui ne l'est
  pas.

## 0. État recompé et condition préalable : le gel

Recompte de cette tâche, **2026-12-21 16:11:51 CET** (script Python
lecture seule sur `docs/catalogue/*.md`, niveau supérieur) :

| Compteur | INDEX 16:00 | audit 16:08:44 | checkpoint 16:10:26 | recompte 16:11:51 |
|---|---:|---:|---:|---:|
| `.md` niveau supérieur | 55 | 81 | 90 | **96** |
| Indexés (cibles uniques liées) | 54 | 54 | — | **54** |
| Orphelins (hors `INDEX.md`) | 0 | 26 | — | **41** |
| Liens dans `INDEX.md` / cassés | — | 75 / 0 | — | **75 / 0** |
| Dérive lignes+H1 des 54 lignes de tableau | — | 0 | — | **0** |

La vague écrivait encore pendant ce plan : 94 fichiers à 16:11:26
CET, 96 à 16:11:51 CET (**+2 en 25 s** : `qa-ai-tool-mapping.md`,
`spec-normalizer-prototype.md`). Avec le présent plan, le total
passe à **97 fichiers / 42 orphelins**, et ce plan est lui-même à
indexer (section Plans, voir §2). **Tous les totaux de ce plan sont
donc des instantanés à recompter, pas des cibles à recopier.**

**Condition préalable bloquante — ne régénérer qu'après gel :**

1. Le coordinateur annonce la fin de la vague et attribue `INDEX.md`
   en zone exclusive à un seul agent régénérateur ; pendant la
   régénération, aucun autre agent n'écrit dans `docs/catalogue/`.
2. Preuve de gel : deux comptages `ls docs/catalogue/*.md | wc -l`
   à **≥ 60 s d'intervalle, identiques**, et mtime le plus récent
   inchangé entre les deux passes. Si un fichier arrive entre les
   passes : abort, re-gel, on ne « rattrape » pas à la main.
   (Référence : +26 documents en ~9 min selon `audit-index-v2.md`,
   +3 en 15 s selon `checkpoint-vague-2.md` — régénérer pendant la
   vague produit un index périmé à la naissance.)
3. Avant écrasement : copie de sauvegarde de l'ancien `INDEX.md`
   hors dépôt (ex. `/tmp/INDEX-avant-v3.md`) + son SHA-256 noté dans
   le rapport, car `docs/catalogue/` est entièrement non suivi par
   git (0 fichier suivi, vérifié par l'audit) : sans copie, aucun
   retour arrière possible.

## 1. Règles de classement (un seul domicile par document)

- **Type avant thème** : chaque document a exactement **une** ligne
  de tableau, dans la section de son type (préfixe/suffixe du nom,
  confirmé par le H1). Les thèmes transverses (licence, approbation,
  outils…) sont traités par renvois dans la section finale
  « Doublons, v1/v2 et lectures ensemble », jamais par double ligne.
  Exemples : `plan-copie-notices.md` va en Plans (renvoi licence),
  `manifest-diff-prototype.md` en Prototypes (renvoi sauvegarde),
  `plan-sauvegarde-hors-vm.md` en Plans (renvoi sauvegarde).
- **Ordre alphabétique** des noms de fichier dans chaque section ;
  le compteur entre parenthèses dans le titre de section égale le
  nombre de lignes de tableau de la section ; la somme des sections
  égale le total indexé annoncé en en-tête.
- **Lignes et H1 générés par script**, jamais recopiés à la main :
  H1 = premier titre `# ` du fichier ; lignes = nombre de sauts de
  ligne (`wc -l`), même convention que l'index actuel (dérive 0
  vérifiée sur les 54 lignes actuelles). Échapper tout `|` éventuel
  dans un H1 pour ne pas casser le tableau.
- En-tête du nouvel index : instantané daté (CET), total indexé
  (+ `INDEX.md` = total fichiers), périmètre, hors-périmètre
  recompé (`agents/` 150 JSON, `managers/`, `build_matrix.py`,
  `queue_manager.py`, `slices-150.json` — à revérifier au gel, pas
  à recopier d'ici).

## 2. Sections proposées pour l'INDEX v3

Changement structurel unique : l'actuelle section 8 « Plans,
prototypes, registre et CI » (10) + section 12 « Arrivés pendant
l'inventaire » (1) éclatent en **Plans** et **Prototypes**, car la
croissance est concentrée là (`plan-` 18 et `qa-` 18 fichiers au
recompte, contre 13/14 à l'audit). La section 12 disparaît : un
document arrivé après le gel attend la régénération suivante, il
n'entre pas en « à classer ». Les sections 1, 3, 4, 5, 6 sont
inchangées ; Sécurité, Licence, Sauvegarde sont renumérotées 10–12.

Totaux à l'instantané 16:11:51 CET **+ ce plan** (97 fichiers,
96 à indexer) — à recompter au gel :

| § | Section | Actuel | + orphelins | = v3 |
|---|---|---:|---:|---:|
| 1 | Catalogue et matrice (source) | 2 | 0 | 2 |
| 2 | Synthèses, checkpoints et audits | 6 | 4 | 10 |
| 3 | Décisions à trancher (Nlox) | 2 | 0 | 2 |
| 4 | P0 — contrats bloquants | 8 | 0 | 8 |
| 5 | P1 — contrats par domaine | 6 | 0 | 6 |
| 6 | Intégration vagues A–G | 7 | 0 | 7 |
| 7 | QA du catalogue | 7 | 12 | 19 |
| 8 | Plans | 6* | 13 | 19 |
| 9 | Prototypes | 5* | 13 | 18 |
| 10 | Sécurité — baseline | 1 | 0 | 1 |
| 11 | Licence et attribution | 1 | 0 | 1 |
| 12 | Sauvegarde et restauration | 3 | 0 | 3 |
| | **Total indexé** | **54** | **42** | **96** |

\* Décomposition de l'actuelle §8 (10) + §12 (1) : Plans =
`plan-build-matrix`, `plan-correction-statuts`, `plan-licence-suite`,
`plan-normalisation`, `plan-registre-outils`, `plan-tests-ci` (6) ;
Prototypes = `registre-outils-prototype`, `validateur-matrice`,
`ci-gate-prototype`, `renommage-rapports` (prototype d'après son H1
malgré l'absence de suffixe) + `g1-processus-prototype` ex-§12 (5).

Affectation des 42 orphelins (41 recompés + ce plan) :

- **§2 Synthèses, checkpoints et audits (+4)** :
  `synthese-integration-v2.md`, `reconciliation-outils-vagues.md`,
  `checkpoint-vague-2.md`, `audit-index-v2.md`.
- **§7 QA (+12)** : `qa-ai-tool-mapping.md`,
  `qa-approval-verifier.md`, `qa-effect-catalogue.md`,
  `qa-g1-processus.md`, `qa-integration-bde.md`, `qa-jti-store.md`,
  `qa-plan-cloture-managers.md`, `qa-plan-corrections-bde.md`,
  `qa-plan-sauvegarde-hors-vm.md`, `qa-renommages-vagues.md`,
  `qa-synthese-integration.md`, `qa-synthese-v2.md`.
- **§8 Plans (+13)** : `plan-agent-loop-approbation.md`,
  `plan-ai-tool-96.md`, `plan-cloture-managers.md`,
  `plan-copie-notices.md`, `plan-corrections-bde.md`,
  `plan-corrections-effect-catalogue.md`, `plan-gel-noms-outils.md`,
  `plan-lot-a1-verificateur.md`, `plan-lots-hk.md`,
  `plan-sauvegarde-hors-vm.md`, `plan-spec-v1.md`,
  `plan-synthese-v3.md`, et ce plan `plan-index-v3.md`.
- **§9 Prototypes (+13)** : `ai-tool-mapping-prototype.md`,
  `alias-outils-prototype.md`, `approval-verifier-prototype.md`,
  `effect-catalogue-prototype.md`, `g1-processus-v2-prototype.md`,
  `jti-store-prototype.md`, `manifest-diff-prototype.md`,
  `normalisation-imports-prototype.md`,
  `notices-bundle-prototype.md`, `notices-collecteur-prototype.md`,
  `queue-alignement-prototype.md`,
  `resolution-matrice-prototype.md`,
  `spec-normalizer-prototype.md`.

Tout document arrivé entre ce plan et le gel se classe par les
mêmes règles de préfixe/suffixe (`plan-` → §8, `qa-` → §7,
`*-prototype` → §9, `synthese-`/`checkpoint-`/`audit-` → §2) ; tout
nom ne rentrant dans aucune règle est signalé au coordinateur,
pas rangé au jugé.

## 3. Doublons et paires v1/v2

État recompé à 16:11:51 CET (96 fichiers) : **0 doublon exact**
(SHA-256 tous différents), **0 H1 en double**, tous les fichiers
ont un H1. Similarité de contenu (shingles de 5 mots, Jaccard,
même méthode que l'audit) : une seule paire > 0,3 —
`decisions-nlox-v2.md` ↔ `decisions-nlox.md` à **0,387** (v2 qui
remplace la v1, attendu) ; paire suivante à 0,082
(`plan-corrections-bde.md` ↔ `qa-integration-bde.md`, plan qui
répond à sa QA). **Aucune suppression de doublon n'est justifiée** ;
la régénération ne supprime, ne renomme et ne déplace aucun document.

Marquages v1/v2 à porter dans la section finale du nouvel index
(la v1 reste indexée, étiquetée « remplacé / historique ») :

| Paire | Preuve | Marquage v3 |
|---|---|---|
| `decisions-nlox.md` → `decisions-nlox-v2.md` | v2 ligne 3 : « Remplace `decisions-nlox.md` (v1) » | déjà dans l'index actuel, conserver |
| `synthese-integration.md` → `synthese-integration-v2.md` | v2 en-tête : « corrige les 8 incohérences de `qa-synthese-integration.md` » | **nouveau** : v1 historique, lire la v2 |
| `g1-processus-prototype.md` → `g1-processus-v2-prototype.md` | v2 ligne 3 : « successeur du prototype `g1-processus-prototype.md` » | **nouveau** : v1 historique, sortir de l'ex-§12 vers §9 |
| `synthese-integration-v2.md` → future v3 | `plan-synthese-v3.md` ligne 5 : « Ce document est le plan d'écriture de la v3, pas la synthèse v3 » | ne **pas** marquer la v2 périmée : la v3 n'existe pas encore |

Faux amis à ne pas présenter comme des paires v1/v2 :
`audit-index-v2.md` (audit de l'index, pas successeur d'un
`audit-index.md`), `qa-synthese-v2.md` (QA *de* la synthèse v2),
`plan-spec-v1.md` ↔ `spec-normalizer-prototype.md` (plan et
prototype complémentaires, comme `plan-registre-outils.md` ↔
`registre-outils-prototype.md`).

Thèmes éclatés à renvoyer en « lectures ensemble » (reprendre et
mettre à jour les listes de `audit-index-v2.md` §5 au gel, en y
ajoutant les arrivés : ex. approbation += `plan-lot-a1-verificateur.md`,
`qa-approval-verifier.md` ; outils += `plan-ai-tool-96.md`,
`ai-tool-mapping-prototype.md`, `qa-ai-tool-mapping.md` ;
sauvegarde += `plan-sauvegarde-hors-vm.md`,
`qa-plan-sauvegarde-hors-vm.md`, `manifest-diff-prototype.md` ;
effets += `plan-corrections-effect-catalogue.md`). Conserver aussi
les avertissements existants : noms trompeurs
`synthese-50agents.md` / `checkpoint-50agents.md` (150 agents),
instantanés périmés dès la vague suivante (checkpoints §2,
`managers/queue.json`), licence et sécurité éclatées.

Règle de contrôle à la régénération : recompter SHA-256 + H1 +
Jaccard sur le corpus gelé ; toute paire > 0,3 non expliquée par
une déclaration de remplacement est signalée au coordinateur
avant publication de l'index, pas tranchée par le régénérateur.

## 4. Validation des liens (avant et après écriture)

État actuel vérifié : `INDEX.md` contient 75 liens Markdown pour
54 cibles uniques, **0 cassé** (les 21 liens surnuméraires sont les
renvois voulus de la section doublons). Dans tout le catalogue, les
seuls liens Markdown sont ceux de l'index, plus un faux positif :
le littéral `[...](...)` cité dans `audit-index-v2.md` — le
validateur doit ignorer les spans de code et ce placeholder, sinon
il signalera un lien cassé inexistant. Les autres documents citent
leurs références en `` `code` `` (525 occurrences, 14 cibles
introuvables classées par l'audit comme futurs/externes/négatifs) :
**ce ne sont pas des liens et la régénération ne les « répare »
pas** ; leur classification exhaustive reste un audit séparé.

Procédure de validation, à exécuter par script et à joindre en
preuve au rapport de régénération (sorties réelles, pas d'affirmation) :

1. **Inventaire gelé** : liste triée des `*.md` niveau supérieur ;
   total fichiers, total à indexer = total − 1 (`INDEX.md`).
2. **Génération** des lignes par script (nom, H1, lignes) selon §1–2.
3. **Contrôles sur le nouvel index écrit**, par relecture du fichier
   (pas sur le brouillon en mémoire) :
   - chaque cible de lien relatif existe dans `docs/catalogue/` :
     **0 lien cassé** ;
   - cibles uniques des lignes de tableau = total à indexer ;
     **0 orphelin, 0 ligne en double** (les renvois de la section
     finale sont comptés à part et doivent eux aussi résoudre) ;
   - compteur de chaque titre de section = lignes de sa section ;
     somme des sections = total annoncé en en-tête ;
   - H1 et lignes de chaque ligne = recompte du fichier cible :
     **dérive 0** ;
   - aucun lien externe ni ancre `#…` introduit (il n'y en a aucun
     aujourd'hui ; si un jour il y en a, valider l'ancre contre les
     titres du fichier cible).
4. **Contrôle de mouvement final** : recompter les `*.md` après
   écriture ; si le total a bougé depuis le gel, l'index est daté
   de son instantané et l'écart est annoncé dans le rapport —
   pas de retouche silencieuse.
5. **Git** : la régénération ne committe pas (zone du coordinateur) ;
   rapporter le SHA-256 de l'ancien et du nouvel `INDEX.md` et le
   diff de totaux (54 → total gelé).

Critère d'acceptation : gel prouvé (deux comptages identiques),
0 lien cassé, 0 orphelin, 0 doublon de ligne, dérive H1/lignes 0,
sommes de sections exactes, marquages v1/v2 du §3 présents.
Tout écart = index non livré, cause rapportée, ancien index restauré
depuis la copie de sauvegarde si l'écriture a eu lieu.

## Non vérifié

- Contenu interne des documents (affirmations, chiffres métier) :
  seuls noms, H1, lignes, liens, empreintes et similarité de
  surface ont été recompés, ici comme dans l'audit.
- Fichiers créés après 16:11:51 CET par la vague encore active :
  non comptés ; les affectations du §2 valent pour les 42
  orphelins nommés, le reste suit les règles de préfixe.
- Classification exhaustive des 14 cibles `` `*.md` `` introuvables
  signalées par `audit-index-v2.md` : non refaite, hors périmètre
  de la régénération.
- Hors-périmètre (`agents/`, `managers/`, `.py`, `.json`) non
  recompé par ce plan : valeurs reprises de l'audit/checkpoint,
  à revérifier au gel.

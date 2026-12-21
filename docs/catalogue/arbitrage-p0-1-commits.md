# Arbitrage P0-1 — commits + push dès l'étape 2 ou commits en étape 10 ?

Date : 2026-12-21. **Document d'arbitrage seul : rien n'est décidé,
appliqué, committé ni poussé par ce fichier.** Zone exclusive de cette
tâche : ce fichier. Skills : `evidence-based-completion`, `critic-loop`.

Sources lues : `checklist-application-catalogue.md` (313 lignes, présente,
non suivie par git) et la définition de P0-1 dans
`decisions-nlox-v3.md` (§ « P0-1. Sauvegarde du travail local »).

## 1. La tension, exactement

- **P0-1, option A (recommandée par les sources)** : « commits découpés +
  push vérifié sur le remote », avec portes durcies (instantané figé
  scanné, égalité mécanique blobs stagés = manifeste, inventaire des
  ignorés par classe avec verdict, restauration prouvée en projection),
  captures PNG exclues (P1-8), patch orphelin et `.cache/` en archive
  privée jamais committés tels quels, chemins `/home/…/` et e-mails
  neutralisés avant gel. P0-1 est classé « avant tout codage ».
  L'option B de P0-1 est « archive privée hors VM seule, commits plus
  tard », jugée insuffisante par les sources.
- **Checklist, ordre imposé** : gel → sauvegarde (étape 2 : archive tar
  + SHA-256, copie hors VM si P0-1 = A) → renommage → queue → statuts →
  ai_tool/spec → imports → tests → CI → **commit par lots (étape 10)**,
  6 lots, push après chaque lot ou en fin de série « selon P0-1 ».
- La checklist signale elle-même la tension (étape 2, encadré ⚠️) et
  propose un remède : si P0-1 = A strict, « le lot 1 de l'étape 10
  remonte ici (commit + push de l'état gelé, avant tout renommage) et
  l'étape 10 ne garde que les lots de transformation ». « Ne pas
  décider seul : marquer le choix dans le journal. »

Donc : la checklist telle qu'écrite applique, pour les commits, le
calendrier de P0-1 **B**, tout en gardant l'archive de l'étape 2. Ce
n'est pas forcément une erreur — mais ce n'est pas P0-1 A, et le choix
doit être explicite.

## 2. Ce que la passe critique ajoute (failles du remède proposé)

1. **Le lot 1 seul ne satisfait pas P0-1 A.** Le lot 1 = « état
   gelé/docs » (décisions, checkpoint, plans, checklist, `INDEX.md`).
   Or le périmètre de P0-1 est tout le travail local : au moment de
   cette analyse, `git status` mesure encore **211 fichiers modifiés**
   (HEAD `1709a71`, branche `main`), et **0 fichier suivi** dans
   `docs/catalogue/` + `yourcut/catalogue/` (2 entrées non suivies,
   dossiers entiers). Remonter le seul lot 1 laisserait les rapports,
   la queue, les `spec.json` et les 211 modifiés hors git pendant
   toutes les transformations des étapes 3 à 9 — exactement la fenêtre
   de risque que P0-1 veut fermer.
2. **Deux décisions de l'étape 10 bloquent en réalité l'étape 2** si A
   strict : P1-8 (captures PNG : hors dépôt ou git-lfs) et le suivi git
   des deux dossiers catalogue (« sans suivi, les lots 2–5 n'existent
   pas », étape 10). En A strict, elles doivent être tranchées **avant**
   le premier commit, pas en fin de parcours.
3. **Circularité CI/push** : l'étape 9 exige en preuve « URL du run CI
   vert sur le commit poussé », mais les commits sont en étape 10.
   Dans l'ordre actuel, la preuve CI ne peut donc arriver qu'après
   l'étape 10 ; en A strict, un push d'étape 2 déclencherait la CI sur
   l'état gelé non transformé (résultat possiblement rouge, à assumer
   ou à neutraliser). Dans les deux cas, l'ordre 9 → 10 doit être
   réécrit selon l'option choisie.
4. **Push ≠ sauvegarde privée.** Le dépôt est public (la checklist le
   note pour les minutes Actions). Pousser l'état gelé sur `main`
   publie l'état pré-normalisation : 20 rapports non paddés, queue
   périmée, compteurs non rétrogradés (les « 23 » sur-vendus), chemins
   et e-mails si la neutralisation est incomplète. Une branche de
   sauvegarde poussée est tout aussi publique ; la supprimer ensuite
   ne garantit pas l'effacement côté hébergeur.
5. **Archive sur la VM ≠ sauvegarde, commit local ≠ sauvegarde.**
   L'archive tar de l'étape 2 ne protège de la perte de VM que si la
   copie hors VM est réellement faite et sa restauration prouvée
   (la checklist l'exige, à juste titre). Symétriquement, des commits
   locaux sans push ni copie hors VM protègent des erreurs de
   manipulation (rollback fin), pas de la perte de la machine.
   Le manifeste, lui, ne reconstruit rien (rappelé par les deux
   sources).

## 3. Options

### Option A — P0-1 A strict, intégral, dès l'étape 2

Commits découpés + push vérifié de **tout** l'état gelé (pas seulement
le lot 1 : docs, rapports + queue, `spec.json`, et les modifiés hors
catalogue découpés en lots nominatifs) avant tout renommage ; l'étape
10 ne garde que les lots de transformation, chacun committé/poussé
après sa preuve.

- ✅ Protection maximale et immédiate : perte de VM = perte bornée au
  travail postérieur au push ; rollback par `git revert` à chaque
  étape ; diffs des transformations lisibles lot par lot.
- ✅ Conforme à la lettre de P0-1 A et à « avant tout codage ».
- ❌ Gel long : scan secrets/chemins/e-mails, inventaire des ignorés
  (~50 600 non classés selon les sources), P1-8 et suivi git à
  trancher d'abord ; staging nominatif de centaines de fichiers,
  jamais `git add -A`.
- ❌ Historique public de l'état pré-normalisation (voir §2.4) et CI
  déclenchée sur cet état ; risque de conflits si un autre agent
  pousse sur `main` pendant le gel.
- ❌ Cartes d'approbation push à prévoir (une par push, pas par lot si
  les lots sont poussés en une fois — mais alors la preuve « push
  après chaque lot » tombe).

### Option B — Checklist telle qu'écrite (archive étape 2, commits étape 10)

Archive + manifeste + restauration prouvée en étape 2 ; transformations
étapes 3–9 sur l'arbre local ; 6 lots committés/poussés en étape 10.

- ✅ Historique propre : seuls des états transformés, testés, entrent
  dans git ; pas de publication intermédiaire ; gel court.
- ✅ Aucune décision P1-8 / suivi git à précipiter.
- ❌ C'est le calendrier de P0-1 B, pas A : pendant les étapes 3–9,
  l'unique filet est l'archive. Si la copie hors VM n'est pas faite ou
  pas restaurable, une perte de VM perd le catalogue **et** les
  transformations en cours ; rollback = restauration d'archive, sans
  diff git pour diagnostiquer.
- ❌ Preuve CI (étape 9) impossible avant l'étape 10 (§2.3) : à
  réécrire en « CI vérifiée après le push final ».
- ⚠️ N'est défendable que si l'archive hors VM chiffrée + restauration
  prouvée sont traitées comme bloquantes en étape 2, pas optionnelles.

### Option C — Hybride « sauvegarde complète, publication différée »

Étape 2 en deux temps : (1) filet privé immédiat — archive chiffrée
hors VM (clé détenue par Nlox hors VM et hors chat, comme prévu par
P0-1 A) + manifeste + restauration prouvée en projection ;
(2) commits locaux découpés de l'état gelé (mêmes lots nominatifs que
l'option A, égalité blobs = manifeste vérifiée), exportés hors VM en
`git bundle` chiffré avec l'archive. Push sur le remote seulement en
étape 10, après transformations et tests, lot par lot.

- ✅ Couvre les deux risques séparément : perte de VM (archive +
  bundle hors VM) et erreur de transformation (rollback git local,
  diffs lisibles dès l'étape 3).
- ✅ Rien de public avant l'état final ; pas de CI rouge intermédiaire
  sur `main` ; gel plus court qu'en A (le scan reste requis avant
  commit local, mais une imperfection n'est pas publiée).
- ❌ Ne satisfait pas la **lettre** de P0-1 A (« push vérifié » dès la
  sauvegarde) : exige que Nlox amende P0-1 en « sauvegarde vérifiée
  hors VM dès l'étape 2, push en étape 10 ». Sans cet amendement
  explicite, c'est un écart assumé, pas une conformité.
- ❌ Discipline requise : le bundle doit être régénéré/ré-exporté à
  chaque lot de transformation, sinon la copie hors VM vieillit en
  silence. À inscrire comme preuve d'étape, pas comme bonne intention.

### Option D — Hybride « push de sauvegarde sur branche dédiée »

Comme A, mais l'état gelé est poussé sur une branche
`sauvegarde/catalogue-2026-12-21` (nom à confirmer), `main` ne reçoit
que les lots transformés en étape 10 ; la branche est supprimée après
vérification du push final.

- ✅ Preuve remote immédiate (conforme à la lettre de P0-1 A) sans
  polluer l'historique de `main` ; rollback par branche.
- ❌ Dépôt public : la branche est publique tant qu'elle existe, et sa
  suppression n'efface pas rétroactivement (§2.4) — le scan
  secrets/chemins reste donc aussi strict qu'en A.
- ❌ CI possiblement déclenchée sur la branche (selon les workflows) ;
  protection de branche et droits de push non vérifiés ici.

## 4. Recommandation (à valider ou rejeter par Nlox)

**Option C**, parce qu'elle ferme le risque réel de P0-1 (perte du
travail local) dès l'étape 2 sans publier un état pré-normalisation
sur un dépôt public, et qu'elle donne le rollback git fin pendant les
transformations. Son prix est un amendement explicite de la lettre de
P0-1 A (« push vérifié » → « sauvegarde hors VM vérifiée, push en
étape 10 »).

Si la preuve remote immédiate est non négociable pour Nlox, **option
D** plutôt que A : même protection, `main` propre. L'option B n'est
recommandée que si l'archive hors VM chiffrée + restauration prouvée
deviennent bloquantes en étape 2 — sinon elle laisse le risque
principal ouvert, comme le dit déjà P0-1.

Dans tous les cas, trois corrections de checklist découlent du choix
(à appliquer par la tâche qui en a la zone, pas ici) : remonter P1-8
et la décision de suivi git avant le premier commit ; réécrire
l'ordre/preuve CI des étapes 9–10 ; et, si A ou D, remplacer « le
lot 1 remonte » par le périmètre complet de l'état gelé.

**Défaut sans réponse de Nlox : fail-closed** — aucune transformation
des étapes 3–9, lecture/prototype seulement (règle R0 déjà posée par
les sources). Ce document ne tranche rien.

## 5. Questions copiables pour Nlox

```
P0-1 commits : A (push main dès étape 2) / B (commits étape 10) /
C (archive+bundle chiffrés hors VM étape 2, push étape 10) /
D (push branche sauvegarde étape 2, main en étape 10) ?
Périmètre : catalogue seul, ou tout le travail local (211 modifiés inclus) ?
État gelé pré-normalisation public sur GitHub : accepté oui/non ?
```

## 6. Preuves et limites

- Mesuré le 2026-12-21 pour ce document : HEAD `1709a71`, branche
  `main`, 211 fichiers modifiés, 55 entrées non suivies au sens
  `git status --porcelain` (dossiers entiers comptés pour 1, d'où
  l'écart avec les « 1 053 non suivis » fichier par fichier des
  sources), 0 fichier suivi dans `docs/catalogue/` +
  `yourcut/catalogue/`, checklist présente et non suivie. Chiffres
  périssables : l'arbre bouge, re-mesurer au gel.
- Lecture documentaire uniquement : aucun code, test, scan de secrets,
  inventaire d'ignorés, archive, commit, push ni appel MCP faits pour
  ce document ; aucun autre fichier touché.
- Non vérifiés : visibilité réelle du dépôt et protections de branche
  côté GitHub (repris de la checklist : « dépôt public »), déclenchement
  CI sur branche de sauvegarde, taille réelle de l'archive/bundle,
  faisabilité du chiffrement `gpg` avec clé hors VM (dépend de Nlox),
  état des autres agents écrivant dans l'arbre au moment du gel.
- Passe critique appliquée : lot 1 insuffisant vs périmètre P0-1,
  P1-8/suivi git bloquants dès l'étape 2 en A strict, circularité
  CI/push étapes 9–10, push public ≠ sauvegarde privée, archive VM /
  commit local seuls insuffisants, bundle hors VM à ré-exporter par
  lot. Question finale du skill : ce qui ferait échouer ceci chez
  Nlox = une sauvegarde « faite » mais jamais restaurée en projection,
  ou une clé de chiffrement perdue — d'où la restauration prouvée
  comme preuve bloquante dans toutes les options.

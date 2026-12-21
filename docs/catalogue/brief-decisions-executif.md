# Brief exécutif — décisions YourCut AI by Quantum

Date : 2026-12-21. Pour Nlox. **Aucune décision ci-dessous n'est prise.**
Les options « A » sont les recommandations des documents sources, en
attente de ta réponse. Ce brief ne lance rien : aucun commit, aucun
push, aucun branchement, aucun MCP, aucun Short.

Sources relues intégralement (chemins vérifiés existants le
2026-12-21, empreintes conformes à celles du checkpoint) :

- `docs/catalogue/checkpoint-consolidation-2026-12-21.md`
- `docs/catalogue/decisions-nlox-v3.md` (20 décisions : 9 P0, 11 P1,
  aucune tranchée)
- `docs/catalogue/synthese-integration-v3.md` — **brouillon, pas une
  version gelée**, hypothèse conditionnelle « tout en A »
- `docs/catalogue/MATRICE-1320.md` (catalogue 1 320 fonctionnalités)

Déjà décidé par toi, non redemandé ici : `yourcut.*` dans le MCP
Quantum **unique** en toute dernière étape technique, Short officiel
**après** le MCP, aucun achat sans accord, style bleu royal
translucide.

## Le verdict en 30 secondes

Le catalogue est classé et les prototypes s'accumulent, mais **rien
de nouveau n'est branché au produit** et **le travail local n'est pas
sauvegardé dans git**. Le blocage n'est plus « il manque des
prototypes » : c'est « il manque 5 décisions, puis un gel, puis une
sauvegarde ». Tant que ces décisions ne sont pas prises, le défaut
applicable est fail-closed : fermé, différé ou hors V2 — jamais
enregistré ni promis.

## 1. État prouvé vs non prouvé

### Prouvé par mesure (checkpoint, 2026-12-21 16:33 CET)

Chiffres datés : l'arbre bougeait encore (+37 dossiers prototypes et
+38 documents en ~6 minutes avant la mesure). À recompter sur arbre
gelé avant tout usage décisionnel.

| Élément | Mesure du 2026-12-21 16:33 CET |
|---|---|
| Rapports agents du catalogue | **150/150**, aucun manquant |
| Matrice 1 320 | présente, empreinte stable vs manifeste de 16:27 |
| Dossiers prototypes `yourcut/catalogue/` | **239** (150 `agent_*`, 8 `p0_*`, 6 `p1_*`, 75 autres) |
| Documents `docs/catalogue/` racine | **194 `.md`** |
| HEAD git | `1709a719…`, inchangé pendant que tout s'accumulait hors git |
| Décisions v3 | 20, **aucune tranchée** |

### Rapporté par les sources, non re-prouvé

- **3 073 `def test_`** : comptage statique, aucun test exécuté dans
  le checkpoint. Des tests purs verts seraient un indice, pas une
  preuve sur la surface réelle.
- **311 tests (184 + 127)** relancés par une seule synthèse antérieure ;
  oracles « 16 cas G2 » / « 27 cas G3 » rapportés, non re-vérifiés.
- Compteur IA : 23 annoncées → **16 provisoires dont 6 à re-prouver**
  si P0-9 = A ; `test_agent_loop` rapporté à **3 échecs
  `approval_unverified` sur 12**.
- Notices craft-libs copiées dans le dépôt ; leur présence dans un
  installeur livré n'est **pas** prouvée (aucun listing d'artefact relu).
- Compteur d'outils en conflit : « 72 » désigne trois compositions
  différentes ; « 82 » est absent des sources. **Aucun total ne doit
  être annoncé sans sa formule.**

### Non prouvé / non fait

- Les 239 dossiers sont de la **logique pure, non commitée, non
  branchée** au produit ni au MCP. « Dossier livré » ≠ fonctionnel.
- Aucun export IA : `render_create` est rapporté en `_NOT_WIRED`,
  0 route d'export sur 7 `ready`.
- Aucun MSI/installeur, binaire release, serveur MCP, `tools/list`
  réel, rendu, voix ou appareil réel exercé dans les sources relues.
- État git complet et état distant non re-mesurés ; dernier état
  rapporté (daté, périssable) : 211 modifiés, ~1 053 non suivis,
  0 stagé, ~50 600 ignorés non classés.
- **Risque de perte élevé et ouvert** : le manifeste vérifie une
  copie, il ne la reconstruit pas. Perte ou remplacement de la VM
  avant sauvegarde = perte du catalogue, des 150 rapports et des
  prototypes non poussés.

## 2. Les 5 décisions bloquantes prioritaires

Sélection : les 3 décisions immédiates imposées par les sources, dans
leur ordre (**P0-1 → P0-7 → P0-9**), puis les 2 portes de sécurité
suivantes du checkpoint (**P0-2, P0-3**). Les 15 autres décisions
(4 P0 + 11 P1) restent en attente et ne seront demandées qu'avant le
lot qu'elles bloquent — elles ne sont pas annulées.

Règle des sources : tout choix non-A hors P0-2/P0-3 = replan du lot
touché **avant** codage.

### Décision 1 — P0-1 : sauvegarder le travail local ?

- **A (recommandé)** : commits découpés + push vérifié sur le remote,
  captures PNG exclues du dépôt, portes durcies : instantané figé
  scanné (secrets, chemins personnels), égalité mécanique entre ce qui
  est stagé et le manifeste, inventaire des fichiers ignorés classé
  avec verdict (régénérable / archive privée / abandon signé par toi),
  restauration prouvée en projection.
- **B** : archive privée hors VM seule, commits plus tard.
- **Conséquence** : B ne couvre pas tout (modifiés, ignorés classés)
  et laisse le risque principal ouvert. Sans décision : aucun codage
  dans l'arbre, lecture/prototype seulement — et le risque de perte
  reste entier.

### Décision 2 — P0-7 : registre canonique, gel des noms, définition du compteur ?

- **A (recommandé)** : registre plat `yourcut.<objet>[_<qualificatif>]_<verbe>`,
  `_plan` banni, plafond dur 120, cible maturité ~103 ; compteur
  **cœur 72 exact** (38 + A–D 12 + E 19 + normalisation 1 + H 2),
  collaboration et lots I/K hors cœur ; gel de tout nouvel
  enregistrement d'outil jusqu'au registre + contrôle anti-doublon
  sur la matrice entière.
- **B** : garder l'ancienne définition du « ~72 » (collaboration
  dedans, ou 72 atteint via 2 outils système/intégration).
- **Conséquence** : en B, le total réel (≤ 78–91 selon inclusions)
  devient un dépassement à réviser et les enveloppes sont à
  replanifier. Sans décision : aucun outil enregistré, même en
  lecture ; les ~1 157 noms proposés continuent de s'accumuler en
  doublons.

### Décision 3 — P0-9 : compteur IA honnête ?

- **A (recommandé)** : 7 rétrogradations + 2 renommages ; compteur
  23 → **16 provisoires, dont 6 à re-prouver** dès que
  `test_agent_loop` repasse au vert, sinon rétrogradées à leur tour.
- **B** : règle stricte, un appel MCP direct prouvé par outil nommé ;
  compteur 9–11.
- **Conséquence** : garder les 23 (option écartée par les sources)
  sur-vend l'IA réelle : export, LUFS et normalisation ne sont pas
  branchés. A est le compromis honnête ; B est le plus strict.

### Décision 4 — P0-2 : fermer les portes d'exécution Craft ?

- **A (recommandé)** : CLI en helper privé hors PATH, MCP internes
  Craft retirés du produit livré (accès brut et opt-in supprimés),
  preuves par tests négatifs sur les binaires release, pas seulement
  sur `tools/list`.
- **B** : CLI typée publique + MCP Craft en profil restreint — alors
  l'approbation authentifiée (décision 5) doit être prouvée **avant**
  de fermer les mutants.
- **Conséquence** : sans décision, la garantie « toute écriture IA est
  approuvée » reste fausse pour le produit livré ; aucune annonce
  publique de cette garantie n'est possible.

### Décision 5 — P0-3 : approbation signée unique + mode hors-ligne ?

- **A (recommandé)** : une seule assertion signée par le serveur
  Quantum (liée au hash exact du plan, et au hash du résultat quand
  le geste l'exige), anti-rejeu durable ; hors-ligne = clé d'appareil
  étiquetée, local uniquement, publication directe, approbation
  renforcée et clonage voix fermés. Les bornes du mode hors-ligne
  sont écrites avant d'être promises.
- **B** : assertion unique + tout refusé hors-ligne. **B supprime le
  plan B** : sans serveur Quantum, le produit local est fermé.
- **Conséquence** : garder les 4 mécanismes actuels = identité
  falsifiable, chemin réel mort en `approval_unverified`, et
  possibilité d'approuver un plan puis d'en exécuter un autre.

## 3. Ordre d'exécution après tes décisions

Une étape ne « passe » pas avec des lots non fermés et non déclarés.
Chaque lot sort dans exactement un état : fermé avec preuve /
explicitement reporté / état disjonctif nommé / fermé par décision
(jamais compté comme preuve fonctionnelle).

1. **Gel.** Arrêt des écritures de vague ; tes 5 décisions ; gel du
   registre, des noms et de la formule du compteur ; manifeste
   régénéré sur l'arbre gelé. Aucun enregistrement d'outil nouveau
   avant la sortie de l'étape 0.
2. **Sauvegarde.** P0-1 exécuté selon ton choix ; second push
   explicite incluant registre, renommages P0-9 et copies de licences
   = sortie d'étape 0. C'est ce push vérifié qui ferme le risque de
   perte, rien d'autre.
3. **Clôture.** Statuts honnêtes appliqués (P0-9), index régénéré,
   supersessions portées dans les fichiers sources, journal d'écriture
   et relecteur distinct de l'auteur, compteurs recomptés sur
   `tools/list` réel à chaque atterrissage.
4. **Normalisation.** Renommage des noms fantômes vers les noms gelés
   (alias jamais exposés au MCP), anti-doublon vert sur la matrice,
   règle commune flottants/hash, ordre canonique couleur, migration
   des projets existants avec rollback ou refus typé.
5. **Sécurité.** P0-2 (portes fermées, tests négatifs sur binaires
   release), P0-3 (approbation signée + anti-rejeu, mode hors-ligne
   borné), puis les décisions P0 restantes demandées avant leur lot
   (connexion OAuth, consentement voix). Porte écrite : aucun lot ne
   code une surface supposant l'approbation authentifiée avant
   `test_agent_loop` vert.
6. **Branchement.** Vagues A–D et lot H, puis E/I/J/K : bout en bout
   MCP local réel par lot (plan → approbation du hash exact →
   apply/job → relecture → undo exact, refus typés un par un),
   `render_create` sorti de `_NOT_WIRED`, compteur recompté comparé à
   la ligne gelée. Publication = paquet préparé par défaut, envoi
   direct seulement sur décision écrite.
7. **Release.** Décisions export et licences demandées avant ce lot ;
   FFmpeg épinglé et notices dans chaque artefact, listing réel +
   hash de chaque artefact à chaque release, preuves sur appareils
   réels. Distribution fermée tant que le lot release n'est pas fermé.
8. **MCP.** `yourcut.*` dans le MCP Quantum unique, **toute dernière
   étape technique**, jamais un second MCP ; recompte final sur le
   `tools/list` du serveur réel.
9. **Short.** Short officiel seulement après le MCP fini et prouvé.

## 4. Ce qu'il ne faut plus lancer, et pourquoi

- **Nouveaux prototypes en logique pure.** 239 dossiers non branchés
  existent déjà ; chaque nouveau dossier augmente l'écart entre
  l'arbre et git (+37 en ~6 minutes mesurées) sans rapprocher le
  produit d'un branchement prouvé.
- **Boucles QA / synthèses sur documents non gelés.** La synthèse v3
  est un brouillon conditionnel : auditer un brouillon produit des
  divergences (trois définitions du « 72 », E = 19 ou 20, noms
  hérités 7 vs 15) qui ne se ferment que par tes décisions et le gel,
  pas par une v4.
- **Nouveaux noms d'outils.** ~1 157 noms proposés pour un cœur de 72 :
  sans registre gelé (P0-7), chaque nom ajouté est un doublon futur à
  renommer.
- **Comptages de tests comme preuve.** 3 073 `def test_` statiques ne
  prouvent ni des tests verts, ni un comportement sur ton appareil.
  La preuve qui compte est le bout en bout réel de l'étape 6.
- **Enregistrement d'outils, MCP, Short, distribution** avant leurs
  portes : enregistrement avant la sortie d'étape 0, MCP avant la
  fin, Short avant le MCP prouvé, distribution avant les notices de
  licences dans l'artefact réel. Chacun créerait une promesse que
  l'état actuel ne tient pas.

À la place, le seul travail utile avant tes décisions : lecture,
préparation du gel et de la sauvegarde — rien qui écrive de nouveaux
prototypes dans l'arbre.

## 5. Réponse attendue

Copie-colle en changeant les lettres voulues (ces 5 décisions
seulement ; les 15 autres viendront avant leur lot) :

```
P0-1 A, P0-7 A, P0-9 A, P0-2 A, P0-3 A
```

Ou réponds « oui aux A » pour ces 5. Aucune exécution ne démarre
avant ta réponse, et aucun commit/push ne partira sans ton ordre
explicite sur P0-1.

## Limites de ce brief

Lecture documentaire des 4 sources citées en tête, rien d'autre :
aucun code, test, binaire, serveur, média ou appareil exercé pour ce
brief ; aucun compteur re-mesuré (ceux du checkpoint datent du
2026-12-21 16:33 CET et l'arbre bougeait). Les recommandations A
reprennent celles des sources ; la sélection des 5 décisions suit
l'ordre des sources, elle ne tranche rien à ta place.

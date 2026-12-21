# Audit build_matrix — alignement glob/paddé, troncature, doublons (lecture seule)

- Date : 2026-12-21. Zone exclusive : ce fichier. **Aucun code modifié,
  aucune matrice régénérée, aucun renommage, aucun commit/push.**
  `build_matrix.py` n'a **pas été exécuté** (il écrit `MATRICE-1320.md`) :
  sa logique a été rejouée en mémoire, lecture seule, rendu comparé aux
  octets sur disque. Méthode : skill `root-cause-debugger` (reproduire,
  éliminer les hypothèses, cause racine, plan de non-régression).
- Sources : `docs/catalogue/build_matrix.py` (49 lignes, SHA-256
  `f73651e89b84cfcde676474d36ecbd296d89074099261d96d2984bda0df17e7d`),
  `plan-build-matrix.md`, `matrix-builder-v2.md`,
  `audit-queue-manager.md`, `cloture-managers-v2.md`,
  `yourcut/catalogue/matrix_builder_v2/` (tests relancés : 14 OK,
  1 réel ignoré sans opt-in).

## Verdict

Les données sont saines et la matrice sur disque est **exactement** le
rendu du script actuel (rejeu mémoire = octets disque, SHA-256
`822684af…e53521`, 475 250 octets) — mais ce rendu est **avec perte**
malgré le claim « sans perte » (l.2 et l.25), et le script ne prouve
rien : il tolère ce que les outils voisins refusent, écrase les
doublons en silence et écrit avant de rendre son verdict. Trois
définitions de « rapport présent » coexistent sur le même arbre :

| Outil | Règle de nom | Verdict sur l'arbre actuel |
|---|---|---|
| `build_matrix.py:15` | glob `agent-*.json`, tout nom accepté | 150 vus, 1 320 classées, exit 0 |
| `queue_manager.py:13` | `agent-{n:03d}.json` paddé, muet | 130 done / 20 « manquants » (faux) ; queue disque périmée 88/62/0 |
| builder v2 / validateur | canonique paddé, fail-closed nommé | refus : 20 erreurs `nom_non_padde`, `markdown=None` |

Cause racine commune avec `audit-queue-manager.md` : **convention de
nommage non appliquée à l'écriture des 20 rapports**, plus, côté
`build_matrix.py`, l'absence totale de garde : le glob absorbe
l'anomalie au lieu de la signaler, donc le désalignement reste
invisible depuis la matrice. Le correctif n'est pas de tolérer les
deux formes, ni de patcher le glob : c'est la clôture (renommage
canonique) puis le branchement du builder v2 déjà prouvé, en
enveloppe `--check` + écriture atomique (plan ci-dessous). **Ne rien
brancher ni régénérer avant la clôture** : le builder v2 refuse
l'arbre actuel par conception, et une matrice régénérée avant
casserait l'ancre `822684af…` des portes G1/G5/G6 de la clôture.

## Reproduction (mémoire, 2026-12-21)

```text
inventaire réel : glob agent-*.json = 150 fichiers, numéros 1–150 uniques
  130 paddés + 20 non paddés (18, 22, 43, 44, 45, 51, 55, 63, 86–93,
  95, 97, 98, 99) ; les 20 trient en DERNIER dans l'ordre lexical du
  glob (après agent-150.json) — vérifié sur l'ordre réel
logique queue_manager rejouée : done=130, missing=20 (les mêmes 20)
queue sur disque : 88/62/0, SHA-256 142778b5…dc1a7 (périmée)
ingestion build_matrix rejouée : 1 320 lignes, 1 320 ids uniques,
  0 doublon, 0 manquant, 0 hors plage, 0 invalide
statuts : codee_non_prouvee 850, a_creer 316, moteur_separe 79,
  materiel_cloud_licence 52, disponible_prouvee_ia 23
rendu rejoué en mémoire == MATRICE-1320.md disque, octet pour octet
  (475 250 octets, SHA-256 822684af…e53521) : matrice ni périmée ni
  divergente, mais tronquée (ci-dessous)
troncature [:160] sans marqueur : evidence 996/1 320 coupées (max 783),
  next_action 161/1 320 (max 295), ai_tool 0
pertes annexes : "|"→"/" sur 38 evidence + 1 ai_tool ;
  created_files absent (5 477 entrées, 2 listes vides)
builder v2 sur arbre réel : ok=False, markdown=None,
  20 erreurs toutes nom_non_padde
builder v2 renommage simulé en mémoire : ok=True, 1 320/1 320,
  854 899 octets, SHA-256 9aae9569…a5853 (= golden matrix-builder-v2.md)
hash build_matrix.py / matrice / queue inchangés après l'audit
```

Reproductions synthétiques (logique copiée, aucune écriture) :

```text
doublon agent-001 (id 1, a_creer) + agent-18 (id 1, disponible_prouvee_ia)
  → gagnant disponible_prouvee_ia, invalid=[] : le mal nommé gagne,
  car les non paddés trient après tous les paddés
doublon agent-018 + agent-18 (même agent, deux formes) → agent-18 gagne,
  silence total : le cas que la clôture doit rendre impossible
coercion int() : True→1, 1.9→1, "7"→7, " 7 "→7, aucun rejet
hors plage 0/-5/1321 : stockés, jamais lus (range(1,1321)), invisibles
ingestion partielle : id "abc" en 2e position → id 1 gardé, id 2 perdu
{"autre": []} → rows=[] sans erreur (fichier « valide » vide)
```

## Hypothèses éliminées

| Hypothèse | Verdict |
|---|---|
| Rapports absents ou ids incomplets | Non : 150 fichiers, 1 320 ids uniques 1–1320, concordance tranches (plan §1) |
| Matrice périmée / divergente des sources | Non : rejeu mémoire = disque à l'octet ; elle est fidèle au script, pas aux données complètes |
| Builder v2 incompatible avec le contenu | Non : renommage simulé → `ok=True`, golden `9aae9569…` reproduit ; seul le nom bloque |
| Troncature = simple affichage, perte négligeable | Non : 996 evidence coupées sans marqueur, `created_files` (5 477) absent ; le claim « sans perte » l.2/l.25 est faux |
| Divergence = bug d'un seul outil | Non : trois règles de nom (glob tolérant, paddé muet, paddé fail-closed) ; corriger un seul côté laisse les deux autres diverger |
| Relancer le vieux script est sans risque aujourd'hui | À moitié : il réécrirait les mêmes octets (prouvé par rejeu), mais non atomiquement, et dès qu'un rapport change il peut écraser une bonne matrice par une dégradée (défaut 3) |

## Défauts de build_matrix.py (lecture, par gravité)

1. **Divergence glob vs paddé** (l.15) : aucun contrôle d'inventaire —
   ni nombre (150), ni forme du nom, ni affectation tranche. Un
   `agent-151.json`, un `agent-x.json`, un doublon de formes sont
   absorbés. C'est ce qui rend le désalignement invisible : la
   matrice affiche 1 320/1 320 pendant que la queue compte 20 faux
   manquants et que le builder v2 refuse.
2. **Doublons écrasés, provenance perdue** (l.20, et l.12 côté
   slices) : `entries[int(r["id"])] = r` sans trace ; le gagnant est
   le dernier dans le tri lexical, donc précisément un fichier non
   paddé (les 20 ferment le tri réel). Clés JSON dupliquées idem
   (l.8/17, `json.loads` garde la dernière).
3. **Écriture avant verdict, fail-open** (l.46-49) : la matrice est
   toujours réécrite, même avec manquants/invalides ; l'exit 2 vient
   après. Une régénération sur sources incomplètes écrase une bonne
   matrice par une dégradée. Écriture non atomique (`write_text`
   direct, pas de temporaire + `os.replace`, pas de fsync) : crash =
   matrice tronquée. Aucun `--check` : intestable sans écrire — de
   fait **aucun test du dépôt n'exécute ni n'importe
   `build_matrix.py`** (grep `test_*.py` : 0 occurrence).
4. **« Sans perte » faux** (l.2, l.25 vs l.36/38/41) : troncature
   `[:160]` sans marqueur (996 evidence, 161 next_action), `|`→`/`
   destructeur (39 champs), `created_files` ignoré, échappement
   incomplet (`status`, `\n` dans `ai_tool`/`name`/domaine non
   neutralisés — 0 cas actuel, tableau intact).
5. **Ids et schéma non validés** (l.18-20, l.33-38) : coercition
   `int()` (vol de ligne possible), hors plage invisibles, trois
   formes de fichier acceptées dont le dict vide silencieux,
   ingestion partielle par fichier, statuts sans vocabulaire
   (`inconnu` inventé, non-`str` → crash `sorted` l.42), champs
   absents → `""`, `name`/`domain` jamais confrontés aux slices.
   Détail et reproductions : `plan-build-matrix.md` §2.3-2.5.
6. **Provenance et robustesse** : seul le SHA du catalogue source est
   émis (l.25), pas ceux des slices ni des rapports — instantané
   mixte indétectable ; `read_text`/`write_text` sans `encoding=`
   (locale, risque cp1252) ; 1 320 codé en dur (l.28/47) jamais
   confronté aux slices ; crashs en traceback (`KeyError` l.29,
   domaine sans préfixe l.43) sans rapport structuré.

Ce qui est correct et à préserver : une ligne par fonctionnalité,
regroupement par domaine ordonné numériquement, totaux par statut,
résumé JSON stdout (`total`/`classified`/`missing`/`invalid_files`/
`statuses`), exit non nul si manquants/invalides (mais après
écriture — à inverser). Le builder v2 reprend ces propriétés, en
fail-closed et sans perte ; son rendu diffère en revanche de format
(8 cellules, `created_files`, échappement réversible, provenance en
en-tête, 854 899 octets) : le branchement est un **changement de
format assumé avec nouveau golden**, pas un refactor à sortie
identique. Ne pas le mélanger avec le lot correction des statuts
(23 → 16, non appliqué) : un geste à la fois, sinon le diff de
matrice devient inexplicable.

## Impacts tests

Aucun test ne couvre `build_matrix.py` ; les tests réels voisins sont
opt-in (`YOURCUT_CATALOGUE_REEL=1`, ignorés en CI par défaut), donc un
branchement sans mise à jour passerait au vert en CI. À mettre à jour
**dans le même geste coordonné que le branchement/régénération** :

| Test réel | Avant clôture | Après branchement si non mis à jour | Mise à jour requise |
|---|---|---|---|
| `matrix_builder_v2` test réel | 20 `nom_non_padde`, `markdown=None`, hash matrice vérifié inchangé | **rouge** après clôture (produit la matrice) ; golden `9aae9569…` devient la matrice disque après régénération | attendre `ok=True` direct, 150/1 320 ; égalité markdown == `MATRICE-1320.md` disque ; statuts inchangés tant que le lot 23→16 n'est pas appliqué |
| `cloture_managers_v2` mesure réelle | ancre matrice `822684af…`, G1–G6 simulées | **rouge par conception** si la matrice est régénérée avant clôture (état différent) ; après clôture + régénération, ancres historiques | ne régénérer qu'après clôture prouvée ; archiver/re-ancrer ensuite |
| `validateur_matrice` `test_catalogue_reel` | tolère ≤20 `nom_non_padde` | vert mais aveugle | resserrer : 0 erreur (déjà noté `audit-queue-manager.md`) |
| Tests synthétiques builder v2 (14) | fixtures mémoire, verts ce jour | inchangés | aucune ; ajouter les tests d'enveloppe ci-dessous |

## Plan branchement builder v2 — `--check` + atomique, après clôture

Préalables non négociables, dans cet ordre : (1) clôture réelle
exécutée et vérifiée (20 renommages canoniques, queue 150/0/0 au SHA
`0185699b…`, archive de la queue périmée, tests réels mis à jour) ;
(2) seulement ensuite, branchement. **Ne pas brancher avant** : le
builder v2 refuserait toute régénération (fail-closed sur les 20
noms), et régénérer la matrice avant la clôture casserait son ancre
G1/G5/G6. Option écartée : faire tolérer les deux formes de noms au
glob ou au builder — elle perpétue la non-convention, crée
l'ambiguïté doublon `agent-18` + `agent-018` (gagnant lexical
silencieux, reproduit ci-dessus) et diverge du validateur et de la
queue alignée.

Patch recommandé — `build_matrix.py` devient une enveloppe d'E/S
mince autour de `construire_matrice`, même point d'entrée :

1. **Inventaire total** de `agents/` via `iterdir()` (pas de glob) :
   fichiers réguliers non-symlinks uniquement, tout parasite transmis
   au builder qui le nomme en erreur ; lecture `slices-150.json` et
   rapports en `encoding="utf-8"` strict ; SHA du catalogue source
   passé en `source_sha256`. Ajout de la racine du dépôt à
   `sys.path` (déjà calculée l.5). Options `--root`/`--output` pour
   tester sur fixture temporaire, jamais sur le vrai dépôt.
2. **Refus = rien d'écrit, exit 2**, erreurs nommées sur stderr
   (code, fichier, id, provenance des doublons) ; `markdown=None`
   n'est jamais écrit. Pas de `--allow-partial` : le builder n'en a
   pas, dégradé = refus (écart assumé avec plan §2.13, à consigner).
   Exit 1 réservé usage/E/S, plus aucun traceback sur entrée fautive.
3. **`--check`** : régénère en mémoire, compare aux octets sur
   disque, n'écrit rien (ni temporaire) ; exit 0 si identique, ≠ 0
   si écart ou matrice absente, avec le SHA attendu/reçu. Séquence
   attendue au branchement : `--check` d'abord **en échec** contre
   l'ancienne matrice `822684af…` (format tronqué, 7 cellules) —
   c'est la preuve du changement de format, pas un bug — puis
   régénération explicite, puis `--check` vert sur `9aae9569…`.
4. **Écriture atomique** : temporaire dans `docs/catalogue/` même
   répertoire (`.MATRICE-1320.md.tmp.<pid>`), écriture UTF-8
   `newline="\n"`, flush + fsync, mode préservé (celui de l'existante,
   sinon 0644), `os.replace`, fsync du répertoire si disponible,
   nettoyage du temporaire en cas d'échec. Si les octets sont déjà
   identiques, ne pas réécrire (idempotence, mtime stable). Résumé
   JSON stdout conservé (`total`/`classified`/`missing`/
   `invalid_files`/`statuses`) + `markdown_sha256`, affiché après
   écriture réussie seulement.
5. **Régénération coordonnée, un seul geste** : branchement +
   régénération + mise à jour du test réel builder v2 (égalité
   disque) + `INDEX.md` (ligne `MATRICE-1320.md` : 1 481 lignes
   annoncées → 1 484, description « sans perte » enfin vraie) +
   nouveau SHA de `build_matrix.py` consigné au journal (l'ancre
   `f73651e8…` devient historique). Le lot correction des statuts
   reste un geste séparé, avec sa propre mise à jour de golden.
6. **Tests de l'enveloppe** (nouveau fichier, zone à réserver,
   fixtures temporaires via `--root`) : fixture 150 rapports →
   octets == golden ; un nom non paddé → refus, matrice inchangée au
   hash, exit ≠ 0 ; doublon inter-fichiers → erreur avec les deux
   provenances, aucune écriture ; `--check` sur ancienne matrice →
   ≠ 0 sans écriture, après régénération → 0 ; échec simulé pendant
   l'écriture → ancienne matrice intacte, pas de temporaire orphelin ;
   idempotence (deux lancers, même SHA, second sans réécriture).
   Non-régression : suites builder v2, validateur, queue alignement,
   clôture (synthétiques + réels mis à jour), toutes vertes.
7. **Verrouillage** : `build_matrix.py --check` en CI/pre-commit
   local pour tout commit touchant `docs/catalogue/`, seulement
   après la régénération (avant, il échouerait sur l'ancien format
   ou les 20 noms) ; régénération de la matrice dans le même commit
   que les JSON sources. Même verdict `--check` / `queue_manager`
   aligné sur le même arbre = critère d'acceptation (plan §5.4).

Hors branchement (décisions séparées) : lot correction des statuts,
déplacement du script dans `yourcut/catalogue/`, commit/push,
déploiement MCP.

## Non vérifié

- Exécution réelle de `build_matrix.py` : volontairement non faite
  (elle écrit) ; le rejeu mémoire reproduit logique et rendu à
  l'octet, mais pas ses effets de bord (mode du fichier écrit,
  comportement sous locale non UTF-8, crash en cours d'écriture).
- Provenance des 20 noms non paddés (quel producteur les a écrits) :
  non cherchée ici ; sans garde à l'écriture, la récidive reste
  possible — le refus nommé du builder la rendra au moins visible
  des deux côtés (matrice et queue).
- État git : `build_matrix.py`, `agents/`, `MATRICE-1320.md`,
  `managers/` et `yourcut/catalogue/matrix_builder_v2/` sont non
  suivis (`??`) au moment de l'audit ; l'alignement disque ne dit
  rien de l'alignement du dépôt commité.
- Le golden `9aae9569…` suppose statuts actuels (23 prouvées) et
  contenu inchangé depuis la mesure ; tout rapport modifié d'ici la
  régénération impose de re-mesurer, pas d'ajuster en silence.

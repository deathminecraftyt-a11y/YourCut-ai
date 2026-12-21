# Prototype — Manifeste des prototypes catalogue simulé

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/manifeste_prototypes_sim/` (`manifeste.py`,
`fixtures.py`, `demo.py`, `__init__.py`,
`tests/test_manifeste_prototypes.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push,
aucun scan réel du dépôt, aucun MCP** : grep vérifié, 0 référence à
`manifeste_prototypes_sim` hors de sa zone. Le MCP reste la dernière
étape ; rien ici ne le touche.

## Objet

Modéliser et valider le manifeste déclaratif proposé par
`plan-archivage-prototypes.md` (§2 les quatre statuts, §5 le schéma
d'enregistrement) **avant** qu'un script d'inventaire réel ne le
génère. Le prototype ne lit ni le disque, ni git, ni le réseau, et ne
calcule aucun hash de fichier réel : l'inventaire attendu et les
`sha256_arbre` sont des **déclarations fournies en entrée**. Il
contrôle la cohérence interne de ces déclarations, rien de plus —
un manifeste « passed » ici ne prouve ni que les chemins existent,
ni que les hash correspondent à l'arbre réel.

## Règles contrôlées

1. **Statuts** — exactement quatre : `canonique` (retenu pour
   intégration, seul à recevoir du travail), `gele` (conservé en
   place, ne pas étendre), `archive` (gelé et déplacé sous
   `archive/<famille>/<nom>`), `reservoir` (matière première, gelé en
   bloc). Formes accentuées (`gelé`, `archivé`, `réservoir`)
   normalisées ; tout autre statut (y compris `supprime` et
   `canonique-candidat`) refusé. Raisons admises par statut en liste
   fermée (fail-closed), ex. `doublon-version`, `absorbe-module-reel`,
   `reservoir-agent`, `meta-revue`.
2. **Couverture** — confrontation à un inventaire déclaré : chaque
   chemin attendu classé (`NON_CLASSE` sinon), aucun fantôme
   (`FANTOME`), couverture en % rapportée ; inventaire vide refusé
   (`INVENTAIRE_VIDE`, couverture 0 % — jamais « 100 % » par défaut).
3. **Refus des doublons** — même chemin deux fois (`DOUBLON_CHEMIN`),
   collision de casse seule (`DOUBLON_CHEMIN_CASSE`, piège
   Windows/macOS), doublon dans l'inventaire (`DOUBLON_INVENTAIRE`),
   même `sha256_arbre` déclaré pour deux chemins (`DOUBLON_HASH`,
   copie de contenu), deux canoniques pour une même `fonction`
   (`DOUBLON_CANONIQUE`), clés JSON dupliquées refusées à l'analyse
   (un `json.loads` ordinaire les écraserait en silence).
4. **Hash déclarés** — format SHA-256 hexadécimal minuscule strict,
   placeholder tout-zéro refusé. `verifier_hash_declares` compare aux
   hash « observés » fournis en entrée (simulation de ce qu'un futur
   script mesurerait) : figé modifié = `HASH_MODIFIE_ALERTE`
   (violation), canonique évolué = avertissement, observation
   manquante pour un figé = `HASH_NON_VERIFIE` (fail-closed),
   observation fantôme ou illisible signalée ; couverture = part des
   entrées au hash observé présent et conforme.
5. **Cohérence des renvois** — `remplace_par` doit exister, ne pas
   être soi-même, ne pas cycler (détection linéaire), pointer un
   canonique ; `doublon-version` exige `remplace_par` ;
   `diff_requis_avant_gel=true` interdit tout statut figé
   (`GEL_AVANT_DIFF` : les deux v1 conditionnelles du plan §5 restent
   non gelées tant que le diff n'est pas consigné) ; archivé exige
   `chemin_origine` ; figé exige `date_gel` ISO réelle et `rollback`
   non vide ; canonique exige `cible_integration`, sans `date_gel`
   ni `remplace_par`.
6. **Transitions** (`valider_transition`) — `canonique→gele`,
   `gele→canonique` (dégel), `gele→archive`, `archive→gele`
   (rollback), `reservoir→gele` admis ; archivage direct depuis
   canonique, réveil direct d'un archivé/réservoir en canonique et
   `canonique→reservoir` refusés.
7. **Sérialisation** — `vers_json` déterministe (tri par chemin et
   clés, aucune date d'émission injectée : régénérable à l'identique,
   pas de bruit de diff) ; `charger_json` strict (champs inconnus ou
   requis manquants refusés).

Frontière erreurs/violations : enregistrement structurellement
invalide (types, booléen comme compteur, chemin absolu/`..`/`//`,
forme de chemin incompatible avec le type, statut/raison inconnus,
hash illisible, date non ISO ou irréelle, > 20 000 entrées) →
`ValueError`/`TypeError` à la construction. Manifeste valide mais
incohérent → `ManifesteReport(passed=False, violations, warnings,
couverture_pct, par_statut, par_famille, non_classes, fantomes)`,
findings dédupliqués et triés de façon déterministe.

## Fixtures et démo (`fixtures.py`, `demo.py`)

Données **fictives** (hash dérivés d'étiquettes, aucun fichier réel) :
`manifeste_valide()` couvre les 4 statuts et passe à 100 % ;
`manifeste_casse()` porte une violation par famille (12 codes).
Démo : `python3 -m yourcut.catalogue.manifeste_prototypes_sim.demo`
(valide, cassé, dérive de hash d'un gelé, transitions).

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.manifeste_prototypes_sim.tests.test_manifeste_prototypes
Ran 38 tests in 0.070s
OK

$ python3 -m yourcut.catalogue.manifeste_prototypes_sim.demo
== Manifeste valide (fictif) ==
passed=True entrees=5 inventaire=5 couverture=100.0%
par_statut: {'canonique': 2, 'gele': 1, 'archive': 1, 'reservoir': 1}
== Manifeste cassé (fictif) ==
passed=False entrees=6 inventaire=5 couverture=80.0%
  … 12 violations (ARCHIVE_SANS_ORIGINE … REMPLACANT_ABSENT)
== Hash déclarés vs observés simulés (gelé modifié) ==
passed=False … VIOLATION HASH_MODIFIE_ALERTE
  yourcut/catalogue/exemple_verificateur
```

Passe critique (critic-loop) effectuée et corrigée avec tests de
non-régression : rollback en espaces qui contournait
`FIGE_SANS_ROLLBACK` (reproduit avant correction), collision de casse
non détectée, doublon de chemin invisible dans
`verifier_hash_declares`, couverture hash binaire trompeuse (remplacée
par la part conforme), détection de cycles en O(n²) (remplacée par
une coloration linéaire, chaîne de 2 000 renvois testée), findings
dupliqués par les lignes en double.

## Limites (non vérifié / hors périmètre)

- **Aucun scan réel** : ni inventaire du dépôt, ni calcul de
  `sha256_arbre` sur de vrais fichiers, ni classement des ~368
  dossiers réels. Le script d'inventaire du plan §5, la validation du
  manifeste réel par le coordinateur/Nlox et tout gel effectif
  restent à faire, sur validation explicite.
- Les hash déclarés sont crus sur parole (format seulement) : un hash
  bien formé mais faux passe `evaluer` ; seul
  `verifier_hash_declares` le détecte, et encore faut-il lui fournir
  des observations honnêtes.
- `date_gel` n'est pas confrontée à la date du jour (logique pure
  sans horloge) : une date future passe.
- Formes de chemin strictes (prototype = dossier de premier niveau
  `yourcut/catalogue/<nom>`, document = `docs/catalogue/.../*.md`,
  archivé sous `archive/`) : un futur emplacement différent exigera
  d'étendre `_check_forme_chemin`, pas de contourner.
- `fonction` optionnelle : sans elle, l'unicité du canonique par
  fonction n'est pas contrôlable (avertissement seulement).
- Aucune persistance, aucun verrou, aucune concurrence : deux
  émissions simultanées du manifeste réel ne sont pas arbitrées ici.
- Non intégré : 0 import hors zone ; le branchement (génération,
  CI, MCP en dernière étape) reste à prouver séparément.

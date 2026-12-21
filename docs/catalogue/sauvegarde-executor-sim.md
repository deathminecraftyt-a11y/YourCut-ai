# Exécuteur sauvegarde tmp — prototype pur (simulateur)

Zone exclusive : `yourcut/catalogue/sauvegarde_executor_sim/`
(`__init__.py`, `executor.py`, `test_executor.py`) + ce document.
Aucun commit, aucun push, aucun upload. Prototype **non branché** au
produit, au MCP ni à git.

Contexte lu en lecture seule :
`docs/catalogue/checkpoint-consolidation-2026-12-21.md` (mesure
2026-12-21 16:33 CET : 239 dossiers catalogue, 194 docs, rapports
150/150, matrice SHA `822684af…`, HEAD `1709a719…`, arbre en mouvement,
risque de perte locale élevé, décision sauvegarde **P0-1 en attente de
Nlox**). Ce prototype ne prend ni n'exécute cette décision : il modélise
en tmp les portes « instantané figé scanné, restauration prouvée en
projection » de la recommandation P0-1 = A, pour qu'elles soient
testables avant toute sauvegarde réelle.

## API

| Fonction | Rôle |
|---|---|
| `geler_manifeste(source, tmp_root=None)` | Gel : entrées triées (chemin relatif POSIX, taille, SHA-256, bit exécutable) + `manifest_sha256` canonique (JSON compact des entrées). Scan secrets inclus. |
| `creer_archive(source, manifeste, archive, tmp_root=None)` | Tar PAX déterministe (mtime/uid/gid = 0, uname/gname vides, mode 0644/0755, membres triés, fichiers réguliers uniquement). Rend `ArchiveResult` (chemin, SHA-256, taille, hash manifeste, nombre d'entrées). |
| `verifier_archive(archive, manifeste, tmp_root=None)` | Vérification complète contre le manifeste ; rend le SHA-256 de l'archive. |
| `restaurer_projection(archive, manifeste, destination, tmp_root=None, expected_archive_sha256=None)` | Vérifie, extrait manuellement membre par membre dans tmp, revérifie le hash d'archive, compare la projection. |
| `comparer_projection(destination, manifeste, tmp_root=None)` | Divergences `manquant:` / `surnuméraire:` / `modifié:` ; tuple vide = projection exacte. |

Erreurs typées, toutes sous `SauvegardeRefusee(ValueError)` :
`HorsPerimetre`, `ArbreChange`, `SecretDetecte`, `ArchiveInvalide`,
`RestaurationDivergente`.

## Portes fail-closed

- **Périmètre tmp strict** : source, archive, destination et `tmp_root`
  fourni doivent résoudre sous le répertoire temporaire système
  (`tempfile.gettempdir()`) ; source/destination = racine tmp elle-même
  refusées ; lien symbolique sur le chemin ou un composant existant
  refusé ; archive dans la source (ou inverse), destination chevauchant
  l'archive, écrasement d'archive existante et destination non vide
  refusés.
- **Arbre changé** : re-scan complet comparé au manifeste avant
  l'écriture, hash recalculé pendant l'écriture de chaque membre, et
  re-scan après écriture ; tout écart (ajout/suppression/modification/
  bit exécutable) lève `ArbreChange` et supprime l'archive partielle.
- **Secrets (motifs)** : noms `.env*`, `id_rsa*`/`id_dsa*`/`id_ecdsa*`/
  `id_ed25519*`, `credentials*`, `*.pem|key|p12|pfx` (tout composant du
  chemin) ; contenus : en-tête de clé privée, `AKIA…`, `ghp_…` et
  variantes `gh[pousr]_`, `github_pat_…`, `sk-…`, `xox[baprs]-…`,
  `Bearer …` long, affectation quotée `api_key/password/secret/token = "…"`.
  Scan au gel, pendant l'archivage et à la vérification/restauration
  (fenêtre de recouvrement 8 Kio entre chunks). C'est un scan de motifs,
  pas une garantie : secret encodé/obfusqué ou format inconnu non détecté ;
  faux positifs possibles sur de la documentation citant ces motifs
  (fail-closed assumé).
- **Tar sûr** : membres réguliers uniquement (lien symbolique, lien dur,
  dossier, périphérique refusés — donc une archive externe contenant des
  entrées dossier est refusée, fail-closed), chemin absolu/`..`/antislash/
  dupliqué/surnuméraire/manquant refusés, taille/hash/bit exécutable
  comparés au manifeste, manifeste altéré (hash canonique incohérent,
  chemin non sûr, non trié, doublon) refusé avant toute écriture.
- **Restauration** : vérification complète avant la première écriture,
  hash d'archive attendu optionnel, extraction manuelle (jamais
  l'extraction globale de tarfile), contrôle de confinement sous la
  destination, hash d'archive revérifié après extraction, comparaison de
  projection finale obligatoire.
- **Aucun upload** : aucun import réseau (`socket`, `urllib`, `requests`,
  `http`) dans `executor.py` — vérifié par test sur le code source.

## Preuves (exécutées le 2026-12-21, ~16:36 CET)

```text
$ python3 -m unittest yourcut.catalogue.sauvegarde_executor_sim.test_executor
.....................................
----------------------------------------------------------------------
Ran 37 tests in 0.593s
OK
$ python3 -m py_compile …/executor.py …/test_executor.py …/__init__.py
PY_COMPILE_OK
```

37 tests : 4 positifs (gel→archive→restauration projection exacte avec
unicode et bit exécutable, déterminisme de l'archive à hash identique,
arbre vide, manifeste trié/stable) et 33 négatifs (arbre
modifié/ajouté/supprimé/bit exécutable après gel ; secrets contenu ×
6 familles et noms × 5 ; hors tmp source/racine/archive/destination,
archive dans source, écrasement, destination non vide, liens
symboliques fichier/dossier/source, source = racine tmp ; membres tar
traversal/absolu/lien symbolique/lien dur/dossier/surnuméraire/
dupliqué/manquant/contenu altéré à taille égale, secret dans archive à
manifeste cohérent, hash d'archive attendu différent, manifeste altéré/
traversal/composant secret ; projection surnuméraire+manquant+modifié ;
absence de code réseau).

Démonstration tmp (2 fichiers) :

```text
entries 2 manifest_sha256 23c19d110f5346afcdb58f6d10c740d3fbb00cefbed0d225bbce876dc0a76999
archive_sha256 2e4822b6cfb0f9a25f70608c3062eae9fb4e1209a0c76c696b0f76e940944d51 size 10240
restored 2 divergences ()
```

Empreintes des fichiers livrés (avant ce document) :
`__init__.py` sha256 `cd3e224b…`, `executor.py` `c6748a16…`,
`test_executor.py` `0a57b980…` ; 37 + 610 + 439 lignes.

Passe critique (critic-loop) appliquée après la première version verte
(33 tests) : durcissements ajoutés et re-prouvés (37 tests) — source/
destination = racine tmp refusées, composant de chemin secret
(`.env/x.txt`) refusé dans un manifeste artisanal, vérification
d'archive sans retenir les octets en mémoire, tests lien dur/dossier et
secret-dans-archive.

## Limites et non-vérifiés explicites

- **Simulation tmp uniquement** : rien n'est sauvegardé hors de la VM,
  aucun remote, aucun commit/push ; la décision P0-1 de Nlox reste
  entièrement en attente et le risque de perte locale du checkpoint
  n'est **pas** fermé par ce prototype.
- Projection = fichiers réguliers : dossiers vides, horodatages,
  propriétaire, xattrs/ACL et liens durs (restaurés en copies) non
  préservés ; déterminisme prouvé sur cette machine/Python 3.12.3
  uniquement, pas inter-versions.
- Pas de protection TOCTOU par descripteurs (`openat`/`O_NOFOLLOW`) :
  les re-scans avant/pendant/après détectent un changement d'arbre ou
  d'archive, mais un attaquant local actif pendant l'opération n'est
  pas le modèle de menace prouvé.
- Restauration : un membre entier est tenu en mémoire avant écriture
  (vérification avant écriture) — inadapté tel quel à de très gros
  fichiers ; la vérification seule, elle, est en flux.
- Scan secrets par motifs seulement (voir ci-dessus) ; aucun scan de
  l'arbre réel du dépôt n'a été fait par cette tâche.
- Non exercés : sauvegarde/restauration réelles du dépôt, git, remote,
  chiffrement, signature du manifeste, reprise après interruption,
  gros volumes, Windows/macOS, appareil réel.

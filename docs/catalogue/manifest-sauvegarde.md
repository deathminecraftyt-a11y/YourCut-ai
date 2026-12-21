# Manifeste de sauvegarde vérifiable — catalogue YourCut

Instantané mesuré le **2026-12-21 à 15:54:34 CET (14:54:34 UTC)** dans
`~/workspace/YourCut-ai`, en lecture seule, hors l'écriture de ce seul fichier.
Aucun fichier copié, aucun code modifié, aucun commit, aucun push, aucun upload.

> **Ce manifeste n'est pas une sauvegarde.** Il contient des empreintes SHA-256
> qui permettent de *vérifier* une copie, pas de la reconstruire. Tant qu'aucune
> copie (archive hors VM ou commit poussé) n'existe, le risque de perte décrit
> dans `checkpoint-git.md` reste entier. La procédure de copie à exécuter est
> donnée plus bas ; elle n'a **pas** été exécutée ici (tâche limitée au manifeste).

## Contexte git à l'instantané

- Branche : `main` ; HEAD : `1709a719e73be2a49dd67ceb7f538b074afbe290`
  (2026-12-21 13:18:06 UTC).
- Fichiers modifiés non stagés : **211** ; stagés : **0**.
- Fichiers non suivis (réels, `--untracked-files=all`) : **904** avant l'écriture
  de ce manifeste (+1 pour ce fichier lui-même, hors écritures concurrentes).
- `checkpoint-git.md` annonçait 899 non suivis / 183 dans `docs/catalogue/`
  avant sa propre écriture ; l'écart à l'instantané (904 / 188) vient
  d'écritures concurrentes d'autres agents pendant l'audit (ex.
  `synthese-p0-p1.md`, `integration-g-securite.md` apparus à 15:54 CET).
  Les chiffres ci-dessous sont donc un instantané, pas un état figé du dépôt.

## Fichiers clés (SHA-256 individuel)

| Fichier | Octets | SHA-256 |
|---|---:|---|
| `docs/catalogue/MATRICE-1320.md` | 475 250 | `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521` |
| `docs/catalogue/catalogue-fonctionnalites-1320.md` (source) | 43 914 | `da0e6fcd74b61e15e3f5b56ee5b54aa3dbf5c39390b45a99ad9ab8a7ce6f0ebc` |
| `docs/catalogue/slices-150.json` | 179 498 | `c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4` |
| `docs/catalogue/synthese-50agents.md` | 9 926 | `e5017d9563d8afc024a1a429dff58841183795fbcede276a8b48510c7248b589` |
| `docs/catalogue/synthese-p0-p1.md` | 20 116 | `e807a28d6515074bfa6d35645211c2fad9a62b50037479fc4b6b293ac4f7e67a` |
| `docs/catalogue/checkpoint-50agents.md` | 3 315 | `f35b1b714d1e1fe7c657a0f35e52d5c3cd091f68fd7ad297082886e5a78dbf6f` |
| `docs/catalogue/checkpoint-git.md` | 8 400 | `91a96834a6a4a6919a7dd6f0321dd0c6670e1f4fd6e3816176eaca38d2b18c54` |
| `docs/catalogue/build_matrix.py` | 2 439 | `f73651e89b84cfcde676474d36ecbd296d89074099261d96d2984bda0df17e7d` |
| `docs/catalogue/queue_manager.py` | 1 812 | `4418bcd62e6838e47ddf0468cafea5bae485df54e46cd8dcdfab1c7add96eeff` |
| `docs/catalogue/managers/queue.json` | 3 317 | `142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7` |

## Ensembles (compte + hash agrégé)

Hash agrégé = SHA-256 du texte formé des lignes `<sha256>  <chemin>\n`
(deux espaces, format `sha256sum`), chemins relatifs à la racine du dépôt,
triés en ordre d'octets (`LC_ALL=C sort`). Ce fichier manifeste est **exclu**
de tous les agrégats (auto-référence impossible) ; l'agrégat
`docs/catalogue/` ci-dessous est donc celui d'avant son écriture.

| Ensemble | Fichiers | Octets | SHA-256 agrégé |
|---|---:|---:|---|
| Rapports agents `docs/catalogue/agents/` (150 `.json`) | 150 | 1 097 557 | `49e842e78e6ceb699f03d6573e424577594bc292367f54d001be3bc1110a51ca` |
| `docs/catalogue/` entier, non suivi, avant ce manifeste (152 `.json`, 34 `.md`, 2 `.py` ; 37 à la racine, 150 `agents/`, 1 `managers/`) | 188 | 2 172 676 | `c2c431c445e21f450a4c5e6d9c6661d2b83e2136ce7a07cdcccae4eff9574e08` |
| Modules `yourcut/catalogue/`, non suivis (437 `.py`, 150 `.json`, 9 `.md`) | 596 | 2 927 672 | `91511462ca3c826312aa409db9d6ff74ef14f9e9bc97747fa003a19e7f4ac328` |
| — dont `agent_*` (150 dossiers ; 380 `.py`, 149 `.json`, 8 `.md`) | 537 | 2 151 397 | `6baf8e1ee2cf81fe6ac3d071fdac55300ae7efde6d5594f7f260697b0137411b` |
| — dont `p0_*` (8 dossiers ; 26 `.py`) | 26 | 271 546 | `ed07bb648094675217c70119b6a129d39e91b58e4d853a0ee7fea0cade1a220d` |
| — dont `p1_*` (6 dossiers ; 31 `.py`, 1 `.json`, 1 `.md`) | 33 | 504 729 | `71fd20367d22e8476264214919904853ce87e5b07419d32f4ae6d880d26a83cf` |

Précision modules : sur disque, `yourcut/catalogue/` contient **942 fichiers**
(5 444 838 octets, agrégé incluant les `.pyc` :
`ec6fdb0eafc697d29550daea275cb670b80a04a140b04c3c01f8cceee227553b`).
La différence avec 596 est exactement **346 fichiers `.pyc`** ignorés par
`.gitignore` (`__pycache__/`), régénérables et sans valeur de sauvegarde.
L'agrégé de référence à vérifier est celui des 596.

## Procédure de sauvegarde (à exécuter, non exécutée ici)

Depuis la racine du dépôt, une fois les écritures concurrentes terminées
(sinon refaire l'instantané : les comptes bougent en direct) :

```bash
cd ~/workspace/YourCut-ai
tar --exclude='__pycache__' -czf /tmp/yourcut-catalogue-2026-12-21.tar.gz \
  docs/catalogue yourcut/catalogue
sha256sum /tmp/yourcut-catalogue-2026-12-21.tar.gz   # noter l'empreinte
tar -tzf /tmp/yourcut-catalogue-2026-12-21.tar.gz | grep -v '/$' | wc -l
```

Puis déposer l'archive **hors de cette VM** (ou committer/pousser selon le
découpage proposé dans `checkpoint-git.md`, points 8 et 9). Attendu à
l'instantané : 188 + 1 (ce manifeste) + 596 = **785 fichiers** dans l'archive.
Toute archive faite plus tard doit être re-vérifiée contre un manifeste régénéré.

## Procédure de restauration et vérification

1. Partir d'un clone propre au HEAD ci-dessus
   (`git checkout 1709a719e73be2a49dd67ceb7f538b074afbe290`).
2. Restaurer en préservant les chemins :
   `tar -xzf yourcut-catalogue-2026-12-21.tar.gz -C <racine-du-clone>`
   (ou copie `rsync -a` équivalente des deux dossiers).
3. Vérifier les fichiers clés un par un, depuis la racine du clone :

   ```bash
   sha256sum docs/catalogue/MATRICE-1320.md \
     docs/catalogue/catalogue-fonctionnalites-1320.md \
     docs/catalogue/slices-150.json \
     docs/catalogue/synthese-50agents.md \
     docs/catalogue/checkpoint-50agents.md \
     docs/catalogue/checkpoint-git.md
   ```

   Chaque empreinte doit égaler celle du tableau ci-dessus.
4. Vérifier les ensembles (commandes valables que les fichiers soient suivis
   ou non, car basées sur `find`, pas sur `git ls-files --others`) :

   ```bash
   # Rapports agents : attendu 150 fichiers, agrégé 49e842e7…
   find docs/catalogue/agents -type f | LC_ALL=C sort | xargs sha256sum | sha256sum
   # Modules (hors .pyc régénérables) : attendu 596 fichiers, agrégé 91511462…
   find yourcut/catalogue -type f ! -name '*.pyc' | LC_ALL=C sort | xargs sha256sum | sha256sum
   # Comptes
   find docs/catalogue/agents -type f | wc -l
   find yourcut/catalogue -type f ! -name '*.pyc' | wc -l
   ```

   Un agrégé différent signifie : fichier manquant, en trop, ou contenu
   différent — comparer alors ligne à ligne avec
   `find <dossier> -type f | LC_ALL=C sort | xargs sha256sum` sur la source.
5. Contrôle git de cohérence après restauration sur clone propre :
   `git status --porcelain=v1 --untracked-files=all | wc -l` doit donner
   785 (188 + ce manifeste + 596), tous en `??`, aucun modifié — les 211
   fichiers modifiés et les autres zones non suivies ne font **pas** partie
   de ce manifeste et doivent être sauvegardés séparément.

## Portée et non vérifié

- Couvert : fichiers clés du catalogue, 150 rapports agents, 596 modules
  `yourcut/catalogue/`, ensemble `docs/catalogue/`.
- Non couvert : les 211 fichiers modifiés, les ~120 autres fichiers non suivis
  hors catalogue (captures, `yourcut/mcp`, `engines`, etc.), les 346 `.pyc`.
- Non vérifié : exactitude du contenu (les 1 320 fonctionnalités, complétude
  des tranches), présence de secrets dans le contenu, tests/CI sur cet arbre,
  et tout changement postérieur à l'instantané de 15:54:34 CET — des agents
  écrivaient encore dans `docs/catalogue/` pendant la mesure.
- Aucune copie de sauvegarde n'a été créée par cette tâche : le risque de
  perte reste ouvert jusqu'à l'exécution de la procédure ci-dessus ou d'un
  commit poussé.

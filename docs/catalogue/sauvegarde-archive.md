# Sauvegarde locale du catalogue YourCut — archive tar.gz

Archive créée le **2026-12-21 vers 15:56 CET** dans `~/workspace/YourCut-ai`,
selon la procédure de `manifest-sauvegarde.md`. Aucun upload, aucun commit,
aucun push.

> **⚠️ Même VM : le risque reste.** Cette archive vit sur la même machine que
> les fichiers sources (`.cache/` du dépôt). Elle protège contre une
> suppression ou une corruption accidentelle des dossiers du catalogue,
> **pas** contre la perte de la VM. Tant qu'elle n'est pas copiée hors VM
> (ou les fichiers committés/poussés), le risque de perte signalé dans
> `checkpoint-git.md` et `manifest-sauvegarde.md` reste entier.

## Archive

| Élément | Valeur mesurée |
|---|---|
| Chemin | `.cache/sauvegarde-catalogue-2026-12-21.tar.gz` |
| Contenu | `docs/catalogue/` + `yourcut/catalogue/`, hors `__pycache__` |
| Taille | **1 234 310 octets** (1,2 Mio) |
| Taille décompressée (somme des fichiers) | 5 183 701 octets |
| SHA-256 | `e490e2d6e9f31a9723d80ca24b754ac8436e5ffd6960dcaa31e9ff47d50ae966` |
| Entrées totales dans le listing | 963 (789 fichiers + 174 dossiers) |
| Fichiers `docs/catalogue/` | 193 |
| Fichiers `yourcut/catalogue/` | 596 |
| Entrées `__pycache__` / `.pyc` | **0 / 0** (342 fichiers `__pycache__` présents sur disque, exclus) |

Commande exécutée depuis la racine du dépôt :

```bash
tar --exclude='__pycache__' --exclude='*/__pycache__' --exclude='*/__pycache__/*' \
  -czf .cache/sauvegarde-catalogue-2026-12-21.tar.gz \
  docs/catalogue yourcut/catalogue
```

## Vérifications effectuées (preuves)

- `gzip -t` : OK (intégrité gzip).
- Listing seul, **aucune extraction** : `tar -tzf` → 963 entrées,
  789 fichiers (193 + 596), 174 dossiers.
- `grep __pycache__` et `grep '\.pyc$'` sur le listing : 0 occurrence.
- Diff entre la liste des fichiers de l'archive et
  `find docs/catalogue yourcut/catalogue -type f -not -path '*/__pycache__/*'`
  (tri `LC_ALL=C`) : **listes identiques** au moment du contrôle.
- Fichiers clés présents dans le listing : `docs/catalogue/MATRICE-1320.md`,
  `docs/catalogue/slices-150.json`, `docs/catalogue/manifest-sauvegarde.md`.
- `sha256sum` recalculé après création : empreinte ci-dessus.

## Écart par rapport au manifeste de 15:54 CET

Le manifeste attendait 785 fichiers (189 `docs/catalogue/` manifeste inclus
+ 596 modules). L'archive en contient **789** : les 596 modules
`yourcut/catalogue/` correspondent exactement, mais `docs/catalogue/` est
passé à 193 fichiers (+4) entre l'instantané du manifeste et l'archivage —
écritures concurrentes d'autres agents, déjà signalées dans le manifeste.
Les 342 fichiers `__pycache__` exclus diffèrent aussi des 346 `.pyc` du
manifeste (régénérations entre-temps, sans valeur de sauvegarde).

## Portée et limites

- **Ce fichier `sauvegarde-archive.md` n'est pas dans l'archive** : il a été
  écrit après, car il contient l'empreinte SHA-256 de l'archive. Un futur
  diff archive/disque montrera donc +1 fichier côté disque, c'est attendu.
- Non couverts (comme le manifeste) : les fichiers modifiés non stagés et les
  autres zones non suivies hors catalogue, les `.pyc` régénérables.
- Non vérifié : exactitude du contenu des 789 fichiers, présence de secrets,
  restauration réelle (seul le listing a été testé, pas d'extraction),
  et tout changement postérieur à l'archivage — les dossiers continuaient
  d'être écrits par d'autres agents.
- Aucun upload, aucun commit, aucun push effectués par cette tâche.

## Restauration (à exécuter hors VM ou sur clone propre)

```bash
cd <racine-du-clone>
tar -xzf sauvegarde-catalogue-2026-12-21.tar.gz
sha256sum sauvegarde-catalogue-2026-12-21.tar.gz
# attendu : e490e2d6e9f31a9723d80ca24b754ac8436e5ffd6960dcaa31e9ff47d50ae966
```

Puis vérifier les fichiers clés et les agrégats selon
`manifest-sauvegarde.md` (en tenant compte des +4 fichiers `docs/catalogue/`
postérieurs à son instantané).

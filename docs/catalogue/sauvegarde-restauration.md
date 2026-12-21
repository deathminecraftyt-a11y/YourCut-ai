# Test de restauration — archive catalogue YourCut

Test réel d'extraction exécuté le **2026-12-21 à 15:57 CET** (14:57 UTC),
dans `~/workspace/YourCut-ai`. Archive traitée en lecture seule ; aucun
upload, aucun commit, aucun push. Seule écriture dans le dépôt : ce fichier.

## Archive testée

| Élément | Valeur mesurée |
|---|---|
| Chemin | `.cache/sauvegarde-catalogue-2026-12-21.tar.gz` |
| Taille | 1 234 310 octets |
| SHA-256 (avant et après le test, inchangé) | `e490e2d6e9f31a9723d80ca24b754ac8436e5ffd6960dcaa31e9ff47d50ae966` |
| `gzip -t` | OK |

L'empreinte est identique à celle consignée dans `sauvegarde-archive.md`.

## Procédure exécutée

```bash
TMP=$(mktemp -d /tmp/yourcut-restore-test.XXXXXXXX)
# → /tmp/yourcut-restore-test.sqBUneKh (dossier unique, vide)
tar -xzf .cache/sauvegarde-catalogue-2026-12-21.tar.gz -C "$TMP"
# extraction : code de sortie 0, aucune erreur
```

## Comptes après extraction (preuves)

| Contrôle | Mesuré | Attendu |
|---|---:|---:|
| Fichiers au total (`find -type f`) | **789** | 789 |
| `docs/catalogue/` | 193 | 193 |
| `yourcut/catalogue/` | 596 | 596 |
| `docs/catalogue/agents/` | 150 | 150 |
| Fichiers `.pyc` | 0 | 0 |
| Dossiers `__pycache__` | 0 | 0 |
| Liens symboliques | 0 | — |
| Somme des tailles des fichiers | 5 183 701 octets | 5 183 701 (`sauvegarde-archive.md`) |

## Hashes des fichiers clés vs `manifest-sauvegarde.md`

Recalculés dans le dossier restauré, chemins relatifs à sa racine :

| Fichier | Octets | SHA-256 mesuré = manifeste |
|---|---:|---|
| `docs/catalogue/MATRICE-1320.md` | 475 250 | `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521` |
| `docs/catalogue/catalogue-fonctionnalites-1320.md` (source) | 43 914 | `da0e6fcd74b61e15e3f5b56ee5b54aa3dbf5c39390b45a99ad9ab8a7ce6f0ebc` |
| `docs/catalogue/slices-150.json` | 179 498 | `c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4` |

**Les trois empreintes et les trois tailles sont identiques au manifeste.**

## Agrégats vérifiés (méthode du manifeste)

Hash agrégé = SHA-256 des lignes `<sha256>  <chemin>` triées `LC_ALL=C`,
chemins relatifs à la racine restaurée :

| Ensemble | Fichiers | Agrégé mesuré = manifeste |
|---|---:|---|
| `docs/catalogue/agents/` | 150 | `49e842e78e6ceb699f03d6573e424577594bc292367f54d001be3bc1110a51ca` |
| `yourcut/catalogue/` (hors `.pyc`) | 596 | `91511462ca3c826312aa409db9d6ff74ef14f9e9bc97747fa003a19e7f4ac328` |

Agrégat de `docs/catalogue/` entier restauré (193 fichiers, sans équivalent
au manifeste qui datait d'avant +4 fichiers concurrents) :
`57508790430f06bda5ef177aaad8669b48bb1fcaefdac6cbdbb0eaaffa9e8ddf`.

## Nettoyage

```bash
rm -rf /tmp/yourcut-restore-test.sqBUneKh
```

Vérifié après suppression : le dossier est absent et aucun
`/tmp/yourcut-restore-test*` ne subsiste. L'archive a été re-hachée après le
test : empreinte et taille inchangées (lecture seule respectée).

## Verdict et limites

- **Restauration prouvée** : l'archive s'extrait sans erreur dans un dossier
  vierge, redonne exactement 789 fichiers (193 + 596), et les fichiers clés
  comme les agrégats agents/modules correspondent au manifeste.
- Ce test ne prouve pas le contenu sémantique (exactitude des 1 320
  fonctionnalités), ni l'absence de secrets, ni le fonctionnement du code
  restauré (aucun test/CI lancé sur l'arbre restauré).
- L'archive reste sur la même VM (`.cache/`) : elle ne protège pas contre la
  perte de la machine. La copie hors VM ou le commit poussé reste à faire
  (voir `sauvegarde-archive.md` et `checkpoint-git.md`).
- Les fichiers écrits dans `docs/catalogue/` après l'archivage de 15:56 CET
  (dont ce rapport) ne sont évidemment pas dans l'archive.

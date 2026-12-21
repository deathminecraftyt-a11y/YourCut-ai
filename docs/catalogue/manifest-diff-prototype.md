# Manifeste de sauvegarde incrémental — prototype logique pure

- Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/manifest_diff/`
  + ce fichier. Aucune archive réelle créée, aucun fichier du dépôt lu ou
  copié par le prototype, aucun commit.
- Nature : logique pure, aucune E/S (vérifié par grep sur
  `manifest_diff.py` : ni `open(`, ni `os.`, ni `Path`/`shutil`/
  `subprocess`/`socket`/`write`). L'appelant fournit manifestes ou
  contenus en mémoire ; le diff et le plan incrémental sont retournés,
  jamais exécutés.
- Lien : le hash agrégé reprend exactement la convention de
  `manifest-sauvegarde.md` (lignes `<sha256>  <chemin>\n`, deux espaces,
  format `sha256sum`, chemins triés en ordre d'octets), donc un manifeste
  produit ici est vérifiable avec les commandes `sha256sum` de ce document.

## Principe

Un manifeste associe à chaque chemin relatif POSIX l'empreinte SHA-256
(64 hex minuscules) et la taille en octets. Comparer l'avant et l'après
donne ce qu'une sauvegarde incrémentale doit réellement faire :

| Catégorie | Détection | Octets à copier |
|---|---|---:|
| Inchangé | même chemin, même hash | 0 |
| Ajouté | chemin seulement dans l'après | taille |
| Supprimé | chemin seulement dans l'avant | 0 (suppression) |
| Modifié | même chemin, hash différent (même à taille égale) | nouvelle taille |
| Renommé | hash supprimé ↔ hash ajouté appariés en 1-1 certain | 0 (métadonnée) |

## API

```python
from yourcut.catalogue.manifest_diff import (
    construire_manifeste,   # {chemin: bytes|str} -> ResultatManifeste
    normaliser_manifeste,   # {chemin: (sha256, taille)} / dicts / paires
    comparer_manifestes,    # (avant, apres) -> ResultatDiff
    appliquer_diff,         # reconstruction en mémoire (preuve)
)

avant = construire_manifeste({"projet.json": b'{"v":1}', ...}).exiger_valide()
resultat = comparer_manifestes(avant, apres)
resultat.ok                 # False dès la première incohérence (fail-closed)
diff = resultat.exiger_valide()
diff.ajoutes / diff.supprimes / diff.modifies / diff.renommes / diff.inchanges
diff.ambigus                # renommages incertains, non devinés (voir règles)
diff.octets_a_copier        # ajouts + modifications uniquement
diff.octets_economises      # inchangés + renommés
diff.plan()                 # opérations ordonnées (données, jamais exécutées)
diff.resume()               # dict JSON-sérialisable complet
appliquer_diff(avant, diff) # doit redonner exactement l'après-manifeste
```

Exemple mesuré (clip de 100 000 octets inchangé, `projet.json` modifié,
`ancien.txt` renommé en `notes.txt`, `nouveau.txt` ajouté) :
`octets_apres = 100013`, **`octets_a_copier = 8`**,
`octets_economises = 100005`, plan =
`copier nouveau.txt, copier projet.json, renommer notes.txt`,
reconstruction vérifiée par hash agrégé.

## Règles (fail-closed)

| Règle | Détail |
|---|---|
| Chemins | relatifs POSIX uniquement : absolu, `..`, `.`, segment vide (`//`), antislash, NUL, espaces de bord, `/` final = refus (`chemin_invalide`) |
| Hash / taille | SHA-256 = 64 hex **minuscules** (majuscules refusées, forme canonique unique) ; taille = `int >= 0`, `bool` et `float` refusés |
| Doublons | même chemin deux fois (`doublon_chemin`, représentable via la forme liste de paires) = refus total, aucun manifeste/diff partiel |
| Cohérence hash↔taille | même hash avec deux tailles, dans un manifeste ou entre avant/après = `incoherence_hash_taille`, refus (manifeste corrompu ou collision : on ne sauvegarde pas sur du doute) |
| Renommage certain seulement | appariement 1-1 unique par hash. Si le même contenu est supprimé à 2 endroits et ajouté à 1 (ou inverse), le groupe est listé dans `ambigus` et les chemins restent en ajout/suppression : recopie sûre plutôt que renommage deviné. Un doublon **inchangé** ne rend pas le renommage de l'autre copie ambigu |
| Renommage + modification | le hash change : suppression + ajout (recopie). Jamais détecté comme renommage — limite assumée, documentée, testée |
| Ordre du plan | copier (ajouts + modifications, triés) → renommer → supprimer en dernier : si une copie échoue, aucune suppression n'a eu lieu, l'ancienne sauvegarde reste complète |
| Reconstruction | `appliquer_diff` refuse un avant qui n'est pas celui d'origine du diff (`avant_incoherent`) et vérifie que le hash agrégé reconstruit égale celui de l'après |
| Pureté | entrées non mutées, résultat indépendant de l'ordre d'entrée, entrées absurdes = erreurs nommées, aucun crash |

## Preuves

```
python3 -m unittest yourcut.catalogue.manifest_diff.test_manifest_diff -v
Ran 26 tests in 0.035s — OK
```

Couverture : ajout, modification (taille différente et taille égale),
suppression, renommage pur (0 octet), renommage+modification non deviné,
renommage ambigu non deviné, doublon inchangé + renommage certain, mixte
complet avec ordre du plan, depuis/vers manifeste vide, hash agrégé
format `sha256sum` indépendant de l'ordre, chemins dangereux, hash/taille
invalides, doublons, incohérences hash↔taille (interne et croisée),
reconstruction exacte, mauvais avant refusé, non-mutation des entrées,
résumé JSON-sérialisable.

## Non vérifié / limites

- Aucune archive, copie ou suppression réelle : le plan est une donnée.
  L'exécution (tar/rsync/moteur séparé), la reprise après échec en cours
  de plan et l'atomicité restent à concevoir à l'intégration.
- Pas de détection de renommage avec modification, ni de diff par blocs
  (un gros fichier modifié d'un octet est recopié entier) : pistes
  ultérieures possibles (similarité, chunking), hors prototype.
- Métadonnées non couvertes : permissions, dates, liens symboliques,
  fichiers vides de dossiers — seuls chemin, hash et taille comptent.
- Performance sur très gros manifestes non mesurée (tri + dicts en
  mémoire, adapté à l'échelle catalogue ; à re-mesurer si besoin).

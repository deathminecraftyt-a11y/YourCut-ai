# Prototype extraction tar sûre — tmp seulement

- Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/tar_safe_extract/`
  (`tar_safe.py`, `__init__.py`, `test_tar_safe_extract.py`) + ce fichier.
  **Aucune extraction réelle du dépôt, aucun commit/push.** Garde dure en
  code : archive et parent de destination doivent résoudre sous le
  répertoire temporaire système, sinon refus avant toute création — le
  prototype ne peut pas extraire dans le dépôt.
- Sources : `cloture-executor-sim.md` (tar d'essai P1-S3 : anti-traversée/
  symlink/hardlink/device/doublon, hash asserté, `O_EXCL`, modes forcés
  0600/0700, destination exclusive, suppression bornée),
  `plan-corrections-qa-sauvegarde.md` (P1-5 : extraction tar, limites
  xattrs/ACL et liens durs ; P0-B : projection chemin + hash + mode),
  skill `vibe-coding-security-audit` points 13 (entrées validées côté
  serveur) et 15 (uploads bornés en type/taille, servis sans exécution),
  transposés à une archive traitée comme non fiable. Ce module durcit
  l'extraction d'essai de `cloture_executor_sim` en composant autonome
  réutilisable (restauration d'essai G0/G6 d'une sauvegarde) ; il ne
  modifie pas cette zone — le remplacement éventuel est une décision
  du coordinateur.

## API

```python
from yourcut.catalogue.tar_safe_extract import (
    extraire_tar_sur, supprimer_extraction_bornee, Limites, ExtractionRefusee)

resultat = extraire_tar_sur(
    archive_tmp, destination_tmp, sha256_attendu,   # hash obligatoire
    prefixe="catalogue",                            # optionnel
    limites=Limites())                              # quotas, voir ci-dessous
# resultat.entrees : tuple trié (chemin, type, octets, sha256, mode forcé)
# resultat.sha256_archive, resultat.octets_total, resultat.destination
```

Tout refus lève `ExtractionRefusee` avec un `code` stable (`hash`,
`archive`, `destination`, `traversee`, `lien`, `device`, `type`,
`doublon`, `conflit`, `prefixe`, `quota`, `nom`, `vide`, `lecture`,
`suppression`) — journalisable tel quel, aucune valeur de secret.

## Ordre des portes (chacune avant toute création)

1. Hash attendu bien formé (`[0-9a-f]{64}` ; placeholder, vide, `None`,
   majuscules refusés).
2. Archive et parent de destination sous tmp ; destination absente en
   `lexists` (symlink cassé vu), parent existant.
3. Archive ouverte par `dir_fd` + `O_NOFOLLOW` (régulière non-symlink,
   taille bornée), SHA-256 calculé en flux et comparé en temps constant,
   puis tar lu depuis **le même fd rembobiné** — pas de réouverture par
   chemin entre hash et lecture (TOCTOU fermé ; `cloture_executor_sim`
   rouvrait par chemin et lisait l'archive entière en mémoire).
4. **Tous les membres validés avant le `mkdir`** de la destination :
   une archive hostile ne crée rien (prouvé par test à chaque cas).
5. `mkdir` exclusif via `dir_fd`, extraction fd par fd, `fsync` final ;
   échec après création = arbre de destination supprimé sans suivre de
   symlink (prouvé par panne `fsync` simulée).

## Règles de validation des membres

| Risque | Règle codée |
|---|---|
| Traversée | Absolu, `..`, `.`, composantes vides (`//`), antislash, `C:`, contrôle/NUL, nom non UTF-8 refusés |
| Symlink / hardlink | Types `SYMTYPE`/`LNKTYPE` et tout `linkname` non vide refusés |
| Device / fifo / exotique | Allowlist stricte : fichier régulier + dossier seulement ; caractère/bloc/fifo/sparse/contiguous refusés |
| Doublon | Même chemin explicite deux fois refusé (dossier répété inclus) ; collision de casse et NFC/NFD refusées ; conflit fichier/dossier et ancêtre fichier refusés. Dossier implicite puis explicite une fois : accepté |
| Préfixe | Si `prefixe` donné : tout membre dessous, préfixe lui-même seulement en dossier |
| Noms Windows | `CON`/`PRN`/`AUX`/`NUL`/`COM1-9`/`LPT1-9` (avec extension), fin `.`/espace refusés |
| Quotas (`Limites`) | Membres 10 000 ; archive 512 Mio ; fichier 256 Mio ; total décompressé 512 Mio ; profondeur 32 ; nom 1 024 octets ; composante 255 octets — vérifiés avant extraction, taille re-vérifiée en flux |
| Archive vide | Refusée (une restauration d'essai sans membre ne prouve rien) |

## Extraction

- Destination exclusive ; chaque composante de dossier ouverte en
  `O_NOFOLLOW|O_DIRECTORY` via `dir_fd` (depuis la racine tmp pour le
  parent, depuis la destination pour l'arbre) : un symlink glissé en
  course fait échouer l'ouverture, il n'est jamais suivi.
- Fichiers en `O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW`, copie en flux par
  blocs de 64 Kio (jamais le membre entier en mémoire), SHA-256 du
  contenu calculé pendant la copie, taille comparée à la taille déclarée.
- **Modes forcés** : dossiers `0700`, fichiers `0600`, `fchmod` avant
  `fsync`, quoi que dise l'archive (setuid `04755` prouvé abandonné).
  Propriétaire/groupe, mtime, ACL, xattrs de l'archive jamais appliqués
  (limite P1-5 dite, pas cachée) ; le bit exécutable est perdu — une
  restauration qui en a besoin exige une allowlist séparée décidée.
- Manifeste retourné : tuple trié d'`EntreeExtraite(chemin, type,
  octets, sha256, mode)`, dossiers implicites inclus une fois —
  directement comparable à la projection d'un manifeste de sauvegarde
  (chemin + hash + mode, P0-B), hors `mode_git` qui reste à dériver.
- `supprimer_extraction_bornee` : tmp seulement, racine non-symlink,
  suppression fd par fd ; un symlink intérieur est délié lui-même, sa
  cible (même hors tmp) intacte (prouvé par test).

## Tests (preuve, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.tar_safe_extract.test_tar_safe_extract
# Ran 18 tests — OK
```

18 tests, archives synthétiques créées en tmp seulement : extraction
saine (tar + gzip, modes forcés, manifeste trié, dossier vide/implicite),
hash faux/non rempli sans création, destination préexistante
(dossier/fichier/symlink cassé) intacte, archive symlink, hors tmp sans
création, parent absent, archive vide, 13 chemins hostiles, 7 types
hostiles (symlink, hardlink, caractère, bloc, fifo, sparse, contiguous),
8 doublons/conflits (dont casse, ancêtre implicite `A/b`+`a/c`, NFC/NFD),
hors préfixe, 5 quotas, échec en cours nettoyé, suppression bornée
(symlink intérieur non suivi, racine symlink refusée). Chaque refus
asserté avec destination **jamais créée**.

## Non fait / non vérifié

- Extraction d'une vraie sauvegarde du dépôt (`.cache/*.tar.gz`) :
  hors prototype, geste coordonné ultérieur avec hash consigné au
  journal ; ici archives synthétiques tmp seulement.
- Le hash attendu doit venir d'un canal de confiance (journal/métadonnées
  hors archive) : calculé depuis l'archive elle-même, il ne prouve rien.
- CPU de décompression gzip non borné (seuls les octets décompressés le
  sont) ; en-têtes pax/GNU longname normalisés par `tarfile` avant
  validation du nom final, non testés avec une archive pax artisanale.
- Attaquant écrivant dans le même parent tmp (renommage de la destination
  après extraction), FS réel insensible casse/normalisation (règle codée,
  testée en logique, pas sur un tel FS), ACL/xattrs réels, suppression
  récursive d'un arbre arbitrairement profond hors extraction : non testés.
- Intégration à `cloture_executor_sim` / restauration G6 réelle,
  commit/push : décisions séparées du coordinateur.

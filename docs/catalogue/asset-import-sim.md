# Prototype `asset_import_sim` — contrat import asset confiné

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/asset_import_sim/`
(`sim.py`, `test_asset_import_sim.py`, `__init__.py`, `__main__.py`)
+ ce document. **Prototype logique pure, fixtures mémoire seulement :
aucun fichier lu/écrit, aucun code existant modifié, aucun branchement
MCP, aucun commit/push.**

Contexte : id 73 « Détection automatique des fichiers » rétrogradé
`disponible_prouvee_ia` → `codee_non_prouvee` (planifié,
`docs/catalogue/plan-correction-statuts.md` lu en lecture seule) car
`yourcut.asset_import` est en `_NOT_WIRED` et `yourcut.asset_probe`
relit `kind`/`probe` stockés. Ce prototype simule le contrat à
brancher ; **il ne re-promouvoit pas l'id 73** et ne prouve aucune
détection déclenchable par l'IA sur fichier réel.

## Contrat simulé

L'IA ne fournit **jamais de chemin libre** : uniquement un objet fermé

```json
{"asset_id": "asset_clip_un", "sha256": "<64 hex minuscules>",
 "licence": "cc_by", "attribution": "Studio Exemple"}
```

- `asset_id` stable : `asset_` + 3 à 64 caractères `[a-z0-9_-]`,
  début/fin alphanumériques (`fullmatch` : un `\n` final est refusé).
  Tout `asset_id` ressemblant à un chemin (`/`, `\`, `..`, `~`, lecteur
  `C:`) → `chemin_libre_interdit`. Tout champ de chemin dans la demande
  (`path`, `file_path`, `chemin`, `url`, `uri`, `filename`, …) →
  `chemin_libre_interdit` ; champ inconnu → `champ_inconnu` ; champ
  requis absent → `champ_manquant`.
- `sha256` canonique : 64 hex **minuscules** (majuscules et `\n` final
  refusés, `hash_invalide`). L'empreinte réelle du contenu déposé doit
  correspondre, sinon `hash_incoherent`.
- L'hôte dépose le média au préalable dans la zone confinée (simulée
  par `AssetEnAttente` mémoire : contenu octets, probe fixture, nom
  interne, drapeaux de confinement). Ces données hôte ne sont jamais
  exposées à l'IA et aucun rapport ne contient de chemin ni de nom
  interne (testé par sérialisation JSON).

### Confinement et contenu (fail-closed, dans cet ordre)

1. Demande validée (ci-dessus), licence comprise.
2. Média absent de la zone et inconnu du registre → rapport honnête
   `media_manquant` (voir plus bas), pas un refus déguisé.
3. Lien symbolique → `lien_symbolique_interdit` ; résolution hors
   racine confinée → `hors_racine_confinee` ; nom interne non confiné
   (traversée, absolu, lecteur, NUL/contrôle, > 255, espaces/point
   finaux, noms réservés Windows `CON`/`NUL`/`COM1`…) →
   `traversee_chemin` ; contenu non-octets → `entree_invalide`.
4. Taille zéro → `media_vide` ; taille > plafond (défaut 512 Mio,
   injectable) → `taille_excessive` ; taille déclarée ≠ réelle →
   `taille_incoherente`. La taille exactement au plafond est acceptée.
5. Empreinte réelle ≠ demandée → `hash_incoherent`.
6. **Format détecté par magic-bytes** (l'extension ne fait jamais foi,
   cœur de l'id 73) : MP4/MOV (marques `ftyp` en liste fermée), WebM
   (EBML), WAV (`RIFF`/`WAVE`), MP3 (`ID3`/sync), PNG, JPEG. Sinon
   `format_inconnu`, même avec une extension `.mp4`. Extension
   trompeuse (ex. contenu MP4 nommé `.png`) : import accepté sur les
   magic-bytes avec avertissement `extension_trompeuse` consigné dans
   l'enregistrement maître ; extension inconnue :
   `extension_non_reconnue`.
7. **Probe bornée** (fixture hôte simulant le futur probeur) : champs
   fermés `{format, codec, duration_s, width, height, sample_rate_hz}` ;
   `format` doit égaler le format détecté (`probe_incoherente`) ;
   `codec` en liste fermée par format (`codec_non_supporte`) ; durée
   finie `0 < durée ≤ 4 h` pour audio/vidéo, interdite pour image
   (`duree_invalide`, booléens/NaN/infini refusés) ; dimensions
   entières `1..16384` pour vidéo/image, interdites pour audio
   (`dimensions_invalides`) ; fréquence `8000..192000` Hz requise en
   audio, bornée si présente en vidéo, interdite en image
   (`frequence_invalide`). Toutes les bornes sont injectables via
   `BornesImport` (validée, erreur de programmation si invalide).
8. Licence (ci-dessous), puis déduplication/conflits, puis import.

### Déduplication par hash et stabilité des ids

- Réimport identique (même id, hash, licence, attribution) →
  `deduplique/deja_present`, aucun doublon, idempotent même après
  consommation du dépôt.
- Même hash sous un autre `asset_id`, même déclaration →
  `deduplique/doublon_hash` : le rapport renvoie l'asset canonique
  déjà importé, le registre ne grandit pas.
- Même hash mais déclaration de licence/attribution différente →
  `refuse/conflit_licence` (pas de réutilisation silencieuse sous une
  autre licence).
- Même `asset_id` lié à un autre hash → `refuse/conflit_asset_id` :
  un id stable n'est jamais réassigné.
- Si un dépôt est présent, toutes les validations (confinement, hash,
  format, probe, licence enregistrée) précèdent la déduplication :
  un dépôt symlink/probe invalide est refusé même si le hash existe
  déjà (fail-closed).

### Média manquant : rapport honnête

`asset_id` sans dépôt et inconnu du registre →
`{statut: media_manquant, code: media_manquant, asset: null}` : rien
n'est importé, **aucune probe n'est fabriquée**, le registre est
inchangé. `etat(asset_id)` distingue sans rien inventer :
`importe` (avec l'enregistrement maître), `en_attente_non_importe`
(sans exposer la probe), `media_manquant`, `asset_id_invalide`.

### Licence source déclarée

Liste fermée : `utilisateur_propre`, `domaine_public`, `cc0`, `cc_by`,
`cc_by_sa`, `licence_commerciale`. `inconnue`, `autre`, casse libre →
`licence_invalide`. Attribution obligatoire pour `cc_by`/`cc_by_sa`
(`attribution_manquante`), bornée à 200 caractères sans caractères de
contrôle (`attribution_invalide`). Si l'hôte a une licence enregistrée
pour le dépôt, la déclaration doit la correspondre
(`licence_incoherente`). L'enregistrement maître porte toujours
`licence_provenance: declaree_par_demandeur_non_verifiee` : la licence
est **déclarée, jamais présentée comme vérifiée**.

### Enregistrement maître (format JSON stable, sans chemin)

`asset_id`, `sha256`, `format`, `codec`, `type_media`
(video/audio/image), `taille_bytes`, `duree_s`, `largeur`, `hauteur`,
`frequence_hz`, `licence`, `attribution`, `licence_provenance`,
`avertissements`. Aucun chemin, aucun nom interne, aucune URL.

## Preuves exécutées (2026-12-21)

```
$ PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m yourcut.catalogue.asset_import_sim
import: importe/importe format=mp4 codec=h264 duree=12.5 avertissements=['extension_trompeuse']
dedup: deduplique/deja_present registre=1
chemin libre: refuse/chemin_libre_interdit
media manquant: media_manquant/media_manquant asset=None
symlink: refuse/lien_symbolique_interdit
aucun fichier lu/ecrit, aucun chemin expose, probe simulee (pas de vrai probeur)
demo_exit=0

$ PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m unittest \
    yourcut.catalogue.asset_import_sim.test_asset_import_sim
............................................
Ran 44 tests in 0.009s
OK
```

Les 44 tests couvrent : import nominal des 7 formats et enregistrement
maître sans chemin ; extension trompeuse/inconnue ; plafonds exacts
taille/durée acceptés ; déduplication idempotente et par hash,
conflits licence/id ; média manquant et `etat` honnêtes ; refus
négatifs — champs de chemin, `asset_id` chemin/traversée/absolu/
lecteur/hors format (dont `\n` final), hash non canonique (dont `\n`
final), champ inconnu/manquant, licence inconnue/libre, attribution
manquante/invalide, symlink, hors racine, nom interne en traversée
(dont noms réservés Windows), contenu non-octets, média vide, taille
excessive/incohérente, hash incohérent, format inconnu malgré
extension, marque `ftyp` inconnue, `RIFF` non-`WAVE`, licence
enregistrée incohérente, probe contradictoire/champ inconnu/codec hors
liste, durée/dimensions/fréquence hors bornes (booléens, NaN, infini,
flottants), matrice type média ; bornes invalides ; pureté (aucun
accès système dans le source du prototype, vérifié par test).

Passe critique (`critic-loop`) : un vrai bug trouvé et corrigé — le
`$` des regex Python acceptait un `\n` final (`asset_clip\n` et un
hash suivi de `\n` passaient) ; passage en `fullmatch` + tests de
non-régression. Durcissements ajoutés à la même passe : suffixe
d'`asset_id` cohérent (3..64), noms réservés Windows et noms internes
à espace/point final refusés.

## Non-vérifiés / limites assumées

- **Probe FFmpeg réel non vérifié** : la probe est une fixture mémoire
  fournie par l'hôte ; aucun vrai fichier média, aucun probeur
  (ffprobe/MLT) n'a été exécuté. Le sniff magic-bytes est réel mais
  limité à l'en-tête : l'EBML ne distingue pas WebM de Matroska (ici
  `webm`, la probe simulée doit confirmer) ; un contenu forgé avec un
  en-tête valide et un corps invalide passerait ce prototype.
- **Stockage produit non vérifié** : zone confinée, résolution de
  chemins, détection symlink et copie/déplacement réels sont simulés
  par des drapeaux hôte ; rien ne prouve le comportement sur disque
  (Windows/macOS/Linux), les races TOCTOU, ni la persistance du
  registre maître.
- **Licence non vérifiée** : déclaration seulement, aucune preuve de
  droits ; l'attribution est bornée mais pas authentifiée.
- Bornes par défaut (512 Mio, 4 h, 16384 px, 192 kHz) : choix de
  contrat du prototype, à valider produit avant branchement.
- Aucun branchement : `yourcut.asset_import` reste non branché, l'id
  73 reste `codee_non_prouvee` ; re-promotion seulement après
  branchement MCP (dernière étape) + test IA sur fichier réel à
  extension trompeuse, comme l'exige le plan de correction.

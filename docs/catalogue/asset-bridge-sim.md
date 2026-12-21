# Prototype `asset_bridge_sim` — pont `asset_id` confiné projet

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/asset_bridge_sim/`
(`sim.py`, `test_asset_bridge_sim.py`, `__init__.py`, `__main__.py`)
+ ce document. **Prototype logique pure, fixtures mémoire seulement :
aucun fichier média lu, aucun code existant modifié, aucun branchement
MCP/produit, aucun commit/push.** Il ne re-promouvoit aucun id du
catalogue 1320.

Distinct de `media_relink_sim` (reliaison d'un asset manquant à un
candidat trouvé dans une zone approuvée) : ici le pont relie une
**référence externe** (`ref_…`, timeline/interchange/autre outil) au
registre d'**un seul projet confiné**, par identité versionnée.

## Contrat simulé

L'IA ne fournit **jamais de chemin libre** : uniquement un objet fermé

```json
{"reference_id": "ref_plan_un", "project_id": "proj_alpha_un",
 "asset_id": "asset_clip_un", "version": 2,
 "sha256": "<64 hex minuscules>", "candidat_id": "cand_copie_un"}
```

`candidat_id` est optionnel et opaque : il ne sert qu'à trancher une
ambiguïté entre candidats renvoyés par un rapport. Tout champ de
chemin/URL/contenu (`path`, `chemin`, `url`, `filename`, `dossier`,
`content`, `bytes`, `data`, …) → `chemin_libre_interdit` ; champ
inconnu → `champ_inconnu` ; champ requis absent → `champ_manquant`.
Identifiants opaques validés en `fullmatch` (`proj_/asset_/ref_/cand_…`,
un `\n` final est refusé) ; un identifiant ressemblant à un chemin
(`/`, `\`, `..`, `~`, lecteur `C:`, NUL) → `chemin_libre_interdit` ;
`candidat_id: null` explicite refusé. `version` : entier strict
(`bool`/`float`/`str` refusés), 1…999 999. `sha256` canonique : 64 hex
minuscules, sinon `hash_invalide`.

Côté hôte (simulé, jamais exposé à l'IA) : `enregistrer_asset(asset_id,
version, sha256, present)` déclare le registre du projet ;
`deposer_candidat(candidat_id, project_id, asset_id, version, sha256,
present)` déclare une copie trouvée. Ré-enregistrement identique =
dédupliqué, différent = `conflit_enregistrement`. Bornes injectables
(`BornesPont`, défaut 10 000 assets/candidats/liaisons) →
`capacite_atteinte`. **Aucun contenu média n'entre dans le prototype :
les hash sont déclarés, jamais calculés.**

## Décision de liaison (fail-closed, dans cet ordre)

1. Objet fermé et formats validés (ci-dessus).
2. **Confinement projet** : `project_id` ≠ projet du pont →
   `hors_projet`, sans aucune autre information (ni existence, ni ids).
3. Référence déjà liée : même cible (et même candidat si précisé) →
   `deduplique/deja_lie`, idempotent, journal inchangé ; autre cible →
   `deja_lie_autre_cible` (undo d'abord).
4. **Hash/version** : si `(asset_id, version)` est au registre avec un
   autre hash → `hash_incoherent`, candidat ou non (jamais de reliaison
   « au plus proche », jamais de substitution vers une autre version,
   même plus récente et présente). Registre présent + hash exact +
   aucun candidat précisé → liaison `via: registre`.
5. Sinon, candidats de même identité exacte `(asset_id, version,
   sha256)` et présents : ceux d'un autre projet sont rejetés sans être
   nommés (code + compte seulement). Sans `candidat_id` : plusieurs
   valides → `ambigu/ambiguite_refusee` **sans mutation**, liste triée
   des `candidat_id` opaques ; exactement un → liaison `via: candidat`
   (avertissement `candidats_hors_projet_ignores:<n>` si applicable) ;
   aucun valide mais des rejetés hors projet → `hors_projet`.
6. Avec `candidat_id` explicite : absent → `candidat_inconnu` ; autre
   projet → `hors_projet` ; identité différente →
   `candidat_incoherent` ; candidat absent → manquant honnête.
7. **Média manquant honnête** : aucun candidat utilisable →
   `manquant/toujours_manquant` avec `raison`
   (`asset_inconnu` | `version_manquante` | `media_manquant`) et
   `versions_presentes` du même asset dans le projet (information
   seulement, jamais substituées). Rien n'est fabriqué, aucune liaison,
   journal inchangé.

## Journal / undo déclaré

Journal append-only, séquence logique croissante, aucun horodatage
inventé, aucun chemin : entrées `liaison` (référence, asset, version,
hash, candidat, `via`) et `annulation`. `annuler({reference_id, seq})`
(objet fermé) ne défait que la liaison précise de cette séquence :
`seq_incoherente` si autre liaison active, `deja_annule` idempotent si
déjà annulée, `reference_inconnue` sinon. L'annulation ajoute une
entrée, n'efface rien ; la référence peut ensuite être reliée à une
autre cible. `etat()`/`journal()` rendent des copies profondes ;
l'entrée de `lier` n'est jamais mutée.

## Preuves (2026-12-21)

- `python3 -m unittest yourcut.catalogue.asset_bridge_sim.test_asset_bridge_sim -v`
  → **24 tests, OK** (liaison registre, dédupe, conflit de cible, hash
  incohérent y compris via candidat, non-substitution de version,
  manquant honnête ×2 raisons, candidat unique, ambiguïté refusée sans
  mutation puis choix explicite, candidat inconnu/incohérent/absent,
  autre version/hash ignorés, confinement projet demande/candidat sans
  fuite d'id, avertissement compté, champs chemin/contenu, ids-chemins,
  objet fermé, types stricts version/hash, undo + reliaison, undo
  dédupe/refus, conflit/dédupe d'enregistrement, capacités, copies
  profondes, démo déterministe).
- `python3 -m yourcut.catalogue.asset_bridge_sim` → démo JSON :
  `ok` (registre) → `ambiguite_refusee` → `ok` (candidat explicite) →
  `toujours_manquant/asset_inconnu` → `chemin_libre_interdit` →
  `annule`, journal de 3 entrées sans chemin.

## Passe critic-loop / sécurité (points pertinents)

- Faille trouvée et corrigée avant livraison : un candidat au hash
  demandé pouvait contourner un hash de registre incohérent pour la
  même version ; désormais `hash_incoherent` prime, candidat ou non
  (test dédié).
- Fuite inter-projet : refus `hors_projet` sans ids ni existence ;
  candidat hors projet jamais nommé, seulement compté (testé par
  sérialisation JSON).
- Entrées hostiles : types stricts, `fullmatch`, bornes de capacité,
  aucun champ libre ; aucun secret, aucun réseau, aucune E/S fichier
  dans le prototype (points 1–4, 10, 13 de l'audit vibe-coding, à
  l'échelle du prototype ; les autres points — auth, DB, réseau,
  paiements — sont sans objet ici et restent à vérifier sur le produit
  réel, pas déclarés « sécurisés »).

## Limites / non vérifié

- **Hash déclaré, jamais vérifié contre un fichier réel** : l'hôte
  produit devra calculer l'empreinte du média (lecture confinée,
  anti-symlink, plafonds) avant de déclarer `present`/hash ; ce
  prototype ne prouve rien sur un média réel.
- Présence déclarée par booléen : pas de notion de média partiel,
  corrompu, proxy, ni de métadonnées (durée, codecs, timecode).
- Un seul projet par instance ; pas de partage inter-projets légitime
  modélisé (toute copie d'un autre projet est refusée, même autorisée
  par l'utilisateur — décision produit à prendre).
- Non thread-safe, pas de persistance, pas de concurrence, pas
  d'approbation utilisateur modélisée (à brancher côté produit pour la
  reliaison), pas de révocation d'asset/candidat.
- Aucune intégration timeline/interchange/MCP testée ; identifiants et
  codes sont une proposition de contrat, pas une API produit.

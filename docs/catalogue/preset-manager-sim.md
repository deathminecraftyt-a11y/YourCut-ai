# Contrat presets immuables IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/preset_manager_sim/`
(code + tests) et ce document. Aucun commit/push, aucun `craft/` touché,
**aucun enregistrement MCP** (le MCP reste la dernière étape) : le paquet
n'importe que la bibliothèque standard Python et n'expose aucun outil.

Contexte catalogue 1320 : plusieurs lignes supposent des presets
importables par l'IA (effets personnalisés bornés, presets couleur/
export, import de packs). Ce prototype définit le contrat d'import sûr :
**un preset est un document immuable, versionné, hashé, licencié et
signé ; sinon l'import est refusé**. Schéma fermé `yourcut.preset/1`,
logique pure, aucune E/S : confiance et cryptographie sont injectées.

## API

| Élément | Rôle |
|---|---|
| `build_unsigned_preset(...)` | Construit un document valide, hash calculé, **non signé** (refusé à l'import tant qu'il n'est pas signé) |
| `validate_preset(raw)` | Structure, bornes, licence, hash, présence/format/liaison de la signature (pas la cryptographie, pas la confiance) |
| `PresetManager(trusted_signers, verifier).import_preset(raw)` | Import complet fail-closed → `imported` ou `already_present` |
| `get(id, version)` / `latest(id)` / `list_presets()` | Lecture seule ; aucune API de modification/suppression |

## Règles fail-closed

- **Version** : semver strict `MAJOR.MINOR.PATCH`, sans zéro initial ni
  suffixe (`1.0`, `v1.0.0`, `01.0.0`, `1.0.0-beta` refusés),
  composantes ≤ 9 999. `latest` compare en semver (`1.10.0` > `1.9.0`).
- **Hash** : SHA-256 du contenu canonique (JSON trié, compact, UTF-8,
  tout sauf `content_hash`/`signature`, valeurs normalisées dont
  `-0.0` → `0.0`). `content_hash` absent → `missing_hash` ; différent
  du recalcul → `hash_mismatch`. Budget canonique ≤ 16 384 octets,
  sinon `response_budget_exceeded`, jamais de troncature.
- **Licence obligatoire, liste fermée** : `Apache-2.0`, `MIT`, `CC0-1.0`,
  `CC-BY-4.0`, `YourCut-Source-Available`. Absente/vide →
  `missing_licence` ; hors liste → `licence_not_allowed` (import refusé
  si non licencié). Attribution non vide exigée pour `CC-BY-4.0` et
  `YourCut-Source-Available` (`missing_attribution`).
- **Signature obligatoire** : absente → `unsigned` ; algorithme fermé
  `ed25519`, signature 128 hex minuscules, `signed_hash` doit égaler le
  hash du contenu (`signature_hash_mismatch`). À l'import, le
  signataire doit être dans `trusted_signers` (`untrusted_signer`,
  liste vide = tout refusé) et le `verifier` injecté doit rendre
  exactement `True` — exception, `False` ou valeur truthy non-`True`
  → `signature_invalid` ; pas de verifier → refus.
- **Paramètres bornés, aucun clamp** : 1..64 paramètres, types fermés
  `number|integer|boolean|enum`, unités fermées. Numériques : `min<max`
  finis obligatoires (`unbounded_param`), valeur dans les bornes
  (`out_of_range`), NaN/±Inf refusés, booléen pris pour un nombre
  refusé, `2.0` refusé pour `integer`, magnitude > 10^15 refusée avant
  conversion. `enum` : 1..32 options sans doublon, valeur dans la liste
  (casse exacte). `boolean`/`enum` en unité `none`, sans `min/max`.
  Schéma fermé partout (`unknown_keys`, y compris un `clamp: true`
  glissé), doublons de paramètres refusés, `kind` fermé
  (`effect|transition|color|export|workspace|audio` — aucun plugin
  binaire, aucun code libre).
- **Immuabilité** : `(preset_id, version)` importé ne change plus.
  Même contenu ré-importé → `already_present` (idempotent, même objet) ;
  même version, contenu différent → `version_conflict`, original
  intact. Nouvelle version acceptée, anciennes conservées. Presets
  rendus gelés (`frozen`, paramètres en tuple, `parameter_map()` en
  lecture seule) et déconnectés du dict d'entrée : muter l'entrée après
  import ne change rien au registre.

## Preuves exécutées (2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.preset_manager_sim.test_preset_manager -v
Ran 30 tests in 0.021s
OK
```

30 tests couvrant : import nominal + `get/latest/list` ; refus non
signé, sans licence, licence hors liste, attribution manquante, hash
absent/altéré, signature sur autre hash, signataire non fiable (dont
liste vide), signature invalide, verifier absent/en exception/truthy ;
paramètres hors bornes, non bornés, NaN/Inf, booléen-nombre, entier
flottant/géant, enum hors options, doublons, clés inconnues, type/
unité/kind/schéma inconnus, budget canonique, `-0.0` normalisé ;
semver strict, idempotence, conflit de version, `latest` semver, gel
des objets rendus, mutation d'entrée sans effet, absence d'API de
mutation/enregistrement. Grep de contrôle : imports bibliothèque
standard uniquement, « MCP » seulement dans les commentaires qui
disent qu'il n'y en a pas.

## Passe critique (limites assumées)

- **Cryptographie réelle non implémentée** : le verifier est injecté,
  les tests utilisent une signature factice déterministe. L'intégration
  devra fixer le message signé Ed25519 (recommandé : les 32 octets bruts
  du hash, ou les octets canoniques) et la gestion des clés/révocation
  des signataires — rien de tout cela n'est prouvé ici.
- **Liste de licences = décision de prototype**, pas un avis juridique ;
  la licence YourCut reste un brouillon à relire. Aucune vérification
  que l'attribution est juridiquement suffisante.
- **Entrée dict déjà parsée** : les clés JSON en double en amont ne sont
  pas détectables à ce niveau ; le parseur d'import réel devra les
  refuser. Normalisation Unicode (NFC) non appliquée : deux formes du
  même nom donnent deux hash différents (déterministe, fail-closed).
- **Registre en mémoire, mono-thread** : pas de persistance, pas de
  verrouillage, pas d'expiration/révocation de preset, pas de quota par
  signataire. Non branché à l'UI, aux moteurs Craft ni à un quelconque
  outil IA : aucun preset réel importé ni appliqué à un rendu.

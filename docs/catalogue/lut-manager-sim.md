# Contrat gestion LUT IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/lut_manager_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun
fichier lu, aucun rendu.

Contexte (matrice 1320) : ligne 60 « Importer des LUT »,
lignes 452-455 « LUT 3D / personnalisées / création / application »,
ligne 704 « Bibliothèque de LUT », classées `codee_non_prouvee` —
la bibliothèque et l'application existent côté FilmCraft, mais rien
ne définit ce qu'une IA envoie ni ce qu'elle reçoit en aperçu. Ce
prototype fixe ce contrat avant tout branchement moteur. Principe
repris de la matrice (ligne 60) : **jamais de chemin libre côté IA**
— une LUT est référencée par `lut_id` + empreinte SHA-256, le champ
`path` n'existe pas au contrat et est refusé comme clé inconnue.

## Descripteur (`yourcut.lut-descriptor/1`, schéma fermé)

| Champ | Règle |
|---|---|
| `lut_id` | Slug `[a-z0-9_-]`, 1-64 caractères, commence par un alphanumérique |
| `name` | 1-80 caractères après trim, aucun caractère de contrôle |
| `kind` / `format` | Ensembles fermés : `lut_1d`, `lut_3d` / `cube`, `3dl` |
| `size` | Entier borné par type : 1D ∈ [2, 65536], 3D ∈ [2, 64] |
| `role` | Unique, ensemble fermé : `input`, `look`, `monitoring`, `technical` |
| `origin` | Ensemble fermé : `builtin`, `imported`, `created` |
| `input_color_space`, `output_color_space` | Obligatoires, même ensemble fermé que scopes/courbes : `srgb`, `rec709`, `linear_rec709`, `rec2020_pq`, `acescg`, `aces2065_1` (étiquettes, aucune conversion OCIO/ACES) |
| `hash` | `{algorithm: "sha256" (figé), digest: 64 hex minuscules, byte_size: entier ∈ [1, 64 Mio]}` exactement |
| `licence` | Voir ci-dessous |
| `preview_anchors` | Optionnel, ≤ 16 paires `{in, out}` de triplets RGB ∈ [0, 1], entrées uniques |

Licence : `licence_id` dans l'ensemble fermé `cc0_1_0`, `cc_by_4_0`,
`cc_by_sa_4_0`, `mit`, `apache_2_0`, `proprietary` — il n'y a pas de
valeur `unknown` : une licence inconnue est refusée
(`licence_unknown`), pas devinée. `commercial_use` et
`redistribution` sont des booléens explicites obligatoires, et
doivent être cohérents avec la licence déclarée (déclarer CC0 avec
`redistribution: false` → `licence_inconsistent`) ; pour
`proprietary`, rien n'est présumé, les deux droits sont déclarés.
Attribution obligatoire (1-200 caractères) sauf CC0.

Bibliothèque (`LutLibrary`, mémoire pure, aucune E/S, ≤ 512 LUT) :
`register` / `get` / `list` (triée par `lut_id`, total d'octets) /
`remove`. Ré-enregistrer le même `lut_id` avec la même empreinte est
idempotent et conserve les métadonnées d'origine (aucun écrasement
silencieux — une licence différente présentée après coup ne remplace
pas celle enregistrée) ; même `lut_id` avec une autre empreinte →
`lut_id_conflict` ; même empreinte sous un autre `lut_id` →
`hash_conflict`.

`verify_hash(descriptor, content)` : vérifie des octets fournis par
l'appelant contre l'empreinte déclarée (taille confrontée d'abord,
comparaison en temps constant). Pur : aucun fichier lu. Refuse avec
code stable plutôt que de retourner un `False` ignorable.

## Application et aperçu

Entrée (`yourcut.lut-application/1`, schéma fermé) : `lut_id`,
`role`, `intensity`, `source_color_space`, `target_color_space`,
`intended_use`, `probes` optionnelles (≤ 32 triplets RGB).

- **Intensité bornée et explicite** : nombre fini ∈ [0, 1],
  obligatoire (aucun défaut implicite, `intensity_missing`), jamais
  écrêtée.
- **Rôle et espaces couleur exacts** : le rôle demandé et le couple
  source→cible doivent correspondre exactement au descripteur
  (`role_mismatch`, `color_space_mismatch`) — aucune conversion
  implicite au contrat.
- **Porte licence** : `intended_use` ∈ `personal`, `commercial`,
  `redistribution` ; usage commercial/redistribution refusé si la
  licence ne l'autorise pas (`licence_forbids_commercial`,
  `licence_forbids_redistribution`). L'aperçu rappelle
  `attribution_required` et le texte d'attribution.
- **Aperçu par ancres déclarées uniquement** : chaque sonde doit
  correspondre exactement à une ancre du descripteur, sinon
  `probe_not_anchored` — le prototype n'interpole pas une LUT qu'il
  n'a pas. Sortie (`yourcut.lut-application-preview/1`) : résumé de
  la LUT, intensité, `is_noop` (intensité 0), par sonde
  `in` / `anchor_out` / `out` où
  `out = in·(1−intensité) + anchor_out·intensité` (arrondi 1e-6),
  et statistiques `max_delta` / `mean_delta`. Mesuré : 32 sondes →
  réponse JSON de **3 457 octets**.

## Refus fail-closed (codes stables, `LutContractError`)

`request_invalid`, `unknown_keys`, `schema_mismatch`,
`lut_id_invalid`, `name_invalid`, `kind_unknown`, `format_unknown`,
`role_unknown`, `origin_unknown`, `size_invalid`,
`unknown_color_space`, `hash_algorithm_unsupported`,
`hash_digest_invalid`, `hash_byte_size_invalid`, `licence_unknown`,
`licence_rights_invalid`, `licence_inconsistent`,
`licence_attribution_invalid`, `anchors_invalid`,
`too_many_anchors`, `anchor_duplicate`, `anchor_out_of_range`,
`nan_or_inf`, `lut_id_conflict`, `hash_conflict`, `library_full`,
`lut_not_found`, `content_invalid`, `hash_size_mismatch`,
`hash_mismatch`, `role_mismatch`, `color_space_mismatch`,
`intended_use_unknown`, `licence_forbids_commercial`,
`licence_forbids_redistribution`, `intensity_missing`,
`intensity_out_of_range`, `probes_invalid`, `too_many_probes`,
`probe_out_of_range`, `probe_not_anchored`.

Booléens là où un nombre est attendu, chaînes numériques, tuples
(le contrat est JSON : listes seulement), entiers non
représentables, digest en majuscules : refusés. Rien n'est corrigé,
écrêté, converti ni remplacé par un défaut en silence ; l'entrée
n'est pas mutée et la sortie est déterministe.

Choix assumés (à valider au branchement) : un seul rôle par LUT (une
LUT input+look = deux descripteurs), pas de domaine
`DOMAIN_MIN/MAX` ni d'interpolation tétraédrique au contrat (le
moteur les gère, l'aperçu IA passe par les ancres), ancres déclarées
plutôt que calculées depuis le fichier (le branchement devra les
générer depuis la vraie LUT et le prouver), ensemble de licences
fermé sans clause « autre » (toute nouvelle licence = extension
explicite du contrat).

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.lut_manager_sim.test_contract -v
# Ran 26 tests in 0.005s — OK
```

Couverture : descripteur valide/normalisé, absence de champ `path`,
bibliothèque (register/get/list triée/remove, idempotence sans
écrasement, conflits id/empreinte, LUT inconnue), vérification
d'empreinte (contenu exact accepté, taille/contenu/type refusés),
aperçu (mélange à intensité 0 / 0,5 / 1, statistiques, sans sonde,
déterminisme, taille de sortie bornée), porte licence (propriétaire
en usage personnel accepté, commercial/redistribution refusés), et
chaque code de refus. Passe critique supplémentaire hors tests :
types adversariaux (identifiant liste/dict, `hash: null`, licence en
liste, ancres en objet, clé non-chaîne, fausse bibliothèque) — tous
refusés avec code stable, aucun crash brut ; capacité bibliothèque
vérifiée à 512 entrées (`library_full` à la 513e).

## Non vérifiés / limites

- Aucun branchement FilmCraft (`lut.import/list/remove`, lumetri
  input/look), aucun rendu, aucune capture avant/après : le contrat
  ne prouve ni l'import réel d'un `.cube`/`.3dl`, ni que le moteur
  applique la même intensité, ni que les ancres correspondent à la
  vraie LUT.
- Les ancres sont déclarées par l'appelant : rien ne prouve ici
  qu'elles décrivent le fichier dont l'empreinte est déclarée
  (à générer/vérifier au branchement).
- La cohérence licence est déclarative : le contrat refuse les
  incohérences internes, il ne vérifie pas la licence réelle du
  fichier source.
- Aucune exposition MCP (dernière étape, décision Nlox) : les
  lignes 60, 452-455 et 704 restent `codee_non_prouvee`.
- Aucun test sur appareil réel ni dans l'UI Quantum.

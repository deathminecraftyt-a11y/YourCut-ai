# Prototype pur — contrat de migration du projet JSON maître

Date : 2026-12-21. Zone exclusive de cette mission :
`yourcut/catalogue/projet_migration_sim/` (`sim.py`, `fixtures.py`,
`test_projet_migration_sim.py`, `__init__.py`, `__main__.py`) + ce
document. **Logique pure en mémoire : aucune écriture disque, aucun
réseau, aucun moteur Craft, aucun MCP, aucun commit/push.** Le
prototype simule le contrat du format maître JSON YourCut versionné
(temps rationnels, ids stables) ; il ne lit ni n'écrit aucun fichier
projet réel.

## 1. Contrat simulé

Versions de schéma chaînées, une étape à la fois, validation +
normalisation à chaque version traversée. Version courante : **3**.

| | v1 | v2 | v3 (courante) |
|---|---|---|---|
| Racine | `name`, `fps` (entier > 0) | `title`, `timebase` rationnelle | `title`, `settings.timebase` rationnelle |
| Piste | `id`, `label`, `clips` | idem v1 | `id`, `name`, `clips` |
| Clip | `id`, `source`, `start`, `duration` | `id`, `asset_id`, `start`, `duration` | `id`, `asset_id`, `range{start, duration}` |

Étapes : 1→2 renomme `name`→`title`, convertit `fps` en `timebase`
rationnelle exacte (`30` → `{"num":30,"den":1}`) et
`source`→`asset_id` ; 2→3 déplace `timebase` dans `settings`,
renomme `label`→`name` et regroupe `start`+`duration` en `range`.
Aucune valeur n'est inventée (pas de défaut ajouté) : chaque étape
est un renommage/regroupement, ce qui rend la perte détectable par
comparaison à un oracle écrit à la main.

Règles du contrat, toutes appliquées par refus explicite
(`MigrationRefused`, code stable, chemin structurel seulement —
aucune valeur ni clé brute du projet recopiée dans le message) :

- **Temps rationnels canoniques** : `{"num": int, "den": int}`
  exactement, `den > 0`, fraction réduite, `start >= 0`,
  `duration > 0`, `timebase > 0`. Refusés (`non_rational_time`) :
  flottant même entier (`2.0`, `29.97`), chaîne, booléen, clé
  manquante/en trop, dénominateur ≤ 0, fraction non réduite
  (`2/4`), entier > 63 bits. La timebase NTSC `30000/1001`, non
  exprimable par le `fps` entier v1, est la raison d'être de la v2.
- **Ids stables et uniques** : `project_id`, ids de pistes et de
  clips forment un seul espace — tout doublon, y compris
  clip = projet, est refusé (`duplicate_id`). Les ids traversent
  la chaîne inchangés, ordre des pistes/clips préservé.
  `asset_id`/`source` est une référence réutilisable, pas un id
  d'entité : sa répétition est légitime et testée comme telle.
- **Sans perte, inconnus préservés dans `extra`** : à chaque niveau
  (racine, piste, clip, plus `settings` et `range` en v3), tout
  champ inconnu est routé dans le `extra` de son niveau, fusionné
  avec un `extra` préexistant. Collision même clé / valeurs
  strictement différentes (égalité JSON stricte, `1 != True`) =
  refus `extra_collision`, jamais d'écrasement. Un homonyme du
  champ de destination (ex. `title` inconnu en v1) survit dans
  `extra.title` pendant que `name` devient `title`. Aucun `extra`
  vide n'est inventé ; un `extra: {}` préexistant est conservé.
  La normalisation s'applique aussi à la version courante : un
  projet v3 avec champ inconnu est normalisé une fois, puis
  idempotent (hash stable).
- **Version future refusée** (`future_version`) : source ou cible
  > 3, ainsi que versions non entières/booléennes/absentes.
  **Rétrogradation refusée** (`downgrade_refused`) : revenir en
  arrière passe par le rollback, pas par une migration inverse qui
  devrait deviner les valeurs d'origine.
- **Hash avant/après** : SHA-256 du JSON canonique (clés triées,
  séparateurs compacts, UTF-8, `allow_nan=False`), calculé sur le
  projet d'origine tel que fourni (avant normalisation) et sur le
  résultat.
- **Rollback exact par enveloppe** : `MigrationResult.envelope`
  porte le JSON canonique d'origine + `hash_before`/`hash_after`.
  `rollback(envelope, current)` restaure le dict d'origine
  (inconnus à leur place d'origine, hash restauré = `hash_before`)
  et refuse si l'enveloppe est altérée ou si `current` a été
  modifié depuis la migration (hash ≠ `hash_after`) — le rollback
  ne doit pas écraser des éditions postérieures. Depuis du texte
  (`migrate_text`), l'enveloppe garde aussi le texte verbatim :
  `rollback_text` restaure octet pour octet, espaces et ordre des
  clés compris. Le hash seul ne suffit pas au rollback exact :
  l'implémentation réelle devra conserver l'original quelque part
  (sauvegarde), l'enveloppe le rend explicite.
- **Entrée texte stricte** (`parse_project_json`) : clés JSON
  dupliquées refusées à tout niveau (y compris dans `extra`),
  constantes `NaN`/`Infinity` refusées, imbrication > 64 refusée
  sans crash. Valeurs non-JSON dans `extra` (set, tuple, clé int,
  flottant non fini, surrogate isolé) refusées aussi en entrée
  dict. L'entrée n'est jamais mutée.

Fixtures déterministes (`fixtures.py`) : projet v1 avec inconnus
aux trois niveaux + `extra` préexistants, projet v2 natif NTSC,
texte v1 à ordre de clés volontaire, et oracles v2/v3 **écrits à
la main** — les tests comparent la migration à ces oracles, pas à
sa propre sortie ; les hash sont recalculés indépendamment dans
les tests (hashlib + json).

## 2. Preuves exécutées (2026-12-21)

```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m yourcut.catalogue.projet_migration_sim
projet-migration-sim (prototype pur, 0 écriture)
versions 1 -> 3 steps=[(1, 2), (2, 3)]
hash_before=4242d0d73146fe7cd220876c3ce8d9ed4913c0f290d53aa5b10840870a471082
hash_after =2036ebde56b3816b833025b8c02087efa15911f42e5a8025b0e0f99bcf374531
rollback_exact=True hash_restored=4242d0d73146fe7cd220876c3ce8d9ed4913c0f290d53aa5b10840870a471082
refus future_version: code=future_version path=$.schema_version
refus duplicate_id: code=duplicate_id path=$.tracks[1].clips[0].id
refus non_rational_time: code=non_rational_time path=$.tracks[0].clips[0].duration

$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    yourcut.catalogue.projet_migration_sim.test_projet_migration_sim
Ran 41 tests in 0.026s — OK
```

Les 41 tests couvrent : chaîne 1→2→3 et 2→3 contre oracles
manuels, intermédiaire v2, ids/ordre/temps préservés, entrée non
mutée, déterminisme (deux runs, mêmes hash), idempotence v3 et
après normalisation d'inconnus v3 (racine/`settings`/`range`),
homonyme de destination préservé, `extra` vide conservé sans
`extra` inventé, hash avant/après recalculés indépendamment,
rollback dict exact + texte octet pour octet, refus de rollback
(projet modifié, enveloppe altérée, texte absent), et les refus
négatifs : version future (source et cible), rétrogradation,
versions invalides (0, -1, `True`, `2.0`, `"2"`, `None`, absente),
ids dupliqués (4 paires), 16 formes de temps non rationnels,
durée nulle, départ négatif, timebase non rationnelle v2/v3,
collisions `extra` (différente, identique acceptée, `1` contre
`True` refusée), schéma invalide (fps 0/flottant/booléen, pistes
non-liste, id absent/vide/à espaces, `extra` non-objet), valeurs
non-JSON, surrogate isolé, imbrication excessive dict et texte,
racine non-objet, clés dupliquées, `NaN`/`Infinity`, JSON
invalide, temps flottant dans le texte, clé hostile absente des
messages d'erreur.

Passe critique (critic-loop) après première version verte : deux
failles corrigées avec tests — clé utilisateur brute recopiée dans
les chemins d'erreur (injection de log / fuite de nom de champ,
retirée), fonction fixture inutilisée supprimée. Vérification
statique : aucun `open(`/socket/urllib/subprocess/eval/exec dans
le code du prototype (grep, code retour 1 = aucune occurrence).
Complexité linéaire en taille du projet par étape ; validation
répétée à chaque version traversée, assumée pour un prototype.

## 3. Non vérifié / hors périmètre

- **Formats Craft réels non vérifiés** : `.fcproj` (FilmCraft),
  `.ecproj` (EffectCraft), `.scraft` (SoundCraft) n'ont été ni lus
  ni comparés. Rien ne prouve que leurs schémas réels correspondent
  aux v1/v2/v3 simulées ici, ni comment un projet maître YourCut
  se projette sur ces trois formats (un fichier par Craft ?
  références croisées ? ids partagés ?). C'est le principal
  non-vérifié : le contrat ci-dessus est un contrat cible simulé,
  pas une description de l'existant.
- Aucune persistance : écriture atomique, sauvegarde de l'original
  pour le rollback réel, verrouillage concurrent, migration d'un
  fichier sur disque, récupération après crash — rien n'est exercé,
  par construction (0 écriture).
- Sémantique timeline non validée : chevauchements de clips, trous,
  ordre chronologique, bornes de trim/source, marqueurs, keyframes,
  effets, pistes désactivées — hors contrat simulé. Temps négatifs
  (pré-roll) refusés par hypothèse du prototype, à confirmer
  contre les usages Craft réels. Ids à l'intérieur de `extra`
  opaques, non contrôlés.
- Hash canonique : les flottants inconnus préservés dans `extra`
  sont sérialisés selon le `repr` Python ; l'équivalence
  inter-langages du hash (Rust/JS des Craft) n'est pas vérifiée.
  Les gardes (profondeur 64, rationnels 63 bits) sont des choix
  anti-abus du prototype, pas des limites produit validées.
- Aucune intégration : pas de branchement au catalogue 1320, aux
  moteurs, à l'UI ni au MCP (le MCP YourCut reste la dernière
  étape). Aucun commit/push effectué ; fichiers en `??` dans
  `git status` au moment de la livraison.

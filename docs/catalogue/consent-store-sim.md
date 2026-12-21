# Store persistant de consentement voix v3 — prototype simulé (tmp seulement)

Prototype pur, zone exclusive : `yourcut/catalogue/consent_store_sim/`
(`store.py`, `demo.py`, `test_store.py`, `__init__.py`) + ce document.
Aucun câblage produit, aucun MCP, aucune voix réelle, aucun audio,
aucun secret, aucun commit/push. Contexte lu en lecture seule :
`docs/catalogue/voice-consent-v3-sim.md` — le gate v3 est mémoire-seule,
un redémarrage y perd consentements **et révocations** (fail-open après
restart, limite explicite de ce prototype-là). Celui-ci simule la couche
de persistance qui comble ce trou, sans la brancher.

## Contrat simulé

- **Tmp seulement** : le chemin du fichier JSON doit résoudre (symlinks
  suivis) sous le répertoire temporaire système ; hors tmp, symlink
  tmp→hors tmp, ou répertoire = `StorePathRefused`. Garde
  anti-accident pour empêcher ce prototype de devenir un store produit,
  **pas** une frontière de sécurité (`TMPDIR` est respecté par
  `tempfile.gettempdir()`).
- **Liaison compte + voix + usages + expiration** : enregistrement
  `consent_id` + `qacct_…` + `voice_…` (opaque, factice) + usages
  fermés (`preview_internal`, `publication_noncommercial`,
  `publication_commercial`) + fenêtre `[granted_at, expires_at)`
  ≤ 366 jours. Mêmes codes de refus stables que le gate v3
  (`account_mismatch` = rejeu inter-comptes, `voice_mismatch`,
  `usage_not_covered_commercial`, `consent_expired` borne incluse,
  `consent_id_duplicate` même après révocation : un id ne ressuscite
  jamais).
- **Révocation immédiate et durable** : aucune donnée cachée en mémoire
  entre opérations — chaque appel relit le fichier sous verrou
  intra-processus partagé par chemin ; octroi et révocation sont
  persistés atomiquement (temporaire même répertoire `0o600`, fsync,
  `os.replace`, fsync du répertoire) **avant** acquittement. Une autre
  instance, ou une nouvelle instance après « redémarrage », refuse dès
  l'autorisation suivante (`consent_revoked`). L'autorisation ne reçoit
  ni audio ni texte et n'écrit jamais le fichier.
- **Commercial = step-up déclaré** : `publication_commercial` exige
  `step_up_declared is True` à l'octroi (sinon
  `commercial_requires_step_up_declared`), le champ est persisté et
  revérifié à l'autorisation ; un enregistrement commercial relu sans
  step-up est traité comme corruption. C'est une **déclaration simulée**,
  pas une preuve d'identité : aucune identité réelle n'est authentifiée
  ici (c'est le rôle du vérificateur injecté du gate v3 / du serveur
  Quantum, hors périmètre). Le compte de révocation est lui aussi
  seulement déclaré.
- **Fail-closed sur corruption** : JSON invalide, fichier vide, schéma
  inconnu (une v2 est refusée, pas de double schéma), checksum SHA-256
  à domaine séparé faux (ex. `revoked_at` effacé sans recalcul), champ
  inconnu dans un enregistrement (ex. `audio_ref` ajouté, même avec
  checksum recalculé), doublon d'id, fenêtre invalide → autorisation
  `store_corrupt` et octroi refusé **sans écraser** le fichier (écraser
  effacerait des révocations). Échec de persistance simulé =
  `store_persist_failed`, ancien état seul visible, store réutilisable.
- **Journal minimal persisté** : événements `granted`/`revoked`
  (scalaires : ids au format, horodatage). Les refus d'autorisation ne
  sont pas journalisés (pas d'écriture sur le chemin lecture).

## Preuves

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.consent_store_sim.test_store
# Ran 23 tests in 0.208s — OK
PYTHONDONTWRITEBYTECODE=1 python3 -m yourcut.catalogue.consent_store_sim.demo
# 10 étapes assertées OK (octroi, commercial non couvert, step-up
# déclaré refusé/accepté, révocation inter-instances, redémarrage,
# expiration à la borne, corruption fail-closed sans écrasement)
```

23 tests, dont les négatifs : chemin hors tmp et symlink sortant,
rejeu inter-comptes, voix différente, ids/usages/timestamps malformés,
fenêtre > 366 j et bornes, commercial sans step-up déclaré,
enregistrement commercial fabriqué sans step-up (checksum recalculé),
révocation immédiate inter-instances + après redémarrage, double
révocation, révocation par un autre compte, expiration à la borne,
autorisation sans écriture, corruption (garbage, vide, `revoked_at`
effacé, schéma v2, champ `audio_ref`), échec de persistance avec
rollback, 16 autorisations concurrentes après révocation toutes
refusées, 8 octrois concurrents sans perte.

Passe critique (critic-loop) après première version : révocation datée
avant l'octroi persistait un enregistrement invalide à la relecture
(`revoked_at < granted_at`) et brickait le store en `store_corrupt`
permanent — corrigé (`timestamp_before_grant`) + test de
non-régression. Angles vérifiés sans correction nécessaire : symlink
sortant, écrasement de fichier corrompu, résurrection d'id révoqué,
`step_up_declared=1` (int, pas bool) refusé, autorisation en lecture
seule.

## Limites / non vérifié (explicite)

- **Juridique non tranché** : valeur du consentement, RGPD (base
  légale, durée, effacement vs journal), âge/identité réelle du
  donneur, preuve opposable — à valider séparément avant tout usage
  réel. Le step-up « déclaré » n'a aucune valeur probante.
- **Pas une sécurité** : checksum sans secret (recalculable par un
  attaquant qui écrit le fichier ; seule la validation stricte des
  champs borne les fabrications), pas de chiffrement, pas de signature,
  compte/step-up déclarés non authentifiés, horloge injectée supposée
  fiable. Un vrai store exige authentification serveur, intégrité
  signée ou base de confiance, et révocation fraîche entre appareils.
- **Concurrence** : verrou intra-processus seulement ; multi-processus
  sur le même fichier = dernier écrivain gagne (l'écriture atomique
  évite les lectures tronquées, pas les pertes de mise à jour
  concurrentes). Journal et fichier croissent sans borne (pas de
  compaction/rétention simulées). fsync de répertoire et `0o600` :
  sémantique Unix, non vérifiés sous Windows/macOS.
- **Produit** : `engines/voice/` et le gate v3 non touchés, aucune
  synthèse, aucun clonage, aucune voix réelle ; intégration
  (re-vérification par chunk, empreinte audio de référence, migration
  v2→v3, alignement captions) reste à faire. MCP `yourcut.*` :
  dernière étape, non concernée ici.

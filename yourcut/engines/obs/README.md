# Moteur OBS — capture via obs-websocket v5

Client typé pour piloter OBS Studio (enregistrement local, direct,
scènes, états, événements), **bibliothèque standard Python seule** :
transport WebSocket RFC 6455 minimal intégré (`_ws.py`), aucune
dépendance à installer.

## Configuration

Dans OBS : *Outils → Paramètres du serveur WebSocket* → activer,
port `4455` par défaut, définir un mot de passe.

Le mot de passe passe **uniquement par l'environnement**, jamais par le
code, un argument ou un fichier versionné :

```bash
export YOURCUT_OBS_PASSWORD='…'   # valeur réelle hors dépôt, jamais commitée
export YOURCUT_OBS_HOST=127.0.0.1 # optionnel (défaut loopback)
export YOURCUT_OBS_PORT=4455      # optionnel
```

Voir `.env.example` (sans valeur). Le client lit la variable au moment
de l'identification, calcule la réponse hachée/salée du protocole v5,
puis oublie le secret : il n'est ni stocké, ni journalisé, ni présent
dans les erreurs ou le `repr`.

## Usage

```python
from yourcut.engines.obs import ObsClient, approve_record, approve_stream

with ObsClient.from_env() as obs:
    print(obs.version(), obs.record_status(), obs.scene_list())

    # Enregistrement : approbation explicite, à usage unique
    obs.start_record(approve_record("Nlox"))
    chemin = obs.stop_record()          # arrêt libre, sans approbation

    # Direct : approbation SÉPARÉE, obligatoire
    obs.start_stream(approve_stream("Nlox"))
    obs.stop_stream()                   # couper marche toujours

    for event in obs.poll_events(timeout_s=1.0):
        print(event.event_type, event.data)
```

## Règles de sécurité

- **Approbations séparées et non interchangeables** :
  `RecordApproval` pour enregistrer/reprendre, `StreamApproval` pour le
  direct. Sans approbation explicite du bon type, la requête n'est pas
  envoyée (`ObsApprovalRequired`). **Aucun direct ne démarre sans
  `approve_stream(...)`.** Chaque approbation est à usage unique et
  expire (120 s par défaut, 600 s max) : pas de rejeu.
- **Arrêts libres** : `stop_record`, `stop_stream`, `pause_record` ne
  demandent aucune approbation.
- **Surface fermée** : pas de requête libre ni de `Toggle*` (état
  ambigu) ; seules les méthodes typées existent.
- **Réseau borné** : loopback par défaut. Hôte distant :
  `allow_remote=True` requis, plus `use_tls=True` (wss) ou
  `allow_plaintext_remote=True` explicite — en ws clair, seul le mot de
  passe est protégé (haché), pas le reste du trafic.
- **Protocole validé** : handshake recalculé, trames serveur masquées /
  RSV / binaires refusées, taille de message bornée (1 Mio par défaut),
  réponses corrélées par `requestId`, erreurs typées à code stable sans
  recopie de valeurs sensibles.
- **Journal sobre** : hôte:port, type de requête/événement et auteur de
  l'approbation uniquement — jamais de payload ni d'authentification.

## Limites connues

- Client synchrone : un appel à la fois (verrou interne) ; `close()`
  attend la fin d'une requête en cours (bornée par `request_timeout_s`).
- Sous-ensemble capture : version, états, scènes, record/stream,
  événements. Pas de sources/filtres/transitions pour l'instant.
- **Non vérifié sur un vrai OBS** : prouvé contre un faux serveur
  obs-websocket v5 local (`tests/test_obs_client.py`) et des tests
  unitaires de protocole (`tests/test_obs_protocol.py`).

## Tests

```bash
python3 -m unittest discover -s yourcut/engines/obs/tests -v
```

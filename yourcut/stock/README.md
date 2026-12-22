# Stock libre sans clé — Openverse + Wikimedia (ressources §4)

Recherche et import d'assets gratuits **sans clé, sans achat**,
priorité §4.4 : Openverse (image/audio, CC0 par défaut) et Wikimedia
Commons (video/image/audio, licence **par fichier** lue dans
`extmetadata`). Pixabay reste **en pause** (décision Nlox
2026-12-15) ; Pexels : nouvelles clés en pause. Le catalogue typé
complet (§4.1 : licence, attribution, limites, plateformes, statut)
est dans `sources.py` (`python -m yourcut.stock sources`).

## Garde-fous licence (§4.3)

- CC0 / domaine public : libre, aucun crédit.
- CC BY : seulement avec `--allow-ccby`, crédit généré dans la preuve.
- CC BY-SA : refusée sans `--allow-sa` explicite.
- **NC / ND : toujours refusées.** Licence inconnue/GFDL/Restricted :
  refusée. Filtrage côté client même si l'API a déjà filtré, et
  **licence relue à la source avant tout téléchargement** (un asset
  passé NC entre recherche et import est refusé).
- Erreurs réseau/quota typées et honnêtes (429 Openverse, Commons
  saturé) : jamais un vide déguisé en succès.

## Preuve par asset (§4.2)

L'import dépose le fichier dans le registre confiné existant
(`yourcut.mcp.asset_import.deposit`) avec la preuve `rights` §2
(source, URL, auteur, licence exacte, crédit, date), persistée au
registre puis dans le bundle à l'enregistrement `yourcut.asset_import`
approuvé. Bloc crédits et dossier de preuve :
`python -m yourcut.stock credits --project-id <id>`.

## Usage

```bash
python -m yourcut.stock sources
python -m yourcut.stock search "ocean waves" --kind image --n 10
python -m yourcut.stock search "earth from space" --kind video
python -m yourcut.stock search "whoosh" --kind audio --allow-ccby
python -m yourcut.stock --root <bundles> import --source openverse \
    --source-id <id> --kind image --project-id <id>
python -m yourcut.stock --root <bundles> import --source wikimedia \
    --source-id "File:Earth.webm" --kind video --project-id <id>
python -m yourcut.stock --root <bundles> credits --project-id <id>
```

Reste à brancher (hors périmètre, fichiers en cours chez d'autres
agents) : sous-commande `stock` dans `yourcut/cli/main.py` et outils
MCP `yourcut.stock_search` / `yourcut.stock_import` au registre gelé.

## Section Effets sonores (SFX) — sources auditées seulement

`yourcut/stock/sfx.py` + vue PWA « Sons » (`#sfx`,
`sfx-catalogue.json` miroir exact du catalogue backend, parité
testée). **Seule source connectable en direct = Freesound CC0 via
Openverse** (sans clé, `source=freesound`, CC0/domaine public par
défaut, CC BY seulement avec `--allow-ccby` et crédit généré ;
provenance et licence relues par asset avant téléchargement,
NC/ND/SA/Restricted/inconnue toujours refusés, aucun `allow_sa`
dans cette section). L'API Freesound directe n'est pas branchée
(clé + conditions API non-commerciales).

Verdicts des audits SFX du 2026-12-22, consignés au catalogue
(backend + UI, tous non connectables en direct) :

- **SoundKit CC0** (dépôt `soundza/soundkit`) : sélection à
  embarquer fichier par fichier, preuve complète par fichier
  exigée (`validate_soundkit_proof` : fichier, source, URL, commit
  épinglé, licence CC0-1.0 exacte, auteur, date, SHA-256) ; aucun
  script tiers exécuté. **Aucun fichier embarqué dans ce lot** : le
  contenu récupéré n'a pas passé le contrôle de sécurité
  d'exécution, rien n'en a été copié.
- **Packs optionnels au catalogue** (non embarqués) : Wyzowl SFX
  Kit (320 sons CC0), Kenney UI Audio (CC0), plinkfx (sons CC0,
  code MIT), Meta Oculus Audio Pack (CC BY 4.0, opt-in avec
  crédit).
- **Moteurs** : Mirli (ex-Soundbox) externe optionnel seulement,
  allowlist de modèles commerciaux, NC bloqués ; OpenShot (GPL)
  moteur séparé, jamais lié.
- **BYOK, pas le cœur, aucun achat** : Lots of Sounds (API
  payante), API Soundza (clé BYOK, jamais bundlée ; licence
  Soundza ≠ CC0 du dépôt).
- **Refusés** : `arnofaure/free-sfx` (licence contradictoire
  anti-vente, zip mort), MaterialFoundry (licences par fichier
  non garanties), `fiehrfly` et `muses` (non identifiés). Topics
  GitHub : découverte seulement.
- Restent **à auditer** : Wikimedia audio, Mixkit, Videvo,
  bibliothèque YouTube, Uppbeat, LaSonothèque, ElevenLabs SFX,
  Voicy ; Pixabay en pause.

Preuve par asset : même dépôt confiné (hash SHA-256, `rights`
source/URL/auteur/licence/crédit/date).

```bash
python -m yourcut.stock sfx sources
python -m yourcut.stock sfx search "deep whoosh"
python -m yourcut.stock --root <bundles> sfx import \
    --source-id <id-openverse> --project-id <id>
```

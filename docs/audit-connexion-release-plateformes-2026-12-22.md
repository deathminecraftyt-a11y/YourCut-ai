# Audit connexion Quantum / release / plateformes — 2026-12-22

Zone exclusive audit, aucun commit/push/publication/déploiement/achat/
secret. HEAD local au début de l'audit : `c06e837` (+ arbre multi-agents
en dérive, non compté comme livré). Preuves revérifiées ce jour, pas
recopiées des rapports du 2026-12-21.

## P0-1 — Connexion réelle impossible : le serveur ne parle pas encore YourCut

Preuve live (2026-12-22 ~00:42 CET, requêtes publiques sans secret) :

- `GET https://quantum-mcp-nlox.vercel.app/.well-known/oauth-authorization-server`
  → 200, `scopes_supported` = hub/releases/chat/wiki/search/ecosystem
  read+write (ecosystem read seul) + `quantum:full`.
  **Aucun `quantum:yourcut:read/write`.**
- `GET https://quantum-mcp-nlox.vercel.app/whoami` → **404**
  `{"error":"not_found"}`.
- Côté client, tout est pourtant codé et fail-closed :
  `yourcut/connexion/client_natif.py` (PKCE S256, loopback 127.0.0.1,
  échange `/token`, `whoami` Bearer gardien — seule sa réponse
  `authenticated is True` connecte, révocation effacement local
  immédiat puis `POST /revoke`), `coffre_os.py` (Keychain /
  Credential Manager / Secret Service, aucun repli fichier/env),
  `accueil.py` (issuer épinglé, scope défaut `quantum:yourcut:read`).
  Tests revérifiés : `python3 -m unittest discover -s
  yourcut/connexion/tests` → **95 tests OK**.
- Mais : (a) aucun `client_id` officiel pré-enregistré — natif via
  config locale `YOURCUT_OAUTH_CLIENT_ID` seulement, web
  `clientId: null` (`yourcut/web/app.js:130`) ; (b) le client n'est
  **branché nulle part** dans le produit : `connecter_via_navigateur`
  n'est appelé que par ses tests (grep `yourcut/` + `craft/`) ;
  (c) les coffres OS réels n'ont jamais été exercés sur
  Windows/macOS/Linux réels (backends injectés en test).

Donc M-03/M-04 de `MANQUANTS-PRIORISES.md` restent ouverts, mais la
cause a changé : ce n'est plus « aucun code » (le verdict de
`docs/connexion-quantum.md` est périmé), c'est **serveur absent +
client non câblé + client officiel non enregistré**. Ordre de
fermeture : (1) serveur quantum-mcp : scopes `quantum:yourcut:*`,
`/whoami` authentifié `{authenticated, role}`, client officiel
pré-enregistré (redirect loopback exact), rotation/TTL refresh et
révocation prouvés là-bas ; (2) câbler le client dans l'UI native/web
avec le `client_id` officiel ; (3) flux complet réel sur les 3 OS +
révocation depuis la page compte. Rappel décision Nlox : déploiement
`yourcut.*` dans le MCP **en toute dernière étape** — ne pas avancer
(1) sans son feu vert.

Relais (flux C) : même état, honnête dans le code
(`relay_service.py` : aucun outil `yourcut.*` live, appairage réel
échouera côté serveur). Reste le point P2-6 de
`connexion-quantum.md` : `YOURCUT_MCP_BASE` repointable
(`relay.py:89`) et docstring « token appareil lu depuis
l'environnement » (`relay.py:9`) alors que `relay_service` passe par
le coffre — à aligner avant build livrée.

## P0-2 — Release v0.1.0-test : assets réels, notes publiques fausses

Preuve live (API GitHub publique, 2026-12-22) :

- Pré-release `v0.1.0-test` publiée (2026-12-21T02:23:42Z), 5 assets :
  Linux tar.gz 279 625 707 o, macOS DMG 339 792 447 o, Windows MSI
  77 766 656 o, `yourcut-shorts-phase0.mp4`, `SHA256SUMS`.
- **SHA cohérents partout** : digest GitHub de chaque asset =
  ligne du `SHA256SUMS` publié = empreinte dans
  `docs/release-notes-v0.1.0-test.md` (Linux `99f7d0c3…`, macOS
  `92fb07fd…`, Windows `be6c185e…`, mp4 `9d409f32…`).
- **Mais le corps public de la release est encore le modèle brut**
  `docs/release-test-notes.md` : « Statut : préparation, rien n'est
  publié », `<version>`, `<sha complet>`, `<URL du run>`… alors que
  les assets sont téléchargeables. C'est exactement le défaut que
  `scripts/release-notes.py` empêche côté génération
  (`test-release-notes.sh` : 15 contrôles OK revérifiés ;
  `--check docs/release-notes-v0.1.0-test.md` : OK).
- Correction prête, **non publiée par cet audit** (publication =
  décision séparée) : remplacer le corps GitHub par
  `docs/release-notes-v0.1.0-test.md`. Restent non prouvés (déjà dits
  dans ces notes) : commit/run d'origine Linux+macOS, installation/
  lancement réels MSI/DMG/tarball, signatures/notarisation absentes
  (alpha non signée assumée, avertissements SmartScreen/Gatekeeper
  présents).

## P1 — Plateformes, clips et funk : presets prêts, droits non gardés

- Presets d'export YouTube/Shorts/TikTok/Reels codés
  (`yourcut/export/presets.py`) ; publication = plan approuvé lié au
  hash exact, publisher injecté, absent = refus
  (`yourcut/export/publish.py`) — **aucun connecteur plateforme
  branché**, aucun envoi réel prouvé (audit étape 10, toujours vrai).
- Droits des médias : `asset_import` ne fait que recopier un champ
  `licence` optionnel (`yourcut/mcp/asset_import.py:371`,
  `rights: {}` si absent). Aucune garde ne bloque un clip/funk sans
  provenance prouvée avant export/publication, aucun champ
  source/licence obligatoire, aucune déclaration contenu synthétique
  portée par le plan de publication (seulement une note manuelle dans
  `docs/shorts-test.md`).
- Règle déjà décidée (mémoire Nlox, edit Gojo) : Muse ne télécharge
  pas de scene packs/clips protégés, Nlox fournit clips + funk, test
  local privé seulement. Pour un Short **public/monétisé**, il manque
  donc, par ordre : (1) provenance/licence obligatoire par asset
  (source, licence, usage commercial oui/non) refusant la publication
  si inconnue ; (2) avertissement Content ID / bibliothèque audio de
  la plateforme dans le plan approuvé ; (3) déclaration synthétique
  dans le plan. Aucun de ces points n'est un achat ni un secret.

## Non vérifié par cet audit

- Serveur quantum-mcp (autre dépôt) : TTL code/refresh, rotation,
  rate-limits, page appareils — seulement l'absence live ci-dessus
  est prouvée.
- Installeurs : contenu interne (bundle licences par OS), installation
  réelle, GUI lancée — non extraits/non installés ici.
- Coffres OS réels, flux OAuth complet, révocation serveur : impossibles
  tant que P0-1 (1) n'existe pas.
- Vérifié après coup : `python3 packaging/validate.py` → OK (identité,
  modules, bundle licence déclaré dans tous les installeurs — présence
  dans les artefacts réels non extraite) ; workflow
  `release-test.yml` = `workflow_dispatch` manuel, `permissions:
  contents: read`, artefacts Actions éphémères (7/14 jours), il ne
  publie aucune release — la pré-release publique a donc été assemblée
  à la main, d'où le corps modèle resté en place (P0-2).
  `craft/filmcraft/.../quantum_account.rs` ne fait que référencer le
  client Python en commentaire : toujours aucun câblage produit.

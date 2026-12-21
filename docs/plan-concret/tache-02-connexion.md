# Tâche 2/13 — Connexion compte Quantum (checkpoint 2026-12-21)

Zone exclusive respectée : `yourcut/connexion/`, connexion de
`yourcut/web/`, `docs/connexion*`, ce checkpoint. Aucun commit/push.
Travail des autres agents préservé (arbre déjà modifié à l'arrivée).

## Fait (cette tâche)

- **Client natif réel** `yourcut/connexion/client_natif.py` (nouveau) :
  chaîne complète OAuth 2.1 + PKCE S256 — intention accueil →
  navigateur **système** (URL `/authorize` de l'issuer épinglé
  seulement) → retour **loopback éphémère `127.0.0.1`** (chemin
  exact, page minimale sans ressource externe ni code réaffiché,
  `no-store`/`Referrer-Policy: no-referrer`/CSP `default-src 'none'`,
  aucun log du code) → échange `/token` (HTTPS épinglé,
  redirections refusées, réponses bornées 64 Kio, `Bearer` exigé,
  expiration 0 < x ≤ 86 400 s, tokens bornés, **scopes accordés ⊆
  demandés sinon refus en bloc**) → **`whoami` authentifié gardien**
  → révocation `POST /revoke` (refresh puis access) avec
  **effacement local immédiat** et résultat honnête
  `serveur_confirme`. Tokens **mémoire seule** (repr expurgée,
  jamais persistés/journalisés/en variable d'environnement).
  `AccueilNatif.abandonner_flux()` ajouté : tout échec échange/
  whoami abandonne le flux et reste `NON_CONNECTE`.
- **Whoami fail-closed** : 200 + `authenticated is True` seulement
  crée la session ; échec réseau, non-200, JSON mal formé,
  `authenticated` non booléen = pas de session, tokens révoqués au
  mieux puis effacés. **Rôle admin seulement** depuis ce payload
  serveur (`role == "admin"` exact) ; rôle dans `/token`, e-mail
  local, fichier restauré : ignorés (testé natif + web).
- **Web** (`yourcut/web/app.js`) : corrigé le trou « connecté avant
  whoami » — session **provisoire** invisible pour l'UI tant que
  whoami n'a pas confirmé ; échec whoami = aucune session +
  révocation au mieux des tokens provisoires. Ajoutés
  `resolveWhoami()` et `validateTokenResponse()` (Bearer,
  expiration/scopes bornés, scope en plus = refus),
  `buildAuthorizeUrl()` durci (issuer épinglé, scopes connus
  seulement), retour OAuth validé (verifier/scopes/âge du pending),
  révocation : effacement local **avant** les appels `/revoke`.
  Écrans accueil/connexion existants conservés (style Quantum bleu
  royal translucide déjà en place, focus visible, reduced-motion).
- **E-mail admin codé en dur retiré** : déjà absent du code à
  l'arrivée ; retiré aussi de `docs/connexion/accueil-natif.md`
  (§3/§5 réécrits). Scan zone : aucun e-mail réel
  (gmail/outlook/hotmail/yahoo), aucun champ mot de passe.
  Pré-remplissage = config locale seulement
  (`YOURCUT_PREFILL_EMAIL` / `localStorage` de l'appareil), vide
  par défaut, sans privilège. Aucun mot de passe dans l'app.
- Exports `yourcut/connexion/__init__.py`, README connexion à jour.
  Deux tests marqueurs périmés mis à jour sans affaiblir
  (module réseau unique épinglé ; whoami gardien web).

## Preuves locales (2026-12-21, aucune CI)

```sh
python3 -m unittest discover -s yourcut/connexion/tests
# Ran 79 tests — OK (dont 10 nouveaux test_client_natif :
# flux complet factice bout en bout, whoami refusé/panne/mal formé,
# scopes en plus, state/iss faux sans appel, révocation serveur et
# hors-ligne, loopback réel 127.0.0.1 sans fuite du code)
node --test yourcut/web/tests/test_app_js.mjs \
            yourcut/web/tests/test_service_worker.mjs
# 33 tests — pass 33 (dont whoami gardien, validateTokenResponse,
# issuer épinglé)
python3 -m unittest yourcut.web.tests.test_web
# Ran 34 tests — OK
grep e-mails réels + type=password sur la zone  # aucun résultat
```

## Non vérifié / blocages

- **Client pré-enregistré côté Quantum absent** : natif sans
  `YOURCUT_OAUTH_CLIENT_ID` (config locale) et web `clientId: null`
  = refus fermé, aucun appel réseau. Enregistrement du client
  officiel (pas de DCR libre usurpable) = décision/étape serveur,
  hors zone ; scope `quantum:yourcut:*` pas encore live (MCP en
  toute dernière étape, tâche 12).
- **Endpoint `/whoami` réel non prouvé** : existence, payload exact
  (`authenticated`/`email`/`role`), CORS web, TTL/rotation des
  refresh tokens, rate-limits `/token`/`/revoke` : côté serveur
  `quantum-mcp`, hors dépôt. Aucun test live fait (pas de client).
- **Coffre OS non branché** (Keychain/Credential Manager/Secret
  Service/Keystore) : refresh token mémoire seule, reconnexion à
  chaque lancement — choix fail-closed documenté, pas un oubli.
- **Écrans natifs Rust `craft/`** hors zone : panneau compte
  FilmCraft à brancher sur ce contrat (whoami gardien, aucun
  e-mail livré) par l'équipe craft ; non touché ici.
- Rendu visuel/captures 390/1280 clair/sombre non refaits dans
  cette tâche (captures existantes `docs/connexion/captures/`,
  aucun changement CSS/HTML ici).

## Reste

1. Enregistrer le client officiel YourCut (natif + web) côté
   Quantum, poser les identifiants (config locale natif /
   `clientId` web), prouver le flux live bout en bout.
2. Confirmer le contrat `/whoami` serveur ; adapter si le payload
   diffère (un seul endroit par client).
3. Coffre OS par plateforme + rotation refresh prouvée serveur.
4. Portage écrans `craft/` sur ce contrat, captures finales.

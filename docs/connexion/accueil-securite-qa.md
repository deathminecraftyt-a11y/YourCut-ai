# Accueil YourCut — sécurité et QA (agent 3)

> Zone exclusive : ce fichier + `yourcut/connexion/tests/test_accueil_securite.py`.
> Aucun commit, `craft/` et `yourcut/web/` non touchés (lecture seule pour
> les scans statiques). Méthode : skill `vibe-coding-security-audit`
> (preuves dans le vrai code, jamais « sécurisé » en bloc).
> Audit du **2026-12-21 ~13:56–14:05 CET**, arbre en cours de modification
> par les agents 1/2 : `yourcut/connexion/accueil.py` et
> `docs/connexion/accueil-natif.md` sont arrivés pendant l'audit et ont été
> audités dans leur état de 13:00 CET. À re-vérifier après intégration.
> Docs sœurs : `accueil-natif.md` (agent 2), `interface.md`, `systeme.md`,
> `securite-qa.md`, `docs/connexion-quantum.md` (audit OAuth §4/§8).
> Contrainte Nlox 2026-12-21 14:04 : plus de minutes GitHub Actions ce
> mois-ci — **exécution locale seulement, aucun workflow GitHub Actions,
> preuves locales uniquement** ; push sur `main` seulement quand tout est
> parfait (décision parent/Nlox, aucun commit dans ce lot QA).

## Verdict honnête

Le modèle d'accueil (`accueil.py`) tient les règles demandées : aucun mot
de passe, e-mail pré-rempli sans privilège, admin seulement sur
`role == "admin"` confirmé par le payload serveur `whoami`, « continuer
sans compte » local sans envoi, aucun secret, domaine d'auth unique
affiché. **Deux écarts bloquent une annonce « connexion accueil
fonctionnelle »** (tests `expectedFailure` dans la suite QA, §Tests) :

1. **PKCE absent de l'accueil natif** : `demarrer_connexion()` ne produit
   qu'une intention `{ouvrir_navigateur_systeme, url, login_hint}` — pas de
   `code_challenge` S256, pas de `state`, pas de `redirect_uri`, pas de
   `client_id`/scopes, et `URL_AUTH` vise `…/mcp` (la ressource MCP), pas
   `…/authorize`. Le vrai flux OAuth 2.1 + PKCE navigateur système reste à
   construire côté appelant natif (le web, lui, l'implémente : §Vérifications
   n°4). Ouvrir `/mcp` dans un navigateur n'est pas une connexion prouvée.
2. **`confirmer_whoami()` n'est pas lié au flux** : depuis `INCONNU`, sans
   `demarrer_connexion()` ni retour OAuth, un payload
   `{authenticated: true, role: "admin"}` passe `CONNECTE` + admin (prouvé
   par exécution). Le modèle fait confiance au payload reçu : la sécurité
   repose entièrement sur l'appelant, qui doit ne passer que la réponse
   TLS authentifiée du domaine épinglé, liée au jeton du coffre OS et au
   flux en attente — jamais un payload venu d'un deep link, d'un fichier,
   d'une IA ou d'un paramètre. Défense en profondeur demandée : refuser
   `whoami` hors état `NON_CONNECTE` + attente/retour.

## Vérifications demandées — preuves

| # | Exigence | État | Preuve |
|---|---|---|---|
| 1 | Aucun mot de passe app | ✅ | `accueil.py` : aucun champ mot de passe/code/jeton, `vue_accueil()` sans clé `password/token/code/role` (test QA), texte « YourCut ne vous demandera jamais votre mot de passe ». `modele.py` : `Compte` = `{id, nom_affiche}` seulement, clés `password/mot_de_passe/token/secret` refusées en sérialisation. Web : aucun `type="password"` ni `autocomplete=current/new-password` dans `index.html` (scan statique, test QA). Persistance accueil : clés `password/token/role/est_admin/connecte` interdites, fichier trafiqué → `INCONNU`. |
| 2 | E-mail admin pré-rempli sans privilège local | ✅ modèle, ⚠️ vie privée | `EMAIL_SUGGERE` pré-rempli, `email_modifiable: True`, normalisé/validé, part seulement en `login_hint`. Tests agent 2 + QA : e-mail suggéré + rôle serveur `user` = non-admin ; admin confirmé pour un **autre** e-mail = admin (le rôle vient du serveur, pas de l'adresse) ; aucun scope `admin` dans le registre, demander `admin:*` refusé en bloc, backend renvoyant `admin:tout` non demandé = confirmation refusée sans accès ; état restauré avec `role/email/is_admin` refusé. ⚠️ L'adresse est **codée en dur et livrée à tous les utilisateurs** : chaque installation pré-remplit l'e-mail de l'admin (cible de phishing, confusion si l'utilisateur clique sans corriger, `login_hint` envoyé au domaine d'auth). Recommandation §Risques P1. |
| 3 | Rôle admin seulement confirmation serveur | ✅ modèle, ❌ liaison flux | `est_admin` dérivé, jamais stocké : `CONNECTE` **et** `role_serveur == "admin"` exact (casse comprise ; `Admin`/`superadmin`/absent/non-chaîne = non-admin, testé). `authenticated` doit être le booléen `True` (`"true"` refusé). Retour OAuth seul ne connecte pas. Persistance sans rôle, restauration `compte` → `NON_CONNECTE`, re-`whoami` exigé. ❌ Écart n°2 du verdict : `whoami` accepté sans flux en attente ; construction directe du dataclass (`AccueilNatif(etat=CONNECTE, role_serveur="admin")`) contourne aussi les transitions — acceptable en Python local seulement si aucun code ne construit l'état depuis une entrée non fiable. ⚠️ Le vrai `whoami` serveur (champ `role`) n'existe pas encore côté Quantum (`accueil-natif.md` §4) : contrat à confirmer, et le serveur doit re-vérifier le rôle à **chaque** requête admin, l'affichage local `est_admin` ne prouve rien. |
| 4 | OAuth PKCE navigateur système | ⚠️ web ✅, accueil natif ❌ | Web (`app.js`, lecture seule) : PKCE S256 (`code_challenge_method: "S256"`, jamais `plain`), `state` 256 bits, `iss` validé fail-closed, callback purgé avant échange, tokens mémoire seule, `clientId: null` → bouton désactivé, aucun appel réseau. Accueil natif : intention `ouvrir_navigateur_systeme` seulement, **sans PKCE/state/redirect** et URL `/mcp` (écart n°1). Navigateur système vs WebView : le modèle l'exige en intention, l'appelant natif (Rust) doit le prouver — non vérifié ici, `craft/` hors zone. |
| 5 | Continuer sans compte local sans envoi | ✅ modèle | `continuer_sans_compte()` → `LOCAL_SANS_COMPTE`, écran masqué, `est_admin` faux, persistance `{schema, choix: "local", email_prefill}` en 0600 atomique. Le package `yourcut/connexion/*.py` n'importe aucun module réseau (scan AST : pas de `socket/urllib/http/requests/subprocess`…, test QA) ; consultation déconnectée prouvée backend en panne, aucun scope accordé. ⚠️ `email_prefill` reste persisté même en mode local (donnée personnelle sur disque, 0600) ; « sans envoi » du reste de l'app (télémétrie, mises à jour) hors périmètre, à prouver dans les apps natives. Depuis `local`, démarrer une connexion puis annuler fait perdre le choix local (retour écran bloquant `NON_CONNECTE`) : gêne UX, pas une faille. |
| 6 | Aucun secret code | ✅ scan | Motifs `sk-`, `ghp_`, `github_pat_`, `AKIA`, clé privée PEM, `xox[bap]-`, `client_secret=…` : rien dans `yourcut/connexion/*.py`, `yourcut/web/index.html`, `app.js` (test QA). `.gitignore` couvre `.env*`, `*.pem/*.key/*.token`, `credentials.json`. Un seul e-mail littéral dans le package : `EMAIL_SUGGERE` (test QA verrouillant l'unicité). Historique Git non scanné par gitleaks (déjà signalé dans `securite-qa.md`). |
| 7 | Anti-phishing domaine auth Quantum unique | ✅ modèle/web, ⚠️ appelant | Un seul hôte `*.vercel.app` dans web + accueil : `quantum-mcp-nlox.vercel.app`, en HTTPS, codé en dur (pas de paramètre/réglage qui re-pointe), domaine affiché avant ouverture (`domaine_auth`, texte de connexion, page web). `login_hint` ne part que vers cette intention. ⚠️ Points d'attention appelant : encoder `login_hint` en paramètre de l'URL épinglée (jamais d'URL fournie par l'extérieur), ne pas accepter de deep link de retour sans `state`, et le message d'échec « Ouvrez cette adresse vous-même » apprend à taper une URL d'auth à la main — garder l'adresse exacte affichée, ne jamais la raccourcir. `buildAuthorizeUrl` (web) accepte un `issuer` en paramètre : l'appelant passe la constante, mais épingler dans la fonction serait plus sûr. |

## Tests exécutés (2026-12-21, CET)

```text
python3 -m unittest yourcut.connexion.tests.test_accueil_securite \
  yourcut.connexion.tests.test_accueil \
  yourcut.connexion.tests.test_connexion
→ 63 tests, OK (expected failures=2)   # les 2 écarts bloquants du verdict

python3 yourcut/web/tests/test_web.py        → 30 tests, OK
node --test yourcut/web/tests/test_app_js.mjs → 14 tests, OK
```

Nouveau fichier QA (zone agent 3, aucun test existant modifié) :
`yourcut/connexion/tests/test_accueil_securite.py` — 21 tests, aucun
réseau, aucun secret réel : mot de passe absent (modèle/vue/web),
e-mail admin sans privilège (registre, demande, backend, restauration,
compte nommé admin), local sans envoi (backend en panne, scan AST des
imports), PKCE/domaine unique (scans statiques web), scan secrets,
cas adversariaux accueil. Les 2 tests `BLOQUANT_*` sont en
`expectedFailure` : suite verte aujourd'hui, succès inattendu (donc
rouge) dès que l'écart est corrigé — retirer alors le décorateur.

Note de convergence : le conflit signalé par l'agent 2
(`accueil-natif.md` §3/§7, test « aucun e-mail en dur » rouge) est résolu
côté QA par l'exception ciblée (option a) : un seul e-mail littéral
autorisé, `EMAIL_SUGGERE`, sans condition de privilège associée. Le
risque vie privée de l'adresse livrée à tous reste ouvert (P1 ci-dessous),
il n'est pas « corrigé » par le test.

## Risques classés

### P0 — bloquent l'annonce « connexion accueil fonctionnelle »

1. **Vrai flux OAuth 2.1 + PKCE S256 navigateur système côté natif** :
   `/authorize` (pas `/mcp`), client pré-enregistré, `state` ≥128 bits,
   redirect loopback (bureau) / liens HTTPS revendiqués (mobile),
   échange avec `code_verifier`, jetons au coffre OS, puis `whoami`.
   Preuve exigée : connexion réelle bout en bout, captures, retour
   falsifié (`state`/`iss`/code rejoué) refusé.
2. **Lier `confirmer_whoami()` au flux et à la source** : refuser hors
   attente/retour, ne passer que la réponse TLS du domaine épinglé liée
   au jeton coffre ; re-`whoami` mal formé après une session admin ne
   doit pas laisser l'ancien rôle en place (prouvé : e-mail invalide →
   exception, `est_admin` reste vrai). Idem construction directe du
   dataclass depuis une entrée non fiable : interdite par convention
   documentée ou fabrique fermée.
3. **Contrat serveur `whoami` + rôle** : champ `role` réel côté Quantum,
   rôle re-vérifié serveur à chaque action admin (point 9 du skill),
   révocation/session expirée → accueil re-bloqué ou local proposé.

### P1 — à fermer avant diffusion large

4. **E-mail suggéré livré à tous** : préférer défaut vide dans le binaire
   public + suggestion injectée sur l'appareil de Nlox (ou e-mail
   mémorisé après première connexion réussie). Si conservé tel quel :
   décision explicite de Nlox, adresse modifiable bien visible, jamais
   envoyée ailleurs qu'en `login_hint` au domaine épinglé.
5. **Affichage du compte** : ne pas afficher l'e-mail complet si un nom
   existe (masquer, cf. `connexion-quantum/01-ecrans-parcours.md`),
   badge admin = information locale seulement.
6. **Persistance** : `os.fchmod` n'existe pas sous Windows (crash
   possible de `enregistrer_choix`), dossier parent créé sans mode
   restreint, `email_prefill` persisté en mode local — à trancher.
   Tester sur les 3 OS réels.
7. Web : `filterGrantedScopes(data.scope || pending.scopes…)` affiche
   les scopes **demandés** si le serveur n'en renvoie pas — afficher
   « aucun » plutôt que sur-déclarer ; `iss` absent accepté par
   `validateCallback` (exiger quand le serveur l'émet).

### P2 — durcissement

8. gitleaks sur l'historique Git avant ouverture publique ; rate-limit
   serveur `/authorize`/`/token`/`whoami` ; headers/HSTS de la page
   d'auth (hors dépôt, repo `quantum-mcp`).
9. Choix local perdu après connexion annulée depuis `local` ; message
   d'échec navigateur sans incitation à taper l'URL à la main.
10. Expiration de session en cours d'usage : repasser `NON_CONNECTE`
    sans perdre le travail local, jamais de rôle admin périmé affiché.

## Points du skill (27) — périmètre accueil

| # | Point | État |
|---|---|---|
| 1-2 | Clés hors code client, `.env` non versionné | ✅ scan motifs + `.gitignore` |
| 3 | Historique scanné | ⚠️ motifs seulement, gitleaks à faire |
| 4 | Secrets en logs/erreurs/réponses | ✅ modèle sans secret ; ⚠️ appelant natif non audité |
| 5 | Sessions/tokens, expiration, déconnexion | ⚠️ jeton coffre + expiration non branchés à l'accueil ; déconnexion locale ✅ |
| 6-8 | Mots de passe, inscriptions, reset | — portés par le compte Quantum, aucun mot de passe YourCut ✅ |
| 9-10 | Admin serveur, IDOR | ⚠️ rôle local dérivé du serveur ✅, re-vérification serveur et IDOR non vérifiables ici |
| 11-16 | BDD, injections, XSS, uploads, CSRF | ✅ entrées validées/strictes ; CSRF login = `state` web ✅, natif ❌ (P0-1) |
| 17 | HTTPS partout | ✅ domaine épinglé HTTPS ; HSTS ⚠️ serveur |
| 18-20 | Headers, CORS, rate-limit | ⚠️ côté serveur `quantum-mcp`, non vérifiable ici |
| 21 | Erreurs génériques | ✅ messages FR sans secret ni traceback |
| 22 | Dépendances | ✅ stdlib seulement côté accueil |
| 23-25 | Paiements/quotas | — sans objet |
| 26 | Données minimales, suppression | ⚠️ e-mail pré-rempli livré à tous + persisté en local (P1-4/6) |
| 27 | Mentions/consentement | ⚠️ textes prêts, non relus par Nlox |

## Checklist bloquante avant branchement natif (agents 1/2, craft)

- [ ] Flux OAuth PKCE complet prouvé (P0-1), navigateur système réel sur
      Montage/Effets/Audio, aucune WebView, domaine affiché avant ouverture.
- [ ] `whoami` lié au flux + source TLS épinglée + jeton coffre (P0-2),
      tests `BLOQUANT_*` passés en tests normaux verts.
- [ ] Serveur : `whoami.role` réel, admin re-vérifié par requête,
      session expirée/révoquée testée (P0-3).
- [ ] Décision Nlox sur l'e-mail suggéré en dur (P1-4) avant diffusion.
- [ ] « Continuer sans compte » sur appareil réel : aucun envoi réseau
      observé (proxy/journal), projets locaux utilisables, reconnexion
      possible ensuite sans perte.
- [ ] Captures accueil clair/sombre, 390 px et bureau, focus/hover,
      appareil réel de Nlox.

## Non vérifié (explicite)

- Aucun écran natif Montage/Effets/Audio (accroches seulement,
  `craft/` hors zone, non audité ici), aucun appareil réel.
- Aucune connexion réelle : client OAuth non pré-enregistré, `whoami`
  serveur + champ `role` inexistants dans ce dépôt, PKCE natif absent.
- Comportement de la page d'auth déployée (headers, rate-limit,
  consentement réel) : hors dépôt.
- Historique Git par gitleaks ; builds Windows/macOS de la persistance.

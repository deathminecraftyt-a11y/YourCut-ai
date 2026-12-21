# Connexion — prototype « contrat révocation + appairage QR »

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/connexion_revocation_sim/` (code + tests, logique
pure stdlib). Lecture seule en amont : `docs/connexion/systeme.md`
(un seul MCP/compte/auth, code 10 min dans le patch préparé,
révocation serveur absente §5-6, `plan_apply` distant refusé sans
pont d'approbation) et `docs/catalogue/synthese-p0-p1.md` (connexion :
transport réel, coffre OS, signature d'appareil et QR réel restent à
brancher). Aucun commit/push/déploiement, aucun réseau, aucun secret.

## Nature honnête du livrable

Un **contrat simulé en mémoire**, pas un branchement : le serveur
Quantum réel n'émet ni ce code, ni cette révocation aujourd'hui
(`yourcut.*` non déployé, déploiement en toute dernière étape).
Horloge et entropie sont **injectées** (obligatoires) ; le module ne
lit ni l'heure système, ni un fichier, ni un coffre, et n'importe
aucun code produit. Côté serveur simulé, seuls les **hash SHA-256**
du code et du jeton d'appareil sont conservés ; code et jeton sont
hors `repr` et hors journal d'audit.

## Contrat simulé

### Appairage QR / code `XXXX-XXXX`

- `demarrer_appairage(compte, scopes, ttl=300 s)` — compte déjà
  authentifié par la page d'auth Quantum unique. Alphabet de 32
  symboles sans caractères ambigus (ni `0/O`, ni `1/I`), TTL borné
  **30–600 s** (plafond aligné sur les 10 min du patch préparé),
  **un seul code actif par compte** : un nouveau code remplace
  l'ancien (`code_remplace`).
- QR strict : `https://quantum-mcp-nlox.vercel.app/pair?v=1&code=XXXX-XXXX`
  — origine/chemin uniques, paramètres exacts ; domaine ressemblant,
  `http`, paramètre en trop, fragment ou version inconnue =
  `qr_invalide` avant tout claim. Le QR encode le code (scan =
  saisie) : le photographier vaut possession du code pendant sa
  courte fenêtre, d'où TTL court + usage unique + verrouillage.
  **Aucun jeton, aucun mot de passe dans le QR.**
- `reclamer_appairage(code_ou_qr, device_id, label?)` — saisie
  tolérante (casse, espaces, tiret optionnel), alphabet strict.
  Succès : code brûlé **avant** émission du jeton d'appareil
  (rendu une fois, hash seul gardé, TTL ≤ 90 j), scopes du code
  accordés (`write` inclut `read` ; `quantum:full` et tout autre
  service refusés à la demande).
- Refus : `code_rejoue` (usage unique), `code_expire` (borne exacte
  incluse, expiration matérialisée : un retour d'horloge ne
  ressuscite pas), `code_inconnu`, `code_malforme`,
  `appareil_deja_appaire`, `appareil_revoque`, `appareil_invalide`,
  label à contrôle/override bidi refusé. Après 10 codes inconnus
  consécutifs, claims verrouillés 60 s (`appairage_verrouille`) sans
  brûler le code correct. Un refus lié à l'appareil ne brûle pas le
  code (retry légitime après correction).

### Révocation appareil — blocage immédiat

- `revoquer_appareil(acteur, compte, device_id)` : propriétaire, ou
  acteur dont le rôle **serveur** est `admin`. Un membre visant un
  autre compte reçoit `interdit` que l'appareil existe ou non
  (anti-énumération) ; appareil inconnu du compte visé =
  `appareil_inconnu`.
- Effet **à la même seconde**, sans avance d'horloge ni cache :
  `autoriser(jeton, scope)` relit l'état de l'appareil à chaque
  appel → `appareil_revoque` pour `read` **et** `write`. Epoch de
  révocation du compte incrémenté une fois ; re-révoquer est
  idempotent (`deja_revoque`, epoch inchangé).
- Pas de résurrection : le même `device_id` révoqué ne se ré-appaire
  pas ; un nouvel identifiant d'appareil peut s'appairer avec un
  nouveau code, l'ancien jeton reste mort.
- `autoriser` refuse aussi `jeton_inconnu`, `jeton_expire`,
  `scope_non_accorde`, `scope_non_autorise` (dont `quantum:full`).

### Rôle admin = réponse serveur seulement, aucun mot de passe app

- Le rôle vit dans le registre serveur simulé, écrit uniquement par
  `provisionner_compte_serveur` (hors API cliente) et relu à chaque
  décision : promotion/rétrogradation prennent effet immédiatement.
  Il n'apparaît que dans les **réponses** (`qui_suis_je`, offre,
  appairage, autorisation).
- Surface cliente `traiter_demande(action, charge)` en liste blanche
  stricte par action : tout champ `password`/`mot_de_passe`/`secret`/
  `role`/`admin`/`is_admin` = `champ_interdit`, tout champ inconnu =
  `champ_inconnu`, toute action inconnue (dont un hypothétique
  provisionnement de rôle) = `action_inconnue`. Aucune signature
  publique ne prend de mot de passe ni de rôle : l'authentification
  reste celle du compte Quantum unique, YourCut n'a pas de mot de
  passe propre.

## Preuves exactes (2026-12-21, aucun commit)

```sh
python3 -m unittest \
  yourcut.catalogue.connexion_revocation_sim.test_connexion_revocation_sim
# Ran 31 tests in 0.024s — OK
```

31 tests purs, dont négatifs : rejeu, expiration à la borne + retour
d'horloge, code inconnu/malformé, code remplacé, TTL hors bornes
(NaN/inf/bool/chaîne), scopes hors YourCut, compte inconnu, appareil
déjà appairé/malformé/label spoof, verrouillage anti-force-brute,
QR domaine ressemblant/`http`/params/fragment/version, révocation
bloquant `read`+`write` à la même seconde, idempotence, non-
résurrection du `device_id` et de l'ancien jeton, révocation
d'appareil inconnu, membre cross-compte sans fuite d'existence,
admin serveur cross-compte, jeton inconnu/expiré/scope non accordé,
rôle/mot de passe déclarés par le client refusés, aucune action
cliente ne provisionne un rôle, rétrogradation admin immédiate,
flux complet par charges utiles, code/jeton hors `repr`/journal/QR,
aucun mot de passe dans les signatures, aucun import réseau ni
horloge système dans la source, horloge/entropie injectées validées.

## Limites assumées (passe critique)

- **Verrouillage global** dans la simulation : 10 échecs verrouillent
  tous les claims 60 s — en réel, un attaquant en ferait un déni de
  service ; la couche transport devra limiter par IP/session et
  génériciser les codes d'erreur vers un tiers non authentifié
  (ici ils sont distincts pour tester le contrat).
- **Tombstones** : les hash de codes consommés/expirés sont gardés
  sans borne en mémoire pour distinguer rejeu et inconnu ; le
  serveur réel devra borner la rétention (après purge, un rejeu
  devient `code_inconnu` — toujours refusé).
- 40 bits de code : tenable uniquement avec TTL court, usage unique
  et rate-limit transport ; pas une authentification à lui seul —
  la session compte Quantum et, à terme, la preuve de possession de
  clé d'appareil restent requises.

## Non vérifié (explicite)

- **Serveur Quantum réel** : émission/claim/révocation côté
  `quantum-mcp`, persistance, multi-appareils, rotation de jeton,
  rate-limits par IP, généricisation anti-énumération — rien n'est
  déployé ; OAuth officiel non pré-enregistré (DCR selon
  `docs/connexion/systeme.md`, à prouver au lot final).
- **QR/appareil réel** : rendu et scan caméra, écran de confirmation
  du compte, coffre OS du jeton, signature/preuve de possession
  d'appareil, pont d'approbation appareil (toujours absent :
  `plan_apply` distant reste refusé).
- Branchement à `yourcut/mcp/relay*.py` et à l'interface d'accueil :
  zones séparées, intégration à décider par le coordinateur.

# File de preuves — compte unique Quantum, surface YourCut (L23)

Préparée le 2026-12-23 (cycle 4, lot L23) depuis
`agents32-cycle2/agent-29.md` et L23/D8 de
`agents32-cycle2/agent-32.md`. **YourCut seulement** : ce fichier ne
touche ni `quantum-mcp`, ni Chat, ni Wiki-AI, ni Search. Aucune
preuve ci-dessous n'est acquise par ce lot : il ordonne la file,
prépare le harnais local et nomme la preuve exacte attendue pour
chaque étape. **Ne pas ouvrir les inscriptions publiques avant la
fin de cette file** (verdict zone D du 2026-12-22, repris par
agent-29).

## Décisions de Nlox non tranchées (D8) — rien ne les contourne

1. Bêta invitée d'abord (recommandé) ou public direct ?
2. Quota gratuit par compte : 50 messages IA/jour proposés, ou autre ?
3. Écriture Wiki/communautaire des comptes neufs limitée 7 jours ?
4. Inscription directe Wiki (Google/e-mail) : fermer ou garder ?
5. Accord patch CTA « Créer un compte » + cartes SQL
   audit/epoch/RPC Wiki ?

Tant que D8 n'est pas tranché : aucun compte frais réel créé pour
prouver, aucune ouverture, aucun déploiement de ce lot sans
l'intégrateur unique (un push complet, preuves dans le journal).

## État YourCut déjà codé (à ne pas re-prouver en local)

- Scopes `quantum:yourcut:read|write` seuls demandés/acceptés/
  persistés, défaut read, `quantum:full` refusé en bloc à chaque
  couche (`tests/test_scopes_yourcut.py`).
- Consentement corrigé côté Chat le 2026-12-23 (lecture pré-cochée,
  écriture opt-in, rapporté par agent-29) — parcours compte frais
  YourCut **non prouvé**.
- Client natif PKCE + whoami gardien + coffre OS + révocation
  locale immédiate (`client_natif.py`, `coffre_os.py`) ; preuves
  serveur du manifeste clients officiels toujours à cocher une à
  une (`clients_officiels.py:preuves_serveur`, toutes `False`).
- Lecture relais machine Muse prouvée ; écritures live approuvées
  jamais testées ; cloud YourCut `waiting_pairing`.

## Préparé par ce lot (local, transport factice)

- Garde d'isolation A/B au renouvellement : la session retient
  l'e-mail serveur prouvé par whoami ; un refresh aboutissant sur
  un autre compte est refusé et révoqué au lieu de continuer sous
  l'ancien e-mail/rôle affichés (`client_natif.renouveler`).
- Harnais `yourcut/connexion/tests/test_isolation_ab.py` :
  changement A (admin+write) → révocation → B (user+read) sans
  héritage ; renouvellement autre compte refusé+révoqué ;
  renouvellement même compte OK ; whoami sans e-mail = limite
  documentée (rien de vérifiable, comportement inchangé).
- Limite honnête : l'identité comparée est l'e-mail whoami, pas un
  `sub` stable (le whoami actuel n'en expose pas côté client).
  Un changement d'e-mail du même compte au renouvellement sera
  donc refusé (reconnexion requise) : fail-closed assumé, à
  remplacer par le `sub` si le serveur l'expose un jour — décision
  serveur hors YourCut, non prise ici.

## File de preuves à exécuter (ordre sûr, après D8)

Chaque preuve : annoncer la route qui a fait le travail (MCP ou
navigateur, jamais l'une passée pour l'autre), compte de test
jetable, aucun secret dans le rapport, un échec = diagnostic avant
tout nouvel essai.

1. **Compte frais YourCut (bêta invitée, compte A)** : invitation →
   création → e-mail vérifié → consentement YourCut (read
   pré-coché, write opt-in décoché) → session native ou web →
   `ecosystem.whoami` via MCP : `yourcut.linked` exact, scopes
   read seuls. Preuve : captures + sortie whoami datée, aucun
   doublon au 2e login.
2. **Isolation A/B réelle** : comptes frais A et B ; A accorde
   write, B read seul ; B ne voit ni n'écrit sous A via l'UI **et**
   via MCP `yourcut.*` (une écriture approuvée par compte, contenu
   exact approuvé) ; changement de compte sur le même appareil
   sans héritage (le harnais local ci-dessus rejoué en réel).
3. **390 px connecté** : parcours complet à 390 px (page d'auth :
   Tout accepter + chaque toggle + connexion ; consentement
   YourCut read/write ; compte déjà connecté reconnu sans re-login
   en erreur ; mauvais mot de passe/code = erreur propre).
   Captures avant/après chaque contrôle.
4. **Déliaison** : délier A (YourCut), vérifier l'état honnête
   côté MCP (pas de repli opérateur), écriture refusée, session
   locale traitée comme prévu, re-liaison explicite sans perte,
   aucune fusion silencieuse si e-mail différent.
5. **Révocation mesurée** : révoquer côté Quantum (désactivation/
   suppression test) → mesurer le délai réel avant refus
   MCP/relais/YourCut ; vérifier que le refresh coffre est effacé
   et jamais rejoué, et que `serveur_confirme` dit la vérité.
6. **Garde-fous d'ouverture** : quotas par compte actifs, e-mail
   vérifié forcé avant écriture, limites écriture comptes neufs,
   mentions légales ; puis seulement bêta 10-20 comptes, 7 jours
   de surveillance abus/quota, rollback = flags à `false`.

## Non prouvé (explicite)

Compte frais, isolation A/B réelle, 390 px connecté, déliaison,
révocation mesurée, garde-fous d'ouverture : **aucun** n'est prouvé
par ce lot. Le harnais local prouve le comportement du client
YourCut sous transport factice, pas le compte unique live.

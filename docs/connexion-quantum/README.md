# Connexion Quantum dans YourCut — spécification UI complète (FR)

> Décision Nlox du 2026-12-21 13:38 : les interfaces de connexion de
> YourCut doivent le montrer **directement connecté à tout le Quantum
> MCP**, avec **un seul compte et une seule page d'authentification**,
> l'état de l'écosystème, l'appairage, les scopes et la révocation —
> préparés **en local d'abord**, avant le déploiement MCP final
> (dernière étape absolue, décision inchangée).

Cette spécification est **documentaire uniquement** : aucun code,
aucun déploiement, aucun appel réseau. Elle décrit ce que l'équipe
interface (`yourcut/web`, apps Craft) implémentera en local, et ce
que le lot MCP final devra brancher sans changer les écrans.

## Sommaire

| Fichier | Contenu |
|---|---|
| [01-ecrans-parcours.md](01-ecrans-parcours.md) | Arborescence, navigation, écrans (maquettes texte 390/800/1280 px), état écosystème Quantum AI / Wiki-AI / Quantum Search / YourCut |
| [02-appairage-code-qr.md](02-appairage-code-qr.md) | Appairage par code/QR : parcours, compte à rebours, confirmation du compte, cas limites |
| [03-scopes-consentement.md](03-scopes-consentement.md) | `quantum:yourcut:read` / `quantum:yourcut:write` expliqués, consentement, réduction, élargissement |
| [04-appareils-revocation.md](04-appareils-revocation.md) | Liste d'appareils, pause/arrêt de session, révocation, reconnexion |
| [05-erreurs-honnetes-textes-fr.md](05-erreurs-honnetes-textes-fr.md) | Catalogue d'erreurs honnêtes (`device_not_linked`, …) et textes FR exacts de tous les écrans |
| [06-contrat-ui-tests.md](06-contrat-ui-tests.md) | Contrat de données UI ↔ contrat local existant, accessibilité, style, critères d'acceptation et tests |

## Les trois couches à ne jamais confondre

L'écran « Connexion Quantum » rend visibles trois choses distinctes.
Les mélanger est la première cause de faux « connecté » :

```text
1. COMPTE QUANTUM (identité)
   Un seul compte pour tout l'écosystème. L'authentification se fait
   sur l'UNIQUE page d'auth du MCP Quantum (OAuth 2.1 + PKCE + DCR,
   existante). YourCut n'a NI formulaire de mot de passe, NI compte
   YourCut séparé, NI clé API à coller, NI « Client ID » à saisir.

2. CONSENTEMENT / SCOPES (autorisation d'un client IA)
   Sur cette même page d'auth unique, l'utilisateur accorde à un
   client IA (ex. Muse) des scopes par service :
   quantum:chat:*, quantum:wiki:*, quantum:search:*,
   quantum:yourcut:read|write, ou quantum:full.
   Un scope accordé ne vaut JAMAIS approbation d'une écriture :
   chaque modification YourCut exige en plus l'approbation du plan
   exact (plan_preview + hash).

3. APPAIRAGE D'APPAREIL (liaison du backend local)
   Les projets YourCut vivent sur l'appareil de l'utilisateur.
   L'appairage (code/QR à usage unique, 10 min) lie CE backend local
   au compte Quantum. Sans appareil lié, les outils yourcut.*
   répondent honnêtement device_not_linked : rien n'est lu,
   rien n'est modifié, aucun projet n'est inventé.
```

Conséquence UI directe : l'état affiché est toujours la combinaison
des trois couches, jamais un simple voyant vert. Exemple d'état réel
possible : « Compte Quantum : connecté · Scopes YourCut : lecture ·
Cet appareil : non lié → l'IA ne peut pas encore voir vos projets ».

## Principes non négociables

1. **Un seul compte, une seule page d'auth.** Aucun écran YourCut ne
   demande un mot de passe, un code 2FA/OTP, une clé API ou un
   identifiant client. Si une authentification est nécessaire,
   YourCut ouvre la page d'auth unique du MCP Quantum dans le
   navigateur système et le dit (« Vous allez quitter YourCut… »).
2. **Aucun second MCP.** L'interface ne montre ni n'accepte une URL
   de serveur YourCut séparée. Le texte de référence :
   « YourCut passe par le même MCP Quantum que Quantum AI, Wiki-AI
   et Quantum Search. Il n'y a aucun second serveur à connecter. »
3. **Honnêteté d'état.** `device_not_linked`, hors ligne, expiré,
   révoqué, « pas encore déployé » sont des états affichés tels
   quels, avec la prochaine action. Jamais de projet, de compte ou
   de « connecté » inventés ; jamais de code d'appairage fabriqué
   en local quand le backend MCP n'est pas branché.
4. **Local d'abord.** Tous les écrans fonctionnent contre le contrat
   local existant (`yourcut/quantum_connection/contract.py`,
   `yourcut/mcp/scopes.py`) sans réseau. Le branchement au MCP
   Quantum final est la dernière étape et ne change ni les textes
   ni les parcours — seulement la source des données et la levée du
   bandeau « préparation locale » (§ ci-dessous).
5. **Scope ≠ approbation.** Partout où un scope d'écriture est
   affiché, la phrase « L'IA devra quand même vous faire approuver
   chaque modification exacte avant de l'appliquer » l'accompagne.
6. **Révocation immédiate et terminale.** Révoquer coupe l'accès
   tout de suite sur l'appareil ; reconnecter exige un nouvel
   appairage complet. Aucun bouton « réactiver » silencieux.
7. **Aucun secret à l'écran.** Jeton d'appareil, clé privée, cookie :
   jamais affichés, jamais copiables, jamais journalisés. Seule
   l'empreinte publique courte de l'appareil peut être montrée pour
   comparaison (voir 02 §5).

## État actuel honnête (à refléter dans l'UI tant qu'il dure)

- Le contrat local de connexion et les scopes existent et sont
  testés en local ; l'écran de consentement Quantum réel n'est pas
  encore branché à YourCut.
- Le lot MCP final `yourcut.*` est préparé localement
  (`docs/mcp-quantum-yourcut-preparation.patch`) et **non déployé** :
  déploiement en toute dernière étape, sur décision de Nlox.
- Tant que ce branchement n'est pas prouvé en ligne, l'interface
  affiche le bandeau de préparation locale (texte exact en
  05 §1) et n'annonce aucun service distant comme « connecté » sur
  la seule foi de l'état local.

## Sources de vérité utilisées par cette spec

- `yourcut/quantum_connection/contract.py` — états de services
  (`not_connected`/`read`/`write`/`revoked`/`expired`), appairage
  (TTL ≤ 15 min, défaut 10 min), empreinte publique `sha256:<hex>`,
  révocation terminale idempotente, réduction de scopes sans
  élargissement, aucun champ secret.
- `yourcut/mcp/scopes.py` — services
  `hub, releases, chat, wiki, search, ecosystem, yourcut`, libellés
  FR de consentement, `quantum:full` inclut tout, write inclut read,
  consentement Tout accepter / Tout refuser / Choisir.
- `docs/audit-craft/etape8-mcp-scopes-guide.md` — scopes, flux
  plan/hash, erreurs typées, approbations renforcées.
- `docs/mcp-quantum-yourcut-preparation.patch` — préparation MCP :
  `yourcut.pairing_start` (code `XXXX-XXXX`, QR
  `quantum-yourcut-pairing/1`, 10 min, usage unique),
  `device_not_linked` / `yourcut_not_linked`, expiration appareil
  90 jours, révocation avec tombstone, session pause/arrêt.

Écarts connus entre ces sources, tranchés pour l'UI dans les
fichiers 02 et 06 (confirmation avant réclamation du code,
prévisualisation du compte, plafond d'appareils, durée de vie
90 jours vs contrat local) : l'UI ne doit pas les masquer, elle
affiche l'état réel renvoyé par la couche branchée.

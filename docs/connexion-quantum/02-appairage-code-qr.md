# 02 — Appairage de l'appareil par code / QR

L'appairage lie **ce backend local YourCut** au **compte Quantum
unique**. Il ne crée pas de compte, ne demande aucun mot de passe et
ne remplace pas le consentement scopes (03) : les deux sont
nécessaires pour qu'une IA pilote le montage.

## 1. D'où vient le code (deux entrées, un seul mécanisme)

```text
Entrée A — depuis l'IA (parcours principal préparé côté MCP)
  L'utilisateur demande à son IA de piloter YourCut.
  Sans appareil lié, l'IA reçoit device_not_linked, propose
  l'appairage, et seulement après approbation explicite appelle
  yourcut.pairing_start (scope quantum:yourcut:write).
  Elle donne à l'utilisateur un code XXXX-XXXX + un QR
  (payload quantum-yourcut-pairing/1), valables 10 minutes,
  à usage unique. L'utilisateur les saisit/scanne DANS YourCut.

Entrée B — depuis YourCut
  Bouton « Lier cet appareil ». YourCut ne peut pas fabriquer un
  code lié au compte tout seul : il explique les deux façons
  d'obtenir un code (demander à l'IA, ou ouvrir la page d'auth
  Quantum unique) puis affiche la saisie/scan.
  En mode préparation locale (MCP final non déployé), l'entrée B
  affiche l'état honnête « appairage distant pas encore branché »
  et ne génère AUCUN faux code.
```

Texte de l'écran d'entrée B (exact) :

> **Lier cet appareil à votre compte Quantum**
> Demandez à votre IA : « Lie mon appareil YourCut » — elle vous
> donnera un code et un QR valables 10 minutes. Vous pouvez aussi
> ouvrir la page d'auth Quantum, la même pour tout l'écosystème.
> Aucun mot de passe ne vous sera demandé dans YourCut, et il n'y a
> aucun second serveur à connecter.
> [ Saisir un code ] [ Scanner le QR ] [ Ouvrir la page d'auth Quantum ↗ ]

## 2. Écran de saisie / scan

```text
┌────────────────────────────────────────────┐
│ ←  Lier cet appareil                       │
│                                            │
│ Code d'appairage                           │
│ [ XXXX ] – [ XXXX ]        [ Coller ]      │
│ Code donné par votre IA ou la page d'auth  │
│ Quantum. Usage unique, expire après        │
│ 10 minutes. Ne le partagez avec personne    │
│ d'autre : il lie un appareil à VOTRE       │
│ compte.                                    │
│                                            │
│ [ Scanner le QR à la place ]               │
│                                            │
│ Nom de cet appareil                        │
│ [ Tablette de Nlox            ]             │
│ Visible dans votre liste d'appareils.      │
│                                            │
│ [ Continuer ]   (désactivé si code         │
│                  incomplet)                │
└────────────────────────────────────────────┘
```

Règles de saisie :

- Format `XXXX-XXXX` (8 caractères, alphabet sans ambiguïté
  0/O, 1/I/L) ; saisie insensible à la casse, tiret automatique,
  espaces ignorés, coller accepté (code seul ou QR payload JSON
  collé → extraction du code, jamais affichage du payload brut).
- Validation locale de forme uniquement ; la validité réelle
  (existence, expiration, usage unique) est décidée par le serveur
  à la réclamation — l'UI ne prétend jamais « code valide » avant.
- Nom d'appareil pré-rempli (« <Plateforme> de <nom du compte> » si
  connu, sinon « Cet appareil YourCut »), éditable, 1–64 caractères,
  sans caractère de contrôle (aligné contrat local).
- Scanner QR : permission caméra demandée au moment du tap, avec
  l'explication « La caméra sert uniquement à lire le QR
  d'appairage. Aucune image n'est conservée ni envoyée. » Refus de
  permission → retour saisie manuelle, sans boucle de redemande.
  QR d'un autre protocole (ex. Quantum Search) → erreur explicite
  « Ce QR est pour Quantum Search, pas pour YourCut. Demandez un
  code d'appairage YourCut à votre IA. » QR illisible/étranger →
  « Ce QR n'est pas un code d'appairage Quantum. »
- Compte à rebours : dès qu'un code est saisi/scanné, afficher
  « Ce code expire dans moins de 10 minutes » sans inventer un
  décompte précis que l'UI ne connaît pas ; si la couche branchée
  fournit `expires_in_sec` (cas QR affiché par la page d'auth),
  décompte réel `mm:ss`, passage en rouge sous 60 s avec texte
  « bientôt expiré », et à zéro : écran « Code expiré » (05).

## 3. Confirmation du compte (avant réclamation)

Point critique d'honnêteté et de sécurité : l'utilisateur doit voir
**à quel compte** il lie son appareil **avant** que le code soit
consommé, sinon un code piégé lierait son montage au compte d'un
autre.

- QR scanné : le payload contient un libellé de compte
  (`account`, indice d'affichage non fiable à lui seul). L'écran de
  confirmation l'affiche comme « Compte indiqué par le QR » et
  exige la case de vérification ci-dessous.
- Code tapé : le compte est inconnu avant réclamation avec la
  préparation MCP actuelle. **Exigence pour le lot MCP final** :
  un appel de prévisualisation non consommant (code → libellé de
  compte + scopes demandés + expiration) avant réclamation.
  Tant qu'il n'existe pas, l'UI suit le repli honnête du §4
  (confirmation après réclamation + révocation immédiate en un
  tap), et le dit avant : « Le compte lié vous sera montré juste
  après ; si ce n'est pas le vôtre, vous pourrez révoquer
  immédiatement. » Ne jamais afficher un compte deviné.

Écran de confirmation (avec prévisualisation ou QR) :

```text
┌────────────────────────────────────────────┐
│ ←  Confirmer la liaison                    │
│                                            │
│ Lier « Tablette de Nlox » (Android)        │
│ au compte Quantum :                        │
│        <nom affiché du compte>             │
│                                            │
│ Autorisations demandées pour YourCut :     │
│   ✓ Lire vos projets de montage            │
│   ✓ Modifier et rendre (après votre        │
│     approbation de chaque plan exact)      │
│                                            │
│ Empreinte de cet appareil :                │
│   sha256:9f2c…a41b   [Copier]              │
│                                            │
│ ☐ C'est bien mon compte Quantum            │
│                                            │
│ [ Lier cet appareil ]   [ Annuler ]        │
└────────────────────────────────────────────┘
```

- Bouton de liaison désactivé tant que la case n'est pas cochée.
- « Annuler » ne consomme pas le code côté UI (il expirera seul) ;
  aucun état partiel n'est conservé.
- Les autorisations affichées sont celles réellement demandées ;
  si seuls la lecture est demandée, ne pas afficher l'écriture.
  Réduire ici même est possible si la couche le permet (03 §4) ;
  élargir ici est impossible.

## 4. Réclamation, succès, et repli sans prévisualisation

Pendant la réclamation : état « Liaison en cours… », bouton
désactivé, pas de double envoi (un second tap ne réclame pas deux
fois ; le code est à usage unique de toute façon). Délai réseau
dépassé → erreur honnête « Impossible de vérifier si la liaison a
réussi » avec action « Vérifier l'état » (relire l'état appareil)
plutôt que « Réessayer » aveugle qui consommerait un nouveau code.

Succès :

```text
✓ Cet appareil est lié
  « Tablette de Nlox » est lié au compte <nom affiché>.
  Votre IA peut maintenant lire vos projets YourCut.
  Chaque modification demandera votre approbation du plan exact.
  Liaison valable jusqu'au <date d'expiration>.
  [ Voir l'état de l'écosystème ]  [ Terminer ]
```

Repli sans prévisualisation (code tapé, lot actuel) : l'écran de
succès ajoute, bien visible et pas en petit texte :

> Vérifiez que c'est bien votre compte. Si ce n'est pas le vôtre :
> [ Ce n'est pas mon compte — révoquer immédiatement ]
> (révocation immédiate, voir 04 ; le code déjà consommé ne peut
> pas être réutilisé, demandez-en un nouveau à votre IA.)

Le jeton d'appareil renvoyé par la réclamation est stocké dans le
coffre du backend local : jamais affiché, jamais copiable, jamais
dans un log, une capture ou un rapport d'erreur.

## 5. Empreinte de l'appareil

Le contrat local identifie l'appareil par l'empreinte de sa clé
publique `sha256:<64 hex>`. UI : forme courte `sha256:9f2c…a41b`
(4 premiers + 4 derniers hex), copie de la forme complète possible,
libellé « Empreinte publique de cet appareil — elle permet de le
reconnaître, ce n'est pas un mot de passe. » Comparaison manuelle
possible avec la liste d'appareils (04) pour repérer un appareil
inconnu. Ne jamais présenter l'empreinte comme une preuve
d'authentification à elle seule.

## 6. Cas limites d'appairage

| Cas | Comportement UI |
|---|---|
| Code expiré (> 10 min) | Écran « Code expiré » (05), bouton « Demander un nouveau code » (instructions entrée A/B), saisie vidée |
| Code inconnu / déjà utilisé | Message unique non différencié « Code inconnu, expiré ou déjà utilisé » (ne pas révéler lequel), compteur d'échecs local, pause progressive après échecs répétés, jamais de blocage définitif sans explication |
| Appareil déjà lié (même compte) | Pas de second appairage silencieux : « Cet appareil est déjà lié au compte <nom> » + actions « Voir l'état » / « Révoquer puis relier » |
| Appareil lié à un autre compte | Avertissement explicite nommant l'ancien compte (masqué), révocation de l'ancienne liaison exigée avant la nouvelle, aucune bascule silencieuse |
| Plafond d'appareils atteint | Dire que les plus anciens appareils seront révoqués (comportement préparé côté MCP) **avant** confirmation, lister lesquels si l'info est disponible ; sinon le dire sans les inventer |
| Hors ligne pendant la saisie | Saisie/scan possibles, « Continuer » explique qu'une connexion est requise pour réclamer le code, code conservé en mémoire volatile seulement (jamais persisté, perdu à la fermeture) |
| Horloge appareil fausse | Si l'expiration semble incohérente, afficher les dates serveur telles quelles + « Vérifiez la date et l'heure de cet appareil » |
| Fermeture en cours de parcours | Aucun état « à moitié lié » : soit lié (confirmé serveur), soit non lié ; au retour, relecture de l'état réel |

## 7. Ce que l'appairage n'est pas

- Pas une connexion au compte (c'est la page d'auth unique).
- Pas un consentement scopes (c'est l'écran de consentement de la
  page d'auth, résumé en 03) — même si la confirmation §3 les
  rappelle.
- Pas une approbation d'écriture future : chaque plan reste
  approuvé séparément.
- Pas un partage de projets : lier l'appareil ne publie rien, ne
  copie aucun média vers un serveur ; le rendu reste local par
  défaut, l'envoi de médias est un opt-in séparé par projet.

# 05 — Erreurs honnêtes et textes FR exacts

Règle générale : chaque erreur affichée dit **ce qui s'est passé,
ce qui n'a pas eu lieu, et la prochaine action**. Le code technique
est montré en secondaire (copiable, pour le support et pour que
l'utilisateur puisse le citer à son IA), jamais seul.

## 1. Bandeau préparation locale (tant que le MCP final n'est pas branché)

> **Préparation locale**
> Ces écrans fonctionnent en local. Le branchement final de
> YourCut au MCP Quantum n'est pas encore déployé : aucun service
> distant n'est contacté et aucun accès IA distant n'est actif.
> L'état affiché est celui de cet appareil, pas une preuve de
> connexion en ligne.

Le bandeau disparaît uniquement quand le branchement est prouvé en
ligne (list-tools + état réel), pas sur un simple changement de
configuration. Même règle pour tout texte « connecté » distant.

## 2. Catalogue d'erreurs

| Code / statut | Titre FR | Corps FR (exact) | Action proposée |
|---|---|---|---|
| `device_not_linked` / `yourcut_not_linked` | « Aucun appareil YourCut lié » | « Aucune IA ne peut lire ni modifier vos projets pour le moment : cet appareil n'est pas lié à votre compte Quantum. Rien n'a été lu ni modifié. » | [Lier cet appareil] |
| `insufficient_scope` | « Autorisation insuffisante » | « Cette action demande l'autorisation <lecture/écriture> YourCut, qui n'est pas accordée à cette IA. Rien n'a été modifié. » | [Voir les autorisations] [Page d'auth Quantum ↗] |
| `consent_refused` | « Consentement refusé » | « Vous avez refusé l'accès : aucune liaison n'a été créée et aucune autorisation accordée. » | [Recommencer] |
| `pairing-unknown-code` | « Code non reconnu » | « Code inconnu, expiré ou déjà utilisé. Vérifiez le code, ou demandez-en un nouveau à votre IA (valable 10 minutes, usage unique). » | [Saisir un autre code] |
| `pairing-expired` / code expiré | « Code expiré » | « Ce code a dépassé ses 10 minutes. Demandez-en un nouveau à votre IA ou sur la page d'auth Quantum, puis saisissez-le ici. » | [Demander un nouveau code] |
| `pairing_not_pending` | « Appairage déjà terminé » | « Cette demande d'appairage est déjà confirmée, annulée ou expirée. Elle ne peut pas être rejouée : demandez un nouveau code si besoin. » | [Voir l'état] |
| `fingerprint_mismatch` | « Empreinte différente » | « L'appareil qui demande la liaison n'est pas celui attendu. Par sécurité, rien n'a été lié. Recommencez l'appairage depuis le bon appareil. » | [Recommencer] |
| `device_already_connected` | « Appareil déjà lié » | « Cet appareil est déjà lié au compte <nom>. Pour le relier autrement, révoquez d'abord la liaison actuelle. » | [Voir l'état] [Appareils et révocation] |
| `device_identity_mismatch` | « Identité d'appareil refusée » | « Cet identifiant d'appareil est déjà associé à une autre empreinte. Par sécurité, la liaison est refusée. Si vous avez changé d'appareil, révoquez l'ancien puis recommencez. » | [Appareils et révocation] |
| `scope_escalation` | « Élargissement impossible ici » | « On ne peut pas élargir un accès depuis YourCut. Passez par la page d'auth Quantum, la même pour tout l'écosystème. » | [Page d'auth Quantum ↗] |
| `connection_not_active` | « Liaison inactive » | « Cette liaison est révoquée ou expirée : elle ne peut plus être modifiée. Un nouvel appairage est nécessaire. » | [Lier cet appareil] |
| `unknown_pairing` / `unknown_connection` | « Liaison introuvable » | « Cette liaison n'existe plus (déjà traitée ou expirée). L'état affiché a été actualisé. » | [Actualiser] |
| session `paused` | « Pilotage IA en pause » | « Vous avez mis le pilotage IA en pause sur cet appareil. L'IA ne peut lancer aucune action tant que vous ne reprenez pas. » | [Reprendre] |
| session `stopped` | « Pilotage IA arrêté » | « Le pilotage IA est arrêté sur cet appareil. Relancez-le explicitement si vous voulez que votre IA pilote YourCut. » | [Relancer le pilotage IA] |
| hors ligne | « Pas de connexion réseau » | « Impossible de vérifier l'état Quantum. Dernier état connu : <état> (il y a <durée>). YourCut continue de fonctionner en local ; la révocation locale reste possible. » | [Réessayer] |
| résultat inconnu (timeout réclamation) | « Résultat inconnu » | « Impossible de vérifier si la liaison a réussi. Ne saisissez pas un nouveau code tout de suite : vérifiez d'abord l'état de cet appareil. » | [Vérifier l'état] |
| MCP non déployé / relais absent | « Branchement pas encore actif » | « Le branchement final de YourCut au MCP Quantum n'est pas encore déployé. Aucun code ne peut être réclamé pour le moment, et aucun faux code ne sera généré. » | [Compris] |

Interdits dans les erreurs : « Une erreur est survenue » seul,
code brut sans traduction, promesse de réessai automatique quand
l'action consomme un code à usage unique, suggestion de coller un
mot de passe/une clé API/un Client ID « pour débloquer ».

## 3. Textes des états vides

- Écosystème jamais vérifié : « État de l'écosystème pas encore
  vérifié sur cet appareil. [Vérifier maintenant] »
- Aucun autre appareil : « Aucun autre appareil lié pour le
  moment. »
- Journal vide : voir 01 §4.
- Aucun scope : « Aucune IA n'a accès à vos projets YourCut.
  Pour en autoriser une, connectez-la sur la page d'auth Quantum
  et liez cet appareil. »

## 4. Micro-textes permanents (à ne pas reformuler sans relecture)

- Sous le titre Connexion Quantum, si lié : « Un seul compte
  Quantum, un seul MCP pour Quantum AI, Wiki-AI, Quantum Search
  et YourCut. »
- Près de tout scope d'écriture : « Chaque modification exacte
  demande votre approbation avant d'être appliquée. »
- Près du bouton d'appairage : « Aucun mot de passe demandé dans
  YourCut. »
- Près de la révocation : « Vos projets ne sont pas supprimés. »
- Près de l'empreinte : « Empreinte publique — pas un mot de
  passe. »
- Lien externe auth : toujours suffixé « ↗ » et précédé, au
  premier usage par session, de « Vous allez quitter YourCut
  pour la page d'auth Quantum. »

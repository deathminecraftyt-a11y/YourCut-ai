# Connexion Quantum — contrat local (préparation)

Contrat **local et pur** décrivant comment un appareil YourCut se
connecte au compte Quantum unique : état des services, appairage
d'appareil, consentement par scopes, révocation. Aucun réseau, aucun
fichier, aucun déploiement.

> **MCP en dernier** (décision Nlox) : ce module prépare le contrat.
> Le branchement de `yourcut.*` dans le MCP Quantum unique — une seule
> page d'auth, un seul écran de consentement — reste la toute dernière
> étape, quand tout le reste sera fini et prouvé. Rien ici n'appelle
> ni ne déploie le MCP.

## Ce que contient le contrat

- **État des services** — `service_states(connection, now)` : une
  entrée par service Quantum (`hub`, `releases`, `chat`, `wiki`,
  `search`, `ecosystem`, `yourcut`), état `not_connected` / `read` /
  `write` / `revoked` / `expired`, libellés FR du consentement.
- **Appairage d'appareil** — demande éphémère (≤ 15 min), confirmée
  par l'utilisateur en comparant l'empreinte de clé **publique** de
  l'appareil (`sha256:<hex>`). Un seul appairage en attente et une
  seule connexion active par appareil ; un `device_id` reste lié à
  son empreinte (pas de reprise d'identifiant après révocation).
- **Scopes et consentement** — source unique `yourcut/mcp/scopes.py` :
  Tout accepter / Tout refuser / Choisir par service, jamais au-delà
  du demandé, `quantum:full` jamais accordé en douce via « Choisir ».
  Refus ou choix vide = aucune connexion créée.
- **Révocation** — terminale, idempotente, motivée
  (`user_revoked`, `device_lost`, `consent_withdrawn`, `replaced`,
  `security`). Après révocation, seul un nouvel appairage complet
  reconnecte. Réduction de scopes possible sans ré-appairage ;
  élargissement refusé (`scope_escalation`).

## Aucun secret, aucun mot de passe

Le contrat n'a **aucun champ** mot de passe, jeton, clé privée ou
cookie. Identifiants et empreinte ont des formats stricts et bornés
(pas de place pour y glisser un jeton), et la désérialisation
(`pairing_from_dict` / `connection_from_dict`) rejette récursivement
tout champ secret ou inconnu, toute fenêtre temporelle trafiquée et
tout statut incohérent — refus typé, jamais réparation silencieuse.

## Limites honnêtes

- Comparer une empreinte publique prouve la continuité d'identité de
  l'appareil dans ce contrat, **pas** la possession d'une clé privée :
  la preuve cryptographique et le transport appartiennent à la couche
  qui branchera ce contrat (dernière étape MCP).
- Registre en mémoire uniquement : persistance et chiffrement au
  repos relèvent de la couche hôte.
- Scope ≠ approbation : un scope accordé ici ne vaut jamais
  approbation d'une écriture YourCut (plan exact approuvé, couche
  `yourcut/mcp/`).
- Non vérifié : écran d'appairage réel, appareil réel, branchement
  MCP (volontairement hors de ce lot).

## Tests

```text
python3 -m unittest yourcut.quantum_connection.tests.test_contract -v
```

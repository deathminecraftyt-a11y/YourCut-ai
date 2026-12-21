# P1 connexion — révocation serveur, pont d'approbation, appairage QR

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/p1_connexion/` (logique pure, stdlib, tests
purs). `yourcut/connexion/` et `yourcut/mcp/` non touchés. Aucun
commit dans ce lot. Référence amont : `docs/connexion-quantum.md`
(§6 scopes, §7 révocation/appairage, §8 anti-phishing).

## Nature honnête du livrable

Un **contrat**, pas un branchement : aucun réseau, aucun jeton,
aucun coffre OS, aucune signature d'appareil, rien de déployé côté
serveur (`quantum-mcp` reste à prouver dans son dépôt, P0-2 de
l'audit). Ce qui est prouvé ici, par 29 tests purs : les machines
à états et les refus fail-closed que la couche transport devra
respecter quand elle branchera ces trois flux — en toute dernière
étape pour le MCP (décision Nlox).

Base commune (`commun.py`) : identifiants opaques bornés, horloge
injectée avec timezone obligatoire, scopes limités à
`quantum:yourcut:read|write` (jamais `quantum:full`, jamais un
autre service), libellés affichés sans caractère de contrôle ni
override bidi (anti-spoofing de carte), désérialisation stricte
qui rejette tout champ secret, même imbriqué, et tout champ
inconnu. Erreurs typées `P1Error` à `code` stable, sans secret.

## 1. Révocation serveur (`revocation.py`)

- Demande = références seulement (`account_id`, `device_id`,
  `token_family_id`) + clé d'idempotence `revocation_id` ; jamais
  la valeur d'un jeton. Portées : `token_family` / `device` /
  `all_devices`, forme de chaque portée vérifiée (une portée
  `all_devices` ne cible ni appareil ni famille, etc.).
- Motifs `password_changed`, `two_factor_reset`,
  `refresh_reuse_detected` ⇒ portée `all_devices` imposée par le
  contrat (§7 : vol présumé = tout révoquer) ; une portée plus
  étroite est refusée, pas élargie en silence.
- **Fail-closed local** : dès la demande, `local_access_allowed`
  vaut faux et l'interface affiche `revocation_en_attente` ;
  `deconnecte_confirme` seulement après accusé serveur. Le
  coffre local s'efface tout de suite (couche appelante), la
  révocation serveur reste en file hors-ligne.
- Échec d'envoi : reste en file, backoff exponentiel déterministe
  30 s → plafond 1 h ; après 8 tentatives, état
  `needs_attention` / `revocation_a_verifier` — **jamais
  abandonnée en silence**. `error_code` = code stable borné,
  jamais le message serveur brut.
- Accusé serveur vérifié champ par champ contre la demande
  (id, compte, appareil, famille, portée), refusé s'il est
  antérieur à la demande ; rejeu du même accusé idempotent,
  accusé différent après confirmation = conflit refusé. Un échec
  tardif ne ressuscite pas une révocation confirmée.
- `revocation_epoch` (compteur monotone du compte, autorité =
  serveur) : `token_epoch_valid` dit qu'un jeton émis avant
  l'époque de révocation est mort — pour ne pas rejouer un jeton
  qu'on sait révoqué.
- État persistable sérialisé strictement ; un état restauré
  `acknowledged` sans accusé, ou avec un accusé incohérent, est
  refusé à la relecture.

## 2. Pont d'approbation appareil (`approbation.py`)

Le pont achemine une demande vers l'appareil appairé et rapporte
sa décision. « Scope ≠ approbation » (§6) est encodé :

- Actions en liste fermée (`plan_apply`, `render_start`,
  `export_publish`, `scope_escalation`, `device_pairing`) ; pas
  de carte générique pour une action inconnue.
- Une action d'écriture présentée avec le seul scope `read` est
  refusée (`scope_understated`) : le consentement ne peut pas
  être trompé par un libellé rétrogradé.
- La décision ré-écho le `plan_hash` du plan exact présenté ;
  comparaison à temps constant. `is_approved_for` se rappelle au
  moment d'exécuter, avec le hash du plan réellement appliqué :
  un plan modifié après approbation n'est pas approuvé.
- Seul l'appareil destinataire décide ; fenêtre ≤ 5 min ;
  **timeout = refus** (`expired`), jamais d'auto-approbation ;
  « livré/vu » n'existe pas comme statut approuvant.
- Une seule décision : rejeu identique idempotent, seconde
  décision différente refusée (approve après reject ou inverse).
- Pont : une seule demande `pending` par appareil (pas
  d'empilement de cartes jusqu'au clic réflexe), séquence
  monotone par appareil (rejeu/réordonnancement refusé), demande
  datée dans le futur refusée, expiration matérialisée à la
  lecture.

Limite honnête : ce contrat ne prouve pas cryptographiquement
que la décision vient de l'appareil (signature) — c'est la couche
transport/crypto qui branchera le pont.

## 3. Appairage QR (`appairage_qr.py`)

- Payload `https://quantum-mcp-nlox.vercel.app/pair?…` : origine
  unique codée en dur, un QR vers un domaine ressemblant (ou en
  `http`, ou un autre chemin) est refusé avant tout parsing.
- **Aucun secret dans le QR** : `pairing_id`, `device_id`, label,
  plateforme, empreinte de clé publique `sha256:<hex>`, scopes
  codés `r`/`w`, expiration, somme de contrôle. Photographier le
  QR ne suffit pas à appairer.
- Expiration ≤ 10 min (§7), y compris pour un QR forgé avec une
  expiration lointaine ; payload ≤ 512 caractères (lisibilité
  scan) ; paramètres exacts — en trop, en double, fragment ou
  version inconnue = refus.
- Somme de contrôle `chk` (SHA-256 tronqué sur la forme
  canonique) : détecte corruption/modification d'un champ
  (escalade de scope, label ou appareil remplacés). Elle
  **n'authentifie rien** — n'importe qui peut la recalculer ;
  l'authenticité vient de l'empreinte courte comparée des deux
  côtés (`0123-4567-89AB-CDEF`), de la session d'appairage
  serveur vivante et de la preuve de possession de la clé privée
  (hors contrat).
- `claim_decision` (côté serveur, logique pure) : `accept`
  seulement si non expiré, jamais claimé (usage unique),
  tentatives < 3, empreinte présentée identique (temps constant).
  Les motifs de refus sont stables en interne ; la réponse à un
  tiers non authentifié ne doit pas les distinguer
  (anti-énumération, à respecter par la couche transport).

## Preuves

```sh
python3 -m unittest \
  yourcut.catalogue.p1_connexion.tests.test_revocation \
  yourcut.catalogue.p1_connexion.tests.test_approbation \
  yourcut.catalogue.p1_connexion.tests.test_appairage_qr
# Ran 29 tests — OK (2026-12-21)
```

## Non vérifié / reste à brancher (explicite)

- Transport réel : `POST /revoke`, acheminement push/relais du
  pont, session d'appairage serveur, rate-limits — côté
  `quantum-mcp`, hors de ce dépôt.
- Coffre OS des jetons et effacement effectif à la déconnexion.
- Signature d'appareil (décision d'approbation, preuve de
  possession de clé à l'appairage) et génération des clés.
- Rendu QR et scan caméra, écran de comparaison d'empreinte,
  carte d'approbation au style Quantum, sur appareil réel.
- Cohérence avec `yourcut/connexion/` et le relais MCP :
  intégration à décider par le coordinateur (zones séparées
  dans ce lot, aucun import croisé).

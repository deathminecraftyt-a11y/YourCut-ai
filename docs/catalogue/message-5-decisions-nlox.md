# Message prêt à envoyer — 5 décisions YourCut à trancher par Nlox

> **Mode d'emploi (à ne pas envoyer)** : copier uniquement le texte entre
> les deux lignes `--- COPIER À PARTIR D'ICI ---` et
> `--- FIN DU MESSAGE ---`. Aucune décision ci-dessous n'est prise :
> les options « A » sont les recommandations des documents sources,
> en attente de la réponse de Nlox.

--- COPIER À PARTIR D'ICI ---

Nlox, YourCut est bloqué sur **5 décisions** qui t'appartiennent.
**Aucune n'est prise** : les « A » sont les recommandations des
documents, pas des choix faits pour toi. Je ne lance rien avant ta
réponse — aucun commit, aucun push, aucun MCP.

Ordre imposé par les sources : **P0-1 → P0-7 → P0-9**, puis les deux
portes de sécurité **P0-2** et **P0-3**. Les 15 autres décisions
(4 P0 + 11 P1) viendront plus tard, avant le lot qu'elles bloquent :
elles ne sont pas annulées. Règle des sources : un choix non-A sur
P0-1, P0-7 ou P0-9 = replan du lot touché **avant** tout codage.

## 1. P0-1 — Sauvegarder le travail local ?

État rapporté le 2026-12-21 (daté, à re-mesurer au gel) : beaucoup de
travail local non commité et non poussé. Un manifeste vérifie une
copie, il ne la reconstruit pas : perte ou remplacement de la VM
avant sauvegarde = perte du catalogue et des prototypes non poussés.

- **A (recommandé)** : commits découpés + push vérifié sur le remote,
  captures PNG exclues du dépôt, instantané figé scanné (secrets,
  chemins personnels), égalité mécanique entre ce qui est stagé et le
  manifeste, fichiers ignorés inventoriés et classés avec verdict
  (régénérable / archive privée / abandon signé par toi), restauration
  prouvée en projection. Défauts proposés inclus dans ce A, à valider
  ou corriger dans ta réponse : filet privé chiffré rapide si le gel
  dure, chiffrement `gpg` avec clé détenue par toi hors VM et hors
  chat, patch orphelin et archive `.cache/` en archive privée jamais
  committés tels quels.
- **B** : archive privée hors VM seule, commits plus tard.
- **Conséquence** : B ne couvre pas tout (fichiers modifiés, ignorés
  classés) et laisse le risque principal ouvert. Sans décision :
  aucun codage dans l'arbre, lecture/prototype seulement — et le
  risque de perte reste entier.

## 2. P0-7 — Registre canonique des outils, gel des noms, définition du compteur ?

- **A (recommandé)** : registre plat
  `yourcut.<objet>[_<qualificatif>]_<verbe>`, verbe fermé, `_plan`
  banni, une valeur = un argument `enum`, plafond dur 120, cible
  maturité ~103 corrigée partout. Arbitrages inclus : `qa` gagne
  contre `qc` ; noms hérités gelés non renommés (liste unique à
  harmoniser : 7 selon une source, 15 signalés par le prototype) ;
  presets immuables ; 8 noms canoniques A–D gelés,
  `publish_metric_get` au singulier, verbe `_restore` réservé aux
  archives, alias de migration jamais exposés au MCP. Gel de tout
  nouvel enregistrement d'outil jusqu'au registre + contrôle
  anti-doublon sur la matrice entière.
- **Formule du compteur en A (précisée, car « 72 » désigne trois
  compositions différentes dans les sources)** : **cœur 72 exact =
  38 + A–D 12 + E 19 + normalisation 1 + H 2**. Hors cœur : I ≤ +4
  et K ≤ +2 (soit ≤ 78), collaboration +13 hors cœur (soit ≤ 91 si
  tout est inclus). `system_capability_list` et
  `integration_account_list`, s'ils sont enregistrés, comptent +1
  chacun **en plus**, budgétés à part. Le chiffre « 82 » est absent
  des sources relues : ne pas l'utiliser sans formule écrite. Aucun
  total ne doit être annoncé sans sa formule.
- **B** : garder l'ancienne définition du « ~72 » (collaboration
  dedans, ou 72 atteint via les 2 outils système/intégration).
- **Conséquence** : en B, A–D, normalisation, H, I, K deviennent un
  dépassement à réviser explicitement (total réel ≤ 78–91 selon les
  inclusions, avant les 2 outils budgétés à part) et les enveloppes
  sont à replanifier. Sans décision : aucun outil enregistré, même en
  lecture seule ; les ~1 157 noms proposés continuent de s'accumuler
  en doublons.

## 3. P0-9 — Compteur IA honnête ? (dépend de P0-7)

- **A (recommandé)** : 7 rétrogradations (ids 73, 528, 553, 819 →
  `codee_non_prouvee` ; 771–773 → `moteur_separe`) + 2 renommages
  (`project_open` → `project_get`, `media_missing_report` →
  `qa_report`). **Formule : compteur 23 → 16 provisoires, dont 6 à
  re-prouver** (ids 135–139 et 585) dès que `test_agent_loop`
  repasse au vert (rapporté à 3 échecs `approval_unverified` sur 12),
  sinon rétrogradés à leur tour.
- **B** : règle stricte, un appel MCP direct prouvé par outil nommé ;
  compteur 9–11.
- **Conséquence** : garder les 23 (option écartée par les sources)
  sur-vend l'IA réelle : export, LUFS et normalisation ne sont pas
  branchés. A est le compromis honnête, B le plus strict.

## 4. P0-2 — Fermer les portes d'exécution Craft (CLI/MCP) ?

- **A (recommandé)** : CLI en helper privé hors PATH, MCP internes
  Craft retirés du produit livré (accès brut et opt-in
  `YOURCUT_CRAFT_RAW_COMMANDS` supprimés), preuves par tests négatifs
  sur les binaires release, pas seulement sur `tools/list`.
- **B** : CLI typée publique + MCP Craft en profil restreint — alors
  l'approbation authentifiée (P0-3) doit être prouvée **avant** de
  fermer les mutants.
- **Conséquence** : sans décision, la garantie « toute écriture IA
  est approuvée » reste fausse pour le produit livré ; aucune annonce
  publique de cette garantie n'est possible.

## 5. P0-3 — Approbation signée unique + mode hors-ligne (plan B) ?

- **A (recommandé)** : une seule assertion signée par le serveur
  Quantum, liée au hash exact du plan (`plan_hash`, plus
  `pair_hash`/`output_sha256` selon le geste), magasin anti-rejeu
  `jti` durable. Hors-ligne = clé d'appareil étiquetée, local
  uniquement ; publication directe, approbation renforcée et clonage
  voix fermés sous identité device. Les bornes du plan B (gestes
  locaux autorisés en liste fermée, enrôlement/expiration/révocation
  de la clé, sort des plans device non appliqués à la bascule
  serveur) sont écrites **avant** d'être promises.
- **B** : assertion unique + tout refusé hors-ligne. **B supprime le
  plan B** : sans serveur Quantum, le produit local est fermé.
- **Conséquence** : garder les 4 mécanismes actuels = identité
  falsifiable, chemin réel mort en `approval_unverified`, et
  possibilité d'approuver un plan puis d'en exécuter un autre.

## Ta réponse (copiable)

Remplace chaque `_` par A ou B — et ajoute toute exception, par
exemple sur les défauts inclus dans P0-1 A ou P0-7 A :

```
P0-1 _, P0-7 _, P0-9 _, P0-2 _, P0-3 _
```

Ou, si tu valides toutes les recommandations pour ces 5 décisions
seulement :

```
P0-1 A, P0-7 A, P0-9 A, P0-2 A, P0-3 A
```

(équivalent : réponds « oui aux A »). À l'inverse, tout en B donne :

```
P0-1 B, P0-7 B, P0-9 B, P0-2 B, P0-3 B
```

Aucune exécution ne démarre avant ta réponse, et aucun commit/push ne
partira sans ton ordre explicite sur P0-1.

--- FIN DU MESSAGE ---

## Sources et limites (à ne pas envoyer)

- Sources relues pour ce message, le 2026-12-21 :
  `docs/catalogue/decisions-nlox-v3.md` (20 décisions, aucune
  tranchée ; formules des compteurs et arbitrages P0-7/P0-9) et
  `docs/catalogue/brief-decisions-executif.md` (sélection et ordre
  des 5 décisions prioritaires : P0-1 → P0-7 → P0-9 → P0-2 → P0-3).
- Lecture documentaire uniquement : aucun code, test, binaire,
  serveur, média ou appareil exercé pour ce message ; aucun compteur
  re-mesuré. Les chiffres cités sont ceux des sources au 2026-12-21
  et sont périssables (l'arbre bouge en parallèle) : à re-mesurer au
  gel et à chaque lot.
- Les recommandations « A » reprennent celles des sources ; la
  définition du compteur cœur 72 (P0-7) et les défauts du plan B
  (P0-3) sont des propositions de consolidation à valider par Nlox,
  pas des décisions prises.
- Déjà décidé par Nlox, non redemandé dans le message : `yourcut.*`
  dans le MCP Quantum unique en toute dernière étape technique,
  Short officiel après le MCP, aucun achat sans accord, style bleu
  royal translucide.
- Ce fichier ne lance rien : aucun commit, aucun push, aucun
  branchement MCP, aucune autre modification.

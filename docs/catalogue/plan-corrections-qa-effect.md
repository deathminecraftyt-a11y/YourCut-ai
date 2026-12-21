# Plan de corrections — QA du plan catalogue d'effets (5 bloquants avant lot A)

- **Date** : 2026-12-21. **Zone exclusive de cette tâche** : ce fichier
  seul. Aucun plan modifié, aucun code touché, aucun commit.
- **Lecture croisée** : `qa-plan-corrections-effect.md` (verdict
  conditionnel, 5 bloquants, amendements §7.1-§7.6) et
  `plan-corrections-effect-catalogue.md` (6 défauts, lots A-F).
  Skill `root-cause-debugger` : pour chaque bloquant, reproduction
  relancée, cause racine, amendement à porter **dans le plan
  d'origine par son propriétaire** avant le lot concerné, preuve de
  fermeture et tests de non-régression.
- **Sondes relancées pour ce plan** (jetables,
  `PYTHONDONTWRITEBYTECODE=1`, rien conservé) : pire cas aux plafonds
  du plan = détail **17 446 410 octets** JSON et erreurs
  `validate_params` **17 405 440 octets** (QA : 17,4 Mio, confirmé) ;
  `Simulation` = 23 effets dont **20** P1 `writable`, 2 P2, 1 P3 ;
  `list_effects(page=10**5000)`, `validate_params({10**5000: 1})`,
  `parse_registry(id=10**5000)`, `classify_param({"type": 10**5000})`
  → `ValueError` (limite 4 300 chiffres) ; JSON imbriqué 10 000
  niveaux → `RecursionError` ; nom `"\ud800"` parsé puis
  `UnicodeEncodeError` à l'encodage UTF-8 ; artefact texte avec
  `"params"` en double (`[{layer_ref}]` puis `[]`) → **P1/writable,
  0 paramètre** ; clé inconnue de 100 000 car. → message de
  100 022 car. + `path` de 100 000 ; `raw_type` de 100 000 car.
  stocké tel quel ; défaut `0.3000000009` pas `0.001` accepté P1 et
  en explicite, multiple milli `999999999.999` refusé
  `not_quantized` en explicite ; `boolean` + `quantization: "abc"`
  → P2, `integer` + `1.0` → P1 pas stocké `1.0`, `integer` + `true`
  → P2, `enum` + `min: "zzz"`/`unit: 123` → P1 silencieux, `color`
  défaut `[0.1234, 0, 0]` sans pas déclaré → P1, `number`
  `quantization: 1e308` défaut `0` → P1.

## Vue d'ensemble

| # | Bloquant (QA) | Cause racine | Amendement avant | Ferme quand |
|---|---|---|---|---|
| 1 | Borne d'octets fausse : 17,4 Mio sous les plafonds proposés (§2) | Plafonds par champ sans budget cible ; produit 512×256×128 non borné ; surfaces oubliées (`raw_type`, recopies, `summary`) | Lot E (décision budgets avant) | Budgets d'octets nommés + budget agrégé, pire cas mesuré sous budget par test |
| 2 | « Aucune exception » faux hors liste du plan (§3) | Recopie d'entrées non bornées dans messages/`repr` ; `RecursionError` non rattrapée ; périmètre non défini | Lot A | Règle anti-recopie unique + balayage systématique vert |
| 3 | Arithmétique de quantification fausse aux bords (§4) | Tolérance absolue `1e-6` sur ratio flottant conservée telle quelle ; matrice du pas incomplète | Lot B (décision arithmétique avant) | Arithmétique exacte choisie, matrice complète, défaut au pas effectif testé |
| 4 | Contrat strict fail-open : clés JSON en double, champs sans objet (§5) | Parse au niveau dict (duplication invisible) ; pas de matrice champs×type, ni alphabet, ni version négociée | Lot D | `object_pairs_hook`, matrice de pertinence, version/alphabet écrits et testés |
| 5 | Décisions « si silence » + processus (§5-§6) | Union catégorie, pas entier, plafonds structurels posés sans validation ; pas de base committée ; critères incomplets | Lots B/C/E ; base avant lot A | Points de validation explicites, chiffres corrigés (20), inventaire de tests, suite complète au lot F |

Ordre d'application : amendements 5 (gates + base) d'abord, puis
1-4 dans le plan d'origine, **puis seulement** le lot A. Aucun
bloquant n'exige de refaire le plan : ce sont les amendements ciblés
ci-dessous, un propriétaire par fichier partagé.

## 1. Défaut 5 — fixer le budget, puis dériver les plafonds (pas l'inverse)

**Cause racine.** Le plan plafonne chaque champ séparément puis
prévoit de « mesurer le pire cas et verrouiller au-dessus » : sans
budget cible, il verrouillerait 17,4 Mio et déclarerait le défaut
corrigé. S'y ajoutent les surfaces non plafonnées sondées ci-dessus
(`raw_type`, recopies d'entrée, `summary.categories`,
`unknown_category`) et l'absence de borne d'entrée/erreurs.

**Amendement au plan (lot E), dans cet ordre :**

1. **Budgets d'octets nommés, fixés avant les plafonds** (valeurs à
   valider au gate du §5, ordre de grandeur proposé, cohérent avec
   integration-d §2.1 et la page fixtures de 10 008 octets) : page
   ≤ 64 Kio, détail ≤ 256 Kio, erreurs d'un `validate_params`
   ≤ 64 Kio, `summary` ≤ 32 Kio, message/`path` unitaire ≤ 2 Kio.
   Sérialisation de mesure fixée noir sur blanc :
   `json.dumps(..., ensure_ascii=False, separators=(",", ":"))`
   encodé UTF-8 — ce qui suppose l'alphabet du §4 (pas de
   surrogates isolés), sinon la mesure elle-même lève. Si le
   branchement MCP sérialise en `ensure_ascii=True`, le budget se
   remesure dans ce mode (facteur ~2,6 sur emoji, QA §2) : un seul
   mode de référence, écrit.
2. **Budget agrégé par effet**, en plus des plafonds par champ
   (conservés comme garde-fous) : taille sérialisée du
   `detail_dict` contrôlée au parse contre le budget détail, et
   somme des longueurs d'options par effet plafonnée de façon que
   le message `invalid_enum` (qui recopie la liste, `catalogue.py`
   543-545) tienne dans le budget erreurs — ou, mieux, le message
   cesse de recopier les options (nombre + renvoi au détail),
   ce qui supprime la surface au lieu de la borner.
3. **Règle unique anti-recopie** (partagée avec le §2) : aucun
   message ni `path` ne recopie une entrée non plafonnée —
   `unknown_param`, `invalid_effect_id`/`invalid_param_id`,
   `page_out_of_range`, noms de champs inconnus : tronquer à une
   longueur nommée ou ne nommer que type + longueur. `raw_type`
   plafonné comme les autres champs (tronqué au stockage, avec
   marqueur), `unknown_category` cite au plus N catégories
   (proposé : 20) + renvoi à `summary`, `summary.categories`
   borné en nombre (compteur total + liste tronquée signalée).
4. **Entrée et erreurs bornées, ordre de contrôle écrit** :
   plafond d'octets du texte JSON avant `json.loads` (proposé :
   16 Mio) ; contrôles de longueur (`effects`, `params`,
   `options`, champs inconnus) **avant** la boucle qui les
   parcourt/classifie ; nombre d'`Issue` rapportées plafonné
   (proposé : 100) avec signalement explicite du tronquage, jamais
   100 000 erreurs pour 100 000 champs inconnus.
5. **Structurel vs P2 tranché** : recommandation inverse du plan
   pour le niveau paramètre/effet — un effet réel au-dessus d'un
   plafond provisoire devient **P2 `read_only` listé avec motif**
   (`field_too_long`/`too_many_params`/budget détail dépassé en
   motif de refus), le catalogue reste listable (esprit
   integration-d §2.2) ; structurel (catalogue `None`) réservé à
   la racine et à l'identité (registre trop gros en octets,
   `MAX_EFFECTS`, ids dupliqués/invalides). Justification du coût
   écrite dans le plan, décision au gate §5.

**Preuve de fermeture / tests** : pire cas construit aux plafonds
**et** au budget agrégé (paramètres `enum` maximaux, emoji aux
plafonds, catégories distinctes maximales) mesuré sous chaque
budget ; sondes QA (nom 100 000 car., 5 000 paramètres, clé
100 000 car., `raw_type` 100 000 car.) refusées ou tronquées avec
réponse courte assertée en octets, pas seulement en code.

## 2. Défaut 3 — règle générale anti-recopie, périmètre écrit

**Cause racine.** Les trois points du plan sont justes mais la
famille est plus large : toute recopie d'entrée non bornée dans un
message/`repr`/`str` lève (`10**5000`, sondé sur 4 surfaces) ou
gonfle la réponse (§1), et `json.loads` lève `RecursionError` sur
imbrication profonde, non rattrapée.

**Amendement au plan (lot A) :**

1. **Helper unique d'étiquette bornée** (type + longueur, ou
   tronquage à longueur nommée) utilisé par **tous** les messages
   et `path` qui nomment une entrée ; interdiction écrite de
   `str()`/`repr()`/f-string directs sur une valeur d'entrée non
   bornée, vérifiée par grep consigné au rapport du lot.
2. **`RecursionError` rattrapée** autour de `json.loads` (refus
   codé `invalid_registry`), en plus du plafond d'octets du §1.4 ;
   `import sys` mentionné pour `_is_number` borné.
3. **Périmètre du contrat écrit** : « ne lève jamais » vaut pour
   les valeurs JSON-like (issues de JSON + types Python
   équivalents : `dict/list/str/int/float/bool/None`) ; objets
   Python arbitraires (`__str__` qui lève, auto-références) hors
   contrat, dit dans le docstring — sinon la promesse est
   intestable. Les comparaisons d'alias du §4 restent dans ce
   périmètre (scalaires seulement, cf. §4.4).
4. Précisions : précédence `id`/`name` dans `classify_param`
   (première chaîne non vide, `id` d'abord, sinon `""`) ;
   `raw_type` tronqué au stockage (cf. §1.3).

**Preuve de fermeture / tests** : table « aucune exception »
étendue aux 5 sondes QA §3 + **balayage systématique** : chaque
champ de chaque entrée (`parse_registry`, `classify_param`,
`list_effects`, `get_effect`, `validate_params`) remplacé tour à
tour par `10**5000`, chaîne de 100 000 car., liste de 10 000,
`None`, dict imbriqué — aucun ne lève, tous refus codés, réponses
sous les budgets du §1.

## 3. Défaut 2 — arithmétique exacte et matrice du pas complète

**Cause racine.** `_is_quantized` hériterait de la tolérance
absolue `abs(ratio - round(ratio)) < 1e-6` : elle accepte
`0.3000000009` hors pas (flottant libre que integration-d veut
empêcher, sondé P1) et refuse le multiple milli légitime
`999999999.999` (ratio ~1e12, sondé `not_quantized`). Appliquée au
défaut (lot B), elle classerait P2 `invalid_default` des paramètres
réels à grande échelle et fausserait le compte P1/P2 en silence.

**Amendement au plan (lot B, décision au gate §5) :**

1. **Arithmétique exacte décimale** recommandée :
   `Fraction(str(value)) / Fraction(str(step))` entier ou non —
   `str()` d'un float JSON donne la représentation décimale courte
   d'origine, donc sémantique décimale exacte sans tolérance, à
   toute échelle. Alternatives écartées à écrire : tolérance
   relative (reste un flottant libre accepté), `Decimal` (équivalent
   mais contexte de précision à gérer). Conséquence documentée :
   une valeur binaire calculée (`0.1 + 0.2`) est refusée, le client
   envoie des décimaux JSON.
2. **`-0.0` normalisé en `0.0`** au stockage du défaut et dans
   `normalized` (hash stable à l'étape 4 d'integration-d).
3. **Bornes sur le pas** : `min`/`max` multiples du pas exigés,
   sinon P2 `invalid_bounds` — le détail expose des bornes que le
   client essaiera ; des bornes hors pas garantissent un refus
   incompréhensible. Risque P2 en masse si le registre réel émet
   des bornes libres : mesuré au gate §5 avant de figer.
4. **Matrice du pas complétée** (cas sondés non tranchés) :
   - `boolean`/`enum` : pas présent **validé en forme** (nombre
     fini ≥ 0, booléen exclu) puis ignoré et non stocké — `0` et
     `0.5` acceptés-ignorés, `"abc"`/`NaN`/`10**400`/`true` → P2
     `invalid_quantization`. Ni ignorance aveugle (contredit le
     contrat strict §4) ni P2 pour `0`.
   - `integer` : `1` et `1.0` acceptés, normalisés à `None`
     (aujourd'hui `1.0` stocké tel quel, sondé) ; `true` et toute
     autre valeur → P2.
   - `number`/`color`/`point` : pas dans `[1e-9, max-min]`
     (plafond haut = étendue des bornes ; `1e308` sondé P1 devient
     P2), fini, booléen exclu.
5. **Défaut vérifié au pas effectif, noir sur blanc** : y compris
   le milli par défaut quand aucun pas n'est déclaré
   (`color`/`point`/`number`) — aujourd'hui le pas par défaut est
   posé après le contrôle du défaut (`catalogue.py:315-316,
   321-322`), donc sans cette exigence le défaut 2 survit pour
   `color` sans pas (sondé P1 avec `[0.1234, 0, 0]`).

**Preuve de fermeture / tests** : les deux sondes d'échelle
(`0.3000000009` refusé, `999999999.999` accepté, en défaut **et**
en explicite), `-0.0` → `0.0` dans `normalized` et au détail,
matrice complète en table paramétrée (chaque type × pas
absent/`0`/`0.5`/`1`/`1.0`/`true`/`"abc"`/`NaN`/`1e308`), défaut
hors milli sans pas déclaré → P2 pour `color` et `point`,
invariant propriété du plan inchangé.

## 4. Défaut 4 — fermer le fail-open restant du contrat strict

**Cause racine.** Le contrat strict du plan opère au niveau dict :
la duplication de clé JSON (`"params"` deux fois, sondée → P2
disparu, P1/writable) lui est invisible, exactement la faute qu'il
prétend rendre impossible. Même famille : champs connus sans objet
ou mal typés ignorés (`min: "zzz"` sur `enum`, sondé P1), version
optionnelle et libre, alphabet des chaînes non défini (surrogate
sondé → exception déplacée chez l'appelant).

**Amendement au plan (lot D) :**

1. **Clés JSON en double rejetées** à tous les niveaux via
   `object_pairs_hook` (refus structurel codé, ex.
   `duplicate_key`, chemin nommé borné selon §2) ; idem `"version"`
   en double. Entrée dict directe : non concernée, dit.
2. **Matrice champs pertinents par type logique** : un champ connu
   mais sans objet pour le type (`min`/`max`/`unit` sur
   `boolean`/`enum`, `options` hors `enum`, `min > max` sur
   `color`/`point`, etc.) ou mal typé → refus fermé (structurel ou
   P2, une seule règle écrite, cohérente avec §1.5), jamais perdu
   en silence. La ligne `quantization` de la matrice renvoie au
   §3.4 pour ne pas se contredire.
3. **Version négociée** : `version` requise (forme liste sans
   version refusée), chaîne non vide après `strip` (`" "` refusée),
   ensemble des versions lisibles écrit (proposé : `{"1"}`),
   version inconnue → `invalid_registry` explicite plutôt que
   refus champ par champ sans diagnostic. Leniency alternative
   seulement si écrite et assumée au gate §5.
4. **Ordre d'accumulation des erreurs décrit** : par effet,
   d'abord champs inconnus + requis manquants + conflits d'alias,
   puis validations de champs, puis boucle paramètres qui
   accumule — le double signal `param:` (`unknown_effect_field` +
   `params` manquant) exige cette restructuration, le code actuel
   `continue` à la première erreur d'effet. Plafond d'`Issue` du
   §1.4 appliqué par-dessus. Asymétrie d'alias justifiée ou
   alignée : égalité d'alias comparée pour les scalaires
   (`id`/`name`, `type`/`kind`, `quantization`/`step`),
   `params`+`parameters` toujours erreur même à valeurs égales
   (pas de comparaison profonde de structures géantes, cf. §2.3) ;
   `limits` sur effet complet : avertissement conservé, ordre
   écrit.
5. **Alphabet et cohérence catégorie** : chaînes libres
   (`name`, `category`, `options`, `limits`, `unit`, `version`,
   ids) sans surrogates isolés ni caractères de contrôle C0/C1 →
   refus codé au parse (condition de la mesure d'octets §1.1) ;
   cohérence intra-registre comparée après `strip` + NFC +
   `casefold`, alignée sur le filtre du défaut 1 (aujourd'hui
   `Blur`/`blur` même slug = incohérent mais
   `Simulation`/`simulation` deux slugs = fusionnés : écart à
   fermer ou justifier) ; stockage normalisé NFC écrit. Noms de
   champs inconnus sanitisés avant `Issue` (règle §2).

**Preuve de fermeture / tests** : artefact texte à clés en double
(racine, effet, paramètre) refusé ; matrice de pertinence en table
(chaque type × champ sans objet) ; versions absente/`" "`/inconnue
refusées, `"1"` acceptée ; double signal `param:` asserté (deux
codes, un seul parse) ; nom surrogate/contrôle refusé au parse et
réponse toujours encodable UTF-8 ; `Blur`/`blur` même slug selon
la règle choisie, testée dans les deux sens.

## 5. Défaut 1 et processus — valider les décisions, corriger les chiffres

**Cause racine.** Union catégorie, pas `integer` ≠ 1 → P2, pas
`boolean`/`enum` ignoré, plafonds structurels : des choix de
contrat API MCP futur et de compte P1/P2 réel, posés « par défaut
si silence » alors que leur prix n'est visible qu'avant le lot qui
les fige. Processus : prototype non suivi par git (`??`, vérifié
pour cette tâche), critères d'acceptation incomplets.

**Amendement au plan :**

1. **Gates de validation explicites** (coordinateur/Nlox, prix
   chiffré dans le plan) : avant lot B — arithmétique §3.1,
   bornes-sur-pas §3.3, pas entier/`boolean`/`enum` §3.4 ; avant
   lot C — sémantique catégorie : union (23, aucun appel n'isole
   les 22) contre slug-exact (22/23/1 selon la casse, mais
   `casefold` rend `Simulation`/`simulation` indiscernables) ;
   avant lot E — budgets §1.1 et structurel-vs-P2 §1.5. « Si
   silence » ne s'applique plus qu'aux décisions restantes du
   tableau, nommées comme telles.
2. **Chiffres et tests du défaut 1 corrigés** :
   `Simulation + writable_only=True` = **20** (20 P1 `writable`,
   2 P2, 1 P3 `conditional` exclu — sondé), pas « 23 moins les
   P2 » = 21 ; invariant d'atteignabilité paginé jusqu'au bout
   (`page_size` réduit dans le test pour le prouver, une catégorie
   > 50 effets ne doit pas échouer à tort) ; invariant global
   aligné sur l'acquittement P3 ; message `unknown_category`
   borné (§1.3).
3. **Base committée avant le lot A** : commit du prototype et des
   documents catalogue tels quels, puis un commit par lot —
   sinon le rouge→vert par lot est invérifiable en historique et
   le premier commit embarque tout.
4. **Critères d'acceptation complétés** : inventaire de tests par
   défaut/bloquant (pas un « ordre de grandeur 25 à 35 »), suite
   complète YourCut **en critère au lot F** (le lot E exporte de
   nouvelles constantes publiques), commandes avec
   `PYTHONDONTWRITEBYTECODE=1`, budgets d'octets du §1 dans les
   critères, et critère « plafonds et matrice du pas validés
   contre les maxima du registre réel » avant tout branchement
   générateur — tant qu'il n'est pas vert, aucun statut matrice
   ne bouge (verrou dans les critères, pas seulement dans le
   non-vérifié).
5. **Limites de performance énoncées** comme assumées à 308
   effets : prédicat catégorie et `unknown_category` en
   O(effets) par appel, tri des catégories par message, `difflib`
   sur 4 096 ids à id plafonné — à réévaluer au branchement MCP,
   pas à découvrir.

**Preuve de fermeture** : gates écrits dans le plan avec décision
ou défaut assumé daté ; test `writable_only` à 20 ; historique git
base + lots lisible ; inventaire de tests coché par lot.

## Ordre amendé et acceptation

Lots A-F du plan inchangés dans leur ordre, précédés de : base
committée (§5.3), gates B/C/E (§5.1), amendements §1-§4 portés dans
le plan d'origine. Acceptation globale du plan **plus** : budgets
d'octets mesurés sous plafond au pire cas, balayage « aucune
exception » vert, sondes d'échelle et de duplication refusées/
acceptées comme écrit, suite complète YourCut verte au lot F.

## Non vérifié (explicitement)

- **Registre réel EffectCraft** non lu (comme la QA et le plan) :
  maxima réels, pas entiers, bornes hors pas, catégories — les
  budgets et plafonds proposés ici sont des ordres de grandeur à
  valider contre lui au gate, pas des mesures Craft.
- Aucun code modifié, aucun test ajouté, aucun commit par cette
  tâche ; sondes jetables citées telles quelles, suite du paquet
  non relancée ici (23/23 OK dans la QA et le plan).
- Décisions integration-d §5 et gates du §5.1 : montrés avec leur
  prix, non tranchés ici — coordinateur/Nlox.
- Sécurité au-delà du prototype (appelant MCP, scopes,
  approbation) : hors sujet tant qu'aucun outil n'est enregistré.

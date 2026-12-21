# FAQ — objections probables sur P0-1 / P0-7 / P0-9 / gel

Date : 2026-12-21. **Aucune décision n'est prise par ce fichier.**
Les « A » ci-dessous sont les recommandations des documents sources ;
le choix final appartient à Nlox. Sources : `decisions-nlox-v3.md`,
`brief-decisions-executif.md`, `message-gel-nlox.md`,
`arbitrage-p0-1-commits.md`, `plan-gel-ecritures.md`. Chiffres d'arbre
périssables : à re-mesurer au moment du gel.

## Pourquoi ne pas continuer à coder en attendant ?

Parce que chaque vague ajoute du travail local non sauvegardé et des
noms d'outils non enregistrés : le risque de perte (P0-1) et les
doublons à renommer (P0-7) grandissent sans rapprocher un branchement
prouvé. Ce qui peut continuer sans décision : lecture, analyse,
préparation du gel et de la sauvegarde.

## P0-1 — Sauvegarde du travail local

**« Pousser sur un dépôt public, c'est publier un état pas fini ? »**
Oui, c'est le prix de P0-1 A tel qu'écrit (commits découpés + push
vérifié) : l'état pré-normalisation devient public, et une branche de
sauvegarde poussée est tout aussi publique — la supprimer ensuite ne
garantit pas l'effacement côté hébergeur. Avant tout push, les portes
prévues sont : instantané figé scanné (secrets, chemins personnels,
e-mails), captures PNG exclues, inventaire des ignorés classé,
égalité mécanique entre ce qui est stagé et le manifeste,
restauration prouvée en projection. Un scan réduit le risque, il ne
le rend pas nul : si la publication de l'état gelé est inacceptable,
c'est un amendement à dire explicitement (voir question suivante).

**« Une archive privée ou des commits locaux ne suffisent pas ? »**
Une archive restée sur la VM et des commits locaux sans copie hors VM
protègent des erreurs de manipulation, pas d'une perte ou d'un
remplacement de VM ; le manifeste, lui, vérifie une copie, il ne la
reconstruit pas. P0-1 B (archive privée hors VM seule, commits plus
tard) ne couvre pas tout selon les sources et laisse le risque
principal ouvert. L'arbitrage propose aussi un hybride (archive
chiffrée + bundle git hors VM d'abord, push après transformations),
mais il ne satisfait pas la lettre de P0-1 A : il faudrait que Nlox
amende P0-1 en « sauvegarde hors VM vérifiée, push différé ».
Attention, les lettres A/B/C/D de l'arbitrage sont des sous-options
de calendrier, pas les A/B de P0-1.

**« Et si je ne réponds pas à P0-1 ? »**
Défaut fail-closed des sources : aucun codage dans l'arbre,
lecture/prototype seulement — et le risque de perte reste entier
jusqu'à une sauvegarde vérifiée hors VM.

## P0-7 — Registre canonique, gel des noms, compteur

**« 72, ça sort d'où ? Pourquoi pas un autre chiffre ? »**
« 72 » désigne trois compositions différentes dans les sources ;
aucun total ne doit être annoncé sans sa formule. P0-7 A retient :
cœur 72 exact = 38 + A–D 12 + E 19 + normalisation 1 + H 2, avec
collaboration et lots I/K hors cœur, comptés à part (total possible
≤ 91 selon inclusions), plafond dur 120 et cible maturité ~103.
P0-7 B garde l'ancienne définition « ~72 » (collaboration dedans) :
les ajouts deviennent alors un dépassement à réviser et les
enveloppes sont à replanifier. Le chiffre « 82 » est absent des
sources relues : ne pas l'utiliser sans formule écrite.

**« Hors cœur = supprimé ? »**
Non : hors cœur veut dire compté séparément, pas abandonné. La
collaboration (+13) et les lots I/K restent des enveloppes à part ;
c'est précisément pour éviter qu'un même « 72 » mélange des
périmètres différents.

**« Geler les noms, c'est ne plus jamais pouvoir renommer ? »**
Le gel porte sur les noms hérités (non renommés ; liste unique 7 ou
15 à harmoniser au gel) et sur tout nouvel enregistrement jusqu'au
registre + contrôle anti-doublon sur la matrice entière. Les alias de
migration ne sont jamais exposés au MCP. Sans décision P0-7, aucun
outil n'est enregistré, même en lecture seule, et les ~1 157 noms
proposés continuent de s'accumuler en doublons futurs.

## P0-9 — Honnêteté du compteur IA

**« Passer de 23 à 16, c'est nous tirer une balle dans le pied ? »**
Les 23 sur-vendent l'IA réelle selon les sources : export, LUFS et
normalisation ne sont pas branchés. P0-9 A = 7 rétrogradations +
2 renommages, compteur 23 → 16 **provisoires**, dont 6 à re-prouver
dès que `test_agent_loop` repasse au vert (rapporté à 3 échecs
`approval_unverified` sur 12), sinon rétrogradés à leur tour.
« 16 provisoires » n'est donc pas « 16 prouvées ». P0-9 B est plus
strict : un appel MCP direct prouvé par outil nommé, compteur 9–11.
Garder les 23 est l'option écartée par les sources.

**« Pourquoi P0-9 après P0-7 ? »**
Parce que les renommages et statuts de P0-9 doivent porter sur les
noms canoniques gelés par P0-7, sinon on corrige des statuts sur des
noms qui changeront encore. Ordre des sources : P0-1 → P0-7 → P0-9.

## Gel

**« Le gel, ça dure combien de temps ? »**
Deux gels à ne pas confondre. Le gel conservatoire (G-oui du
message) vaut en attendant la réponse de Nlox : lecture/prototype
seulement, aucun codage dans l'arbre, aucun nouvel outil enregistré,
aucun commit/push, rien dans le MCP ; sa durée n'est pas plafonnée
dans le message, elle finit par la décision ou un ordre de reprise.
Le gel d'écritures opérationnel du plan (fenêtre de manifeste +
sauvegarde) propose une cible ≤ 1 h et un plafond dur de 4 h, à
confirmer dans l'ordre de gel — jamais de dégel silencieux par
expiration : prolonger ou avorter se décide explicitement.

**« Pendant le gel, tout est arrêté, même les routines ? »**
Le périmètre proposé est l'arbre YourCut (catalogue, prototypes,
index/matrice) ; lecture, analyse et rapports hors arbre continuent.
Les automatisations touchant le périmètre doivent être listées et
mises en pause avant T0. Le gel ne sauvegarde rien par lui-même :
sans P0-1 exécuté et vérifié hors VM, le risque de perte demeure.

**« Et si je dis G-non ? »**
Alors pas de gel : il faut dire ce qui peut continuer malgré tout,
en sachant que le défaut des sources sans décisions reste
fail-closed (rien d'enregistré ni promis) et que l'arbre continue de
diverger de git.

## Réponse copiable (lettres à changer librement)

```
P0-1 A, P0-7 A, P0-9 A, G-oui
```

Ou, pour réfléchir sans perdre le filet : `G-oui, décisions plus tard`.

## Limites

Lecture documentaire des 5 sources citées, rien d'autre : aucun code,
test, scan, archive, commit, push ni appel MCP faits pour ce fichier ;
aucun compteur re-mesuré (l'arbre bouge) ; visibilité réelle du dépôt
et protections de branche non re-vérifiées ici (repris de
l'arbitrage). Passe critique : confusion possible entre les lettres
de l'arbitrage et celles de P0-1, entre les deux gels, et entre
« 16 provisoires » et « 16 prouvées » — les trois sont distinguées
explicitement ci-dessus. Ce qui ferait échouer cette FAQ chez Nlox :
qu'elle soit lue comme une décision déjà prise — d'où l'en-tête et
l'absence de toute recommandation propre à ce fichier.

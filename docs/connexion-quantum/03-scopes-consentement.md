# 03 — Scopes `quantum:yourcut:read|write` et consentement

## 1. Explication grand public (texte de référence de l'UI)

> **Autorisations YourCut**
> Quand vous connectez une IA à Quantum, vous choisissez ce qu'elle
> peut faire dans chaque service. Pour YourCut, il y a deux niveaux :
>
> **Lecture — `quantum:yourcut:read`**
> « YourCut AI — lire vos projets de montage »
> L'IA peut voir la liste de vos projets, vos timelines, vos
> médias (aperçus réduits), l'historique, l'état des rendus et les
> rapports qualité. Elle ne peut rien modifier, rien rendre,
> rien publier.
>
> **Écriture — `quantum:yourcut:write`** (inclut la lecture)
> « YourCut AI — modifier et rendre vos projets de montage »
> L'IA peut en plus préparer des modifications (coupes, effets,
> sous-titres, mixage…), créer des projets et lancer des rendus.
> **Rien n'est appliqué sans votre approbation du plan exact** :
> l'IA vous montre d'abord ce qui va changer (diff + aperçus),
> vous approuvez, seulement ensuite la modification est appliquée
> et journalisée. Importer des fichiers, rendre, générer une voix
> et publier/exporter demandent une approbation séparée à chaque
> fois — un « oui » au montage ne vaut pas « oui » à la publication.
>
> Sans aucune autorisation YourCut, les outils YourCut n'existent
> même pas pour l'IA : ils ne sont ni listés ni appelables.

Précisions que l'UI doit toujours accompagner, jamais reléguer en
petit texte :

- **Scope ≠ approbation.** Le scope est un plafond (« au maximum,
  ceci »), l'approbation est un oui par action exacte.
- **Appareil lié requis en plus.** Même avec l'écriture accordée,
  sans appareil YourCut lié au compte, l'IA reçoit
  `device_not_linked` et ne peut rien lire ni modifier.
- **`quantum:full`** inclut YourCut et tous les services. Si le
  client IA l'a obtenu, l'UI l'affiche comme tel (« Accès complet
  Quantum accordé à ce client, YourCut inclus ») plutôt que de le
  déguiser en scopes par service.
- **Aucun scope rendu/publication séparé au MVP** : rendu et
  publication sont sous `write` + approbation renforcée. Si un
  scope `quantum:yourcut:render` apparaît un jour, cet écran
  l'ajoutera comme troisième niveau, sans changer les deux autres.

## 2. Où le consentement se donne (et où il ne se donne pas)

Le consentement se donne sur **l'unique page d'auth du MCP
Quantum**, au moment où un client IA se connecte : écran existant
« Tout accepter / Tout refuser / Choisir », où YourCut apparaît
comme un service de plus, avec les libellés FR ci-dessus. Pas de
liaison service par service, pas de second écran d'auth YourCut.

Dans YourCut, l'écran « Autorisations YourCut » est donc :

- **en lecture** pour l'état accordé (par client IA si l'info est
  disponible, sinon état global du compte — dire lequel) ;
- **en écriture limitée à la réduction** (§4) ;
- **jamais** un endroit où l'on accorde ou élargit un accès :
  élargir renvoie vers la page d'auth unique.

Texte de renvoi exact : « Pour accorder ou élargir un accès,
passez par la page d'auth Quantum — la même pour Quantum AI,
Wiki-AI, Quantum Search et YourCut. [Ouvrir la page d'auth
Quantum ↗] »

## 3. Écran « Autorisations YourCut »

```text
┌────────────────────────────────────────────┐
│ ←  Autorisations YourCut                   │
│                                            │
│ Client IA : <nom du client>                │
│ (ou : État global de votre compte Quantum) │
│                                            │
│ ◉ Lecture + écriture                       │
│   quantum:yourcut:write (inclut read)      │
│   L'IA peut lire et préparer des           │
│   modifications. Chaque modification       │
│   exacte demande votre approbation.        │
│                                            │
│ ○ Lecture seule                            │
│   quantum:yourcut:read                     │
│   L'IA peut voir vos projets, rien         │
│   modifier.                                │
│                                            │
│ ○ Aucun accès                              │
│   Les outils YourCut disparaissent pour    │
│   cette IA. (Équivaut à révoquer l'accès   │
│   YourCut de ce client.)                   │
│                                            │
│ [ Appliquer la réduction ]                 │
│                                            │
│ Pour accorder ou élargir : page d'auth     │
│ Quantum unique ↗                           │
│                                            │
│ ── Détail technique ──                     │
│ Outils en lecture : project_list, …        │
│ Outils en écriture : plan_preview, …       │
└────────────────────────────────────────────┘
```

Règles :

- Le niveau courant est coché ; seuls les niveaux **inférieurs ou
  égaux** sont sélectionnables. Un niveau supérieur est affiché
  désactivé avec la raison (« À accorder sur la page d'auth
  Quantum »), jamais caché : l'utilisateur doit voir ce qui existe.
- « Détail technique » replié par défaut : listes d'outils par
  scope issues de `yourcut/mcp/scopes.py` (16 lecture, 22 écriture
  dont `plan_preview` en écriture bien qu'il ne modifie rien —
  l'expliquer : « plan_preview prépare une modification, il exige
  donc l'écriture »), approbations renforcées signalées.
- Si `quantum:full` est accordé : bandeau « Ce client a l'accès
  complet Quantum (quantum:full). Réduire YourCut ici le fera
  passer à des autorisations par service. » La réduction
  full → par service est permise (contrat local) ; l'inverse non.
- État inconnu/hors ligne : niveaux affichés depuis le dernier
  état connu, daté, boutons de réduction désactivés avec la raison
  (« Réduction impossible hors ligne : elle doit être confirmée »)
  — sauf révocation d'appareil locale, toujours possible (04).

## 4. Réduction de scopes (dans YourCut)

- Effet **immédiat** après confirmation, sans ré-appairage, sans
  redémarrage : les outils au-dessus du nouveau niveau cessent
  d'être listés/appelables pour le client concerné.
- Confirmation explicite avant application, avec les conséquences
  concrètes : « Passer en lecture seule ? L'IA ne pourra plus
  préparer ni appliquer de modification. Les rendus en cours
  continueront jusqu'à leur fin ; aucun nouveau rendu ne pourra
  être lancé par l'IA. »
- Un plan préparé (`plan_preview`) mais pas encore appliqué au
  moment de la réduction devient inapplicable : l'UI le dit dans
  le journal (« Plan expiré : autorisation réduite »), l'IA reçoit
  `insufficient_scope`.
- Réduire à « Aucun accès » = retirer les scopes YourCut du
  client ; ce n'est pas la révocation d'appareil (04), qui coupe
  l'appareil pour tous les clients. L'UI distingue les deux et
  propose le lien vers l'autre action.
- Jamais de réduction silencieuse ni d'élargissement déguisé :
  toute tentative d'élargissement via cet écran est refusée par
  construction (contrat local `scope_escalation`) et l'UI affiche
  le renvoi page d'auth, pas une erreur technique brute.

## 5. Erreurs de scope côté IA, traduites côté UI

Quand une IA se heurte à un scope manquant, elle reçoit
`insufficient_scope` avec le scope nommé. L'utilisateur peut voir
la trace dans le journal YourCut : « <Client IA> a essayé de
modifier un projet sans l'autorisation d'écriture. Refusé. »
+ action « Voir les autorisations ». Aucune notification
push intrusive pour un refus ; le journal suffit, sauf refus
répétés (≥ 3 en 10 min) → bandeau discret sur l'écran Connexion.

## 6. Consentement et autres services

Le même écran de consentement de la page d'auth couvre
`quantum:chat:*`, `quantum:wiki:*`, `quantum:search:*` (et les
services techniques). YourCut ne ré-affiche pas ces choix en
édition : il les montre en état (01 §2.3) et renvoie à la page
d'auth pour les modifier. Une seule page, un seul endroit où
l'on accorde — c'est la directive grand public, l'UI la rend
visible au lieu de la contourner.

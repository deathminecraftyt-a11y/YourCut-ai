# 01 — Écrans et parcours : état de l'écosystème Quantum

## 1. Points d'entrée (navigation)

L'écran « Connexion Quantum » est un écran de premier niveau, pas un
réglage caché : c'est lui qui répond à « mon IA peut-elle piloter
mon montage, oui ou non, et pourquoi ».

| Surface | Entrée | Libellé exact |
|---|---|---|
| Web/PWA (`yourcut/web`) | Barre latérale / menu, section « Quantum » | « Connexion Quantum » |
| Apps Craft (Montage/Effets/Audio) | Réglages → section « IA / MCP » | « Connexion Quantum » |
| Accueil YourCut, si appareil non lié | Carte d'état (dismissible, réapparaît si l'état change) | « YourCut n'est pas encore lié à votre compte Quantum » + bouton « Lier cet appareil » |
| Erreur `device_not_linked` renvoyée à une IA | L'IA propose l'appairage ; l'utilisateur ouvre YourCut | Même écran, section appairage mise en avant (deep link interne `#/connexion/appairage`) |

Deep links internes stables (web et natif, même sémantique) :

```text
#/connexion                état écosystème + cet appareil
#/connexion/appairage      saisir/scanner un code
#/connexion/scopes         détail des scopes accordés
#/connexion/appareils      appareils liés, pause, révocation
#/connexion/journal        journal des actions IA (lecture)
```

Règles : un deep link n'exécute jamais d'action (pas d'appairage,
pas de révocation par simple ouverture d'URL) ; le code d'appairage
ne transite jamais dans l'URL, le titre de page, l'historique ou les
logs.

## 2. Écran principal « Connexion Quantum »

Ordre vertical strict (mobile d'abord, 390 px) :

```text
┌────────────────────────────────────────────┐
│ ←  Connexion Quantum                       │
│                                            │
│ [Bandeau préparation locale, si applicable]│
│                                            │
│ COMPTE QUANTUM                             │
│ ● Connecté — <nom affiché du compte>       │
│   Un seul compte pour tout Quantum.        │
│   [Gérer sur la page d'auth Quantum ↗]     │
│                                            │
│ CET APPAREIL                               │
│ ● Lié — « Tablette de Nlox » (Android)     │
│   Lié le 21 déc. 2026 · expire le …        │
│   Session IA : en cours   [Pause] [Arrêter]│
│   [Appareils et révocation]                │
│                                            │
│ ÉCOSYSTÈME QUANTUM          [Actualiser]   │
│   Dernière vérification : il y a 2 min     │
│ ┌────────────────────────────────────────┐ │
│ │ Quantum AI      Lecture + écriture  ●  │ │
│ │ Wiki-AI         Lecture             ●  │ │
│ │ Quantum Search  Non connecté        ○  │ │
│ │ YourCut AI      Lecture + écriture  ●  │ │
│ │   └ cet appareil lié ✓                 │ │
│ └────────────────────────────────────────┘ │
│   Autres services (Hub, Releases,          │
│   Écosystème) ▸                            │
│                                            │
│ CE QUE L'IA PEUT FAIRE DANS YOURCUT        │
│   Lire vos projets · Modifier après votre  │
│   approbation de chaque plan exact.        │
│   [Détail des autorisations]               │
│                                            │
│ [Journal des actions de l'IA]              │
└────────────────────────────────────────────┘
```

Variante **appareil non lié** (état de départ, le plus important à
soigner) — la section « Cet appareil » passe en premier et devient
l'action principale, sans masquer le reste :

```text
┌────────────────────────────────────────────┐
│ ←  Connexion Quantum                       │
│                                            │
│ CET APPAREIL N'EST PAS ENCORE LIÉ          │
│ Tant qu'il n'est pas lié, aucune IA ne     │
│ peut lire ni modifier vos projets, même    │
│ avec votre compte Quantum connecté.        │
│ État renvoyé aux IA : device_not_linked    │
│                                            │
│ [ Lier cet appareil ]                      │
│   Code ou QR donné par votre IA ou par la  │
│   page d'auth Quantum. 10 minutes, usage   │
│   unique. Aucun mot de passe demandé ici.  │
│                                            │
│ COMPTE QUANTUM                             │
│ ● Connecté — <nom affiché du compte>       │
│   (ou : ○ Non connecté — [Se connecter     │
│    sur la page d'auth Quantum ↗])          │
│                                            │
│ ÉCOSYSTÈME QUANTUM … (idem, YourCut =      │
│ « Non connecté — appareil non lié »)       │
└────────────────────────────────────────────┘
```

### 2.1 Section « Compte Quantum »

Trois états seulement, jamais d'ambiguïté :

| État | Affichage | Action |
|---|---|---|
| Connecté | Nom affiché du compte (jamais l'adresse e-mail complète si un nom existe ; sinon e-mail masqué `n•••@exemple.fr`), « Un seul compte pour Quantum AI, Wiki-AI, Quantum Search et YourCut. » | « Gérer sur la page d'auth Quantum ↗ » (navigateur système) |
| Non connecté | « Vous n'êtes pas connecté à Quantum sur cet appareil. YourCut fonctionne en local ; la liaison à une IA demande votre compte Quantum. » | « Se connecter sur la page d'auth Quantum ↗ » + note « Vous allez quitter YourCut. Aucun mot de passe n'est saisi dans YourCut. » |
| Inconnu / hors ligne | « État du compte inconnu : pas de connexion réseau. Dernier état connu : … (il y a X). » | « Réessayer » |

Interdits : champ mot de passe, champ e-mail, bouton « Créer un
compte YourCut », choix entre plusieurs comptes Quantum, sélecteur
de serveur/MCP.

### 2.2 Section « Cet appareil »

Affiche, quand l'appareil est lié : nom modifiable de l'appareil,
plateforme, date d'appairage, date d'expiration (90 jours dans la
préparation MCP ; le contrat local autorise jusqu'à 366 jours —
l'UI affiche la date réelle renvoyée, jamais une durée supposée),
dernière activité IA, état de session (`en cours` / `en pause` /
`arrêtée`), empreinte publique courte (voir 02 §5).

Avertissement d'expiration : à J-7 puis J-1, bandeau non bloquant
« La liaison de cet appareil expire le <date>. Reliez-le pour
continuer à piloter YourCut depuis votre IA. » + bouton
« Relier cet appareil » (nouvel appairage, l'ancien reste actif
jusqu'à confirmation du nouveau ou révocation explicite).

### 2.3 Section « Écosystème Quantum »

Les quatre services grand public d'abord, dans cet ordre fixe :
**Quantum AI** (`chat`), **Wiki-AI** (`wiki`),
**Quantum Search** (`search`), **YourCut AI** (`yourcut`).
Les services techniques (`hub`, `releases`, `ecosystem`) sont dans
un repli « Autres services », même présentation.

Chaque ligne : nom du service, badge d'état, et — pour YourCut et
Quantum Search — la mention d'appareil (« cet appareil lié ✓ » /
« appareil non lié »), car un scope accordé sans appareil lié ne
donne aucun accès réel.

Badges (texte + icône + couleur, jamais la couleur seule) :

| État interne | Badge FR | Sens affiché au tap (détail) |
|---|---|---|
| `write` | « Lecture + écriture » | « L'IA peut lire et, après votre approbation de chaque action exacte, modifier. » |
| `read` | « Lecture seule » | « L'IA peut lire, elle ne peut rien modifier. » |
| `not_connected` | « Non connecté » | « Aucun accès accordé pour ce service. » + comment l'accorder (page d'auth unique) |
| `revoked` | « Révoqué » | « L'accès a été révoqué le <date>. Un nouvel appairage/consentement est nécessaire. » |
| `expired` | « Expiré » | « L'autorisation a expiré le <date>. Reconnectez-vous pour la renouveler. » |
| inconnu/hors ligne | « État inconnu » | « Impossible de vérifier (hors ligne). Dernier état connu : … » — jamais converti en « connecté » ni en « non connecté » |

Source et fraîcheur toujours visibles : « Dernière vérification :
<heure relative> » + bouton « Actualiser ». En mode préparation
locale, la source est dite : « État local de préparation — le MCP
Quantum final n'est pas encore branché, ces états ne prouvent pas
un accès distant. »

Tap sur une ligne → écran détail du service : libellés de
consentement exacts (`CONSENT_LABELS_FR`), scopes techniques
(`quantum:chat:read`, …) en texte secondaire copiable, date
d'octroi si connue, lien « Modifier sur la page d'auth Quantum ↗ ».
YourCut a en plus son écran scopes dédié (03).

### 2.4 Section « Ce que l'IA peut faire dans YourCut »

Résumé en langage clair, dérivé des scopes réels (jamais un texte
marketing fixe) :

- Aucun scope : « Aucune IA n'a accès à vos projets YourCut. »
- Lecture : « L'IA peut voir vos projets, timelines, aperçus et
  rapports qualité. Elle ne peut rien modifier. »
- Écriture : « L'IA peut préparer des modifications et des rendus.
  Rien n'est appliqué sans votre approbation du plan exact.
  Importer des fichiers, rendre, générer une voix et publier
  demandent une approbation séparée à chaque fois. »
- Appareil non lié (quel que soit le scope) : préfixe obligatoire
  « En théorie, selon vos autorisations — mais cet appareil n'est
  pas lié, donc en pratique l'IA ne peut rien lire ni modifier
  (device_not_linked). »

## 3. Écrans secondaires

| Écran | Rôle | Fichier |
|---|---|---|
| Appairage (code/QR + confirmation) | Lier cet appareil au compte | 02 |
| Autorisations YourCut (scopes) | Lire/réduire les scopes, comprendre read/write | 03 |
| Appareils et révocation | Tous les appareils du compte, pause, révocation | 04 |
| Journal des actions de l'IA | Qui a fait quoi, plan hash, révision avant/après, refus | §4 ci-dessous |
| Détail d'un service écosystème | Scopes et état d'un service non-YourCut | §2.3 |

## 4. Journal des actions de l'IA (lecture seule)

Liste chronologique inverse, filtrable (Tout / Modifications /
Rendus / Refus), chaque entrée : date/heure locale, client IA si
connu, action en FR (« Raccourcir l'intro de 2 s »), projet,
révision avant → après, statut (appliqué / refusé / expiré /
en attente d'approbation), `plan_hash` tronqué copiable.
Aucune action destructive depuis le journal ; « Annuler cette
modification » renvoie vers l'historique du projet (undo existant),
pas vers un mécanisme parallèle. État vide honnête : « Aucune action
d'IA pour le moment. Quand une IA lira ou modifiera un projet,
chaque action apparaîtra ici. »

## 5. Responsive et surfaces

- **390 px (téléphone)** : colonne unique, sections empilées dans
  l'ordre du §2, action principale pleine largeur, cibles ≥ 44 px.
- **800 px (tablette)** : deux colonnes — gauche compte + appareil,
  droite écosystème + autorisations ; journal pleine largeur.
- **1280 px (bureau)** : même grille, largeur de contenu plafonnée
  (≈ 1100 px), écosystème en grille 2×2 des quatre services.
- **Apps Craft natives** : même arborescence et mêmes textes dans
  Réglages → IA / MCP ; le scanner QR n'existe que si une caméra
  est disponible, sinon saisie du code seule (02 §3).
- Style : bleu royal translucide Quantum (tokens
  `yourcut/theme/quantum.royal.json`, clair et sombre), aucune
  mascotte, aucun néon ; badges d'état avec icône + texte, contraste
  AA minimum (détail en 06).

## 6. Parcours de référence (résumé)

```text
Première liaison :
  Accueil (carte non lié) → Connexion Quantum → Lier cet appareil
  → code/QR (02) → confirmation du compte → succès
  → retour Connexion Quantum, YourCut = « Lecture + écriture ·
    cet appareil lié ✓ », écosystème à jour.

Vérification quotidienne :
  Connexion Quantum → écosystème + fraîcheur → (option) journal.

Incident (appareil perdu / doute) :
  Connexion Quantum → Appareils et révocation → Révoquer (04)
  → état « Révoqué » partout, IA en device_not_linked.

Réduction d'accès :
  Connexion Quantum → Autorisations → passer en lecture seule (03)
  → effet immédiat, sans ré-appairage.
```

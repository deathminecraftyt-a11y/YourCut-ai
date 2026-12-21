# Plan de correction — thème clair Montage cassé (sans appliquer)

Date : 2026-12-21. Zone exclusive : ce fichier uniquement.
**Aucun code modifié, aucun commit/push, aucun MCP, aucune capture produite
dans cette tâche.** Ce plan dit à l'équipe propriétaire de `craft/` quoi
vérifier, dans quel ordre corriger, et quelle preuve pixel avant/après
clôt le bug. Il ne prouve pas que le clair marche.

Sources relues : `protocole-captures-finales.md` (présent, §1/§3/§6/§7),
`p1-interface.md`, `theme-clair-gate-sim.md`,
`docs/captures-linux/RAPPORT-CLAIR-SOMBRE.md` (mesures 2026-12-21 12:53),
lecture seule du code à HEAD `1709a71` + arbre de travail du moment
(d'autres agents modifient `craft/` en parallèle : **revérifier les
numéros de ligne et l'état du diff avant de patcher**).

## 1. État prouvé « avant » (mesures, pas opinions)

Xvfb 1600×1000, rendu logiciel, HOME/config isolés, `--demo` :

| App | Sombre (lum. moy. / % >180) | Clair (lum. moy. / % >180) | Δ | Verdict |
|---|---|---|---|---|
| Montage | 28,6 / 1,3 % (`10-montage-sombre.png`, SHA256[:16] `0d04ad39724a6afe`) | 34,0 / 2,2 % (`11-montage-clair.png`, `fb40b773d6a2c123`) | **+5,4** | **cassé** : `appearanceMode: "light"` persisté, rendu bleu nuit |
| Effets | 21,3 / 0,9 % | 192,3 / 79,9 % | +171,0 | OK bureau |
| Audio | 50,8 / 6,7 % | 208,4 / 86,4 % | +157,6 | OK bureau |

Le thème clair existe : `quantum-royal.json` (embarqué
`craft/filmcraft/crates/ui-egui/src/quantum-royal.json` et
`yourcut/theme/quantum.royal.json`, mêmes valeurs relues) porte une vraie
variante `light` (`surface.background #e8effc`, `surface.panel #f4f7fe`,
`text.normal #0f172a`) et `dark` (`#060a14` / `#0d1426` / `#f8fafc`),
contrastes AA vérifiés en test pur (`theme-clair-gate-sim.md`). Donc :
**ne pas « corriger » en éclaircissant les tokens sombres** ; c'est la
sélection/application du mode qui casse, pas la palette.

Écart entre sources à trancher (voir §2, H0) : le rapport captures
attribue le bug à `ThemePair { light: quantum.royal, dark: quantum.royal }`
(« le même thème sombre sert les deux modes »), `p1-interface.md` répond
que c'est normal si le résolveur choisit la variante par mode. Les deux
ne peuvent pas être la cause racine unique ; le plan vérifie la chaîne
entière au lieu de choisir un récit.

## 2. Causes à vérifier (hypothèses ordonnées, chacune falsifiable)

Pour chaque hypothèse : ce qui la confirmerait, ce qui l'éliminerait,
où regarder. Aucune n'est tenue pour prouvée par ce document.

### H1 — Le slot écrit dans le suite store est rejeté (`NotFound`) — piste la plus précise dans l'arbre actuel

Le correctif **non commité** qui circule dans
`craft/filmcraft/crates/ui-egui/src/appearance.rs` (diff d'arbre au
moment de la lecture : ~183 lignes touchées dans ce fichier) affirme,
commentaires et test `a_light_appearance_mode_seeds_and_is_followed` à
l'appui : `theme_for()` écrivait l'id `quantum.royal` lui-même dans le
store ; or ce thème est embarqué dans l'app, ni built-in de la suite ni
thème de bibliothèque, donc le store rejette le seed et chaque choix de
thème (`NotFound`), la sélection acceptée reste vide → défaut sombre,
`appearance.lastSuite` reste `null`, quel que soit `appearanceMode`.
Le correctif écrit la sentinelle app-default
(`craft::theme::APP_DEFAULT`), que `root_env()` résout en
`quantum.royal`.

- **Confirmer** : sur le binaire d'avant correctif, profil vierge +
  `appearanceMode=light` → journaliser/observer le rejet du store,
  `lastSuite` toujours `null` après lancement, sélection acceptée vide.
  Sur le binaire corrigé : seed accepté, `lastSuite` rempli, mode
  accepté = `Light`.
- **Éliminer** : si l'ancien binaire accepte le seed (sélection non
  vide, mode `Light`) et rend quand même sombre, H1 n'est pas (ou pas
  seule) la cause → passer à H3/H4.
- **Vigilance** : ce correctif n'a été ni exécuté ni capturé dans cette
  tâche ; son test unitaire, même vert, n'est pas une preuve pixel
  (evidence-based-completion). Ne pas empiler une deuxième logique
  par-dessus : le relire, le prouver ou le remplacer, pas les deux.

### H2 — Deux sources de vérité : pref `appearanceMode` vs suite store

`appearance.appearanceMode` (pref, écrivable en headless `prefs.set` ou
en éditant `preferences.json`) et le suite theme store
(`open_store` / `save_accepted` / `follow_mode_pref` / `seed_change`
dans `appearance.rs`, copie sauvée `appearance.lastSuite`). Historique
relu : les vieilles prefs ne sèment le store qu'une fois, quand il est
vide ; ensuite le store gagne, et un changement extérieur pouvait être
silencieusement ignoré — exactement le symptôme mesuré. Le correctif
d'arbre ajoute le miroir du mode accepté dans la pref
(`save_accepted`) et la reprise d'un changement extérieur au premier
frame (`follow_mode_pref`, après lecture de la sélection suite).

- **Confirmer** : les 4 combinaisons (pref clair/sombre × store
  clair/sombre, y compris profil cassé réel `light` + store sombre)
  convergent toutes vers un seul mode affiché = mode relu après coup,
  sans toucher aux réglages.
- **Éliminer / borner** : si le profil vierge clair échoue déjà (H1),
  H2 n'explique pas tout ; H2 explique les profils déjà lancés.
- Cas limites à exercer : `auto`/`system` (OS clair puis sombre, OS
  sans réponse), valeur pref inconnue/corrompue, `lastSuite` effacé
  mais pref non-défaut, `colorTheme` legacy (`darkest`/`dark`/`light`)
  désaligné de `appearanceMode`, changement fait par une autre app de
  la suite pendant que Montage est fermé (ne pas « combattre » ce choix
  au redémarrage — le correctif d'arbre prétend le gérer, à prouver).

### H3 — La chaîne mode → tokens retombe sur sombre quelque part

`defaults()` : `ThemePair { light: quantum.royal, dark: quantum.royal }`,
`mode: ModeChoice::Dark` par défaut. `root_env()` doit choisir
`chosen.theme.slot(mode)` puis résoudre la variante `light` du thème ;
`app_root_env()` doit injecter le thème embarqué
(`library_theme(quantum_theme())`) puisque `quantum.royal` n'est pas un
built-in suite. Un seul maillon qui retombe sur `Dark`, sur le thème
suite par défaut (parse du JSON embarqué en échec → repli silencieux
journalisé), ou sur les `seeds` sombres (`seeds.neutral #0b1222`)
repeint sombre par-dessus un mode clair correct.

- **Confirmer/éliminer** : exporter/loguer, en mode clair forcé, le
  mode résolu, l'id de thème résolu et 2–3 tokens effectifs
  (`surface.background`, `surface.panel`, `text.normal`) ; ils doivent
  valoir `#e8effc` / `#f4f7fe` / `#0f172a` (± voile/orbes au rendu,
  exacts dans l'export). Si l'export est clair et le pixel sombre →
  H4. Si l'export est sombre → maillon fautif localisé par dichotomie
  (sélection acceptée → `root_env` → variante → tokens).
- Vérifier aussi les variantes `apps.filmcraft.light/dark` : relues
  ici, `apps.filmcraft.light` ne porte ni `accent.solid` ni
  `text.on_accent` (la racine `light` les porte). Si le résolveur
  préfère le pin par app et retombe sur des défauts sombres pour les
  tokens absents, l'accent/texte-sur-accent peut rester sombre même
  fond clair — compléter le pin ou exporter les tokens racine
  (`theme-clair-gate-sim.md` refuse déjà cet export incomplet).

### H4 — Le fond royal peint sombre par-dessus / derrière des panneaux clairs (ou l'inverse)

`appearance/background_render.rs::paint()` lit `chosen.mode` et peint
le fond (royal/couleur/photo) sur la couche arrière, appelée depuis
`follow_mode_pref` en tête de frame. Deux échecs possibles : fond
sombre sous panneaux clairs (Δ luminance plombé, voile illisible), ou
fond clair sous panneaux sombres (le Δ passe, l'écran reste cassé —
le piège « luminance qui passe, texte illisible » du protocole §8).

- **Confirmer/éliminer** : captures E2/E3 clair relues à l'œil +
  échantillons pixel fond/panneau/texte séparés (§4), pas la seule
  moyenne. Vérifier l'ordre de peinture (fond avant shell), le mode
  `System` sans réponse OS (repli clair dans `paint()` comme dans
  `root_env()` — cohérence à prouver, pas à supposer), plein écran
  programme (fond neutre, moniteur opaque sombre légitime).

### H5 — Régression croisée Effets/Audio et PWA

Effets/Audio clairs sont OK en prefs fichier bureau ; leur aller-retour
`prefs.set` headless → GUI n'est pas prouvé, et le clair PWA partiel ne
prouve pas la GUI (protocole §8). Si le correctif touche du code partagé
(store suite, format de thème, sentinelle), les deux autres apps et la
PWA Montage peuvent régresser en silence.

- **Vérifier** : même matrice minimale (§4) sur Effets/Audio avant/après
  correctif ; verdicts séparés par surface, jamais compensés.

## 3. Correction demandée (ordre, par le propriétaire de `craft/`)

1. **Geler l'« avant »** : binaire/commit/SHA256 de l'artefact cassé,
   captures et prefs du §1 conservées telles quelles (échecs jamais
   écrasés, protocole §2). Toute série « après » est nouvelle et datée.
2. **Trancher H1 d'abord** (rejet store) sur binaire réel, journal à
   l'appui. Si confirmé : une seule écriture de slot acceptée par le
   store (sentinelle app-default résolue par `root_env`, ou enregistrement
   réel du thème en bibliothèque — choisir une voie, documenter pourquoi,
   pas les deux). Le correctif d'arbre existant est le candidat à
   prouver, pas un acquis.
3. **Source unique du mode** : store = vérité ; `appearanceMode` = miroir
   en lecture/écriture extérieure repris explicitement
   (`follow_mode_pref`), jamais ignoré en silence ni gagnant en silence.
   `prefs.set appearance.appearanceMode` doit aboutir au même état que
   Réglages ▸ Apparence. Pas de troisième état (`colorTheme` legacy
   aligné ou retiré de l'API, migration lue).
4. **Migration des profils déjà cassés** : `appearanceMode=light` + store
   sombre (et symétrique) converge au premier lancement corrigé, sans
   geste utilisateur ; profil vierge et profil d'une autre app suite
   inclus. Tester ces profils précis, pas seulement un HOME vierge.
5. **Bascule en session** sombre → clair → sombre depuis
   Réglages ▸ Apparence, sans redémarrage, fond royal et panneaux
   suivant le même mode à chaque étape (H4).
6. **Compléter ou contourner le pin `apps.filmcraft.*`**
   (`accent.solid`, `text.on_accent`) pour que l'export de tokens passe
   la garde `theme_clair_gate_sim` ; ne pas réintroduire
   `text-muted #64748B` sur panneau (échoue AA : 4,44:1 clair,
   3,85:1 sombre — garde simulée).
7. **Ne pas toucher à la palette** pour faire passer le Δ : variante
   `light` inchangée sauf preuve contraire token par token ; moniteur
   et scopes restent opaques et neutres sombres dans les deux modes.

## 4. Preuves pixel avant/après (le critère de clôture)

Référence : `protocole-captures-finales.md` §2 (conditions), §3
(matrice), §6 (manifeste/hash), §7 (acceptation). Ici, le sous-ensemble
qui clôt **ce** bug ; la série « finale » complète (216 captures +
fonds + accessibilité) reste due ensuite et n'est pas remplacée par ce
plan.

### 4.1 Conditions identiques avant/après

Artefact nommé (version + commit + SHA256 du binaire ; capturer
l'artefact livré, pas un build local différent), profil isolé décrit
(HOME vierge **et** profil cassé connu), même projet démo (hash joint),
même frame en pause (timecode noté), langue `fr_BE.UTF-8` + pref `fr`,
PNG brut non retouché, prefs relues jointes (expurgées) après chaque
bascule, stderr de lancement joint. Échecs conservés et listés.

### 4.2 Matrice minimale de clôture (Montage GUI d'abord)

| Axe | Valeurs obligatoires |
|---|---|
| Écrans | E1 accueil/projet démo, E2 éditeur (timeline/moniteur visibles), E3 Réglages ▸ Apparence + Fond |
| Tailles | 1600×1000 (comparable à l'« avant ») + 1366×768 ; téléphone/tablette GUI = `N/A-surface` justifié si la surface n'existe pas, jamais fenêtre réduite déguisée |
| Modes | sombre → clair → sombre **en session** (E2 bureau) ; clair par `prefs.set` headless puis GUI ouverte ; clair par pref fichier ; `auto`/`system` si disponible |
| Profils | vierge ; cassé (`appearanceMode=light`, store sombre) ; store clair + pref sombre |
| Non-régression | mêmes écrans/modes sur Effets et Audio (bureau) ; PWA Montage verdict séparé |

### 4.3 Seuils (tous requis, par écran E1–E3)

1. **Clair réel** : Δ luminance moyenne clair − sombre **≥ 30** (0–255)
   **et ≥ 40 % de pixels de luminance > 180** en clair. Référence
   cassée : Δ +5,4 / 2,2 %. Moniteurs/timeline légitimement sombres :
   masque de mesure joint et figé avant mesure si utilisé, jamais
   ajusté après coup pour passer.
2. **Tokens au pixel** : au moins un échantillon fond/panneau proche
   (±24/canal, translucidité/orbes compris) de `surface.background`
   `#e8effc` / `surface.panel` `#f4f7fe` en clair ; **aucun** fond
   `#060a14` en clair hors moniteurs. Échantillonner aussi le texte
   (contraste rendu ≥ 4,5:1 texte normal, ≥ 3:1 large/icônes — le Δ
   seul ne clôt pas, protocole §5/§8).
3. **Hash** : SHA256 clair ≠ sombre à écran/taille/fond égaux ; retour
   sombre = hash de la référence sombre ou écart expliqué et mesuré
   (horloge/frame). Deux captures identiques ne comptent jamais comme
   deux preuves. `sha256sum -c` sur le manifeste rejoué par un autre
   agent/personne, résultat joint.
4. **Persistance** : thème demandé = thème relu dans les prefs **et**
   mode accepté du store après chaque capture ; relance app → même
   thème ; clair/sombre indépendants pour le fond choisi.
5. **Gardes pures en plus, jamais à la place** : gate pixel
   `p1_interface/` (`verdict_clair_sombre`, retour sombre, tokens AA)
   et garde `theme_clair_gate_sim` (6 contrôles) verts sur l'export
   réel de l'app corrigée — un test pur vert sans capture reste un
   indice, pas une preuve.
6. **Journaux** : aucun rejet store, aucune erreur stderr nouvelle
   pendant la série ; tout warning listé avec disposition.

Un seul seuil en échec = bug non clos, série rapportée
« intermédiaire » avec la liste exacte des cases en échec.

## 5. Risques (passe critique)

- **Faux positif luminance** : fond clair + panneaux/texte sombres ou
  illisibles passe le Δ et échoue l'utilisateur → échantillons
  fond/panneau/texte + relecture humaine E2/E3 obligatoires (§4.3.2).
- **Miroir qui écrase un choix extérieur** : `save_accepted` mirant le
  mode accepté dans la pref peut effacer un `prefs.set light` fait app
  fermée avant que `follow_mode_pref` le voie (le correctif d'arbre
  prévoit une exception « outside change » : la prouver par le profil
  `lastSuite` nul + pref `light`, et le cas pref `dark` par défaut
  contre choix suite fait ailleurs).
- **Combat entre apps de la suite** : Montage « corrigeant » au
  démarrage un mode choisi dans Effets/Audio (ou l'inverse) → cas
  croisé explicite dans la matrice, pas seulement Montage seul.
- **Sentinelle mal résolue ailleurs** : tout autre lecteur du slot
  (PWA, CLI, export, autre app) qui ne connaît pas la sentinelle
  app-default peut retomber sur un thème par défaut différent →
  grep des lecteurs du slot + capture PWA séparée.
- **Migration destructive** : renommer/déplacer prefs ou store sans
  reprise casse les profils existants (même famille de risque que
  l'identité `.fcproj`/dossier prefs, `p1-interface.md` §5) → lecture
  de l'ancien état prouvée sur profil cassé réel, sauvegarde avant
  migration.
- **Seuils calibrés bureau** : 30/40 % viennent de 3 apps × 1 taille ;
  au téléphone les moniteurs pèsent plus → masque documenté, jamais
  seuil abaissé en silence (protocole §9).
- **Translucidité/fond personnalisé** : contraste mesuré sur le
  composite rendu, zone locale défavorable d'une photo/vidéo incluse,
  voile ≥ 0,45 visible ; un fond utilisateur extrême peut recasser un
  clair « prouvé » sur fond royal par défaut (protocole §4).
- **Performance** : fond royal animé + repaint par frame
  (`follow_mode_pref` crochet unique) — vérifier absence de boucle de
  repaint/bascule de mode en session longue, reduced-motion figé.
- **Arbre partagé** : correctif non commité + autres agents sur
  `craft/` = risque de patcher sur une base périmée ou de dupliquer la
  logique ; resynchroniser et relire le diff juste avant d'appliquer,
  un seul propriétaire pour `appearance.rs` pendant la correction.
- **« Fait » sur `main` ≠ livré** : clôture uniquement sur l'artefact
  livré nommé au manifeste ; appareil réel de Nlox (E2 clair/sombre au
  minimum) avant de dire « final » au sens produit — Xvfb ne prouve ni
  GPU, ni tactile, ni lecteur d'écran.

## 6. Non vérifié par ce plan (explicite)

- Aucune capture, aucun lancement d'app, aucun test exécuté ici ; les
  chiffres « avant » sont ceux des rapports cités, non rejoués.
- H1–H5 sont des hypothèses à falsifier sur binaire réel ; en
  particulier l'affirmation « store rejette `quantum.royal` » vient des
  commentaires/tests du correctif d'arbre non commité, non d'une
  exécution observée dans cette tâche.
- État exact de l'arbre au moment de l'application (diff, lignes,
  correctif déjà commité ou remplacé) : à revérifier par l'équipe
  `craft/` ; ce plan peut être périmé sur les numéros de ligne dès le
  prochain push parallèle.
- PWA, téléphone/tablette natifs, Wayland/GPU réel, fonds
  photo/vidéo/trend rendus, accessibilité lecteur d'écran : hors
  clôture de ce bug, dus dans la série finale du protocole.
- MCP `yourcut.*` : en dernier, comme décidé ; rien ici ne l'expose.

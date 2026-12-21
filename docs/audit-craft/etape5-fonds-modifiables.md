# Étape 5 agent 2/3 — Fonds personnalisables YourCut

Skill : `design-premium` (8 règles). Préparation seulement, aucun code
modifié, aucun push. Base auditée : clone FilmCraft dans
`.cache/audit/filmcraft` (EffectCraft/SoundCraft partagent le même système
de thème Craft ; le clone SoundCraft était vide au moment de l'audit).

## Objectif (comme Quantum AI / Wiki-AI / Quantum Search)

Le fond de l'interface YourCut est **modifiable par l'utilisateur**, avec
le fond de base bleu royal Quantum inchangé par défaut :

1. **Bleu royal** (défaut) : dégradé + orbes translucides du style Quantum.
2. **Couleur** : couleur unie ou dégradé choisi (sélecteur + nuances).
3. **Photo** : image personnelle, recadrée plein écran (cover), flou et
   voile réglables pour garder la lisibilité.
4. **Vidéo muette en boucle** : vidéo personnelle, sans son, en boucle,
   voile réglable.
5. **Trend tactile** : fond animé orbes/particules qui réagit au doigt ou
   à la souris, comme dans les autres apps Quantum.

Le fond vit **derrière** les panneaux translucides (verre dépoli bleu) :
il ne doit jamais gêner la timeline, les moniteurs ni les scopes. Les
zones de travail critiques (moniteur programme, scopes couleur) gardent
un fond neutre opaque : un fond coloré fausserait le jugement des couleurs
du montage. C'est la différence avec Quantum/Wiki-AI : ici c'est un outil
de montage, la fidélité couleur passe avant la décoration.

## Points d'accroche exacts dans le code Craft (vérifiés)

- **Préférences** : `crates/engine/src/settings/prefs.rs`,
  `AppearancePrefs` (ligne 75) contient déjà `color_theme`,
  `appearance_mode`, `highlight_color`, `animations`, `last_suite`.
  Ajouter un champ `background: BackgroundPrefs` avec
  `#[serde(default)]` pour ne pas casser les anciens fichiers.
- **Persistance** : `crates/engine/src/autosave.rs`, `Preferences`
  (ligne 175), sauvegardées en JSON dans `preferences.json` du dossier de
  données (`crates/engine/src/lib.rs:971`). Aucun nouveau mécanisme à
  inventer : le fond suit le même fichier, versionné par `PREFS_VERSION`.
- **Thème** : `crates/ui-egui/src/appearance.rs` (915 lignes) construit le
  `RootEnv` depuis le suite theme store Craft ; `root_env()` est l'endroit
  où brancher les tokens du fond (voile, opacité des panneaux).
- **Page réglages** : menu `app.settings.appearance`
  (`crates/ui-egui/src/menus.rs:214`), panneau dans
  `crates/ui-egui/src/panels/settings.rs`. Ajouter une section « Fond »
  dans la page Apparence existante, pas une nouvelle fenêtre.
- **Textures** : `crates/ui-egui/src/app/textures.rs` charge déjà des
  textures egui (`ctx.load_texture`, `TextureOptions::LINEAR`) : la photo
  et les images de la vidéo de fond passent par le même chemin.
- **Vidéo** : les crates `codecs`, `media`, `render` de FilmCraft savent
  décoder H.264/HEVC/ProRes sans FFmpeg ; la vidéo de fond réutilise ce
  décodeur en basse résolution, image par image vers une texture.
  (API exacte de décodage image-à-image à confirmer par l'agent étape 1.2.)
- **Reduced motion** : déjà géré, `appearance.animations` →
  `MotionChoice::Reduced` (`crates/ui-egui/src/app/prefs.rs:88`). Le fond
  animé et la vidéo doivent obéir au même réglage.

## Modèle de données proposé

```rust
// crates/engine/src/settings/prefs.rs
pub struct BackgroundPrefs {
    pub kind: BackgroundKind,        // Royal | Color | Photo | Video | Trend
    pub color: String,               // #rrggbb (kind = Color)
    pub gradient: bool,
    pub asset: Option<String>,       // nom du fichier copié dans data_dir/backgrounds/
    pub blur: f32,                   // 0..=40
    pub veil: f32,                   // voile bleu/noir 0..=0.85, défaut 0.45
    pub trend_intensity: f32,
    pub pause_on_battery: bool,      // défaut true
}
```

Règles :
- La photo/vidéo choisie est **copiée** dans `data_dir/backgrounds/` avec
  un nom par hash : si l'original bouge ou disparaît, le fond survit.
  Jamais de chemin absolu libre dans les préférences (sécurité, comme le
  reste de YourCut : l'IA manipule des IDs, pas des chemins).
- Limites à l'import : photo ≤ 25 Mo (JPEG/PNG/WebP), vidéo ≤ 200 Mo et
  ≤ 60 s recommandées ; au-delà, message clair et proposition de réduire,
  jamais d'échec silencieux (règle 7 design-premium).
- Fichier corrompu ou manquant au démarrage : retour automatique au fond
  bleu royal, message humain, préférence conservée pour réessayer.

## Rendu

- Une couche fond peinte en premier dans la frame egui, derrière le dock :
  dégradé/photo/vidéo/trend, puis voile, puis les panneaux translucides.
- Photo : texture unique, cover, flou pré-calculé une fois (pas par frame).
- Vidéo : décodage basse résolution (max 720p, 24-30 fps), texture mise à
  jour par frame, muette, boucle sans couture visible si possible.
- Trend tactile : orbes/particules dessinées au painter egui, réaction au
  pointeur avec ressort amorti, 150-300 ms, interruptible (règle 2).
- Aperçu en direct dans les réglages : chaque changement s'applique tout
  de suite à toute l'interface (règle 1, feedback immédiat), bouton
  « Revenir au bleu royal » toujours visible = annulation simple.

## Économie données et batterie (comme Quantum Search)

- **Local uniquement** : aucun fond téléchargé, zéro donnée réseau.
- Vidéo et trend **en pause** quand : fenêtre sans focus, export/rendu en
  cours, lecture du moniteur programme, `animations` désactivées
  (reduced motion), ou mode économie activé. Reprise automatique.
- En économie batterie/données : la vidéo est remplacée temporairement
  par sa première image (poster) ou le fond bleu royal, sans erreur et
  sans perdre le réglage — même comportement que Quantum Search build 103.
- Plafond de coût : fond animé ≤ 30 fps, résolution plafonnée, aucun
  repaint quand rien ne bouge (egui ne redessine que sur demande).

## Sélecteur dans les réglages (design-premium)

Section « Fond » de la page Apparence :
- 5 vignettes tactiles ≥ 48 dp : Bleu royal, Couleur, Photo, Vidéo, Trend.
- Photo/Vidéo : bouton « Choisir… » (dialogue natif existant
  `native_dialogs.rs`), aperçu immédiat, curseurs Flou et Voile.
- Couleur : sélecteur + nuances bleu royal/saphir/ardoise/océan du skill
  `quantum-royal-glass-style`.
- Interrupteurs : « Pause en économie de batterie », « Animer le fond ».
- Une seule famille d'icônes (celle de Craft), aucun emoji-icône (règle 4).
- Haptique : aucune sur desktop ; sur tablette, un retour léger seulement
  à la validation du fond, désactivable (règle 3).
- Pires moments conçus (règle 7) : fichier refusé, trop gros, format non
  lu, fond qui rend le texte illisible → le voile minimum s'impose et
  l'app le dit.

## Tests à prévoir

- Sérialisation `BackgroundPrefs` : ancien `preferences.json` sans le
  champ → défaut bleu royal ; aller-retour JSON stable.
- Import photo/vidéo : copie par hash, limites, formats refusés.
- Rendu : captures avant/après des 5 fonds, clair et sombre, contraste
  texte ≥ WCAG AA sur le pire fond (photo claire + voile minimum).
- Pause : export en cours et fenêtre sans focus arrêtent la vidéo de fond.
- Moniteur programme et scopes : fond neutre inchangé quel que soit le fond.

## Non vérifié

- API exacte de décodage vidéo image-à-image des crates `codecs`/`media`
  (à confirmer par l'audit étape 1.2) et coût CPU réel sur tablette.
- Translucidité egui des panneaux Craft : le verre dépoli avec flou
  d'arrière-plan n'existe pas tel quel dans egui ; l'effet sera simulé par
  des panneaux semi-transparents sur fond flouté, à prototyper et mesurer.
- SoundCraft : clone vide au moment de l'audit, partage du système de
  thème supposé par la suite Craft, à confirmer.
- Aucun rendu réel testé : ceci est une préparation, pas une preuve.

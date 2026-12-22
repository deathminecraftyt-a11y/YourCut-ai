# Modifications apportées au code Craft (Apache-2.0 §4b)

Base importée le 2026-12-21 : FilmCraft, EffectCraft, SoundCraft
(MIT OR Apache-2.0, choix Apache-2.0), révisions dans
`craft/*/UPSTREAM.md`, notices conservées. Marques ArtCraft retirées
de l'identité visible principale (packaging, titres, About, icônes en
contenu) ; des restes internes/legacy subsistent (noms de fichiers
d'icônes, `ai.storyteller.*`, packaging Craft interne non livré,
chaînes d'automation) — inventaire honnête dans
`docs/licence/marques.md`, ne pas annoncer un retrait total.

Modifications YourCut (par lot, détail dans l'historique git) :
- Identité visible : YourCut AI by Quantum, pages Montage/Effets/Audio,
  icônes Y Nova Cut, liens vers le dépôt YourCut-ai, mises à jour et
  catalogue plugins repointés sur YourCut-ai.
- Style Quantum : thème quantum.royal bleu royal, tokens Effets/Audio,
  fonds modifiables (modèle, import par hash, réglages).
- Langues : FR+EN par défaut, feature `all-languages` pour le reste ;
  web hors build par défaut.
- Audio : commande `automation.ducking`, presets loudness de livraison
  (-14/-16/-23 LUFS, plafond -1 dBTP).
- Nettoyage : CI/packaging/docs amont non référencés retirés,
  packaging YourCut propre dans `packaging/`.
- Correctifs d'intégration issus des revues d'agents (tests renommés,
  contraste, confinement asset de fond, mesure loudness non clampée).

Le code d'origine reste sous MIT OR Apache-2.0 ; le code YourCut ajouté
(`yourcut/`, identité, style, noyau IA) est sous la licence permanente
YourCut (voir LICENSE, carve-out en tête).

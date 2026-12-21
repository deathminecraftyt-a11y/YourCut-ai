# P0 — Templates Quantum Effets non rendus : contrat de rendu

État prouvé à l'entrée (lecture seule, `docs/parite/effets.md` § P0 et
`yourcut/templates/README.md` § Limites honnêtes) : les 6 templates
Quantum (2 titres, 2 lower-thirds, 2 outros, JSON bleu royal validés par
`validate_templates.py`, catalogue UI branché) sont des **descriptions** —
aucun moteur ne les consomme, aucune frame ni vidéo n'a été produite.
C'est le manque n° 1 côté Effets.

Cette tranche ne rend toujours rien et ne touche ni `yourcut/templates/`
ni `craft/`. Elle fixe le **contrat** que le branchement Effets devra
honorer, en logique pure testée :
`yourcut/catalogue/p0_templates/contract.py` (+ `test_contract.py`).
Le futur moteur n'aura qu'à exécuter une demande validée et soumettre
son résultat à validation — aucun paramètre libre ne lui parvient.

## Contrat

### Entrée — `build_render_request(...)`

L'IA/hôte ne fournit que des identifiants et des paramètres bornés,
jamais un chemin, une URL ou un filtre :

| Paramètre | Règle |
|---|---|
| `template_id` | un des 6 ids du catalogue (miroir de `yourcut/templates/index.json`) |
| `props` | textes éditables du template uniquement : prop inconnue, requise absente/vide, `> max_chars` ou caractères de contrôle = refus fermé avant rendu |
| `output_asset_id` | alloué par l'hôte, opaque (`^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$`, même règle que `yourcut/engines/ffmpeg/types.py`) |
| `input_asset_id` | optionnel : fond vidéo à composer dessous ; doit différer de la sortie |
| `format_id` | `landscape_16_9` 1920×1080, `portrait_9_16` 1080×1920, `square_1_1` 1080×1080 |
| `fps` | 24/25/30/60 (ceux déclarés par les JSON) |
| `duration_frames_at_30fps` | dans `[min, max]` du template, défaut = `default` du JSON ; convertie en `frame_count` au fps demandé |
| `reduced_motion` | booléen ; `true` = repli fade-only des JSON |
| `idempotency_key` | optionnelle, même format opaque qu'un asset_id |

Modes de composition déduits, jamais choisis librement :
`composite_over_input` (fond fourni), `overlay_alpha` (lower-third sans
fond), `standalone` (titre/outro sans fond).

La demande normalisée (`schema: yourcut.template-render-request/1`,
`status: contract_only_not_rendered`, `target_engine: effectcraft`)
embarque le plan QA, les seuils QA et une `fingerprint` SHA-256 du JSON
canonique : un résultat d'un autre rendu (ou périmé) est rejeté.

Catalogue figé dans le contrat (id, catégorie, version, durée @30 fps,
props requises/`max_chars`) — miroir des 6 JSON lu le 2026-12-21 :
`title-royal-center`, `title-royal-chapter`, `lower-third-royal-glass`,
`lower-third-royal-pill`, `outro-royal-cta`, `outro-royal-credits`
(tous v1.0.0). Si un JSON change, le miroir doit changer dans la même
tranche ; les tests vérifient la cohérence interne, pas le disque
(logique pure, aucun I/O).

### QA frame — plan et seuils

`plan_qa_frames(frame_count, fps)` : storyboard déterministe
`entrance` (~0,3 s), `mid` (milieu de scène), `settle` (75 %),
`exit` (dernière frame), indices dédupliqués dans `[0, frame_count-1]`,
jamais la frame 0 souvent vide.

Seuils (docs/parite/effets.md § QA par template) : diff médiane
≥ 0,3 ; frames figées ≤ 25 % ; aucun figé ≥ 0,5 s ; contraste ≥ 4,5:1 ;
texte secondaire ≥ 40 px en 1080p. En `reduced_motion`, les trois
mesures de densité sont dispensées **explicitement** (listées dans
`waived`), contraste et texte restent exigés.

### Sortie — `validate_render_result(request, result)`

Échec fermé : le moteur annonce `schema:
yourcut.template-render-result/1`, `output_asset_id`, `fingerprint`,
`width`/`height`/`fps`/`frame_count` exacts, une frame QA par label
planifié (bon index, `asset_id` opaque distinct de la sortie et des
autres frames) et les 5 mesures. Mesure absente/non finie, frame
manquante ou géométrie différente = échec nommé dans `failures`,
jamais un succès par défaut. `ok: true` exige zéro échec.

### Ressorts

Effets n'a pas de type spring natif (Bezier/expressions). 
`spring_progress(damping, stiffness, mass, frame, fps, delay_frames)`
échantillonne l'oscillateur amorti analytique des JSON
(damping 8–13, stiffness 160–220, mass 1, délais @30 fps) en
progression 0→1 avec overshoot conservé : le branchement génère des
keyframes depuis cette courbe au lieu d'un easing approximatif.

## Preuves de cette tranche

```bash
python3 -m unittest yourcut.catalogue.p0_templates.test_contract -v
```

Tests logique pure uniquement : catalogue des 6, asset_id
(chemins/URL/`..` rejetés), paramètres (inconnus/requis/longueur/durée/
fps/format), conversion fps, modes de composition, fingerprint,
plan QA, acceptation d'un résultat synthétique parfait et refus de
chaque écart (seuils, identité, géométrie, frames QA, mesures
absentes), dispense reduced-motion, ressorts (départ 0, overshoot,
stabilisation, délai, équivalence 30/60 fps).

## Non vérifié / reste P0 (honnête)

- **Aucun rendu réel** : ni composition Effets, ni frame, ni vidéo,
  ni mesure de densité sur images. Un résultat accepté par les tests
  est synthétique.
- Branchement restant : traduire chaque JSON en composition Effets
  (éléments, layouts par format, zones sûres, tokens bleu royal,
  keyframes depuis `spring_progress`), résoudre les `asset_id` côté
  hôte, rendre les 3 formats, extraire les frames QA planifiées,
  mesurer et passer `validate_render_result`.
- Catégories absentes inchangées (stat, étapes, avant/après, carte,
  caption karaoké, hook Shorts) et style unique bleu royal :
  hors de cette tranche, cf. `docs/parite/effets.md`.
- Le miroir catalogue du contrat peut dériver des JSON si ceux-ci
  changent sans mise à jour conjointe (pas de lecture disque en
  logique pure, par design).

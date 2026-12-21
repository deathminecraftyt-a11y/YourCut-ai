# Titre / texte overlay — prototype pur « contrat » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/texte_overlay_sim/`
(`contract.py`, `preview.py`, `__init__.py`, tests) + ce document. Aucun
commit/push, aucun moteur touché, aucun MCP (dernier, comme décidé).
Logique pure : aucune I/O, aucun chemin, aucune police chargée, aucun
pixel produit. Ce lot fige le contrat que le branchement rendu devra
respecter ; il ne grave rien.

## Verdict

Contrat simulé complet et testé : texte borné NFC anti-injection, zone
sûre par format, contraste **mesuré** au pire cas réel, police à licence
déclarée obligatoire, débordement et contraste insuffisant **refusés**
(jamais de rétrécissement/troncature silencieux), aperçu obligatoire lié
par empreinte SHA-256. **41 tests verts** (voir Preuves). Aucun rendu
réel : voir « Non vérifié ».

## 1. Texte borné, NFC, anti-injection (`contract.validate_overlay`)

Payload canonique `yourcut.texte-overlay-sim/1`, champs stricts
(`unknown_fields`/`missing_fields` = refus fail-closed), types stricts
(booléen/float refusés là où un entier px/ms est attendu). Types
d'overlay bornés :

| kind | lignes max | car./ligne | total | police px | durée min |
|---|---|---|---|---|---|
| `title` | 2 | 42 | 80 | 40–120 | 1 200 ms |
| `body` | 6 | 64 | 320 | 24–64 | 2 000 ms |
| `lower_third` | 2 | 48 | 96 | 28–72 | 1 500 ms |

Formats seuls admis : 1920×1080, 1080×1920, 1080×1080
(`frame_not_allowed` sinon — pas de dimensions libres).

- NFC obligatoire (`line_not_nfc`) : pas de transformation silencieuse.
- Anti-injection (`line_forbidden_chars`) : contrôles C0/C1/DEL,
  contrôles bidi (U+202A–202E, U+2066–2069, marques U+200E/200F),
  zero-width space, BOM, balisage `<>{}\`` + backtick et `-->`
  (ASS/HTML/SVG/SRT). Un overlay ne peut ni injecter de balise ni
  masquer son sens par bidi.
- Lignes non vides, sans espace de bord ni double espace
  (`line_empty_or_untrimmed`) : le texte validé est le texte affiché.
- Signalements jamais silencieux : texte RTL
  (`rtl_text_direction_unverified`), emoji
  (`emoji_ink_estimate_unverified`).
- Timing : durée ≤ 30 s et ≥ max(plancher du type, lecture à 17 car./s)
  sinon `duration_too_short_to_read` / `duration_too_long`.

## 2. Zone sûre et débordement refusé

Zone sûre : portrait Shorts alignée captions burn-in (gauche/droite
16 %, haut 8 %, bas 75 % — soit 173/154/907/1440 en 1080×1920) ;
paysage/carré 5 % (96/54/1824/1026 en 1920×1080). La boîte entière doit
y tenir (`box_outside_safe_zone`, testé des quatre côtés + zone UI
Shorts basse).

Encre estimée par classe de caractère (gras ×1,06, contour inclus,
padding 16 px, interligne 1,25). Si l'encre dépasse la boîte :
`text_overflow_box_no_silent_shrink`. **Aucune** fonction de
rétrécissement automatique, troncature ou ellipse n'existe dans le
module : l'appelant doit re-découper ou agrandir explicitement, puis
repasser par l'aperçu.

## 3. Contraste mesuré, pire cas réel (`measured_contrast`)

WCAG, seuil **4,5:1 pour tous les types** (l'exception « grand texte »
3:1 n'est volontairement pas prise), contour non compté (conservateur).

Passe critic-loop : le pire cas n'est pas « fond sur noir et sur
blanc ». Un fond semi-transparent composité sur une vidéo quelconque
peut atteindre toute luminance entre le composite sur noir et celui sur
blanc ; si la luminance du texte tombe dans cet intervalle, un fond
vidéo existe qui l'égale → contraste mesuré **1,0** et refus. Testé :
texte gris moyen `#767676` sur fond transparent (passe contre noir et
blanc, refusé quand même), fond royal à 20 % d'alpha sous texte blanc
(refusé), bleu clair sur bleu royal (refusé), même couleur (refusé),
noir/blanc opaque = 21,0 (contrôle). Titre de référence (blanc sur
`#1D4ED8` à 92 %) : **5,715 mesuré**, encre [662, 400] px, boîte
requise 694×212 px.

## 4. Police : licence déclarée obligatoire

`font_licence {family, licence_id, declared_by, source_ref}` requis :
famille identique au style (`font_licence_family_mismatch`), identifiant
SPDX dans la liste permissive {OFL-1.1, Apache-2.0, MIT, CC0-1.0,
Ubuntu-font-1.0} (`font_licence_not_allowed` pour propriétaire/GPL/
inconnu), déclarant et source bornés et anti-injection. Familles
connues vérifiées contre leur licence réelle (Inter/OFL-1.1,
Roboto/Apache-2.0…) : une déclaration contradictoire est refusée
(`font_licence_contradicts_known_family`). DejaVu Sans est
volontairement absent de la table : sa licence n'est pas OFL, la
déclarer OFL serait faux. Famille inconnue admise si déclarée, mais
signalée (`font_family_unknown_licence_unchecked`) ; toute déclaration
porte `font_licence_declared_not_verified_externally` — `source_ref`
n'est jamais récupérée (aucune I/O).

## 5. Aperçu obligatoire (`preview.OverlayPreviewSim`)

États : `preview_required → preview_confirmed → rendered_sim`.
Le descripteur d'aperçu montre texte exact, boîte, zone sûre, police +
licence, contraste mesuré, encre par ligne, timing et flags, lié à
l'empreinte SHA-256 du payload canonique. `render_sim` sans
confirmation de **cette** empreinte = refus
(`preview_mandatory_not_confirmed`) ; mauvaise empreinte refusée ;
toute mutation revalide et invalide la confirmation ; payload invalide
n'atteint jamais l'aperçu ; double confirmation refusée. Le « rendu »
est un manifeste simulé (`render_real: false`,
`simulated_manifest_no_pixels_rendered`).

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.texte_overlay_sim.test_texte_overlay_sim
.........................................
Ran 41 tests in 0.010s
OK
valid ok True contrast 5.715 ink [662, 400] needed {'width': 694, 'height': 212}
state preview_required hash 913f63921d4ff678…
py_compile_OK
```

41 tests dont négatifs : non-NFC, injections ASS/HTML/SRT/backtick,
contrôles et bidi, lignes trop longues/nombreuses, total dépassé, boîte
hors zone sûre (4 côtés + UI Shorts), débordement largeur et hauteur,
bool/float en px, format et taille hors bornes, contraste insuffisant
(4 cas + pire cas alpha), licence absente/propriétaire/GPL/mismatch/
contradiction/injection déclarant, durée illisible/trop longue, champs
inconnus/manquants, schéma/type inconnus, rendu sans aperçu, mauvaise
empreinte, mutation après confirmation, double confirmation.
pytest absent de la machine (`No module named pytest`) : unittest est
la preuve, pas pytest.

## Non vérifié (rendu réel)

- Aucun rendu FFmpeg/MLT/Craft/ASS : l'estimation d'encre par classe de
  caractère n'est pas une métrique de police réelle ; débordement réel,
  crénage, ligatures, emoji et RTL non prouvés sur pixels.
- Contraste mesuré sur modèle (alpha + luminance), pas sur frames vidéo
  réelles ni sur l'appareil de Nlox ; lisibilité sur fond chargé non
  testée.
- Licences de police déclarées, non vérifiées à l'extérieur ; aucune
  police embarquée ni chargée.
- Aperçu = descripteur de données, pas une image d'aperçu ; aucun
  branchement UI, export ou MCP.
- Bornes de taille de police non mises à l'échelle par format au-delà
  des plages par type.

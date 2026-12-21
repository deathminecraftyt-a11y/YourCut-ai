# Garde simulée thème clair / FR / identité — prototype pur

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/theme_clair_gate_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucune capture
GUI, aucun fichier `craft/`/`web/` touché. Lecture seule :
`docs/catalogue/synthese-p0-p1.md` (section Interface) et
`yourcut/theme/quantum.royal.json` (tokens de fixture).

## Pourquoi

État mesuré rappelé par la synthèse P0/P1 : thème clair Montage **cassé**
(Δ luminance +5,4, 2,2 % de pixels clairs malgré `light` persisté — deux
sources de vérité pref/store), Effets/Audio clairs OK ; FR jamais prouvé
actif (Audio sans catalogue fr) ; identité amont visible
(versions/liens/`.fcproj`). Le gate pixel de `p1_interface/` juge des
captures ; cette garde-ci juge, en amont et en logique pure, l'instantané
que l'app devra exporter : tokens, voile sur fond modifiable, persistance,
catalogue FR, chaînes visibles, moniteur/scopes. **Elle ne prouve aucun
rendu** : elle définit le contrat fail-closed que le correctif réel devra
passer, en plus de la preuve pixel.

## Contrat (6 contrôles nommés, verdict global = ET des 6)

`valider_instantane(instantane) -> Verdict(ok, controles)` ; n'élève
jamais sur entrée malformée (fail-closed, raisons par contrôle).

1. **`contrastes_aa`** — ratios WCAG 2.x calculés exactement sur les
   tokens `light` **et** `dark` : `text.normal`/`surface.background`,
   `text.normal`/`surface.panel`, `text.muted`/`surface.panel`,
   `text.faint`/`surface.panel`, `accent.text`/`surface.panel`,
   `text.on_accent`/`accent.solid`, seuil AA 4,5:1. Token manquant ou hex
   invalide = refus. La variante claire doit être vraiment claire
   (luminance du fond > 0,5), la sombre vraiment sombre (< 0,05) : un
   « light » portant les fonds sombres est refusé même si ses paires
   tiennent AA.
2. **`voile_fond`** — fond modifiable translucide (bleu royal Quantum) :
   opacité du voile de lisibilité **≥ 0,45** par variante (borne incluse ;
   NaN, booléen, > 1 refusés), **et** contraste AA de `text.normal` et
   `text.muted` sur la surface verre composée au-dessus du voile,
   au-dessus de 6 fonds personnalisés pires cas (noir, blanc, bleu royal
   `#1D4ED8`, rouge/vert/jaune saturés). L'alpha seul ne suffit pas :
   un voile noir à 0,45 en clair échoue par composition (2,79:1).
3. **`persistance_theme`** — aller-retour simulé
   `enregistrer_choix` → magasin JSON en mémoire → `relire_choix`
   (redémarrage simulé) ; valeurs valides `light`/`dark`/`system`
   (`system` appliqué en `light` ou `dark`). Refus si : magasin
   absent/corrompu/valeur inconnue, choix relu ≠ choix demandé, **thème
   appliqué ≠ choix persisté** (le bug Montage), ou `pref` ≠ `store`
   (deux sources de vérité divergentes).
4. **`chaines_fr`** — chaque clé requise présente en FR et en EN source,
   FR non vide, placeholders `{…}` identiques EN/FR, FR différent de
   l'EN (comparaison insensible casse/espaces) hors clés invariantes
   déclarées (ex. `app.name`). **Clé manquante = refus** ; aucune clé
   requise déclarée = refus (pas de passe à vide).
5. **`identite_visible`** — aucun branding Craft/Discord dans les chaînes
   visibles simulées : `FilmCraft`/`EffectCraft`/`SoundCraft`, `craft`
   seul, `Discord`/`discord.gg`, `storytold`, `.fcproj`/`.ecproj`/
   `.scproj`, insensible à la casse, `Film Craft` et `Effect-Craft`
   détectés, `crafting` non visé. Seul le contexte `attribution`
   (licences/À propos) tolère les noms Craft ; Discord n'est jamais
   exempté. Flux de chaînes vide = refus (identité non prouvée).
6. **`moniteur_scopes`** — moniteur et scopes **opaques** (alpha = 1,
   booléen `True` refusé) et **neutres sombres** dans les deux variantes :
   écart entre canaux ≤ 8 (pas de teinte bleue verre : `#0B1222` refusé),
   canal max ≤ 48 (pas de fond clair en thème clair).

## Fixtures et contrastes exacts

Tokens repris du thème livré `yourcut/theme/quantum.royal.json`
(`light`/`dark` racine) ; surfaces verre du style Quantum (clair blanc
α 0,52, sombre `#0F172A` α 0,48) ; voile posé **exactement à 0,45** pour
prouver la borne. Ratios figés dans `fixtures.CONTRASTES_EXACTS`,
comparés à 1e-9 près. Ancres externes : noir/blanc = 21,0 exact ;
`#767676`/blanc = 4,542224959605253 (tient AA) ; `#777777`/blanc =
4,478089453577214 (échoue AA).

| Paire | Clair | Sombre |
|---|---|---|
| text.normal / surface.background | 15,4581 | 18,9126 |
| text.normal / surface.panel | 16,6471 | 17,5269 |
| text.muted / surface.panel | 9,6556 | 12,3513 |
| text.faint / surface.panel | 7,0660 | 9,0756 |
| accent.text / surface.panel | 9,6586 | 12,9056 |
| text.on_accent / accent.solid | 6,7016 | 5,0805 |

Toutes ≥ 4,5 : la fixture conforme passe les 6 contrôles (prouvé par
test). Deux constats au passage, lecture seule :

- Le `--text-muted: #64748B` du skill style Quantum **échoue AA** sur les
  panneaux des deux variantes (clair 4,4375:1, sombre 3,8535:1) ; la
  garde le refuse (test négatif dédié). Le thème livré utilise
  `text.faint` `#475569`/`#A8B8CC`, qui tient AA : ne pas réintroduire
  `#64748B` comme texte sur panneau.
- Les variantes `apps.filmcraft.light/dark` du thème livré ne portent pas
  `text.on_accent` (et `light` n'a pas `accent.solid`) : alimentée avec
  ces seuls tokens, la garde refuse (`token manquant`). L'intégration
  devra soit compléter ces variantes, soit exporter les tokens racine.

## Preuve exécutée

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.theme_clair_gate_sim.tests.test_theme_clair_gate_sim
# Ran 37 tests in 0.020s — OK
```

37 tests : contrastes exacts sur fixtures + ancres WCAG ; instantané
conforme accepté ; négatifs par contrôle (muted `#64748B`, token
manquant, hex invalide, clair déguisé sombre ; voile 0,4499/0/NaN/
booléen/1,5, verre quasi invisible, voile mauvaise couleur ; persisté
non appliqué, pref≠store, magasin vide/corrompu, `system` accepté ;
clé FR manquante/vide/non traduite/placeholder perdu/source EN absente ;
branding Craft/Discord/casse/`discord.gg`/`.fcproj`, attribution
tolérée sauf Discord, flux vide ; moniteur translucide/teinté/clair/
alpha booléen) ; fail-closed sur entrées malformées sans exception.
Passe critique adversariale incluse : `Film Craft`, `Effect-Craft`,
voile noir à la borne et FR `" file "` ont été sondés ; le dernier cas a
fait durcir la comparaison FR (casse/espaces) avec test de régression.

## Branchement restant (hors zone, non fait)

- Exporter l'instantané réel depuis chaque app (tokens effectifs, voile
  et surface verre réels, magasin de préférences réel, catalogue FR
  complet, chaînes visibles réelles, couleurs moniteur/scopes réelles)
  et faire tourner la garde en CI sur cet export.
- Source unique du mode d'apparence + migration des profils cassés
  (synthèse P0/P1, Interface) : la garde détecte la divergence, elle ne
  la corrige pas.
- Compléter `apps.filmcraft.*` (`accent.solid`, `text.on_accent`) ou
  exporter les tokens racine ; inventaire FR complet des 3 apps (Audio
  d'abord) pour alimenter `cles_requises` au-delà des 8 clés de fixture.
- MCP `yourcut.*` : en dernier, comme décidé ; rien ici ne l'expose.

## Non vérifié (explicite)

- **Rendu GUI réel** : aucune app lancée, aucune capture dans cette
  tâche ; le thème clair Montage reste cassé/non persisté jusqu'à preuve
  contraire sur binaire réel.
- **Pixel diff** : aucun Δ luminance ni part de pixels clairs mesurés
  ici (c'est le gate `p1_interface/` sur captures réelles, à repasser
  après correctif, clair et aller-retour sombre, 3 apps).
- Persistance réelle (fichier/registre selon plateforme, profils déjà
  cassés, bascule en session), FR réel actif (`fr_BE`, restes anglais),
  chaînes visibles réelles des binaires, fond personnalisé réel de
  l'utilisateur (seuls 6 pires cas simulés), moniteur/scopes rendus
  (GPU, Wayland/X11, appareil de Nlox) : rien de tout cela n'est exercé.
- Les seuils neutre (écart ≤ 8, canal ≤ 48) et la liste de clés FR de
  fixture sont des choix de prototype à confirmer à l'intégration.

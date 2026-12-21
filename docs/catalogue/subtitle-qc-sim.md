# QC lisibilité sous-titres IA — prototype contrat déclaratif

Prototype logique pure du catalogue YourCut AI :
`yourcut/catalogue/subtitle_qc_sim/` (`qc.py`, `fixtures.py`, tests).
Non câblé au produit, aucun MCP, aucun statut de matrice promu par ce
document.

## Périmètre — et ce que ce n'est pas

Zone unique : le **QC déclaratif de lisibilité de cues déjà décrites** —
vitesse de lecture (caractères/seconde), durée minimale/maximale,
caractères par ligne, nombre de lignes, écart minimal entre cues.

Hors périmètre (zones voisines, non dupliquées) : burn-in des captions,
traduction, transcription, accessibilité générale, texte overlay,
OCR/détection de texte. Ce prototype ne lit aucune vidéo ni aucun fichier,
ne mesure aucune lisibilité sur image, ne réécrit et ne supprime aucun
sous-titre. La confiance du rendu est toujours **« déclaré non vérifié »**
et aucun verdict « safe » n'est revendiqué.

## Entrées (hôte seulement, fermées)

Demande = objet fermé `{cues, profil}` ou `{cues, seuils}` (exactement un
des deux) :

- `cues` : liste bornée (1 à 2000), ordonnée, sans chevauchement. Chaque
  cue : `id` opaque (`[A-Za-z0-9][A-Za-z0-9_-]{0,63}`, unique),
  `debut_ms`/`fin_ms` entiers exacts (`fin > debut`, ≤ 24 h), `langue`
  dans la liste fermée (`ar de en es fr it ja ko nl pt zh`), `style`
  optionnel fermé (`standard`, `grand_texte`, `contraste_renforce` ;
  déclaré seulement, il ne modifie aucun seuil faute de rendu mesuré).
- Métriques : **préférer les métriques déclarées** quand l'hôte les connaît
  (`nb_caracteres`, `nb_lignes`, `max_caracteres_ligne`, les trois ou
  aucune, arithmétiquement plausibles). Sinon `texte` borné (≤ 2000
  caractères) pour recalcul : points de code Unicode hors `\n`, forme NFC
  exigée. Si les deux sont fournis, ils doivent coïncider exactement.
  Le texte n'est **jamais renvoyé en écho**, ni en sortie ni en erreur.
- `profil` fermé : `lecture_lente` (15 car/s, 1500–8000 ms, 37 car/ligne,
  2 lignes, écart 120 ms), `lecture_standard` (20, 1000–7000, 42, 2, 80),
  `lecture_rapide` (25, 800–6000, 42, 2, 40). Valeurs de travail du
  prototype, pas des normes certifiées.
- Ou `seuils` exacts, les six requis sans défaut implicite :
  `max_caracteres_par_seconde` (entier ou rationnel
  `{numerateur, denominateur}`), `duree_min_ms`, `duree_max_ms`,
  `max_caracteres_par_ligne`, `max_lignes`, `ecart_min_ms`.

## Refus fail-closed (codes nommés, aucun résultat partiel)

`RefusQc` avec `code` : champs inconnus, clés chemin/fichier
(`chemin_interdit`), clés de réécriture/suppression/application
automatique (`action_interdite`), booléens déguisés et flottants
(`entier_exact_requis`, `seuil_ambigu`), profil/langue/style hors listes
fermées, cues vides/chevauchantes/non monotones/dupliquées, durées
nulles ou négatives, métriques partielles/absentes/implausibles ou en
conflit avec le texte, texte de contrôle/bidi/séparateur/non-NFC, lignes
vides ou espaces en bord de ligne, seuils incomplets ou incohérents,
bornes anti-abus dépassées. Les valeurs suspectes (texte, identifiant ou
valeur fermée invalides) ne sont pas affichées dans les messages.

## Calculs exacts et sortie proposition seulement

Arithmétique rationnelle (`fractions.Fraction`) : caractères/seconde par
cue, dépassements exacts, pire cue en vitesse (égalité → première),
vitesse moyenne pondérée par la durée (total caractères / total durée
d'affichage), compteurs par motif (six motifs, zéros inclus), alertes
triées de façon déterministe (position de cue, puis motif) citant
identifiant(s), valeur, seuil et dépassement. Égalité au seuil = pas
d'alerte. Alertes de sortie bornées à 200 avec `total_alertes` et
`alertes_tronquees` ; compteurs et verdict portent toujours sur le total.

Verdict calculé : `conforme_declare` ou `alertes_a_relire` — jamais
« safe ». `proposition_seulement: true`, `applique: false`,
`rendu_mesure_sur_image: false`. Recommandations de revue bornées (une par
motif présent), chacune `necessite_approbation_humaine: true`,
`appliquee: false` ; aucune cue n'est désignée pour suppression. Toute
correction future = plan exact + aperçu + approbation humaine.
Idempotent, sans mutation de l'entrée, sortie JSON sérialisable.

## Limites assumées / non vérifiés

- Aucune mesure réelle : contraste, taille de police, zone sûre, fond et
  lisibilité effective sur image ne sont pas évalués ; le style déclaré
  n'a aucun effet sur les seuils dans ce prototype.
- Comptage texte en points de code NFC : les graphèmes composés (emoji
  ZWJ, drapeaux) comptent plusieurs points ; les métriques déclarées par
  l'hôte restent la voie préférée.
- Les profils sont des valeurs de travail non normatives ; l'écart minimal
  et la vitesse acceptable dépendent du public et du diffuseur.
- Non câblé : aucun code produit, MCP ou interface n'importe ce package ;
  intégration future seulement dans le MCP Quantum unique, en dernière
  étape, hors de ce prototype.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.subtitle_qc_sim.tests.test_subtitle_qc -v
python3 -m py_compile yourcut/catalogue/subtitle_qc_sim/qc.py \
  yourcut/catalogue/subtitle_qc_sim/fixtures.py \
  yourcut/catalogue/subtitle_qc_sim/__main__.py \
  yourcut/catalogue/subtitle_qc_sim/tests/test_subtitle_qc.py
python3 -m yourcut.catalogue.subtitle_qc_sim
```

Résultats exacts consignés dans le rapport de mission (tests, compilation,
démonstration rejouable, `git status` scopé à la zone).

# Prototype — Contrat métadonnées de publication SEO IA simulé

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/publish_metadata_sim/` (`contract.py`,
`fixtures.py`, `__init__.py`, `tests/test_publish_metadata.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push** :
pas d'appel plateforme, pas de réseau, pas d'accès fichier, pas de
génération IA réelle. Le MCP reste la dernière étape ; rien ici ne le
touche. Contexte catalogue 1320 : section « Publication et réseaux
sociaux » (génération de descriptions/hashtags/tags, aperçu,
adaptation aux limites — lignes 905–921 de `MATRICE-1320.md`) ; ce
prototype ne modifie ni la matrice ni aucun code produit.

## Objet

Préparer et contrôler des métadonnées de publication *déclaratives*
(titre, description, hashtags, chapitres) proposées par une IA, avant
qu'un vrai connecteur plateforme ne soit branché. Le contrat contrôle
la cohérence et les bornes des déclarations ; il ne prouve ni la
pertinence SEO, ni l'acceptation par une plateforme, ni les droits
réels sur le contenu.

**Préparation seulement, jamais de publication** : une proposition
conforme aboutit à `PREVIEW_REQUIRED`. `prepare(...)` produit des
métadonnées normalisées `READY_FOR_HUMAN_REVIEW` avec
`publishable=False`. Seule `confirm_human_review(...)` — relecture
humaine confirmée + empreinte SHA-256 du contenu exact, proposition
ré-évaluée — mène à `APPROVED_FOR_MANUAL_USE`.
`request_auto_publish=True` est un refus (`AUTO_PUBLISH_FORBIDDEN`),
`auto_publish` vaut toujours `False`, et aucune fonction
publish/upload/post/send n'est exportée (testé).

## Règles contrôlées

Bornes **internes déclarées** du contrat — explicitement **pas** les
limites officielles d'une plateforme, qui restent à vérifier contre
sa documentation/API avant tout branchement :

1. **Titre** : 3–100 caractères, une ligne, ≤ 20 mots ;
   avertissement `TITLE_LONG` au-delà de 70 ; formulations
   racoleuses d'un petit lexique déterministe en avertissement
   `CLICKBAIT_PHRASE` (pas une preuve de tromperie).
2. **Description** : 20–3000 caractères, au moins 5 mots réels hors
   liens/hashtags (`DESCRIPTION_NOT_SUBSTANTIVE` sinon) ;
   avertissement si < 100 caractères.
3. **Hashtags** : 1–15, chacun 2–30 caractères
   lettres/chiffres/`_` avec au moins une lettre, sans espace ;
   doublons refusés accents/casse ignorés (`café` = `Cafe`) ;
   total ≤ 200 caractères ; avertissement au-delà de 10.
4. **Chapitres** : 0, ou ≥ 3 et ≤ 50 ; premier à 0 s
   (`CHAPTERS_MUST_START_AT_ZERO`), débuts strictement croissants,
   écart ≥ 10 s, début avant la fin de la vidéo, titres 2–50
   caractères sur une ligne, sans doublon ; avertissement si vidéo
   > 10 min sans chapitres. Durée vidéo bornée 5 s–12 h.
5. **Anti-spam déterministe** : bourrage de mots-clés (même mot de
   contenu > 5 occurrences **et** > 12 % des mots titre+description,
   accents/casse pliés, stopwords FR/EN exclus —
   `SPAM_KEYWORD_STUFFING`) ; > 5 liens ou > 5 mentions ;
   > 3 hashtags dans le titre, > 15 dans la description ; ligne de
   description dupliquée ; titre quasi tout-capitales (> 80 % de
   ≥ 10 lettres) ; rafales `!!!!`/`????`/`....` ; > 10 emoji ;
   caractères de contrôle/invisibles/bidi trompeurs
   (`DECEPTIVE_CHARACTERS`) dans titre, description, hashtags et
   chapitres.
6. **Refus fail-closed** : plateforme hors
   {generic, youtube, youtube_shorts, tiktok, instagram_reels}
   (`PLATFORM_UNKNOWN`) ; langue hors {fr, en, es, de, it, pt, nl,
   ar} (`LANGUAGE_UNKNOWN`) ; droits non déclarés
   (`RIGHTS_NOT_DECLARED`) ; contenu IA sans divulgation déclarée
   (`AI_DISCLOSURE_MISSING`) ou divulgation déclarée mais absente du
   texte de la description (`AI_DISCLOSURE_NOT_IN_DESCRIPTION`,
   marqueurs FR/EN) ; contenu trompeur déclaré
   (`MISLEADING_CONTENT_DECLARED`) ; publication automatique
   demandée. `prepare(...)` sur proposition bloquée lève
   `ValueError` listant les codes — aucune préparation partielle.

Frontière erreurs/violations : modèle structurellement invalide
(types, booléen comme nombre, NaN/infini, durée hors bornes,
plafonds durs anti-abus titre > 10 000 / description > 50 000
caractères, > 1000 hashtags/chapitres) → `TypeError`/`ValueError`.
Modèle valide mais non conforme →
`PublishMetadataReport(passed=False, status="BLOCKED", …)`,
violations et avertissements triés de façon déterministe
(code, sujet, détail).

## Fixtures déterministes (`fixtures.py`)

- `valid_proposal()` : titre/description/hashtags/chapitres bornés,
  divulgation IA présente dans la description, droits déclarés,
  plateforme `youtube_shorts`, langue `fr` → `PREVIEW_REQUIRED`,
  aucun avertissement ; `prepare(...)` donne hashtags préfixés `#`
  et lignes de chapitres `00:00 Introduction`, `00:30 …`, `01:35 …`.
- `broken_proposal()` : spam + fail-closed + bornes → `BLOCKED` avec
  16 codes : `AI_DISCLOSURE_MISSING`, `AUTO_PUBLISH_FORBIDDEN`,
  `CHAPTERS_MUST_START_AT_ZERO`, `CHAPTER_GAP_TOO_SMALL`,
  `CHAPTER_TITLE_DUPLICATE`, `HASHTAG_DUPLICATE`, `HASHTAG_INVALID`,
  `LANGUAGE_UNKNOWN`, `MISLEADING_CONTENT_DECLARED`,
  `PLATFORM_UNKNOWN`, `RIGHTS_NOT_DECLARED`, `SPAM_ALL_CAPS`,
  `SPAM_DUPLICATE_LINE`, `SPAM_KEYWORD_STUFFING`,
  `SPAM_PUNCTUATION_RUN`, `TOO_FEW_CHAPTERS`.

## Preuves (exécutées le 2026-12-21)

- `python3 -m unittest yourcut.catalogue.publish_metadata_sim.tests.test_publish_metadata`
  depuis `~/workspace/YourCut-ai/` → **26 tests, OK** (0,035 s) :
  valide/préparation/relecture humaine, fixture cassée (16 codes
  exacts), bornes titre/description/hashtags/chapitres, anti-spam
  (liens, mentions, bidi, bourrage), fail-closed (plateforme,
  langue, droits, divulgation IA, auto-publication), erreurs
  structurelles (booléen/NaN/types/entrées géantes), déterminisme,
  absence de fonction de publication exportée.
- `py_compile` sur les 3 modules du package → OK.
- Aucun import du package hors de sa zone dans `yourcut/` (grep) ;
  aucun import d'E/S (`os`/`socket`/`urllib`/`subprocess`/`open`)
  dans `contract.py` (grep sans résultat).
- Passe critique (critic-loop) : entrées géantes scannées par regex
  avant contrôle de longueur → plafonds structurels durs ajoutés et
  testés ; empreinte périmée après modification du titre refusée ;
  rapport forgé contourné par ré-évaluation dans
  `confirm_human_review`.

## Non vérifiés / limites assumées

- **Aucune plateforme réelle** : limites officielles titre/
  description/hashtags/chapitres par plateforme, règles de
  divulgation IA et d'anti-spam de chaque service non vérifiées ;
  les bornes ci-dessus sont internes et prudentes, pas officielles.
- **Aucune génération IA** : le contrat contrôle une proposition
  déclarative ; qualité/pertinence SEO réelle, langue réellement
  détectée, pertinence des hashtags non prouvées.
- **Déclarations non prouvées** : droits, origine IA et plateforme
  sont déclarés par l'appelant ; rien ne les vérifie contre une
  source réelle. Le lexique clickbait et les seuils anti-spam sont
  heuristiques (un bourrage dilué sous 12 % passe ; un titre
  légitime en capitales est refusé).
- **Aucun câblage** : pas d'UI de relecture, pas de MCP (dernière
  étape), pas d'insertion des chapitres dans la description
  préparée (lignes fournies séparément), pas de test sur appareil
  réel ni de publication — par conception.

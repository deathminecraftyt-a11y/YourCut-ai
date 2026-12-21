# Checklist — Short de test officiel YourCut AI by Quantum

> **Statut au 2026-12-21 : BLOQUÉ / NON DÉMARRÉ.** Cette checklist ne doit être
> exécutée qu'**après** publication prouvée de YourCut dans le **MCP Quantum
> unique** (dernière étape du projet, jamais un deuxième MCP). Aucun élément
> ci-dessous n'est coché d'avance : chaque case exige une preuve réelle
> (sortie, capture, URL, hash, journal), pas une intention.
>
> Règles : evidence-based-completion (aucun « fait » sans preuve, non-vérifié
> listé explicitement) + critic-loop (passe adversariale avant publication).
> Aucune publication, aucun commentaire, aucun envoi sans l'approbation
> explicite de Nlox sur le fichier exact (voir §8).

## 0. Porte d'entrée — prérequis (tous NON VÉRIFIÉS à ce jour)

Ne rien commencer tant qu'une case de cette section reste décochée.

- [ ] **NON VÉRIFIÉ** — YourCut déployé dans le MCP Quantum unique (outils
      `yourcut.*` visibles via `tools/list` sur l'URL publique du MCP, après
      `ecosystem.guide`), preuve : sortie datée de `tools/list`.
- [ ] **NON VÉRIFIÉ** — Authentification Compte Quantum fonctionnelle de bout
      en bout pour un client IA réel (pas seulement en local/simulation),
      preuve : session connectée + appel d'outil en lecture réussi.
- [ ] **NON VÉRIFIÉ** — Écritures MCP sous approbation du contenu exact
      (carte d'approbation exercée, refus testé autant qu'acceptation).
- [ ] **NON VÉRIFIÉ** — Moteurs réels de montage/rendu prouvés (pas seulement
      des simulations `-sim.md` ni des tests unitaires) : un export vidéo réel
      produit par la chaîne complète, visionné.
- [ ] **NON VÉRIFIÉ** — Version publiée identifiée (tag/commit/hash du build
      utilisé pour le Short) et notes de version à jour.
- [ ] **NON VÉRIFIÉ** — Chaîne YouTube de destination confirmée par Nlox
      (compte, nom exact) et accès de publication vérifié sans publier.
- [ ] **NON VÉRIFIÉ** — Licence/marque YourCut relues pour une présentation
      publique (mention « Basé sur YourCut AI by Quantum, créé par Nlox »
      dans le logiciel seulement, rien d'imposé dans la vidéo sauf décision
      contraire de Nlox).

## 1. Scénario

- [ ] Objectif du Short écrit en une phrase : prouver quoi, exactement
      (ex. « une IA monte ce Short de bout en bout via le MCP Quantum »).
- [ ] Durée cible fixée (recommandé : ≤ 60 s pour un test lisible) et format
      9:16 décidé avant production.
- [ ] Script/plan par plans écrit : accroche (3 premières secondes), beats,
      chute/CTA, texte à l'écran par plan, voix/narration mot pour mot.
- [ ] Aucune promesse non prouvée dans le script (« 100 % autonome »,
      « parfait », chiffres) : chaque affirmation renvoie à une preuve du §10.
- [ ] Ton et langue validés (français par défaut), aucune mention d'un
      produit/tiers non vérifiée, aucune donnée personnelle à l'écran.
- [ ] Scénario approuvé par Nlox **avant** production (preuve : message daté).

## 2. Assets — droits vérifiés un par un

Pour chaque asset (vidéo, image, musique, SFX, voix, police, logo) :

- [ ] Source exacte notée (URL/origine, date de récupération, auteur).
- [ ] Licence lue à la source et compatible avec une publication YouTube
      monétisable ; copie ou lien archivé dans le dossier de preuves (§10).
- [ ] Attribution requise identifiée et placée là où la licence l'exige
      (description et/ou écran), ou « aucune attribution requise » prouvé.
- [ ] Musique : bibliothèque YouTube ou licence vérifiée — jamais un titre
      connu sans droit, jamais de ralentissement/altération non autorisée.
- [ ] Voix : synthèse/clonage uniquement avec droits commerciaux vérifiés ;
      aucun clonage d'une voix tierce sans licence écrite.
- [ ] Personnes/marques reconnaissables : droit à l'image et marques vérifiés,
      ou asset écarté.
- [ ] Assets générés par IA : modèle/service et conditions d'usage notés,
      filigrane éventuel assumé (pas de retrait de filigrane).
- [ ] Zéro asset « trouvé sur internet » sans licence : en cas de doute,
      l'asset est remplacé, pas publié.

## 3. Montage IA de bout en bout (la preuve centrale)

- [ ] Montage réalisé **par une IA via les outils `yourcut.*` du MCP Quantum
      unique**, pas à la main dans un autre logiciel puis présenté comme IA.
- [ ] Journal complet conservé : prompts, appels d'outils, paramètres,
      approbations, erreurs et reprises, avec horodatages.
- [ ] Toute intervention humaine listée honnêtement (choix du scénario,
      approbations, corrections manuelles éventuelles) — aucune retouche
      cachée ; si une retouche manuelle a eu lieu, le script/description ne
      prétend pas le contraire.
- [ ] Projet YourCut sauvegardé et réouvrable (fichier projet + assets),
      version du logiciel notée.
- [ ] Export final : 1080×1920 (9:16), cadence et codec notés, fichier
      unique identifié par **SHA-256**.
- [ ] Reproductibilité : ré-export depuis le projet sauvegardé donne un
      résultat équivalent (ou écart expliqué et documenté).

## 4. QA — visionnage complet

- [ ] Vidéo **visionnée en entier, sans avance rapide**, au moins une fois
      sur téléphone (taille réelle d'un Short) et une fois en plein écran.
- [ ] Contrôle plan par plan : coupes, raccords, images figées/noires,
      artefacts, texte tronqué ou illisible, fautes d'orthographe à l'écran.
- [ ] Audio écouté au casque **et** sur haut-parleur de téléphone : voix
      intelligible, musique non écrasante, aucun clic/saturation/silence mort.
- [ ] Synchronisation voix/texte/image vérifiée sur chaque beat.
- [ ] Première et dernière image vérifiées (pas de frame noire, boucle
      propre si visée).
- [ ] Défauts notés avec timecodes, corrigés, puis **re-visionnage complet**
      de la version corrigée (pas seulement des passages corrigés).
- [ ] Passe critic-loop : « qu'est-ce qui ferait échouer ce Short chez un
      spectateur sur son téléphone ? » — réponses traitées ou assumées par écrit.

## 5. Loudness, captions, zones sûres

- [ ] Loudness mesuré sur le fichier final (pas estimé) : cible YouTube
      ≈ −14 LUFS intégrés, true peak ≤ −1 dBTP ; valeurs mesurées notées
      avec l'outil utilisé.
- [ ] Captions/sous-titres présents et synchronisés (incrustés ou piste
      YouTube, selon décision de Nlox — ne pas appliquer par défaut une
      règle d'une autre routine) ; texte relu, aucun mot manquant/inventé.
- [ ] Lisibilité captions : taille, contraste, fond/ombre, pas plus de
      2 lignes, jamais masqués par l'interface Shorts.
- [ ] Zones sûres 9:16 respectées : aucun texte/logo/visage important dans
      les zones couvertes par l'UI Shorts (haut, bas — titre/CTA/boutons,
      colonne d'actions à droite) ; vérifié sur capture avec gabarit de
      zones sûres superposé, capture conservée.
- [ ] Miniature/first frame lisible en petit format, sans texte coupé.

## 6. Métadonnées

- [ ] Titre exact relu (accroche claire, pas de clickbait mensonger,
      longueur adaptée à l'affichage mobile).
- [ ] Description rédigée : ce que prouve le Short, lien officiel éventuel,
      attributions de licences (§2), mention IA si requise.
- [ ] Hashtags choisis et vérifiés (dont `#Shorts` si retenu), aucun hashtag
      trompeur ou de marque tierce abusive.
- [ ] Déclaration de contenu modifié/généré par IA renseignée selon les
      règles YouTube en vigueur au jour de publication (vérifiées à la source).
- [ ] Audience (conçu pour enfants ou non), visibilité et programmation
      décidées explicitement avec Nlox — rien par défaut.
- [ ] Aucun secret, lien privé, identifiant ou donnée personnelle dans le
      titre, la description, les tags ou l'écran.

## 7. Anti-doublon et intégrité avant envoi

- [ ] SHA-256 du fichier final comparé aux Shorts déjà publiés/programmés :
      pas de ré-upload d'une vidéo déjà en ligne ou en file.
- [ ] Le fichier approuvé (§8) est **exactement** celui uploadé (même hash) ;
      toute modification après approbation relance §4–§8.

## 8. Approbation de Nlox

- [ ] Nlox a visionné la version finale complète (fichier identifié par hash)
      — pas une capture, pas un extrait.
- [ ] Nlox a approuvé explicitement : vidéo, titre, description, hashtags,
      commentaire épinglé (§9), chaîne, visibilité et horaire.
- [ ] Approbation conservée (message daté) dans le dossier de preuves.
- [ ] Sans cette approbation : **ne pas publier**, même si tout le reste est
      coché. Un silence ou un « on verra » vaut refus.

## 9. Publication et commentaire épinglé

- [ ] Upload du fichier au hash approuvé, sur la chaîne confirmée au §0.
- [ ] Métadonnées saisies relues sur la page réelle avant publication
      (titre/description/hashtags/déclaration IA/audience).
- [ ] Publication ou programmation à l'horaire approuvé (fuseau
      Europe/Brussels précisé).
- [ ] URL publique vérifiée après publication : la vidéo joue, en 9:16,
      avec le bon titre et la bonne description (capture conservée).
- [ ] Commentaire épinglé publié avec le texte exact approuvé, puis épinglé
      réellement (vérifié sur la page, capture conservée) ; anti-doublon :
      un seul commentaire épinglé de ce type.
- [ ] Aucun achat, aucune promotion payante, aucun service tiers engagé
      sans accord explicite de Nlox.
- [ ] Rapport envoyé à Nlox : URL, horaire, hash du fichier, texte exact du
      commentaire épinglé, écarts éventuels par rapport au plan.

## 10. Preuves à conserver

Dossier unique, daté, jamais écrasé par une version ultérieure :

- [ ] Fichier vidéo final + SHA-256, fichier projet YourCut, assets sources.
- [ ] Journal du montage IA (§3) : prompts, appels MCP, approbations, erreurs.
- [ ] Preuves du §0 : `tools/list` daté, session authentifiée, version/build.
- [ ] Scénario approuvé, licences/attributions de chaque asset (§2).
- [ ] Mesures loudness/true peak, capture zones sûres, notes QA avec
      timecodes et re-visionnage (§4–§5).
- [ ] Métadonnées finales exactes, approbation datée de Nlox (§8).
- [ ] URL publique, captures post-publication et du commentaire épinglé,
      rapport envoyé à Nlox (§9).
- [ ] Liste explicite de ce qui reste **non prouvé** par ce Short (ex.
      autres plateformes, autres formats, charge, appareil de Nlox) — le
      Short ne doit pas être présenté comme prouvant plus qu'il ne montre.

## Critères d'arrêt (stop immédiat)

- MCP Quantum non publié, auth non prouvée, ou montage non reproductible → §0.
- Droit d'un asset douteux, voix/musique non licenciée → remplacer ou arrêter.
- QA incomplète, loudness/captions/zones sûres non mesurés → pas d'upload.
- Approbation de Nlox absente, ambiguë ou portant sur un autre fichier → pas
  de publication, pas de commentaire.
- Écart entre ce que montre le Short et ce qui s'est réellement passé
  (retouche cachée, autre logiciel) → corriger le montage ou le discours,
  jamais publier l'écart.

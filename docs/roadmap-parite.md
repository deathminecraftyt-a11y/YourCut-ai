# YourCut AI by Quantum — roadmap de parité priorisée

Établi le 2026-12-21, à partir de l'état commité `ee6a4e8`
(vague 5 + MCP Quantum unique). Méthode chief-of-staff : chaque
affirmation d'état est datée et rattachée à ce commit ; les vagues
ci-dessous sont des propositions ordonnées, pas des promesses de
dates. Aucune vague n'est « terminée » sans la preuve réelle indiquée
dans sa colonne **Preuve de sortie**.

Sources internes : [`OBJECTIFS.md`](OBJECTIFS.md) (vision et modules),
[`BILAN-RESTE-A-FAIRE.md`](BILAN-RESTE-A-FAIRE.md) (état tâche par
tâche au 2026-12-21, HEAD alors `8bf59ae`), [`progress.md`](progress.md)
(journal et autorisation d'autonomie de Nlox du 2026-12-21).

## Ce que « parité » veut dire ici

Parité **fonctionnelle**, pas copie d'interface : pouvoir faire dans
YourCut, gratuitement et pilotable par IA avec approbation, ce qu'un
monteur fait aujourd'hui dans DaVinci Resolve Studio (montage,
couleur, Fusion, Fairlight), Premiere Pro + After Effects (montage,
motion), et CapCut (Shorts rapides, captions, templates). Le
différenciateur YourCut reste l'IA d'abord : plan prévisualisé, diff,
approbation, journal, annulation, QA automatique — aucune vague ne
doit contourner ce flux.

État au 2026-12-21 (`ee6a4e8`) : les trois apps Montage/Effets/Audio
(base Craft modifiée), le noyau IA (bundle, journal, snapshots,
opérations, confinement), le MCP local, les moteurs séparés
(FFmpeg, scènes, silences, voix, Blender, MLT, OBS), l'export
OTIO/EDL/FCPXML, les templates Quantum, la PWA web et la collab
sandboxée existent en code commité. Ce qui manquait à l'audit du
2026-12-21 n'était presque jamais du code : c'était la **preuve sur
surface réelle** (GUI lancées, moteurs réels, MCP Quantum live,
installeurs produits, appareil réel). La première vague ci-dessous
est donc une vague de preuves : impact maximal, effort minimal.

## Échelle effort / impact

- **Effort** : S = un agent, quelques heures · M = un agent, 1–3 jours ·
  L = plusieurs agents coordonnés, ~1 semaine · XL = chantier
  multi-vagues. Estimations relatives pour agents IA parallèles en
  zones exclusives, pas des engagements calendaires.
- **Impact** : 5 = débloque l'usage réel ou la distribution ·
  4 = fonction quotidienne d'un monteur · 3 = fonction pro régulière ·
  2 = confort · 1 = niche.
- **Ratio** = impact ÷ effort (S=1, M=2, L=4, XL=8). L'ordre des
  vagues suit le ratio, corrigé par les dépendances : une tâche à
  fort ratio qui dépend d'une preuve non faite passe après elle.

## Vue d'ensemble

| Vague | Thème | Effort global | Impact | Pourquoi à cette place |
|---|---|---|---|---|
| 6 | Preuves produit | M | 5 | Tout le code existe ; sans preuve, rien n'est livrable ni annonçable |
| 7 | Montage quotidien (parité CapCut/Premiere) | L | 5 | Les gestes de tous les jours, surtout Shorts ; moteurs déjà là, à brancher en GUI |
| 8 | Couleur + audio pro (parité Resolve/Fairlight) | L | 4 | Le fossé pro le plus visible après le montage de base |
| 9 | IA créative branchée | L | 4 | Différenciateur Quantum ; moteurs open source prêts, GPU externe |
| 10 | Effets / motion (parité Fusion/AE) | XL | 4 | Gros chantier ; templates et Blender couvrent l'essentiel en attendant |
| 11 | Collaboration, plugins, mobile natif, stores | XL | 3 | Valeur réelle mais seulement une fois le produit prouvé et utilisé |

Les vagues 7 et 8 peuvent démarrer en parallèle dès que la vague 6 a
produit ses preuves GUI (zones disjointes : Montage d'un côté,
couleur/audio de l'autre). La vague 9 peut avancer en parallèle des
7/8 car ses moteurs sont des processus séparés. Les vagues 10 et 11
attendent leurs prérequis explicites.

---

## Vague 6 — Preuves produit (effort M, impact 5)

Objectif : transformer « code commité » en « vu fonctionner », puis
publier la première release de test autorisée par Nlox le 2026-12-21.

| # | Tâche | Effort | Impact | Zone agent | Preuve de sortie |
|---|---|---|---|---|---|
| 6.1 | Lancer et capturer les 3 GUI (Montage, Effets, Audio), fonds royal inclus | S | 5 | QA / captures | Captures réelles datées des 3 apps, états vide/erreur compris |
| 6.2 | Shorts de bout en bout par l'IA : import → coupes → captions → voix → ducking → export 9:16 | M | 5 | `yourcut/shorts/` | MP4 ffprobe 1080×1920 + images extraites + écoute/niveaux vérifiés |
| 6.3 | MCP Quantum live : `list-tools` réel + une écriture approuvée `yourcut.*` de bout en bout | M | 5 | MCP Quantum + `yourcut/mcp/` | Appel réel journalisé, diff approuvé, undo prouvé |
| 6.4 | Smoke tests moteurs réels : faster-whisper modèle chargé, PySceneDetect installé, Blender, melt, OBS connecté | M | 4 | `yourcut/engines/` | Sortie réelle de chaque moteur sur un média de test, ou absence dite |
| 6.5 | Mesures audio réelles : ducking entendu/mesuré, loudness -14/-16/-23 LUFS sur sortie | S | 4 | Audio / QA | Mesures LUFS chiffrées sur fichiers exportés |
| 6.6 | Release de test : installeurs 3 plateformes + SHA256, installation réelle sur au moins 1 plateforme | M | 5 | `packaging/`, CI | Release publiée, empreintes vérifiées, lancement réel constaté |
| 6.7 | PWA sur tablette/téléphone réels (rendu, tactile, hors-ligne) | S | 4 | `yourcut/web/` | Captures appareil réel, verdict consigné |
| 6.8 | `packaging/validate.py` vert en continu (garde anti-marque amont) | S | 3 | CI | Job CI vert sur main |

Sortie de vague : un utilisateur peut télécharger, installer, lancer,
et une IA peut monter une vraie Shorts via le MCP Quantum. Tant que
6.1–6.3 et 6.6 ne sont pas prouvés, aucune annonce publique au-delà
d'« alpha de test ».

## Vague 7 — Montage quotidien, parité CapCut / Premiere (effort L, impact 5)

Objectif : les gestes quotidiens d'un créateur Shorts/YouTube sans
quitter YourCut. La plupart des moteurs existent déjà (vagues 2–4) ;
le travail est surtout l'intégration GUI + opérations IA typées.

| # | Tâche | Effort | Impact | Zone agent | Preuve de sortie |
|---|---|---|---|---|---|
| 7.1 | Captions mot à mot stylées (karaoké, presets Shorts) branchées GUI + IA | M | 5 | `yourcut/captions/` + Montage | Shorts exportée avec captions animées vérifiées en images |
| 7.2 | Montage par le texte : transcrire, supprimer des mots = couper la vidéo | M | 5 | Montage + captions | Vidéo réelle remontée par le texte, diff IA approuvé |
| 7.3 | Recadrage intelligent 16:9 → 9:16/1:1 (suivi sujet, zones sûres) | M | 5 | Montage / moteurs | Même source exportée en 3 formats, sujet cadré vérifié |
| 7.4 | Proxies + rendu en arrière-plan + file de jobs visible | M | 4 | Noyau + Montage | Projet 4K fluide en proxy, export en file sans bloquer l'UI |
| 7.5 | Autosave, récupération après crash, historique de versions visuel | S | 4 | `yourcut/core/` | Crash simulé → projet récupéré à la dernière opération |
| 7.6 | Média : recherche, étiquettes, smart bins, détection plans/silences en GUI | M | 4 | Montage | Rushes réels triés/filtrés, propositions IA approuvées |
| 7.7 | Vitesse : rampes, freeze frame, reverse ; stabilisation | M | 4 | Montage / FFmpeg | Clips réels avant/après mesurés (images + durée) |
| 7.8 | Clips composés/imbriqués, calques d'ajustement, multicam basique | L | 4 | Montage | Projet réel multicam monté et exporté |
| 7.9 | Bibliothèque d'assets libres intégrée (musique/SFX/stock, licences affichées) | M | 3 | Montage + catalogue | Asset importé avec licence tracée dans le projet |
| 7.10 | Templates Shorts/YouTube prêts à remplir (hook, chapitres, outro) | S | 4 | `yourcut/templates/` | 6+ templates validés et rendus en vidéo réelle |

Sortie de vague : un créateur peut produire sa vidéo quotidienne
entièrement dans YourCut, à la main ou via IA, au niveau de confort
CapCut pour les Shorts et Premiere pour le montage courant.

## Vague 8 — Couleur et audio pro, parité Resolve / Fairlight (effort L, impact 4)

| # | Tâche | Effort | Impact | Zone agent | Preuve de sortie |
|---|---|---|---|---|---|
| 8.1 | Scopes temps réel (waveform, vectorscope, parade) | M | 4 | Montage couleur | Scopes affichés sur clip réel, valeurs cohérentes |
| 8.2 | LUT (.cube) import/application + galerie de looks Quantum | S | 4 | Montage couleur | Avant/après exporté, LUT tracée dans le projet |
| 8.3 | Gestion couleur OpenColorIO/ACES, profils d'entrée caméra (log) | L | 4 | Montage / moteurs | Clip log converti proprement, pas de dérive mesurée |
| 8.4 | HDR : aperçu, métadonnées d'export, tone mapping | L | 3 | Montage / FFmpeg | Export HDR vérifié ffprobe + aperçu |
| 8.5 | Audio : EQ, compresseur, de-esser, gate en GUI Audio + opérations IA | M | 4 | Audio | Chaîne voix réelle mesurée avant/après |
| 8.6 | Nettoyage voix (débruitage) et séparation stems (Demucs, processus séparé) | M | 4 | `yourcut/engines/` | Voix/musique séparées sur morceau réel, écoute vérifiée |
| 8.7 | Mixage multipiste complet : bus, automation, loudness de livraison mesuré | M | 4 | Audio | Mix réel exporté aux cibles -14/-16/-23 LUFS prouvées |
| 8.8 | Plugins audio LV2/VST hébergés en processus séparé sandboxé | L | 3 | Audio | Un plugin tiers réel chargé sans accès libre au disque |

Sortie de vague : étalonnage et mixage de niveau Resolve/Fairlight
pour les usages courants, sans prétendre au HDR cinéma complet.

## Vague 9 — IA créative branchée (effort L, impact 4)

Moteurs open source en processus séparés, GPU externe gratuit quand
possible ; chaque génération passe par plan + approbation + journal,
et chaque modèle affiche sa licence avant usage.

| # | Tâche | Effort | Impact | Zone agent | Preuve de sortie |
|---|---|---|---|---|---|
| 9.1 | Premier montage automatique complet (plans + silences + sélection) en un plan approuvable | M | 5 | Noyau + moteurs | Rushes réels → rough cut approuvé → export QA |
| 9.2 | Recherche sémantique dans les rushes (« trouve le plan où… ») | M | 4 | Noyau lecture | Requête réelle retrouvant les bons timecodes |
| 9.3 | Détourage vidéo (SAM 2 / rembg) et fond vert propre | M | 4 | Moteurs GPU | Sujet détouré sur vidéo réelle, bords vérifiés en images |
| 9.4 | Upscale (Real-ESRGAN) et interpolation (RIFE) en jobs | M | 3 | Moteurs GPU | Clip réel upscalé/interpolé, ffprobe + images |
| 9.5 | Traduction + doublage IA (voix consentie, lip-sync si faisable) | L | 4 | Voix + captions | Shorts doublée FR→EN vérifiée à l'écoute |
| 9.6 | Génération image/vidéo (Wan 2.2 et successeurs libres) en B-roll | L | 3 | Moteurs GPU | Plan généré intégré à un montage réel, licence affichée |
| 9.7 | Résumé de rushes et suggestions de hooks/titres pour Shorts | S | 3 | Noyau lecture | Suggestions sur projet réel, aucune écriture sans approbation |

Sortie de vague : l'IA ne fait pas que piloter le montage, elle
produit et retrouve de la matière — toujours sous approbation.

## Vague 10 — Effets et motion, parité Fusion / After Effects (effort XL, impact 4)

Prérequis : vague 7 sortie (montage quotidien solide) ; en attendant,
templates Quantum + moteur Blender couvrent les besoins courants.

| # | Tâche | Effort | Impact | Zone agent | Preuve de sortie |
|---|---|---|---|---|---|
| 10.1 | Éditeur de courbes keyframes (graph editor) Effets + Montage | M | 4 | Effets | Animation réelle réglée aux courbes, rendue |
| 10.2 | Masques et roto assistés IA, tracking de points/plan | L | 4 | Effets / moteurs | Objet suivi et masqué sur vidéo réelle |
| 10.3 | Compositing nodal via Natron (processus séparé) + OpenFX | L | 3 | Moteurs | Graphe nodal réel rendu dans un projet YourCut |
| 10.4 | Caméra 3D, calques 3D, texte 3D (Blender en moteur) | L | 3 | Effets / Blender | Titre 3D réel intégré et exporté |
| 10.5 | Expressions/scripts d'animation sandboxés (jamais de code libre non approuvé) | L | 3 | Effets / noyau | Expression réelle exécutée en sandbox, journalisée |
| 10.6 | Bibliothèque de templates motion partageables (format ouvert, licences) | M | 3 | `yourcut/templates/` | Template tiers importé, rendu, licence tracée |
| 10.7 | Manim intégré pour animations explicatives | S | 2 | Moteurs | Animation Manim réelle dans un montage |

Sortie de vague : motion design et VFX courants sans quitter
l'écosystème ; le nodal complet reste délégué à Natron/Blender.

## Vague 11 — Collaboration, interchange, mobile natif, stores (effort XL, impact 3)

Prérequis : produit prouvé (vague 6) et utilisé (vagues 7–8) ;
relecture licence/marque conclue avant tout store.

| # | Tâche | Effort | Impact | Zone agent | Preuve de sortie |
|---|---|---|---|---|---|
| 11.1 | Commentaires et revue : liens de preview, annotations timecodées | M | 3 | Collab / web | Revue réelle par un tiers, commentaires résolus |
| 11.2 | Collaboration temps réel multi-utilisateur (au-delà de l'import sandboxé actuel) | XL | 3 | Collab / noyau | Deux sessions éditant le même projet sans perte |
| 11.3 | Interchange élargi : AAF, import projets Kdenlive/Shotcut/OpenShot, pertes rapportées | L | 3 | `yourcut/export/` | Projet tiers réel importé, rapport de pertes exact |
| 11.4 | Apps mobiles natives Android/iOS (au-delà de la PWA) | XL | 3 | Mobile | App installée sur appareil réel, montage simple prouvé |
| 11.5 | Signature/notarisation et stores (décision Nlox + avis licence/marque d'abord) | L | 3 | Packaging | Installeur signé vérifié, ou décision documentée de ne pas y aller |
| 11.6 | Sync cloud opt-in chiffrée des projets (local d'abord, jamais obligatoire) | L | 2 | Collab | Projet synchronisé entre 2 machines, clés chez l'utilisateur |

## Hors roadmap (décisions déjà prises, à ne pas rouvrir sans Nlox)

- Aucun code GPL/AGPL copié ou lié dans le noyau : moteurs séparés
  uniquement (voir `OBJECTIFS.md`, section Licence et risques).
- Aucune copie d'interface Adobe ni lecture `.prproj` promise : la
  parité est fonctionnelle, l'identité reste Quantum.
- Aucun cloud obligatoire, aucun compte requis pour monter en local,
  aucun filigrane sur les vidéos exportées.
- Remotion seulement en module optionnel étiqueté, jamais dépendance
  du cœur.
- Aucune vente du logiciel, y compris modifié (licence YourCut).

## Règles d'exécution des vagues

1. **Zones exclusives** : un agent par zone de fichiers, intégration
   par le coordinateur, un commit par tâche, build vert à chaque pas
   (règle Nlox du 2026-12-21, voir `progress.md`).
2. **Preuve avant « terminé »** : la colonne Preuve de sortie est le
   critère d'acceptation ; tests verts seuls ne suffisent pas pour
   une surface GUI, un moteur ou un appareil.
3. **IA sous approbation** : toute nouvelle capacité d'écriture
   arrive avec son opération typée, son plan prévisualisable, son
   entrée de journal et son undo — sinon elle n'entre pas.
4. **Licences** : tout moteur ou asset ajouté affiche sa licence et
   passe la relecture avant distribution ; `packaging/validate.py`
   reste vert.
5. **Réordonnancement** : si une preuve de vague 6 échoue, la vague
   concernée repasse devant les suivantes ; le ratio effort/impact
   ne prime jamais sur un blocage réel constaté.

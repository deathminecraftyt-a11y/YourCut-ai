# Décision nom — garder ou renommer « YourCut AI by Quantum »

> **2026-12-21. Document de décision, pas un avis juridique.** Il transforme
> le constat de `docs/licence/marques.md` en choix tranchable par Nlox :
> options, alternatives testées en surface, coût réel du renommage mesuré
> dans le dépôt, et checklist à cocher avant tout store. Aucun commit dans
> cette tâche ; aucun nom ci-dessous n'est déclaré disponible.

## 1. Le risque en une page (détail : `marques.md` §1–2, §4)

| Fait vérifié (2026-12-21) | Conséquence |
|---|---|
| **YouCut** : 100 M+ téléchargements Google Play, même fonction exacte, une lettre d'écart, prononciation quasi identique | Confusion probable aux yeux d'un store ou d'un titulaire |
| Marque **YOUCUT** défendue activement (opposition USPTO 24/06/2026 contre « YouOut », classe 9) | Titulaire qui surveille ; « YourCut » est plus proche que « YouOut » |
| **« YourCut » exact déjà sur l'App Store** (tiers, montage MP3/vidéo) | Nom exact indisponible/confus chez Apple, plainte copycat possible (guidelines 4.1/5.2.1) |
| « YourCut » descriptif (« your cut »), « AI » descriptif, « *Cut » banalisé (CapCut/YouCut) | Distinctivité faible : même sans litige, trouvabilité et support mal dirigés |
| Décision tracée `docs/OBJECTIFS.md` l.208-209 : risque accepté, **à réévaluer avant store ou commercialisation** | Ce document est cette réévaluation ; la décision reste à Nlox |

Niveau par canal (`marques.md` §4) : Google Play et App Store **élevé**,
Microsoft Store moyen, Flathub/Snap moyen-faible, GitHub Releases/site
Quantum faible relatif (canal actuel), MCP hébergé moyen et croissant avec
la publicité du service.

## 2. Les trois options

### Option A — Garder « YourCut AI by Quantum » en acceptant le risque

- **Pour** : zéro coût de renommage, identité déjà figée (app_id, logo
  Y Nova Cut, extensions `.yourcut*`, outils MCP `yourcut.*`), nom parlant.
- **Contre** : risque maximal précisément là où le produit veut aller
  (stores mobiles, MCP public) ; un renommage forcé après publication
  coûte une nouvelle app (perte fiche/avis, nouvel app_id) ; déposer la
  marque attirerait l'opposition du titulaire YouCut.
- **Condition minimale si choisie** : acceptation écrite et datée de Nlox
  (§6), jamais « YourCut » seul (toujours la forme complète + logo),
  aucun mot-clé tiers, plan de renommage d'urgence prêt (§5, porte 3),
  pas de dépôt de marque sans antériorité professionnelle.

### Option B — Renommer maintenant, avant tout store (recommandée)

- **Pour** : le coût de renommage est aujourd'hui au plus bas (alpha,
  pas de fiche store, pas de base installée publique, MCP non déployé) ;
  un nom inventé distinctif est défendable, trouvable, déposable.
- **Contre** : perte du nom parlant et du logo « Y » tel quel ; travail
  technique mesuré au §4 ; le nouveau nom doit passer les mêmes portes
  (antériorité, stores, domaine) — renommer sans vérifier ne fait que
  déplacer le risque.
- **Transition douce possible** : « YourCut » devient nom de code interne
  / ancien nom mentionné factuellement (« anciennement YourCut ») pendant
  une période limitée, si un juriste le juge défendable ; les formats
  `.yourcut*` restent lisibles en import legacy.

### Option C — Hybride : marque principale distinctive + descriptif Quantum

Forme type : **« <Nom distinctif> — montage IA par Quantum »**, le
descriptif portant la fonction, le nom inventé portant la marque.
« YourCut » n'apparaît plus comme marque (au mieux en descriptif
secondaire validé par un juriste, sinon pas du tout).

- **Pour** : combine distinctivité (B) et clarté fonctionnelle ; le
  descriptif peut évoluer sans toucher à la marque.
- **Contre** : deux éléments à faire vivre ; si « YourCut » subsiste
  visiblement, le risque de l'option A subsiste avec lui.
- C'est en pratique la forme d'exécution recommandée de l'option B.

**Recommandation de ce document** : B exécutée en forme C, décidée
**avant** la première soumission store et avant le déploiement public du
MCP `yourcut.*` (le nom des outils et scopes fige aussi une identité
publique). Garder A n'est cohérent que si le produit reste durablement
hors stores mobiles grand public.

## 3. Alternatives : éliminées et shortlist à vérifier

### 3.1 Éliminées par signal public du 2026-12-21 (même secteur vidéo)

Recherches web du jour — ces noms sont **déjà utilisés en montage vidéo**,
les reprendre reproduirait le problème YourCut/YouCut :

| Nom | Signal |
|---|---|
| NovaCut / Nova Cut | App Store « NovaCut - Video Editor & Maker », novacut.ai (éditeur IA, MCP), projet macOS, app Android — saturation totale malgré le lien avec le logo Nova |
| Reelora | « Reelora Pro — Local Video Editor for AI Agents » (skill MCP) |
| Montara | Moteur de production vidéo local-first (Devpost, 2026-11-24) |
| Cutora | Éditeur IA talking-head (usecutora.com) + panel Premiere + app Play |
| Quantora | Logiciels de gestion/finance actifs (hors vidéo, mais signe occupé en logiciel) |
| Montage (seul) | Apps et éditeurs existants, descriptif pur, non distinctif |
| Klipora | Trop proche phonétiquement de « Clipora: AI Studio Video Tools » |
| Qutora | Trop proche de « Quotora » (logiciel) et prononciation incertaine |

Leçon : le champ « *Cut / *Reel / Nova* / Mont* » en vidéo est saturé.
Un nom inventé sans « cut/reel/clip » a plus de chances d'être libre
**et** distinctif ; la fonction se dit dans le descriptif (option C).

### 3.2 Shortlist de travail (NON vérifiée — aucune disponibilité affirmée)

Candidats inventés, courts, prononçables en français et en anglais,
compatibles avec l'univers Quantum/Nova et un logo lettre + étoile.
Aucune collision vidéo n'est apparue dans les recherches du 2026-12-21
pour ceux marqués ◐, ce qui ne prouve rien (pas de registre consulté) :

| Candidat | Lecture | Atouts | Points de vigilance |
|---|---|---|---|
| **Quantiva** ◐ | Quantum + -iva | Lien écosystème immédiat, distinctif | Proche de « Quantiv » (services IA, Londres) — antériorité à trancher |
| **Novantia** ◐ | Nova + -antia | Garde l'étoile Nova du logo, sonorité premium | Aucun lien fonctionnel (descriptif nécessaire) |
| **Qorva** | Q + orva | Très court, logo Q + étoile réutilisable (Quantum Gestion) | Prononciation à tester FR/EN |
| **Vantiq** | vanti- + q | Court, tech, Q final Quantum | Sens opaque, orthographe à épeler |
| **Tavora** | inventé | Doux, international, facile à dire | Aucun ancrage Quantum/Nova |
| **Zentara** | zen + tara | Mémorable, distinctif | Longueur moyenne, aucun ancrage |
| **Qmontage** ◐ | Q + montage | Fonction + Quantum en un mot | Semi-descriptif, distinctivité moyenne, FR seulement |
| **Reelq** ◐ | reel + q | Court, fonctionnel | « Reel » saturé, prononciation ambiguë |

Notation à faire par Nlox (1–5) avant toute vérification payante :
**plaisir du nom / prononciation / logo imaginable / lien Quantum**.
Garder 2–3 finalistes : la vérification d'antériorité (§5) se fait sur
les finalistes, pas sur un seul nom (un refus ne doit pas tout relancer).

### 3.3 Critères qu'un finaliste doit passer (tous, pas la plupart)

- [ ] Aucune app de montage/photo/audio au nom identique ou phonétiquement
      proche sur Google Play **et** App Store (captures datées).
- [ ] Recherche d'antériorité professionnelle : EUIPO + BOIP (Benelux) +
      USPTO + OMPI, classes 9/41/42 à confirmer, similitude phonétique
      incluse, avis écrit. Aucun achat/dépôt sans accord explicite de Nlox.
- [ ] Domaine raisonnable libre (`.app`/`.io`/`.ai` ou sous-domaine
      Quantum assumé) et handles GitHub/YouTube/réseaux cohérents.
- [ ] Prononcé correctement du premier coup par un francophone et un
      anglophone ; épelable au téléphone sans erreur.
- [ ] Aucun sens gênant dans les langues visées ; logo lettre + étoile
      Nova dessinable en blanc sur noir (continuité avec Y Nova Cut /
      Q Nova) et en bleu royal translucide.
- [ ] Titre store complet ≤ 30 caractères avec descriptif
      (ex. « Quantiva — Montage IA Quantum » : à compter par finaliste).

## 4. Coût technique du renommage, mesuré le 2026-12-21

Grep sur les fichiers suivis par git : **458 fichiers, 3 766 lignes**
contiennent « yourcut » (insensible à la casse) — dont 206 dans `craft/`
(majoritairement code interne hérité), 121 dans `yourcut/`, 91 dans
`docs/`, 14 dans `packaging/`. Tout n'est pas à renommer : le coût réel
se concentre sur l'identité publique et les contrats.

| Zone | Éléments figés aujourd'hui | Renommage |
|---|---|---|
| Packaging | `packaging/identity.json` : produit, `app_id io.github.deathminecraftyt_a11y.YourCut` (+ `.Montage/.Effets/.Audio`), binaires `yourcut-*`, extensions `.yourcut/.yourcut-effets/.yourcut-audio`, MIME `application/x-yourcut-*`, UpgradeCode Windows | Source unique : régénérer depuis identity.json ; nouvel UpgradeCode à décider (continuité d'installation vs rupture propre, avant tout store = rupture propre possible) |
| Formats de projet | `.yourcut*` lus/écrits par les 3 apps | Nouvelle extension + import legacy `.yourcut*` conservé (comme `.fcproj` aujourd'hui) : les projets existants restent ouvrables |
| MCP Quantum | Outils `yourcut.*` (73), scopes `quantum:yourcut:read/write/render/admin` | **Non déployé** : renommer avant déploiement = coût quasi nul ; après = rupture d'API publique. C'est l'argument délai le plus fort |
| Licence | `LICENSE` §2 (clause marque YourCut/Quantum), attribution « Basé sur YourCut AI by Quantum, créé par Nlox » | Mettre à jour le signe protégé et la mention d'attribution ; garder une trace de l'ancien nom pour les versions déjà diffusées |
| Dépôt / distribution | GitHub `deathminecraftyt-a11y/YourCut-ai`, release v0.1.0-test, logo `assets/logo/yourcut-*` | Renommer le dépôt (redirection GitHub automatique), nouvelles releases sous le nouveau nom, logo redessiné lettre + étoile |
| Code interne | Chaînes, chemins, profils, `APP_NAME`, aides CLI (cf. restes ArtCraft, `marques.md` §3.2) | À faire en même passe que le nettoyage P0 des marques amont : un seul chantier « identité visible », un seul grep de non-régression |

Conclusion coût : **faisable en une passe coordonnée tant que le MCP
n'est pas déployé et qu'aucun store n'est soumis** ; chaque canal public
ajouté (store, MCP, campagne) rend le même renommage plus cher et
partiellement irréversible (app_id publié = nouvelle app si changé).

## 5. Checklist décision (portes, dans l'ordre)

### Porte 0 — Décision (bloque tout le reste)

- [ ] Nlox choisit A, B ou C (§2) et le note au §6, daté.
- [ ] Si B/C : notation des candidats (§3.2), 2–3 finalistes retenus.
- [ ] Si A : acceptation écrite du risque + périmètre assumé (canaux
      interdits tant que A tient : stores mobiles grand public).

### Porte 1 — Vérification du ou des noms (avant tout engagement)

- [ ] Contrôles gratuits par finaliste : stores (Play/App Store),
      recherche web exacte + phonétique, domaine, handles — preuves datées.
- [ ] Antériorité professionnelle sur les finalistes survivants
      (EUIPO/BOIP/USPTO/OMPI, classes 9/41/42) — accord de Nlox avant
      toute dépense ; avis écrit conservé.
- [ ] Même recherche, une fois, pour « Quantum » comme marque ombrelle
      (un problème là contaminerait tout l'écosystème, `marques.md` §1.2).
- [ ] Nom final arrêté seulement après avis ; aucun dépôt de marque
      avant l'antériorité (un dépôt attire l'opposition).

### Porte 2 — Exécution (si renommage)

- [ ] `packaging/identity.json` régénéré (produit, app_id, binaires,
      extensions, MIME, UpgradeCode) ; `packaging/validate.py` étendu au
      nouveau nom et aux chaînes visibles `craft/*/apps`.
- [ ] Nettoyage identité visible en une passe : restes ArtCraft
      (`marques.md` §3.2) + ancien nom ; attribution NOTICE/README Craft
      **conservée** (obligation de licence, pas du branding).
- [ ] MCP renommé avant déploiement : outils `<nom>.*`, scopes
      `quantum:<nom>:*`, guide IA mis à jour.
- [ ] Formats : nouvelle extension écrite, `.yourcut*` toujours lus.
- [ ] Licence §2 et mention d'attribution mises à jour ; logo nouveau
      (sources datées, originalité documentée) ; dépôt GitHub renommé.
- [ ] Preuve finale : installeur réel inspecté (propriétés, About,
      aides CLI, .desktop) + captures des 3 apps relues — pas seulement
      le grep du code source.

### Porte 3 — Lancement (quel que soit le nom)

- [ ] Fiche store : titre complet avec descriptif, aucun mot-clé tiers
      (YouCut/CapCut/Premiere/After Effects/FilmCraft), captures sans
      marque tierce, compte développeur au nom du titulaire réel.
- [ ] Dossier de droits prêt en cas de plainte : création du logo datée,
      décisions, avis d'antériorité, ce document et `marques.md`.
- [ ] Plan de renommage d'urgence écrit (formats lisibles, redirections,
      migration app_id assumée) — obligatoire si option A, prudent sinon.
- [ ] Surveillance : alertes sur le nom retenu et les noms voisins ;
      revérification des marques amont à chaque sync Craft.

### À ne pas faire (rappel `marques.md` §5)

- Ne pas soumettre Google Play / App Store sous « YourCut » avant la
  porte 0 ; ne pas déposer « YourCut » en marque avant antériorité.
- Ne pas utiliser YouCut/CapCut/Premiere/After Effects/FilmCraft en
  mots-clés, titre, captures ou publicité comparative.
- Ne pas retirer l'attribution Craft de `NOTICE`/`LICENSES/`.
- Ne pas présenter le produit comme affilié/approuvé par un tiers,
  ni comme « clone » d'un logiciel tiers.

## 6. Formulaire de décision (à remplir par Nlox)

```text
Date :
Option choisie : A (garder) / B (renommer) / C (hybride)
Si B/C, finalistes retenus (2–3) :
Si A, canaux assumés et canaux interdits :
Budget antériorité professionnelle accepté : oui / non / à décider
Signature (nom) :
```

## 7. Non vérifié et limites

- Aucun avis juridique, aucune recherche officielle d'antériorité
  (EUIPO/BOIP/USPTO/OMPI), aucun contrôle de disponibilité domaine/
  handles/store des candidats du §3.2 n'ont été faits : les signaux web
  du 2026-12-21 éliminent des noms, ils n'en valident aucun.
- Le coût du §4 est un grep de texte suivi par git, pas une estimation
  d'heures ni une inspection de binaires ; le rendu réel (captures,
  installeurs) reste à prouver à la porte 2.
- Le statut exact des marques YOUCUT/CAPCUT et l'existence
  d'enregistrements « YourCut »/« Quantum » en UE/Benelux restent non
  vérifiés (`marques.md` §6).

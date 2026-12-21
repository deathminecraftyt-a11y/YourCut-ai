# Étape 6 (agent 2/3) — Articulation licence YourCut × code Craft

Skill appliqué : `vibe-coding-security-audit` (vérifier dans le vrai code,
preuves, non-vérifié explicite). Audit en lecture seule le 2026-12-21.
Aucun push, aucune modification de LICENSE/NOTICE : propositions seulement.
Ce document n'est pas un avis juridique ; relecture par un juriste requise
avant distribution publique.

## Preuves vérifiées

- Dépôt YourCut-ai : `LICENSE` v1.0 du 2026-12-20 (permanente, vente
  interdite même après modification, mention dans le logiciel seulement,
  aucune mention/filigrane dans les vidéos), `NOTICE`, `README.md`.
- `storytold/filmcraft`, `effectcraft`, `soundcraft`, `craft-libs` :
  GitHub déclare Apache-2.0 ; chaque dépôt contient `LICENSE-APACHE`,
  `LICENSE-MIT` et `NOTICE`. Le NOTICE FilmCraft précise : **double
  licence MIT OU Apache-2.0, au choix du réutilisateur**, copyright
  « 2026 ArtCraft Team and the FilmCraft contributors ».
- **Marque ArtCraft exclue** : nom, wordmark et logos `docs/brand/` sont des
  marques de l'ArtCraft Team, pas open source, termes dans
  `docs/brand/LICENSE-brand.txt`. À retirer/remplacer dans le fork.
- Tiers embarqués Craft : polices Inter/Noto Serif/JetBrains Mono et
  craft-fonts en **OFL-1.1** (textes OFL à conserver), images démo
  domaine public/CC0 (ATTRIBUTION.md), icônes egui MIT. `craft-libs`
  contient un dossier `licenses/` (thèmes, pdf, jpeg…) à inventorier.

## Le principe d'articulation (3 couches)

| Couche | Contenu | Licence | Vente |
|---|---|---|---|
| 1. Base Craft reprise | Code FilmCraft/EffectCraft/SoundCraft/craft-libs, modifié ou non | **MIT ou Apache-2.0 au choix** (on choisit Apache-2.0, garder les deux textes) | Autorisée par Apache/MIT pour ces parties d'origine : impossible à interdire rétroactivement |
| 2. Code YourCut | Cerveau IA, projet JSON, journal, MCP `yourcut.*`, style Quantum, intégrations écrites par Nlox/Quantum | **Licence YourCut permanente** | Interdite pour toujours, même modifié/fork/renommé |
| 3. Moteurs séparés | Blender, Natron, Ardour, OBS, FFmpeg, MLT… appelés en processus | Leurs licences (GPL/LGPL…) | Selon leurs licences, jamais copiés dans le code YourCut |

Conséquence honnête, déjà dite à Nlox : quelqu'un peut reprendre les
parties Craft d'origine et les vendre sous Apache/MIT. La licence YourCut
protège le code et les ajouts de Nlox, et interdit de vendre **YourCut**
(le produit assemblé contenant le code YourCut). Elle ne peut pas
relicencier le code Craft.

## Point de conflit à corriger dans LICENSE (proposition)

La clause 3 actuelle interdit de vendre « any product or service that uses
or contains the code of YourCut AI by Quantum, in whole or in part ».
Appliquée telle quelle à un fork contenant du code Craft, elle serait
inopposable aux parties Apache/MIT et créerait une contradiction interne.
Proposition d'ajout (à valider par Nlox puis juriste), en tête de LICENSE :

> This license covers only the code written for YourCut AI by Quantum
> (the "YourCut Code"). Portions derived from the Crafting Apps
> (FilmCraft, EffectCraft, SoundCraft, craft-libs) by the ArtCraft Team
> remain under the MIT License or the Apache License 2.0, at your option,
> as stated in their NOTICE files, reproduced in `LICENSES/` and
> `NOTICE`. Nothing in this license restricts rights granted by those
> licenses over those portions. The prohibition of sale in section 3
> applies to the YourCut Code and to any product or service that
> contains it, in whole or in part.

Et mettre à jour la liste des tiers de l'en-tête LICENSE (ajouter
FilmCraft/EffectCraft/SoundCraft/craft-libs, retirer l'idée qu'ils sont
de simples « moteurs » : ce sont des bases de code intégrées).

## Arborescence de licences proposée dans le dépôt

```text
LICENSE                  <- licence YourCut (code Nlox/Quantum)
NOTICE                   <- notice composite (modèle ci-dessous)
LICENSES/
  Apache-2.0.txt         <- texte intégral
  MIT.txt                <- texte intégral
  OFL-1.1.txt            <- polices
  craft/
    filmcraft-NOTICE.txt     (copie conforme de l'amont)
    effectcraft-NOTICE.txt
    soundcraft-NOTICE.txt
    craft-libs-NOTICE.txt
    ATTRIBUTION-*.md         (copies des ATTRIBUTION.md amont)
THIRD-PARTY.md           <- tableau humain : composant, licence, origine, rôle
```

Règles de fork :
1. Ne jamais supprimer un en-tête de copyright/licence amont dans un
   fichier repris ; ajouter l'en-tête YourCut seulement sur les fichiers
   nouveaux ou substantiellement réécrits, en gardant l'attribution Craft.
2. Marquer les modifications (exigence Apache-2.0 §4b) : journal
   `docs/MODIFICATIONS-CRAFT.md` + mentions dans les fichiers touchés.
3. Retirer toute marque ArtCraft/FilmCraft/EffectCraft/SoundCraft de
   l'interface, des icônes et du nom du produit ; garder les noms
   uniquement dans les notices d'attribution (usage nominatif).
4. Polices OFL : conserver les textes OFL, ne pas vendre les polices
   seules, ne pas utiliser les noms réservés pour des versions modifiées.
5. Chaque dépendance Rust ajoutée : licence vérifiée (cargo-deny ou
   équivalent), liste régénérée dans THIRD-PARTY.md avant chaque release.
6. Moteurs GPL/AGPL : processus séparés uniquement, aucun copier-coller,
   aucune liaison statique/dynamique dans le binaire YourCut.

## Modèle de NOTICE composite (proposition)

```text
YourCut AI by Quantum
Created by Nlox.
Original project: https://github.com/deathminecraftyt-a11y/YourCut-ai

Based on YourCut AI by Quantum, created by Nlox.

The YourCut Code is licensed under the YourCut AI by Quantum License
(see LICENSE): free use and video monetization, mandatory credit inside
the software, sale permanently forbidden even after modification.

This product includes software developed by the ArtCraft Team and the
FilmCraft / EffectCraft / SoundCraft contributors, licensed under the
MIT License or the Apache License, Version 2.0, at your option
(see LICENSES/ and LICENSES/craft/). Modifications by the YourCut
project are listed in docs/MODIFICATIONS-CRAFT.md.
ArtCraft, FilmCraft, EffectCraft and SoundCraft are trademarks of their
respective owners; no endorsement is implied.

Third-party engines keep their own licenses (see THIRD-PARTY.md).
```

## Écran « À propos » (contenu proposé)

- Logo Y Nova Cut, « YourCut AI by Quantum », version, créé par Nlox.
- Mention obligatoire : « Based on YourCut AI by Quantum, created by Nlox »
  + lien du dépôt.
- « Base de montage : FilmCraft, EffectCraft et SoundCraft par l'équipe
  ArtCraft (MIT/Apache-2.0), modifiés pour YourCut » + bouton
  « Licences tierces » ouvrant THIRD-PARTY.md intégré.
- Résumé licence en langage simple : gratuit, vidéos monétisables sans
  filigrane, vente du logiciel interdite pour toujours.
- Aucune mention imposée dans les vidéos exportées (décision Nlox).

## Points sécurité liés au fork (skill vibe-coding-security-audit)

- ✅ Prouvé : licences amont permissives et notices présentes (GitHub,
  2026-12-21) ; LICENSE/NOTICE YourCut présents dans le dépôt.
- ⚠️ À vérifier au moment du fork : scan de secrets dans l'historique
  Craft repris (gitleaks), `cargo audit`/cargo-deny sur les dépendances,
  aucun token du protocole de contrôle FilmCraft codé en dur (token par
  session, boucle locale uniquement), `.gitignore` couvrant `.env*`,
  clés et `.cache/`.
- ⚠️ Risques non juridiques à suivre : alpha Craft (parité ~50-60 %),
  copie d'interface Adobe (aucune action publique connue au 2026-12-21),
  nom YourCut vs YourCut/YouCut existants (risque accepté, à réévaluer
  avant store).
- ❌ Rien de bloquant trouvé dans les fichiers de licence actuels, hors le
  point de conflit de la clause 3 ci-dessus, à corriger avant d'importer
  le code Craft.

## Non-vérifié

- Contenu complet des NOTICE EffectCraft/SoundCraft/craft-libs et des
  ATTRIBUTION.md (seul FilmCraft lu en détail) ; licences de chaque
  dépendance Rust transitive ; `docs/brand/LICENSE-brand.txt` non lu.
- Validité juridique de la licence YourCut personnalisée (brouillon à
  faire relire avant publication).

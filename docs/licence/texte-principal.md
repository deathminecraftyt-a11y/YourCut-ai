# Licence YourCut — agent 1/5 : texte principal

> **Rapport de relecture critique, pas un avis juridique définitif.**
> Aucune correction n'est appliquée par ce rapport : les diffs ci-dessous
> sont des propositions prêtes à relire, à valider par Nlox puis par un
> juriste avant adoption. Aucun commit, aucune modification de CI ou de
> release. Zone de cet agent : `LICENSE` (texte principal), avec les
> incohérences visibles dans `NOTICE`, `LICENSES/`, `README.md`,
> `docs/BILAN-RESTE-A-FAIRE.md` et `docs/licence-relecture.md`.

Date : 2026-12-21. Méthode : skill `critic-loop` (passe adversariale :
exactitude, cas limites, contournements, cohérence avec l'intention).

## Intention à préserver (critère de toutes les corrections)

1. Licence **permanente**, **vente interdite définitivement**, même après
   modification, fork ou renommage.
2. Mention obligatoire **dans le logiciel seulement** :
   « Based on YourCut AI by Quantum, created by Nlox ».
3. **Monétisation des vidéos libre**, sans mention ni filigrane imposés
   dans les vidéos exportées.
4. La base Craft (MIT ou Apache-2.0) reste réutilisable par d'autres :
   la licence YourCut ne peut pas retirer ces droits (déjà dit
   honnêtement dans `LICENSES/README.md`).

## Pièces lues

- `LICENSE` (69 lignes, v1.0, 2026-12-20), `NOTICE` (26 lignes),
  `LICENSES/README.md` + inventaire `LICENSES/` (Apache-2.0, 3× MIT,
  5× OFL, `LICENSES/craft/*-NOTICE.txt` et `*-ATTRIBUTION.md`).
- `README.md` § Licence, `docs/OBJECTIFS.md` § Licence et risques,
  `docs/MODIFICATIONS-CRAFT.md`, `docs/BILAN-RESTE-A-FAIRE.md`
  (tâche 50 = relecture licence, tâche 44 = licences transitives),
  `docs/licence-relecture.md` (478 lignes, déjà très complète sur
  marque/stores/juriste — ce rapport ne la répète pas, il attaque le
  **texte** de `LICENSE` ligne par ligne).
- Brouillon français d'origine :
  `~/workspace/goals/montage-vid-o-open-source/files/yourcut-licence-brouillon.md`
  (hors dépôt) — utile car il diffère du texte publié, voir §2.1.
- En-tête de `THIRD-PARTY.md` (inventaire `--inventory-only`, licences
  transitives explicitement **non vérifiées**) et
  `packaging/identity.json` (champ `license` SPDX).

## Verdict court

Le texte v1.0 dit l'essentiel et le carve-out Craft en tête est la bonne
idée. Mais en passe hostile, quatre faiblesses ressortent :

1. **Le périmètre bouge selon la phrase** : « code written for YourCut »
   (préambule), puis « any product or service that **uses or contains**
   the code » (§3), puis NOTICE qui interdit la vente sans rappeler le
   carve-out. Un lecteur hostile choisira la phrase qui l'arrange.
2. **Le crédit obligatoire a un trou** : §2 ne vise que les versions
   « modified **and** redistributed ». Une redistribution à l'identique
   ou un hébergement sans redistribution échappent à la lettre du texte.
3. **« Vendre » n'est pas défini** : dons, publicité dans l'app, bundle,
   plugins payants, « service de montage » qui est en réalité un SaaS
   en libre-service — ni interdits ni autorisés explicitement.
4. **La permanence est affirmée mais pas verrouillée** : rien sur les
   versions futures, les copies déjà distribuées, les destinataires de
   bonne foi, la survie des droits sur les vidéos déjà produites, ni sur
   le titulaire lui-même et ses successeurs.

Aucune de ces faiblesses n'exige de changer l'intention ; toutes se
corrigent par des définitions et des phrases de sauvegarde. Diffs prêts
au §4 (lot A = éditorial sûr, lot B = clauses à décider).

---

## 1. Risques dans le texte principal, par gravité

### R1 — Périmètre instable : « uses or contains » contre le carve-out

- Préambule : la licence « covers only the code written for YourCut »
  et §3 « applies to the YourCut Code and to any product or service
  that **contains** it ».
- §3 : interdit de vendre « any product or service that **uses or
  contains** the code … in whole or in part ».
- `README.md` reprend la version large : « tout produit/service payant
  qui **utilise** ce code ».
- `NOTICE` : « must never be sold, even after modification or reuse of
  the code in whole or in part » — **sans** rappeler que les portions
  Craft d'origine restent vendables sous MIT/Apache.

Risque : « uses » peut couvrir un produit qui ne contient aucun code
YourCut (plugin, template, formation, hébergement d'un fork Craft pur)
et contredit le carve-out ; à l'inverse, un tiers peut soutenir que
NOTICE promet plus que LICENSE et que le texte le plus favorable
s'applique. Correction : un seul verbe, « contains / incorporates », et
la phrase de sauvegarde Craft répétée dans NOTICE (diff A2, A5).

### R2 — Fichiers mixtes Craft/YourCut : la frontière n'est pas traçable

Les modifications YourCut vivent **dans** des fichiers Craft (identité,
thème, ducking, loudness — `docs/MODIFICATIONS-CRAFT.md` par lot).
Le texte ne dit pas :

- sous quelle licence sont les **modifications** apportées à un fichier
  Craft (YourCut ? Apache-2.0 comme œuvre dérivée ?) ;
- si un tiers peut extraire les parties Craft d'un fichier mixte et les
  vendre sous Apache-2.0 (le carve-out le laisse entendre, sans le dire) ;
- comment identifier, fichier par fichier, ce qui est YourCut
  (en-têtes ? liste par lot suffisante au regard d'Apache-2.0 §4b ?).

C'est déjà la question 1 de `docs/licence-relecture.md` §1.3 ; le diff
A1 ajoute la phrase d'extraction explicite, mais le marquage concret
reste une décision de processus (en-têtes sur fichiers nouveaux ou
substantiellement réécrits, déjà prévu dans `LICENSES/README.md`
« Règles de fork » n°1 — à prouver dans le code, non vérifié ici).

### R3 — Crédit §2 : trou « modified and redistributed », lieux ambigus

- Une copie **non modifiée** redistribuée, un binaire seul sans README,
  un serveur MCP hébergé sans écran « À propos », une bibliothèque
  réutilisée : la lettre de §2 ne les couvre pas clairement.
- La parenthèse « (README, NOTICE file, license notices and About
  screen) » ne dit pas si les quatre lieux sont cumulatifs ou des
  exemples. En cumulatif, presque tout le monde est en violation ;
  en exemples, presque personne ne l'est.
- Le crédit exact est en anglais dans `LICENSE`, en français dans le
  brouillon d'origine (« Basé sur YourCut AI by Quantum, créé par
  Nlox »), et en gras partiel dans `README.md`
  (« Based on **YourCut AI by Quantum, created by Nlox** ») — donc pas
  cherchable tel quel par un contrôle automatique.
- Le produit d'origine lui-même affiche « Based on YourCut AI by
  Quantum » dans NOTICE/README : formulation étrange pour l'original,
  à réserver aux versions dérivées ou à assumer comme signature.

Correction : crédit pour **toute** redistribution ou mise à disposition
(modifiée ou non), au moins un lieu raisonnablement visible parmi une
liste, texte exact + lien, traduction en plus mais jamais à la place,
et phrase explicite « rien n'est exigé dans les vidéos exportées »
(diff A3). Cela renforce l'intention « mention dans le logiciel
seulement » au lieu de l'affaiblir.

### R4 — « Vendre » non défini : contournements et sur-largeur

Interdits nommés : copies, installeurs, location, abonnement, accès
payant, hébergement/support « whose value comes from the software ».
Non traités, dans un sens ou dans l'autre :

| Cas | Lecture hostile possible |
|---|---|
| Dons / « pay what you want » / crowdfunding avec récompense | « Ce n'est pas une vente » → contournement ; ou don sincère bloqué par excès |
| Publicité ou achats intégrés dans un fork gratuit | Revenu tiré du logiciel sans « vente » |
| Bundle payant (matériel, cours, pack de templates) avec YourCut « gratuit » dedans | Prix déplacé sur l'à-côté |
| Plugin/template/preset payant qui ne contient aucun code YourCut | Hors §3 si « contains », dedans si « uses » (voir R1) |
| « Service de montage » = site où le client dépose sa vidéo et YourCut rend tout seul | Exception §3 utilisée comme SaaS déguisé |
| Frais réels de distribution (média, bande passante, compte store) | « Free of charge » lu strictement = redistribution impossible sur certains canaux |
| Vente de l'entreprise / cession des droits d'auteur | Le repreneur n'est pas « you » ; voir R6 |

Correction : définir la contrepartie directe ou indirecte **pour le
logiciel, son accès, son hébergement ou son support**, borner
l'exception « prestations de montage » au client qui reçoit un contenu
fini sans accès ni contrôle du logiciel, et trancher dons/publicité
par une option explicite (diff B1, décision Nlox — deux variantes
fournies, aucune choisie ici).

### R5 — Droits accordés §1 : incomplets et trop prometteurs à la fois

- Manquent : distribution en binaire/objet (seul « redistribute the
  software »), hébergement gratuit pour autrui, sous-licence,
  transfert, usage privé de modifications sans redistribution
  (implicite mais non dit), droits sur la documentation, les assets,
  les templates, les prompts et schémas MCP (le texte ne parle que de
  « code » — un fork pourrait vendre les templates YourCut en
  soutenant qu'ils ne sont pas du code).
- « That content belongs to you » surpromet : les droits sur les
  médias d'entrée, musiques, polices embarquées dans la vidéo, modèles
  IA et marques de tiers ne sont pas accordés par cette licence.
  Correction : « as between you and the licensor » + sauvegarde tiers
  (diff A4).
- « Use … including for commercial purposes » + interdiction de vendre
  le support : une entreprise peut utiliser YourCut en interne et
  facturer ses clients pour les vidéos (voulu), mais la frontière avec
  « support dont la valeur vient du logiciel » reste floue (voir R4).

### R6 — Permanence, terminaison, titulaire : les angles morts

- **Versions futures** : rien n'empêche une v2 différente ; rien ne dit
  que les droits d'une version publiée sous v1.0 sont irrévocables
  (seulement « remain yours as long as its conditions are respected »).
  À écrire noir sur blanc, sinon « permanent » est un slogan.
- **Terminaison immédiate sans régularisation** : un crédit oublié =
  perte totale des droits, y compris pour les destinataires de bonne
  foi en aval et les vidéos déjà produites. Pas de clause de survie.
  Un délai de cure pour le crédit (pas pour la vente) est l'option
  classique — décision, diff B2.
- **Le titulaire n'est pas lié** : « Copyright (c) 2026 Nlox / Quantum »
  ne désigne pas une personne juridique claire, et une licence ne lie
  en principe pas son auteur ni un cessionnaire futur. Si l'intention
  est « jamais vendu, même par Quantum ou un repreneur », il faut le
  dire autrement (engagement du titulaire, clause de cession) — c'est
  une question juriste, pas une phrase à improviser. Au minimum,
  identifier le titulaire et un contact pour les permissions écrites
  de §2 (aujourd'hui : écrire à qui ?).
- **Contributions externes** : rien sur le régime des contributions
  (CLA/DCO/rien). Sans clause, un contributeur garde ses droits et
  pourrait vendre sa propre contribution séparément, et Nlox ne peut
  pas relicencier l'ensemble proprement. Déjà signalé dans
  `docs/licence-relecture.md` §1.2 ; diff B3 propose une clause
  « inbound = outbound » à valider.
- **Brevets** : ni concession ni représailles (contrairement à
  Apache-2.0 §3 pour la couche Craft). Choix à confirmer en
  connaissance de cause, pas à ajouter en silence.
- **Garantie §5** : « authors » au pluriel alors que le titulaire est
  « Nlox / Quantum » ; pas de « to the extent permitted by applicable
  law », pas de sauvegarde des droits impératifs des consommateurs
  (UE/Belgique), pas de limitation chiffrée ou par type de dommage.
- **Absents classiques** : droit applicable, langue faisant foi,
  divisibilité (si §3 tombe, le reste tient-il ?), renonciation,
  cession, interprétation des titres. Diff A6 ajoute les clauses
  neutres ; droit applicable/langue = décision (diff B4).

### R7 — Moteurs et tiers : affirmations factuelles fragiles

- La liste « called as separate processes (including Kdenlive, MLT,
  FFmpeg, Natron, Blender, Ardour, OBS and Whisper) » est une
  affirmation de fait dans un texte de licence : si un installeur
  embarque un moteur, le lie, ou le télécharge au premier lancement,
  la phrase devient fausse et peut être retournée contre le projet.
  « Whisper » ne dit pas quelle implémentation (OpenAI Whisper,
  faster-whisper…) ni quelle licence.
- Le brouillon français citait aussi Remotion et OpenChatCut ; le texte
  publié les a retirés sans le signaler. Remotion (propriétaire) et
  les modèles IA (poids SAM 2, voix) restent hors texte.
- Polices OFL, crates MPL-2.0/CDLA tolérées nommément
  (`THIRD-PARTY.md`), dépendances Python du noyau `yourcut/` : aucun
  renvoi dans `LICENSE`. `THIRD-PARTY.md` dit lui-même que les licences
  transitives sont **non vérifiées paquet par paquet** (BILAN tâche 44
  non prouvée) : le texte principal ne doit pas laisser croire le
  contraire.
- Correction : formule conditionnelle (« when called as separate
  processes »), renvoi à `THIRD-PARTY.md` et `LICENSES/`, et phrase
  « cette licence n'accorde aucun droit sur les composants tiers »
  (diff A2).

### R8 — Marque §2 : portée floue

- « May not be used as the brand of a modified version » : quid d'une
  redistribution **non modifiée** sous le nom YourCut (souhaitable ?),
  d'un usage descriptif (« compatible avec YourCut », « pour
  YourCut »), d'un nom de paquet/domaine, du logo Y Nova Cut (jamais
  mentionné dans LICENSE) ?
- Aucune licence de marque n'est accordée ni refusée explicitement
  pour « Quantum » au-delà de ce cas. Le risque YouCut/YourCut/CapCut
  est traité dans `docs/licence-relecture.md` §2 ; ici, seul le texte
  est en cause : ajouter usage nominatif raisonnable + logo (diff A3).


---

## 2. Incohérences entre pièces

### 2.1 Brouillon français ≠ texte publié

Le brouillon d'origine (hors dépôt) est en français, crédit en
français, moteurs incluant Remotion/OpenChatCut, **sans carve-out
Craft**. Le texte publié est en anglais, avec carve-out, sans ces deux
moteurs. Aucune pièce ne dit quelle langue fait foi. Si une traduction
française est un jour publiée, elle doit être marquée « traduction de
courtoisie, seul le texte anglais fait foi » (ou l'inverse — décision
B4), sinon deux textes officiels divergents coexisteront.

### 2.2 Choix Apache-2.0 : trois formulations différentes

- `LICENSE` : portions Craft « remain under the MIT License **or** the
  Apache License 2.0, **at your option** ».
- `NOTICE` : « Apache License 2.0, **chosen** from MIT OR Apache-2.0 ».
- `packaging/identity.json` : `LicenseRef-YourCut-Permanent-No-Sale
  AND Apache-2.0` — l'option MIT a disparu, et OFL/MPL/CDLA aussi.

Le choix Apache par le projet ne retire pas l'option MIT des portions
d'origine pour qui les reçoit de l'amont ; l'expression SPDX actuelle
est donc à la fois incomplète et potentiellement trompeuse pour les
stores. Proposition (à valider, hors zone CI) :
`LicenseRef-YourCut-Permanent-No-Sale AND (MIT OR Apache-2.0)` pour la
base, les licences des dépendances restant dans `THIRD-PARTY.md`.
Ne pas appliquer sans l'agent packaging/stores.

### 2.3 `LICENSES/README.md` en retard sur l'état réel

- « Reste à ajouter : `../THIRD-PARTY.md` généré par `cargo about`
  avant la première release » — le fichier existe, mais généré par
  `scripts/licences.sh --inventory-only` depuis les `Cargo.lock`,
  **pas** par `cargo about`, et il ne prouve pas les licences.
- « `craft/craft-libs-NOTICE.txt` quand craft-libs sera importé
  (aujourd'hui seulement en dépendance épinglée) » — `THIRD-PARTY.md`
  compte 110/82/55 crates `craft-libs` en dépendances git épinglées
  selon l'app : du code craft-libs est donc déjà distribué dans les
  binaires, sans sa NOTICE dans `LICENSES/`. C'est le trou le plus
  concret de la couche 1.
- La règle de fork n°5 exige l'audit `cargo-deny` avant chaque
  release ; BILAN tâche 44 reste 🟠/non prouvée. Le texte principal
  ne doit pas être lu comme si c'était fait.

### 2.4 NOTICE composite vs Apache-2.0 §4d

Apache-2.0 §4d demande, si l'œuvre dérivée inclut un fichier NOTICE,
d'y inclure une copie lisible des notices d'attribution amont. Le
`NOTICE` racine **résume** et renvoie à `LICENSES/craft/*-NOTICE.txt`
et `craft/*/NOTICE`. Est-ce suffisant, et ces fichiers sont-ils
réellement embarqués dans chaque installeur et accessibles dans
l'app ? Non vérifié ici (zone packaging/release, autres agents) ;
question à poser au juriste avec une capture de l'écran licences réel.

### 2.5 BILAN et relecture : état daté

`docs/BILAN-RESTE-A-FAIRE.md` est arrêté au HEAD `8bf59ae`
(2026-12-21 01:52 CET) et classe la tâche 50 en 🟠 « non commité »
alors que `docs/licence-relecture.md` existe dans l'arbre lu ici.
Ne pas citer le BILAN comme état courant de la licence sans le
rafraîchir. La relecture, elle, reste la référence marque/stores ;
ce rapport la complète sur le texte, sans la contredire.

### 2.6 Ce qui est déjà cohérent (à ne pas casser)

- « Source-available », jamais « open source » seul pour YourCut
  (README, OBJECTIFS, relecture) : correct et honnête.
- Carve-out Craft en tête de LICENSE + conséquence honnête dans
  `LICENSES/README.md` (« même vendables par d'autres sous
  MIT/Apache ») : c'est la formulation juste, à étendre à NOTICE.
- Aucune mention/filigrane dans les vidéos, monétisation libre :
  dit partout de la même façon (LICENSE §1, README, OBJECTIFS).
- Marques ArtCraft retirées du produit, attribution factuelle
  seulement : ligne constante et défendable.

---

## 3. Passe critic-loop — « qu'est-ce qui ferait échouer ceci ? »

1. **Un fork payant « service de montage »** : site gratuit à
   l'inscription, rendu facturé « à la vidéo », client sans accès au
   logiciel mais 100 % automatisé. §3 actuel : zone grise. → B1.
2. **Un fork gratuit avec publicité et dons** qui capte l'audience :
   aucun texte ne l'interdit. → décision B1 (variante stricte ou
   permissive, mais écrite).
3. **Extraction Craft** : un tiers prend les fichiers Craft d'origine,
   les vend sous Apache-2.0 avec le crédit ArtCraft, sans code
   YourCut. Le texte actuel le permet en creux ; NOTICE semble
   l'interdire. → A1/A5 rendent la permission explicite et bornée.
4. **Crédit retiré d'un binaire redistribué sans modification** :
   §2 actuel inapplicable à la lettre. → A3.
5. **Store qui impose son EULA ou un prix** : compatibilité non
   traitée dans le texte (relecture §1.3 point 3). → question juriste,
   pas de diff improvisé.
6. **Contributeur qui vend sa contribution** ou bloque une
   relicence : aucun régime d'entrée. → B3.
7. **Cession de Quantum** : le repreneur vend YourCut ; « permanent »
   ne lie pas le titulaire. → R6, question juriste prioritaire si
   l'intention est absolue.
8. **Installeur qui embarque FFmpeg/MLT** : la phrase « separate
   processes » devient fausse. → A2 (formule conditionnelle).
9. **Traduction française publiée sans clause de langue** : deux
   crédits « exacts » différents. → B4.
10. **Utilisateur qui monétise une vidéo avec musique tierce** en
    citant « that content belongs to you » : surpromesse. → A4.

---

## 4. Corrections proposées en diff texte (non appliquées)

Convention : lot **A** = corrections éditoriales qui ne changent pas
l'intention, applicables après relecture Nlox ; lot **B** = clauses
qui exigent une décision de Nlox et/ou du juriste (options marquées
`[DÉCISION]`). Toute adoption = nouvelle version du texte (par ex.
v1.1, date à fixer au jour de l'adoption), applicable aux versions
publiées avec elle ; ne pas réécrire rétroactivement les droits déjà
accordés sous v1.0 sans avis juridique.

### A1 — Préambule : périmètre unique, extraction Craft explicite

```diff
--- a/LICENSE
+++ b/LICENSE
@@
-This license covers only the code written for YourCut AI by Quantum
-(the "YourCut Code"). Portions derived from the Crafting Apps
-(FilmCraft, EffectCraft, SoundCraft, craft-libs) by the ArtCraft Team
-remain under the MIT License or the Apache License 2.0, at your option,
-as stated in their NOTICE files, reproduced in `LICENSES/` and
-`NOTICE`. Nothing in this license restricts rights granted by those
-licenses over those portions. The prohibition of sale in section 3
-applies to the YourCut Code and to any product or service that
-contains it, in whole or in part.
+This license covers only the material created for YourCut AI by Quantum:
+its code, documentation, templates and original assets (the "YourCut
+Material"). Portions derived from the Crafting Apps (FilmCraft,
+EffectCraft, SoundCraft, craft-libs) by the ArtCraft Team remain under
+the MIT License or the Apache License 2.0, at your option, as stated in
+their NOTICE files, reproduced in `LICENSES/` and `NOTICE`. Nothing in
+this license restricts the rights granted by those licenses over those
+portions: they may be extracted, reused and sold under the MIT License
+or the Apache License 2.0, provided no YourCut Material is included.
+The prohibition of sale in section 3 applies to the YourCut Material
+and to any product or service that contains or incorporates it, in
+whole or in part.
```

Note : élargir « code » à documentation/templates/assets ne vaut que
pour les versions publiées sous le nouveau texte (voir R5).

### A2 — Moteurs tiers : formule conditionnelle, aucun droit accordé

```diff
--- a/LICENSE
+++ b/LICENSE
@@
-Other third-party engines and components called as separate processes
-(including Kdenlive, MLT, FFmpeg, Natron, Blender, Ardour, OBS and
-Whisper) remain under their own licenses and are not covered by this
-license.
+Third-party engines and components (including Kdenlive, MLT, FFmpeg,
+Natron, Blender, Ardour, OBS and speech-recognition models) are not
+covered by this license and no rights over them are granted here. When
+they are called as separate processes, distributed alongside, or
+downloaded at first run, they remain under their own licenses, listed
+in `THIRD-PARTY.md` and `LICENSES/`. The same applies to fonts, model
+weights and other third-party assets.
```

### A3 — §2 : crédit pour toute redistribution, lieux, marque, vidéos

```diff
--- a/LICENSE
+++ b/LICENSE
@@
 2. Required credit inside the software
 
-Every modified and redistributed version must keep, inside the software
-(README, NOTICE file, license notices and About screen), the following
-credit: "Based on YourCut AI by Quantum, created by Nlox", with a link to
-the original project: https://github.com/deathminecraftyt-a11y/YourCut-ai
-
-Modifications must be indicated. Removing this credit is forbidden, as is
-implying that Quantum endorses a modified version. The names "YourCut AI"
-and "Quantum" may not be used as the brand of a modified version without
-written permission.
+Every copy that is redistributed or made available to others, modified
+or not, in source or binary form, or as a hosted service, must keep the
+following credit inside the software, in at least one reasonably
+prominent place (About screen, license notices, NOTICE file or README):
+"Based on YourCut AI by Quantum, created by Nlox", with a link to the
+original project: https://github.com/deathminecraftyt-a11y/YourCut-ai
+A translation of the credit may be added, but may not replace it.
+Existing LICENSE and NOTICE files must be preserved. This credit is
+required inside the software only: no credit, watermark or notice is
+required in videos or other content exported with the software.
+
+Modifications must be indicated. Removing this credit is forbidden, as is
+implying that Quantum endorses a modified version. The names "YourCut AI"
+and "Quantum" and the YourCut logo may not be used as the brand of a
+modified version without written permission from the licensor.
+Reasonable descriptive use (for example "compatible with YourCut AI")
+is allowed, provided it does not imply endorsement.
```

### A4 — §1 : binaire, hébergement gratuit, sauvegarde tiers

```diff
--- a/LICENSE
+++ b/LICENSE
@@
 You may, free of charge and for an unlimited duration:
 - use the software, including for commercial purposes;
 - earn money from the videos and content produced with the software
-  (monetization, clients, advertising): that content belongs to you, and
-  no credit or watermark is required in exported videos;
-- copy, study and modify the source code;
-- redistribute the software, modified or not, free of charge.
+  (monetization, clients, advertising): as between you and the licensor,
+  that content is yours, and no credit or watermark is required in
+  exported videos. This license grants no rights over third-party
+  material included in your content (music, footage, fonts, models);
+- copy, study and modify the source code, privately or publicly;
+- redistribute the software, modified or not, in source or binary form,
+  free of charge, and host it for others free of charge, under the
+  conditions of sections 2 and 3.
```

### A5 — NOTICE : rappeler le carve-out, aligner le verbe

```diff
--- a/NOTICE
+++ b/NOTICE
@@
-Modified and redistributed versions must keep this notice and the credit
-above inside the software (README, NOTICE, license notices and About
-screen), indicate their modifications, and must never be sold, even after
-modification or reuse of the code in whole or in part. See LICENSE.
+Redistributed or hosted copies, modified or not, must keep this notice
+and the credit above inside the software, indicate their modifications,
+and must never be sold when they contain YourCut material, in whole or
+in part, even after modification, forking or renaming. The original
+Craft portions below remain under MIT OR Apache-2.0 and are not
+restricted by this prohibition. No credit is required in exported
+videos. See LICENSE.
```

### A6 — §4/§5 et clauses neutres de fin

```diff
--- a/LICENSE
+++ b/LICENSE
@@
 4. Duration
 
 This license is permanent. It does not convert into a free or open-source
-license after any delay. The rights granted for a published version remain
-yours as long as its conditions are respected. If you violate these
-conditions, in particular by selling the software or removing the required
-credit, your rights under this license end immediately.
+license after any delay. The rights granted for a version published
+under this license are irrevocable for that version as long as its
+conditions are respected, even if a later version is published under
+different terms. If you violate these conditions, in particular by
+selling the software or removing the required credit, your rights under
+this license end immediately. Termination does not affect rights in
+videos and content already produced, nor the rights of recipients who
+received the software in good faith and respect this license.
 
 5. No warranty
 
 The software is provided "as is", without warranty of any kind, express or
-implied. The authors are not liable for any claim or damages arising from
-the use of the software.
+implied, to the extent permitted by applicable law. The licensor is not
+liable for any claim or damages arising from the use of the software,
+except where such liability cannot be excluded by law. Mandatory
+consumer rights are unaffected.
+
+6. General
+
+If any provision of this license is held unenforceable, the remaining
+provisions continue to apply. No failure to enforce a provision waives
+it. Headings are for readability only.
```

### B1 — [DÉCISION] Définir la vente et borner l'exception montage

À insérer dans §3, après le premier paragraphe. La première partie
verrouille les contournements sans changer l'intention ; les deux
variantes dons/publicité sont exclusives, Nlox choisit.

```diff
--- a/LICENSE
+++ b/LICENSE
@@
 3. Sale permanently forbidden, even after modification
+
+"Selling" means obtaining money or any other consideration, directly or
+indirectly, specifically for the software, a copy or installer, access
+to it, its hosting, or support for it — including through bundles,
+subscriptions, credits or tokens, or by making payment a condition of
+obtaining or using it. Charging the documented, actual cost of
+distribution media is not selling. [DÉCISION variante stricte :
+Donations, advertising and in-app purchases in a version containing
+YourCut Material are also forbidden.] [DÉCISION variante permissive :
+Voluntary donations that are not a condition of access, and that do not
+buy features or support, are allowed.]
 
 It is forbidden, with no time limit, to sell the software, a modified
 version, a fork, a renamed version, or any product or service that uses
-or contains the code of YourCut AI by Quantum, in whole or in part.
+or contains YourCut Material, in whole or in part.
@@
-This prohibition does not apply to videos produced with the software, nor
-to video editing services performed using the software.
+This prohibition does not apply to videos and content produced with the
+software, nor to bona fide video editing services in which the customer
+receives finished content and is given no access to, or control over,
+the software itself. Offering the software's functions to customers as
+a self-service or hosted tool is not an editing service under this
+exception, whether or not a human supervises it.
```

### B2 — [DÉCISION] Régularisation du crédit avant terminaison

Option classique : vente = terminaison immédiate ; crédit oublié =
délai de cure. À ne pas adopter sans avis, car cela adoucit §4.

```diff
--- a/LICENSE
+++ b/LICENSE
@@
-credit, your rights under this license end immediately.
+credit, your rights under this license end immediately. [DÉCISION : If
+the only violation is a missing or incorrect credit and you restore it
+within 30 days of becoming aware of it, your rights are reinstated.
+Selling the software can never be cured this way.]
```

### B3 — [DÉCISION] Contributions entrantes

```diff
--- a/LICENSE
+++ b/LICENSE
@@
+7. Contributions [DÉCISION : à valider avec le juriste, CLA/DCO ou rien]
+
+Unless stated otherwise in writing, a contribution intentionally
+submitted to the project is provided under this same license. The
+contributor keeps their copyright and confirms they have the right to
+submit the contribution under these terms, including the permanent
+prohibition of sale in section 3.
```

### B4 — [DÉCISION] Titulaire, contact, langue, droit applicable

Aucun diff prêt ici : ces mentions exigent des faits que ce rapport ne
peut pas inventer (identité juridique du titulaire, adresse de contact
pour les permissions §2, juridiction). À compléter par Nlox + juriste,
puis ajouter en tête et en fin de LICENSE :

```text
Copyright (c) 2026 [titulaire exact]. Permissions under section 2:
[contact]. This license is governed by [droit applicable]. The
[anglaise/française] text prevails; any translation is a courtesy only.
```

Question liée, prioritaire si l'intention est absolue : le titulaire
et ses successeurs/cessionnaires sont-ils eux-mêmes liés par
l'interdiction de vente, et par quel mécanisme ? Le texte actuel ne
lie que les licenciés.

### Hors diff — corrections de cohérence à coordonner

- `packaging/identity.json` : expression SPDX à revoir (§2.2) —
  agent packaging/stores, pas appliqué ici.
- `LICENSES/README.md` : `THIRD-PARTY.md` existe mais en inventaire
  seul ; ajouter `craft/craft-libs-NOTICE.txt` ou documenter pourquoi
  les dépendances craft-libs épinglées n'en ont pas (§2.3).
- `README.md` : crédit en texte exact cherchable (retirer le gras au
  milieu de la phrase) et « utilise ce code » → « contient du code
  YourCut » pour aligner R1.
- Écran À propos / licences dans l'app : prouver par capture réelle
  que crédit §2 et notices Craft/OFL y sont visibles (BILAN tâche 50,
  relecture §7.3) — non vérifié par cet agent.

---

## 5. Non vérifié et limites

- Aucun avis juridique, aucune recherche de marque, aucun contact
  store : voir `docs/licence-relecture.md` pour ces volets.
- En-têtes de licence fichier par fichier, notices embarquées dans
  les installeurs, écran À propos réel, exécution complète de
  `scripts/licences.sh` : non vérifiés ici (autres agents / tâche 44).
- Les diffs sont rédigés en anglais comme le texte principal ; leur
  validité juridique, notamment §3 (vente) et la terminaison, reste à
  confirmer par un juriste en droit belge/UE.
- État du dépôt lu le 2026-12-21 ; le BILAN cité est daté et
  partiellement périmé (§2.5).

## 6. Suite recommandée (ordre)

1. Nlox tranche les décisions B1 (dons/publicité), B2 (cure), B4
   (titulaire/langue/droit) et la question « titulaire lié ou non ».
2. Juriste : valider lot A + décisions B, frontière fichiers mixtes,
   NOTICE §4d, contributions B3.
3. Publier le texte adopté comme nouvelle version datée, aligner
   NOTICE/README/LICENSES/README/identity.json dans le même lot.
4. Prouver l'embarquement des notices et le crédit dans l'app réelle
   avant toute release présentée comme publique.

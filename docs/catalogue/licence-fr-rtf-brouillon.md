# Brouillon licence FR pour RTF fr-fr — YourCut AI by Quantum

> **BROUILLON — PAS UN AVIS JURIDIQUE, PAS UN TEXTE VALIDÉ.**
> Ce fichier prépare le texte français source destiné, après validation,
> à générer `packaging/windows/licence-fr.rtf` (chantier P1-B de
> `plan-corrections-packaging-windows.md`). Aucun `.rtf` n'est produit
> ici, aucun fichier de packaging n'est modifié, aucun code n'est
> modifié. La relecture juridique finale de la licence reste à faire
> (déjà listée « non vérifiée » dans `release-notes-v010-test.md`).

## Décision à prendre — quelle version fait foi, FR ou EN ?

**Non tranchée dans ce brouillon, à décider par le coordinateur /
juriste avant génération du RTF** (le plan P1-B l'exige : « décider
quelle version fait foi et le dire dans le RTF et les notes » ; la
section « Hors périmètre » du plan réserve cette décision au
coordinateur/juriste).

État actuel constaté dans les sources relues :

- `LICENSE` installé est en **anglais**, version 1.1 du 2026-12-21.
- `NOTICE` est en anglais.
- L'écran d'acceptation Windows afficherait aujourd'hui un texte par
  défaut de l'extension UI WiX, pas la licence YourCut (audit §3,
  repris par le plan P1-B) : aucun `.rtf`, aucun `WixUILicenseRtf`,
  aucun `-culture fr-fr` constatés par l'audit.
- Le texte ci-dessous est une **traduction fidèle** de `LICENSE`
  v1.1, pas une nouvelle licence.

Options à trancher (aucune n'est choisie ici) :

1. **EN fait foi** : le RTF français indique qu'il est une traduction
   de courtoisie et qu'en cas de divergence, le texte anglais de
   `LICENSE` prévaut. Phrase à insérer alors en tête du RTF (voir
   variante A ci-dessous).
2. **FR fait foi** : le texte français devient la référence ; il faut
   alors aligner `LICENSE`, `NOTICE` et les notes de release, et
   décider du sort du texte anglais. Phrase à insérer alors en tête
   du RTF (voir variante B ci-dessous).

Tant que ce choix n'est pas fait, **ne pas générer le RTF** à partir
de ce brouillon : les deux variantes de clause de prévalence sont
fournies ci-dessous, une seule doit survivre dans le texte final.

### Variante A (si EN fait foi) — à placer en tête du RTF

> Traduction française de courtoisie. En cas de divergence entre cette
> traduction et le texte anglais de la licence (`LICENSE`, version
> 1.1 du 2026-12-21), le texte anglais prévaut.

### Variante B (si FR fait foi) — à placer en tête du RTF

> Le présent texte français est la version de référence de la
> licence. En cas de divergence avec une traduction, le présent texte
> prévaut.

## Sources relues pour ce brouillon

- `LICENSE` — « YourCut AI by Quantum License », version 1.1,
  2026-12-21, Copyright (c) 2026 Nlox / Quantum. Source du texte
  traduit ci-dessous, clause par clause.
- `NOTICE` — crédit exact, base Craft MIT OR Apache-2.0, choix Apache
  2.0 du projet sans suppression de l'option MIT sur le code Craft
  d'origine, moteurs tiers sous leurs propres licences.
- `docs/catalogue/plan-corrections-packaging-windows.md` — chantier
  P1-B (RTF fr-fr, `WixUILicenseRtf`, `-culture fr-fr`, garde-fou
  `validate.py`) et décision FR vs EN réservée au coordinateur.
- `docs/catalogue/release-notes-v010-test.md` — résumé public FR
  cohérent avec `LICENSE`/`NOTICE` (source-available, crédit dans le
  logiciel seulement, vente interdite pour toujours, base Craft MIT
  ou Apache-2.0) ; relecture juridique finale non vérifiée.

---

## Texte français prêt pour le RTF (traduction fidèle de LICENSE v1.1)

Le bloc ci-dessous est le texte à convertir en RTF une fois la
décision FR vs EN prise et la variante de prévalence choisie insérée
en tête. Il ne contient volontairement aucune mise en forme RTF.

```text
Licence YourCut AI by Quantum
Version 1.1 — 2026-12-21

Copyright (c) 2026 Nlox / Quantum.

Cette licence couvre uniquement le matériel créé pour YourCut AI by
Quantum : son code, sa documentation, ses modèles (templates) et ses
ressources originales (le « Matériel YourCut »). Les parties
d'origine dérivées des applications Craft (FilmCraft, EffectCraft,
SoundCraft, craft-libs) de l'équipe ArtCraft restent sous la licence
MIT ou la licence Apache 2.0, à votre choix, comme indiqué dans leurs
fichiers NOTICE, reproduits dans LICENSES/ et NOTICE. Rien dans la
présente licence ne restreint les droits accordés par ces licences
sur ces parties d'origine : elles peuvent être extraites, réutilisées
et vendues sous la licence MIT ou la licence Apache 2.0, à condition
qu'aucun Matériel YourCut n'y soit inclus. Les modifications et
ajouts réalisés par Nlox / Quantum, y compris les modifications à
l'intérieur des fichiers Craft, sont du Matériel YourCut relevant de
la présente licence. L'interdiction de vente de la section 3
s'applique au Matériel YourCut et à tout produit ou service qui le
contient ou l'incorpore, en tout ou en partie.

Les moteurs et composants tiers (notamment Kdenlive, MLT, FFmpeg,
Natron, Blender, Ardour, OBS et les modèles de reconnaissance
vocale) ne sont pas couverts par la présente licence et aucun droit
sur eux n'est accordé ici. Lorsqu'ils sont appelés comme processus
séparés, distribués à côté du logiciel ou téléchargés au premier
lancement, ils restent sous leurs propres licences, listées dans
THIRD-PARTY.md et LICENSES/. Il en va de même pour les polices, les
poids de modèles et les autres ressources tierces.

1. Droits accordés, sans limite de durée

Vous pouvez, gratuitement et pour une durée illimitée :
- utiliser le logiciel, y compris à des fins commerciales ;
- gagner de l'argent grâce aux vidéos et contenus produits avec le
  logiciel (monétisation, clients, publicité) : entre vous et le
  concédant, ce contenu vous appartient, et aucun crédit ni filigrane
  n'est exigé dans les vidéos exportées. La présente licence
  n'accorde aucun droit sur le matériel tiers inclus dans votre
  contenu (musique, images, polices, modèles) ;
- copier, étudier et modifier le code source, en privé ou en
  public ;
- redistribuer le logiciel, modifié ou non, sous forme de code
  source ou de binaire, gratuitement, et l'héberger pour d'autres
  gratuitement, dans les conditions des sections 2 et 3.

2. Crédit obligatoire dans le logiciel

Toute copie redistribuée ou mise à disposition d'autrui, modifiée ou
non, sous forme de code source ou de binaire, ou en tant que service
hébergé, doit conserver le crédit suivant dans le logiciel, en au
moins un lieu raisonnablement visible (écran À propos, mentions de
licence, fichier NOTICE ou README) :
"Based on YourCut AI by Quantum, created by Nlox", avec un lien vers
le projet original : https://github.com/deathminecraftyt-a11y/YourCut-ai
Une traduction du crédit peut être ajoutée, mais ne peut pas le
remplacer. Les fichiers LICENSE et NOTICE existants doivent être
préservés. Ce crédit est exigé dans le logiciel seulement : aucun
crédit, filigrane ou mention n'est exigé dans les vidéos ou autres
contenus exportés avec le logiciel.

Les modifications doivent être indiquées. Retirer ce crédit est
interdit, tout comme laisser entendre que Quantum approuve une
version modifiée. Les noms « YourCut AI » et « Quantum » et le logo
YourCut ne peuvent pas être utilisés comme marque d'une version
modifiée sans l'autorisation écrite du concédant. Un usage descriptif
raisonnable (par exemple « compatible avec YourCut AI ») est autorisé,
à condition de ne pas laisser entendre une approbation.

3. Vente interdite en permanence, même après modification

Il est interdit, sans limite de durée, de vendre le logiciel, une
version modifiée, un fork, une version renommée, ou tout produit ou
service qui contient ou incorpore du Matériel YourCut, en tout ou en
partie. Les actes interdits comprennent notamment, sans s'y limiter :
la vente de copies ou d'installeurs, la location, les abonnements,
l'accès payant, et la facturation de services d'hébergement ou
d'assistance dont la valeur provient du logiciel. Modifier le
logiciel, changer son nom ou son interface, ou ajouter des
fonctionnalités ne donne jamais le droit de le vendre.

Cette interdiction ne s'applique ni aux vidéos produites avec le
logiciel, ni aux prestations de montage vidéo réalisées à l'aide du
logiciel.

4. Durée

La présente licence est permanente. Elle ne se convertit pas en
licence libre ou open source après un quelconque délai. Les droits
accordés pour une version publiée sous cette licence sont
irrévocables pour cette version tant que ses conditions sont
respectées, même si une version ultérieure est publiée sous des
conditions différentes. Si vous violez ces conditions, notamment en
vendant le logiciel ou en retirant le crédit obligatoire, vos droits
au titre de la présente licence prennent fin immédiatement. Cette fin
n'affecte ni les droits sur les vidéos et contenus déjà produits, ni
les droits des destinataires ayant reçu le logiciel de bonne foi et
respectant la présente licence.

5. Absence de garantie

Le logiciel est fourni « tel quel », sans garantie d'aucune sorte,
expresse ou implicite, dans la mesure permise par le droit
applicable. Le concédant n'est pas responsable des réclamations ou
dommages résultant de l'utilisation du logiciel, sauf lorsque cette
responsabilité ne peut pas être exclue par la loi. Les droits
impératifs des consommateurs ne sont pas affectés.

6. Dispositions générales

Si une disposition de la présente licence est jugée inapplicable,
les autres dispositions continuent de s'appliquer. Le fait de ne pas
faire appliquer une disposition ne vaut pas renonciation à celle-ci.
Les titres ne servent qu'à la lisibilité.

Based on YourCut AI by Quantum, created by Nlox.
Projet original : https://github.com/deathminecraftyt-a11y/YourCut-ai
```

## Points de fidélité vérifiés contre LICENSE / NOTICE

- **Nature** : licence source-available permanente, pas une licence
  open source OSI (cohérent avec les notes de release ; `LICENSE`
  §4 : pas de conversion en licence libre/open source).
- **Crédit exact, logiciel seulement** : la chaîne exacte
  `Based on YourCut AI by Quantum, created by Nlox` est conservée en
  anglais, non traduite en remplacement (une traduction peut
  s'ajouter, §2), avec le lien du projet original, en au moins un
  lieu raisonnablement visible dans le logiciel (À propos, mentions
  de licence, NOTICE ou README). Aucun crédit, filigrane ou mention
  exigé dans les vidéos ou contenus exportés (§1, §2, `NOTICE`).
  La ligne finale reprend la forme ponctuée de `NOTICE` :
  « Based on YourCut AI by Quantum, created by Nlox. »
- **Vente interdite pour toujours** : logiciel, version modifiée,
  fork, version renommée, tout produit/service contenant ou
  incorporant du Matériel YourCut, en tout ou en partie ; vente de
  copies/installeurs, location, abonnements, accès payant,
  hébergement/assistance payants tirant leur valeur du logiciel (§3).
  Exceptions conservées : vidéos produites et prestations de montage
  réalisées avec le logiciel.
- **Base Craft MIT/Apache** : parties d'origine FilmCraft,
  EffectCraft, SoundCraft, craft-libs (équipe ArtCraft) sous MIT ou
  Apache 2.0 au choix, extractibles/réutilisables/vendables sans
  Matériel YourCut ; modifications Nlox/Quantum, y compris dans les
  fichiers Craft, = Matériel YourCut (préambule de `LICENSE`,
  `NOTICE`). Le choix Apache 2.0 du projet ne supprime pas l'option
  MIT sur le code Craft d'origine (`NOTICE`, addendum 2026-12-21) —
  point conservé dans la formulation « à votre choix ».
- **Moteurs tiers** : Kdenlive, MLT, FFmpeg, Natron, Blender, Ardour,
  OBS, modèles de reconnaissance vocale, polices, poids de modèles :
  hors licence, propres licences dans `THIRD-PARTY.md` et
  `LICENSES/`.
- **Droits accordés** : usage gratuit illimité, y compris commercial ;
  monétisation des vidéos/contenus sans crédit ni filigrane ;
  copie/étude/modification ; redistribution et hébergement gratuits
  sous conditions §2–§3. Aucun droit accordé sur le matériel tiers
  inclus dans le contenu de l'utilisateur.
- **Marque** : « YourCut AI », « Quantum », logo YourCut non
  utilisables comme marque d'une version modifiée sans autorisation
  écrite ; usage descriptif raisonnable sans implication
  d'approbation autorisé ; modifications à indiquer (§2).
- **Durée/résiliation** : permanente, irrévocable par version tant
  que les conditions sont respectées ; violation (vente, retrait du
  crédit) = fin immédiate des droits, sans effet sur les vidéos déjà
  produites ni sur les destinataires de bonne foi (§4).
- **Garantie** : « tel quel », responsabilité exclue dans la mesure
  permise par la loi, droits impératifs des consommateurs préservés
  (§5). Divisibilité, non-renonciation, titres (§6).

## Ce que ce brouillon ne fait pas (suite P1-B, hors zone)

- Aucun `packaging/windows/licence-fr.rtf` produit ; génération du
  RTF seulement après décision FR vs EN et validation du texte.
- Aucune modification de `yourcut.wxs` (`WixVariable
  WixUILicenseRtf`), de `build-installer.ps1` (`-culture fr-fr`) ni
  de `validate.py` (garde-fou : RTF présent, non vide, contenant le
  crédit exact ponctué et l'interdiction de vente ; test négatif RTF
  absent). Sérialiser avec P1-A, même fichier `.wxs`, un seul auteur.
- Aucune vérification que le reste de l'UI WiX suit la culture fr-fr
  (boutons, messages) : à prouver sur Windows réel (P1-F), capture de
  l'écran de licence en français et case d'acceptation fonctionnelle.
- Aucune relecture juridique : fidélité de traduction vérifiée par
  relecture clause par clause contre `LICENSE` v1.1, pas une
  validation légale du fond ni de la marque.

## Non vérifié, explicitement

- Décision FR vs EN faisant foi : **non prise**, signalée ci-dessus.
- Suffisance juridique du texte FR, de la licence et du bundle de
  notices : non vérifiée (coordinateur/juriste, cf. plan).
- Rendu RTF dans l'installeur, culture fr-fr de l'UI, écran
  d'acceptation : non vérifiés, aucun build ni Windows réel ici.
- Cohérence finale avec `LICENSE`/`NOTICE` installés dans le MSI :
  à vérifier par la garde notices sur l'artefact réel (P1-F).

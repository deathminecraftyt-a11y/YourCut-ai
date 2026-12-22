# Checklist stores et distribution — YourCut AI by Quantum

> Opérationnel, pas juridique. Aucune case ne se coche sur déclaration :
> preuve datée (sortie de commande, listing d'artefact, capture du build
> soumis, lien) ou case ouverte. Complète `docs/licence/distribution.md`
> (portes A/B/C) et `docs/licence/dependances.md` ; en cas de conflit,
> les textes `LICENSE`/`NOTICE` font foi et le juriste tranche le droit.
> État coché ci-dessous = prouvé localement le 2026-12-21 sur les
> scripts/fichiers, **pas** sur un artefact publié ni un store.

## Bundle licence — règle unique tous OS

Tout paquet distribué installe, lisible hors-ligne après installation :
`LICENSE` + `NOTICE` + `THIRD-PARTY.md` + `LICENSES/` (arbre entier),
avec le crédit exact « Based on YourCut AI by Quantum, created by Nlox ».
`packaging/validate.py` refuse un script d'installeur sans ce bundle ;
cela ne prouve pas l'artefact final (voir porte A).

| Canal | Emplacement | État script 2026-12-21 |
|---|---|---|
| Linux tarball | `share/doc/yourcut/` | présent, testé faux binaires |
| Linux Flatpak | `/app/share/doc/yourcut/` | manifeste corrigé, build non prouvé |
| Linux deb/rpm nfpm | `/usr/share/doc/yourcut/` | contrat de stage écrit, aucun script de stage nfpm, paquet non prouvé |
| macOS .app/DMG | `Contents/Resources/` | script corrigé, DMG réel non prouvé ici |
| Windows MSI | dossier d'installation | script corrigé, MSI réel non prouvé ici |

## Porte A — bloquante, avant tout store

- [ ] Nom : avis juriste ou risque accepté par écrit par Nlox pour le nom
      exact soumis (confusion YouCut/CapCut).
- [ ] Titulaire, éditeur affiché et compte développeur cohérents
      (Nlox / Quantum / structure) sur tous les canaux ; mainteneur
      deb/rpm identifiable (adresse) tranché.
- [ ] `app_id`, UpgradeCode Windows, extensions `.yourcut*` figés en
      connaissance de cause : après publication, en changer = nouvelle app.
- [x] Bundle licence présent dans les scripts des 5 canaux ci-dessus
      (validate.py le contrôle) — preuve artefact par artefact encore due.
- [ ] Notices par crate transitive générées (type `cargo about`) et
      embarquées : `THIRD-PARTY.md` actuel est un inventaire
      noms/versions/sources, pas les textes de licence.
- [ ] `cargo deny check licenses sources` vert daté et archivé (commit,
      version de l'outil, sortie) sur les 3 apps ; exceptions MPL-2.0/CDLA
      revalidées.
- [ ] Notices des forks git épinglés (craft-libs, egui, cpal, winit…)
      copiées dans `LICENSES/` aux révisions des locks ; attributions
      `LICENSES/craft/` régénérées et égales aux fichiers vivants.
- [ ] Environnement Python sous-titres : licences inventoriées, décision
      PyAV/FFmpeg tranchée avant tout bundling dans un installeur.
- [ ] Écran À propos conforme (crédit exact + lien, gratuit/vente
      interdite, textes embarqués hors-ligne, version+commit réels),
      prouvé par capture du build soumis, dans les 3 modules.
- [x] Metainfo AppStream honnête : summary/description alpha, développeur
      « Quantum, créé par Nlox », 3 GUI + 3 MIME déclarés (les 3 CLI sont
      des helpers privés hors PATH, jamais annoncés dans
      `provides/binary` — `packaging/validate.py` l'exige), release
      `type="development"`, pas de `content_rating` vide, pas de capture
      maquette. Reste à prouver sur le rendu du canal visé.
- [ ] Captures réelles datées du build distribué ajoutées à la metainfo /
      fiche store (aucune capture non datée, aucune maquette).
- [ ] `content_rating` OARS rempli honnêtement pour le canal visé.
- [ ] `metadata_license` CC0-1.0 des métadonnées assumé par Nlox ou changé.
- [ ] Expression licence des métadonnées validée (le résumé
      `LicenseRef-YourCut-Permanent-No-Sale AND Apache-2.0` omet MIT
      alternatif, OFL, MPL et transitives : canal par canal, ne jamais
      déclarer plus permissif que la réalité).
- [ ] Prix gratuit partout ; aucun IAP/don/publicité tant que le juriste
      n'a pas tranché leur compatibilité avec l'interdiction de vente.
- [ ] Politique de confidentialité publiée (même « aucune donnée
      collectée », seulement si prouvé sur le build) et URL de support
      fonctionnelle.
- [ ] Signature : certificats/notarisation ou maintien assumé du
      « non signé » partout où l'utilisateur décide (titre, nom d'asset,
      notes, fiche), SHA256 calculé après gel, vérifié après
      re-téléchargement public, commandes testées par OS.

## Porte B — par canal (relire les règles à la date de soumission)

- [ ] **Flathub / AppStream** : metainfo rendue et validée par l'outil du
      canal, captures réelles, permissions justifiées (préférer les
      portails à `--filesystem=xdg-*`), politique de construction depuis
      les sources vérifiée (le manifeste actuel part d'un stage de
      binaires pré-construits), runtime monté et testé.
- [ ] **Snap / deb / rpm** : script de stage nfpm écrit, listing réel du
      paquet prouvant binaires + `/usr/share/doc/yourcut/`, mainteneur
      identifiable, canal de mise à jour propre (jamais celui de l'amont).
- [ ] **Microsoft Store** : identité d'éditeur, signature via le store ou
      MSIX signé, champ licence personnalisée, classification d'âge,
      aucune marque tierce dans titre/mots-clés/captures, page licence de
      l'installeur tranchée avec le juriste.
- [ ] **Mac App Store** : compte développeur payant (accord Nlox),
      sandbox/entitlements, descriptions d'usage caméra/micro/fichiers le
      jour où une fonction les demande, EULA Apple vs licence maison,
      copyright `NSHumanReadableCopyright`, format amont non revendiqué
      en type exporté.
- [ ] **Google Play / App Store mobile** : seulement si une app mobile
      réelle existe ; politiques propriété intellectuelle et IA générative
      relues, sécurité des données / étiquettes de confidentialité,
      risque de confusion de nom maximal sur ce canal.
- [ ] **GitHub Releases** (canal actuel) : pré-release marquée alpha non
      signée, résumé licence en tête des notes, aucun placeholder `<…>`,
      empreintes nommées par plateforme, listing du contenu de chaque
      asset archivé (bundle licence visible).

## Porte C — après publication

- [ ] Surveillance du nom et procédure de réponse à plainte de marque
      (qui répond, délais, preuves de droits prêtes).
- [ ] Plan de renommage testé : formats `.yourcut` lisibles, redirections,
      migration d'`app_id` assumée comme nouvelle app si imposée.
- [ ] Chaque sync amont : notices, marques, attributions et
      `MODIFICATIONS-CRAFT` revérifiés avant la release suivante ;
      `THIRD-PARTY.md` régénéré à chaque changement de lock.
- [ ] Révision de cette checklist à chaque changement de nom, licence,
      canal ou modèle économique.

## Non vérifié au 2026-12-21

Aucun artefact réel (tarball de release, Flatpak, deb/rpm, DMG, MSI)
listé ici, aucun store contacté, aucune règle store relue à date, aucun
registre de marques consulté, écran À propos non rendu. Les cases cochées
ne couvrent que les fichiers de packaging et leurs tests locaux.

# Garde metainfo honnête — prototype pur (simulation)

Zone exclusive : `yourcut/catalogue/metainfo_gate_sim/` (code + tests)
et ce document. `packaging/` lu en lecture seule, jamais modifié.
Aucun commit/push, aucun branchement (intégration au coordinateur,
MCP Quantum en dernier comme prévu). Sources : `p1-licence.md`
(inventaire mesuré) et `plan-licence-suite.md` §7 (décisions store).

## Ce que la garde valide (logique pure, faits fournis, jamais devinés)

`evaluate_metainfo(xml, present_licences=…, proven_features=…,
identity_licence=…, rendered=…)` → `GateResult` ; accepté = 0 erreur,
avertissements dits. Fail-closed : fait inconnu (licence/fonction non
reconnue), XML illisible ou incohérent = refus.

1. **Résumé licence complet** : `LicenseRef-YourCut…` obligatoire dans
   `project_license` (cohérent avec `identity.json` si fourni) et
   chaque licence présente fournie (référence P1 : MIT, Apache-2.0,
   OFL-1.1, MPL-2.0) divulguée dans la partie **visible** —
   expression ou description. Un commentaire XML ne divulgue rien ;
   une divulgation niée (« pas sous MPL-2.0 ») ne compte pas.
   Divulguée en description seulement = avertissement
   `expression_resumee:<licence>` (résumé assumé, décision canal §7).
   Licence dans l'expression mais absente des faits =
   `licence_surdeclaree` (refus). Copyleft dans l'expression = refus.
   Description obligatoirement explicite : **source-available**,
   vente du logiciel interdite, vidéos monétisables, crédit
   « Based on YourCut AI by Quantum, created by Nlox », crédit
   logiciel seulement (rien d'imposé dans les vidéos).
2. **Aucune promesse non prouvée** : motifs FR/EN par fonctionnalité
   prouvable (`montage_ia_complet`, `ia_integree`, `stable`,
   `tous_formats`, `temps_reel`, `haute_resolution`,
   `gratuit_perpetuel`). Présente sans clé dans `proven_features` =
   refus — donc pas de « montage IA complet » tant que non branché et
   prouvé. Les négations honnêtes étroites (« pas encore de version
   stable », « fonctions incomplètes », « en cours ») ne sont pas des
   promesses ; un « pas » générique ne blanchit rien (testé).
   Alpha exigé dans le résumé, release `development` tant qu'alpha.
3. **Pas d'open source OSI pour YourCut** : « open source / logiciel
   libre / free software / OSI / FOSS » refusé sauf mention
   explicitement limitée à la base/dépendances tierces dans la même
   phrase (testé accepté/refusé).
4. **Captures/URLs format strict** : https uniquement, hôte public
   plausible, ni placeholder (`example.com`, `@VERSION@`, `{{…}}`),
   ni localhost, ni identifiants, ni port explicite ; types d'URL
   AppStream connus ; capture = image `.png/.jpg/.webp` + légende
   obligatoire non-maquette + dimensions entières positives si
   présentes ; `content_rating` vide refusé. Mode `rendered=True`
   (soumission store) refuse tout placeholder restant ; mode gabarit
   `.xml.in` l'avertit (`gabarit_non_rendu`).

## Mesure de la fiche actuelle (lecture seule, 2026-12-21)

`packaging/linux/io.github.deathminecraftyt_a11y.YourCut.metainfo.xml.in`
— 3 583 o, sha256
`096573a1e8ac2e3ffb432255d863e3dfdf5752ae143e7955110a90bf9b6d9bbc`,
faits P1 (MIT/Apache-2.0/OFL-1.1/MPL-2.0 présents), identité lue
dans `packaging/identity.json`. **Verdict garde stricte : refusée**,
2 erreurs — là où l'audit P1 disait « 0 erreur, 4 avertissements » en
tolérant le commentaire XML :

- `licence_non_divulguee:MPL-2.0` : MPL-2.0 n'apparaît que dans le
  commentaire XML de `project_license`, pas dans la description
  visible par l'utilisateur d'un store.
- `source_available_non_dit` : ni « source-available » ni « code
  source consultable » dans la description (vente interdite, vidéos
  monétisables et crédit, eux, sont dits).

Avertissements : `expression_resumee:MIT`, `expression_resumee:OFL-1.1`
(divulgués en description), `metadata_cc0`, `gabarit_non_rendu`.
Correction minimale hors zone (coordinateur/`packaging/`) : ajouter à
la description visible une phrase MPL-2.0 (dépendances listées dans
les notices) et le mot source-available — ou expression complète
`… AND OFL-1.1 AND MPL-2.0` si le canal l'exige (plan §7, décision
Nlox/store). Le test de mesure épinglé devra alors être mis à jour
avec la nouvelle mesure, pas contourné.

## Fixtures et preuves

`fixtures.py` : fiche acceptée de référence (expression résumée +
divulgations visibles), variante expression complète + capture
légendée rendue acceptée, « open source » qualifié base accepté,
promesse acceptée si prouvée, MPL non exigée si absente des faits ;
14 variantes refusées une faute chacune (MPL commentaire seul,
source-available absent, open source résumé/description, montage IA
complet et stable non prouvés, vente/crédit non dits, URL http et
placeholder, capture sans légende / non-image, LicenseRef absent,
sur-déclaration, content_rating vide) + refus adversariaux
(critic-loop : contournement par négation, FOSS, divulgation niée,
placeholder en mode rendu, identité incohérente, faits inconnus,
XML cassé/vide).

Preuve d'exécution (2026-12-21) :
`python3 -m unittest yourcut.catalogue.metainfo_gate_sim.test_gate`
→ **29 tests, OK** (dont la mesure lecture seule ci-dessus, affichée
par le test). Non-régression P1 relancée le même jour, voir rapport.

## Non-vérifiés / limites assumées

- **Stores** : aucun canal contacté, aucune règle relue à date,
  `appstreamcli validate`/validation Flathub non lancés ; la garde ne
  prouve ni l'acceptation d'une expression résumée ni celle de CC0.
- **Juriste** : aucun avis ; sémantique SPDX exacte (MIT *ou* Apache
  de la base vs `AND` composite), LicenseRef et CC0 métadonnées
  restent à valider par lui avant soumission.
- Format strict ≠ existence : URLs/captures non fetchées (logique
  pure, hors-ligne), propriété du domaine et réalité des captures
  non prouvées ; une légende peut mentir.
- Détection par motifs FR/EN : une promesse formulée autrement peut
  passer ; la garde est un filet, pas une relecture humaine.
- Faits d'entrée : si `present_licences`/`proven_features` sont faux,
  le verdict l'est aussi — ils doivent venir de l'inventaire P1
  régénéré et de preuves de branchement, pas d'une déclaration.

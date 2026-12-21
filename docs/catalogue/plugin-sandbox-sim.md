# Contrat sandbox plugins/effets tiers — prototype pur (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/plugin_sandbox_sim/`
(`__init__.py`, `contract.py`, `test_plugin_sandbox_sim.py`) + ce document.
Aucun commit, aucun push, **aucun code tiers téléchargé, installé, chargé
ou exécuté**, aucun branchement produit, MCP non touché (reste la
dernière étape).

## Verdict en une phrase

Un contrat **simulé et testé en logique pure** qui n'autorise (en
simulation seulement) un plugin/effet tiers que s'il est signé par un
signataire épinglé, licencié dans une liste fermée, borné en capacités
et en ressources, sans réseau ni fichier libre, et approuvé exactement
par un humain — l'installation par une IA étant **interdite par défaut**.

## Le contrat

### Manifeste (`ManifestePlugin`, gelé, tuples uniquement)

- `plugin_id` ASCII fermé, genre `plugin`/`effet`, version exacte
  épinglée `X.Y.Z[-pré][+build]` (`latest`, `>=…`, `1.x`, `*` refusés).
- **Licence** SPDX dans une liste fermée connue : permissives (MIT,
  Apache-2.0, BSD-2/3-Clause, ISC, Zlib), copyleft faible (MPL-2.0,
  LGPL-2.1/3.0-or-later), copyleft fort (GPL/AGPL 2.x/3.x). Toute autre
  valeur — `proprietary`, `LicenseRef-*`, inventée, vide — ⇒ refus
  `licence_inconnue` : on ne devine jamais une licence, en ajouter une
  exige une relecture datée. Texte de licence et notice obligatoires ;
  copyleft ⇒ sources incluses obligatoires ; GPL/AGPL ⇒
  `processus_separe_sandbox` uniquement, jamais dans le processus hôte.
  La licence du plugin ne modifie pas la licence YourCut AI by Quantum.
- **Format/mode fermés** : paquet `wasm` → `sandbox_wasm`, paquet
  `declaratif_json` → `sandbox_declaratif` (copyleft fort excepté,
  ci-dessus). Aucun code natif, aucun mode « dans le processus ».
- Fichiers déclarés : basename seul, extension en allowlist
  (`.wasm`, `.json`, images, audio, `.txt`, `.md`) ; `.so`/`.dll`/
  `.dylib`/`.exe`/`.py`/`.js`/`.sh`, traversal, chemins et types
  non-fichier (symlink, device…) refusés dès la déclaration. Hash
  SHA-256 par fichier et du paquet (placeholder tout-zéro refusé),
  taille de paquet ≤ 64 Mio, somme des fichiers ≤ taille du paquet,
  exactement un module `.wasm` pour le format wasm.
- **Aucune dépendance transitive en v1** (`dependances` doit être vide) :
  une chaîne d'approvisionnement non signée/licenciée individuellement
  est refusée plutôt que devinée.
- API hôte : plage `api_hote_min..max` bornée, vérifiée à l'installation.
- Empreinte canonique déterministe (JSON trié → SHA-256) couvrant
  capacités, paramètres, limites, fichiers, licence, version et hash :
  tout changement change l'empreinte, donc invalide signature et
  approbation.

### Capacités bornées, aucun réseau, aucun fichier libre

- Seules capacités accordables : `lire_frame_entree`,
  `ecrire_frame_sortie`, `lire_audio_entree`, `ecrire_audio_sortie`,
  `parametres_types`, `journal_borne`, `cache_temporaire_borne`.
- Explicitement interdites (code `capacite_interdite`) : `reseau`,
  `fichier_libre`, `processus`, `shell`, `environnement`, `secret`,
  `camera`, `micro`, `presse_papier`, `installation`,
  `mise_a_jour_auto`, `code_natif`, `peripherique`. Toute capacité
  inconnue ou dupliquée est aussi refusée.
- `reseau=False` et `acces_fichier_libre=False` sont imposés dans le
  manifeste ; à l'invocation, seuls des `asset_id` opaques (lecture) et
  un `output_id` opaque (écriture), résolus par l'hôte, sont acceptés —
  chemin brut, `../`, `file://`, URL ⇒ refus. Toute clé libre dans la
  demande (`url`, `chemin`, `commande`, `env`…) ⇒ refus.
- Cohérence : un effet exige au moins une entrée et une sortie ;
  paramètres ⇒ capacité `parametres_types` ; journal/cache : capacité
  et plafond doivent se correspondre exactement.
- Paramètres typés fermés (`entier`, `reel`, `booleen`, `enum`,
  `couleur_rgba`), bornés, types stricts (`bool` n'est pas un entier,
  `"8"` n'est pas un nombre), `NaN`/`±inf` refusés. **Aucun paramètre
  texte libre** : pas de chemin, d'URL ou de code déguisé en paramètre.
- Limites obligatoires, finies et plafonnées par le contrat : CPU
  ≤ 1000 ms/appel, mémoire ≤ 512 Mio, timeout ≤ 30 s, sortie ≤ 64 Mio,
  journal ≤ 64 Kio, cache ≤ 16 Mio. À l'invocation, timeout/mémoire
  demandés ne peuvent pas dépasser les limites du manifeste.

### Signature

- Algorithme fermé `ed25519`, signature de 64 octets en hex minuscules,
  signataire et `key_id` épinglés dans le `RegistreConfiance` de l'hôte,
  statut actif, expiration vérifiée (borne exclusive), paquet non
  révoqué. La signature lie l'empreinte canonique du manifeste **et**
  le hash du paquet.
- **Défaut fermé** : sans vérificateur cryptographique fourni par
  l'hôte, la décision est `signature_non_verifiee`. Le vérificateur est
  une frontière de confiance de l'hôte — jamais fourni par le plugin ni
  par une IA — et seul un retour strictement `True` accepte (`1`,
  truthy ou exception ⇒ refus). Ce prototype ne fait **aucune
  cryptographie réelle** ; les fixtures sont des octets dérivés de hash
  fictifs et le vérificateur de fixture est un double de test.

### Installation : IA interdite par défaut

- Politique par défaut (`PolitiqueInstallation()`) :
  `autoriser_installation_ia=False`. Un acteur `ia` est refusé
  (`installation_ia_interdite_par_defaut`) **même avec** une approbation
  humaine valide ; il faut à la fois l'opt-in explicite de l'hôte et
  l'approbation humaine exacte. Un acteur `systeme` (installation
  automatique) est toujours refusé dans ce prototype.
- Signature et approbation humaine sont des garde-fous **non
  désactivables** dans la politique (toute tentative lève un refus).
- Approbation humaine exacte et à usage unique : approbateur de type
  `humain`, plugin + version + hash du paquet + empreinte du manifeste
  + ensemble **exact** des capacités, durée ≤ 1 h, non future, non
  expirée, nonce anti-rejeu consommé uniquement en cas d'autorisation
  simulée (un refus ne brûle pas le nonce).
- La décision produite est `autorisee_simulee` ou `refusee` avec des
  codes stables ; `installe=False` et `execute=False` toujours.
- Mise à jour (`comparer_mise_a_jour`) : version strictement
  croissante exigée ; capacité ajoutée, limite relevée, licence ou
  format/mode changés ⇒ réapprobation humaine exacte signalée.

### Invocation simulée

`evaluer_invocation` valide une demande fermée (plugin, point d'entrée
déclaré, paramètres typés, `asset_id`/`output_id`, timeout/mémoire
plafonnés) et produit un plan `execute=False`, `reseau=False`,
`acces_fichier_libre=False`, `shell=False`, environnement vide. Aucun
appel au plugin n'a lieu.

## Preuve exacte

```bash
cd ~/workspace/YourCut-ai
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.plugin_sandbox_sim.test_plugin_sandbox_sim
# Ran 33 tests in 0.014s — OK
```

33 tests : installation humaine autorisée en simulation (rien installé
ni exécuté), IA refusée par défaut même approuvée, IA autorisée
seulement avec opt-in + approbation, IA opt-in sans approbation
refusée, installation automatique refusée, signature absente de
vérificateur/altérée/mauvais format, vérificateur faux/truthy/levant,
signataire révoqué/expiré/inconnu, `key_id` différent, paquet révoqué,
approbation exacte (type, hash, version, capacités, expiration,
durée, futur) et anti-rejeu, licence inconnue/propriétaire, notice/
sources copyleft, GPL/AGPL en processus séparé seulement, capacités
interdites/inconnues/dupliquées, réseau/fichier libre, version/format/
mode/point d'entrée, fichiers natifs/scripts/traversal/symlink,
dépendances et listes mutables refusées, limites `NaN`/`inf`/booléen/
excessives, cohérences journal/cache/effet, empreinte déterministe et
sensible aux capacités, escalades de mise à jour, plan d'invocation
sans réseau/fichier/shell, clés libres refusées, paramètres bornés,
chemins bruts refusés, limites d'invocation plafonnées, entrées non
hashables en refus propre, et absence de tout lancement/réseau/fichier
dans le module (balayage source : ni `subprocess`, ni `socket`, ni
`urllib`, ni `os.system`, ni `Popen`, ni `shell=True`, ni `eval(`/`exec(`,
ni `__import__`, ni `import os`/`import sys`, ni `open(`).

## Passe critique (critic-loop) — failles trouvées puis corrigées

Sonde adversariale exécutée avant livraison, failles reproduites puis
fermées à la racine, chacune avec test de régression :

1. **Entrées non hashables** (`capacites=([],)`, `genre=[]`,
   `licence_spdx=[]`, `format_paquet=[]`, `asset_ids=([],)`) :
   `TypeError` fuyante au lieu d'un refus. Corrigé : contrôles
   `isinstance(str)` avant tout test d'appartenance à un ensemble, et
   validation des `asset_id` avant le contrôle de doublon.
2. **Paramètre réel mal typé** (`rayon="8"`) : code
   `parametre_non_fini` trompeur. Corrigé : `parametre_type_invalide`
   pour les non-nombres, `parametre_non_fini` réservé à `NaN`/`±inf`.
3. Durcissements déjà présents et testés : `fullmatch` partout (pas de
   newline final accepté), booléen jamais entier, vérificateur
   truthy-non-`True` refusé, nonce non consommé sur refus, borne
   d'expiration exclusive.

Performance : validation bornée (fichiers/paramètres/assets plafonnés),
regex sans retour arrière catastrophique, aucun I/O, aucune allocation
proportionnelle à une taille déclarée non plafonnée.

## Non vérifié (explicite)

- **Aucune cryptographie réelle** : pas de vérification Ed25519, pas de
  clé publique réelle, pas de rotation/révocation de clés en conditions
  réelles ; le vérificateur hôte reste à brancher sur une bibliothèque
  auditée, avec clés épinglées hors du paquet.
- **Aucune isolation réelle** : pas de runtime Wasm, pas de processus
  séparé, pas d'enforcement CPU/mémoire/timeout/sortie, pas de système
  de fichiers confiné (symlinks, TOCTOU, hardlinks), pas d'extraction
  d'archive sûre. Les limites sont des champs validés, pas des
  garanties d'exécution.
- Aucun plugin/effet tiers réel, aucun magasin, aucune interface
  d'approbation humaine réelle, aucune persistance du registre de
  confiance ni des nonces (en mémoire seulement : un redémarrage
  rouvrirait le rejeu), aucun branchement produit ni MCP.
- Licences : liste fermée déclarative, textes/sources réels non
  vérifiés sur source officielle, valeur juridique non validée —
  relecture datée requise avant tout embarquement de plugin réel.
- Windows/macOS/Android réels : rien n'a été exercé sur appareil.

## Intégration recommandée (plus tard, hors zone)

1. Vérificateur Ed25519 réel de l'hôte, clés publiques épinglées,
   registre de confiance et nonces persistants et signés.
2. Runtime sandbox réel (Wasm sans imports réseau/fichier, ou processus
   séparé confiné G1) appliquant les limites du manifeste, preuves sur
   un plugin de test hostile (boucle infinie, allocation massive,
   tentatives réseau/fichier).
3. Extraction d'archive bornée cohérente avec les fichiers déclarés
   (hash par fichier vérifiés, aucun lien), magasin avec révocation.
4. Interface d'approbation humaine montrant capacités, licence,
   signataire et limites en langage clair ; opt-in IA seulement après
   décision explicite de Nlox.
5. Exposition MCP `yourcut.*` en toute dernière étape seulement,
   derrière approbation, conformément à la règle du projet.

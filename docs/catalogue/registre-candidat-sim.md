# Registre candidat fermé `yourcut.*` — prototype (simulation)

> **Prototype logique pure, non câblé.** Aucun outil n'est enregistré,
> aucun MCP n'est touché, rien n'est commité par ce prototype. Les
> entrées sont **déclarées** par l'appelant ; la démo utilise des noms
> d'exemple (`yourcut.projet_lister`, …) qui ne sont ni le registre réel
> YourCut, ni un gel de noms. Toute décision de gel reste à prendre.

Code : `yourcut/catalogue/registre_candidat_sim/` (`registre.py`,
`demo.py`, `test_registre_candidat.py`). Bibliothèque standard
uniquement, aucune E/S, aucun import du code produit.

## Ce que le prototype valide

- **Noms plats fermés** : exactement `yourcut.<objet>_<action>` en ASCII
  minuscule, un seul point, pas de niveau imbriqué, pas de double
  souligné, suffixes réservés refusés (`dispatch`, `admin`, `raw`,
  `eval`, `exec`, `shell`, `system`, `internal`, `debug`, `mcp`).
- **Statuts fermés** : `branche` (seul exposé), `candidat` (déclaré,
  non exposé, justification obligatoire), `propose` (hors plafond,
  justification obligatoire), `deprecie` (non exposé, remplaçant
  `branche`/`candidat` obligatoire). `alias` et `ui_only` ne sont pas
  des statuts et sont refusés.
- **Paliers fermés** `socle` / `v2` / `maturite` / `hors` avec matrice
  statut × palier : `branche` ∈ {socle, v2, maturite},
  `candidat` ∈ {v2, maturite}, `propose`/`deprecie` = hors.
- **Scopes requis fermés** : `quantum:yourcut:read` ou
  `quantum:yourcut:write` seulement. `quantum:full` n'est jamais un
  scope requis et `enhanced` est un niveau d'approbation orthogonal,
  jamais un scope. Cohérence imposée : lecture ⇔ scope read +
  approbation `none` ; écriture ⇔ scope write + approbation
  `plan`/`enhanced` (scope ≠ approbation).
- **Alias jamais exposés** : champ séparé (max 3 par entrée, seulement
  sur `branche`/`candidat`), jamais dans `noms_exposes()`, jamais un
  outil (`contient`/`obtenir` les refusent), résolution interne
  seulement (`resoudre_alias`, migration). Un alias ne peut ni masquer
  un canonique, ni être partagé, ni égaler sa cible.
- **Plafond** : `branche + candidat` ≤ plafond (défaut et maximum
  120, paramètre entier 1–120). Les `propose` sont hors plafond mais
  bornés à 30 (pas de file illimitée) ; les `deprecie` non exposés ne
  comptent pas. Compteurs toujours rapportés, même en cas de refus ;
  registre vide refusé.
- **Anti-doublon** : nom exact, nom normalisé (casse, séparateurs,
  accents), alias dupliqué/normalisé.
- **Anti quasi-homonyme** (erreur, fail-closed) : mêmes jetons dans un
  autre ordre (`lister_projet` ≈ `projet_lister`), singulier/pluriel
  (`projets_lister` ≈ `projet_lister`), distance d'édition ≤ 1
  (≤ 2 si suffixe ≥ 14 caractères). Un alias proche de **sa propre**
  cible est toléré (migration pluriel → singulier) ; proche d'un autre
  canonique, il est refusé. Un nom préfixe d'un autre donne un
  avertissement, pas une erreur. Paires distinctes vérifiées sans faux
  positif : `history_undo`/`history_redo`, `job_list`/`job_start`,
  `clip_move`/`clip_trim`, `asset_list`/`asset_probe`.
- **Sérialisation déterministe hashée** : JSON canonique (entrées
  triées par nom, clés triées, alias triés, séparateurs fixes, UTF-8,
  schéma `registre-candidat-sim/1`), empreinte SHA-256 du corps.
  Même candidat ⇒ même texte et même empreinte, quel que soit l'ordre
  d'entrée. `charger()` revérifie tout et refuse : JSON illisible,
  clés dupliquées, enveloppe/schéma inconnus, champs inconnus ou
  manquants, empreinte fausse, texte valide mais non canonique,
  texte > 1 Mo.
- **Immuabilité** : entrées et registre gelés (`frozen`), copie
  défensive des alias, aucune API d'inscription dynamique — l'ensemble
  est fermé, un inconnu est refusé.

## Preuves (exécutées le 2026-12-21)

```
python3 -m unittest yourcut.catalogue.registre_candidat_sim.test_registre_candidat
→ Ran 39 tests — OK
python3 -m yourcut.catalogue.registre_candidat_sim.demo
→ compteurs {total 6, branche 3, candidat 1, propose 1, deprecie 1,
  alias 1, comptes_plafond 4, exposes 3}, exposés sans alias,
  empreinte sha256 9d7593ab…, 2 refus démontrés
  (quasi_homonyme + alias_masque_canonique), aller-retour charger OK
```

## Limites et décisions non prises

- **Pas un registre réel** : aucune entrée n'est prouvée branchée,
  aucun handler n'existe, `branche` est une déclaration, pas une
  preuve. Ne pas citer ce prototype comme gel des noms.
- **Plafond 120 et bornes (30 propose, 3 alias, 250 entrées)** : choix
  de prototype, pas des décisions Nlox ; les scénarios de palier
  (50/72/82/85…) ne sont pas tranchés ici — `plafond` est un paramètre.
- **Dry-run en scope write sans approbation** (cas réel type
  `plan_preview`) non modélisé : la cohérence écriture exige
  `plan`/`enhanced`. À trancher avant tout gel.
- **Quasi-homonymie heuristique** : seuils de distance choisis pour le
  prototype ; des noms numérotés (`objet0_lire`/`objet1_lire`) sont
  refusés comme quasi-homonymes — voulu (confusion), mais à confirmer
  si un jour des variantes numérotées sont légitimes. La détection ne
  couvre ni synonymes (`supprimer`/`effacer`), ni homophones.
- **Unicode** : les noms sont ASCII seulement ; résumé/propriétaire
  sont hashés tels quels (NFC ≠ NFD ⇒ empreintes différentes pour un
  texte visuellement identique).
- **Pas de signature** : l'empreinte détecte une altération du corps,
  elle n'authentifie pas un auteur. Pas de versionnement de schéma
  au-delà du refus des schémas inconnus.
- Non vérifié : intégration au vrai `tools/list`, comportement sur
  appareil, tout ce qui touche au MCP Quantum (volontairement hors
  périmètre, dernière étape du projet).

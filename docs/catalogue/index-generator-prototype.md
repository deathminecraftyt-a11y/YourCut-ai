# Prototype générateur INDEX catalogue — logique pure, dry-run seulement

- Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/index_generator/`
  (`generator.py`, `__main__.py`, `test_generator.py`) + ce document.
  **`INDEX.md` non modifié, aucun commit, aucun push.** Sources :
  `plan-index-v3.md`, `plan-corrections-index-v3.md`,
  `qa-plan-corrections-index.md`, `plan-corrections-qa-index.md`
  (checklist 16 contrôles, Jaccard `\w+` référence 0,387, motifs
  `verif`/`effet`, gel jusqu'au commit), `INDEX.md` lecture seule.
  Skill `evidence-based-completion` : chiffres ci-dessous = sorties
  réelles horodatées, non-vérifié listé en fin.

## Ce que fait le prototype

- **Inventaire** lecture seule des `.md` du niveau supérieur de
  `docs/catalogue/` (pas de récursion : `agents/`, `managers/` hors
  périmètre), tri déterministe casefold + départage ASCII.
- **Sections par préfixe** : table des 12 sections du plan corrigé,
  précédence listes fermées → `qa-` → `plan-` → `p0-`/`p1-` →
  `integration-` → `decisions-` → synthèses/checkpoints/audits →
  `g0-` → `sauvegarde-` → suffixe `-prototype`. Type avant prototype :
  `sauvegarde-*-prototype` va en §12, pas en §9. Nom hors table =
  **non classé, abort** (décision coordinateur, jamais rangé au jugé).
- **Orphelins** : documents absents des lignes de tableau de l'index
  actuel (sections numérotées 1–12 ; les liens de la section finale
  sont des renvois, même rendus en tableau).
- **Liens cassés** : parseur retirant blocs clôturés et spans de code
  (double backtick d'abord), cibles en chevrons et `%20` décodés,
  comparaison à la casse exacte ; images, références, ancres et liens
  externes signalés interdits avec numéro de ligne. Tableau et
  renvois comptés séparément.
- **Doublons** : exacts SHA-256, H1 en double, quasi-doublons Jaccard
  shingles de 5 tokens `\w+` Unicode minuscules (underscore conservé :
  `disponible_prouvee_ia` reste un token), seuil > 0,3 signalé jamais
  supprimé ; document < 5 tokens = Jaccard indéfini signalé.
- **H1** : premier titre ATX hors frontmatter YAML et blocs clôturés ;
  abort si aucun, plusieurs, lien, backtick déséquilibré ou `\|` déjà
  échappé ; `|` échappé au rendu, lignes = convention `wc -l`.
- **Thèmes** : renvois = (matchs par motif ∪ inclusions fermées) −
  exclusions fermées, sous-chaîne casefold + NFKD sans diacritiques ;
  6 thèmes dont sécurité (inclusions `g0-baseline.md`,
  `p0-deux-chemins-mcp.md`, `p0-mlt-processus.md`) et motifs
  `verif`/`effet`. Alertes H1 (mot de thème dans le titre, nom non
  membre) listées pour disposition au gel — alerte, pas preuve.
- **Rendu déterministe en mémoire** : mêmes entrées + même horodatage
  = mêmes octets, ordre d'entrée indifférent ; en-tête avec
  correspondance de renumérotation complète (ex-§12 supprimée,
  `g1-processus-prototype.md` en §9), marquages v1/v2 structurés avec
  étiquette exacte, refus fail-closed si non classé/H1 invalide/
  fichier de paire absent.
- **Gel** : manifeste SHA-256 trié hors `INDEX.md` et diff de
  manifestes (A = B = C = D jusqu'au commit), nommage d'artefacts
  horodatage à la seconde + sha8. **Dry-run seulement** : aucune
  fonction n'écrit, `--write` refusé (code 2), hash de `INDEX.md`
  calculé avant/après chaque mesure.
- **Checklist 16** encodée ; en dry-run, les contrôles automatisables
  sont évalués (3, 4, 5, 11, 13), les autres marqués
  « coordinateur/gel » — jamais « ok » sans preuve.

## Mesure réelle (lecture seule, instantané)

Commande : `python3 -m yourcut.catalogue.index_generator docs/catalogue`

- Instantané **2026-12-21 16:24:34 CET** : 138 `.md` niveau supérieur,
  54 indexés en tableau, 83 orphelins, liens 75 (54 tableau + 21
  renvois), **0 cassé, 0 interdit, 0 ligne en double**.
- Sections : §1:2, §2:10, §3:3, §4:8, §5:6, §6:7, §7:38, §8:36,
  §9:19, §10:1, §11:1, §12:3 ; **3 non classés** —
  `rapport-copie-notices.md`, `rapport-fermeture-notices.md`,
  `release-notes-v010-test.md` — donc **rendu réel refusé (abort)**,
  comportement voulu : à trancher par le coordinateur (nouvelle
  famille `rapport-`/`release-` ou exceptions fermées), pas par le
  générateur. Le rendu est prouvé sur fixture (ci-dessous).
- Doublons : 0 exact, 0 H1 en double, 0 erreur H1, 0 Jaccard
  indéfini ; une seule paire > 0,3 : décisions v1/v2 à **0,387**,
  exactement la référence figée du plan corrigé.
- Thèmes : approbation 13, licence 8, outils 12, sauvegarde 10,
  effets/templates 7, sécurité 4 ; 19 alertes H1 à disposer au gel.
- Citations périmées dans l'index actuel détectées : `(§9)` et
  `(§10)` (ancienne numérotation sécurité/licence).
- `INDEX.md` SHA-256 avant = après =
  `3f7a70c62f225f359b2e821c710db1b84b4b824155700f9e676a369c985529c2`.
- La vague écrivait encore (136 fichiers à 16:23:40 CET, 138 à
  16:24:34 CET) : ces totaux sont un instantané, pas une cible ; ce
  document lui-même s'ajoute ensuite en §9 (suffixe `-prototype`).
  Contrôle final à 16:25:18 CET : 144 fichiers, 89 orphelins, 8 non
  classés (nouvelles familles `*-v2` hors prototype, `rapport-`,
  `release-`), toujours 0 lien cassé, Jaccard référence 0,387,
  `INDEX.md` inchangé — le gel reste la condition bloquante.

## Tests

`python3 -m unittest yourcut.catalogue.index_generator.test_generator`
→ **18 tests, OK** (fixture synthétique figée : précédence et hybrides,
collation v2 avant v1, cas limites H1, spans de code, tableau vs
renvoi, token à underscore, thèmes `verif`/`effet`/sécurité, alerte
H1, rendu déterministe relu à 0 orphelin/0 cassé, fail-closed,
manifeste, dry-run sans écriture sur dossier temporaire).

## Non vérifié / reste au coordinateur

- Régénération réelle : gel A–D jusqu'au commit, sauvegarde durable +
  copie hors VM hash relu, restauration testée, temporaire même
  système de fichiers, gabarit de section finale (avertissements
  manuels), disposition des 19 alertes H1, classement des 3 non
  classés, commit atomique sur arbre exporté + scan secrets ou
  non-commit explicite — checklist 16, points hors dry-run.
- Domicile final du script : les plans recommandent
  `scripts/catalogue-index.py` + `docs/catalogue-index/` hors corpus ;
  ce prototype vit dans la zone attribuée `yourcut/catalogue/` et le
  présent document, dans le corpus, devra être indexé en §9 au gel.
- Contenu interne des documents non relu : noms, H1, lignes, liens,
  empreintes et similarité de surface seulement.

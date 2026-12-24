# Intégration YourCut → MCP Quantum unique — déployé (guide v1.51.0)

> **État au 2026-12-23 19:09 CET (sonde live lecture seule, agent 38
> cycle 5) : `yourcut.*` est live dans le MCP Quantum
> unique** (guide v1.51.0, 199 outils, 92 `yourcut.*` = 85 dispatch
> montage de ce dépôt + 7 méta relais côté serveur MCP). Il n'existe
> pas et il n'existera pas de MCP YourCut séparé, ni de seconde URL,
> ni de second compte. Ce dossier tient le manifeste dérivé des
> sources de vérité, les scopes et les portes de vérification.
> Erreurs, pagination/`truncated`, compteurs et liste exacte des
> régénérations : voir **`ERREURS-PAGINATION.md`** (même dossier).

## Fichiers

| Fichier | Rôle |
|---|---|
| `manifeste.json` | Manifeste machine des **85 outils dispatch** (scopes, approbations, hashes de schémas, 17 exclus) — généré, ne jamais éditer à la main |
| `generer_manifeste.py` | Régénère le manifeste depuis le registre + scopes + specs serveur ; **refuse toute dérive** entre sources |
| `test_manifeste.py` | Tests : dérive, comptes, scope≠approbation, exclus, noms gelés, aucun secret |
| `ERREURS-PAGINATION.md` | Contrat erreurs/pagination honnête, définitions des compteurs, régénérations intégrateur |
| `AUDIT-CRITIC-LOOP.md` | Revue adversariale **datée 2026-12-22** (préparation, avant déploiement) — historique, ne décrit plus l'état |

Vérifier / régénérer (régénération = lot intégrateur, avec bump de
guide et connecteur dans le même lot) :

```text
python3 docs/mcp-quantum/generer_manifeste.py --check
python3 docs/mcp-quantum/test_manifeste.py
```

⚠️ Au 2026-12-23 (mesuré sur copie isolée, agent 42 cycle 5),
`--check` **échoue encore (dérive, exit 1)** mais la dérive est
réduite à 2 descriptions : `asset_import` et `asset_probe`
(lot L14). Compteurs inchangés par la régénération d'essai
(85 outils, 40/45, 44/16/25, aucun outil ajouté/retiré).
Régénération = lot intégrateur (manifeste + guide + connecteur
dans le même lot), pas un correctif docs isolé.

## Ce que le manifeste prouve (2026-12-23)

- **85 outils dispatch** : 40 en `quantum:yourcut:read`,
  45 en `quantum:yourcut:write` (write inclut read,
  `quantum:full` inclut YourCut). Registre : `branche_reel: 85`,
  `declare_non_branche: 0` — `voice_generate`, `render_create`,
  `export_interchange` et les 6 `audio_*` SoundCraft sont branchés.
- Approbations : 44 `none` (40 lecture + 4 exceptions write
  documentées), 16 `plan` (plan exact approuvé, hash, usage unique),
  25 `enhanced` (approbation renforcée distincte : rendu, import,
  génération, paquet de publication local).
- Cohérence exacte, vérifiée par le générateur : specs du serveur
  local = table des scopes = capacités du relais = registre
  (scope par outil). Toute divergence fait échouer la génération.
- **17 entrées exclues, jamais listées** : collaboration,
  commentaires, marketplace/plugins, partage, système. Les 4
  publish_* sont exposés en mode honnête sans connecteur :
  `publish_create` prépare un paquet local (`published=false`, envoi
  manuel), `publish_metric_get`/`publish_update`/`publish_cancel`
  refusent `connector_unavailable` avant toute approbation.
- Chaque schéma d'entrée/sortie est hashé (SHA-256 du JSON canonique)
  pour détecter un changement de schéma côté MCP sans relecture.
- Les **7 méta relais** (`status`, `capabilities`, `device_*`,
  `pairing_*`, `command_status`) portent le total exposé à 92 mais
  vivent côté serveur MCP : hors manifeste, à déclarer explicitement
  lors de la prochaine régénération (voir ERREURS-PAGINATION §1/§5).
- Matrice fonctionnalités : **555/1323 `disponible_prouvee_ia`**
  dans `docs/catalogue/MATRICE-1320.md` après requalification L5 + D1
  (harnais local ; D1 tranchée par Nlox le 2026-12-23 : 555 le plus
  strict, 1323 avec Lottie non promues ; revérification Claude sur
  déployé non faite) — pas un compteur
  d'outils, ne jamais promettre « toutes les fonctionnalités ».

## Scopes et consentement

```text
quantum:yourcut:read    YourCut AI — lire vos projets de montage
quantum:yourcut:write   YourCut AI — modifier et rendre vos projets de montage
quantum:full            inclut yourcut
```

- Même page d'auth Quantum que les autres services : Tout accepter /
  Choisir / Tout refuser, jamais au-delà des scopes demandés.
- `tools/list` filtré par scopes : sans le scope requis, l'outil
  n'est ni listé ni appelable (défaut = refus).
- **Scope ≠ approbation** : même `quantum:full` ne vaut jamais
  approbation d'une écriture. L'approbation humaine se fait hors MCP,
  sur le plan exact (hash), et aucun outil MCP ne peut s'auto-approuver.
- Exceptions write sans approbation de plan, explicites dans le
  manifeste : `plan_preview` (dry-run), `job_start` (kinds sensibles
  refusés sans plan approuvé par le gestionnaire de jobs),
  `job_cancel` (arrête du travail),
  `job_priority_set` (réordonne la file seulement).

## Architecture

```text
IA (Claude…) ── MCP Quantum unique ── relais ── backend YourCut local lié
               1 URL, 1 auth,          appairage   projets/médias/rendus
               scopes + guide          au compte   sur l'appareil
```

Sans backend local lié : erreur `yourcut_not_linked`, proposer
l'appairage, ne rien inventer. Les médias ne partent pas sur un
serveur par défaut. Appareil hors ligne = refus typé honnête, jamais
de faux succès ; le relais doit fonctionner téléphone verrouillé
(pas éteint).

## Portes à chaque lot touchant la surface (règle du guide)

1. [ ] Sources d'abord : registre/specs/scopes alignés (schémas,
       descriptions) — liste courante dans ERREURS-PAGINATION §5.1
       (`pan_left`/`pan_right`, `anyOf` music_analyze/asset_scene_list,
       docstring text_update, outputSchema des listes).
2. [ ] Manifeste régénéré, `--check` vert, hash cité ; statut de
       déploiement et méta hors manifeste à jour dans le générateur.
3. [ ] Guide MCP : `GUIDE_VERSION` incrémentée **dans le même lot**
       que manifeste et connecteur, chapitre YourCut régénéré depuis
       le manifeste (l'ancien `docs/guide-ia/06-yourcut-montage.md`
       décrit 41 outils : périmé), parité guide ↔ `tools/list` prouvée.
4. [ ] Tests MCP : filtrage par scope, `insufficient_scope`,
       `yourcut_not_linked`, approbation sur écriture, révocation
       d'appareil, aucun exclu listé, erreurs/pagination conformes à
       ERREURS-PAGINATION.
5. [ ] Preuve live authentifiée après déploiement : guide +
       `tools/list` relus, une lecture, un cycle écriture approuvée.
6. [ ] Rollback prêt : flag off = `yourcut.*` disparaît de
       `tools/list` sans toucher aux autres services.

## Pièges connus (ne pas retomber dedans)

- `docs/mcp-quantum-yourcut-preparation.patch` et
  `docs/mcp-quantum-yourcut-staged.patch` décrivent **12 outils et un
  guide v1.6/v1.7** : périmés. Ne pas les appliquer ; repartir de ce
  manifeste.
- Compteurs : 199 total / 92 exposés / 85 dispatch / 555-1323 matrice
  sont quatre choses différentes (ERREURS-PAGINATION §1). Annoncer
  « 85 » comme total exposé, ou la matrice comme des outils, est faux.
- Rendu local réel (ne plus écrire l'inverse) : transitions appliquées
  en **xfade FFmpeg** (refus déclarés : `dip_to_color`, non-adjacents,
  durée invalide → coupe franche + `transitions.refused`), titres
  **incrustés** (`title_render`), keyframes appliqués. Relecture avant
  rendu via `timeline_get` (clips, transitions, effets, textes).
- Pagination YourCut : `limit` + `total` + **`truncated`** ; seul
  `timeline_get` a `offset`/`next_offset` par section (L6), les
  autres listes plafonnées n'ont pas d'offset — au-delà du max, la
  suite est inaccessible, le dire.
- Erreurs : la couche YourCut émet `{code, message, ...}` sans
  `retryable` ; la couche Quantum ajoute `retryable`/`details`.
  Registre des codes et conduite IA : ERREURS-PAGINATION §2.

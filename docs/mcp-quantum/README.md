# Intégration YourCut → MCP Quantum unique — préparation (NON déployé)

> **État au 2026-12-22 : préparation seulement. Aucun déploiement.**
> Décision de Nlox : `yourcut.*` rejoint le MCP Quantum unique en
> **toute dernière étape**, quand tout le reste est fini et prouvé.
> Ce dossier prépare cette étape sans la franchir : manifeste dérivé
> des sources de vérité, scopes, guide et portes de vérification.
> Il n'existe pas et il n'existera pas de MCP YourCut séparé, ni de
> seconde URL, ni de second compte.

## Fichiers

| Fichier | Rôle |
|---|---|
| `manifeste.json` | Manifeste machine de l'intégration (77 outils, scopes, approbations, hashes de schémas, exclus, état `not_deployed`) |
| `generer_manifeste.py` | Régénère le manifeste depuis le registre gelé + scopes + specs serveur ; **refuse toute dérive** entre sources |
| `test_manifeste.py` | 8 tests : dérive, non-déploiement, comptes, scope≠approbation, exclus, noms gelés, aucun secret |
| `AUDIT-CRITIC-LOOP.md` | Revue adversariale de cette préparation (failles trouvées, corrigées ou assumées) |

Vérifier / régénérer :

```text
python3 docs/mcp-quantum/generer_manifeste.py --check
python3 docs/mcp-quantum/test_manifeste.py
```

## Ce que le manifeste prouve (2026-12-22)

- **77 outils exposables** : 35 en `quantum:yourcut:read`,
  42 en `quantum:yourcut:write` (write inclut read,
  `quantum:full` inclut YourCut). Canoniques 34/34 branchés.
- Approbations : 39 `none` (lecture + 4 exceptions documentées),
  16 `plan` (plan exact approuvé, hash, usage unique),
  22 `enhanced` (approbation renforcée distincte : rendu, import,
  génération, paquet de publication local).
- Cohérence exacte, vérifiée par le générateur : specs du serveur
  local = table des scopes = capacités du relais = registre gelé
  (scope par outil). Toute divergence fait échouer la génération.
- **17 entrées exclues, jamais listées** : candidats hors cœur
  (collaboration, marketplace/plugins, système). Les 4 publish_*
  sont exposés en mode honnête sans connecteur : `publish_create`
  prépare un paquet local (`published=false`, envoi manuel),
  `publish_metric_get`/`publish_update`/`publish_cancel` refusent
  `connector_unavailable` avant toute approbation.
- Chaque schéma d'entrée/sortie est hashé (SHA-256 du JSON canonique)
  pour détecter un changement de schéma côté MCP sans relecture.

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

## Architecture cible (rappel)

```text
IA (Claude…) ── MCP Quantum unique ── relais ── backend YourCut local lié
               1 URL, 1 auth,          appairage   projets/médias/rendus
               scopes + guide          au compte   sur l'appareil
```

Sans backend local lié : erreur `yourcut_not_linked`, proposer
l'appairage, ne rien inventer. Les médias ne partent pas sur un
serveur par défaut.

## Portes obligatoires avant tout déploiement (dernière étape)

1. [ ] Décision explicite de Nlox de déployer (dernière étape absolue).
2. [ ] `generer_manifeste.py --check` vert sur le commit déployé ;
       hash du manifeste cité dans le commit MCP.
3. [ ] Chapitre guide IA `06-yourcut-montage.md` **régénéré depuis ce
       manifeste** (l'actuel décrit 41 outils, périmé) et version du
       guide incrémentée côté MCP, parité guide ↔ `tools/list` prouvée
       par test.
4. [ ] Côté MCP Quantum : service `yourcut` dans l'énumération,
       scopes ci-dessus, feature flag **défaut off**, dispatch relais
       limité aux 68 capacités du manifeste (fail-closed hors liste).
5. [ ] Tests MCP : filtrage `tools/list` par scope, `insufficient_scope`,
       `yourcut_not_linked`, approbation requise sur écriture,
       révocation d'appareil, aucun outil exclu listé.
6. [ ] Preuve live authentifiée : `tools/list` réel + un appel lecture
       + un cycle écriture approuvée sur appareil réel, journal vérifié.
7. [ ] Rollback prêt : flag off = `yourcut.*` disparaît de
       `tools/list` sans toucher aux autres services (déjà vécu :
       retrait du live le 2026-12-21, revert propre).

## Pièges connus (ne pas retomber dedans)

- `docs/mcp-quantum-yourcut-preparation.patch` et
  `docs/mcp-quantum-yourcut-staged.patch` décrivent **12 outils et un
  guide v1.6/v1.7** : périmés (le MCP live est bien au-delà, 0
  `yourcut.*`). Ne pas les appliquer tels quels ; repartir de ce
  manifeste.
- `voice_generate`, `render_create`, `export_interchange` portent le
  statut historique `declare_non_branche` au registre alors qu'ils
  sont routés par le serveur en approbation renforcée : le manifeste
  les expose avec leur statut réel de registre, à ne pas « corriger »
  sans passer par le registre gelé.
- Le rendu local n'applique pas encore visuellement transitions/
  titres/keyframes (état documentaire) : le guide ne doit pas
  promettre l'inverse avant preuve visuelle.

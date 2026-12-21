# Interface « Connexion Quantum » — YourCut → écosystème MCP unique

> Zone Agent 1/3 (interface). Local d'abord, **aucun commit**, aucun
> déploiement MCP : `yourcut.*` ne rejoint le MCP Quantum unique qu'en
> toute dernière étape, quand tout est fini et prouvé.
> Style appliqué : skill `quantum-royal-glass-style` (bleu royal
> translucide `#1D4ED8` clair / `#3B82F6` sombre, verre dépoli
> `backdrop-filter: blur(16px) saturate(155%)`, orbes + ruban animés,
> clair/sombre, `prefers-reduced-motion`, focus visible, aucune
> mascotte, aucun néon).
> Specs sœurs (autres agents, à lire avant de brancher) :
> `docs/connexion-quantum.md` (audit OAuth) et
> `docs/connexion-quantum/` (01 écrans, 02 appairage, 03 scopes,
> 04 appareils/révocation, 05 erreurs, 06 contrat UI/tests).

## 1. Ce qui est livré dans l'interface web (`yourcut/web/`)

Cinquième vue **« Quantum »** (`#connexion`, lien profond accepté),
navigation 5 destinations (barre du bas 390 px, rail tablette,
drawer bureau), même coquille verre royal que les autres vues :

- **État des services de l'écosystème** : cartes Quantum Chat,
  Wiki-AI, Quantum Search, Hub skills, Releases (connectables,
  scopes `quantum:<service>:read|write` affichés) et **YourCut en
  carte « Bientôt » désactivée** (`aria-disabled`, cases désactivées,
  jamais demandée tant que le MCP final n'est pas déployé).
  Pastilles d'état textuelles (`○ Non connecté`, `✓ Connecté · lire
  [+ écrire]`, `Bientôt`) : jamais la couleur seule.
- **Accès demandés (pré-consentement)** : lecture seule cochée par
  défaut pour les 5 services, écriture en opt-in explicite service
  par service (Écrire coche Lire, décocher Lire décoche Écrire),
  boutons « Lecture seule (défaut) » et « Tout décocher », résumé
  textuel des scopes qui seront demandés. **Pas de bouton
  « Tout accepter » dans l'app** (décision convergée avec l'audit :
  l'écriture ne se coche jamais en masse) : le trio
  **Tout accepter / Choisir / Refuser** vit sur l'écran de
  consentement de la page d'auth Quantum unique, qui montrera
  exactement ces accès avant tout accord. Un scope accordé ne vaut
  jamais approbation d'écriture (rappelé à l'écran).
- **Appairage appareil** (carte « Lier cet appareil ») : saisie du
  code `XXXX-XXXX` donné par l'IA (10 min, usage unique), nom
  d'appareil éditable, bouton Continuer actif seulement si la forme
  est complète (`normalizeLinkCode`, alphabet sans 0/O, 1/I/L),
  scan QR présent mais désactivé « bientôt ». **État honnête :
  appairage distant pas encore branché — le code saisi n'est ni
  envoyé ni conservé**, aucun faux code généré, aucune validité
  prétendue (existence/expiration/usage unique = décision serveur).
- **Connexion OAuth navigateur système** : aucun mot de passe ni
  code à coller dans l'app, domaine d'auth affiché avant
  (`quantum-mcp-nlox.vercel.app`), OAuth 2.1 + PKCE S256, tokens en
  **mémoire seule** (recharger déconnecte), callback purgé.
  Client officiel pas encore pré-enregistré (`clientId: null`) :
  bouton désactivé, aucun appel réseau, texte honnête. L'activation
  = poser l'identifiant pré-enregistré, rien d'autre à changer
  côté interface.
- **Révocation** : « Révoquer cette session » en deux temps
  (armer → confirmer), POST `/revoke` + effacement mémoire
  immédiat, échec réseau dit honnêtement. Projets locaux intacts.
- **Fond modifiable** : intensité du verre (Discret / Équilibré /
  Cristal, `data-glass`), nuance bleue (Royal / Saphir / Ardoise /
  Océan, `data-accent`), animation du fond (Activée / Coupée,
  `data-motion`), thème clair/sombre existant ; préférences
  persistées en `localStorage` (`yourcut-glass/-accent/-motion`,
  jamais de token/consentement stocké).
- **Journal local** `aria-live` des événements d'interface.

## 2. Points d'accroche natifs Montage / Effets / Audio (non touchés)

Les trois apps egui étaient en cours de modification par d'autres
équipes (bugs/parité/Windows) : **aucun code natif modifié ici**.
Accroches sûres identifiées pour porter le même écran, dans l'ordre :

| App | Accroche | Fond existant |
|---|---|---|
| Montage (FilmCraft) | nouveau panneau à côté de `crates/ui-egui/src/panels/about.rs` / `settings.rs`, entrée menu Aide/Compte | `appearance.rs` + `appearance/background_render.rs` (fond royal/couleur/photo) |
| Effets (EffectCraft) | `crates/ui-egui/src/panels/home.rs` / `settings.rs`, même libellé « Connexion Quantum » | `theme.rs` + `theme/background.rs` (verre royal translucide) |
| Audio (SoundCraft) | `crates/ui-egui/src/panels/about.rs`, fenêtre dédiée via `panels/windows.rs` | `theme.rs` + `theme/background.rs` (dégradé + orbes) |

Contrat d'interface commun (web et natif, mêmes textes FR) :
services + états, lecture par défaut, appairage par code saisi
(natif : + QR affiché/scanné selon `02-appairage-code-qr.md`),
OAuth dans le **navigateur système** (jamais WebView intégrée,
jamais mot de passe dans l'app), révocation en deux temps,
fond modifiable (verre/nuance/animation/thème). Le natif stockera
le token appareil au coffre OS, pas en clair ; le web reste
mémoire seule.

## 3. Preuves locales (2026-12-21)

- `python3 yourcut/web/tests/test_web.py` → **30 tests OK**
  (dont navigation 5 destinations, services/carte YourCut
  désactivée, lecture par défaut, OAuth PKCE/callback purgé/
  révocation, tokens mémoire seule, aucun mot de passe ni URL
  externe dans le HTML, appairage honnête, fond modifiable).
- `node --test yourcut/web/tests/test_app_js.mjs` → **14 tests OK**
  (dont `resolveConsent` écrire⇒lire et yourcut ignoré,
  `normalizeLinkCode` ambigus/longueurs rejetés, PKCE RFC 7636,
  callback fail-closed).
- Captures locales Chromium headless, relues visuellement :
  `docs/connexion/captures/connexion-1280-clair.png`,
  `connexion-1280-sombre.png` (émulation `prefers-color-scheme:
  dark` via CDP), `connexion-390-clair.png` (barre du bas
  5 destinations, aucun débordement horizontal constaté).
  Reproduction : servir `yourcut/web/` en HTTP local puis ouvrir
  `index.html#connexion`.

## 4. Non-vérifié / en attente (honnête)

- **Aucune connexion réelle** : client OAuth non pré-enregistré,
  appairage distant non branché, scan QR non branché, service
  YourCut « Bientôt » — tout est fermé et dit à l'écran.
- Écrans natifs Montage/Effets/Audio **non implémentés** (accroches
  ci-dessus seulement), captures natives non faites.
- Contraste WCAG mesuré au pixel, hover/focus au doigt, appareil
  réel (tablette/téléphone de Nlox), vrai verre dépoli natif :
  non vérifiés.
- Noms de scopes hors YourCut suivent le schéma
  `quantum:<service>:read|write` de l'audit ; confirmation finale
  côté MCP au branchement.
- Divergence assumée vs brief initial : pas de « Tout accepter »
  dans l'app (voir §1) ; le trio complet est sur la page d'auth.
  À trancher par Nlox si un bouton masse est quand même voulu.
- Fichiers web modifiés en parallèle par les agents 2/3 pendant
  ce lot (OAuth, specs) : convergence vérifiée par la suite de
  tests complète ci-dessus, mais re-vérifier avant tout commit.

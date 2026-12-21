# Contrat rendu template Quantum — prototype job simulé

État à l'entrée (lecture seule, `synthese-p0-p1.md` § Templates et
`p0-templates.md`) : les 6 templates Quantum de `yourcut/templates/`
(2 titres, 2 lower-thirds, 2 outros ; JSON bleu royal validés, catalogue
UI branché) sont des descriptions — aucun moteur ne les consomme,
aucune frame ni vidéo produite. `p0_templates/contract.py` fixe la
demande de rendu bornée + QA frame, mais pas le cycle de vie du job :
idempotence, aperçu avant application, licence/attribution, templates
externes.

Cette tranche simule cette couche job en **logique pure** (aucun I/O,
aucun moteur, aucune frame, aucun fichier lu) :
`yourcut/catalogue/template_render_sim/job_contract.py`
(+ `test_job_contract.py`, `__init__.py`). Zone exclusive respectée :
seuls ces fichiers et ce document sont créés ; `yourcut/templates/`,
`craft/` et `p0_templates/` intacts, aucun commit/push.

## Contrat simulé

### Registre de templates vérifiés — `TemplateRegistry`

Descripteur fermé (`schema: yourcut.template-descriptor/1`, clés
inconnues refusées) : id, version, catégorie, origine,
`external_assets`, licence complète obligatoire
(`licence_id`, `licence_note`, `attribution_text` = `None` ou texte
exact non vide, `commercial_use` booléen), specs de paramètres typées,
bornes de durée @30 fps (`1 ≤ min ≤ default ≤ max ≤ 1800`).

- **6 templates Quantum épinglés** (`register_quantum_templates()`) :
  miroir des JSON lu le 2026-12-21 — ids, catégories, version 1.0.0,
  durées, props (`required`/`max_chars`), `origin=quantum_original`,
  `external_assets=False`, et `licence_note` **exacte** des JSON
  (« Template original YourCut/Quantum : formes et typographie
  uniquement, aucun asset tiers, aucune image, aucun logo, aucune police
  embarquée. »). Un descripteur qui usurpe un id Quantum avec licence,
  props, durée ou origine modifiés est refusé
  (`licence_pin_mismatch`) ; `quantum_original` sur un id inconnu aussi.
  Si un JSON change, le miroir doit changer dans la même tranche
  (même limite assumée que `p0_templates`).
- **Template externe non signé = refus** (`unsigned_external`) ;
  signataire hors liste de confiance = `unknown_signer` ; signature
  invalide ou descripteur modifié après signature (licence comprise) =
  `bad_signature`. Prototype : HMAC-SHA256 sur le descripteur canonique,
  clé injectée par l'hôte (`sign_descriptor` fourni pour l'hôte/les
  tests). **Production = Ed25519** comme le contrat d'approbation P0,
  non prouvé ici.
- Specs invalides refusées à l'enregistrement (`bad_param_spec`) :
  bornes inversées, défaut hors bornes, nom réservé (`format_id`, `fps`,
  `duration_frames_at_30fps`, `reduced_motion`), enum vide/double,
  clés hors type, plafonds de sanité (64 paramètres, `max_chars ≤ 10000`,
  64 choix enum). Le registre stocke une copie profonde : muter le
  descripteur de l'appelant après coup ne change rien.

### Paramètres typés bornés — aucun clamp silencieux

`submit(idempotency_key, template_id, params)` valide contre les props
du template + les paramètres de rendu standard (`format_id` enum
3 formats, `fps` ∈ {24,25,30,60}, `duration_frames_at_30fps` bornée
par template, `reduced_motion` booléen). Types : `text`
(`max_chars`, contrôles refusés sauf `\n` si `multiline` — seul
`credits` d'`outro-royal-credits`, dont le libellé JSON dit « une ligne
par rôle »), `integer`, `number` (fini, NaN/∞ refusés), `boolean`
strict (`1`/`"oui"` refusés, `True` n'est pas un entier), `enum`.

Hors bornes, trop long, mauvais type, inconnu, requis absent/vide =
refus nommé (`param_out_of_bounds`, `param_too_long`, `param_type`,
`param_unknown`, `param_missing`) **avant** création du job : jamais de
clamp, troncature, arrondi de fps ni strip (un titre `"  Titre  "` est
conservé tel quel). Seule normalisation : `number → float` (`-0.0 →
0.0`) pour une empreinte stable. Les défauts appliqués sont listés dans
`defaults_applied` ; un optionnel sans défaut est absent, pas `None`.
`max_chars` compte des points de code Unicode.

### Idempotence

Clé opaque obligatoire (`^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$`, jamais un
chemin/URL). Empreinte SHA-256 du JSON canonique
{template, version, paramètres normalisés, licence}.

- Même clé + même empreinte = **même job** (`job_id` identique,
  `deduplicated=True`, état inchangé — y compris après aperçu, apply ou
  cancel ; un nouveau rendu exige une nouvelle clé).
- Même clé + empreinte différente (autres paramètres ou autre template)
  = `idempotency_conflict`, job d'origine intact.
- Clé différente + mêmes paramètres = nouveau job, même empreinte.
- Un refus de validation ne consomme pas la clé : corriger et resoumettre
  avec la même clé fonctionne.
- Les jobs retournés sont des copies profondes ; les muter ne corrompt
  pas le store.

### Aperçu obligatoire avant apply

Machine à états : `awaiting_preview → preview_ready → applied`
(+ `cancelled`). `apply` depuis `awaiting_preview` = `preview_required`.

`record_preview(job_id, preview_asset_id, fingerprint, width, height,
frame_count, now)` enregistre la preuve d'aperçu produite par l'hôte
(jamais produite ici) : asset opaque, **empreinte exacte du job** (un
aperçu d'autres paramètres = `preview_mismatch`, état inchangé),
géométrie/frames exactes du format demandé. Ré-aperçu avant apply =
remplacement. Aperçu après apply ou cancel = `invalid_state`.

TTL d'aperçu 900 s sur horloge logique injectée (`now`, secondes
entières) : apply après expiration = `preview_expired` et retour à
`awaiting_preview` (nouvel aperçu requis) ; `now` antérieur à l'aperçu
(horloge à rebours) = refusé.

### Licence / attribution à l'apply

`apply(job_id, target_clip_id, now, commercial_use=False,
attribution_ack=None)` :

- `commercial_use=True` si la licence l'interdit =
  `commercial_use_forbidden` (les 6 Quantum originaux l'autorisent).
- Attribution requise : `attribution_ack` doit égaler le texte exact du
  descripteur signé, sinon `attribution_required` ; le texte est
  embarqué verbatim au manifeste d'application avec `licence_id`,
  `licence_note`, empreinte, template/version et asset d'aperçu.
- Double apply même cible = rejeu idempotent ; autre cible =
  `already_applied_conflict`.

Chaque refus est un `TemplateRenderError` avec `code` stable testable.
Les jobs portent `status: simulated_not_rendered` : rien ici ne prétend
avoir rendu quoi que ce soit.

## Preuves exactes (2026-12-21)

```bash
python3 -m unittest yourcut.catalogue.template_render_sim.test_job_contract
# Ran 51 tests in 0.024s — OK
python3 -m unittest yourcut.catalogue.p0_templates.test_contract
# Ran 22 tests — OK (non-régression, zone P0 intacte)
```

51 tests, dont les négatifs : usurpation d'id Quantum (licence/assets
modifiés), origine Quantum sur id inconnu, externe non signé /
signataire inconnu / signature invalide / descripteur modifié après
signature, licence absente ou attribution vide même signées, specs
invalides (6 cas), paramètre inconnu/requis vide/trop long, contrôles,
durée et fps hors bornes sans clamp, types stricts (bool≠int, NaN, ∞),
conflit d'idempotence (paramètres et template), clé invalide, apply
sans aperçu, aperçu d'autres paramètres/géométrie, aperçu expiré,
horloge à rebours, double apply autre cible, attribution non acquittée
ou approximative, usage commercial interdit, mutations externes sans
effet sur registre et store.

Cohérence du miroir vérifiée ponctuellement contre le disque (lecture
seule, hors tests purs) : les 6 descripteurs correspondent aux 6 JSON
et à `index.json` (ids, catégories, versions, durées, props
required/max_chars, `origin=original`, `external_assets=false`,
`assets=[]`, `license_note_fr` exacte) — sortie `MIROIR CONFORME AUX
6 JSON`.

Passe critique adversariale appliquée avant livraison : défaut de spec
hors bornes reclassé `bad_param_spec`, clé de paramètre non-chaîne
refusée proprement (pas de `TypeError` de tri), `commercial_use`
non-booléen refusé au lieu d'être coercé, horloge à rebours refusée,
plafonds de sanité sur specs/durées, clés de spec hors type refusées,
rejeu de clé après cancel explicité et testé.

## Non vérifié / reste (honnête)

- **Aucun rendu EffectCraft réel** : ni composition, ni frame, ni vidéo,
  ni aperçu image. `record_preview` ne fait qu'enregistrer une preuve
  synthétique ; un job `applied` n'a rien appliqué à un vrai clip.
- **Pont clip→comp absent** : traduction des 6 JSON en compositions
  Effets (layouts par format, zones sûres, tokens bleu royal, keyframes
  ressorts), résolution `asset_id`/`target_clip_id` côté hôte, insertion
  dans la timeline FilmCraft — rien n'est branché, ni au moteur, ni à
  l'UI, ni au MCP (le MCP Quantum reste la dernière étape).
- Signature prototype HMAC à clé partagée : pas d'Ed25519, pas de
  registre de clés réel, pas de révocation de signataire ni de template.
- Jobs en mémoire uniquement : pas de persistance, pas de reprise après
  redémarrage ; verrou de store présent mais concurrence réelle non
  prouvée sous contention.
- Le miroir des 6 templates peut dériver des JSON si ceux-ci changent
  sans mise à jour conjointe (aucune lecture disque en logique pure).
- Catégories absentes inchangées (stat, étapes, avant/après, carte,
  karaoké, hook) : le template externe de test « stat-bar-exemple » est
  un fixture signé, pas un template livré.

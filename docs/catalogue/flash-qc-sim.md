# Prototype — Contrat QC clignotements IA (déclaratif)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/flash_qc_sim/` (`qc.py`, `fixtures.py`, `__init__.py`,
`__main__.py`, `tests/test_flash_qc.py`).
**Simulation logique pure, aucun câblage produit, aucun commit/push,
aucun MCP** (le MCP Quantum unique reste la toute dernière étape).
Aucun statut de la matrice 1320 n'est promu par ce prototype.

## Objet et limites d'emblée

QC **déclaratif** de clignotements / changements lumineux rapides à
partir d'échantillons **déjà mesurés par l'hôte** et fournis en entrée.
Ce prototype :

- ne lit aucun fichier, n'analyse aucun pixel, ne mesure aucun
  clignotement réel ; l'échelle de luminance déclarée (normalisée
  [0, 1]) n'est ni définie ni vérifiée ici — c'est la responsabilité de
  l'hôte, et la confiance est toujours `declare_non_verifie` ;
- ne prétend à **aucune conformité médicale ou réglementaire** (ni
  photosensibilité, ni norme broadcast, ni WCAG) et ne garantit aucune
  innocuité : même sans alerte, le verdict dit seulement « aucun
  dépassement des seuils déclarés sur les échantillons fournis »,
  jamais « sûr » ni « sûr pour tous » ;
- ne voit rien entre les échantillons : un clignotement plus rapide que
  l'échantillonnage déclaré est inobservable (avertissement permanent
  `clignotements_entre_echantillons_non_observables`) ;
- ne corrige rien : sortie **proposition seulement**
  (`proposal_only=true`, `applied=false`, `auto_correction=false`),
  aucun segment désigné pour suppression automatique. Une correction
  future exigerait un plan exact, un aperçu et une approbation humaine.

## Contrat d'entrée (demande IA fermée, fail-closed)

`evaluate_flash_qc(request: dict) -> dict` ; toute violation lève
`FlashQcRefusal` avec un `code` nommé, sans résultat partiel.

Champs fermés à chaque niveau (`asset_id`, `profile`, `thresholds`,
`samples`, `claimed_verdict` optionnel) :

- champ inconnu → `CHAMP_INCONNU` ; champ manquant → `CHAMP_MANQUANT` ;
- champ de chemin (`path`, `url`, `chemin`, `file`…) à n'importe quel
  niveau → `CHEMIN_INTERDIT` ; demande de correction automatique
  (`auto_correct`, `apply`, `delete_segments`, `fix`…), même à `false`,
  → `CORRECTION_AUTOMATIQUE_INTERDITE` ;
- `asset_id` opaque `[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}`, sans `..` ni
  séparateur ni saut de ligne final → sinon `ASSET_ID_INVALIDE` ;
- `profile` fermé : seul `provisoire_v1`, **provisoire et sans valeur
  normative** ; les seuils sont toujours fournis explicitement, le
  profil ne les remplace pas → sinon `PROFIL_INCONNU` ;
- `claimed_verdict` optionnel, ensemble fermé
  `{safe, a_risque, inconnu}` : **jamais cru**, toujours ignoré et
  signalé (`verdict_revandique_ignore`) ; le verdict est calculé.

Nombres **exacts uniquement** : rationnels `{"num": int, "den": int}`
bornés (`1 ≤ den ≤ 1 000 000`, `|num| ≤ 10^12`, sinon
`RATIONNEL_INVALIDE`). Tout flottant, même `0.5`, est refusé comme
ambigu pour une décision (`FLOTTANT_AMBIGU_INTERDIT`) ; tout booléen
déguisé en nombre est refusé (`TYPE_INVALIDE`).

Seuils (`thresholds`, tous requis, bornés, sinon `VALEUR_HORS_BORNES`) :

| Champ | Borne |
|---|---|
| `delta_luminance_min` | rationnel dans (0, 1] |
| `area_fraction_min` | rationnel dans [0, 1] |
| `window_seconds` | rationnel dans (0, 60] |
| `max_transitions_per_window` | entier exact dans [0, 10 000] |

Échantillons (`samples`, liste, ≤ 20 000 sinon `TROP_ECHANTILLONS`),
chacun fermé : `t` rationnel dans [0, 86 400] s, `luminance` et
`area_fraction` rationnels dans [0, 1], `saturated_color` dans
l'ensemble fermé `{aucune, rouge_sature, autre_saturee, inconnue}`
(sinon `COULEUR_SATUREE_INCONNUE`). Instants **strictement croissants**
dans l'ordre fourni : dupliqué → `INSTANT_DUPLIQUE`, non monotone →
`INSTANTS_NON_MONOTONES` (jamais triés en silence).

## Calculs exacts déterministes

Arithmétique `fractions.Fraction` de bout en bout (aucun arrondi
flottant dans les décisions). Une transition entre échantillons
consécutifs est **qualifiée** si :

1. |Δluminance| ≥ `delta_luminance_min` (égalité incluse), **ou** la
   couleur `rouge_sature` apparaît/disparaît (règle provisoire du
   profil ; les autres couleurs saturées ne sont évaluées que via le
   delta, signalé par `couleur_saturee_autre_non_evaluee_hors_delta`) ;
2. **et** la fraction d'image concernée — max des deux extrémités,
   choix prudent — est ≥ `area_fraction_min`.

Une transition qui enjambe un trou temporel compte à son instant
d'arrivée (choix prudent : le changement a pu être instantané entre les
échantillons), avec l'avertissement
`trou_temporel_superieur_a_la_fenetre` si un écart dépasse la fenêtre.

Fenêtre glissante semi-ouverte `[t, t+window_seconds)` ancrée sur
l'instant d'arrivée de chaque transition qualifiée (deux pointeurs,
O(n)) : nombre maximal dans toute fenêtre, pire fenêtre (la plus
précoce en cas d'égalité), segments à risque = fusion des fenêtres où
le nombre dépasse `max_transitions_per_window` (dépassement strict ;
l'égalité ne déclenche pas). Le `debut` d'un segment est l'instant
d'arrivée de sa première transition qualifiée ; les alertes donnent le
`t_from`/`t_to` de chaque transition.

Verdicts calculés (ensemble fermé) :

- `alerte_a_revoir` — dépassement des seuils déclarés ;
- `revue_requise_donnees_insuffisantes` — moins de 2 échantillons,
  aucune conclusion possible ;
- `aucun_depassement_des_seuils_declares` — rien de plus, avec la
  formulation prudente et le disclaimer dans la sortie.

## Sortie (proposition seulement)

Dict JSON-sérialisable : `asset_id`, `profile`,
`confidence=declare_non_verifie`, `proposal_only/applied/
auto_correction`, `verdict` + `verdict_wording_fr`, écho des seuils,
totaux (`samples_total`, `transitions_examinees`,
`transitions_qualifiees_total`), `max_transitions_dans_fenetre`,
`pire_fenetre` (ou `null`), `alertes` horodatées bornées à 200 et
`segments_a_risque` bornés à 100 — troncatures signalées
(`alertes_tronquees`/`segments_tronques` + totaux réels),
`warnings` triés et bornés (ensemble fini), `recommendations` fixes
(revue humaine, outil spécialisé validé pour toute conclusion de
conformité, correction future uniquement par plan exact + aperçu +
approbation humaine), `disclaimer_fr`. Idempotent, sans mutation de
l'entrée.

## Preuves (2026-12-21, depuis `~/workspace/YourCut-ai`)

```text
$ python3 -m py_compile yourcut/catalogue/flash_qc_sim/qc.py \
    yourcut/catalogue/flash_qc_sim/fixtures.py \
    yourcut/catalogue/flash_qc_sim/__init__.py \
    yourcut/catalogue/flash_qc_sim/__main__.py \
    yourcut/catalogue/flash_qc_sim/tests/test_flash_qc.py
$ python3 -m unittest yourcut.catalogue.flash_qc_sim.tests.test_flash_qc -v
Ran 23 tests in 0.086s
OK
$ python3 -m yourcut.catalogue.flash_qc_sim   # démo rejouable, 4 cas
calme → aucun_depassement_des_seuils_declares, max 0, pire_fenetre null
clignotant → alerte_a_revoir, max 10, pire fenêtre [1/10, 11/10)
rouge_sature → alerte_a_revoir, max 4
safe_revandique_mais_clignotant → alerte_a_revoir (verdict ignoré)
```

Critic-loop adversariale (deuxième passe) : failles trouvées et
corrigées/testées — regex `asset_id` en `$` qui laissait passer un
`\n` final (→ `fullmatch`), clignotements entre échantillons et
couleur saturée « autre » initialement silencieux (→ avertissements),
troncature des segments et égalité de pire fenêtre non testées
(→ tests), transition inter-rafales comptée à l'arrivée (comportement
prudent conservé et documenté ci-dessus).

## Non vérifié / hors périmètre

- Aucune mesure réelle : pas de décodage vidéo, pas d'analyse de
  pixels, pas d'échantillonnage hôte branché, échelle de luminance non
  définie.
- Aucune conformité médicale/réglementaire, aucune innocuité, aucun
  seuil normatif : les seuils des fixtures sont des exemples déclarés,
  pas des recommandations.
- Aucun câblage produit/MCP, aucune correction, aucune suppression,
  aucun statut de matrice promu.

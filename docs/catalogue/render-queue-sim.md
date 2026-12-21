# Prototype — Contrat file de rendu prioritaire (render_queue_sim)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/render_queue_sim/` (`render_queue.py`, `__init__.py`,
`test_render_queue.py`). **Prototype logique pure : aucun câblage produit,
aucun rendu réel, aucun MCP (en dernier), aucun commit/push.**
Horloge injectée (`now`, secondes) pour des tests déterministes.

## 1. Contrat livré

- **Priorités bornées** : entier dans `[0, 9]` uniquement. Refusés avec
  code `invalid_priority` : `inf`, `-inf`, `NaN`, hors bornes, flottant
  (même `5.0`), booléen (`True` ne vaut pas 1), texte, `None`, liste.
  Aucune priorité infinie ni contournement par type.
- **Approbation obligatoire** : `approved is True` **et** `approval_id`
  non vide exigés à la soumission **et** à chaque reprise ; sinon
  `approval_required`, rien n'est créé, l'id du job n'est pas brûlé
  (re-soumission approuvée possible). Limite assumée : l'`approval_id`
  n'est pas authentifié ici — le câblage réel devra le lier au vérificateur
  d'approbation / hash du plan, pas faire confiance à l'appelant.
- **Équité anti-famine (vieillissement)** : priorité effective =
  `min(9, base + attente / aging_interval_s)` (défaut 60 s), égalité
  départagée FIFO par numéro de séquence. Borne prouvée par test pour
  chaque base 0–9 : un job atteint l'effectif 9 au plus tard à
  `enqueued_at + (9 − base) × aging_interval_s` ; après ce point, aucun
  job plus récent ne peut le dépasser (égalité → FIFO). Les jobs déjà
  devant sont bornés par la capacité active (`max_active`, défaut 100,
  refus `queue_full` explicite). Limite assumée : pas de quota par
  propriétaire — un flot de priorités 9 déjà en file retarde les autres,
  le vieillissement ne borne que le dépassement par les nouveaux venus.
- **Un seul exécuteur** : `claim(now)` délivre un bail (jeton monotone,
  jamais réutilisé) seulement si aucun job n'est en cours, sinon `None`
  (occupé ou file vide). `complete`/`fail`/`ack_cancel`/`ack_pause`
  exigent le jeton courant exact du job en cours ; jeton périmé, forgé,
  booléen ou d'un autre job → refus sans mutation. Double complétion
  refusée. Verrou en processus : 8 threads en course sur `claim` →
  exactement 1 gagnant (test). Multi-processus/durabilité non prouvés.
- **Annulation / reprise** :
  - En file ou en pause : annulation immédiate.
  - En cours : coopérative — `request_cancel` pose le drapeau (la place
    n'est pas libérée), l'exécuteur acquitte via `ack_cancel(token)`.
    Un rendu réellement terminé avant l'acquittement gagne
    (`complete` → `succeeded`) : l'état rapporté reste la vérité.
  - Pause d'un rendu en cours : demande + acquittement avec
    `progress ∈ [0, 1)` ; estimation restante réduite de `(1 − progress)`
    (plancher 1 ms), exécuteur libéré. L'annulation prime sur la pause.
  - Reprise (annulé/échoué/en pause) : nouvelle approbation exigée,
    **nouvelle place en fin de file, vieillissement reparti de zéro**
    (annuler/reprendre ne conserve pas son rang). Reprise après
    échec/annulation bornée par `max_attempts` (défaut 3, refus
    `attempts_exhausted`) ; pause/reprise = continuation de la même
    tentative, ne consomme pas de tentative.
- **Estimation en intervalle** : chaque job déclare
  `0 < estimate_low_s ≤ estimate_high_s ≤ 7 jours` (sinon refus).
  `estimate(job_id, now)` renvoie position, jobs devant, attente
  `[bas, haut]` = reste estimé du job en cours (déduit du temps écoulé)
  + intervalles des jobs devant dans l'ordre courant, et fin
  `[bas, haut]` = attente + propre intervalle. Si le job en cours
  dépasse déjà son estimation haute, la borne haute vaut `None`
  (inconnue, `running_overdue=True`) plutôt qu'un chiffre inventé.
  Instantané seulement : le vieillissement peut réordonner ensuite, et
  un job en pause repris plus tard n'est pas compté dans l'attente.
- **Horloge monotone** : régression refusée (`clock_regression`), mais
  seul un succès mutant engage l'horloge — un refus ou une lecture
  (`order`/`estimate`) datée dans le futur ne l'empoisonne pas.
- **Divers refus** : `job_id` dupliqué (même terminal : reprendre ou
  nouvel id), transitions invalides (reprendre un job en cours/terminé,
  acquitter sans demande, annuler un terminal), job inconnu,
  configuration hors bornes. Tous via `QueueError` à code stable.

## 2. Preuves exactes (2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.render_queue_sim.test_render_queue
.............................
Ran 29 tests in 0.017s
OK
$ python3 -m unittest discover -s yourcut/catalogue/render_queue_sim -t .
Ran 29 tests in 0.021s
OK
```

29 tests : refus priorité infinie/NaN/types, refus sans approbation
(id non brûlé), estimations invalides, doublon/capacité, FIFO +
vieillissement à la borne exacte pour les 10 bases, horloge, exécuteur
unique (2e claim `None`, jetons périmés/forgés, course 8 threads = 1
gagnant), annulation immédiate/coopérative, pause/reprise même
tentative, tentatives épuisées, transitions invalides, intervalles
d'attente/fin, dépassement → borne haute `None`, régressions critique
(§3). Un premier échec réel a été corrigé à la racine : `started_at or t`
cassait l'estimation à `t = 0` (2 tests rouges → correction `is not None`).

## 3. Passe critique (critic-loop) — failles trouvées et traitées

1. **Horloge empoisonnée** : un appel refusé ou une lecture datée dans le
   futur engageait l'horloge monotone et faisait ensuite refuser les
   appels normaux. Corrigé (engagement sur succès mutant seulement) +
   test de régression.
2. **Débordement vieillissement** : `aging_interval_s` minuscule +
   longue attente → `int(inf)`. Corrigé (borne basse 1 ms, calcul borné
   avant conversion) + test.
3. **Estimation restante → 0** par pauses répétées, violant
   `0 < bas ≤ haut`. Corrigé (plancher 1 ms) + test.
4. Documentées comme limites (§1, §4), non corrigées dans le prototype :
   approbation non authentifiée, pas de quota par propriétaire,
   rétention des jobs terminaux non bornée en mémoire, exécuteur qui
   n'acquitte jamais une annulation = place bloquée (pas de TTL de bail).

## 4. Non vérifiés / hors périmètre

- **Aucun rendu réel** : ni MLT, ni FilmCraft/EffectCraft, ni GPU, ni
  fichier de sortie ; les estimations sont déclaratives, jamais mesurées.
- Pas de persistance ni de reprise après redémarrage, pas de concurrence
  multi-processus (le verrou est en processus) : le câblage réel devra
  passer par un store CAS durable type `jobs_idempotence_v2`, avec
  tombstones pour borner la rétention des terminaux.
- Pas de TTL/heartbeat de bail : si l'exécuteur meurt en cours de rendu,
  la place reste occupée ; un TTL devra arbitrer entre déblocage et
  double exécution — décision à prendre au câblage, pas ici.
- Progression de pause déclarée par l'exécuteur, non vérifiée.
- Aucun câblage UI, agent_loop, Quantum ou MCP ; aucun commit/push.

# Prototype réservation + gel catalogue — simulation tmp seulement

- Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/gel_reservation_sim/`
  + ce fichier. **Simulation `/tmp` seulement : aucune réservation réelle,
  aucun gel réel du catalogue, aucun commit/push.** Garde dure en code :
  toute racine hors du répertoire temporaire système (ou symlink, ou le
  tmp lui-même) est refusée avant le moindre geste — le prototype ne
  peut pas toucher le dépôt.
- Sources : `cloture-executor-sim.md` (réservation atomique simulée,
  reste P2-S4 : expiration/reprise d'orpheline, gel des plans/QA),
  `checkpoint-vague-3.md` (arbre en mouvement : 149 `.md` racine à
  16:26 CET, chiffres déjà périmés — d'où le gel), `qa-plan-corrections-
  qa-cloture.md` P2-S4, `plan-corrections-qa-index.md` §5 (quatre
  manifestes A–D, gel tenu jusqu'au commit).

## Ce qui est codé et prouvé

| Exigence | Mécanisme | Preuve (test tmp) |
|---|---|---|
| `mkdir` exclusif | `os.mkdir(.gel-reservation)` = prise atomique, un seul gagnant ; refus nommant l'occupant, son exécutant et son expiration | course 8 threads : exactement 1 gagnant ; 2e prise refusée nommément |
| Jeton | `secrets.token_hex(32)` rendu une fois ; seul son SHA-256 est persisté, comparaison `hmac.compare_digest` ; prolongation, autorisation d'écriture, libération au jeton uniquement | mauvais jeton refusé partout ; jeton en clair absent de tous les fichiers de preuves |
| Expiration orpheline jamais auto | L'expiration ne libère/transfère/modifie rien ; état `expiree_orpheline` en lecture seule ; même le propriétaire au jeton ne peut plus prolonger ni libérer ; seule sortie : `liberer_orpheline` = coordinateur nommé + motif + phrase exacte, journalisée et archivée. Incomplète (crash entre `mkdir` et propriétaire) : même voie, plus délai de grâce anti-course (défaut 300 s) | empreinte du dossier de réservation inchangée après lecture d'état, tentative de prise, prolongation/libération au jeton et décisions coordinateur invalides ; libération valide puis re-gel explicite OK ; orpheline encore active non libérable |
| Manifeste A–D | A à la prise ; B après délai minimal (défaut 60 s, horloge injectable), A == B ligne à ligne ; C après travail, seuls les chemins annoncés d'avance ont bougé ; D final == C ; libération succès re-scanne l'arbre contre D. Chaque manifeste persisté en création exclusive, hashé au journal, relu et revalidé (schéma strict, hash d'arbre recalculé) avant comparaison ; écriture autorisée seulement entre B et C, dans les zones | cycle A→B→C→D→libération complet, preuves archivées (4 manifestes + journal + libération) ; délai A→B trop court refusé sans poser B ; manifeste altéré refusé à la relecture |
| Refus arbre changé | Scan total des zones (aucun glob, aucune exclusion silencieuse, `__pycache__` inclus), dossiers eux-mêmes entrées du manifeste ; ajout, suppression, renommage, contenu, mode, dossier vide, symlink, type spécial, changement pendant le scan (stat avant/après, `O_NOFOLLOW`) : refus nommé un par un, réservation **conservée** (`refuse_arbre_change`) pour diagnostic, sortie par abandon explicite au jeton avec motif | modification entre A et B, ajout/suppression/renommage/mode au checkpoint, symlink avant prise (pré-scan : aucune orpheline créée) et entre A et B, changement inattendu au C, arrivé entre C et D, dossier vide après C, changement après D bloquant la libération succès |

Zones gelées explicites et validées : relatives, sans `..`, aucun
composant symlink, pas de recouvrement, jamais la réservation ni les
preuves elles-mêmes — les plans/QA entrent dans le gel en les nommant
comme zone (fixture des tests : `docs-catalogue` + `plans`).

## Tests (preuve, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.gel_reservation_sim.test_gel_reservation_sim
# Ran 20 tests — OK
```

20 tests tmp, horloge injectée (aucune attente réelle de 60 s) :
cycle complet A–D, délai A→B, prise atomique (course 8 threads),
arbre changé ×7 formes, manifeste altéré, expiration orpheline
(jamais auto, décision coordinateur), prolongation avant expiration,
incomplète avec grâce, gardes racine/zones/jeton.

## Non fait / non vérifié

- **Aucun geste réel** : pas de réservation posée dans le dépôt, pas
  de gel réel, pas d'intégration à `docs/progress.md` ni au coordinateur,
  aucun commit/push. L'adoption réelle (domicile de la réservation hors
  zones gelées, durée, délai A→B, qui est « coordinateur », phrase de
  confirmation) est une décision du coordinateur.
- Le gel reste **consultatif** au sens système : un processus qui ignore
  la réservation peut écrire ; la garde réelle est le re-hash à chaque
  manifeste (A/B/C/D + checkpoint + libération), pas un verrou FS.
  Processus écrivains concurrents réels non testés (seule la course de
  prise l'est).
- Exclusions de scan (`__pycache__`, temporaires) : aucune dans le
  prototype, à dessein ; en réel, toute exclusion devra être explicite
  et nommée, sinon le gel refusera sur du bruit de cache.
- Hardlink vers l'extérieur non détecté à la prise (son contenu est
  hashé, donc tout changement ultérieur est détecté) ; ACL/xattrs/
  propriétaire hors manifeste (seul le mode est ancré) ; FS insensible
  à la casse non testé ; horloge système supposée monotone (un recul
  d'horloge prolonge de fait l'expiration).
- Sauvegarde hors VM et restauration : hors périmètre, restent les
  portes du plan de clôture/index.

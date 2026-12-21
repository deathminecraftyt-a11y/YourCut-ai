# Tâche 11d — gitleaks en CI, épinglé, redacted, bloquant (2026-12-21 ~20:07 CET)

Suite de 11c (recommandation : gitleaks en CI avant le premier push public).
Aucun commit, aucun push, aucun run déclenché, aucun outil installé localement.

## Livré
- **Nouveau workflow `.github/workflows/secrets-gitleaks.yml`** (fichier neuf,
  non suivi ; les 5 workflows existants, en cours d'édition par d'autres
  agents, n'ont pas été touchés).
- Déclencheurs : `push` sur `main` et `pull_request`, **sans filtre de
  chemins** (un secret peut être n'importe où, doc comprise) ;
  `workflow_dispatch` ; `schedule` lundi 05:17 UTC.
- Scan de l'arbre à chaque run : `gitleaks dir --redact=100 --exit-code 1
  --no-banner -v .` — findings listés (règle/fichier/ligne), valeurs
  intégralement masquées, code 1 = job rouge, aucun `continue-on-error`.
- Scan de l'historique Git complet en plus sur schedule/dispatch
  (`gitleaks git …`, `fetch-depth: 0` seulement dans ce cas, `!cancelled()`
  pour un verdict complet même si l'arbre est déjà rouge) : tranche le
  « historique ancien non scanné » de 11c.
- `permissions: contents: read`, checkout épinglé par SHA
  (`actions/checkout@11d5960a…`, même pin que les autres workflows maison),
  `persist-credentials: false`, aucun secret/token, aucun artefact uploadé,
  timeout 15 min, concurrency sans annulation sur main (leçon ci-yourcut).

## Choix CLI épinglé plutôt que gitleaks-action
- L'action officielle est sous EULA commerciale (licence requise pour les
  organisations, gratuite pour compte personnel) et ne documente pas de
  `--redact` explicite ; le binaire gitleaks est MIT.
- Épinglage double, vérifié le 2026-12-21 par `git ls-remote` + fichier de
  checksums de la release officielle (lecture seule, rien d'installé) :
  version **8.30.1** (dernier tag `v8.30.1`), archive
  `gitleaks_8.30.1_linux_x64.tar.gz`, **SHA256
  `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb`**
  épinglé dans le workflow et vérifié par `sha256sum -c -` avant extraction ;
  garde supplémentaire : `gitleaks version` doit égaler la version épinglée.
- Syntaxe CLI vérifiée dans le README du tag v8.30.1 (`git`/`dir`,
  `--redact`, `--exit-code`) et allowlist par défaut vérifiée dans
  `config/gitleaks.toml` du tag (`.git` exclu du scan d'arbre).

## Preuves locales (sans installer gitleaks, sans run)
- YAML parsé (PyYAML) : le nouveau workflow + les 5 existants, tous OK.
- Assertions structurelles sur le YAML parsé : triggers exacts, aucun filtre
  `paths`, `permissions` lecture seule, SHA256 au format 64 hex, `uses`
  épinglé par SHA 40 hex, 2× `--redact=100`, 2× `--exit-code 1`,
  `sha256sum -c -` présent, aucun `continue-on-error` dans le job/les steps,
  aucun `secrets.` dans les scripts. → « YAML + assertions OK ».
- `bash -n` sur les 3 scripts `run:` extraits : syntaxe OK.
- `git status` : seul ajout de cette tâche =
  `?? .github/workflows/secrets-gitleaks.yml` (+ ce checkpoint) ; les diffs
  des autres workflows sont ceux des agents parallèles, non touchés.

## Limites / non vérifié
- **Aucun run réel** (interdit dans cette tâche) : premier verdict au premier
  push/PR ou dispatch du coordinateur. Possibles faux positifs sur les
  valeurs de test basse confiance triées en 11c §3 (la config par défaut a
  des stopwords test/example, mais ce n'est pas prouvé sur cet arbre) :
  triage puis, seulement si faux positif confirmé, fingerprint dans
  `.gitleaksignore` justifié — procédure écrite dans l'en-tête du workflow.
- Historique ancien : verdict au premier run schedule/dispatch.
- Les fichiers locaux ignorés (`.tmp-tests/` et ses 14 `.token`, §4 de 11c)
  ne sont pas dans le checkout CI : protection = `.gitignore` 11b, inchangée ;
  commit du `.gitignore` toujours en premier, jamais de `git add -f`.
- Mise à jour gitleaks = changer version + SHA256 ensemble (procédure :
  checksums de la release officielle), jamais `latest`.

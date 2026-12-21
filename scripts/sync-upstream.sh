#!/usr/bin/env bash
# sync-upstream.sh — revue hebdomadaire des upstreams Craft (YourCut).
#
# DRY-RUN UNIQUEMENT, par construction :
#   - aucun fetch/checkout/merge/rebase/cherry-pick, aucun push ;
#   - aucune écriture dans l'arbre de travail ;
#   - le seul accès réseau possible est `git ls-remote <url> HEAD`
#     (lecture de la révision distante, rien n'est téléchargé) ;
#   - il n'existe volontairement AUCUN mode --apply : l'import d'une
#     révision candidate est une opération manuelle, revue et approuvée
#     (voir docs/SYNC-UPSTREAM.md). Jamais d'auto-merge.
#
# Usage :
#   scripts/sync-upstream.sh [--dry-run] [--offline|--online] [--strict]
#                            [--root DIR]
#                            [--catalog-old FICHIER.json
#                             --catalog-new FICHIER.json
#                             [--allowlist FICHIER.json]]
#
# Codes de sortie :
#   0  revue dry-run terminée (des écarts peuvent exiger une revue humaine)
#   2  usage / configuration invalide (UPSTREAM.md, licences, URL…)
#   3  catalogue : exposition interdite détectée (défaut fermé violé)
#   4  catalogue : commande allowlistée supprimée ou modifiée
#   5  --strict : écart upstream ou diff catalogue non vide
set -u
set -o pipefail

ENGINES=(filmcraft effectcraft soundcraft)
ONLINE=1
STRICT=0
ROOT=""
CATALOG_OLD=""
CATALOG_NEW=""
ALLOWLIST=""

usage() {
  cat <<'EOF'
Usage : sync-upstream.sh [--dry-run] [--offline|--online] [--strict]
                         [--root DIR]
                         [--catalog-old F.json --catalog-new F.json
                          [--allowlist F.json]]

Dry-run uniquement : lit les révisions épinglées dans craft/*/UPSTREAM.md,
compare (en ligne, sauf --offline) au HEAD distant via git ls-remote,
vérifie licences/notices et l'absence des marques, et diffère deux
catalogues de commandes JSON en appliquant le défaut fermé.
Aucun fetch, aucun merge, aucune écriture. Voir docs/SYNC-UPSTREAM.md.
EOF
}

die_usage() { printf 'sync-upstream: %s\n' "$1" >&2; usage >&2; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) ;;                       # mode unique, accepté explicitement
    --offline) ONLINE=0 ;;
    --online)  ONLINE=1 ;;
    --strict)  STRICT=1 ;;
    --root)        [ $# -ge 2 ] || die_usage "--root exige un dossier"; ROOT="$2"; shift ;;
    --catalog-old) [ $# -ge 2 ] || die_usage "--catalog-old exige un fichier"; CATALOG_OLD="$2"; shift ;;
    --catalog-new) [ $# -ge 2 ] || die_usage "--catalog-new exige un fichier"; CATALOG_NEW="$2"; shift ;;
    --allowlist)   [ $# -ge 2 ] || die_usage "--allowlist exige un fichier"; ALLOWLIST="$2"; shift ;;
    -h|--help) usage; exit 0 ;;
    --apply|--merge|--fetch|--push|--checkout|--rebase)
      printf "sync-upstream: %s refusé — jamais d'auto-merge ni d'import automatique.\n" "$1" >&2
      printf 'Procédure manuelle revue et approuvée : docs/SYNC-UPSTREAM.md\n' >&2
      exit 2 ;;
    *) die_usage "option inconnue : $1" ;;
  esac
  shift
done

if [ -z "$ROOT" ]; then
  SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit 2
  ROOT="$(dirname -- "$SCRIPT_DIR")"
fi
[ -d "$ROOT/craft" ] || { printf 'sync-upstream: %s/craft introuvable\n' "$ROOT" >&2; exit 2; }

if { [ -n "$CATALOG_OLD" ] && [ -z "$CATALOG_NEW" ]; } || \
   { [ -z "$CATALOG_OLD" ] && [ -n "$CATALOG_NEW" ]; }; then
  die_usage "--catalog-old et --catalog-new vont ensemble"
fi
if [ -n "$ALLOWLIST" ] && [ -z "$CATALOG_OLD" ]; then
  die_usage "--allowlist exige le diff de catalogues"
fi

errors=0
drift=0
printf '== Sync upstream Craft — DRY-RUN (aucune modification, aucun merge) ==\n'
printf 'Racine : %s\n\n' "$ROOT"

for engine in "${ENGINES[@]}"; do
  dir="$ROOT/craft/$engine"
  upstream="$dir/UPSTREAM.md"
  printf -- '-- %s --\n' "$engine"
  if [ ! -f "$upstream" ]; then
    printf '  ERREUR : craft/%s/UPSTREAM.md absent\n' "$engine"; errors=$((errors+1)); continue
  fi
  pinned="$(grep -Eo '[0-9a-f]{40}' "$upstream" | head -n 1 || true)"
  url="$(grep -Eo 'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+' "$upstream" | head -n 1 || true)"
  if [ -z "$pinned" ]; then
    printf '  ERREUR : aucune révision épinglée (40 hex) dans UPSTREAM.md\n'; errors=$((errors+1))
  else
    printf '  révision épinglée testée : %s\n' "$pinned"
  fi
  printf '  dépôt amont              : %s\n' "${url:-<absent>}"

  # Licences/notices conservées, marques absentes (Apache-2.0 §4, NOTICE).
  for f in LICENSE-APACHE LICENSE-MIT NOTICE ATTRIBUTION.md; do
    if [ ! -f "$dir/$f" ]; then
      printf '  ERREUR : craft/%s/%s absent\n' "$engine" "$f"; errors=$((errors+1))
    fi
  done
  if [ -e "$dir/docs/brand" ]; then
    printf '  ERREUR : craft/%s/docs/brand présent (marques ArtCraft à retirer)\n' "$engine"
    errors=$((errors+1))
  fi

  if [ "$ONLINE" -eq 0 ]; then
    printf '  distant                  : non interrogé (--offline)\n'
  elif [ -z "$url" ]; then
    printf '  ERREUR : URL amont absente, ls-remote impossible\n'; errors=$((errors+1))
  elif ! printf '%s' "$url" | grep -Eq "^https://github\.com/storytold/${engine}(\.git)?$"; then
    # Ne jamais suivre une URL arbitraire lue dans un fichier.
    printf '  ERREUR : URL amont inattendue, ls-remote refusé : %s\n' "$url"; errors=$((errors+1))
  else
    remote_head=""
    if command -v timeout >/dev/null 2>&1; then
      remote_head="$(GIT_TERMINAL_PROMPT=0 timeout 20 git ls-remote "$url" HEAD 2>/dev/null | awk '{print $1}' || true)"
    else
      remote_head="$(GIT_TERMINAL_PROMPT=0 git ls-remote "$url" HEAD 2>/dev/null | awk '{print $1}' || true)"
    fi
    if [ -z "$remote_head" ]; then
      printf '  distant                  : INJOIGNABLE (réseau ?) — revue à refaire, rien conclu\n'
      drift=1
    elif [ "$remote_head" = "$pinned" ]; then
      printf '  distant (HEAD)           : %s — à jour, rien à importer\n' "$remote_head"
    else
      printf '  distant (HEAD)           : %s — ÉCART, revue humaine requise\n' "$remote_head"
      printf '                             (candidate à épingler et tester, jamais fusionnée telle quelle)\n'
      drift=1
    fi
  fi
  printf '\n'
done

# --- Diff du catalogue de commandes (défaut fermé) -------------------------
catalog_rc=0
catalog_diff=0
if [ -n "$CATALOG_OLD" ]; then
  printf '== Diff catalogue de commandes (défaut fermé) ==\n'
  command -v python3 >/dev/null 2>&1 || { printf 'sync-upstream: python3 requis pour le diff catalogue\n' >&2; exit 2; }
  python3 - "$CATALOG_OLD" "$CATALOG_NEW" "$ALLOWLIST" <<'PY'
import json, re, sys

old_path, new_path, allowlist_path = sys.argv[1], sys.argv[2], sys.argv[3]

def load_catalog(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    commands = data.get("commands") if isinstance(data, dict) else data
    if not isinstance(commands, list):
        raise SystemExit(f"sync-upstream: catalogue invalide (pas de liste commands) : {path}")
    out = {}
    for entry in commands:
        key = f"{entry.get('engine','')}:{entry.get('id','')}"
        if key in out:
            raise SystemExit(f"sync-upstream: commande en double : {key}")
        out[key] = entry
    return out

try:
    old, new = load_catalog(old_path), load_catalog(new_path)
except (OSError, ValueError) as exc:
    print(f"sync-upstream: catalogue illisible : {exc}", file=sys.stderr)
    sys.exit(2)

added = sorted(set(new) - set(old))
removed = sorted(set(old) - set(new))
changed = sorted(k for k in set(old) & set(new) if old[k] != new[k])

EXPOSED = {"read", "write", "garde"}
FORBIDDEN_FIRST = {"ui", "script", "scripts", "extendscript",
                   "prefs", "preferences", "shortcuts", "plugin", "plugins"}

def niveau0(command_id):
    segs = [s for s in re.split(r"[._\-]+", command_id.lower()) if s]
    return bool(segs) and (segs[0] in FORBIDDEN_FIRST
                           or command_id.lower() in
                           {"command_run", "command_batch", "command.run",
                            "command.batch", "engine.execute"})

print(f"  ajoutées   : {len(added)}")
for key in added:
    cls = str(new[key].get("classification", "interne"))
    print(f"    + {key} [{cls}]")
print(f"  supprimées : {len(removed)}")
for key in removed:
    print(f"    - {key} [{old[key].get('classification','?')}]")
print(f"  modifiées  : {len(changed)}")
for key in changed:
    fields = sorted(f for f in set(old[key]) | set(new[key])
                    if old[key].get(f) != new[key].get(f))
    print(f"    ~ {key} ({', '.join(fields)})")

# Défaut fermé : une commande nouvelle n'est JAMAIS exposable d'emblée,
# et une commande niveau 0 n'est jamais exposée, sync ou pas.
violations = []
for key in added:
    cls = str(new[key].get("classification", "interne"))
    if cls in EXPOSED:
        violations.append(f"{key} nouvelle mais classée {cls} (défaut fermé violé)")
for key, entry in new.items():
    cls = str(entry.get("classification", "interne"))
    if cls in EXPOSED and niveau0(str(entry.get("id", ""))):
        violations.append(f"{key} niveau 0 mais classée {cls} (jamais exposée)")
if violations:
    print("  BLOCAGE défaut fermé :", file=sys.stderr)
    for v in violations:
        print(f"    ! {v}", file=sys.stderr)
    sys.exit(3)

if allowlist_path:
    try:
        with open(allowlist_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"sync-upstream: allowlist illisible : {exc}", file=sys.stderr)
        sys.exit(2)
    entries = data.get("entries", []) if isinstance(data, dict) else data
    allowed = {f"{e.get('engine','')}:{e.get('id') or e.get('command_id','')}"
               for e in entries if isinstance(e, dict)}
    impact = sorted((set(removed) | set(changed)) & allowed)
    if impact:
        print("  BLOCAGE allowlist : commandes exposées supprimées/modifiées, "
              "revue des outils sémantiques requise :", file=sys.stderr)
        for key in impact:
            print(f"    ! {key}", file=sys.stderr)
        sys.exit(4)
    print(f"  allowlist  : {len(allowed)} entrées, aucune supprimée/modifiée")

if added:
    print("  Rappel : les ajoutées restent internes/interdites ; toute "
          "exposition = classification curatée + allowlist exacte, "
          "dans un changement séparé de la sync.")
sys.exit(10 if (added or removed or changed) else 0)
PY
  catalog_rc=$?
  case "$catalog_rc" in
    0)  printf '  catalogue inchangé.\n' ;;
    10) catalog_diff=1; catalog_rc=0 ;;
    *)  printf "\nRésultat : BLOCAGE catalogue (code %s) — sync interdite en l'état.\n" "$catalog_rc" >&2
        exit "$catalog_rc" ;;
  esac
  printf '\n'
fi

printf '== Suite (manuelle, docs/SYNC-UPSTREAM.md) ==\n'
printf '  1. Épingler une révision candidate par moteur, la tester isolément.\n'
printf '  2. Diff épinglée..candidate relu (code, licences, deps, workflows, marques).\n'
printf '  3. Régénérer le catalogue, diff ci-dessus relu, défaut fermé intact.\n'
printf '  4. Import manuel sur branche dédiée, un moteur à la fois, tests verts.\n'
printf '  5. Merge seulement après approbation humaine explicite. Jamais auto.\n'

if [ "$errors" -ne 0 ]; then
  printf '\nRésultat : %s erreur(s) de configuration — corriger avant toute sync.\n' "$errors" >&2
  exit 2
fi
if [ "$STRICT" -eq 1 ] && { [ "$drift" -ne 0 ] || [ "$catalog_diff" -ne 0 ]; }; then
  printf '\nRésultat (--strict) : écart upstream ou diff catalogue à revoir.\n' >&2
  exit 5
fi
printf '\nRésultat : dry-run terminé, arbre inchangé.\n'
exit 0

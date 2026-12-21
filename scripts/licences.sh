#!/usr/bin/env bash
# Licences tierces YourCut — inventaire + contrôle cargo-deny des 3 apps Craft.
#
# Usage :
#   scripts/licences.sh                  régénère THIRD-PARTY.md PUIS lance
#                                        `cargo deny check licenses sources`
#                                        dans chaque app (craft/*/deny.toml).
#                                        Échoue (code 2) si cargo/cargo-deny
#                                        est absent : un inventaire seul ne
#                                        prouve aucune licence.
#   scripts/licences.sh --inventory-only régénère seulement THIRD-PARTY.md
#                                        depuis les Cargo.lock (noms,
#                                        versions, sources — Cargo.lock ne
#                                        contient PAS les licences).
#   scripts/licences.sh --check          contrôle cargo-deny seul, sans
#                                        régénérer l'inventaire.
#
# Installation de l'outil (jamais automatique ici) :
#   cargo install cargo-deny --locked
set -euo pipefail
cd "$(dirname "$0")/.."

mode="all"
case "${1:-}" in
  "") mode="all" ;;
  --inventory-only) mode="inventory" ;;
  --check) mode="check" ;;
  -h|--help)
    sed -n '2,20p' "$0"
    exit 0
    ;;
  *)
    echo "licences.sh: option inconnue: $1 (voir --help)" >&2
    exit 64
    ;;
esac

if [ "$mode" != "check" ]; then
  python3 - <<'PY'
import collections
import datetime
import pathlib
import tomllib

APPS = [
    ("filmcraft", "FilmCraft"),
    ("effectcraft", "EffectCraft"),
    ("soundcraft", "SoundCraft"),
]

def source_label(source):
    if source.startswith("registry+"):
        return "crates.io"
    if source.startswith("git+"):
        rest = source[4:]
        repo, _, query = rest.partition("?")
        rev = ""
        for part in query.split("&"):
            if part.startswith("rev="):
                rev = part[4:]
        if not rev and "#" in query:
            rev = query.rsplit("#", 1)[1]
        return f"git {repo}@{rev[:12]}" if rev else f"git {repo}"
    return source

today = datetime.date.today().isoformat()
lines = []
add = lines.append

add("# THIRD-PARTY — dépendances tierces de YourCut AI by Quantum")
add("")
add(f"Inventaire généré le {today} par `scripts/licences.sh --inventory-only`")
add("depuis les `Cargo.lock` des 3 apps (`craft/filmcraft`,")
add("`craft/effectcraft`, `craft/soundcraft`). **Ne pas éditer à la main** :")
add("régénérer avec le script.")
add("")
add("## Ce que ce fichier prouve — et ne prouve pas")
add("")
add("- `Cargo.lock` contient les **noms, versions et sources** des paquets,")
add("  mais **pas leurs licences**. Cet inventaire ne prouve donc pas qu'une")
add("  dépendance est permissive, ni qu'elle est compatible avec la licence")
add("  YourCut.")
add("- La preuve licence, c'est `cargo deny check licenses sources` avec le")
add("  `deny.toml` de chaque app (allow-list permissive, copyleft refusé,")
add("  sources limitées à crates.io et aux dépôts git épinglés listés),")
add("  lancé par `scripts/licences.sh` en mode complet. Tant qu'une")
add("  exécution complète n'a pas réussi sur les 3 apps, l'état honnête est")
add("  « licences transitives **non vérifiées paquet par paquet** ».")
add("- Le lock couvre **toutes les cibles et features** (desktop, web/WASM,")
add("  dev, build) : c'est un sur-ensemble de ce qui finit dans un binaire")
add("  donné, pas la liste exacte d'un paquet de release.")
add("- Un même nom peut apparaître en plusieurs versions : chaque ligne du")
add("  lock est listée, doublons compris.")
add("- Les crates du workspace local (sans `source` dans le lock) sont")
add("  exclues des tableaux : code Craft repris sous MIT OU Apache-2.0")
add("  (voir `LICENSES/README.md`, `NOTICE`) et code YourCut sous `LICENSE`.")
add("- Exceptions connues, **non permissives** : quelques crates MPL-2.0")
add("  (copyleft faible au niveau fichier : `symphonia*`, `option-ext`,")
add("  `webpki-roots`, `webpki-root-certs` — ces deux dernières aussi en")
add("  CDLA-Permissive-2.0 selon la version) sont tolérées nommément dans les")
add("  `deny.toml`, jamais dans l'allow-list globale. Toute autre licence")
add("  copyleft (GPL, AGPL, LGPL…) ou inconnue fait échouer le contrôle.")
add("  Ces exceptions sont à revalider avant la première release publique")
add("  (avec la relecture juriste déjà prévue dans `LICENSES/README.md`).")
add("- Hors Cargo.lock, donc hors tableaux ci-dessous : les polices OFL-1.1")
add("  et les polices embarquées egui (notices dans `LICENSES/` et")
add("  `craft/*/NOTICE`), le portage SAM 2 Apache-2.0")
add("  (`LICENSES/craft/effectcraft-sam2-NOTICE.txt`, poids de modèle non")
add("  inclus), et les moteurs externes appelés en processus séparés")
add("  (Blender, Natron, Ardour, OBS, FFmpeg, MLT, Kdenlive, Whisper…), qui")
add("  gardent leurs propres licences : leurs versions exactes et licences")
add("  devront être épinglées ici avant toute release qui les embarque.")
add("- Avant chaque release : `scripts/licences.sh` vert sur les 3 apps,")
add("  notices/attributions embarquées dans les paquets, et ce fichier")
add("  régénéré. Un inventaire à jour sans contrôle vert ne suffit pas.")
add("")

summaries = []
tables = []
for slug, display in APPS:
    lock_path = pathlib.Path("craft") / slug / "Cargo.lock"
    with lock_path.open("rb") as fh:
        packages = tomllib.load(fh)["package"]
    external = [p for p in packages if p.get("source")]
    local = [p for p in packages if not p.get("source")]
    by_source = collections.Counter(source_label(p["source"]) for p in external)
    summaries.append((display, slug, len(packages), len(external), len(local), by_source))
    rows = sorted(
        external,
        key=lambda p: (p["name"].lower(), p["version"], source_label(p["source"])),
    )
    tables.append((display, slug, rows))

add("## Résumé par app")
add("")
add("| App | Paquets au lock | Externes listés | Workspace local (exclus) | Sources externes |")
add("|---|---:|---:|---:|---|")
for display, slug, total, ext, loc, by_source in summaries:
    sources = "; ".join(f"{label} : {n}" for label, n in sorted(by_source.items()))
    add(f"| {display} (`craft/{slug}`) | {total} | {ext} | {loc} | {sources} |")
add("")

for display, slug, rows in tables:
    add(f"## {display} — `craft/{slug}/Cargo.lock` ({len(rows)} paquets externes)")
    add("")
    add("| Paquet | Version | Source |")
    add("|---|---|---|")
    for p in rows:
        add(f"| {p['name']} | {p['version']} | {source_label(p['source'])} |")
    add("")

pathlib.Path("THIRD-PARTY.md").write_text("\n".join(lines), encoding="utf-8")
total_ext = sum(len(rows) for _, _, rows in tables)
print(f"THIRD-PARTY.md régénéré : {total_ext} lignes externes "
      f"({', '.join(f'{d} {len(r)}' for d, _, r in tables)}).")
print("Rappel : inventaire noms/versions/sources seulement — aucune licence prouvée.")
PY
fi

if [ "$mode" = "inventory" ]; then
  exit 0
fi

if ! command -v cargo >/dev/null 2>&1 || ! cargo deny --version >/dev/null 2>&1; then
  echo "licences.sh: cargo et/ou cargo-deny introuvable — contrôle licences NON effectué." >&2
  echo "Installer puis relancer : cargo install cargo-deny --locked && scripts/licences.sh" >&2
  exit 2
fi

status=0
for app in filmcraft effectcraft soundcraft; do
  echo "== cargo deny check licenses sources — craft/$app"
  if ! (cd "craft/$app" && cargo deny check licenses sources); then
    echo "licences.sh: ÉCHEC cargo-deny pour craft/$app" >&2
    status=1
  fi
done

if [ "$status" -ne 0 ]; then
  echo "licences.sh: au moins une app refuse le contrôle — corriger la dépendance" >&2
  echo "ou ajouter une exception nommée et justifiée dans son deny.toml." >&2
  exit "$status"
fi

echo "licences.sh: cargo-deny vert (licenses + sources) sur les 3 apps."

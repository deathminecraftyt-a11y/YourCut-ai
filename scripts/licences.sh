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
    awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "$0"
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
add("  exclues des tableaux : licence composite Cargo")
add("  `LicenseRef-YourCut-Permanent-No-Sale AND (MIT OR Apache-2.0)`")
add("  (matériel YourCut sous `LICENSE`, vente interdite ; portions Craft")
add("  d'origine MIT OU Apache-2.0, voir `LICENSES/README.md`, `NOTICE`),")
add("  `publish = false` partout : aucun crate sur crates.io.")
add("- Exceptions connues, **non permissives** : quelques crates MPL-2.0")
add("  (copyleft faible au niveau fichier : `symphonia*`, `option-ext`, et")
add("  `colored` 2.2.0 dans SoundCraft) et les racines TLS Mozilla")
add("  `webpki-roots` / `webpki-root-certs` en CDLA-Permissive-2.0 seul")
add("  (pas MPL-2.0 aux versions du lock, vérifié le 2026-12-22) sont")
add("  tolérées nommément dans les `deny.toml`, jamais dans l'allow-list")
add("  globale. Textes copiés dans `LICENSES/transitives/` (MPL-2.0")
add("  symphonia/option-ext/colored, CDLA webpki, forks git épinglés")
add("  egui/cpal/winit/craft-ai-integrations/winprint et polices egui).")
add("  Réserves : `webpki-root-certs` 1.0.11 (EffectCraft/SoundCraft)")
add("  n'est pas dans le cache cargo local, son texte n'est pas vérifié")
add("  par checksum ici ; les crates `symphonia*` 0.5.5 ne livrent aucun")
add("  fichier LICENSE, le texte MPL copié depuis 0.6.1 sert pour elles.")
add("  Toute autre licence")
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
add("- Ce fichier est un inventaire, pas les textes de licence des crates")
add("  transitives : les notices par paquet (copyright + texte, type")
add("  `cargo about`) restent à générer et embarquer avant une release")
add("  binaire publique. Ne pas présenter cet inventaire comme cette preuve.")
add("")
add("## Embarquement dans les installeurs (tous OS)")
add("")
add("Le bundle licence complet est `LICENSE` + `NOTICE` + `THIRD-PARTY.md`")
add("+ `LICENSES/` (arbre entier). Chaque canal doit l'installer lisible")
add("hors-ligne après installation ; `packaging/validate.py` refuse un")
add("script d'installeur qui ne le mentionne pas.")
add("")
add("| Canal | Emplacement installé | Script / manifeste |")
add("|---|---|---|")
add("| Linux tarball | `share/doc/yourcut/` | `scripts/stage-linux-tarball.sh` |")
add("| Linux Flatpak | `/app/share/doc/yourcut/` | `packaging/flatpak/*.yml` |")
add("| Linux deb/rpm (nfpm) | `/usr/share/doc/yourcut/` (stage à prouver) | `packaging/linux/nfpm.yaml` |")
add("| macOS .app/DMG | `YourCut.app/Contents/Resources/` | `packaging/macos/build-dmg.sh` |")
add("| Windows MSI | dossier d'installation (+ `LICENSES/`) | `packaging/windows/build-installer.ps1` |")
add("")
add("Présence dans le script ne prouve pas présence dans l'artefact :")
add("chaque release doit lister le contenu réel de l'artefact publié.")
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

# --- Hors Cargo.lock : Python, polices, moteurs ---------------------------
add("## Python — sous-titres (`yourcut/captions/requirements-lock.txt`)")
add("")
add("Paquets épinglés pour l'environnement sous-titres installé par")
add("l'utilisateur. Ils ne sont **pas embarqués** par les scripts")
add("d'installeur actuels et leurs licences ne sont **pas vérifiées** ici :")
add("noms/versions seulement, comme pour Rust. Attention particulière :")
add("`av` (PyAV) embarque des bibliothèques FFmpeg dont la licence dépend")
add("du build de la wheel (LGPL ou GPL) — décision explicite requise avant")
add("de bundler cet environnement dans un installeur. Même règle pour tout")
add("autre environnement Python (scènes, voix) : inventaire + notices avant")
add("embarquement, jamais après.")
add("")
lock = pathlib.Path("yourcut/captions/requirements-lock.txt")
rows = []
if lock.is_file():
    for raw in lock.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if raw and not raw.startswith("#") and "==" in raw:
            name, _, version = raw.partition("==")
            rows.append((name.strip(), version.strip()))
if rows:
    add("| Paquet | Version |")
    add("|---|---|")
    for name, version in sorted(rows, key=lambda r: r[0].lower()):
        add(f"| {name} | {version} |")
else:
    add("Aucun paquet épinglé trouvé (fichier absent ou vide) : à vérifier.")
add("")
add("## Polices (OFL-1.1)")
add("")
add("Textes complets dans `LICENSES/OFL-*.txt`, embarqués avec le bundle")
add("licence ci-dessus ; ne pas vendre les polices seules, respecter les")
add("noms réservés indiqués dans chaque texte :")
add("")
fonts = sorted(pathlib.Path("LICENSES").glob("OFL-*.txt"))
for f in fonts:
    add(f"- `LICENSES/{f.name}`")
if not fonts:
    add("- aucun texte OFL trouvé : écart à corriger avant release.")
add("Les polices embarquées par egui relèvent des notices amont")
add("(`LICENSES/craft/*-NOTICE.txt`) ; leur révision épinglée doit être")
add("revérifiée à chaque sync amont.")
add("")
add("## Moteurs externes — processus séparés, non embarqués")
add("")
add("FFmpeg, MLT/Kdenlive, Blender, Natron, Ardour, OBS, Whisper et")
add("équivalents sont appelés en processus séparés, sans code copié ni")
add("liaison dans le binaire YourCut, et ne sont pas embarqués par les")
add("installeurs actuels. Chacun garde sa licence. Toute release qui en")
add("embarque un doit épingler ici sa version exacte, sa licence et ses")
add("notices avant publication.")
add("")
add("## Modèles IA — téléchargeables, jamais embarqués")
add("")
add("Aucun poids de modèle n'est embarqué dans les installeurs actuels")
add("ni versionné dans le dépôt. Les modèles ci-dessous sont obtenus")
add("par téléchargement explicite de l'utilisateur, par fichier fourni")
add("par l'utilisateur, ou restent fournis par l'utilisateur ; chacun")
add("garde sa licence. Détail épinglé (taille, SHA-256, source) :")
add("`docs/licence/modeles.md` et les registres cités. Le portage de")
add("code SAM 2 (Apache-2.0) est notifié dans")
add("`LICENSES/craft/effectcraft-sam2-NOTICE.txt`, poids non inclus.")
add("")
add("| Modèle | App / régime | Licence déclarée | Notice |")
add("|---|---|---|---|")
add("| MobileSAM (`mobile_sam.pt`) | EffectCraft, téléchargement app | Apache-2.0 | `craft/effectcraft/ATTRIBUTION.md` + `<fichier>.NOTICE.txt` à l'installation |")
add("| SAM 2.1 Tiny/Small/Base+/Large | EffectCraft, fichier fourni par l'utilisateur (SHA-256 vérifié) | Apache-2.0 (Meta AI) | idem |")
add("| MediaPipe Face Landmarker (BlazeFace + Face Mesh V2) | EffectCraft, téléchargement app | Apache-2.0 (Google LLC, model cards) | idem |")
add("| Whisper tiny/base/small | FilmCraft, téléchargement après confirmation | MIT (poids OpenAI), conversion HF étiquetée Apache-2.0 | `craft/filmcraft/ATTRIBUTION.md` |")
add("| Kokoro-82M + 9 voix, CMUdict | FilmCraft, téléchargement après confirmation | Apache-2.0 déclaré (pas de LICENSE amont), CMUdict BSD-style (texte à reproduire) | idem |")
add("| Kokoro ONNX, Pocket TTS | YourCut voix, poids fournis par l'utilisateur | licence amont de l'utilisateur (à nommer : licence/source/version) | `yourcut/engines/voice/catalog.py` |")
add("| faster-whisper `small`, Silero VAD v6 | YourCut captions, téléchargement au premier usage | MIT déclaré (poids Whisper), Silero à vérifier sur texte amont | inventaire Python ci-dessus |")
add("| MI-GAN 512 Places2 ONNX | YourCut reframe, téléchargement explicite | MIT (code et poids) ; réserve Places2 à trancher | `yourcut/reframe/LICENSE-MIGAN.txt` |")
add("")
add("Tout modèle téléchargé ou bundlé plus tard exige licence, taille")
add("et empreinte épinglées ici avant distribution.")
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

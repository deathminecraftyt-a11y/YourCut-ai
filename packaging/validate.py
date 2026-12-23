#!/usr/bin/env python3
"""Validate YourCut packaging: identity, no upstream brands, cross-file
consistency (desktop/MIME/AppStream/Flatpak/nfpm/WiX/plist), staging scripts.

Internal CI binary names (ci_binary in identity.json) and legacy project
extensions are import/build compatibility, not branding: they are scrubbed
before the banned-brand scan, and must never appear as visible names.
Legal attribution lives in LICENSE/NOTICE/LICENSES, outside this scan.
"""
import configparser, json, os, plistlib, re, subprocess, sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent          # packaging/
REPO = ROOT.parent
SCRIPTS = REPO / "scripts"
BANNED = re.compile(r"filmcraft|effectcraft|soundcraft|artcraft|storyteller|getartcraft|learning machines", re.I)
errors = []
def err(msg): errors.append(msg)

identity = json.loads((ROOT / "identity.json").read_text())
app_id = identity["app_id"]
modules = identity["modules"]
mime_types = identity["mime_types"]

# --- Identity schema ---------------------------------------------------------
for key in ["product", "publisher", "creator", "homepage", "license", "icon",
            "windows_upgrade_code"]:
    if not identity.get(key):
        err(f"identity.json sans {key}")
if identity.get("product") != "YourCut AI by Quantum":
    err("identity product != YourCut AI by Quantum")
if not identity.get("homepage", "").startswith("https://"):
    err("identity homepage non https")
icon_path = REPO / identity.get("icon", "")
if not icon_path.is_file() or "<svg" not in icon_path.read_text(errors="ignore"):
    err(f"icône identity introuvable ou non-SVG: {identity.get('icon')}")
for size in (48, 128, 256, 512):
    png = REPO / f"assets/logo/yourcut-logo-{size}.png"
    if not png.is_file() or png.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        err(f"icône PNG {size} absente ou invalide")
# ICO Windows : 9 tailles (16..256), entrées PNG aux dimensions annoncées ;
# l'installeur WiX doit l'utiliser, pas le favicon 16/32/48.
ico = REPO / "assets/logo/yourcut.ico"
if not ico.is_file():
    err("assets/logo/yourcut.ico absent (9 tailles Windows attendues)")
else:
    import struct as _struct
    data = ico.read_bytes()
    reserved, kind, count = _struct.unpack("<HHH", data[:6])
    sizes = []
    for i in range(count):
        w, h, _cc, _r, _planes, bpp, length, offset = _struct.unpack(
            "<BBBBHHII", data[6 + i * 16:22 + i * 16])
        entry = data[offset:offset + length]
        ihdr = _struct.unpack(">II", entry[16:24]) \
            if entry[:8] == b"\x89PNG\r\n\x1a\n" else (0, 0)
        sizes.append(w or 256)
        if (h or 256) != (w or 256) or bpp != 32 or ihdr != (w or 256, w or 256):
            err(f"yourcut.ico entrée {w or 256} incohérente (bpp/IHDR)")
    if reserved != 0 or kind != 1 or sizes != [16, 20, 24, 32, 40, 48, 64, 128, 256]:
        err(f"yourcut.ico: 9 tailles 16/20/24/32/40/48/64/128/256 attendues, {sizes}")
win = (ROOT / "windows/build-installer.ps1").read_text(errors="ignore")
if "assets\\logo\\yourcut.ico" not in win:
    err("build-installer.ps1 ne référence pas assets/logo/yourcut.ico")
# macOS : marge 10 % via pad_icon.py avant iconutil (grille Dock).
mac = (ROOT / "macos/build-dmg.sh").read_text(errors="ignore")
if "pad_icon.py" not in mac or "--margin 0.10" not in mac:
    err("build-dmg.sh sans marge macOS 10 % (pad_icon.py --margin 0.10)")
if not (ROOT / "macos/pad_icon.py").is_file():
    err("packaging/macos/pad_icon.py absent")
for rel in ["LICENSE", "NOTICE", "THIRD-PARTY.md", "LICENSES/Apache-2.0.txt"]:
    p = REPO / rel
    if not p.is_file() or not p.read_text(errors="ignore").strip():
        err(f"{rel} manquant ou vide (requis dans tout tarball)")

binaries = [m["binary"] for m in modules]
if len(set(binaries)) != len(binaries) or len(modules) != 3:
    err("modules: 3 binaires visibles uniques attendus")
mime_globs = {m["glob"] for m in mime_types}
if len({m["type"] for m in mime_types}) != len(mime_types) or len(mime_globs) != len(mime_types):
    err("mime_types: types/globs en double")
for m in modules:
    if not m["app_id"].startswith(app_id + "."):
        err(f"module app_id hors préfixe: {m['app_id']}")
    if not re.fullmatch(r"yourcut-[a-z]+", m["binary"]):
        err(f"binaire visible hors convention yourcut-*: {m['binary']}")
    if m["cli"] != m["binary"] + "-cli":
        err(f"cli incohérent pour {m['binary']}")
    if not m.get("ci_binary") or m["ci_binary"] == m["binary"] or BANNED.search(m["binary"]):
        err(f"ci_binary manquant ou confondu avec le nom visible: {m['binary']}")
    if m["project_glob"] not in mime_globs:
        err(f"project_glob sans MIME: {m['project_glob']}")
if len({m["ci_binary"] for m in modules}) != len(modules):
    err("ci_binary en double")

# --- Banned upstream brands in packaging/ + scripts/ (scrubbed internals) ---
scrub = [r"\*\.(fcproj|ecproj|scraft)\b", r'"fcproj"']
for m in modules:
    scrub.append(r"(?i:\b" + re.escape(m["ci_binary"]) + r"(-cli)?\b)")
scrub.append(r"ArtCraft")  # mention de contrôle, jamais visible produit
SCRUB = re.compile("|".join(scrub))
# __pycache__/.pyc exclus : le bytecode de validate.py contient la liste
# BANNED elle-même ; un simple py_compile/import ne doit pas faire échouer
# la validation (ni le staging qui l'appelle).
scan = [p for p in sorted(ROOT.rglob("*"))
        if p.is_file() and p.name != "validate.py"
        and "__pycache__" not in p.parts and p.suffix not in {".pyc", ".pyo"}]
scan += sorted(SCRIPTS.glob("*.sh")) if SCRIPTS.is_dir() else []
for path in scan:
    if path.suffix in {".png", ".ico", ".icns", ".pyc", ".pyo"}:
        continue
    text = SCRUB.sub("", path.read_text(errors="ignore"))
    if BANNED.search(text):
        err(f"marque amont dans {path.relative_to(REPO)}")

# --- Linux desktop / MIME / AppStream ---------------------------------------
linux = ROOT / "linux"
cp = configparser.ConfigParser(interpolation=None)
cp.optionxform = str
try:
    cp.read_string((linux / f"{app_id}.desktop").read_text())
    de = cp["Desktop Entry"]
    if de.get("Type") != "Application" or de.get("Name") != identity["product"]:
        err("desktop Type/Name incohérents")
    if de.get("Exec", "").split()[0] not in binaries:
        err("desktop Exec hors binaires visibles")
    if de.get("TryExec") not in binaries or de.get("Icon") != app_id:
        err("desktop TryExec/Icon incohérents")
    if "AudioVideo" not in de.get("Categories", ""):
        err("desktop sans catégorie AudioVideo")
    if mime_types[0]["type"] not in de.get("MimeType", ""):
        err("desktop sans MIME projet principal")
except Exception as e:
    err(f"desktop illisible: {e}")

NS = {"mime": "http://www.freedesktop.org/standards/shared-mime-info"}
try:
    mime_root = ET.parse(linux / f"{app_id}.mime.xml").getroot()
    found = {}
    for mt in mime_root.findall("mime:mime-type", NS):
        found[mt.get("type")] = {g.get("pattern") for g in mt.findall("mime:glob", NS)}
    for m in mime_types:
        if m["glob"] not in found.get(m["type"], set()):
            err(f"MIME {m['type']} sans glob {m['glob']}")
    legacy = set(identity["legacy_project_globs_import_only"])
    if not legacy <= set().union(*found.values()):
        err("MIME: globs legacy import-only absents")
except Exception as e:
    err(f"MIME XML invalide: {e}")

try:
    meta = ET.parse(linux / f"{app_id}.metainfo.xml.in").getroot()
    text = lambda tag: (meta.findtext(tag) or "").strip()
    if text("id") != app_id or text("name") != identity["product"]:
        err("metainfo id/name incohérents")
    if text("project_license") != identity["license"]:
        err("metainfo project_license != identity license")
    if text("launchable") != f"{app_id}.desktop":
        err("metainfo launchable incohérent")
    provides = {b.text for b in meta.findall("./provides/binary")}
    # CLI = helpers privés hors PATH: jamais annoncés dans provides/binary.
    if provides != set(binaries):
        err(f"metainfo provides/binary != 3 GUI (CLI helper privé hors PATH): {sorted(provides)}")
    if identity["homepage"] not in {u.text for u in meta.findall("url")}:
        err("metainfo sans homepage identity")
    mediatypes = {b.text for b in meta.findall("./provides/mediatype")}
    if mediatypes != {m["type"] for m in mime_types}:
        err("metainfo provides/mediatype != MIME identity")
    summary = text("summary")
    description = " ".join("".join(d.itertext()) for d in meta.findall("description"))
    if "alpha" not in summary.lower() or "complet" in summary.lower():
        err("metainfo summary doit dire alpha, jamais complet")
    for needle in ["alpha", "vente du logiciel est interdite",
                   "Based on YourCut AI by Quantum, created by Nlox",
                   "aucun filigrane"]:
        if needle not in description:
            err(f"metainfo description sans: {needle}")
    if identity["creator"] not in (meta.findtext("./developer/name") or ""):
        err("metainfo developer sans le créateur identity")
    rating = meta.find("content_rating")
    if rating is not None and len(rating) == 0:
        err("metainfo content_rating vide: le remplir ou le retirer")
    release = meta.find("./releases/release")
    if release is None or release.get("type") != "development":
        err("metainfo release alpha doit être type=development")
except Exception as e:
    err(f"metainfo invalide: {e}")

# --- Flatpak / nfpm ----------------------------------------------------------
flatpak = (ROOT / f"flatpak/{app_id}.yml").read_text()
flatpak_needles = [f"id: {app_id}", f"command: {binaries[0]}",
                   f"{app_id}.desktop", f"{app_id}.metainfo.xml",
                   "/app/share/doc/yourcut/LICENSE",
                   "/app/share/doc/yourcut/NOTICE",
                   "/app/share/doc/yourcut/THIRD-PARTY.md",
                   "/app/share/doc/yourcut/LICENSES"]
flatpak_needles += [f"/app/bin/{b}" for b in binaries]
flatpak_needles += [f"/app/libexec/yourcut/{m['cli']}" for m in modules]
for needle in flatpak_needles:
    if needle not in flatpak:
        err(f"flatpak sans {needle}")
for forbidden in ["--filesystem=home", "--filesystem=host", "--filesystem=/",
                  "--socket=session-bus", "--talk-name=org.freedesktop.Flatpak"]:
    if forbidden in flatpak:
        err(f"flatpak permission excessive: {forbidden}")

nfpm = (linux / "nfpm.yaml").read_text()
for needle in ["name: yourcut", f"license: {identity['license']}",
               f"homepage: {identity['homepage']}", "dst: /usr/bin/",
               "dst: /usr/share/", "dst: /usr/libexec/yourcut/",
               "postinstall: packaging/linux/postinst.sh"]:
    if needle not in nfpm:
        err(f"nfpm sans {needle}")
if not (linux / "postinst.sh").is_file():
    err("postinst.sh absent")
for needle in ["alpha", "/usr/share/doc/yourcut/", "THIRD-PARTY.md"]:
    if needle not in nfpm:
        err(f"nfpm sans {needle} (description/stage honnêtes)")

# --- macOS plist / Windows WiX ----------------------------------------------
plist = (ROOT / "macos/Info.plist.in").read_text()
for token in ["@VERSION@", "@SHORT_VERSION@", "@BUILD_SHA@"]:
    plist = plist.replace(token, "0.1.0")
try:
    data = plistlib.loads(plist.encode())
    if data["CFBundleIdentifier"] != app_id:
        err("CFBundleIdentifier != app_id")
    if data.get("CFBundleDisplayName") != identity["product"]:
        err("CFBundleDisplayName incohérent")
    utis = [u["UTTypeIdentifier"] for u in data.get("UTExportedTypeDeclarations", [])]
    if not utis or not all(u.startswith(app_id.rsplit(".", 1)[0] + ".") for u in utis):
        err("UTI macOS hors namespace app_id")
    copyright_text = data.get("NSHumanReadableCopyright", "")
    if identity["creator"] not in copyright_text or identity["publisher"] not in copyright_text:
        err("NSHumanReadableCopyright sans créateur/éditeur identity")
    if "Based on YourCut AI by Quantum, created by Nlox" not in copyright_text:
        err("NSHumanReadableCopyright sans le crédit exact")
    # Formats amont = import seulement (identity.json) : jamais revendiqués
    # en type exporté macOS (propriété d'un format tiers).
    exported_exts = set()
    for uti in data.get("UTExportedTypeDeclarations", []):
        tags = uti.get("UTTypeTagSpecification", {})
        exported_exts |= set(tags.get("public.filename-extension", []))
    legacy_exts = {g.removeprefix("*.") for g in identity["legacy_project_globs_import_only"]}
    if exported_exts & legacy_exts:
        err(f"extension legacy import-only en type exporté macOS: {sorted(exported_exts & legacy_exts)}")
    if "yourcut" not in exported_exts:
        err("extension yourcut absente du type exporté macOS")
except Exception as e:
    err(f"plist invalide: {e}")

try:
    wxs = ET.parse(ROOT / "windows/yourcut.wxs").getroot()
    ns = {"w": "http://wixtoolset.org/schemas/v4/wxs"}
    pkg = wxs.find(".//w:Package", ns)
    if pkg is None or pkg.get("UpgradeCode") != identity["windows_upgrade_code"]:
        err("UpgradeCode Windows incohérent")
    elif pkg.get("Name") != identity["product"] or pkg.get("Manufacturer") != identity["publisher"]:
        err("WiX Name/Manufacturer incohérents")
    sources = {f.get("Source", "") for f in wxs.findall(".//w:File", ns)}
    for exe in [binaries[0] + ".exe", modules[0]["cli"] + ".exe", "NOTICE"]:
        if not any(s.endswith(exe) for s in sources):
            err(f"WiX sans {exe}")
except Exception as e:
    err(f"WiX invalide: {e}")

# --- Licence bundle in every installer (all OS) -------------------------------
# Presence in the script is necessary, not sufficient: each release must
# still list the real artefact contents (packaging/STORES-CHECKLIST.md).
BUNDLE = ["LICENSE", "NOTICE", "THIRD-PARTY.md", "LICENSES"]
for rel in ["macos/build-dmg.sh", "windows/build-installer.ps1",
            "windows/test-build-installer.ps1", "macos/test-build-dmg.sh"]:
    bundle_text = (ROOT / rel).read_text(errors="ignore")
    for needle in BUNDLE:
        if needle not in bundle_text:
            err(f"packaging/{rel} sans {needle} (bundle licence incomplet)")
for rel in ["stage-linux-tarball.sh", "test-stage-linux-tarball.sh",
            "licences.sh"]:
    bundle_text = (SCRIPTS / rel).read_text(errors="ignore")
    for needle in BUNDLE:
        if needle not in bundle_text:
            err(f"scripts/{rel} sans {needle} (bundle licence incomplet)")
# Symlink refusal in every channel that copies LICENSES/ (Linux/macOS
# staging already refuse; Windows/Flatpak must too: embed real files).
if "ReparsePoint" not in (ROOT / "windows/build-installer.ps1").read_text(errors="ignore"):
    err("windows/build-installer.ps1 sans refus des liens (ReparsePoint) dans LICENSES/")
if "find LICENSES -type l" not in flatpak:
    err("flatpak sans refus des liens symboliques dans LICENSES/")
# Mécanisme d'embarquement réel, pas seulement une mention : chaque canal
# doit copier l'arbre LICENSES/ entier (récursif, sous-dossiers inclus) et
# vérifier le comptage embarqué. Un script qui ne cite LICENSES qu'en
# commentaire, ou qui copie un glob partiel (LICENSES/*.txt), échoue ici ;
# les installeurs v0.1.0-test publiés ne portaient que 17/42 fichiers.
RECURSIVE_BUNDLE = [
    ("scripts/stage-linux-tarball.sh",
     (SCRIPTS / "stage-linux-tarball.sh").read_text(errors="ignore"),
     ['cp -R "$ROOT/LICENSES" "$STAGE/share/doc/yourcut/LICENSES"']),
    ("packaging/macos/build-dmg.sh", mac,
     ['cp -R "$ROOT/LICENSES" "$APP/Contents/Resources/LICENSES"',
      'find "$APP/Contents/Resources/LICENSES" -type f',
      "licences_embarquees"]),
    ("packaging/windows/build-installer.ps1", win,
     ["Copy-Item -Recurse -LiteralPath $licensesSrc",
      "Get-ChildItem -Recurse -Force -File -LiteralPath $licenseRoot",
      "$licenseFiles.Count -ne $licensesStageCount",
      "YourCutExtraFiles", "FeatureRef Id="]),
    ("packaging/flatpak (yml)", flatpak,
     ["cp -r LICENSES /app/share/doc/yourcut/LICENSES",
      "find /app/share/doc/yourcut/LICENSES -type f"]),
    ("packaging/linux/nfpm.yaml", nfpm,
     ["doc/yourcut/{LICENSE,NOTICE,THIRD-PARTY.md,LICENSES/}",
      "dst: /usr/share/", "type: tree"]),
]
for label, text, needles in RECURSIVE_BUNDLE:
    for needle in needles:
        if needle not in text:
            err(f"{label} sans embarquement récursif LICENSES/: {needle}")
    if re.search(r"LICENSES[\"']?[/\\][^\s\"']*\*", text):
        err(f"{label}: copie partielle LICENSES/ par glob interdite "
            "(arbre entier récursif exigé)")
# LICENSES/ tree integrity: no symlink/empty file, and every size+sha256
# pinned in LICENSES/README.md (craft-libs notices, Apache text) must
# still match the file on disk, so a truncated/altered notice fails here
# instead of shipping inside every installer.
import hashlib
licenses_dir = REPO / "LICENSES"
for p in sorted(licenses_dir.rglob("*")):
    if p.is_symlink():
        err(f"lien symbolique dans LICENSES/: {p.relative_to(REPO)}")
    elif p.is_file() and p.stat().st_size == 0:
        err(f"fichier vide dans LICENSES/: {p.relative_to(REPO)}")
# Planchers par sous-arbre (état 2026-12-22 : 10 + 16 + 16 = 42 fichiers).
# Les relever quand on ajoute des notices ; ne jamais les baisser sans
# revue licence explicite : une suppression silencieuse d'une notice
# (le défaut 17/42 des installeurs publiés) doit échouer ici.
licenses_total = sum(1 for p in licenses_dir.rglob("*") if p.is_file())
for sub, floor in [(".", 10), ("craft", 16), ("transitives", 16)]:
    base = licenses_dir if sub == "." else licenses_dir / sub
    count = (sum(1 for p in base.iterdir() if p.is_file()) if sub == "."
             else sum(1 for p in base.rglob("*") if p.is_file())
             if base.is_dir() else 0)
    if count < floor:
        err(f"LICENSES/{sub}: {count} fichiers, plancher {floor} "
            "(notice supprimée sans revue licence ?)")
readme_lic = (licenses_dir / "README.md").read_text(errors="ignore")
for rel, size, digest in re.findall(
        r"`(craft/craft-libs-[^`]+)` \(([\d ]+) o, `([0-9a-f]{64})`\)", readme_lic):
    p = licenses_dir / rel
    if not p.is_file():
        err(f"LICENSES/{rel} absent (épinglé dans LICENSES/README.md)"); continue
    if p.stat().st_size != int(size.replace(" ", "")):
        err(f"LICENSES/{rel}: taille {p.stat().st_size} != épinglée {size}")
    if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
        err(f"LICENSES/{rel}: sha256 != épinglé dans LICENSES/README.md")
m = re.search(r"sha256\s*`([0-9a-f]{64})`\) est", readme_lic)
if not m:
    err("LICENSES/README.md sans sha256 épinglé du texte Apache")
elif hashlib.sha256((licenses_dir / "Apache-2.0.txt").read_bytes()).hexdigest() != m.group(1):
    err("LICENSES/Apache-2.0.txt: sha256 != épinglé dans LICENSES/README.md")
third = (REPO / "THIRD-PARTY.md").read_text(errors="ignore")
for needle in ["Embarquement dans les installeurs", "requirements-lock.txt",
               "Polices (OFL-1.1)", "processus séparés, non embarqués",
               "`colored` 2.2.0", "CDLA-Permissive-2.0 seul",
               "LICENSES/transitives/", "## Modèles IA",
               "MobileSAM", "SAM 2.1", "MediaPipe Face Landmarker",
               "Kokoro-82M", "CMUdict", "Pocket TTS", "Silero VAD",
               "MI-GAN"]:
    if needle not in third:
        err(f"THIRD-PARTY.md sans section: {needle} (régénérer licences.sh)")
# webpki = CDLA seul aux versions du lock (2026-12-22) : une exception
# MPL-2.0 pour webpki dans un deny.toml est un reste périmé qui masque
# la vraie licence ; la retirer rend le contrôle fail-closed.
for app in ["filmcraft", "effectcraft", "soundcraft"]:
    deny_text = (REPO / "craft" / app / "deny.toml").read_text(errors="ignore")
    for line in deny_text.splitlines():
        if "webpki" in line and "MPL-2.0" in line and "allow" in line:
            err(f"craft/{app}/deny.toml: exception MPL-2.0 webpki périmée (CDLA seul)")
# Affirmations publiques périmées interdites : les notices craft-libs
# sont copiées (LICENSES/craft/craft-libs-*), le README ne doit plus
# annoncer le trou ; les démos PWA visibles ne portent aucune marque Craft.
readme_text = (REPO / "README.md").read_text(errors="ignore")
if "notice craft-libs y manque" in readme_text:
    err("README.md: trou craft-libs périmé (notices copiées dans LICENSES/craft/)")
demo = REPO / "yourcut/web/demo-projects.json"
if demo.is_file() and BANNED.search(demo.read_text(errors="ignore")):
    err("yourcut/web/demo-projects.json: marque Craft visible dans les démos PWA")

# --- Portes Craft brutes fermées dans le livré (P0-2) -------------------------
# Aucun opt-in env, aucune feature upstream-raw, aucun CLI dans un bin/ :
# les CLI sont des helpers privés hors PATH, le MCP Craft livré ne rouvre
# command_run/batch/execute/script/control/ui_* par aucun moyen.
for p in sorted(ROOT.rglob("*")) + sorted(SCRIPTS.glob("*")):
    if not p.is_file() or p.name == "validate.py" or "__pycache__" in p.parts:
        continue
    if p.suffix in {".pyc", ".pyo", ".png", ".ico", ".icns"}:
        continue
    text = p.read_text(errors="ignore")
    if "YOURCUT_CRAFT_RAW_COMMANDS" in text and "test-craft-raw-doors" not in p.name:
        err(f"{p.relative_to(REPO)}: opt-in brut YOURCUT_CRAFT_RAW_COMMANDS dans le packaging")
    if "upstream-raw" in text:
        err(f"{p.relative_to(REPO)}: feature upstream-raw dans le packaging livré")
    for m in modules:
        for on_path in (f"/app/bin/{m['cli']}", f"bin/{m['cli']}", f"Contents/MacOS/{m['cli']}"):
            if on_path in text:
                err(f"{p.relative_to(REPO)}: CLI {m['cli']} sur le PATH ({on_path}), helper privé exigé")

# --- Licence Cargo composite + notices craft-libs + marques (statique) -------
# Le fork ne doit jamais annoncer « MIT OR Apache-2.0 » seul dans Cargo :
# cela autoriserait la vente des modifications YourCut. Expression composite
# obligatoire, publish=false partout (rien sur crates.io), repository YourCut,
# descriptions sans marque Craft. cargo-deny ignore ces crates privés
# ([licenses.private]) et ne contrôle que les dépendances externes.
import tomllib
COMPOSITE = "LicenseRef-YourCut-Permanent-No-Sale AND (MIT OR Apache-2.0)"
notice_text = (REPO / "NOTICE").read_text(errors="ignore")
license_text = (REPO / "LICENSE").read_text(errors="ignore")
for needle in ["Based on YourCut AI by Quantum, created by Nlox",
               "Sale permanently forbidden", "MIT License or the Apache License 2.0"]:
    if needle not in license_text:
        err(f"LICENSE sans: {needle}")
if "Based on YourCut AI by Quantum, created by Nlox" not in notice_text:
    err("NOTICE sans le crédit exact")
if "Downloadable AI models keep their own licences" not in notice_text:
    err("NOTICE sans renvoi modèles IA (THIRD-PARTY.md § Modèles IA)")
for app in ["filmcraft", "effectcraft", "soundcraft"]:
    ws_path = REPO / "craft" / app / "Cargo.toml"
    try:
        ws = tomllib.loads(ws_path.read_text())["workspace"]["package"]
    except Exception as e:
        err(f"craft/{app}/Cargo.toml illisible: {e}"); continue
    if ws.get("license") != COMPOSITE:
        err(f"craft/{app}: license Cargo != composite YourCut ({ws.get('license')!r})")
    if ws.get("publish") is not False:
        err(f"craft/{app}: workspace publish != false")
    if ws.get("repository") != identity["homepage"]:
        err(f"craft/{app}: repository Cargo != homepage YourCut")
    deny_text = (REPO / "craft" / app / "deny.toml").read_text(errors="ignore")
    if "[licenses.private]" not in deny_text or "ignore = true" not in deny_text:
        err(f"craft/{app}/deny.toml sans [licenses.private] ignore=true")
    members = sorted((REPO / "craft" / app / "crates").glob("*/Cargo.toml"))
    members += sorted((REPO / "craft" / app / "apps").glob("*/Cargo.toml"))
    members += [REPO / "craft" / app / "xtask" / "Cargo.toml"]
    for mp in members:
        if not mp.is_file():
            err(f"{mp.relative_to(REPO)} absent"); continue
        try:
            pkg = tomllib.loads(mp.read_text())["package"]
        except Exception as e:
            err(f"{mp.relative_to(REPO)} illisible: {e}"); continue
        lic = pkg.get("license")
        if lic not in (COMPOSITE, {"workspace": True}):
            err(f"{mp.relative_to(REPO)}: license non composite ({lic!r})")
        pub = pkg.get("publish")
        if pub not in (False, {"workspace": True}):
            err(f"{mp.relative_to(REPO)}: publish non fermé ({pub!r})")
        desc = re.sub(r"\.(fcproj|ecproj|scraft|vectorcraft)\b", "",
                      pkg.get("description", ""))
        if BANNED.search(desc) or re.search(r"vectorcraft", desc, re.I):
            err(f"{mp.relative_to(REPO)}: marque Craft dans description")
    # Notices craft-libs de la révision épinglée au lock (3 documents/app).
    lock_text = (REPO / "craft" / app / "Cargo.lock").read_text(errors="ignore")
    revs = sorted(set(re.findall(r"craft-libs\?rev=([0-9a-f]{40})", lock_text)))
    if len(revs) != 1:
        err(f"craft/{app}: {len(revs)} revs craft-libs au lock (1 attendue)")
    else:
        short = revs[0][:7]
        for kind, ext in [("ATTRIBUTION", "md"), ("NOTICE", "txt"), ("MIT", "txt")]:
            rel = f"LICENSES/craft/craft-libs-{kind}-{app}-{short}.{ext}"
            p = REPO / rel
            if not p.is_file() or not p.read_text(errors="ignore").strip():
                err(f"{rel} absent/vide (notices craft-libs rev {short})")
            if f"craft-libs-*-{app}-{short}" not in notice_text:
                err(f"NOTICE sans référence craft-libs {app}-{short}")

# Paquets Cargo autonomes hors membres du workspace (exemples, fixtures) :
# même règle composite, sinon un exemple renommé YourCut annoncerait
# « MIT OR Apache-2.0 » seul et autoriserait la vente de la modification.
# Seule exception nommée : 2 fixtures de test amont non modifiées,
# publish=false, jamais distribuées — leur licence d'origine est exacte.
FIXTURES_AMONT = {
    "craft/soundcraft/crates/clap-host/tests/fixture/Cargo.toml",
    "craft/soundcraft/crates/vst3-host/tests/fixture/Cargo.toml",
}
def _cargo_tomls(base):
    # os.walk with in-place pruning: Path.rglob descends into craft/*/target
    # (gigabytes of build artefacts) before the "target" filter can skip a
    # match, which made local validation crawl/hang after any cargo build.
    found = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames
                       if d not in {"target", ".git", "__pycache__"}]
        if "Cargo.toml" in filenames:
            found.append(Path(dirpath) / "Cargo.toml")
    return sorted(found)

for mp in _cargo_tomls(REPO / "craft"):
    rel = str(mp.relative_to(REPO))
    try:
        pkg = tomllib.loads(mp.read_text(errors="ignore")).get("package")
    except Exception as e:
        err(f"{rel} illisible: {e}"); continue
    if not pkg:
        continue
    lic = pkg.get("license")
    if rel in FIXTURES_AMONT:
        if lic != "MIT OR Apache-2.0" or pkg.get("publish") is not False:
            err(f"{rel}: fixture amont modifiée, reclasser en composite")
    elif lic not in (COMPOSITE, {"workspace": True}):
        err(f"{rel}: license non composite ({lic!r})")

# --- Staging scripts ----------------------------------------------------------
required_scripts = {
    "validate-packaging.sh": ["packaging/validate.py"],
    "stage-linux-tarball.sh": ["identity.json", "SHA256SUMS", "LICENSES",
                               ".desktop", "hicolor", "--sort=name", "gzip -n",
                               "ci_binary"],
    "test-stage-linux-tarball.sh": ["mktemp", "SHA256SUMS", "--require-elf"],
    "test-validate-embedded-licenses.sh": ["validate-embedded-licenses.py"],
}
for name, needles in required_scripts.items():
    p = SCRIPTS / name
    if not p.is_file():
        err(f"scripts/{name} absent"); continue
    # Windows checkout: pas de bit exécutable POSIX ni bash/sh garantis;
    # ces contrôles restent actifs sur Linux/macOS (CI packaging).
    if os.name != "nt" and not p.stat().st_mode & 0o111:
        err(f"scripts/{name} non exécutable")
    text = p.read_text(errors="ignore")
    for needle in needles:
        if needle not in text:
            err(f"scripts/{name} sans {needle}")
    if os.name != "nt":
        r = subprocess.run(["bash", "-n", str(p)], capture_output=True, text=True)
        if r.returncode:
            err(f"scripts/{name} syntaxe bash: {r.stderr.strip()}")
if os.name != "nt":
    r = subprocess.run(["sh", "-n", str(linux / "postinst.sh")], capture_output=True, text=True)
    if r.returncode:
        err(f"postinst.sh syntaxe sh: {r.stderr.strip()}")
    # Syntaxe de TOUS les scripts shell de la zone, pas seulement le staging.
    for p in sorted(SCRIPTS.glob("*.sh")) + sorted((ROOT / "macos").glob("*.sh")):
        r = subprocess.run(["bash", "-n", str(p)], capture_output=True, text=True)
        if r.returncode:
            err(f"{p.relative_to(REPO)} syntaxe bash: {r.stderr.strip()}")
# Syntaxe Python sans écrire de bytecode (compile en mémoire, pas de
# __pycache__ créé par la validation elle-même).
for p in [ROOT / "validate.py"] + sorted(SCRIPTS.glob("*.py")):
    try:
        compile(p.read_text(), str(p), "exec")
    except SyntaxError as e:
        err(f"{p.relative_to(REPO)} syntaxe Python: {e}")

if errors:
    print("ÉCHEC packaging YourCut:"); [print("-", e) for e in errors]; sys.exit(1)
print(f"OK packaging YourCut: app_id={app_id}, modules={[m['page'] for m in modules]}, "
      f"binaires={binaries}, mime={[m['type'] for m in mime_types]}, "
      f"desktop/MIME/metainfo(alpha)/flatpak/nfpm/plist/WiX cohérents, "
      f"bundle licence LICENSE+NOTICE+THIRD-PARTY+LICENSES/{licenses_total} "
      f"fichiers récursif tous installeurs (comptage vérifié au build), "
      f"scripts staging présents+syntaxe OK, aucune marque amont visible")

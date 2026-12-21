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
for rel in ["LICENSE", "NOTICE", "LICENSES/Apache-2.0.txt"]:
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
scan = [p for p in sorted(ROOT.rglob("*")) if p.is_file() and p.name != "validate.py"]
scan += sorted(SCRIPTS.glob("*.sh")) if SCRIPTS.is_dir() else []
for path in scan:
    if path.suffix in {".png", ".ico", ".icns"}:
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
    if not provides <= set(binaries) or not provides:
        err("metainfo provides/binary hors binaires visibles")
    if identity["homepage"] not in {u.text for u in meta.findall("url")}:
        err("metainfo sans homepage identity")
except Exception as e:
    err(f"metainfo invalide: {e}")

# --- Flatpak / nfpm ----------------------------------------------------------
flatpak = (ROOT / f"flatpak/{app_id}.yml").read_text()
for needle in [f"id: {app_id}", f"command: {binaries[0]}",
               f"/app/bin/{binaries[0]}", f"/app/bin/{modules[0]['cli']}",
               f"{app_id}.desktop", f"{app_id}.metainfo.xml"]:
    if needle not in flatpak:
        err(f"flatpak sans {needle}")
for forbidden in ["--filesystem=home", "--filesystem=host", "--filesystem=/",
                  "--socket=session-bus", "--talk-name=org.freedesktop.Flatpak"]:
    if forbidden in flatpak:
        err(f"flatpak permission excessive: {forbidden}")

nfpm = (linux / "nfpm.yaml").read_text()
for needle in ["name: yourcut", f"license: {identity['license']}",
               f"homepage: {identity['homepage']}", "dst: /usr/bin/",
               "dst: /usr/share/", "postinstall: packaging/linux/postinst.sh"]:
    if needle not in nfpm:
        err(f"nfpm sans {needle}")
if not (linux / "postinst.sh").is_file():
    err("postinst.sh absent")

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

# --- Staging scripts ----------------------------------------------------------
required_scripts = {
    "validate-packaging.sh": ["packaging/validate.py"],
    "stage-linux-tarball.sh": ["identity.json", "SHA256SUMS", "LICENSES",
                               ".desktop", "hicolor", "--sort=name", "gzip -n",
                               "ci_binary"],
    "test-stage-linux-tarball.sh": ["mktemp", "SHA256SUMS", "--require-elf"],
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

if errors:
    print("ÉCHEC packaging YourCut:"); [print("-", e) for e in errors]; sys.exit(1)
print(f"OK packaging YourCut: app_id={app_id}, modules={[m['page'] for m in modules]}, "
      f"binaires={binaries}, mime={[m['type'] for m in mime_types]}, "
      f"desktop/MIME/metainfo/flatpak/nfpm/plist/WiX cohérents, "
      f"scripts staging présents+syntaxe OK, aucune marque amont visible")

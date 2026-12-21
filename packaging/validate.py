#!/usr/bin/env python3
"""Validate YourCut packaging identity: no upstream brands, consistent IDs, parseable files."""
import json, plistlib, re, sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BANNED = re.compile(r"filmcraft|effectcraft|soundcraft|artcraft|storyteller|getartcraft|learning machines", re.I)
errors = []
identity = json.loads((ROOT / "identity.json").read_text())
app_id = identity["app_id"]

for path in sorted(ROOT.rglob("*")):
    if path.is_file() and path.name != "validate.py" and path.suffix not in {".png", ".ico", ".icns"}:
        text = path.read_text(errors="ignore")
        # Legacy project extensions are import compatibility, not branding.
        scrubbed = re.sub(r"\*\.(fcproj|ecproj|scraft)\b|\"fcproj\"", "", text)
        if BANNED.search(scrubbed):
            errors.append(f"marque amont dans {path.relative_to(ROOT)}")

for rel in ["linux/io.github.deathminecraftyt_a11y.YourCut.mime.xml",
            "linux/io.github.deathminecraftyt_a11y.YourCut.metainfo.xml.in",
            "windows/yourcut.wxs"]:
    try:
        ET.parse(ROOT / rel)
    except Exception as e:
        errors.append(f"XML invalide {rel}: {e}")

plist = (ROOT / "macos/Info.plist.in").read_text()
for token in ["@VERSION@", "@SHORT_VERSION@", "@BUILD_SHA@"]:
    plist = plist.replace(token, "0.1.0")
try:
    data = plistlib.loads(plist.encode())
    if data["CFBundleIdentifier"] != app_id:
        errors.append("CFBundleIdentifier != app_id")
except Exception as e:
    errors.append(f"plist invalide: {e}")

desktop = (ROOT / "linux/io.github.deathminecraftyt_a11y.YourCut.desktop").read_text()
for needle in ["Name=YourCut AI by Quantum", "Exec=yourcut-montage", f"Icon={app_id}",
               "application/x-yourcut-project"]:
    if needle not in desktop:
        errors.append(f"desktop sans {needle}")

for rel in ["flatpak/io.github.deathminecraftyt_a11y.YourCut.yml",
            "linux/io.github.deathminecraftyt_a11y.YourCut.metainfo.xml.in"]:
    if app_id not in (ROOT / rel).read_text():
        errors.append(f"app_id absent de {rel}")

if identity["windows_upgrade_code"] not in (ROOT / "windows/yourcut.wxs").read_text():
    errors.append("UpgradeCode Windows incohérent")

if errors:
    print("ÉCHEC packaging YourCut:"); [print("-", e) for e in errors]; sys.exit(1)
print(f"OK packaging YourCut: app_id={app_id}, modules={[m['page'] for m in identity['modules']]}, "
      f"mime={[m['type'] for m in identity['mime_types']]}, aucune marque amont")

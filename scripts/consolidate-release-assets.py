#!/usr/bin/env python3
"""Consolide les dist/ par plateforme en un seul dossier de release.

Problème réel (v0.1.0-test, docs/licence/distribution.md §2.3) : chaque
job d'assemblage produit `dist/<installeur> + dist/SHA256SUMS +
dist/NON-SIGNE.txt`. Téléversés tels quels sur une même GitHub Release,
les trois `SHA256SUMS` (et les `NON-SIGNE.txt`) se collisionnent :
GitHub refuse ou écrase, et l'empreinte publiée ne couvre plus qu'une
plateforme.

Ce script prend un dossier dist/ par plateforme, VÉRIFIE chaque
SHA256SUMS de plateforme contre l'installeur réel (hash recalculé),
refuse toute collision de nom ou d'empreinte entre assets distincts,
puis produit dans le dossier de sortie :
  - les installeurs, noms inchangés ;
  - `NON-SIGNE-<plateforme>.txt` (renommé, plus de collision) ;
  - UN seul `SHA256SUMS` consolidé, trié par nom, couvrant chaque
    fichier copié (installeurs + notes NON-SIGNE renommées), au format
    `sha256sum -c` / `shasum -a 256 -c`.

Il ne publie rien et n'invente aucune empreinte : tout hash écrit est
recalculé depuis le fichier copié, puis revérifié après copie.

Usage :
  scripts/consolidate-release-assets.py --out release-assets \\
      --platform linux=dist-linux --platform windows=dist-windows \\
      --platform macos=dist-macos
"""
import argparse
import hashlib
import re
import shutil
import sys
from pathlib import Path

SHA256_RE = re.compile(r"^([0-9a-f]{64})\s+\*?(.+?)\s*$")
PLATFORM_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
INSTALLER_SUFFIXES = (".tar.gz", ".tgz", ".msi", ".dmg", ".deb", ".rpm",
                      ".appimage", ".flatpak", ".zip", ".exe")


def fail(msg):
    print(f"ERREUR consolidation release: {msg}", file=sys.stderr)
    sys.exit(1)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_platform_sums(dist: Path, platform: str) -> dict[str, str]:
    sums = dist / "SHA256SUMS"
    if not sums.is_file():
        fail(f"{platform}: {sums} absent — chaque dist/ de plateforme "
             "doit porter son SHA256SUMS vérifié par le job d'assemblage")
    entries = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        m = SHA256_RE.match(line)
        if not m:
            fail(f"{platform}: ligne SHA256SUMS illisible: {line!r}")
        digest, name = m.group(1), Path(m.group(2)).name
        if name in entries:
            fail(f"{platform}: {name} en double dans {sums}")
        entries[name] = digest
    if not entries:
        fail(f"{platform}: {sums} vide")
    return entries


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, type=Path,
                    help="dossier de sortie (créé, doit être vide/absent)")
    ap.add_argument("--platform", action="append", required=True,
                    metavar="NOM=DIST",
                    help="dist/ d'une plateforme, répétable "
                         "(ex. linux=dist-linux)")
    args = ap.parse_args()

    platforms = []
    seen_platforms = set()
    for item in args.platform:
        name, sep, dist = item.partition("=")
        if not sep or not PLATFORM_RE.match(name) or not dist:
            fail(f"--platform invalide: {item!r} (NOM=DIST requis)")
        if name in seen_platforms:
            fail(f"plateforme {name} fournie deux fois")
        seen_platforms.add(name)
        dist_path = Path(dist)
        if not dist_path.is_dir():
            fail(f"{name}: dossier dist introuvable: {dist_path}")
        platforms.append((name, dist_path))

    out = args.out
    if out.exists() and any(out.iterdir()):
        fail(f"{out} existe et n'est pas vide — refus d'écraser une "
             "consolidation précédente")
    out.mkdir(parents=True, exist_ok=True)

    planned = {}   # nom de sortie -> (source, digest attendu ou None)
    digests = {}   # digest -> nom de sortie (collision d'empreinte)
    for platform, dist in platforms:
        entries = read_platform_sums(dist, platform)
        installers = [p for p in sorted(dist.iterdir())
                      if p.is_file()
                      and p.name.lower().endswith(INSTALLER_SUFFIXES)]
        if len(installers) != 1:
            fail(f"{platform}: {len(installers)} installeur(s) dans "
                 f"{dist}, 1 attendu ({[p.name for p in installers]})")
        installer = installers[0]
        if installer.name not in entries:
            fail(f"{platform}: {installer.name} absent de son "
                 "SHA256SUMS — empreinte non vérifiée, refus")
        real = sha256(installer)
        if real != entries[installer.name]:
            fail(f"{platform}: SHA256 de {installer.name} incohérent "
                 f"(recalculé {real} != SHA256SUMS "
                 f"{entries[installer.name]}) — ne pas publier")
        copies = [(installer.name, installer, real)]
        note = dist / "NON-SIGNE.txt"
        if note.is_file():
            copies.append((f"NON-SIGNE-{platform}.txt", note,
                           sha256(note)))
        for out_name, src, digest in copies:
            if out_name in planned:
                fail(f"collision de nom: {out_name} produit par "
                     "plusieurs plateformes — renommer avant release")
            if digest in digests and not out_name.startswith("NON-SIGNE-"):
                fail(f"même empreinte SHA256 pour {digests[digest]} et "
                     f"{out_name} — copie d'une autre plateforme ?")
            planned[out_name] = (src, digest)
            digests.setdefault(digest, out_name)

    lines = []
    for out_name in sorted(planned):
        src, digest = planned[out_name]
        dest = out / out_name
        shutil.copyfile(src, dest)
        if sha256(dest) != digest:
            fail(f"copie altérée: {dest} (hash != source)")
        lines.append(f"{digest}  {out_name}")
        print(f"  {out_name}  {dest.stat().st_size} octets  {digest}")
    sums_out = out / "SHA256SUMS"
    sums_out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"OK consolidation: {len(planned)} fichiers + 1 SHA256SUMS "
          f"consolidé dans {out} (aucune collision SHA256SUMS/"
          "NON-SIGNE, chaque empreinte recalculée et revérifiée)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

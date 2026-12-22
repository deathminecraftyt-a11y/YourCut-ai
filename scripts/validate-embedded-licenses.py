#!/usr/bin/env python3
"""Validate the licence bundle embedded in an extracted YourCut installer.

Local, offline proof for any channel (Linux tarball/deb/rpm/Flatpak tree,
macOS .app/DMG mount, Windows MSI extraction): the artefact must contain
LICENSE + NOTICE + THIRD-PARTY.md + the complete LICENSES/ tree, byte-for-
byte identical to this repository (SHA-256 per file, exact relative list,
no symlink, no empty file). Presence in the repo alone proves nothing;
this checks the artefact you actually ship.

Usage:
  scripts/validate-embedded-licenses.py <extracted-dir|.tar.gz|.tgz|.zip>
      [--repo <repo-root>]

Exit 0 = bundle complete and identical; 1 = mismatch (details on stdout);
2 = usage / unreadable artefact.
"""
import argparse, hashlib, sys, tarfile, tempfile, zipfile
from pathlib import Path

BUNDLE_FILES = ["LICENSE", "NOTICE", "THIRD-PARTY.md"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_files(base: Path) -> dict[str, Path]:
    """Relative posix path -> file, refusing symlinks/special files."""
    out = {}
    for p in sorted(base.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"lien symbolique refusé: {p}")
        if p.is_file():
            out[p.relative_to(base).as_posix()] = p
        elif not p.is_dir():
            raise ValueError(f"fichier spécial refusé: {p}")
    return out


def extract(artefact: Path, dest: Path) -> Path:
    if artefact.is_dir():
        return artefact
    name = artefact.name.lower()
    if name.endswith((".tar.gz", ".tgz", ".tar")):
        with tarfile.open(artefact) as tf:
            members = tf.getmembers()
            for m in members:
                if m.issym() or m.islnk():
                    raise ValueError(f"lien dans l'archive refusé: {m.name}")
                if Path(m.name).is_absolute() or ".." in Path(m.name).parts:
                    raise ValueError(f"chemin d'archive dangereux: {m.name}")
            # N'extraire que le bundle licence : un tarball réel fait
            # ~730 Mo décompressés (binaires), le bundle quelques
            # centaines de Ko. Extraire tout échoue sur un /tmp petit
            # (ENOSPC constaté le 2026-12-22 sur l'asset Linux public,
            # /tmp 512 Mo) alors que le contrôle ne lit que les
            # licences. Le listing complet reste contrôlé ci-dessus.
            wanted = [m for m in members
                      if Path(m.name).name in BUNDLE_FILES
                      or "LICENSES" in Path(m.name).parts]
            tf.extractall(dest, members=wanted, filter="data")
        return dest
    if name.endswith(".zip"):
        with zipfile.ZipFile(artefact) as zf:
            for info in zf.infolist():
                if Path(info.filename).is_absolute() or ".." in Path(info.filename).parts:
                    raise ValueError(f"chemin d'archive dangereux: {info.filename}")
                # Unix symlink stored in a zip: file-type bits 0o120000.
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError(f"lien symbolique dans le zip refusé: {info.filename}")
            zf.extractall(dest)
        return dest
    raise ValueError(f"artefact non pris en charge (dossier, .tar.gz, .zip): {artefact}")


def find_bundle(root: Path) -> Path:
    """Directory holding LICENSE+NOTICE+THIRD-PARTY.md+LICENSES/Apache-2.0.txt.

    Shallowest match wins; several matches at the same depth are ambiguous
    and refused rather than guessed.
    """
    matches = []
    for lic in root.rglob("LICENSE"):
        d = lic.parent
        if (lic.is_file() and not lic.is_symlink()
                and (d / "NOTICE").is_file()
                and (d / "THIRD-PARTY.md").is_file()
                and (d / "LICENSES" / "Apache-2.0.txt").is_file()):
            matches.append(d)
    if not matches:
        raise ValueError("bundle licence introuvable (LICENSE+NOTICE+"
                         "THIRD-PARTY.md+LICENSES/Apache-2.0.txt) dans l'artefact")
    matches.sort(key=lambda d: (len(d.relative_to(root).parts), str(d)))
    shallow = [d for d in matches
               if len(d.relative_to(root).parts) == len(matches[0].relative_to(root).parts)]
    if len(shallow) > 1:
        raise ValueError(f"plusieurs bundles licence à même profondeur, ambigu: {shallow}")
    return matches[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("artefact", type=Path)
    ap.add_argument("--repo", type=Path,
                    default=Path(__file__).resolve().parent.parent)
    args = ap.parse_args()
    repo = args.repo.resolve()
    errors = []
    try:
        with tempfile.TemporaryDirectory(prefix="yourcut-licences-") as td:
            root = extract(args.artefact.resolve(), Path(td))
            bundle = find_bundle(root)
            total = 0
            for name in BUNDLE_FILES:
                want, got = repo / name, bundle / name
                if got.is_symlink() or got.stat().st_size == 0:
                    errors.append(f"{name}: lien symbolique ou fichier vide")
                    continue
                total += got.stat().st_size
                if sha256(want) != sha256(got):
                    errors.append(f"{name}: sha256 embarqué != dépôt "
                                  f"({sha256(got)} != {sha256(want)})")
            want_tree = tree_files(repo / "LICENSES")
            got_tree = tree_files(bundle / "LICENSES")
            if set(want_tree) != set(got_tree):
                errors.append(
                    f"LICENSES/: liste différente "
                    f"(manquants={sorted(set(want_tree) - set(got_tree))}, "
                    f"en trop={sorted(set(got_tree) - set(want_tree))})")
            for rel in sorted(set(want_tree) & set(got_tree)):
                if got_tree[rel].stat().st_size == 0:
                    errors.append(f"LICENSES/{rel}: fichier vide")
                    continue
                total += got_tree[rel].stat().st_size
                if sha256(want_tree[rel]) != sha256(got_tree[rel]):
                    errors.append(f"LICENSES/{rel}: sha256 embarqué != dépôt")
            n = len(got_tree)
    except (ValueError, OSError, tarfile.TarError, zipfile.BadZipFile) as e:
        print(f"ÉCHEC licences embarquées: {e}")
        return 2
    if errors:
        print("ÉCHEC licences embarquées:")
        for e in errors:
            print("-", e)
        return 1
    print(f"OK licences embarquées: LICENSE+NOTICE+THIRD-PARTY.md sha256 = dépôt, "
          f"LICENSES/ {n}/{n} fichiers identiques, aucun lien, {total} octets au total")
    return 0


if __name__ == "__main__":
    sys.exit(main())

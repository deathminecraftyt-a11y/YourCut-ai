"""Collecte locale (lecture seule) pour l'audit P1 licence/notices.

Lit les ``Cargo.lock`` du dépôt et les sources épinglées déjà présentes
dans le cache Cargo local (``~/.cargo/registry/src`` et
``~/.cargo/git/checkouts``) : aucun réseau, aucune écriture hors de la
zone ``yourcut/catalogue/p1_licence/`` (refus explicite sinon, en
particulier ``packaging/`` et ``THIRD-PARTY.md`` racine, zones des
autres équipes). Une source absente du cache reste
``source_absente_locale`` : sa licence n'est jamais devinée.

Usage :
    python3 -m yourcut.catalogue.p1_licence.collect --repo .
    python3 -m yourcut.catalogue.p1_licence.collect --repo . \
        --markdown yourcut/catalogue/p1_licence/inventaire-notices.md
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
import tomllib

from .licence import (
    audit_installers, audit_metainfo, merge_inventory, parse_cargo_lock,
    parse_cargo_toml_licence, parse_deny_exceptions,
    render_notices_inventory, summarize,
)

APPS = ("filmcraft", "effectcraft", "soundcraft")
_NOTICE_RE = re.compile(r"(?i)^(licen[cs]e|notice|copying|copyright)")
_GIT_RE = re.compile(r"^git\+https://github\.com/storytold/([^?]+)"
                     r"\?rev=([0-9a-f]+)")


def _workspace_licence(root: pathlib.Path):
    ct = root / "Cargo.toml"
    if not ct.is_file():
        return None
    try:
        data = tomllib.loads(ct.read_text(encoding="utf-8",
                                          errors="ignore"))
    except Exception:
        return None
    value = data.get("workspace", {}).get("package", {}).get("license")
    return value if isinstance(value, str) else None


def _index_git_checkouts(cargo_home: pathlib.Path) -> dict:
    """{(repo, rev_court, nom_crate): dossier} sans descendre target/."""
    index = {}
    checkouts = cargo_home / "git" / "checkouts"
    if not checkouts.is_dir():
        return index
    for repo_dir in sorted(checkouts.iterdir()):
        repo = repo_dir.name.rsplit("-", 1)[0]
        for rev_dir in sorted(p for p in repo_dir.iterdir() if p.is_dir()):
            candidates = [rev_dir]
            # crates/, apps/, vendor/ (hayro…), sous-dossiers directs
            # (asio-sys dans cpal) ; jamais target/ ni .git/.
            frontier = [rev_dir]
            for _depth in range(3):   # crates/app/ai-agents inclus
                nxt = []
                for base in frontier:
                    nxt += sorted(
                        p for p in base.iterdir()
                        if p.is_dir() and p.name not in
                        ("target", ".git", "node_modules"))
                candidates += nxt
                frontier = nxt
            for cand in candidates:
                ct = cand / "Cargo.toml"
                if not ct.is_file():
                    continue
                try:
                    pkg = tomllib.loads(ct.read_text(
                        encoding="utf-8", errors="ignore")).get("package", {})
                except Exception:
                    continue
                name = pkg.get("name")
                if isinstance(name, str):
                    index.setdefault((repo, rev_dir.name, name),
                                     (cand, rev_dir))
    return index


def _index_registry(cargo_home: pathlib.Path) -> dict:
    index = {}
    src = cargo_home / "registry" / "src"
    if src.is_dir():
        for base in sorted(src.iterdir()):
            if base.is_dir():
                for crate_dir in base.iterdir():
                    index.setdefault(crate_dir.name, crate_dir)
    return index


def collect(repo: pathlib.Path, cargo_home: pathlib.Path):
    """Retourne (entrées fusionnées, exceptions deny fusionnées)."""
    groups = []
    for app in APPS:
        lock = repo / "craft" / app / "Cargo.lock"
        groups.append(parse_cargo_lock(
            lock.read_text(encoding="utf-8"), app))
    entries = merge_inventory(groups)

    exceptions = {}
    for app in APPS:
        deny = repo / "craft" / app / "deny.toml"
        if deny.is_file():
            for crate, allow in parse_deny_exceptions(
                    deny.read_text(encoding="utf-8")).items():
                exceptions.setdefault(crate, set()).update(allow)

    registry = _index_registry(cargo_home)
    git_index = _index_git_checkouts(cargo_home)
    ws_cache = {}
    for entry in entries:
        if not entry.external:
            continue
        crate_dir = checkout_root = None
        if entry.source.startswith("registry+"):
            crate_dir = registry.get(f"{entry.name}-{entry.version}")
            checkout_root = crate_dir
        else:
            m = _GIT_RE.match(entry.source)
            if m:
                repo_name = m.group(1).removesuffix(".git")
                found = git_index.get((repo_name, m.group(2)[:7],
                                       entry.name))
                if found:
                    crate_dir, checkout_root = found
        if crate_dir is None or not crate_dir.is_dir():
            continue
        entry.source_present = True
        if checkout_root not in ws_cache:
            ws_cache[checkout_root] = _workspace_licence(checkout_root)
        for filename in ("Cargo.toml", "Cargo.toml.orig"):
            ct = crate_dir / filename
            if not ct.is_file():
                continue
            info = parse_cargo_toml_licence(
                ct.read_text(encoding="utf-8", errors="ignore"),
                workspace_licence=ws_cache[checkout_root])
            if info["licence"] or info["licence_file"]:
                entry.licence = info["licence"]
                entry.licence_file = info["licence_file"]
                break
        entry.notice_files = tuple(sorted(
            p.name for p in crate_dir.iterdir()
            if p.is_file() and _NOTICE_RE.match(p.name)))
    return entries, exceptions


def audit_repo_files(repo: pathlib.Path) -> dict:
    """Audit lecture seule installeurs + metainfo (zone packaging/)."""
    def read(rel):
        path = repo / rel
        return path.read_text(encoding="utf-8", errors="ignore") \
            if path.is_file() else None

    flatpak = sorted((repo / "packaging" / "flatpak").glob("*.yml"))
    scripts = {
        "linux_tarball": read("scripts/stage-linux-tarball.sh"),
        "flatpak": read(str(flatpak[0].relative_to(repo)))
        if flatpak else None,
        "linux_nfpm": read("packaging/linux/nfpm.yaml"),
        "macos_dmg": read("packaging/macos/build-dmg.sh"),
        "windows_msi": (read("packaging/windows/build-installer.ps1")
                        or "") + "\n"
        + (read("packaging/windows/yourcut.wxs") or ""),
    }
    identity = {}
    raw = read("packaging/identity.json")
    if raw:
        try:
            identity = json.loads(raw)
        except ValueError:
            identity = {}
    metainfo = sorted((repo / "packaging" / "linux").glob("*.metainfo.xml.in"))
    return {
        "installeurs": [f.__dict__ for f in audit_installers(
            {k: v for k, v in scripts.items() if v is not None})],
        "metainfo": [f.__dict__ for f in audit_metainfo(
            read(str(metainfo[0].relative_to(repo))) or "",
            identity.get("license", ""))] if metainfo else
        [{"level": "erreur", "code": "metainfo_absent",
          "message": "aucun *.metainfo.xml.in dans packaging/linux/"}],
        "bundle_racine": {
            rel: (repo / rel).exists()
            for rel in ("LICENSE", "NOTICE", "THIRD-PARTY.md", "LICENSES",
                        "LICENSES/craft/craft-libs-NOTICE.txt")},
    }


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def craft_libs_notice_sources(cargo_home: pathlib.Path) -> list:
    """Notices craft-libs aux révisions épinglées, présentes au cache.

    Elles ne sont PAS copiées ici : ``LICENSES/`` est hors zone. Le
    coordinateur copie tel quel (hash fourni pour vérifier la copie).
    """
    out = []
    checkouts = cargo_home / "git" / "checkouts"
    if checkouts.is_dir():
        for repo_dir in sorted(checkouts.glob("craft-libs-*")):
            for rev_dir in sorted(p for p in repo_dir.iterdir()
                                  if p.is_dir()):
                for name in ("NOTICE", "LICENSE-MIT", "LICENSE-APACHE"):
                    path = rev_dir / name
                    if path.is_file():
                        out.append({"revision": rev_dir.name,
                                    "fichier": name,
                                    "sha256": _sha256(path),
                                    "octets": path.stat().st_size})
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--cargo-home",
                        default=str(pathlib.Path.home() / ".cargo"))
    parser.add_argument("--markdown", default=None,
                        help="chemin de l'inventaire généré (zone "
                             "yourcut/catalogue/p1_licence/ uniquement)")
    args = parser.parse_args(argv)
    repo = pathlib.Path(args.repo).resolve()
    cargo_home = pathlib.Path(args.cargo_home).expanduser()

    entries, exceptions = collect(repo, cargo_home)
    report = {
        "genere_le": datetime.date.today().isoformat(),
        "resume": summarize(entries, exceptions),
        "exceptions_deny": {k: sorted(v)
                            for k, v in sorted(exceptions.items())},
        "audit_fichiers": audit_repo_files(repo),
        "craft_libs_notices_au_cache": craft_libs_notice_sources(cargo_home),
        "non_prouve": [
            "cargo deny vert (outil absent du PATH par défaut, non lancé)",
            "contenu réel des artefacts installeurs publiés",
            "licences des crates source_absente_locale",
            "avis juridique / relecture juriste",
        ],
    }
    if args.markdown:
        target = (repo / args.markdown).resolve() \
            if not pathlib.Path(args.markdown).is_absolute() \
            else pathlib.Path(args.markdown).resolve()
        zone = (repo / "yourcut" / "catalogue" / "p1_licence").resolve()
        if zone not in target.parents:
            print(f"refus: {target} hors zone {zone}", file=sys.stderr)
            return 2
        target.write_text(render_notices_inventory(
            entries, exceptions, generated=report["genere_le"]),
            encoding="utf-8")
        report["markdown_ecrit"] = str(target.relative_to(repo))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

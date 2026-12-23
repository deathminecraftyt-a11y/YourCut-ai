#!/usr/bin/env python3
"""Registre communautaire YourCut : publier, chercher, installer, modérer.

Modèle (décision produit, alignée sur Wiki-AI) : un pack valide est
publié publiquement et directement, sans validation préalable ; la
modération agit après coup (masquer / supprimer, tombstone qui bloque
toute réinstallation). Ici le registre est un dossier local — le même
format et les mêmes règles serviront au backend public adossé au
compte Quantum (non déployé : voir README, dernière étape MCP).

Disposition sur disque, sous la racine du registre :
    packs/<id>/<version>.json   packs publiés (validés, hashés)
    index.json                  {id@version: {hash, kind, title, ...}}
    installed/<id>.json         copie installée localement (+ hash)
    moderation.json             {id: {status: hidden|removed, ...}}
    reports.json                signalements [{id, reason, by, at}]
"""
from __future__ import annotations

import json
import os
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from .pack import KINDS_FR, PackError, pack_hash, validate_pack, version_key


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fold(text: str) -> str:
    """Minuscules sans accents, pour une recherche tolérante."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower())
                   if not unicodedata.combining(c))


class RegistryError(ValueError):
    pass


class Registry:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        (self.root / "packs").mkdir(parents=True, exist_ok=True)
        (self.root / "installed").mkdir(parents=True, exist_ok=True)

    # -- persistance atomique -------------------------------------------
    def _read_json(self, name: str, default):
        path = self.root / name
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    def _write_json(self, path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=True)
                fh.write("\n")
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def _index(self) -> dict:
        return self._read_json("index.json", {})

    def _moderation(self) -> dict:
        return self._read_json("moderation.json", {})

    # -- publication ------------------------------------------------------
    def publish(self, pack: dict) -> dict:
        """Valide puis publie immédiatement (public). Idempotent à hash égal."""
        clean = validate_pack(pack)
        mod = self._moderation().get(clean["id"])
        if mod and mod["status"] == "removed":
            raise RegistryError(
                f"{clean['id']}: supprimé par la modération, republication refusée")
        digest = pack_hash(clean)
        key = f"{clean['id']}@{clean['version']}"
        index = self._index()
        existing = index.get(key)
        if existing:
            if existing["hash"] != digest:
                raise RegistryError(
                    f"{key}: déjà publié avec un contenu différent — "
                    "incrémentez la version")
            return {**existing, "already_published": True}
        self._write_json(self.root / "packs" / clean["id"] / f"{clean['version']}.json",
                         clean)
        entry = {
            "id": clean["id"], "version": clean["version"], "kind": clean["kind"],
            "kind_fr": KINDS_FR[clean["kind"]], "title": clean["title"],
            "description": clean["description"], "author": clean["author"],
            "license": clean["license"], "tags": clean["tags"],
            "hash": digest, "published_at": _now(), "status": "published",
        }
        index[key] = entry
        self._write_json(self.root / "index.json", index)
        return entry

    def publish_file(self, path: str | Path) -> dict:
        return self.publish(json.loads(Path(path).read_text(encoding="utf-8")))

    # -- lecture / recherche ----------------------------------------------
    def _visible(self, entry: dict, moderation: dict, include_hidden: bool) -> bool:
        mod = moderation.get(entry["id"])
        if not mod:
            return True
        if mod["status"] == "removed":
            return False
        return include_hidden  # hidden : admin seulement

    def list_packs(self, kind: str | None = None, include_hidden: bool = False) -> list[dict]:
        moderation = self._moderation()
        out = [e for e in self._index().values()
               if self._visible(e, moderation, include_hidden)
               and (kind is None or e["kind"] == kind)]
        # Dernière version seulement par id, tri titre.
        best: dict[str, dict] = {}
        for e in out:
            cur = best.get(e["id"])
            if cur is None or version_key(e["version"]) > version_key(cur["version"]):
                best[e["id"]] = e
        return sorted(best.values(), key=lambda e: _fold(e["title"]))

    def search(self, query: str, kind: str | None = None) -> list[dict]:
        tokens = [t for t in _fold(query).split() if t]
        results = []
        for e in self.list_packs(kind=kind):
            hay = _fold(" ".join([e["title"], e["description"], e["kind_fr"],
                                  e["author"]["name"], " ".join(e["tags"])]))
            if all(t in hay for t in tokens):
                results.append(e)
        return results

    def get(self, pack_id: str, version: str | None = None) -> tuple[dict, dict]:
        """(entrée index, pack complet) — vérifie le hash à la lecture."""
        index = self._index()
        if version is None:
            candidates = [e for e in index.values() if e["id"] == pack_id]
            if not candidates:
                raise RegistryError(f"pack inconnu: {pack_id}")
            entry = max(candidates, key=lambda e: version_key(e["version"]))
        else:
            entry = index.get(f"{pack_id}@{version}")
            if entry is None:
                raise RegistryError(f"pack inconnu: {pack_id}@{version}")
        mod = self._moderation().get(pack_id)
        if mod and mod["status"] == "removed":
            raise RegistryError(f"{pack_id}: supprimé par la modération")
        path = self.root / "packs" / pack_id / f"{entry['version']}.json"
        pack = validate_pack(json.loads(path.read_text(encoding="utf-8")))
        if pack_hash(pack) != entry["hash"]:
            raise RegistryError(f"{pack_id}@{entry['version']}: hash différent "
                                "de l'index — fichier altéré, refusé")
        return entry, pack

    # -- installation -------------------------------------------------------
    def install(self, pack_id: str, version: str | None = None) -> dict:
        entry, pack = self.get(pack_id, version)
        record = {"pack": pack, "hash": entry["hash"], "installed_at": _now()}
        self._write_json(self.root / "installed" / f"{pack_id}.json", record)
        return {"id": pack_id, "version": entry["version"], "hash": entry["hash"],
                "installed_at": record["installed_at"]}

    def uninstall(self, pack_id: str) -> bool:
        path = self.root / "installed" / f"{pack_id}.json"
        if not path.exists():
            return False
        path.unlink()
        return True

    def installed(self) -> list[dict]:
        out = []
        for path in sorted((self.root / "installed").glob("*.json")):
            rec = json.loads(path.read_text(encoding="utf-8"))
            pack = validate_pack(rec["pack"])
            if pack_hash(pack) != rec["hash"]:
                raise RegistryError(f"installé altéré: {path.name} (hash)")
            out.append({"id": pack["id"], "version": pack["version"],
                        "kind": pack["kind"], "title": pack["title"],
                        "hash": rec["hash"], "installed_at": rec["installed_at"]})
        return out

    # -- signalement & modération (après publication) -----------------------
    def report(self, pack_id: str, reason: str, by: str = "anonyme") -> dict:
        if pack_id not in {e["id"] for e in self._index().values()}:
            raise RegistryError(f"pack inconnu: {pack_id}")
        if not (3 <= len(reason.strip()) <= 500):
            raise RegistryError("raison: 3 à 500 caractères")
        reports = self._read_json("reports.json", [])
        entry = {"id": pack_id, "reason": reason.strip(), "by": by, "at": _now()}
        reports.append(entry)
        self._write_json(self.root / "reports.json", reports)
        return entry

    def moderate(self, pack_id: str, action: str, reason: str = "",
                 by: str = "admin", whoami_serveur=None,
                 local_owner: bool = False) -> dict:
        """action: hide | restore | remove. remove = tombstone définitif.

        Autorisation explicite, jamais implicite (fusion avec les
        ajouts, préparée pour le branchement serveur) : soit
        ``whoami_serveur`` authentifié avec role == "admin" exact
        (portée serveur, l'acteur est dérivé du whoami, ``by`` est
        ignoré), soit ``local_owner=True`` assumé par l'appelant
        pour le registre local de la machine du propriétaire
        (portée locale, ne modère aucun service public). Sans l'un
        des deux : refus — un futur branchement serveur ne peut pas
        modérer par oubli d'authentification."""
        if whoami_serveur is not None:
            if not isinstance(whoami_serveur, dict) \
                    or whoami_serveur.get("authenticated") is not True \
                    or whoami_serveur.get("role") != "admin":
                raise RegistryError(
                    "admin_serveur_requis: rôle admin confirmé par "
                    "le serveur requis")
            by = (whoami_serveur.get("compte_id")
                  or whoami_serveur.get("email") or "admin")
            portee = "serveur"
        elif local_owner is True:
            portee = "locale"
        else:
            raise RegistryError(
                "admin_serveur_requis: modération sans autorisation "
                "explicite refusée (whoami admin serveur, ou "
                "local_owner=True pour le registre local seulement)")
        if action not in ("hide", "restore", "remove"):
            raise RegistryError("action: hide | restore | remove")
        moderation = self._moderation()
        if action == "restore":
            moderation.pop(pack_id, None)
            self._write_json(self.root / "moderation.json", moderation)
            return {"id": pack_id, "status": "published",
                    "by": by, "portee": portee}
        status = "hidden" if action == "hide" else "removed"
        moderation[pack_id] = {"status": status, "reason": reason,
                               "by": by, "at": _now()}
        self._write_json(self.root / "moderation.json", moderation)
        if status == "removed":
            # Le contenu disparaît, le tombstone reste et bloque tout retour.
            index = {k: v for k, v in self._index().items() if v["id"] != pack_id}
            self._write_json(self.root / "index.json", index)
            pack_dir = self.root / "packs" / pack_id
            if pack_dir.exists():
                for f in pack_dir.glob("*.json"):
                    f.unlink()
                pack_dir.rmdir()
            self.uninstall(pack_id)
        return {"id": pack_id, "status": status, "reason": reason,
                "by": by, "portee": portee}

    def catalogue(self) -> dict:
        """Catalogue public exportable (JSON) pour l'interface web."""
        packs = []
        for entry in self.list_packs():
            _, pack = self.get(entry["id"], entry["version"])
            packs.append({**pack, "hash": entry["hash"],
                          "published_at": entry["published_at"]})
        return {"schema": "yourcut-community-catalogue/1",
                "generated_at": _now(), "packs": packs}

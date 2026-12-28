"""Bibliothèque YourCut unifiée : recherche musique/SFX/FX/clips.

Deux sections strictement séparées (décision Mahmoudi 2026-12-28) :

- **Publique** : catalogue embarqué ``public_catalogue.json``
  (manifeste Solarus), redistribution autorisée seulement
  (CC0 / domaine public / CC BY avec attribution). Aucune entrée
  ``private:true`` n'y figure.
- **Privée** : les 4 packs Drive (1607 entrées, licence inconnue,
  redistribution interdite) ne sont **jamais** embarqués dans le
  dépôt ni l'app publique. Ils ne sont lus que si l'appelant
  demande explicitement ``private=True`` **et** que le manifeste
  privé est présent sur l'appareil, désigné par la variable
  d'environnement ``YOURCUT_PRIVATE_LIBRARY_MANIFEST``. Par
  défaut (``private=False``), la section privée est exclue.

Les URL cloud des zips par catégorie sont encore des modèles :
``cloud.heberge`` vaut ``False`` et la recherche le dit, elle ne
fabrique aucune URL de téléchargement.
"""
from __future__ import annotations

import json
import os
import unicodedata
from pathlib import Path
from typing import Any, Optional

__all__ = ["search_library", "library_status", "LibraryError",
           "PRIVATE_ENV", "TYPE_ALIASES"]

PRIVATE_ENV = "YOURCUT_PRIVATE_LIBRARY_MANIFEST"
_PUBLIC_PATH = Path(__file__).with_name("public_catalogue.json")

TYPE_ALIASES = {
    "music": "musique", "musique": "musique", "audio": None,
    "sfx": "sfx", "sound_fx": "sfx", "soundfx": "sfx",
    "fx": "fx", "visuel": "fx", "clip": "clip", "video": "clip",
    "voix": "voix", "voice": "voix",
}


class LibraryError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _fold(text: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in raw if not unicodedata.combining(c)).lower()


def _public() -> dict:
    return json.loads(_PUBLIC_PATH.read_text(encoding="utf-8"))


def _private_entries() -> list[dict]:
    path = os.environ.get(PRIVATE_ENV, "").strip()
    if not path:
        raise LibraryError(
            "private_library_unavailable",
            "Section privée demandée mais manifeste privé absent de "
            f"cet appareil (variable {PRIVATE_ENV} non définie). "
            "Elle n'est jamais embarquée dans l'app publique.")
    p = Path(path).expanduser()
    if not p.is_file():
        raise LibraryError(
            "private_library_unavailable",
            f"Manifeste privé introuvable sur cet appareil : {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    entries = data.get("entrees") or []
    # Garde dure : ne servir que du private:true explicite.
    return [e for e in entries if e.get("private") is True]


def library_status(private: bool = False) -> dict:
    pub = _public()
    status = {
        "public": {
            "entrees_catalogue": len(pub["entrees"]),
            "totaux_annonces": pub.get("totaux_annonces", {}),
            "cloud_heberge": bool(pub.get("cloud", {}).get("heberge")),
            "note_fr": pub.get("cloud", {}).get("note_fr", ""),
        },
        "private_incluse": bool(private),
    }
    if private:
        status["private"] = {"entrees": len(_private_entries()),
                             "redistribution": "interdite",
                             "usage": "prive seulement"}
    return status


def search_library(query: str = "", *, kind: Optional[str] = None,
                   category: Optional[str] = None,
                   licence: Optional[str] = None,
                   usage_amv: Optional[str] = None,
                   orientation: Optional[str] = None,
                   max_duration_s: Optional[float] = None,
                   private: bool = False,
                   limit: int = 20) -> dict:
    """Recherche unifiée. ``private=False`` par défaut : la section
    privée est exclue, même si le manifeste privé est sur l'appareil.
    ``private=True`` : section privée seule (nous seulement)."""
    pub = _public()
    if private:
        entries = _private_entries()
        section = "private"
    else:
        entries = [e for e in pub["entrees"] if not e.get("private")]
        section = "public"
    wanted_type = TYPE_ALIASES.get(_fold(kind), _fold(kind)) if kind else None
    tokens = [t for t in _fold(query).replace("-", " ").split() if t]
    results = []
    for e in entries:
        if wanted_type and _fold(e.get("type")) != wanted_type:
            continue
        if category and _fold(category) not in _fold(e.get("categorie")):
            continue
        if licence and _fold(licence) not in _fold(e.get("licence")):
            continue
        if usage_amv and _fold(usage_amv) not in _fold(e.get("usage_amv")):
            continue
        if orientation and _fold(e.get("orientation")) != _fold(orientation):
            continue
        if max_duration_s is not None:
            dur = e.get("duree_s")
            if dur is None or float(dur) > float(max_duration_s):
                continue
        hay = _fold(" ".join(str(e.get(k, "")) for k in
                             ("titre", "type", "categorie", "usage_amv",
                              "auteur", "pack")) + " " +
                    " ".join(e.get("tags") or []))
        if tokens and not all(t in hay for t in tokens):
            continue
        results.append(e)
    limit = max(1, min(int(limit or 20), 100))
    return {
        "section": section,
        "private": bool(private),
        "query": query, "kind": kind,
        "total": len(results),
        "results": results[:limit],
        "cloud_heberge": bool(pub.get("cloud", {}).get("heberge")),
        "note_fr": (
            "Section privée : licence inconnue, redistribution "
            "interdite, usage privé seulement, jamais app publique."
            if private else
            "Section publique : redistribution autorisée (CC0/CC BY "
            "avec attribution). Zips cloud pas encore hébergés : "
            "liens officiels ou zip local en attendant."),
        "network_used": False,
    }

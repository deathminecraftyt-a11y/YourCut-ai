"""Clients Openverse + Wikimedia Commons, sans clé (ressources §4.4).

Priorité gratuit sans clé d'abord. Aucune clé, aucun secret, aucun
achat. Les erreurs réseau/quota sont **typées et honnêtes** : un 429
Openverse (quota anonyme) ou un « search too busy » Commons donne un
refus explicite, jamais un résultat vide déguisé en succès.

Chaque résultat est filtré côté client par
:func:`yourcut.stock.licences.classify_licence`, même quand l'API a
déjà filtré (Openverse ``license=cc0``) : la licence par fichier fait
foi, surtout sur Wikimedia où elle varie d'un fichier à l'autre.
Les assets écartés sont comptés avec leur motif (NC/ND/SA/inconnue).

L'``opener`` est injectable pour les tests (fixtures) ; par défaut
``urllib`` avec un User-Agent descriptif (exigé par Wikimedia).
"""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

from yourcut.stock.licences import classify_licence, credit_line

__all__ = [
    "StockError", "search_openverse", "search_wikimedia",
    "fetch_openverse_asset", "fetch_wikimedia_asset", "USER_AGENT",
]

USER_AGENT = ("YourCutAI/0.1 (stock assets libres; "
              "github.com/deathminecraftyt-a11y/YourCut-ai)")
_OPENVERSE = "https://api.openverse.org/v1"
_COMMONS = "https://commons.wikimedia.org/w/api.php"
_TAG_RE = re.compile(r"<[^>]+>")

# opener(url, timeout) -> bytes ; lève StockError en cas d'échec.
Opener = Callable[[str, float], bytes]


class StockError(Exception):
    """Erreur typée : ``code`` stable + message FR honnête."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _default_opener(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise StockError(
                "rate_limited",
                "Quota anonyme atteint (HTTP 429) : réessayer plus "
                "tard, aucune clé n'est utilisée.") from None
        raise StockError(
            "http_error",
            f"Réponse HTTP {exc.code} de la source : rien n'est "
            "importé.") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise StockError(
            "network_error",
            f"Réseau indisponible ou source injoignable ({exc}) : "
            "rien n'est importé.") from None


def _get_json(opener: Opener, url: str, timeout: float) -> dict:
    raw = opener(url, timeout)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise StockError(
            "bad_response",
            "Réponse illisible de la source (pas du JSON) : refusée "
            "plutôt qu'interprétée.") from None
    if not isinstance(data, dict):
        raise StockError("bad_response",
                         "Réponse inattendue de la source : refusée.")
    return data


def _candidate(*, source: str, source_id: Any, kind: str,
               title: Optional[str], creator: Optional[str],
               licence_raw: Optional[str], licence_url: Optional[str],
               landing_url: Optional[str], download_url: Optional[str],
               size_bytes: Optional[int] = None,
               mime: Optional[str] = None,
               duration_ms: Optional[int] = None,
               width: Optional[int] = None,
               height: Optional[int] = None,
               provenance: Optional[str] = None,
               allow_ccby: bool, allow_sa: bool) -> dict:
    verdict = classify_licence(licence_raw, allow_ccby=allow_ccby,
                               allow_sa=allow_sa)
    return {
        "source": source,
        "source_id": str(source_id) if source_id is not None else None,
        "kind": kind,
        "title": title,
        "creator": creator,
        "licence": verdict.to_dict(),
        "licence_url": licence_url,
        "landing_url": landing_url,
        "download_url": download_url,
        "size_bytes": size_bytes,
        "mime": mime,
        "duration_ms": duration_ms,
        "width": width,
        "height": height,
        # Collection d'origine dans l'index (Openverse : freesound,
        # jamendo, wikimedia_audio…) ; None si la source ne la dit pas.
        "provenance": provenance,
        "credit_line": credit_line(
            title=title, creator=creator, licence_raw=licence_raw,
            licence_url=licence_url, landing_url=landing_url),
    }


def _split(candidates: list) -> tuple:
    allowed = [c for c in candidates if c["licence"]["allowed"]
               and c["download_url"]]
    filtered = [{
        "title": c["title"],
        "licence_raw": c["licence"]["raw"],
        "reason_fr": (c["licence"]["reason_fr"]
                      if not c["licence"]["allowed"]
                      else "URL de téléchargement absente : écarté."),
    } for c in candidates if c not in allowed]
    return allowed, filtered


# ---------------------------------------------------------------- Openverse

def _openverse_candidate(item: dict, kind: str, *, allow_ccby: bool,
                         allow_sa: bool) -> dict:
    licence_raw = item.get("license")
    version = item.get("license_version")
    if licence_raw and version:
        licence_raw = f"{licence_raw} {version}"
    return _candidate(
        source="openverse", source_id=item.get("id"), kind=kind,
        title=item.get("title"), creator=item.get("creator"),
        licence_raw=licence_raw, licence_url=item.get("license_url"),
        landing_url=item.get("foreign_landing_url"),
        download_url=item.get("url"),
        size_bytes=item.get("filesize"),
        mime=item.get("filetype"),
        duration_ms=item.get("duration"),
        width=item.get("width"), height=item.get("height"),
        provenance=item.get("source") or item.get("provider"),
        allow_ccby=allow_ccby, allow_sa=allow_sa)


def search_openverse(query: str, kind: str, *, n: int = 10,
                     allow_ccby: bool = False, allow_sa: bool = False,
                     opener: Optional[Opener] = None,
                     timeout: float = 30.0) -> dict:
    """Recherche Openverse images/audio, CC0 par défaut, sans clé."""
    if kind not in ("image", "audio"):
        raise StockError(
            "invalid_argument",
            "Openverse ne couvre que image/audio (pas de vidéo : "
            "utiliser Wikimedia).")
    licences = ["cc0"]
    if allow_ccby:
        licences.append("by")
    if allow_sa:
        licences.append("by-sa")
    params = {"q": query, "license": ",".join(licences),
              "page_size": max(1, min(n, 50))}
    url = f"{_OPENVERSE}/{kind}s/?" + urllib.parse.urlencode(params)
    data = _get_json(opener or _default_opener, url, timeout)
    candidates = [_openverse_candidate(item, kind, allow_ccby=allow_ccby,
                                       allow_sa=allow_sa)
                  for item in data.get("results") or []
                  if isinstance(item, dict)]
    allowed, filtered = _split(candidates)
    return {"source": "openverse", "kind": kind, "query": query,
            "total_reported": data.get("result_count"),
            "results": allowed, "filtered": filtered}


def fetch_openverse_asset(source_id: str, kind: str, *,
                          allow_ccby: bool = False,
                          allow_sa: bool = False,
                          opener: Optional[Opener] = None,
                          timeout: float = 30.0) -> dict:
    """Relit un asset Openverse par id : revérification avant import."""
    if kind not in ("image", "audio"):
        raise StockError("invalid_argument",
                         "Openverse ne couvre que image/audio.")
    safe_id = urllib.parse.quote(str(source_id), safe="")
    url = f"{_OPENVERSE}/{kind}s/{safe_id}/"
    data = _get_json(opener or _default_opener, url, timeout)
    return _openverse_candidate(data, kind, allow_ccby=allow_ccby,
                                allow_sa=allow_sa)


# ---------------------------------------------------------------- Wikimedia

def _strip_html(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    cleaned = " ".join(html.unescape(_TAG_RE.sub(" ", text)).split())
    return cleaned or None


def _wikimedia_candidate(page: dict, kind: str, *, allow_ccby: bool,
                         allow_sa: bool) -> Optional[dict]:
    infos = page.get("imageinfo") or []
    if not infos or not isinstance(infos[0], dict):
        return None
    info = infos[0]
    meta = info.get("extmetadata") or {}

    def meta_value(key: str) -> Optional[str]:
        entry = meta.get(key)
        return entry.get("value") if isinstance(entry, dict) else None

    title = page.get("title") or ""
    return _candidate(
        source="wikimedia", source_id=title, kind=kind,
        title=title.removeprefix("File:") or None,
        creator=_strip_html(meta_value("Artist")),
        licence_raw=meta_value("LicenseShortName"),
        licence_url=meta_value("LicenseUrl"),
        landing_url=info.get("descriptionurl"),
        download_url=info.get("url"),
        size_bytes=info.get("size"), mime=info.get("mime"),
        duration_ms=(int(info["duration"] * 1000)
                     if isinstance(info.get("duration"), (int, float))
                     else None),
        width=info.get("width"), height=info.get("height"),
        allow_ccby=allow_ccby, allow_sa=allow_sa)


def _commons_query(opener: Opener, params: dict, timeout: float) -> dict:
    url = _COMMONS + "?" + urllib.parse.urlencode(params)
    data = _get_json(opener, url, timeout)
    error = data.get("error")
    if isinstance(error, dict):
        code = str(error.get("code") or "")
        if "too-busy" in code or "ratelimit" in code:
            raise StockError(
                "rate_limited",
                "Wikimedia Commons saturé (recherche trop occupée) : "
                "réessayer plus tard, rien n'est importé.")
        raise StockError(
            "source_error",
            f"Wikimedia Commons a refusé la requête ({code or 'erreur'})"
            " : rien n'est importé.")
    return data


def search_wikimedia(query: str, kind: str, *, n: int = 10,
                     allow_ccby: bool = False, allow_sa: bool = False,
                     opener: Optional[Opener] = None,
                     timeout: float = 30.0) -> dict:
    """Recherche Commons par type, licence vérifiée par fichier."""
    filetypes = {"video": "video", "image": "bitmap", "audio": "audio"}
    if kind not in filetypes:
        raise StockError("invalid_argument",
                         f"kind inconnu pour Wikimedia : {kind!r}.")
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:{filetypes[kind]} {query}",
        "gsrnamespace": 6, "gsrlimit": max(1, min(n, 50)),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
    }
    data = _commons_query(opener or _default_opener, params, timeout)
    pages = ((data.get("query") or {}).get("pages") or {})
    candidates = [c for c in (
        _wikimedia_candidate(page, kind, allow_ccby=allow_ccby,
                             allow_sa=allow_sa)
        for page in pages.values() if isinstance(page, dict)) if c]
    allowed, filtered = _split(candidates)
    return {"source": "wikimedia", "kind": kind, "query": query,
            "total_reported": len(candidates),
            "results": allowed, "filtered": filtered}


def fetch_wikimedia_asset(title: str, kind: str, *,
                          allow_ccby: bool = False,
                          allow_sa: bool = False,
                          opener: Optional[Opener] = None,
                          timeout: float = 30.0) -> dict:
    """Relit un fichier Commons par titre : revérification avant import."""
    params = {
        "action": "query", "format": "json", "titles": title,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
    }
    data = _commons_query(opener or _default_opener, params, timeout)
    pages = ((data.get("query") or {}).get("pages") or {})
    for page in pages.values():
        if isinstance(page, dict) and "missing" not in page:
            candidate = _wikimedia_candidate(
                page, kind, allow_ccby=allow_ccby, allow_sa=allow_sa)
            if candidate is not None:
                return candidate
    raise StockError(
        "asset_not_found",
        f"Fichier Wikimedia introuvable ({title!r}) : rien n'est "
        "importé.")

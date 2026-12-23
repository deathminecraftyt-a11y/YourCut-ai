"""Service stock : recherche unifiée + import prouvé (ressources §4).

Flux d'import (aucun faux succès) :

1. La source doit être active et sans clé (garde-fou §4.3 : Pixabay
   en pause, Pexels clés en pause, sources manuelles refusées ici).
2. L'asset est **relu à la source** (Openverse par id, Wikimedia par
   titre) et sa licence reclassée : si elle a changé ou devient
   NC/ND/SA/inconnue, refus avant tout téléchargement.
3. Téléchargement HTTPS uniquement, taille plafonnée par kind,
   hash SHA-256 calculé sur le fichier reçu.
4. Dépôt dans le registre confiné existant
   (``yourcut.mcp.asset_import.deposit``, type sondé par contenu,
   licence portée par l'approbation) : l'IA enregistre ensuite dans
   le projet via ``yourcut.asset_import`` approuvé, comme un fichier
   déposé par l'utilisateur.
5. Preuve de licence par asset portée par le dépôt (``rights`` §2,
   persistée au registre puis dans le bundle) et crédit à publier
   renvoyé si la licence l'exige.
"""

from __future__ import annotations

import hashlib
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

from yourcut.stock import clients
from yourcut.stock.clients import StockError
from yourcut.stock.sources import active_api_sources, source_by_id

__all__ = ["search_stock", "import_stock", "project_credits",
           "MAX_BYTES"]

# Plafonds de téléchargement par kind (le registre confiné applique
# en plus ses propres limites à l'import).
MAX_BYTES = {"video": 300 * 1024 * 1024, "audio": 100 * 1024 * 1024,
             "image": 50 * 1024 * 1024}
_KINDS = ("video", "audio", "image")


def search_stock(query: str, kind: str, *, n: int = 10,
                 allow_ccby: bool = False, allow_sa: bool = False,
                 sources: Optional[list] = None,
                 opener=None, timeout: float = 30.0) -> dict:
    """Cherche dans les sources sans clé actives couvrant ``kind``.

    Une source en erreur (quota, saturation) est rapportée dans
    ``errors`` sans masquer les résultats des autres ; si toutes
    échouent, l'erreur typée de la première est levée.
    """
    if kind not in _KINDS:
        raise StockError("invalid_argument",
                         f"kind inconnu : {kind!r} "
                         "(video/audio/image).")
    wanted = sources or [s.id for s in active_api_sources(kind)]
    results, filtered, errors = [], [], []
    for source_id in wanted:
        source = source_by_id(source_id)
        if source is None or source.acces != "api_sans_cle" \
                or source.statut != "active":
            raise StockError(
                "source_not_available",
                f"Source {source_id!r} non branchée en automatique "
                f"(statut : {source.statut if source else 'inconnue'})"
                " : seules Openverse et Wikimedia Commons, gratuites "
                "sans clé, sont actives. Pixabay reste en pause.")
        if kind not in source.kinds:
            continue
        try:
            if source_id == "openverse":
                found = clients.search_openverse(
                    query, kind, n=n, allow_ccby=allow_ccby,
                    allow_sa=allow_sa, opener=opener, timeout=timeout)
            else:
                found = clients.search_wikimedia(
                    query, kind, n=n, allow_ccby=allow_ccby,
                    allow_sa=allow_sa, opener=opener, timeout=timeout)
        except StockError as exc:
            errors.append({"source": source_id, "code": exc.code,
                           "message_fr": exc.message_fr})
            continue
        results.extend(found["results"])
        filtered.extend({**item, "source": source_id}
                        for item in found["filtered"])
    if errors and not results and not filtered:
        first = errors[0]
        raise StockError(first["code"], first["message_fr"])
    return {"query": query, "kind": kind, "results": results,
            "filtered": filtered, "errors": errors,
            "allow_ccby": allow_ccby, "allow_sa": allow_sa}


def _download(url: str, kind: str, *, opener=None,
              timeout: float = 120.0) -> tuple:
    """Télécharge en HTTPS plafonné ; retourne (chemin tmp, sha, taille).

    L'appelant supprime le fichier temporaire. ``opener`` injectable
    pour les tests : ``opener(url, timeout) -> bytes``.
    """
    parsed = urllib.parse.urlparse(url or "")
    if parsed.scheme != "https" or not parsed.netloc:
        raise StockError(
            "invalid_argument",
            "URL de téléchargement non HTTPS : refusée.")
    cap = MAX_BYTES[kind]
    digest = hashlib.sha256()
    total = 0
    tmp = tempfile.NamedTemporaryFile(
        prefix="yourcut-stock-", delete=False)
    try:
        if opener is not None:
            data = opener(url, timeout)
            chunks = [data]
        else:
            req = urllib.request.Request(
                url, headers={"User-Agent": clients.USER_AGENT})
            try:
                resp = urllib.request.urlopen(req, timeout=timeout)
            except Exception as exc:  # HTTP/URL/timeout : typé, honnête
                raise StockError(
                    "network_error",
                    f"Téléchargement impossible ({exc}) : rien "
                    "n'est importé.") from None
            chunks = iter(lambda: resp.read(1 << 16), b"")
        with tmp:
            for chunk in chunks:
                if not chunk:
                    continue
                total += len(chunk)
                if total > cap:
                    raise StockError(
                        "too_large",
                        f"Fichier plus gros que le plafond {kind} "
                        f"({cap // (1024 * 1024)} Mio) : refusé, "
                        "rien n'est importé.")
                digest.update(chunk)
                tmp.write(chunk)
    except BaseException:
        Path(tmp.name).unlink(missing_ok=True)
        raise
    if total < 1024:
        Path(tmp.name).unlink(missing_ok=True)
        raise StockError(
            "bad_response",
            "Fichier téléchargé < 1 Ko (probable page d'erreur) : "
            "refusé.")
    return Path(tmp.name), digest.hexdigest(), total


def import_stock(root: str | Path, project_id: str, *,
                 source: str, source_id: str, kind: str,
                 allow_ccby: bool = False, allow_sa: bool = False,
                 opener=None, download_opener=None,
                 timeout: float = 30.0,
                 require_openverse_source: Optional[str] = None) -> dict:
    """Importe un asset stock avec revérification et preuve (§4.2/4.3).

    ``require_openverse_source`` (section SFX : ``"freesound"``)
    exige en plus, à la relecture, cette provenance exacte dans
    l'index Openverse ; sinon refus avant téléchargement.
    """
    if kind not in _KINDS:
        raise StockError("invalid_argument",
                         f"kind inconnu : {kind!r}.")
    src = source_by_id(source)
    if src is None or src.acces != "api_sans_cle" \
            or src.statut != "active" or kind not in src.kinds:
        raise StockError(
            "source_not_available",
            f"Import automatique refusé pour {source!r}/{kind} "
            f"(statut : {src.statut if src else 'inconnue'}) : "
            "seules Openverse (image/audio) et Wikimedia Commons "
            "(video/image/audio), gratuites sans clé, sont actives. "
            "Pixabay reste en pause (décision Nlox 2026-12-15).")
    # 1. Relecture à la source + reclassification de la licence.
    if source == "openverse":
        candidate = clients.fetch_openverse_asset(
            source_id, kind, allow_ccby=allow_ccby, allow_sa=allow_sa,
            opener=opener, timeout=timeout)
    else:
        candidate = clients.fetch_wikimedia_asset(
            source_id, kind, allow_ccby=allow_ccby, allow_sa=allow_sa,
            opener=opener, timeout=timeout)
    if require_openverse_source is not None and (
            (candidate.get("provenance") or "").strip().lower()
            != require_openverse_source.strip().lower()):
        raise StockError(
            "provenance_refused",
            f"Provenance refusée à la revérification "
            f"({candidate.get('provenance')!r}, exigée : "
            f"{require_openverse_source!r}) : rien n'est "
            "téléchargé ni importé.")
    verdict = candidate["licence"]
    if not verdict["allowed"]:
        raise StockError(
            "licence_refused",
            f"Licence refusée à la revérification "
            f"({verdict['raw']!r}) : {verdict['reason_fr']} "
            "Rien n'est téléchargé ni importé.")
    if not candidate["download_url"]:
        raise StockError("bad_response",
                         "URL de téléchargement absente à la "
                         "revérification : rien n'est importé.")
    # 2. Téléchargement plafonné + hash.
    tmp_path, sha256, size = _download(
        candidate["download_url"], kind, opener=download_opener)
    try:
        # 3. Dépôt confiné existant (sniff contenu, licence portée).
        from yourcut.mcp.asset_import import AssetImportError, deposit
        # Preuve §2 : source/URL/auteur/licence exacte/crédit/date,
        # validée par core.rights avant dépôt, persistée au bundle.
        rights = {
            "source": (f"{src.nom} ({candidate['provenance']})"
                       if candidate.get("provenance") else src.nom),
            "source_url": candidate["landing_url"]
            or candidate["download_url"],
            "author": candidate["creator"]
            or f"Auteur non indiqué sur {src.nom}",
            "licence": verdict["raw"] or verdict["code"],
            "licence_url": candidate["licence_url"],
            "credit": candidate["credit_line"]
            if verdict["credit_required"] else None,
            "attribution_required": verdict["credit_required"],
        }
        rights = {k: v for k, v in rights.items() if v is not None}
        try:
            deposited = deposit(root, project_id, tmp_path, kind=kind,
                                rights=rights)
        except AssetImportError as exc:
            raise StockError(exc.code, exc.message_fr) from None
    finally:
        tmp_path.unlink(missing_ok=True)
    if deposited["sha256"] != sha256:
        raise StockError(
            "asset_hash_mismatch",
            "Hash du dépôt différent du fichier téléchargé : "
            "preuve non écrite, import à ne pas utiliser.")
    return {
        "asset_id": deposited["asset_id"],
        "project_id": project_id,
        "kind": kind,
        "format": deposited.get("format"),
        "sha256": sha256,
        "size_bytes": size,
        "source": source,
        "source_id": candidate["source_id"],
        "title": candidate["title"],
        "creator": candidate["creator"],
        "licence": verdict,
        "credit_required": verdict["credit_required"],
        "credit_line": candidate["credit_line"]
        if verdict["credit_required"] else None,
        "rights": deposited.get("rights"),
        # Probe/décodage mesurés dès le dépôt (L14) : l'IA voit
        # durée/dimensions avant approbation, refus typé propagé.
        "probe": deposited.get("probe"),
        "next_step_fr": (
            "Enregistrer dans le projet via yourcut.asset_import "
            "(approbation renforcée) avec asset_id/kind/sha256 ; "
            "preuve de licence conservée et exportable."),
    }


def project_credits(root: str | Path, project_id: str) -> dict:
    """Bloc crédits + dossier de preuve du projet (registre §2)."""
    from yourcut.mcp.asset_import import (
        AssetImportError, project_credits as _credits,
        project_proof as _proof)
    try:
        return {**_credits(root, project_id),
                "proof": _proof(root, project_id)}
    except AssetImportError as exc:
        raise StockError(exc.code, exc.message_fr) from None

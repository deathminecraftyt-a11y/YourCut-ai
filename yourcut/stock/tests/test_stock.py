"""Tests stock sans clé : fixtures honnêtes des réponses API.

Les réponses Openverse/Wikimedia sont des fixtures construites sur le
format réel des API (aucun réseau dans les tests) ; le téléchargement
et le dépôt confiné, eux, sont réels (registre temporaire). Le test
réseau réel est manuel (quota anonyme 429 / Commons saturé possibles)
et rapporté séparément, jamais simulé en succès.
"""

import hashlib
import json
import struct
import zlib

import pytest

from yourcut.stock import classify_licence, import_stock, search_stock
from yourcut.stock.clients import StockError
from yourcut.stock.sources import SOURCES, active_api_sources, source_by_id


def _png_bytes() -> bytes:
    """PNG 64x64 valide, > 1 Ko (bruit déterministe)."""
    def chunk(tag, data):
        raw = tag + data
        return (struct.pack(">I", len(data)) + raw
                + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)
    rows = b"".join(
        b"\x00" + bytes((i * 37 + j * 11) % 256 for j in range(64 * 3))
        for i in range(64))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(rows, level=0))
            + chunk(b"IEND", b""))


OPENVERSE_IMAGE = {
    "id": "abc-123", "title": "Ocean waves", "creator": "Jane Doe",
    "license": "cc0", "license_version": "1.0",
    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
    "url": "https://example.org/ocean.png",
    "foreign_landing_url": "https://example.org/page/ocean",
    "filesize": 12345, "filetype": "png", "width": 64, "height": 64,
}
OPENVERSE_NC = {**OPENVERSE_IMAGE, "id": "nc-1", "license": "by-nc",
                "title": "NC trap"}
OPENVERSE_BY = {**OPENVERSE_IMAGE, "id": "by-1", "license": "by",
                "license_version": "4.0", "title": "BY photo"}


def _opener_json(payload):
    def opener(url, timeout):
        return json.dumps(payload).encode()
    return opener


def _commons_payload(licence_short, title="File:Earth.webm"):
    return {"query": {"pages": {"42": {
        "title": title,
        "imageinfo": [{
            "url": "https://upload.wikimedia.org/earth.webm",
            "descriptionurl": "https://commons.wikimedia.org/wiki/"
                              + title,
            "size": 99999, "mime": "video/webm", "duration": 12.5,
            "width": 640, "height": 360,
            "extmetadata": {
                "LicenseShortName": {"value": licence_short},
                "LicenseUrl": {"value": "https://example.org/lic"},
                "Artist": {"value": '<a href="//x">NASA</a>'},
            },
        }],
    }}}}


# ---------------------------------------------------------------- licences

@pytest.mark.parametrize("raw,allowed", [
    ("cc0", True), ("CC0 1.0", True), ("Public domain", True),
    ("pdm", True), ("by", False), ("CC BY 4.0", False),
    ("by-sa", False), ("CC BY-SA 4.0", False),
    ("by-nc", False), ("CC BY-NC 4.0", False),
    ("by-nd", False), ("by-nc-sa", False), ("by-nc-nd", False),
    ("GFDL", False), ("Restricted", False), ("", False), (None, False),
    ("licence maison", False),
])
def test_classify_default(raw, allowed):
    assert classify_licence(raw).allowed is allowed


def test_classify_ccby_and_sa_only_on_explicit_allow():
    assert classify_licence("by", allow_ccby=True).allowed
    assert classify_licence("by", allow_ccby=True).credit_required
    assert classify_licence("CC BY-SA 4.0", allow_sa=True).allowed
    # NC/ND : jamais, même avec les deux accords.
    for raw in ("by-nc", "by-nd", "by-nc-sa"):
        assert not classify_licence(
            raw, allow_ccby=True, allow_sa=True).allowed


def test_sources_catalogue_pause_pixabay():
    pixabay = source_by_id("pixabay")
    assert pixabay.statut == "pause"
    assert [s.id for s in active_api_sources()] == \
        ["openverse", "wikimedia"]
    assert {s.id for s in SOURCES} >= {
        "pexels", "mixkit", "uppbeat", "ncs", "voicy"}


# ---------------------------------------------------------------- recherche

def test_search_openverse_filters_nc_even_if_api_returns_it():
    payload = {"result_count": 3,
               "results": [OPENVERSE_IMAGE, OPENVERSE_NC, OPENVERSE_BY]}
    found = search_stock("ocean", "image", sources=["openverse"],
                         opener=_opener_json(payload))
    assert [r["source_id"] for r in found["results"]] == ["abc-123"]
    assert {f["licence_raw"] for f in found["filtered"]} == \
        {"by-nc 1.0", "by 4.0"}


def test_search_openverse_ccby_allowed_with_credit():
    payload = {"result_count": 1, "results": [OPENVERSE_BY]}
    found = search_stock("photo", "image", sources=["openverse"],
                         allow_ccby=True, opener=_opener_json(payload))
    assert len(found["results"]) == 1
    assert found["results"][0]["licence"]["credit_required"]
    assert "Jane Doe" in found["results"][0]["credit_line"]


def test_search_wikimedia_licence_per_file():
    found = search_stock("earth", "video", sources=["wikimedia"],
                         opener=_opener_json(
                             _commons_payload("Public domain")))
    assert len(found["results"]) == 1
    assert found["results"][0]["creator"] == "NASA"
    for licence in ("CC BY-SA 4.0", "CC BY-NC 4.0", "CC BY-ND 4.0"):
        found = search_stock("earth", "video", sources=["wikimedia"],
                             opener=_opener_json(
                                 _commons_payload(licence)))
        assert found["results"] == []
        assert found["filtered"][0]["licence_raw"] == licence


def test_search_wikimedia_busy_is_typed_error_not_empty_success():
    payload = {"error": {"code": "cirrussearch-too-busy-error"}}
    with pytest.raises(StockError) as exc:
        search_stock("earth", "video", sources=["wikimedia"],
                     opener=_opener_json(payload))
    assert exc.value.code == "rate_limited"


def test_search_refuses_paused_source():
    with pytest.raises(StockError) as exc:
        search_stock("ocean", "image", sources=["pixabay"],
                     opener=_opener_json({}))
    assert exc.value.code == "source_not_available"


# ---------------------------------------------------------------- import

def test_import_openverse_cc0_deposits_with_rights_proof(tmp_path):
    png = _png_bytes()
    result = import_stock(
        tmp_path, "proj1", source="openverse", source_id="abc-123",
        kind="image", opener=_opener_json(OPENVERSE_IMAGE),
        download_opener=lambda url, timeout: png)
    assert result["sha256"] == hashlib.sha256(png).hexdigest()
    assert result["licence"]["code"] == "cc0"
    assert result["credit_required"] is False
    rights = result["rights"]
    assert rights["source"] == "Openverse"
    assert rights["author"] == "Jane Doe"
    assert rights["licence"] == "cc0 1.0"
    assert rights["source_url"] == "https://example.org/page/ocean"
    assert rights["retrieved_at"]


def test_import_refused_when_licence_changed_to_nc(tmp_path):
    # À la recherche c'était CC0 ; à la revérification, NC : refus
    # avant téléchargement (download_opener ne doit pas être appelé).
    def forbidden(url, timeout):
        raise AssertionError("téléchargement interdit")
    with pytest.raises(StockError) as exc:
        import_stock(tmp_path, "proj1", source="openverse",
                     source_id="nc-1", kind="image",
                     opener=_opener_json(OPENVERSE_NC),
                     download_opener=forbidden)
    assert exc.value.code == "licence_refused"


def test_import_wikimedia_sa_refused_without_allow(tmp_path):
    with pytest.raises(StockError) as exc:
        import_stock(tmp_path, "proj1", source="wikimedia",
                     source_id="File:Earth.webm", kind="video",
                     opener=_opener_json(
                         _commons_payload("CC BY-SA 4.0")),
                     download_opener=lambda url, timeout: b"x" * 2048)
    assert exc.value.code == "licence_refused"


def test_import_pixabay_pause_refused(tmp_path):
    with pytest.raises(StockError) as exc:
        import_stock(tmp_path, "proj1", source="pixabay",
                     source_id="1", kind="image")
    assert exc.value.code == "source_not_available"
    assert "pause" in exc.value.message_fr

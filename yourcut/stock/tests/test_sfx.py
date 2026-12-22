"""Tests section Effets sonores : auditées seulement, sans réseau.

Fixtures au format réel Openverse audio (source=freesound) ; dépôt
confiné réel sur registre temporaire pour l'import + preuve.
"""

import hashlib
import json

import pytest

from yourcut.stock.clients import StockError
from yourcut.stock.sfx import (
    SFX_SOURCES, connectable_sfx_sources, import_sfx, search_sfx,
    sfx_catalogue, validate_soundkit_proof,
)

WHOOSH_CC0 = {
    "id": "sfx-1", "title": "Deep whoosh", "creator": "Ada",
    "license": "cc0", "license_version": "1.0",
    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
    "url": "https://cdn.freesound.org/previews/1/1_2-hq.mp3",
    "foreign_landing_url": "https://freesound.org/people/Ada/sounds/1/",
    "source": "freesound", "duration": 1200, "filetype": "mp3",
}


def _opener_json(payload, seen=None):
    def opener(url, timeout):
        if seen is not None:
            seen.append(url)
        return json.dumps(payload).encode()
    return opener


def _mp3_bytes():
    # En-tête ID3 + trames factices > 1 Ko (sniff dépôt = audio).
    return b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 600


# ---------------------------------------------------------------- catalogue

def test_catalogue_seule_source_auditee_connectable():
    assert [s.id for s in connectable_sfx_sources()] == \
        ["openverse-freesound-cc0"]
    by_id = {s.id: s for s in SFX_SOURCES}
    # À auditer : listées, jamais connectables.
    for sid in ("freesound-api", "wikimedia-commons-audio", "mixkit-sfx",
                "videvo-sfx", "youtube-audio-library-sfx", "uppbeat-sfx",
                "lasonotheque", "elevenlabs-sfx", "voicy"):
        assert by_id[sid].audit == "a_auditer_non_connectable", sid
        assert by_id[sid].connectable is False, sid
    # Pixabay : pause distincte, non connectable.
    assert by_id["pixabay-sfx"].audit == "pause_non_connectable"
    assert by_id["pixabay-sfx"].connectable is False
    cat = sfx_catalogue()
    assert cat["schema"] == "yourcut.sfx-catalogue/1"
    assert "whoosh" in cat["presets"]


def test_catalogue_verdicts_audits_2026_12_22():
    by_id = {s.id: s for s in SFX_SOURCES}
    verdicts = {
        # Sélection CC0 à embarquer avec preuve, pas connectable.
        "soundkit-cc0": "selection_cc0_a_embarquer_non_connectable",
        # Packs optionnels au catalogue.
        "wyzowl-sfx-kit": "pack_optionnel_non_connectable",
        "kenney-ui-audio": "pack_optionnel_non_connectable",
        "plinkfx": "pack_optionnel_non_connectable",
        "meta-oculus-audio-pack": "pack_optionnel_non_connectable",
        # Moteurs externe / séparé.
        "mirli-soundbox": "moteur_externe_optionnel_non_connectable",
        "openshot": "moteur_separe_gpl_non_connectable",
        # BYOK, pas le cœur.
        "lotsofsounds": "byok_non_connectable",
        "soundza-api": "byok_non_connectable",
        # Refusés.
        "arnofaure-free-sfx": "refuse_non_connectable",
        "materialfoundry": "refuse_non_connectable",
        "fiehrfly": "refuse_non_connectable",
        "muses": "refuse_non_connectable",
        # Découverte seulement.
        "github-topics-sfx": "decouverte_seulement_non_connectable",
    }
    for sid, audit in verdicts.items():
        assert by_id[sid].audit == audit, sid
        assert by_id[sid].connectable is False, sid
        assert by_id[sid].note_fr, sid
    # Invariant : seul Freesound CC0 est connectable en direct,
    # tout le reste se termine par non_connectable.
    for s in SFX_SOURCES:
        if s.connectable:
            assert s.id == "openverse-freesound-cc0"
        else:
            assert s.audit.endswith("non_connectable"), s.id
    # Motifs de refus consignés, pas juste un statut.
    assert "anti-vente" in by_id["arnofaure-free-sfx"].note_fr
    assert "zip mort" in by_id["arnofaure-free-sfx"].note_fr
    assert "non garanties" in by_id["materialfoundry"].note_fr
    assert "non identifié" in by_id["fiehrfly"].note_fr
    assert "NC bloqués" in by_id["mirli-soundbox"].note_fr
    assert "jamais lié" in by_id["openshot"].note_fr
    assert "320" in by_id["wyzowl-sfx-kit"].nom
    # SoundKit : aucun fichier embarqué dans ce lot, dit honnêtement.
    integ = sfx_catalogue()["integration_soundkit"]
    assert integ["fichiers_embarques"] == 0
    assert integ["licence_exigee"] == "CC0-1.0"
    assert "sha256" in integ["champs_preuve_requis"]


def test_validate_soundkit_proof_fail_closed():
    good = {
        "fichier": "ui-click.wav",
        "source": "soundza/soundkit",
        "source_url": "https://github.com/soundza/soundkit",
        "commit": "0123456789abcdef0123456789abcdef01234567",
        "licence": "CC0-1.0",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "auteur": "Soundza (créateurs CC0)",
        "date_recuperation": "2026-12-22",
        "sha256": "ab" * 32,
    }
    assert validate_soundkit_proof(good) == []
    # Champ manquant, licence API non CC0, hash/commit mal formés,
    # autre source : tout refuse l'embarquement.
    assert validate_soundkit_proof({**good, "sha256": ""})
    assert validate_soundkit_proof({**good, "licence": "Soundza"})
    assert validate_soundkit_proof({**good, "licence": "CC-BY-4.0"})
    assert validate_soundkit_proof({**good, "sha256": "xyz"})
    assert validate_soundkit_proof({**good, "commit": "main"})
    assert validate_soundkit_proof({**good, "source": "soundza-api"})
    assert validate_soundkit_proof(None)


# ---------------------------------------------------------------- recherche

def test_search_sfx_filtre_api_et_garde_fous_client():
    seen = []
    payload = {"result_count": 5, "results": [
        WHOOSH_CC0,
        {**WHOOSH_CC0, "id": "nc", "license": "by-nc"},
        {**WHOOSH_CC0, "id": "sa", "license": "by-sa",
         "license_version": "4.0"},
        {**WHOOSH_CC0, "id": "jam", "source": "jamendo"},
        {**WHOOSH_CC0, "id": "by", "license": "by",
         "license_version": "4.0"},
    ]}
    found = search_sfx("whoosh", opener=_opener_json(payload, seen))
    # Filtres API : Freesound + CC0 seulement par défaut.
    assert "source=freesound" in seen[0]
    assert "license=cc0%2Cpdm" in seen[0]
    assert [r["source_id"] for r in found["results"]] == ["sfx-1"]
    assert found["results"][0]["kind"] == "sfx"
    assert found["results"][0]["provenance"] == "freesound"
    reasons = " ".join(f["reason_fr"] for f in found["filtered"])
    assert "NC" in reasons and "SA" in reasons
    assert "Provenance" in reasons  # jamendo écarté malgré CC0
    assert len(found["filtered"]) == 4  # NC, SA, jamendo, BY sans accord


def test_search_sfx_ccby_seulement_sur_accord_avec_credit():
    payload = {"result_count": 1, "results": [
        {**WHOOSH_CC0, "license": "by", "license_version": "4.0"}]}
    assert search_sfx("whoosh",
                      opener=_opener_json(payload))["results"] == []
    found = search_sfx("whoosh", allow_ccby=True,
                       opener=_opener_json(payload))
    assert len(found["results"]) == 1
    assert found["results"][0]["licence"]["credit_required"]
    assert "Ada" in found["results"][0]["credit_line"]


def test_search_sfx_vide_refusee():
    with pytest.raises(StockError) as exc:
        search_sfx("  ", opener=_opener_json({}))
    assert exc.value.code == "invalid_argument"


# ---------------------------------------------------------------- import

def test_import_sfx_cc0_preuve_hash_credit(tmp_path):
    data = _mp3_bytes()
    result = import_sfx(
        tmp_path, "proj1", source_id="sfx-1",
        opener=_opener_json(WHOOSH_CC0),
        download_opener=lambda url, timeout: data)
    assert result["kind"] == "sfx"
    assert result["sfx_source"] == "openverse-freesound-cc0"
    assert result["sha256"] == hashlib.sha256(data).hexdigest()
    assert result["licence"]["code"] == "cc0"
    assert result["credit_required"] is False
    rights = result["rights"]
    assert rights["source"] == "Openverse (freesound)"
    assert rights["author"] == "Ada"
    assert rights["licence"] == "cc0 1.0"
    assert rights["retrieved_at"]


def test_import_sfx_refuse_avant_telechargement(tmp_path):
    def forbidden(url, timeout):
        raise AssertionError("téléchargement interdit")
    # Licence devenue NC à la relecture.
    with pytest.raises(StockError) as exc:
        import_sfx(tmp_path, "proj1", source_id="nc",
                   opener=_opener_json({**WHOOSH_CC0, "license": "by-nc"}),
                   download_opener=forbidden)
    assert exc.value.code == "licence_refused"
    # SA : jamais dans la section SFX (aucun allow_sa).
    with pytest.raises(StockError) as exc:
        import_sfx(tmp_path, "proj1", source_id="sa",
                   opener=_opener_json(
                       {**WHOOSH_CC0, "license": "by-sa",
                        "license_version": "4.0"}),
                   download_opener=forbidden)
    assert exc.value.code == "licence_refused"
    # Provenance re-provenancée hors Freesound.
    with pytest.raises(StockError) as exc:
        import_sfx(tmp_path, "proj1", source_id="jam",
                   opener=_opener_json({**WHOOSH_CC0, "source": "jamendo"}),
                   download_opener=forbidden)
    assert exc.value.code == "provenance_refused"

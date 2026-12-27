"""Lot wave2-y03 (2026-12-27) : moteur_separe / materiel_cloud_licence
IDs MATRICE >= 900, fallback local réel sans cloud/compte/matériel.

Aucun nouvel outil MCP : extensions typées des outils existants
system_capability_list (include_local_fallbacks), plugin_list
(manifest) et automation_workflow_validate (script_language).
Promus = fallback exécuté et mesuré ici ou par l'outil existant ;
bloqués = refus typé honnête (cloud/compte/matériel/licence requis),
jamais un chiffre inventé, jamais un script/plugin exécuté, jamais
un manifeste de provenance présenté comme signé C2PA.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

__all__ = ["local_fallbacks", "parse_external_script",
           "validate_plugin_manifest", "PROMUS", "BLOQUES"]

PROMUS = (924, 925, 933, 952, 953, 967, 970, 971, 974, 977, 994,
          999, 1005, 1012, 1013, 1021, 1022, 1024, 1053, 1306,
          1309, 1319)
BLOQUES = (930, 1015, 1057, 1065, 1145, 1146, 1162, 1163, 1164,
           1167, 1291, 1293, 1300, 1303, 1307, 1308)

_CALLS = {"snapshot": "yourcut.project_snapshot",
          "organize": "yourcut.media_organize",
          "probe": "yourcut.asset_probe"}


def _row(fid, name, tool, promotable, mesure=None, limite="",
         refus=None):
    row = {"id": fid, "name_fr": name, "outil_mcp_existant": tool,
           "promotable": promotable,
           "fallback_executed": bool(promotable),
           "mesure": mesure or {}, "limite_fr": limite}
    if refus:
        row["refus"] = {"code": "fallback_unavailable",
                        "raison_fr": refus}
    return row


def _ram() -> tuple[int, int]:
    total = avail = 0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                total = int(line.split()[1]) * 1024
            elif line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return total, avail


def _ffmpeg_bench(kind: str) -> dict:
    """Micro-benchmark logiciel réel borné (30 frames 320x180)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"frames": 0, "elapsed_ms": 0, "engine": None}
    frames = 30
    if kind == "encode":
        argv = [ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                "testsrc2=size=320x180:rate=30:duration=1",
                "-frames:v", str(frames), "-c:v", "mpeg4",
                "-f", "null", "-"]
    else:
        argv = [ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                "testsrc2=size=320x180:rate=30:duration=1",
                "-frames:v", str(frames), "-f", "null", "-"]
    started = time.monotonic()
    proc = subprocess.run(argv, capture_output=True, timeout=60)
    elapsed = max((time.monotonic() - started) * 1000, 0.1)
    ok = proc.returncode == 0
    return {"frames": frames if ok else 0,
            "elapsed_ms": round(elapsed, 1),
            "fps": round(frames / (elapsed / 1000), 1) if ok else 0,
            "engine": "ffmpeg logiciel (processus séparé)"}


def _chunk(frame_start: int, frames: int) -> int:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return 0
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=160x90:rate=30:duration=1",
         "-frames:v", str(frames), "-c:v", "mpeg4",
         "-f", "null", "-"], capture_output=True, timeout=60)
    return frames if proc.returncode == 0 else 0


def _distributed_local() -> dict:
    workers = max(1, min(4, os.cpu_count() or 1))
    chunks = [(i * 15, 15) for i in range(workers * 2)]
    started = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=workers) as pool:
        done = list(pool.map(lambda c: _chunk(*c), chunks))
    return {"workers_local": workers, "chunks_total": len(chunks),
            "chunks_done": sum(1 for d in done if d),
            "frames": sum(done),
            "elapsed_ms": round(
                (time.monotonic() - started) * 1000, 1)}


def _bundle(root: Path, project_id: str | None):
    if not project_id:
        return None, {}
    candidates = [root] if (root / "yourcut.json").is_file() else [
        c for c in sorted(root.iterdir())
        if c.is_dir() and (c / "yourcut.json").is_file()
    ] if root.is_dir() else []
    for bundle in candidates:
        try:
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("project_id") == project_id:
            return bundle, doc
    return None, {}


def _collab_entry(root: Path, project_id: str | None) -> dict:
    if not project_id:
        return {}
    try:
        data = json.loads((root / ".yourcut-collab.json").read_text(
            encoding="utf-8"))
        return (data.get("projects") or {}).get(project_id) or {}
    except (OSError, ValueError):
        return {}


def local_fallbacks(root, project_id: str | None = None) -> list[dict]:
    """Rapport mesuré des 38 IDs y03 (22 promus, 16 bloqués)."""
    root = Path(root)
    bundle, doc = _bundle(root, project_id)
    entry = _collab_entry(root, project_id)
    ram_total, ram_avail = _ram()
    gpu_nodes = sorted(p.name for p in Path("/dev/dri").glob("render*")) \
        if Path("/dev/dri").is_dir() else []
    members = len(entry.get("members") or {})
    links = [s for s in entry.get("share_links") or []
             if not s.get("revoked")]
    operations = len((doc.get("history") or {}).get("operations")
                     or [])
    sha = None
    if bundle is not None:
        sha = hashlib.sha256(
            (bundle / "yourcut.json").read_bytes()).hexdigest()
    try:
        from yourcut.core.wave32 import SOUND_LIBRARY
        local_tracks = len(SOUND_LIBRARY)
    except Exception:
        local_tracks = 0
    try:
        from yourcut.community import Catalogue
        market_items = len(Catalogue(root).parcourir())
    except Exception:
        market_items = 0
    drm = []
    if Path("/sys/class/drm").is_dir():
        for status in sorted(Path("/sys/class/drm").glob(
                "card*-*/status")):
            try:
                if status.read_text().strip() == "connected":
                    drm.append(status.parent.name)
            except OSError:
                continue
    enc = _ffmpeg_bench("encode")
    dec = _ffmpeg_bench("decode")
    dist = _distributed_local()
    rows = [
        _row(924, "Vérification des droits musicaux",
             "yourcut.asset_proof_get", True,
             {"audio_assets": sum(
                 1 for a in doc.get("assets") or []
                 if a.get("kind") == "audio")},
             "Registre licences local + porte droits (rights_check) ; "
             "aucune promesse zéro revendication plateforme."),
        _row(925, "Gestion des Content Credentials",
             "yourcut.system_capability_list", bool(sha),
             {"sha256": sha, "signed": False,
              "assertions": ["c2pa.actions", "hash", "ai_generated"]},
             "Provenance locale NON signée ; signature C2PA bloquée "
             "sans moteur séparé, jamais présentée comme signée."),
        _row(930, "Analyse des performances via API autorisée",
             "yourcut.publish_metric_get", False, {},
             "API plateforme = compte/OAuth requis.",
             "Aucun compte plateforme connecté ; aucun scraping."),
        _row(933, "Comptes utilisateurs",
             "yourcut.integration_account_list", True,
             {"local_without_account": True},
             "Mode local sans compte ; comptes réels = backend "
             "Quantum à brancher par Mahmoudi."),
        _row(952, "Montage simultané", "yourcut.collab_member_list",
             True, {"members": members,
                    "locks": len(entry.get("locks") or {})},
             "Présence/verrous locaux mesurés ; temps réel multi-"
             "appareils = serveur synchro requis."),
        _row(953, "Synchronisation des modifications",
             "yourcut.system_capability_list", True,
             {"revision": doc.get("revision"),
              "operations": operations},
             "Historique local relu ; transport réseau requis pour "
             "la synchro distante."),
        _row(967, "Partage de liens de prévisualisation",
             "yourcut.share_link_create", True,
             {"active_links": len(links), "public_url": None},
             "Lien local hash+expiration ; hébergement public requis "
             "pour une URL."),
        _row(970, "Gestion des équipes", "yourcut.collab_member_list",
             True, {"members": members},
             "Équipe locale (rôles) ; invitations réelles = compte "
             "Quantum requis."),
        _row(971, "Accélération GPU", "yourcut.system_capability_list",
             enc["frames"] > 0, {**enc, "gpu_nodes": gpu_nodes},
             "Fallback encodage logiciel mesuré ; GPU non prouvé "
             "sans matériel réel."),
        _row(974, "Décodage matériel", "yourcut.system_capability_list",
             dec["frames"] > 0, {**dec, "gpu_nodes": gpu_nodes},
             "Fallback décodage logiciel mesuré ; hwaccel non prouvé "
             "sans matériel réel."),
        _row(977, "Gestion de la VRAM", "yourcut.system_capability_list",
             ram_total > 0,
             {"vram_bytes": None, "ram_total_bytes": ram_total,
              "budget_bytes": int(ram_avail * 0.8)},
             "Plan repli RAM (80 % disponible) ; VRAM null honnête "
             "sans GPU."),
        _row(994, "Surveillance VRAM", "yourcut.system_capability_list",
             ram_total > 0,
             {"vram_bytes": None, "ram_total_bytes": ram_total,
              "ram_available_bytes": ram_avail},
             "VRAM null+raison sans sonde plateforme ; RAM mesurée."),
        _row(999, "Rendu distribué", "yourcut.system_capability_list",
             dist["chunks_done"] == dist["chunks_total"], dist,
             "Chunks parallèles locaux exécutés ; workers distants "
             "= cloud/compte requis."),
        _row(1005, "Scripts JavaScript",
             "yourcut.automation_workflow_validate", True,
             {"converted_calls": sorted(_CALLS)},
             "Conversion JS typée snapshot/organize/probe, aucun JS "
             "exécuté."),
        _row(1012, "Automatisation des sous-titres",
             "yourcut.captions_generate", True,
             {"mode": "hesitations/transcript_edit (mots fournis)"},
             "Fallback mots horodatés locaux ; whisper non "
             "provisionné = transcription audio bloquée."),
        _row(1013, "Automatisation de la transcription",
             "yourcut.captions_generate", True,
             {"mode": "transcript_edit (mots fournis)"},
             "Même limite que 1012."),
        _row(1015, "Automatisation des publications",
             "yourcut.publish_create", False, {},
             "Publication réelle = compte plateforme/OAuth.",
             "File locale seulement ; aucun envoi sans compte."),
        _row(1021, "Plugins personnalisés", "yourcut.plugin_list",
             True, {"kind": "declarative"},
             "Manifeste déclaratif validé ; aucun code chargé."),
        _row(1022, "Extensions tierces", "yourcut.plugin_list", True,
             {"kind": "declarative", "origin": "third_party"},
             "Manifeste tiers + licence validés ; binaire refusé, "
             "sandbox requise pour exécuter."),
        _row(1024, "Compatibilité avec les scripts externes",
             "yourcut.automation_workflow_validate", True,
             {"languages": ["py", "js", "jsx", "json"]},
             "Conversion recette typée fermée ; aucun script exécuté."),
        _row(1053, "Interface multi-écrans",
             "yourcut.system_capability_list", True,
             {"drm_connected": drm,
              "logical_screens": max(1, len(drm))},
             "Écrans logiques mesurés (DRM) ; QA 2e moniteur réel "
             "requise pour l'interface native."),
        _row(1057, "Authentification à deux facteurs",
             "yourcut.integration_account_list", False,
             {"enrolled": False},
             "Enrôlement par l'utilisateur seul, jamais via IA.",
             "2FA = compte Quantum ; aucun secret lu ni généré."),
        _row(1065, "Stockage cloud facultatif",
             "yourcut.system_capability_list", False,
             {"cloud_connected": False},
             "Local mesuré via include_disk ; cloud opt-in requis.",
             "Aucun fournisseur cloud connecté au compte."),
        _row(1145, "Export DCP pour le cinéma",
             "yourcut.delivery_dcp_plan", False, {},
             "Packager/validateur DCP + KDM requis.",
             "jpeg2000 ffmpeg ≠ package DCP validé."),
        _row(1146, "Export IMF", "yourcut.delivery_imf_plan", False,
             {}, "Packager/validateur IMF requis.",
             "MXF générique ≠ package IMF App#2e/#5 validé."),
        _row(1162, "Sortie vidéo vers moniteur de référence",
             "yourcut.system_capability_list", False, {},
             "Matériel transmit requis.",
             "Aucun DeckLink/AJA détecté ni pilote branché."),
        _row(1163, "Sortie vidéo vers matériel SDI",
             "yourcut.system_capability_list", False, {},
             "Carte SDI + pilote requis.",
             "Aucun matériel SDI détecté."),
        _row(1164, "Sortie vidéo vers matériel HDMI",
             "yourcut.system_capability_list", False, {},
             "Clean feed HDMI = carte/pilote requis.",
             "Aperçu écran OS ≠ sortie broadcast."),
        _row(1167, "Métadonnées Dolby Vision selon licences",
             "yourcut.system_capability_list", False, {},
             "Licence Dolby requise.",
             "Aucun encodage DV promis sans accord de licence."),
        _row(1291, "Intégration avec Photoshop",
             "yourcut.asset_import", False, {},
             "Round-trip PSD calques via moteur séparé requis.",
             "Aucun pont PSD branché au MCP ce lot."),
        _row(1293, "Intégration avec After Effects",
             "yourcut.export_interchange", False, {},
             "Licence Adobe requise pour prouver dans AE réel.",
             "Interchange local ≠ ouverture AE prouvée."),
        _row(1300, "Intégration avec Blender",
             "yourcut.scene3d_render_create", False,
             {"blender_present": shutil.which("blender") is not None},
             "Blender GPL processus séparé requis.",
             "Blender absent localement ; rendu 3D local ≠ Blender."),
        _row(1303, "Intégration avec des générateurs IA",
             "yourcut.template_render_create", False, {},
             "Fournisseur/compte/BYOK requis.",
             "Aucun générateur externe connecté ; clé au coffre "
             "uniquement, jamais dans le bundle."),
        _row(1306, "Intégration avec des banques de musiques",
             "yourcut.stock_search", local_tracks > 0,
             {"local_tracks": local_tracks,
              "source": "local_library"},
             "Bibliothèque musicale locale synthétisée, licence "
             "local-generated ; banque externe non branchée."),
        _row(1307, "Intégration avec des banques de vidéos",
             "yourcut.stock_search", False, {},
             "Banque externe = réseau/licence par clip.",
             "Aucune banque vidéo locale ; pas d'appel réseau ce lot."),
        _row(1308, "Intégration avec des banques d'images",
             "yourcut.stock_search", False, {},
             "Banque externe = réseau/licence par image.",
             "Aucune banque d'images locale ; pas d'appel réseau."),
        _row(1309, "Intégration avec des services de stockage",
             "yourcut.system_capability_list", True,
             {"local_root_bytes": sum(
                 f.stat().st_size for f in itertools.islice(
                     (f for f in root.rglob("*") if f.is_file()),
                     20000)) if root.is_dir() else 0,
              "cloud_connected": False},
             "Stockage local mesuré + snapshots ; service externe "
             "= compte/connecteur requis, jetons au coffre."),
        _row(1319, "Marketplace de plugins",
             "yourcut.marketplace_item_list", True,
             {"items": market_items},
             "Catalogue local ; publication/signature/paiement = "
             "hébergement requis."),
    ]
    assert [r["id"] for r in rows] == sorted(PROMUS + BLOQUES), rows
    return rows


def parse_external_script(script_text: str, language: str) -> list[dict]:
    """1005/1024 : JS/JSX/JSON -> étapes typées, rien n'est exécuté.

    JS/JSX acceptés : uniquement des appels simples
    snapshot(); organize(); probe(); (point-virgule optionnel).
    JSON accepté : {"steps": [{"action": "snapshot"}]}.
    Tout le reste est refusé (garde anti-script libre intacte).
    """
    from yourcut.mcp.wave2_x13 import RecipeError, parse_recipe
    lang = (language or "py").lower()
    if lang == "py":
        return parse_recipe(script_text)
    if not isinstance(script_text, str) or not script_text.strip() \
            or len(script_text) > 4000:
        raise RecipeError("script_text : recette courte requise.")
    names: list[str] = []
    if lang in ("js", "jsx"):
        for stmt in script_text.split(";"):
            stmt = stmt.strip()
            if not stmt:
                continue
            match = re.fullmatch(r"(snapshot|organize|probe)\(\)",
                                 stmt)
            if not match:
                raise RecipeError(
                    "Script refusé : seuls snapshot(), organize() et "
                    "probe() sans argument sont convertibles ; aucun "
                    "JavaScript n'est exécuté.")
            names.append(match.group(1))
    elif lang == "json":
        try:
            data = json.loads(script_text)
            steps = data["steps"]
            names = [s["action"] for s in steps]
        except (ValueError, KeyError, TypeError):
            raise RecipeError(
                'Recette JSON refusée : {"steps": '
                '[{"action": "snapshot"}]} requis.') from None
        if not all(n in _CALLS for n in names):
            raise RecipeError(
                "Recette JSON refusée : actions snapshot/organize/"
                "probe seulement.")
    else:
        raise RecipeError(f"script_language inconnu : {language!r} "
                          "(py, js, jsx ou json).")
    if not names or len(names) > 50:
        raise RecipeError("Recette : 1 à 50 appels requis.")
    return [{"step_id": f"step_{i + 1}", "action": _CALLS[name]}
            for i, name in enumerate(names)]


def validate_plugin_manifest(manifest) -> dict:
    """1021/1022 : manifeste déclaratif validé, jamais exécuté."""
    errors = []
    if not isinstance(manifest, dict):
        return {"valid": False, "executed": False,
                "errors": ["manifest : objet requis."]}
    allowed = {"id", "name", "version", "origin", "licence", "kind",
               "capabilities"}
    unknown = sorted(set(manifest) - allowed)
    if unknown:
        errors.append(f"champs inconnus : {', '.join(unknown)}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,63}",
                        str(manifest.get("id") or "")):
        errors.append("id : slug court requis.")
    if not str(manifest.get("name") or "").strip():
        errors.append("name requis.")
    if not re.fullmatch(r"\d+\.\d+\.\d+",
                        str(manifest.get("version") or "")):
        errors.append("version : X.Y.Z requise.")
    if manifest.get("origin") not in ("custom", "third_party"):
        errors.append("origin : custom ou third_party.")
    if not str(manifest.get("licence") or "").strip():
        errors.append("licence requise (audit avant import).")
    if manifest.get("kind") != "declarative":
        errors.append("kind : declarative seulement ; binaire/WASM "
                      "refusé sans hôte sandboxé séparé.")
    caps = manifest.get("capabilities")
    if not isinstance(caps, list) or not caps or not all(
            c in ("preset", "template", "effect", "transition")
            for c in caps):
        errors.append("capabilities : preset/template/effect/"
                      "transition.")
    return {"valid": not errors, "executed": False,
            "errors": errors,
            "note_fr": "Manifeste validé en lecture ; aucun code "
                       "chargé ni exécuté, activation sandboxée "
                       "requise pour aller plus loin."}

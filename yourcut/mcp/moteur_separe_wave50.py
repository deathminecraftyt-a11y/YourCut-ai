"""Lot wave50 (2026-12-27) — moteur_separe 910/925/1005/1011/
1012/1013/1021/1022/1024/1145/1146 : sonde réelle des moteurs.

Aucun nouvel outil MCP : l'état est exposé par l'outil existant
``yourcut.system_capability_list``. Branchements réels par des
outils existants quand le moteur local est présent : 910 via
``yourcut.thumbnail_generate`` (ffmpeg/previews) et 1011 via
``yourcut.render_batch_create`` (ffmpeg, presets fermés).

Moteur absent ou non branché = refus typé
``engine_unavailable``, ``promotable=False`` : jamais présenté
comme disponible, jamais de faux fichier (pas de C2PA non signé
présenté comme signé, pas de DCP/IMF sans packager/validateur,
aucun script/plugin exécuté). La sonde mesure l'appareil
(binaires, modules, provisionnement captions, index plugins),
elle ne code aucun verdict en dur.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
from pathlib import Path

__all__ = ["moteur_separe_wave50_status", "IDS"]

IDS = (910, 925, 1005, 1011, 1012, 1013, 1021, 1022, 1024,
       1145, 1146)


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _captions_provisioned() -> bool:
    python = os.environ.get("YOURCUT_CAPTIONS_PYTHON", "")
    model = os.environ.get("YOURCUT_CAPTIONS_MODEL_DIR", "")
    return bool(python and Path(python).is_file()
                and model and Path(model).is_dir())


def _plugin_packages() -> int:
    index = (Path(__file__).resolve().parents[2]
             / "plugins" / "index.json")
    try:
        data = json.loads(index.read_text(encoding="utf-8"))
        return len(data.get("packages") or [])
    except (OSError, ValueError):
        return 0


def _refus(fid, name_fr, tool, engine, raison_fr, limite_fr):
    return {
        "id": fid, "name_fr": name_fr, "statut_matrice":
        "moteur_separe", "outil_matrice": tool,
        "moteur_requis": engine, "moteur_present": False,
        "branche": False, "promotable": False,
        "refus": {"code": "engine_unavailable",
                  "raison_fr": raison_fr},
        "limite_fr": limite_fr,
    }


def _branche(fid, name_fr, tool, engine, outil_mcp, limite_fr,
             promotable=True):
    return {
        "id": fid, "name_fr": name_fr, "statut_matrice":
        "moteur_separe", "outil_matrice": tool,
        "moteur_requis": engine, "moteur_present": True,
        "branche": True, "promotable": promotable,
        "outil_mcp_existant": outil_mcp,
        "limite_fr": limite_fr,
    }


def moteur_separe_wave50_status() -> list[dict]:
    """État mesuré des 11 IDs wave50, refus typés si absent."""
    ffmpeg = shutil.which("ffmpeg") is not None
    ffprobe = shutil.which("ffprobe") is not None
    captions = _captions_provisioned()
    c2pa = (_module_present("c2pa")
            or shutil.which("c2patool") is not None)
    node = shutil.which("node") is not None
    packages = _plugin_packages()
    dcp = any(shutil.which(b) for b in
              ("asdcp-wrap", "opendcp_mxf", "opendcp_xml"))
    imf = any(shutil.which(b) for b in
              ("asdcp-wrap", "photon", "imftool"))
    out = []
    # 910 : extraction de frame réelle déjà branchée.
    if ffmpeg:
        out.append(_branche(
            910, "Génération de miniatures",
            "yourcut.publish.thumbnail_generate",
            "ffmpeg (processus séparé) + previews",
            "yourcut.thumbnail_generate",
            "Miniature = frame extraite de l'asset à at_ms, "
            "largeur bornée 90..2160, png/jpeg/gif, publiée "
            "dans le bundle (id+sha256) ; pas de génération "
            "IA d'image ni de titre incrusté, safe-zone "
            "plateforme non prouvée ce lot."))
    else:
        out.append(_refus(
            910, "Génération de miniatures",
            "yourcut.publish.thumbnail_generate", "ffmpeg",
            "ffmpeg absent localement ; aucune extraction de "
            "frame possible.",
            "Aucune miniature prétendue, non promouvable."))
    # 925 : jamais un plan présenté comme signé.
    out.append(_refus(
        925, "Gestion des Content Credentials",
        "yourcut.publish.content_credentials",
        "moteur C2PA séparé (signature + vérification)",
        ("C2PA détecté mais aucun adaptateur MCP YourCut ne "
         "le branche (aucun nouvel outil autorisé ce lot)."
         if c2pa else
         "Aucun moteur C2PA local (module c2pa et c2patool "
         "absents) ; seul un manifeste de provenance non "
         "signé existe en simulation catalogue."),
        "Aucun export présenté comme signé C2PA, "
        "non promouvable."))
    # 1005/1024 : garde anti-script, aucun convertisseur sandboxé.
    for fid, name, tool in (
            (1005, "Scripts JavaScript",
             "yourcut.script_recipe_import"),
            (1024, "Compatibilité avec les scripts externes",
             "yourcut.script_recipe_convert")):
        out.append(_refus(
            fid, name, tool,
            "convertisseur séparé script -> recette typée "
            "sandboxé",
            ("Node présent mais aucun convertisseur "
             "script->recette branché ; yourcut/mcp/guard.py "
             "interdit run_script/script.* et aucun script "
             "n'est exécuté."
             if node else
             "Aucun moteur JS ni convertisseur script->recette "
             "local ; guard.py interdit run_script/script.*."),
            "Conversion .jsx/.js/.py en recette du catalogue "
            "fermé + approbation à construire, "
            "non promouvable."))
        if fid == 1005:
            # 1011/1012/1013 s'insèrent entre 1005 et 1024
            # dans l'ordre MATRICE.
            if ffmpeg and ffprobe:
                out.append(_branche(
                    1011, "Automatisation des conversions",
                    "yourcut.conversion_batch_create",
                    "ffmpeg (processus séparé) + presets fermés",
                    "yourcut.render_batch_create",
                    "Lot de 1 à 8 rendus/conversions du projet "
                    "vers des presets du catalogue fermé (ou "
                    "user-*), une approbation pour le lot "
                    "exact, job + QA probe par fichier ; pas "
                    "de conversion de fichier arbitraire hors "
                    "projet ni de preset libre."))
            else:
                out.append(_refus(
                    1011, "Automatisation des conversions",
                    "yourcut.conversion_batch_create", "ffmpeg",
                    "ffmpeg/ffprobe absent localement.",
                    "Aucune conversion prétendue, "
                    "non promouvable."))
            for cid, cname, ctool in (
                    (1012, "Automatisation des sous-titres",
                     "yourcut.subtitles_automate"),
                    (1013, "Automatisation de la transcription",
                     "yourcut.automation_transcribe")):
                if captions:
                    out.append(_branche(
                        cid, cname, ctool,
                        "faster-whisper provisionné hôte",
                        "yourcut.captions_generate",
                        "Provisionnement détecté ; promotion "
                        "seulement après appel MCP réel prouvé "
                        "sur cet appareil, pas sur la sonde.",
                        promotable=False))
                else:
                    out.append(_refus(
                        cid, cname, ctool,
                        "faster-whisper provisionné hôte",
                        "Venv/poids faster-whisper non "
                        "provisionnés (YOURCUT_CAPTIONS_PYTHON "
                        "/ YOURCUT_CAPTIONS_MODEL_DIR absents "
                        "ou invalides) ; "
                        "yourcut.captions_generate refuse "
                        "engine_unavailable avant approbation, "
                        "rien n'est téléchargé.",
                        "Code captions présent mais moteur "
                        "absent : aucune transcription "
                        "prétendue, non promouvable."))
    # 1021/1022 : lecture seule plugin_list, aucun chargement.
    for fid, name, tool in (
            (1021, "Plugins personnalisés",
             "yourcut.plugin_register"),
            (1022, "Extensions tierces",
             "yourcut.plugin_import_third_party")):
        out.append(_refus(
            fid, name, tool,
            "moteur séparé sandboxé (WASM/helper-host) + "
            "approbation d'activation",
            f"Aucun chargeur sandboxé branché ; "
            f"plugins/index.json packages={packages}, "
            f"yourcut.plugin_list est en lecture seule et "
            f"aucun code tiers n'est chargé, signé ou audité.",
            "Enregistrement/import + audit licence/signature "
            "à construire, jamais en processus, "
            "non promouvable."))
    # 1145/1146 : encodeur JPEG2000/MXF ffmpeg ≠ package cinéma.
    out.append(_refus(
        1145, "Export DCP pour le cinéma",
        "yourcut.delivery_dcp_plan",
        "moteur DCP séparé (JPEG2000-XYZ, CPL/PKL, KDM coffre)",
        ("Packager DCP détecté mais aucun adaptateur MCP "
         "YourCut ne le branche (aucun nouvel outil ce lot)."
         if dcp else
         "Aucun packager/validateur DCP local (asdcp/"
         "opendcp absents) ; l'encodeur jpeg2000 de ffmpeg, "
         "s'il existe, ne produit ni CPL/PKL ni KDM."),
        "Aucun DCP prétendu, non promouvable."))
    out.append(_refus(
        1146, "Export IMF",
        "yourcut.delivery_imf_plan",
        "moteur IMF séparé (MXF JPEG2000, CPL, validateur)",
        ("Outil IMF détecté mais aucun adaptateur MCP "
         "YourCut ne le branche (aucun nouvel outil ce lot)."
         if imf else
         "Aucun packager/validateur IMF local ; le muxer "
         "MXF générique de ffmpeg ne produit ni CPL "
         "App#2e/App#5 ni package validé."),
        "Aucun IMF prétendu, non promouvable."))
    out.sort(key=lambda row: IDS.index(row["id"]))
    assert [row["id"] for row in out] == list(IDS), out
    return out

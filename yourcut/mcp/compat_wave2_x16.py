"""Lot wave2-x16 (2026-12-27) — compatibilités MATRICE 1092-1104.

Branchement MCP réel via l'outil existant
``yourcut.system_capability_list`` (aucun nouvel outil) :
mesure relue dans le repo (manifest PWA, breakpoints et cibles
tactiles CSS, handlers Pointer Events JS, packaging Android,
icône Apple) et sur cette machine (nœuds vidéo / cartes audio
comptés en lecture seule, sans numéro de série ni chemin
d'appareil), plus mappings d'entrée bornés et whitelistés pour
les IDs jusqu'ici ``a_creer`` : stylet pression/tilt (1097),
surface de contrôle jog/shuttle/boutons (1098), clavier de
montage et conflits (1099), plan moniteurs externes (1100).

Limite honnête : aucun appareil réel (Android, iPadOS,
tablette, écran tactile, souris, tablette graphique, surface,
clavier dédié, moniteur externe, carte d'acquisition, caméra
pro, micro USB, interface audio) n'est testé par ce lot.
``promotable`` reste donc False pour les 13 IDs : code et
mesure prouvés via MCP, compatibilité appareil non prouvée.
Aucune commande shell, aucun pilote MIDI/HID, aucune capture.
"""
from __future__ import annotations

import json
import platform
import re
from pathlib import Path

__all__ = ["compat_wave2_x16_report", "IDS"]

IDS = tuple(range(1092, 1105))
_REPO = Path(__file__).resolve().parents[2]

_NOMS = {
    1092: "Compatibilité Android",
    1093: "Compatibilité iPadOS",
    1094: "Compatibilité avec les tablettes",
    1095: "Compatibilité avec les écrans tactiles",
    1096: "Compatibilité avec les souris",
    1097: "Compatibilité avec les tablettes graphiques",
    1098: "Compatibilité avec les surfaces de contrôle",
    1099: "Compatibilité avec les claviers de montage",
    1100: "Compatibilité avec les moniteurs externes",
    1101: "Compatibilité avec les cartes d'acquisition",
    1102: "Compatibilité avec les caméras professionnelles",
    1103: "Compatibilité avec les microphones USB",
    1104: "Compatibilité avec les interfaces audio",
}
_LIMITES = {
    1092: "PWA + packaging Android présents et mesurés ; "
          "installation/tactile/lecture non testés sur Android réel.",
    1093: "PWA responsive + icône Apple mesurées ; limites Safari "
          "et stylet non testés sur iPad réel.",
    1094: "Breakpoints tablette mesurés dans le CSS ; aucune "
          "capture ni QA sur tablette réelle.",
    1095: "Cibles tactiles et Pointer Events mesurés ; tap/scrub/"
          "glisser non testés sur écran tactile réel.",
    1096: "Boutons natifs et handlers pointer mesurés ; molette, "
          "drag timeline et clic droit non testés à la souris réelle.",
    1097: "Handler web pressure/tilt + mapping borné prouvés via "
          "MCP ; aucune tablette graphique réelle testée.",
    1098: "Mapping jog/shuttle/boutons whitelisté prouvé via MCP ; "
          "aucun pilote MIDI/HID ni surface réelle testés.",
    1099: "Contrôle de profils et conflits prouvé via MCP ; aucun "
          "clavier de montage dédié réel testé.",
    1100: "Plan d'affectation des écrans prouvé via MCP ; aucune "
          "détection ni aperçu plein écran sur moniteurs réels.",
    1101: "Nœuds vidéo comptés en lecture seule ; aucune capture "
          "HDMI/SDI, latence ni synchro mesurées sur vraie carte.",
    1102: "Nœuds vidéo comptés, non classés ; aucun import ni "
          "capture de caméra professionnelle réelle.",
    1103: "Cartes audio comptées, non classées ; aucun "
          "enregistrement via micro USB réel.",
    1104: "Cartes audio comptées, non classées ; canaux, "
          "monitoring et latence d'interface réelle non mesurés.",
}
_ACTIONS_SURFACE = frozenset({
    "play", "pause", "stop", "record", "mark_in", "mark_out",
    "undo", "redo", "cut", "ripple_delete"})
_ACTIONS_CLAVIER = frozenset({
    "play_forward", "play_reverse", "pause", "mark_in",
    "mark_out", "cut", "ripple_delete", "undo", "redo",
    "zoom_in", "zoom_out", "next_edit", "prev_edit"})


def _mesures_web() -> dict:
    web = _REPO / "yourcut" / "web"
    try:
        manifest = json.loads(
            (web / "manifest.webmanifest").read_text(
                encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    try:
        css = (web / "styles.css").read_text(encoding="utf-8")
    except OSError:
        css = ""
    try:
        js = (web / "editor.js").read_text(encoding="utf-8") + \
            (web / "app.js").read_text(encoding="utf-8")
    except OSError:
        js = ""
    breakpoints = sorted({int(v) for v in re.findall(
        r"@media \(min-width: (\d+)px\)", css)})
    cibles = [int(v) for v in re.findall(
        r"min-height:\s*(\d+)px", css)]
    return {
        "manifest_display": manifest.get("display"),
        "manifest_orientation": manifest.get("orientation"),
        "breakpoints_px": breakpoints,
        "min_touch_target_px": max(cibles) if cibles else None,
        "pointer_handlers": len(re.findall(
            r"addEventListener\('pointer(?:down|move|up)'", js)),
        "stylus_pressure_tilt_handler": (
            "yourcut-stylus" in js and "pressure" in js
            and "tiltX" in js),
        "android_packaging_present": (
            _REPO / "android" / "app" / "build.gradle").is_file(),
        "apple_touch_icon_present": (
            web / "icons" / "apple-touch-icon.png").is_file(),
    }


def _mesures_hardware() -> dict:
    system = platform.system()
    video = audio = 0
    if system == "Linux":
        video = len(list(Path("/dev").glob("video[0-9]*")))
        try:
            cards = Path("/proc/asound/cards").read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            cards = ""
        audio = len(re.findall(r"^\s*\d+\s+\[", cards, re.M))
    return {
        "system": system,
        "detection": "linux_readonly" if system == "Linux"
                     else "unavailable",
        "video_nodes": video,
        "audio_cards": audio,
        "compatibility_proven": False,
        "note_fr": "Comptage lecture seule de cette machine ; "
                   "un nœud détecté ne classe pas le matériel "
                   "et ne prouve ni capture ni enregistrement.",
    }


def _nombre(valeur, nom, bas, haut):
    if (not isinstance(valeur, (int, float))
            or isinstance(valeur, bool)
            or not bas <= valeur <= haut):
        raise ValueError(f"{nom} : nombre {bas}..{haut} attendu")
    return float(valeur)


def _mapping_stylet(entree: dict) -> dict:
    if entree.get("pointer_type") not in ("pen", "touch", "mouse"):
        raise ValueError("stylus.pointer_type : pen, touch ou mouse")
    pression = _nombre(entree.get("pressure"), "stylus.pressure",
                       0, 1)
    tilt_x = _nombre(entree.get("tilt_x", 0), "stylus.tilt_x",
                     -90, 90)
    tilt_y = _nombre(entree.get("tilt_y", 0), "stylus.tilt_y",
                     -90, 90)
    return {
        "pointer_type": entree["pointer_type"],
        "pressure": pression,
        "tilt_x": tilt_x, "tilt_y": tilt_y,
        # Pinceau 2..50 px et opacité = pression, bornés.
        "brush_size_px": round(2 + 48 * pression, 2),
        "opacity": round(pression, 4),
    }


def _mapping_surface(entree: dict) -> dict:
    kind = entree.get("kind")
    if kind in ("jog", "shuttle"):
        delta = entree.get("delta_frames")
        if (not isinstance(delta, int)
                or isinstance(delta, bool)
                or not -1000 <= delta <= 1000):
            raise ValueError(
                "control.delta_frames : entier -1000..1000 attendu")
        return {"kind": kind, "action": "playhead_step",
                "delta_frames": delta}
    if kind == "button":
        action = entree.get("action")
        if action not in _ACTIONS_SURFACE:
            raise ValueError(
                "control.action hors whitelist surface : "
                + ", ".join(sorted(_ACTIONS_SURFACE)))
        return {"kind": kind, "action": action}
    raise ValueError("control.kind : jog, shuttle ou button")


def _mapping_clavier(entree) -> dict:
    if not isinstance(entree, list) or not 1 <= len(entree) <= 128:
        raise ValueError("keymap : liste de 1..128 liaisons")
    vues, conflits = {}, []
    for liaison in entree:
        if not isinstance(liaison, dict):
            raise ValueError("keymap : chaque liaison {key, action}")
        touche = liaison.get("key")
        action = liaison.get("action")
        if (not isinstance(touche, str)
                or not re.fullmatch(r"[A-Za-z0-9+\-]{1,16}", touche)):
            raise ValueError("keymap.key : touche simple 1..16 car.")
        if action not in _ACTIONS_CLAVIER:
            raise ValueError(
                "keymap.action hors whitelist montage : "
                + ", ".join(sorted(_ACTIONS_CLAVIER)))
        if touche in vues and touche not in conflits:
            conflits.append(touche)
        vues[touche] = action
    return {"bindings": len(entree), "conflicts": conflits,
            "ok": not conflits}


def _plan_ecrans(entree) -> dict:
    if not isinstance(entree, list) or not 1 <= len(entree) <= 8:
        raise ValueError("screens : liste de 1..8 écrans")
    ids, primaires = [], []
    for ecran in entree:
        if not isinstance(ecran, dict):
            raise ValueError("screens : chaque écran {id, w, h}")
        sid = ecran.get("id")
        if (not isinstance(sid, str)
                or not re.fullmatch(r"[A-Za-z0-9_\-]{1,32}", sid)
                or sid in ids):
            raise ValueError("screens.id : unique, 1..32 car. simples")
        ids.append(sid)
        for axe in ("w", "h"):
            valeur = ecran.get(axe)
            if (not isinstance(valeur, int)
                    or isinstance(valeur, bool)
                    or not 320 <= valeur <= 16384):
                raise ValueError(
                    f"screens.{axe} : entier 320..16384 attendu")
        if ecran.get("primary") is True:
            primaires.append(sid)
    if len(primaires) > 1:
        raise ValueError("screens : un seul écran primary")
    principal = primaires[0] if primaires else ids[0]
    externes = [sid for sid in ids if sid != principal]
    return {
        "screens": len(ids),
        "primary_screen": principal,
        "preview_screen": externes[0] if externes else None,
        "external_preview_possible": bool(externes),
    }


def compat_wave2_x16_report(compat_input=None) -> dict:
    """Rapport mesuré 1092-1104 ; ValueError si entrée hors bornes."""
    mappings = {}
    if compat_input is not None:
        if not isinstance(compat_input, dict):
            raise ValueError("compat_input : objet attendu")
        inconnus = sorted(set(compat_input) - {
            "stylus", "control", "keymap", "screens"})
        if inconnus:
            raise ValueError(
                "compat_input : clé(s) non autorisée(s) "
                + ", ".join(inconnus))
        if "stylus" in compat_input:
            if not isinstance(compat_input["stylus"], dict):
                raise ValueError("stylus : objet attendu")
            mappings["stylus"] = _mapping_stylet(
                compat_input["stylus"])
        if "control" in compat_input:
            if not isinstance(compat_input["control"], dict):
                raise ValueError("control : objet attendu")
            mappings["control"] = _mapping_surface(
                compat_input["control"])
        if "keymap" in compat_input:
            mappings["keymap"] = _mapping_clavier(
                compat_input["keymap"])
        if "screens" in compat_input:
            mappings["display"] = _plan_ecrans(
                compat_input["screens"])
    return {
        "lot": "wave2-x16",
        "ids": [{
            "id": fid, "name_fr": _NOMS[fid],
            "statut": "codee_non_prouvee_appareil_reel",
            "promotable": False,
            "real_device_tested": False,
            "limite_fr": _LIMITES[fid],
        } for fid in IDS],
        "mesures": {"web": _mesures_web(),
                    "hardware": _mesures_hardware()},
        "mappings": mappings,
        "note_fr": "Mesure et mappings prouvés via MCP ; aucune "
                   "compatibilité d'appareil réel n'est annoncée.",
    }

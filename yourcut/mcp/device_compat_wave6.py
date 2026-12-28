"""Lot wave6 DEVICE-COMPAT (2026-12-27) — MATRICE 1089-1104 (sélection).

IDs : 1089 Windows, 1090 macOS, 1092 Android, 1093 iPadOS,
1094 tablettes, 1095 écrans tactiles, 1096 souris, 1101 cartes
d'acquisition, 1102 caméras professionnelles, 1103 microphones
USB, 1104 interfaces audio.

Branchement MCP réel via l'outil existant
``yourcut.system_capability_list`` (aucun nouvel outil),
paramètres ``include_device_compat_wave6`` /
``device_compat_input``.

Ce qui est réellement prouvé ici, et rien de plus :
- détection de l'hôte courant (système, architecture, Python) ;
- mesures relues dans le repo : packaging Windows (WiX/MSI non
  signé), macOS (DMG arm64/x86_64 non signé, sans codesign ni
  notarisation), Android (minSdk/targetSdk, permissions du
  manifeste), PWA (display, icônes PNG mesurées en pixels,
  breakpoints CSS, handlers Pointer Events, absence mesurée de
  handlers wheel/contextmenu/touchstart) ;
- comptage lecture seule des nœuds matériels de CETTE machine
  (vidéo, PCM audio, entrées), sans nom, chemin ni numéro de
  série d'appareil ;
- classification bornée d'un profil d'écran déclaré par
  l'appelant (viewport/pointeur), déclarée comme telle.

Limite honnête : aucun appareil réel Windows, macOS, Android,
iPad, tablette, écran tactile, souris, caméra, carte
d'acquisition, micro USB ou interface audio n'est testé par ce
lot (hôte Linux, aucun nœud vidéo/audio/entrée détecté au
moment de la preuve). ``promotable`` reste donc False pour les
11 IDs : gain matrice +0, statuts ``codee_non_prouvee``
inchangés. Aucune commande shell, aucune capture, aucun
enregistrement, aucune énumération nominative.
"""
from __future__ import annotations

import json
import platform
import re
import struct
from pathlib import Path

__all__ = ["device_compat_wave6_report", "IDS"]

IDS = (1089, 1090, 1092, 1093, 1094, 1095, 1096,
       1101, 1102, 1103, 1104)
_REPO = Path(__file__).resolve().parents[2]

_NOMS = {
    1089: "Compatibilité Windows",
    1090: "Compatibilité macOS",
    1092: "Compatibilité Android",
    1093: "Compatibilité iPadOS",
    1094: "Compatibilité avec les tablettes",
    1095: "Compatibilité avec les écrans tactiles",
    1096: "Compatibilité avec les souris",
    1101: "Compatibilité avec les cartes d'acquisition",
    1102: "Compatibilité avec les caméras professionnelles",
    1103: "Compatibilité avec les microphones USB",
    1104: "Compatibilité avec les interfaces audio",
}
_LIMITES = {
    1089: "Packaging MSI mesuré, non signé ; aucun install ni "
          "lancement sur Windows réel, SmartScreen non observé.",
    1090: "Packaging DMG mesuré, non signé/non notarisé ; aucun "
          "lancement sur Mac réel (Intel ou Apple Silicon).",
    1092: "SDK Android et PWA mesurés ; installation, tactile et "
          "lecture non testés sur Android réel.",
    1093: "Icône Apple et métas PWA mesurées ; Safari, écran "
          "d'accueil et stylet non testés sur iPad réel.",
    1094: "Breakpoints et classes de layout mesurés ; aucune "
          "capture ni QA sur tablette réelle.",
    1095: "Pointer Events et cibles mesurés ; tap, scrub et "
          "glisser non testés sur écran tactile réel.",
    1096: "Handlers pointer mesurés, wheel/contextmenu absents "
          "(0 mesuré) ; molette, drag et clic droit non testés "
          "à la souris réelle.",
    1101: "Nœuds vidéo comptés en lecture seule ; aucune capture "
          "HDMI/SDI, latence ni synchro sur vraie carte.",
    1102: "Nœuds vidéo comptés, non classés ; aucun import ni "
          "capture de caméra professionnelle réelle.",
    1103: "Nœuds audio comptés, non classés ; aucun "
          "enregistrement via micro USB réel.",
    1104: "Nœuds audio comptés, non classés ; canaux, monitoring "
          "et latence d'interface réelle non mesurés.",
}
_SUIVANT = {
    1089: "Installer le MSI sur Windows réel, lancer, prouver "
          "montage/export ; signature décision Nlox.",
    1090: "Tester le DMG sur Mac réel Intel + Apple Silicon ; "
          "notarisation décision Nlox.",
    1092: "Tester PWA/APK sur Android réel (installation, "
          "tactile, lecture).",
    1093: "Tester sur iPad réel (Safari, accueil, tactile/stylet).",
    1094: "QA tablette réelle portrait/paysage, captures.",
    1095: "Test tactile réel : tap, scrub timeline, glisser.",
    1096: "QA souris réelle : molette, drag, clic droit, hover.",
    1101: "Preuve sur vraie carte HDMI/SDI, latence/synchro.",
    1102: "Import/lecture de fichiers caméra pro réels ou "
          "capture via OBS.",
    1103: "Enregistrement voix via micro USB réel, niveaux.",
    1104: "Interface réelle multi-entrées : canaux, monitoring, "
          "latence.",
}
_PLATEFORMES = frozenset({
    "windows", "macos", "android", "ipados", "linux", "unknown"})


def _lire(chemin: Path) -> str:
    try:
        return chemin.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _fichier(chemin: Path) -> dict:
    try:
        taille = chemin.stat().st_size
    except OSError:
        return {"present": False, "bytes": 0}
    return {"present": taille > 0, "bytes": taille}


def _png_dims(chemin: Path):
    try:
        entete = chemin.read_bytes()[:24]
    except OSError:
        return None
    if len(entete) < 24 or entete[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    largeur, hauteur = struct.unpack(">II", entete[16:24])
    return [largeur, hauteur]


def _mesures_hote() -> dict:
    systeme = platform.system()
    return {
        "system": systeme,
        "machine": platform.machine(),
        "python": platform.python_version(),
        "is_windows": systeme == "Windows",
        "is_macos": systeme == "Darwin",
        "is_linux": systeme == "Linux",
        "note_fr": "Détection de l'hôte qui exécute le MCP ; "
                   "elle ne prouve rien sur un autre appareil.",
    }


def _mesures_packaging() -> dict:
    pack = _REPO / "packaging"
    ps1 = _lire(pack / "windows" / "build-installer.ps1")
    wxs = _lire(pack / "windows" / "yourcut.wxs")
    dmg = _lire(pack / "macos" / "build-dmg.sh")
    gradle = _lire(_REPO / "android" / "app" / "build.gradle")
    manifeste = _lire(_REPO / "android" / "app" / "src" / "main"
                      / "AndroidManifest.xml")

    def sdk(nom):
        trouve = re.search(rf"{nom}\s+(\d+)", gradle)
        return int(trouve.group(1)) if trouve else None

    permissions = sorted(set(re.findall(
        r"android\.permission\.([A-Z_]+)", manifeste)))
    return {
        "windows": {
            "wix": _fichier(pack / "windows" / "yourcut.wxs"),
            "build_script": _fichier(
                pack / "windows" / "build-installer.ps1"),
            "major_upgrade": "MajorUpgrade" in wxs,
            "unsigned_declared": "NON SIGN" in ps1.upper(),
            "authenticode_signing": bool(re.search(
                r"signtool|Set-AuthenticodeSignature", ps1)),
        },
        "macos": {
            "build_script": _fichier(pack / "macos" / "build-dmg.sh"),
            "info_plist": _fichier(pack / "macos" / "Info.plist.in"),
            "archs": [a for a in ("arm64", "x86_64") if a in dmg],
            "unsigned_declared": "non-signe" in dmg.lower()
                                 or "NON SIGN" in dmg.upper(),
            "codesign": "codesign" in dmg,
            "notarization": "notarytool" in dmg
                            or "notariz" in dmg.lower(),
        },
        "android": {
            "build_gradle": _fichier(
                _REPO / "android" / "app" / "build.gradle"),
            "compile_sdk": sdk("compileSdk"),
            "min_sdk": sdk("minSdk"),
            "target_sdk": sdk("targetSdk"),
            "permissions": permissions,
            "camera_permission": "CAMERA" in permissions,
            "microphone_permission": "RECORD_AUDIO" in permissions,
            "orientation_config_change":
                "orientation" in manifeste,
        },
    }


def _mesures_web() -> dict:
    web = _REPO / "yourcut" / "web"
    try:
        manifest = json.loads(
            (web / "manifest.webmanifest").read_text(
                encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    css = _lire(web / "styles.css")
    html = _lire(web / "index.html")
    js = _lire(web / "editor.js") + _lire(web / "app.js")
    breakpoints = sorted({int(v) for v in re.findall(
        r"@media \(min-width: (\d+)px\)", css)})
    hauteurs = sorted({int(v) for v in re.findall(
        r"min-height:\s*(\d+)px", css)})
    return {
        "manifest_display": manifest.get("display"),
        "manifest_orientation": manifest.get("orientation"),
        "icon_192_px": _png_dims(web / "icons" / "icon-192.png"),
        "icon_512_px": _png_dims(web / "icons" / "icon-512.png"),
        "apple_touch_icon_px": _png_dims(
            web / "icons" / "apple-touch-icon.png"),
        "viewport_fit_cover": "viewport-fit=cover" in html,
        "apple_web_app_capable":
            'name="apple-mobile-web-app-capable"' in html,
        "breakpoints_px": breakpoints,
        "min_height_values_px": hauteurs,
        "touch_target_at_least_48px": any(
            v >= 48 for v in hauteurs),
        "pointer_handlers": len(re.findall(
            r"addEventListener\('pointer(?:down|move|up)'", js)),
        "wheel_handlers": len(re.findall(
            r"addEventListener\('wheel'", js)),
        "contextmenu_handlers": len(re.findall(
            r"addEventListener\('contextmenu'", js)),
        "touchstart_handlers": len(re.findall(
            r"addEventListener\('touchstart'", js)),
        "hover_media_queries": len(re.findall(
            r"@media \(hover:", css)),
        "pointer_media_queries": len(re.findall(
            r"@media \(pointer:", css)),
        "touch_action_rules": css.count("touch-action"),
        "get_user_media": "getUserMedia" in js,
    }


def _mesures_materiel() -> dict:
    systeme = platform.system()
    compte = {"video_nodes": 0, "audio_pcm_nodes": 0,
              "audio_control_nodes": 0, "input_event_nodes": 0,
              "media_nodes": 0, "audio_cards": 0}
    if systeme == "Linux":
        dev = Path("/dev")
        compte["video_nodes"] = len(list(dev.glob("video[0-9]*")))
        compte["media_nodes"] = len(list(dev.glob("media[0-9]*")))
        compte["audio_pcm_nodes"] = len(
            list((dev / "snd").glob("pcm*")))
        compte["audio_control_nodes"] = len(
            list((dev / "snd").glob("control*")))
        compte["input_event_nodes"] = len(
            list((dev / "input").glob("event*")))
        cartes = _lire(Path("/proc/asound/cards"))
        compte["audio_cards"] = len(re.findall(
            r"^\s*\d+\s+\[", cartes, re.M))
    obs = _lire(_REPO / "yourcut" / "engines" / "obs" / "client.py")
    return {
        **compte,
        "detection": "linux_readonly_counts"
                     if systeme == "Linux" else "unavailable",
        "obs_client_present": bool(obs),
        "obs_input_enumeration": "GetInputList" in obs,
        "classified": False,
        "compatibility_proven": False,
        "note_fr": "Comptages seuls, sans nom/chemin/série ; un "
                   "nœud détecté ne classe pas le matériel "
                   "(carte, caméra, micro, interface) et ne "
                   "prouve ni capture ni enregistrement.",
    }


def _entier(valeur, nom, bas, haut):
    if (not isinstance(valeur, int) or isinstance(valeur, bool)
            or not bas <= valeur <= haut):
        raise ValueError(f"{nom} : entier {bas}..{haut} attendu")
    return valeur


def _profil_declare(entree) -> dict:
    if not isinstance(entree, dict):
        raise ValueError("device_compat_input : objet attendu")
    inconnus = sorted(set(entree) - {"viewport", "platform_hint"})
    if inconnus:
        raise ValueError(
            "device_compat_input : clé(s) non autorisée(s) "
            + ", ".join(inconnus))
    hint = entree.get("platform_hint", "unknown")
    if hint not in _PLATEFORMES:
        raise ValueError(
            "platform_hint : " + "|".join(sorted(_PLATEFORMES)))
    resultat = {"platform_hint": hint, "declared_only": True,
                "real_device_tested": False}
    viewport = entree.get("viewport")
    if viewport is None:
        return resultat
    if not isinstance(viewport, dict):
        raise ValueError("viewport : objet attendu")
    inconnus = sorted(set(viewport) - {
        "width", "height", "pointer", "hover", "touch_points"})
    if inconnus:
        raise ValueError("viewport : clé(s) non autorisée(s) "
                         + ", ".join(inconnus))
    largeur = _entier(viewport.get("width"), "viewport.width",
                      240, 7680)
    hauteur = _entier(viewport.get("height"), "viewport.height",
                      240, 7680)
    pointeur = viewport.get("pointer", "none")
    if pointeur not in ("coarse", "fine", "none"):
        raise ValueError("viewport.pointer : coarse|fine|none")
    survol = viewport.get("hover", "none")
    if survol not in ("hover", "none"):
        raise ValueError("viewport.hover : hover|none")
    touches = _entier(viewport.get("touch_points", 0),
                      "viewport.touch_points", 0, 20)
    if largeur < 600:
        layout = "compact"
    elif largeur < 840:
        layout = "medium"
    elif largeur < 1150:
        layout = "large_tablet"
    else:
        layout = "desktop"
    if pointeur == "coarse" and touches > 0:
        entree_classe = "touch"
    elif pointeur == "fine" and touches > 0:
        entree_classe = "hybrid"
    elif pointeur == "fine":
        entree_classe = "mouse_or_pen"
    else:
        entree_classe = "none_declared"
    resultat["viewport"] = {
        "width": largeur, "height": hauteur,
        "orientation": "landscape" if largeur >= hauteur
                       else "portrait",
        "layout_class": layout,
        "input_class": entree_classe,
        "pointer": pointeur, "hover": survol,
        "touch_points": touches,
        "note_fr": "Profil déclaré par l'appelant, classé contre "
                   "les breakpoints CSS mesurés (600/840/1150) ; "
                   "ce n'est pas une mesure d'appareil réel.",
    }
    return resultat


def device_compat_wave6_report(device_compat_input=None) -> dict:
    """Rapport mesuré wave6 ; ValueError si entrée hors bornes."""
    profil = None
    if device_compat_input is not None:
        profil = _profil_declare(device_compat_input)
    return {
        "lot": "wave6-devicecompat",
        "gain_matrice": 0,
        "ids": [{
            "id": fid, "name_fr": _NOMS[fid],
            "statut": "codee_non_prouvee",
            "promotable": False,
            "real_device_tested": False,
            "limite_fr": _LIMITES[fid],
            "next_action_fr": _SUIVANT[fid],
        } for fid in IDS],
        "mesures": {
            "host": _mesures_hote(),
            "packaging": _mesures_packaging(),
            "web": _mesures_web(),
            "hardware": _mesures_materiel(),
        },
        "declared_profile": profil,
        "note_fr": "Détection locale et mesures repo prouvées via "
                   "MCP ; aucune compatibilité d'appareil réel "
                   "n'est annoncée, gain +0 documenté.",
    }

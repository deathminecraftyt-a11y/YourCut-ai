"""Lot wave6 COMPAT (2026-12-27) — IDs 1097-1100, 1105, 1106, 1108.

Branchement MCP réel via l'outil existant
``yourcut.system_capability_list`` (aucun nouvel outil) :
détection lecture seule de cette machine (nœuds d'entrée et
classes d'appareils comptés sans nom ni série, connecteurs
d'écran comptés, montage réel de la racine, GPU AMD par
/sys vendeur 0x1002 + micro-encodages VAAPI/AMF déjà sondés
par ``_gpu_amd``), mappings d'entrée bornés et whitelistés
(stylet pression/tilt 1097, surface jog/shuttle/boutons 1098,
clavier de montage + conflits + dispatch 1099, plan moniteurs
1100), classification de chemins réseau/NAS sans aucune
connexion ni identifiant échoé (1105/1106) et, seulement
sur opt-in explicite ``simulate_network=true`` (défaut
false : cet outil de lecture n'écrit rien sans lui),
simulation confinée d'un partage réseau dans la racine
YourCut (écriture par morceaux, fsync, rename atomique,
relecture hash, verrou exclusif, reprise après écriture
interrompue, latence/débit mesurés), classification des
vendeurs GPU (1108).

Limite honnête : aucun appareil réel (tablette graphique,
surface de contrôle, clavier dédié, moniteur externe), aucun
disque réseau/NAS réel et aucun GPU AMD réel ne sont prouvés
par ce lot sur cette machine. ``promotable`` ne devient vrai
que si la mesure réelle le dit (montage réseau réel sondé OK
pour 1105/1106, GPU AMD détecté ET encodeur matériel OK pour
1108) ; la simulation et les mappings ne promeuvent jamais.
Aucune commande shell, aucun pilote MIDI/HID, aucune capture,
aucune connexion réseau, aucun identifiant accepté ni échoé.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import time
from pathlib import Path

__all__ = ["compat_wave6_report", "validate_compat_wave6_input",
           "IDS"]

IDS = (1097, 1098, 1099, 1100, 1105, 1106, 1108)
_REPO = Path(__file__).resolve().parents[2]

_NOMS = {
    1097: "Compatibilité avec les tablettes graphiques",
    1098: "Compatibilité avec les surfaces de contrôle",
    1099: "Compatibilité avec les claviers de montage",
    1100: "Compatibilité avec les moniteurs externes",
    1105: "Compatibilité avec les disques réseau",
    1106: "Compatibilité avec les systèmes NAS",
    1108: "Compatibilité avec les GPU AMD",
}
_LIMITES = {
    1097: "Détection d'entrée comptée + handler web pressure/"
          "tilt + mapping de trait borné prouvés via MCP ; "
          "aucune tablette graphique réelle testée.",
    1098: "Détection comptée + mapping jog/shuttle/boutons "
          "whitelisté prouvé via MCP ; aucun pilote MIDI/HID "
          "ni surface réelle testés.",
    1099: "Profil, conflits et dispatch de touches prouvés "
          "via MCP ; aucun clavier de montage dédié réel "
          "testé.",
    1100: "Connecteurs d'écran comptés + plan d'affectation "
          "prouvé via MCP ; aucune détection ni aperçu plein "
          "écran sur moniteurs réels.",
    1105: "Classification de chemins + simulation confinée "
          "mesurée (atomique/hash/verrou/reprise) ; aucun "
          "disque réseau réel monté ni coupure réelle testés.",
    1106: "Idem 1105 côté NAS (SMB/NFS/AFP classés, jamais "
          "connectés) ; aucun NAS réel, latence timeline ni "
          "droits réels prouvés.",
    1108: "Détection AMD /sys + VAAPI/AMF sondés + "
          "classification vendeurs prouvées via MCP ; aucun "
          "GPU AMD réel mesuré fonctionnel ici, repli "
          "logiciel assumé.",
}
_ACTIONS_SURFACE = frozenset({
    "play", "pause", "stop", "record", "mark_in", "mark_out",
    "undo", "redo", "cut", "ripple_delete"})
_ACTIONS_CLAVIER = frozenset({
    "play_forward", "play_reverse", "pause", "mark_in",
    "mark_out", "cut", "ripple_delete", "undo", "redo",
    "zoom_in", "zoom_out", "next_edit", "prev_edit"})
_VENDEURS_GPU = {
    "0x1002": ("amd", ["vaapi (Linux)", "amf (Windows)"]),
    "0x10de": ("nvidia", ["nvenc"]),
    "0x8086": ("intel", ["qsv"]),
    "0x106b": ("apple", ["videotoolbox"]),
}
_SIM_BYTES = 262144
_SIM_PAYLOAD = (b"yourcut-wave6-simulated-share\n"
                * (_SIM_BYTES // 30 + 1))[:_SIM_BYTES]


def _nombre(valeur, nom, bas, haut):
    if (isinstance(valeur, bool)
            or not isinstance(valeur, (int, float))
            or not math.isfinite(valeur)
            or not bas <= valeur <= haut):
        raise ValueError(f"{nom} : nombre {bas}..{haut} attendu")
    return float(valeur)


def _entier(valeur, nom, bas, haut):
    if (isinstance(valeur, bool)
            or not isinstance(valeur, int)
            or not bas <= valeur <= haut):
        raise ValueError(f"{nom} : entier {bas}..{haut} attendu")
    return valeur


def _liste(valeur, nom, bas, haut):
    if not isinstance(valeur, list) or not bas <= len(valeur) <= haut:
        raise ValueError(f"{nom} : liste de {bas}..{haut} attendue")
    return valeur


# ------------------------------------------------------------------
# Validation pure (aucun effet de bord) des entrées bornées
# ------------------------------------------------------------------

def validate_compat_wave6_input(entree) -> dict:
    """Valide et normalise ; ValueError si hors bornes."""
    if entree is None:
        return {}
    if not isinstance(entree, dict):
        raise ValueError("compat_wave6_input : objet attendu")
    inconnus = sorted(set(entree) - {
        "stylus_samples", "control_events", "start_frame",
        "keymap", "key_presses", "screens", "storage_paths",
        "gpu_vendor_ids", "simulate_network"})
    if inconnus:
        raise ValueError("compat_wave6_input : clé(s) non "
                         "autorisée(s) " + ", ".join(inconnus))
    out = {}
    if "simulate_network" in entree:
        if not isinstance(entree["simulate_network"], bool):
            raise ValueError("simulate_network : booléen attendu")
        out["simulate_network"] = entree["simulate_network"]
    if "start_frame" in entree:
        out["start_frame"] = _entier(
            entree["start_frame"], "start_frame", 0, 10_000_000)
    if "stylus_samples" in entree:
        samples = []
        for s in _liste(entree["stylus_samples"],
                        "stylus_samples", 1, 256):
            if not isinstance(s, dict):
                raise ValueError("stylus_samples : objets attendus")
            if s.get("pointer_type", "pen") not in (
                    "pen", "touch", "mouse"):
                raise ValueError(
                    "stylus.pointer_type : pen, touch ou mouse")
            samples.append({
                "pointer_type": s.get("pointer_type", "pen"),
                "pressure": _nombre(s.get("pressure"),
                                    "stylus.pressure", 0, 1),
                "tilt_x": _nombre(s.get("tilt_x", 0),
                                  "stylus.tilt_x", -90, 90),
                "tilt_y": _nombre(s.get("tilt_y", 0),
                                  "stylus.tilt_y", -90, 90),
                "x": _nombre(s.get("x", 0), "stylus.x",
                             0, 16384),
                "y": _nombre(s.get("y", 0), "stylus.y",
                             0, 16384)})
        out["stylus_samples"] = samples
    if "control_events" in entree:
        events = []
        for e in _liste(entree["control_events"],
                        "control_events", 1, 256):
            if not isinstance(e, dict):
                raise ValueError("control_events : objets attendus")
            kind = e.get("kind")
            if kind == "jog":
                events.append({"kind": kind, "delta_frames":
                               _entier(e.get("delta_frames"),
                                       "control.delta_frames",
                                       -1000, 1000)})
            elif kind == "shuttle":
                events.append({"kind": kind, "speed": _nombre(
                    e.get("speed"), "control.speed", -8, 8)})
            elif kind == "button":
                if e.get("action") not in _ACTIONS_SURFACE:
                    raise ValueError(
                        "control.action hors whitelist surface : "
                        + ", ".join(sorted(_ACTIONS_SURFACE)))
                events.append({"kind": kind,
                               "action": e["action"]})
            else:
                raise ValueError(
                    "control.kind : jog, shuttle ou button")
        out["control_events"] = events
    if "keymap" in entree:
        bindings = []
        for b in _liste(entree["keymap"], "keymap", 1, 128):
            if not isinstance(b, dict):
                raise ValueError("keymap : objets {key, action}")
            touche, action = b.get("key"), b.get("action")
            if (not isinstance(touche, str)
                    or not re.fullmatch(r"[A-Za-z0-9+\-]{1,16}",
                                        touche)):
                raise ValueError("keymap.key : touche 1..16 car.")
            if action not in _ACTIONS_CLAVIER:
                raise ValueError(
                    "keymap.action hors whitelist montage : "
                    + ", ".join(sorted(_ACTIONS_CLAVIER)))
            bindings.append({"key": touche, "action": action})
        out["keymap"] = bindings
    if "key_presses" in entree:
        presses = []
        for p in _liste(entree["key_presses"],
                        "key_presses", 1, 256):
            if (not isinstance(p, str)
                    or not re.fullmatch(r"[A-Za-z0-9+\-]{1,16}", p)):
                raise ValueError("key_presses : touches simples")
            presses.append(p)
        out["key_presses"] = presses
    if "screens" in entree:
        screens, ids, primaires = [], [], []
        for ecran in _liste(entree["screens"], "screens", 1, 8):
            if not isinstance(ecran, dict):
                raise ValueError("screens : objets {id, w, h}")
            sid = ecran.get("id")
            if (not isinstance(sid, str)
                    or not re.fullmatch(r"[A-Za-z0-9_\-]{1,32}", sid)
                    or sid in ids):
                raise ValueError("screens.id : unique, 1..32 car.")
            ids.append(sid)
            if ecran.get("primary") is True:
                primaires.append(sid)
            screens.append({
                "id": sid,
                "w": _entier(ecran.get("w"), "screens.w",
                             320, 16384),
                "h": _entier(ecran.get("h"), "screens.h",
                             240, 16384),
                "scale": _nombre(ecran.get("scale", 1),
                                 "screens.scale", 0.5, 4),
                "primary": ecran.get("primary") is True})
        if len(primaires) > 1:
            raise ValueError("screens : un seul écran primary")
        out["screens"] = screens
    if "storage_paths" in entree:
        paths = []
        for p in _liste(entree["storage_paths"],
                        "storage_paths", 1, 32):
            if not isinstance(p, str) or not 1 <= len(p) <= 512:
                raise ValueError(
                    "storage_paths : chaînes de 1..512 car.")
            paths.append(p)
        out["storage_paths"] = paths
    if "gpu_vendor_ids" in entree:
        vendors = []
        for v in _liste(entree["gpu_vendor_ids"],
                        "gpu_vendor_ids", 1, 16):
            if (not isinstance(v, str)
                    or not re.fullmatch(r"0x[0-9a-fA-F]{4}", v)):
                raise ValueError(
                    "gpu_vendor_ids : format 0xNNNN attendu")
            vendors.append(v.lower())
        out["gpu_vendor_ids"] = vendors
    return out


# ------------------------------------------------------------------
# Détection lecture seule (comptages, jamais de nom/série/chemin)
# ------------------------------------------------------------------

def _detection_entrees() -> dict:
    noms = []
    try:
        texte = Path("/proc/bus/input/devices").read_text(
            encoding="utf-8", errors="replace")
        noms = re.findall(r'^N: Name="([^"]*)"', texte, re.M)
    except OSError:
        noms = []

    def compte(mots):
        return sum(1 for n in noms
                   if any(m in n.lower() for m in mots))

    js = ""
    for nom in ("editor.js", "app.js"):
        try:
            js += (_REPO / "yourcut" / "web" / nom).read_text(
                encoding="utf-8")
        except OSError:
            pass
    return {
        "input_event_nodes": len(
            list(Path("/dev/input").glob("event[0-9]*")))
        if Path("/dev/input").is_dir() else 0,
        "input_devices_counted": len(noms),
        "stylus_like_devices": compte(
            ("pen", "tablet", "wacom", "stylus", "digitizer")),
        "keyboard_like_devices": compte(("keyboard", "clavier")),
        "control_like_devices": compte(
            ("midi", "jog", "shuttle", "control surface")),
        "midi_nodes": len(list(Path("/dev/snd").glob("midi*")))
        if Path("/dev/snd").is_dir() else 0,
        "web_stylus_pressure_tilt_handler": (
            "yourcut-stylus" in js and "pressure" in js
            and "tiltX" in js),
        "names_or_serials_exposed": False,
        "compatibility_proven": False,
    }


def _detection_ecrans() -> dict:
    connectes = deconnectes = 0
    familles = {}
    drm = Path("/sys/class/drm")
    if drm.is_dir():
        for statut in drm.glob("card[0-9]*-*/status"):
            try:
                valeur = statut.read_text(
                    encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            famille = re.sub(r"^card\d+-", "",
                             statut.parent.name)
            famille = re.sub(r"-\d+$", "", famille)
            familles[famille] = familles.get(famille, 0) + 1
            if valeur == "connected":
                connectes += 1
            elif valeur == "disconnected":
                deconnectes += 1
    return {
        "connectors_connected": connectes,
        "connectors_disconnected": deconnectes,
        "connector_families_counted": familles,
        "display_env_present": bool(os.environ.get("DISPLAY")),
        "wayland_env_present": bool(
            os.environ.get("WAYLAND_DISPLAY")),
        "external_preview_proven": False,
    }


# ------------------------------------------------------------------
# Mappings bornés mesurés
# ------------------------------------------------------------------

def _mapping_stylet(samples) -> dict:
    points, pressions, pinceaux = [], [], []
    longueur = 0.0
    precedent = None
    for s in samples:
        pinceau = round(2 + 48 * s["pressure"], 2)
        pressions.append(s["pressure"])
        pinceaux.append(pinceau)
        if precedent is not None:
            longueur += math.hypot(s["x"] - precedent[0],
                                   s["y"] - precedent[1])
        precedent = (s["x"], s["y"])
        points.append({
            "brush_size_px": pinceau,
            "opacity": round(s["pressure"], 4),
            "tilt_magnitude_deg": round(math.hypot(
                s["tilt_x"], s["tilt_y"]), 2)})
    return {
        "samples": len(samples),
        "pressure_min": min(pressions),
        "pressure_max": max(pressions),
        "pressure_mean": round(sum(pressions) / len(pressions), 4),
        "brush_size_px_min": min(pinceaux),
        "brush_size_px_max": max(pinceaux),
        "stroke_length_px": round(longueur, 2),
        "points": points,
    }


def _mapping_surface(events, start_frame) -> dict:
    frame, jog_total, actions, vitesses = start_frame, 0, [], []
    for e in events:
        if e["kind"] == "jog":
            jog_total += e["delta_frames"]
            frame = max(0, frame + e["delta_frames"])
            actions.append("playhead_step")
        elif e["kind"] == "shuttle":
            vitesses.append(e["speed"])
            actions.append("shuttle")
        else:
            actions.append(e["action"])
    return {
        "events": len(events),
        "start_frame": start_frame,
        "jog_total_frames": jog_total,
        "final_frame_clamped_min_0": frame,
        "shuttle_speeds": vitesses,
        "actions_dispatched": actions,
        "shell_executed": False,
    }


def _mapping_clavier(bindings, presses) -> dict:
    vues, conflits = {}, []
    for b in bindings:
        if b["key"] in vues and b["key"] not in conflits:
            conflits.append(b["key"])
        vues[b["key"]] = b["action"]
    dispatch = [{"key": p, "action": vues.get(p)}
                for p in presses]
    return {
        "bindings": len(bindings),
        "conflicts": conflits,
        "ok": not conflits,
        "dispatch": dispatch,
        "unmapped_presses": sum(
            1 for d in dispatch if d["action"] is None),
    }


def _plan_ecrans(screens) -> dict:
    if not screens:
        return {"screens": 0, "primary_screen": None,
                "preview_screen": None,
                "external_preview_possible": False,
                "source": "aucun écran fourni, détection seule"}
    principal = next(
        (s["id"] for s in screens if s["primary"]),
        screens[0]["id"])
    externes = [s["id"] for s in screens
                if s["id"] != principal]
    return {
        "screens": len(screens),
        "primary_screen": principal,
        "preview_screen": externes[0] if externes else None,
        "external_preview_possible": bool(externes),
        "logical_sizes": [{
            "id": s["id"],
            "logical_w": round(s["w"] / s["scale"]),
            "logical_h": round(s["h"] / s["scale"]),
            "megapixels": round(s["w"] * s["h"] / 1e6, 2)}
            for s in screens],
        "source": "écrans fournis (mapping, pas détection)",
    }


# ------------------------------------------------------------------
# Stockage réseau/NAS : classification + simulation confinée
# ------------------------------------------------------------------

_CRED_URL = re.compile(r"^([a-z][a-z0-9+.-]*)://[^/@\s]+@", re.I)
_SCHEME = re.compile(r"^([a-z][a-z0-9+.-]*)://", re.I)
_UNC = re.compile(r"^\\\\[^\\]+\\[^\\]+")


def _classifier_chemin(chemin: str) -> dict:
    """Verdict sans jamais échoer le chemin ni un identifiant."""
    base = {"path_echoed": False,
            "connection_attempted": False,
            "credentials_accepted": False}
    cred = _CRED_URL.match(chemin)
    if cred:
        return {**base, "kind": "refuse",
                "protocol": cred.group(1).lower(),
                "verdict_fr": "identifiant dans l'URL interdit, "
                              "jamais échoé ni journalisé"}
    if _UNC.match(chemin):
        return {**base, "kind": "network_disk",
                "protocol": "smb_unc",
                "verdict_fr": "partage UNC : utilisable monté "
                              "par l'OS seulement, aucun client "
                              "SMB intégré"}
    scheme = _SCHEME.match(chemin)
    if scheme:
        proto = scheme.group(1).lower()
        if proto in ("smb", "nfs", "afp"):
            return {**base, "kind": "nas", "protocol": proto,
                    "verdict_fr": "NAS : monter le partage dans "
                                  "l'OS, identifiants au coffre "
                                  "seulement"}
        if proto in ("dav", "davs", "webdav"):
            return {**base, "kind": "network_disk",
                    "protocol": proto,
                    "verdict_fr": "WebDAV : montage OS seulement"}
        return {**base, "kind": "refuse", "protocol": proto,
                "verdict_fr": "schéma inconnu refusé"}
    if ".." in Path(chemin).parts or chemin.startswith("~"):
        return {**base, "kind": "refuse", "protocol": None,
                "verdict_fr": "traversée de chemin refusée"}
    if chemin.startswith("/"):
        return {**base, "kind": "local_absolute",
                "protocol": None,
                "verdict_fr": "chemin local absolu : import "
                              "copié dans le magasin confiné"}
    return {**base, "kind": "local_relative", "protocol": None,
            "verdict_fr": "chemin local relatif confiné"}


def _simulation_partage(root: Path) -> dict:
    """Partage simulé confiné : mesures réelles, réseau absent.

    Écrit 256 Kio déterministes par morceaux dans
    ``<racine>/compat-wave6-sim/share`` (jamais un lien
    symbolique), fsync, rename atomique, relecture hash,
    verrou exclusif O_EXCL (2e prise refusée), écriture
    interrompue simulée (tmp partiel, final intact, nettoyage),
    puis suppression des fichiers de sonde.

    Confinement : répertoires et fichiers fixes vérifiés
    avant tout effet — un lien symbolique ou un fichier déjà
    présent sur un nom de sonde fait refuser la simulation
    sans rien écrire ni supprimer ; créations en
    O_CREAT|O_EXCL|O_NOFOLLOW, relecture O_NOFOLLOW, et le
    nettoyage ne supprime que les fichiers créés par cette
    sonde-ci, jamais un lien symbolique.
    """
    root = Path(root)
    sim = root / "compat-wave6-sim" / "share"
    niveaux = (root / "compat-wave6-sim", sim)
    for niveau in niveaux:
        if niveau.is_symlink():
            raise ValueError(
                "simulation refusée : lien symbolique confiné")
    sim.mkdir(parents=True, exist_ok=True)
    for niveau in niveaux:
        if niveau.is_symlink():
            raise ValueError(
                "simulation refusée : lien symbolique confiné")
    if root.resolve() not in sim.resolve().parents:
        raise ValueError("simulation hors racine refusée")
    final = sim / "probe.bin"
    tmp = sim / "probe.bin.tmp"
    partiel = sim / "probe.bin.partial"
    verrou = sim / "probe.lock"
    sondes = (tmp, partiel, final, verrou)
    for chemin in sondes:
        if chemin.is_symlink() or chemin.exists():
            raise ValueError(
                "simulation refusée : fichier de sonde déjà "
                "présent (" + chemin.name + "), lien "
                "symbolique ou reste d'une sonde ; rien écrit "
                "ni supprimé")
    attendu = hashlib.sha256(_SIM_PAYLOAD).hexdigest()
    resultat = {"simulated": True, "real_network": False,
                "confined_to_root": True,
                "bytes": _SIM_BYTES,
                "expected_sha256": attendu}
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    crees = []

    def creer(chemin):
        fd = os.open(chemin, os.O_CREAT | os.O_EXCL
                     | os.O_WRONLY | nofollow, 0o600)
        crees.append(chemin)
        return fd

    def supprimer(chemin):
        # Seulement un fichier créé par cette sonde, et
        # jamais un lien symbolique échangé entre-temps.
        if chemin not in crees:
            return False
        crees.remove(chemin)
        if chemin.is_symlink() or not chemin.is_file():
            return False
        chemin.unlink()
        return True

    def relire(chemin):
        with os.fdopen(os.open(chemin, os.O_RDONLY | nofollow),
                       "rb") as handle:
            return handle.read()

    debut = time.perf_counter()
    fd_verrou = None
    try:
        fd_verrou = creer(verrou)
        try:
            os.open(verrou, os.O_CREAT | os.O_EXCL | os.O_WRONLY
                    | nofollow)
            resultat["lock_exclusive"] = False
        except FileExistsError:
            resultat["lock_exclusive"] = True
        with os.fdopen(creer(tmp), "wb") as handle:
            for i in range(0, _SIM_BYTES, 65536):
                handle.write(_SIM_PAYLOAD[i:i + 65536])
            handle.flush()
            os.fsync(handle.fileno())
        resultat["fsync"] = True
        os.replace(tmp, final)
        crees.remove(tmp)
        crees.append(final)
        resultat["atomic_rename"] = True
        relu = relire(final)
        resultat["readback_sha256"] = hashlib.sha256(
            relu).hexdigest()
        resultat["readback_ok"] = (
            resultat["readback_sha256"] == attendu
            and len(relu) == _SIM_BYTES)
        # Coupure simulée : tmp partiel, le final reste intact.
        with os.fdopen(creer(partiel), "wb") as handle:
            handle.write(_SIM_PAYLOAD[:1024])
        resultat["interrupted_write_final_intact"] = (
            hashlib.sha256(relire(final)).hexdigest()
            == attendu)
        resultat["interrupted_tmp_cleaned"] = supprimer(partiel)
    finally:
        duree = max(time.perf_counter() - debut, 1e-9)
        resultat["elapsed_ms"] = round(duree * 1000, 3)
        resultat["throughput_mib_s"] = round(
            _SIM_BYTES / 1048576 / duree, 3)
        if fd_verrou is not None:
            os.close(fd_verrou)
        for chemin in list(crees):
            try:
                supprimer(chemin)
            except OSError:
                pass
        resultat["probe_files_cleaned"] = not any(
            p.exists() or p.is_symlink() for p in sondes)
    return resultat


def _classification_gpu(vendor_ids) -> list:
    out = []
    for vid in vendor_ids:
        vendeur, chemins = _VENDEURS_GPU.get(
            vid, ("inconnu", ["logiciel (libx264)"]))
        out.append({"vendor_id": vid, "vendor": vendeur,
                    "hardware_paths": chemins,
                    "classification_only": True,
                    "hardware_proven": False})
    return out


# ------------------------------------------------------------------
# Rapport complet
# ------------------------------------------------------------------

_DEFAUTS = {
    "stylus_samples": [
        {"pointer_type": "pen", "pressure": p,
         "tilt_x": 10, "tilt_y": -5,
         "x": 100 + 50 * i, "y": 200}
        for i, p in enumerate((0, 0.25, 0.5, 0.75, 1))],
    "control_events": [
        {"kind": "jog", "delta_frames": 12},
        {"kind": "shuttle", "speed": 2},
        {"kind": "button", "action": "mark_in"},
        {"kind": "jog", "delta_frames": -2}],
    "keymap": [{"key": "J", "action": "play_reverse"},
               {"key": "K", "action": "pause"},
               {"key": "L", "action": "play_forward"},
               {"key": "I", "action": "mark_in"},
               {"key": "O", "action": "mark_out"}],
    "key_presses": ["J", "K", "L", "X"],
    "storage_paths": ["\\\\nas\\partage\\clip.mp4",
                      "smb://nas/partage/clip.mp4",
                      "nfs://nas/export/clip.mp4",
                      "exports/clip.mp4"],
    "gpu_vendor_ids": ["0x1002", "0x10de", "0x8086"],
}


def compat_wave6_report(root, compat_input=None,
                        storage_real=None,
                        gpu_amd_real=None) -> dict:
    """Rapport mesuré wave6 ; ValueError si entrée hors bornes.

    ``storage_real`` / ``gpu_amd_real`` : sondes réelles déjà
    mesurées par l'appelant (montage + écriture atomique,
    détection AMD + micro-encodages) ; jamais inventées ici.
    """
    entree = validate_compat_wave6_input(compat_input)
    synthetique = {cle: cle not in entree for cle in _DEFAUTS}
    for cle, valeur in _DEFAUTS.items():
        entree.setdefault(cle, valeur)
    storage_real = storage_real or {}
    gpu_amd_real = gpu_amd_real or {}
    simulation = None
    # Défaut sûr : outil de lecture, aucune écriture sans
    # opt-in explicite simulate_network=true.
    if entree.get("simulate_network", False):
        simulation = _simulation_partage(Path(root))
    reseau_reel_ok = bool(
        storage_real.get("network_disk_detected")
        and (storage_real.get("probe") or {}).get("readback_ok"))
    nas_reel_ok = bool(
        storage_real.get("nas_detected")
        and (storage_real.get("probe") or {}).get("readback_ok"))
    amd_reel_ok = bool(
        gpu_amd_real.get("amd_gpu_detected")
        and gpu_amd_real.get("hardware_encoding_works"))
    promotable = {1097: False, 1098: False, 1099: False,
                  1100: False, 1105: reseau_reel_ok,
                  1106: nas_reel_ok, 1108: amd_reel_ok}
    return {
        "lot": "wave6-compat",
        "ids": [{
            "id": fid, "name_fr": _NOMS[fid],
            "statut": "codee_non_prouvee_appareil_reel",
            "promotable": promotable[fid],
            "real_device_tested": promotable[fid],
            "limite_fr": _LIMITES[fid],
        } for fid in IDS],
        "detection": {
            "input": _detection_entrees(),
            "displays": _detection_ecrans(),
            "storage_real": storage_real,
            "gpu_amd_real": gpu_amd_real,
        },
        "mappings": {
            "stylus": _mapping_stylet(entree["stylus_samples"]),
            "control": _mapping_surface(
                entree["control_events"],
                entree.get("start_frame", 0)),
            "keymap": _mapping_clavier(
                entree["keymap"], entree["key_presses"]),
            "display": _plan_ecrans(entree.get("screens") or []),
        },
        "storage": {
            "classifications": [
                _classifier_chemin(p)
                for p in entree["storage_paths"]],
            "simulation": simulation,
            "real_network_disk_proven": reseau_reel_ok,
            "real_nas_proven": nas_reel_ok,
            "credentials_accepted": False,
        },
        "gpu": {
            "vendor_classification": _classification_gpu(
                entree["gpu_vendor_ids"]),
            "real_amd_proven": amd_reel_ok,
            "fallback": gpu_amd_real.get("fallback"),
        },
        "synthetic_defaults_used": synthetique,
        "note_fr": "Détection, mappings et classification "
                   "prouvés via MCP, simulation confinée "
                   "seulement sur opt-in explicite "
                   "simulate_network=true (défaut false, "
                   "aucune écriture) ; "
                   "aucune compatibilité d'appareil, de "
                   "réseau/NAS ou de GPU AMD réel n'est "
                   "annoncée sans mesure réelle.",
    }

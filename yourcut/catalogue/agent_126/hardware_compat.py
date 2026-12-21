"""Agent 126 — compatibilité matérielle (logique pure, non branchée).

Routes fermées, aucun nom libre vers FFmpeg/OBS, aucun identifiant
d'appareil ni chemin réseau exposé à l'IA, aucun secret dans une URL.
"""
import re
from dataclasses import dataclass

# Encodeurs matériel connus (miroir fermé de engines/ffmpeg/encoders.py)
GPU_ENCODERS = {
    "nvidia": ("hevc_nvenc", "av1_nvenc"),
    "amd": (),          # AMF/VAAPI exclus volontairement (hwupload requis)
    "intel": ("hevc_qsv", "av1_qsv"),
    "apple": ("hevc_videotoolbox",),
}
CAPTURE_KINDS = {"capture_card", "pro_camera", "usb_microphone", "audio_interface"}
_CRED_URL = re.compile(r"^[a-z][a-z0-9+.-]*://[^/@\s]+@", re.I)
_UNC = re.compile(r"^\\\\[^\\]+\\[^\\]+")
_NET_SCHEME = re.compile(r"^(smb|nfs|afp)://", re.I)

@dataclass(frozen=True)
class Verdict:
    status: str        # codee_non_prouvee | a_creer | refuse
    route: str         # obs_indirect | nvenc_fallback | software | none
    reason: str

def classify_capture(kind: str, *, via_obs_scene: bool) -> Verdict:
    """Cartes d'acquisition/caméras pro/micros USB/interfaces audio.

    YourCut n'énumère aucun périphérique : seul OBS (scène déjà
    configurée par l'utilisateur, enregistrement approuvé) y donne accès.
    """
    if kind not in CAPTURE_KINDS:
        return Verdict("refuse", "none", "type de périphérique inconnu")
    if via_obs_scene:
        return Verdict("codee_non_prouvee", "obs_indirect",
                       "accès indirect via scène OBS, aucun matériel réel prouvé")
    return Verdict("a_creer", "none",
                   "aucune énumération/capture directe dans YourCut")

def classify_gpu(vendor: str, available_encoders) -> Verdict:
    vendor = vendor.lower()
    if vendor not in GPU_ENCODERS:
        return Verdict("refuse", "software", "vendeur inconnu, repli logiciel")
    wanted = GPU_ENCODERS[vendor]
    if not wanted:
        return Verdict("a_creer", "software",
                       "AMF/VAAPI exclus (hwupload), encodage logiciel seul")
    present = [e for e in wanted if e in set(available_encoders)]
    if present:
        # Listé par ffmpeg != utilisable : repli seulement, logiciel d'abord.
        return Verdict("codee_non_prouvee", "nvenc_fallback" if vendor == "nvidia" else "hardware_fallback",
                       f"{present[0]} listé, utilisabilité GPU non prouvée")
    return Verdict("codee_non_prouvee", "software",
                   "aucun encodeur matériel listé, logiciel déterministe")

def classify_storage(path: str) -> Verdict:
    """Disques réseau / NAS : jamais d'identifiant dans l'URL, pas de
    promesse d'atomicité/latence sans preuve sur montage réel."""
    if not isinstance(path, str) or not path.strip():
        return Verdict("refuse", "none", "chemin vide")
    if _CRED_URL.match(path):
        return Verdict("refuse", "none", "identifiant dans l'URL interdit")
    if _UNC.match(path) or _NET_SCHEME.match(path):
        return Verdict("a_creer", "none",
                       "réseau/NAS non géré: copie confinée locale requise, "
                       "latence/atomicité/verrouillage non prouvés")
    return Verdict("codee_non_prouvee", "software",
                   "chemin local: import copié dans le magasin confiné")

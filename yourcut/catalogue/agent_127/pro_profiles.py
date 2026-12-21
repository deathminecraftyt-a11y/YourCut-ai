"""Agent 127 — logique pure (non branchée) : compatibilité Intel/ARM64
et profils de montage pro par genre (ids 1109-1117).

Reflète l'existant prouvé dans le dépôt, sans le sur-vendre :
- Intel : yourcut/engines/ffmpeg/encoders.py CANDIDATES — QSV seulement
  en repli HEVC/AV1 (hevc_qsv, av1_qsv), logiciel d'abord, VAAPI/AMF
  exclus volontairement, aucun h264_qsv. Aucune preuve sur GPU Intel réel.
- ARM64 : packaging/macos/build-dmg.sh --arch arm64|x86_64 et matrice
  .github/workflows/release-test.yml (macos arm64, linux/windows x86_64
  seulement). Aucune preuve sur appareil ARM64 réel.
- Genres : aucun profil/template par genre dans yourcut/ (substrat
  générique : timeline, presets youtube/shorts/master ProRes,
  templates titre/lower-third, QA ffprobe/loudness/noir/silence).
  Les profils ci-dessous sont la spécification à brancher, fermée :
  aucun paramètre libre, fail-closed sur genre inconnu.

QA héritée des skills video-creator-ai / in-this-town-qa-video :
regarder la vidéo entière, durée/résolution/audio vérifiés, pas de
plan noir involontaire, voix non débordante, non-vérifié listé.
"""
from __future__ import annotations

# --- 1109 : GPU Intel (table fermée, miroir de encoders.CANDIDATES) ---
_QSV = {"hevc": "hevc_qsv", "av1": "av1_qsv"}  # h264 : absent (trou connu)
_SOFTWARE = {"h264": "libx264", "hevc": "libx265", "av1": "libsvtav1"}


def assess_intel_gpu(family: str, available_encoders) -> dict:
    """Route d'encodage sur GPU Intel ; ne prétend jamais un test matériel."""
    if family not in _SOFTWARE:
        raise ValueError(f"famille inconnue: {family!r} (fail-closed)")
    available = set(available_encoders or ())
    qsv = _QSV.get(family)
    if qsv and qsv in available:
        return {"family": family, "encoder": qsv, "hardware": "intel_qsv",
                "fallback": True, "hardware_proven": False,
                "note": "QSV listé par ffmpeg != GPU utilisable ; "
                        "retry logiciel requis si démarrage échoue"}
    return {"family": family, "encoder": _SOFTWARE[family],
            "hardware": "software", "fallback": qsv is None,
            "hardware_proven": False,
            "note": ("aucun h264_qsv dans la table actuelle" if qsv is None
                     else f"{qsv} absent ; VAAPI exclu par conception")}


# --- 1110 : ARM64 (miroir packaging + matrice release-test) ---
_ARM64_SUPPORTED = {("macos", "arm64"), ("macos", "aarch64")}
_X86_SUPPORTED = {("linux", "x86_64"), ("windows", "x86_64"),
                  ("macos", "x86_64")}


def assess_arm64(os_name: str, machine: str) -> dict:
    os_n, mach = (os_name or "").lower(), (machine or "").lower()
    if (os_n, mach) in _ARM64_SUPPORTED:
        return {"supported": True, "arch": "arm64", "device_proven": False,
                "note": "DMG arm64 scripté + CI macos arm64 ; "
                        "aucun appareil réel testé"}
    if (os_n, mach) in _X86_SUPPORTED:
        return {"supported": True, "arch": "x86_64", "device_proven": False,
                "note": "build x86_64 existant"}
    return {"supported": False, "arch": mach or None, "device_proven": False,
            "note": "linux/windows ARM64 non packagés (x86_64 seulement) ; "
                    "fail-closed"}


# --- 1111-1117 : profils pro par genre (catalogue fermé) ---
# loudness : EBU R128 -23 LUFS broadcast, -14 LUFS en ligne (presets
# existants), None = master sans normalisation (ProRes existant).
GENRE_PROFILES = {
    "long_metrage": {  # 1111
        "duration_s": (2400, 14400), "aspects": ("2.39:1", "1.85:1", "16:9"),
        "fps": ("24/1", "24000/1001", "25/1"), "loudness_lufs": None,
        "segments": ("acte_1", "acte_2", "acte_3", "generique"),
        "delivery": ("yourcut-master-prores",),
        "qa": ("full_watch", "no_black", "audio_present", "subtitles_sidecar")},
    "documentaire": {  # 1112
        "duration_s": (600, 7200), "aspects": ("16:9", "4:3"),
        "fps": ("25/1", "30000/1001", "24/1"), "loudness_lufs": -23.0,
        "segments": ("intro", "chapitres", "conclusion", "generique"),
        "delivery": ("yourcut-master-prores", "yourcut-youtube-1080p"),
        "qa": ("full_watch", "no_black", "voice_no_overlap", "sources_cited")},
    "serie": {  # 1113
        "duration_s": (1200, 3600), "aspects": ("16:9", "2:1"),
        "fps": ("25/1", "24000/1001"), "loudness_lufs": -23.0,
        "segments": ("previously", "actes", "cliffhanger", "generique"),
        "delivery": ("yourcut-master-prores",),
        "qa": ("full_watch", "episode_numbering", "recap_consistency")},
    "publicite": {  # 1114
        "duration_s": (5, 120), "aspects": ("16:9", "9:16", "1:1"),
        "fps": ("25/1", "30/1"), "loudness_lufs": -23.0,
        "segments": ("hook", "produit", "cta", "logo_final"),
        "delivery": ("yourcut-youtube-1080p", "yourcut-shorts"),
        "qa": ("safe_zones", "logo_present", "text_legible_phone",
               "duration_exact")},
    "clip_musical": {  # 1115
        "duration_s": (60, 600), "aspects": ("16:9", "9:16"),
        "fps": ("25/1", "30/1", "24/1"), "loudness_lufs": -14.0,
        "segments": ("intro", "couplets", "refrains", "outro"),
        "delivery": ("yourcut-youtube-1080p", "yourcut-shorts"),
        "qa": ("beat_sync", "no_black", "audio_present", "rights_music")},
    "emission_tv": {  # 1116
        "duration_s": (1200, 7200), "aspects": ("16:9",),
        "fps": ("25/1", "50/1"), "loudness_lufs": -23.0,
        "segments": ("generique", "plateau", "magnetos", "generique_fin"),
        "delivery": ("yourcut-master-prores",),
        "qa": ("full_watch", "lower_thirds", "safe_zones", "loudness_ebu")},
    "journal_tv": {  # 1117
        "duration_s": (600, 3600), "aspects": ("16:9",),
        "fps": ("25/1", "50/1"), "loudness_lufs": -23.0,
        "segments": ("generique", "titres", "sujets", "meteo", "generique_fin"),
        "delivery": ("yourcut-master-prores",),
        "qa": ("lower_thirds", "safe_zones", "loudness_ebu",
               "duration_exact", "sources_cited")},
}


def validate_genre_plan(genre: str, *, duration_s, aspect, fps,
                        loudness_lufs, segments) -> list:
    """Issues d'un plan vs profil fermé ; [] = conforme. Fail-closed."""
    profile = GENRE_PROFILES.get(genre)
    if profile is None:
        raise ValueError(f"genre inconnu: {genre!r} (fail-closed)")
    issues = []
    lo, hi = profile["duration_s"]
    if not isinstance(duration_s, (int, float)) or not lo <= duration_s <= hi:
        issues.append(f"duration_s hors [{lo}, {hi}] pour {genre}")
    if aspect not in profile["aspects"]:
        issues.append(f"aspect {aspect!r} non admis pour {genre}")
    if fps not in profile["fps"]:
        issues.append(f"fps {fps!r} non admis pour {genre}")
    target = profile["loudness_lufs"]
    if target is None:
        if loudness_lufs is not None:
            issues.append("master cinéma : pas de normalisation loudness")
    elif loudness_lufs is None or abs(loudness_lufs - target) > 0.5:
        issues.append(f"loudness cible {target} LUFS (±0.5)")
    missing = [s for s in profile["segments"] if s not in (segments or ())]
    if missing:
        issues.append(f"segments manquants: {', '.join(missing)}")
    return issues

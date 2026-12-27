"""Miniatures et métadonnées mesurées (lot wave2-z01, 2026-12-27).

IDs MATRICE 77 (miniatures), 79 (métadonnées) et 104
(prévisualisation avant import), branchés sur des outils MCP
existants (``yourcut.asset_list`` paramètre ``media_preview``,
``yourcut.asset_deposit_list`` paramètre ``preview``) ; 105
(image par image) vit dans ``yourcut.preview_frame``
(``step``/``from_artifact_id``, voir read_tools).

Mesure réelle et bornée : l'image est décodée localement (Pillow,
déjà utilisé par YourCut), la miniature PNG est produite en
mémoire (aucune écriture en lecture), hashée, et renvoyée en
base64 borné. Métadonnées mesurées sur le fichier : format, mode,
dimensions, alpha, taille, EXIF en liste blanche stricte
(fabricant, modèle, date, orientation, logiciel) — le GPS et les
numéros de série ne sont jamais renvoyés.

Limites honnêtes : images décodables localement seulement ;
vidéo/audio/fichier absent = indisponible typé, aucun décodage
vidéo, aucune donnée inventée. Aucun chemin libre en entrée
(les appelants passent des chemins confinés déjà vérifiés) ni en
sortie.
"""
from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = ["validate_media_preview", "measure_image_preview",
           "unavailable_preview"]

_KEYS = {"thumbnail", "thumbnail_max_px", "metadata"}
_MAX_FILE_BYTES = 20 * 1024 * 1024
_MAX_PIXELS = 40_000_000
# EXIF en liste blanche : tag -> nom public. Jamais de GPS (34853),
# jamais de numéro de série, jamais de commentaire libre.
_EXIF_WHITELIST = {271: "make", 272: "model", 305: "software",
                   306: "datetime", 274: "orientation",
                   33434: "exposure_time", 33437: "f_number",
                   34855: "iso", 37386: "focal_length"}


def validate_media_preview(raw: Any, name: str = "media_preview",
                           ) -> dict[str, Any]:
    """Valide l'objet fermé de prévisualisation (défauts bornés)."""
    if raw is True:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ValueError(
            f"{name} : objet attendu (thumbnail, "
            "thumbnail_max_px, metadata).")
    unknown = sorted(set(raw) - _KEYS)
    if unknown:
        raise ValueError(
            f"{name} : clé(s) non autorisée(s) : "
            + ", ".join(unknown) + ".")
    clean: dict[str, Any] = {"thumbnail": True, "metadata": True,
                             "thumbnail_max_px": 128}
    for key in ("thumbnail", "metadata"):
        if key in raw:
            if not isinstance(raw[key], bool):
                raise ValueError(f"{name}.{key} : booléen attendu.")
            clean[key] = raw[key]
    if "thumbnail_max_px" in raw:
        value = raw["thumbnail_max_px"]
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 16 <= value <= 256:
            raise ValueError(
                f"{name}.thumbnail_max_px : entier de 16 à 256.")
        clean["thumbnail_max_px"] = value
    if not clean["thumbnail"] and not clean["metadata"]:
        raise ValueError(
            f"{name} : thumbnail et/ou metadata doit être vrai.")
    return clean


def unavailable_preview(reason: str, *, thumbnail: bool = True,
                        metadata: bool = True) -> dict[str, Any]:
    """Indisponible typé honnête, jamais une miniature inventée."""
    out: dict[str, Any] = {}
    if thumbnail:
        out["thumbnail"] = {"id_matrice": 77,
                            "status": "unavailable",
                            "reason": reason}
    if metadata:
        out["metadata_measured"] = {"id_matrice": 79,
                                    "status": "unavailable",
                                    "reason": reason}
    return out


def _exif_public(image: Any) -> dict[str, Any]:
    public: dict[str, Any] = {}
    try:
        exif = image.getexif()
    except Exception:
        return public
    for tag, name in _EXIF_WHITELIST.items():
        value = exif.get(tag)
        if value is None:
            continue
        if isinstance(value, str):
            value = value.strip()[:80]
            if not value:
                continue
        elif isinstance(value, (int, float)) \
                and not isinstance(value, bool):
            value = round(float(value), 4) \
                if isinstance(value, float) else value
        else:
            # Rationnels EXIF (exposition, focale…) : valeur mesurée.
            try:
                value = round(float(value), 4)
            except (TypeError, ValueError, ZeroDivisionError):
                continue
        public[name] = value
    return public


def measure_image_preview(path: Path, options: Mapping[str, Any],
                          ) -> Optional[dict[str, Any]]:
    """Miniature (77) + métadonnées mesurées (79) d'une image locale.

    Retourne None si le fichier est absent, trop grand ou non
    décodable comme image — l'appelant renvoie alors
    ``unavailable_preview`` typé.
    """
    try:
        size_bytes = path.stat().st_size
    except OSError:
        return None
    if size_bytes <= 0 or size_bytes > _MAX_FILE_BYTES:
        return None
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.load()
            width, height = image.size
            if width <= 0 or height <= 0 \
                    or width * height > _MAX_PIXELS:
                return None
            out: dict[str, Any] = {}
            if options.get("metadata", True):
                out["metadata_measured"] = {
                    "id_matrice": 79, "status": "measured",
                    "format": image.format, "mode": image.mode,
                    "width": width, "height": height,
                    "has_alpha": image.mode in ("RGBA", "LA", "PA")
                                 or "transparency" in image.info,
                    "size_bytes": size_bytes,
                    "exif": _exif_public(image),
                    "gps_stripped": True,
                }
            if options.get("thumbnail", True):
                max_px = int(options.get("thumbnail_max_px", 128))
                thumb = image.convert("RGB")
                thumb.thumbnail((max_px, max_px))
                # Couleur moyenne mesurée sur la miniature décodée.
                sample = thumb.resize((1, 1))
                r, g, b = sample.getpixel((0, 0))[:3]
                buffer = io.BytesIO()
                thumb.save(buffer, format="PNG")
                raw = buffer.getvalue()
                out["thumbnail"] = {
                    "id_matrice": 77, "status": "measured",
                    "width": thumb.width, "height": thumb.height,
                    "source_width": width, "source_height": height,
                    "format": "png", "media_type": "image/png",
                    "size_bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "data_base64": base64.b64encode(raw).decode(
                        "ascii"),
                    "mean_color": {
                        "r": r, "g": g, "b": b,
                        "hex": f"#{r:02X}{g:02X}{b:02X}"},
                }
            return out
    except Exception:
        return None

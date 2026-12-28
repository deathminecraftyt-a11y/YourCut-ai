"""Lot wave6 VOIX-AE (2026-12-27) — IDs 381, 382, 482, 484, 606,
901, 902, 903. Aucun nouvel outil : extensions typées des outils
existants du MCP Quantum unique.

Honnêteté / limites (écrites dans chaque mesure) :
- 381 import After Effects : format OUVERT seulement — Lottie JSON
  (export AE Bodymovin), JSON AE générique
  {compositions:[{layers:[...]}]} et .aepx XML — converti en
  timeline (clips par calque, timing ip/op, opacité/position
  interpolées depuis les keyframes) + frames PNG rendues PIL.
  .aep binaire propriétaire refusé, expressions jamais exécutées,
  effets/plugins AE comptés en pertes, pas un moteur Adobe.
- 382 liaison externe : watch par polling confiné au bundle
  (register/poll) — empreinte SHA-256 relue, changement détecté,
  aperçu régénéré et versionné dans le bundle. Aucune application
  externe lancée, aucun Dynamic Link Adobe.
- 606 clonage vocal : porte d'autorisation + mesure seulement.
  Sans consentement signé v3 vérifié par un magasin de confiance
  hôte ET runner Pocket provisionnés hors MCP, aucun audio cloné
  n'est produit (authorization_verified=false, cloned_audio=false,
  matrix_promotable=false). La mesure F0/spectrale référence vs
  source est réelle et relue sur les fichiers.
- 901/902/903 OAuth : flux MOCK local confiné seulement
  (authorization code + PKCE S256, code à usage unique hashé,
  jeton hashé, expiration, révocation, comptes/chaînes mock).
  Aucun vrai compte, aucune plateforme contactée, aucun réseau,
  connected=false toujours. Non promu.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import secrets
import struct
import time
import wave
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
from xml.etree import ElementTree

__all__ = ["VoixAeError", "ae_timeline_import", "dynamic_watch",
           "oauth_mock_flow", "clone_gate_measure",
           "validate_oauth_mock", "validate_clone_consent"]


class VoixAeError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(msg: str) -> VoixAeError:
    return VoixAeError("invalid_argument", msg)


# ---------------------------------------------------------------- 381
def _num(value, default=None):
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _kf_value(prop, frame, default):
    """Valeur interpolée d'une propriété Lottie {k:[{t,s}]} ou {k:v}."""
    if not isinstance(prop, dict):
        return default
    k = prop.get("k")
    if isinstance(k, (int, float)):
        return float(k)
    if isinstance(k, list) and k and all(
            isinstance(v, (int, float)) for v in k):
        return [float(v) for v in k]
    if isinstance(k, list):
        points = [(float(p["t"]), p.get("s"))
                  for p in k if isinstance(p, dict)
                  and isinstance(p.get("t"), (int, float))]
        if not points:
            return default
        points.sort(key=lambda p: p[0])
        if frame <= points[0][0]:
            return points[0][1]
        if frame >= points[-1][0]:
            return points[-1][1]
        for (t0, s0), (t1, s1) in zip(points, points[1:]):
            if t0 <= frame <= t1 and t1 > t0:
                r = (frame - t0) / (t1 - t0)
                if isinstance(s0, list) and isinstance(s1, list):
                    return [a + (b - a) * r
                            for a, b in zip(s0, s1)]
                if isinstance(s0, (int, float)) and isinstance(
                        s1, (int, float)):
                    return s0 + (s1 - s0) * r
                return s0
    return default


def _parse_ae(path: Path):
    data = path.read_bytes()
    if len(data) > 20_000_000:
        raise _invalid("import_after_effects : fichier > 20 Mo")
    suffix = path.suffix.lower()
    losses: list[str] = []
    if suffix == ".aep":
        raise VoixAeError(
            "engine_unavailable",
            "import_after_effects : .aep binaire propriétaire non "
            "parsé (aucun moteur Adobe) ; exporter en format "
            "ouvert .aepx XML ou Lottie/AE JSON puis réimporter.")
    if suffix == ".aepx":
        try:
            root_el = ElementTree.fromstring(data)
        except ElementTree.ParseError as exc:
            raise _invalid(
                f"import_after_effects : XML .aepx illisible "
                f"({exc})") from None
        comps = []
        for comp in root_el.iter():
            if comp.tag.rsplit("}", 1)[-1].lower() not in (
                    "composition", "comp"):
                continue
            fps = _num(comp.get("fps"), 30.0) or 30.0
            duration = _num(comp.get("duration"), 2.0) or 2.0
            layers = []
            for layer in comp:
                if layer.tag.rsplit("}", 1)[-1].lower() != "layer":
                    continue
                layers.append({
                    "name": (layer.get("name") or "calque")[:120],
                    "type": layer.get("type") or "unknown",
                    "text": (layer.get("text") or "")[:200],
                    "ip": (_num(layer.get("in"), 0.0) or 0.0) * fps,
                    "op": (_num(layer.get("out"), duration)
                           or duration) * fps,
                    "opacity": _num(layer.get("opacity"), 100.0),
                    "position": [
                        _num(layer.get("x"), 0.0) or 0.0,
                        _num(layer.get("y"), 0.0) or 0.0],
                    "keyframes": 0})
                if len(layers) > 500:
                    raise _invalid("import_after_effects : "
                                   "> 500 calques")
            comps.append({
                "name": (comp.get("name") or "composition")[:120],
                "width": int(_num(comp.get("width"), 640) or 640),
                "height": int(_num(comp.get("height"), 360) or 360),
                "fps": fps, "ip": 0.0, "op": duration * fps,
                "layers": layers})
            if len(comps) > 100:
                raise _invalid("import_after_effects : "
                               "> 100 compositions")
        if not comps:
            raise _invalid("import_after_effects : aucune "
                           "composition dans le .aepx")
        losses.append("effets/plugins/expressions AE non "
                      "convertis (jamais exécutés)")
        return "aepx", comps, losses
    if suffix == ".json":
        try:
            doc = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise _invalid("import_after_effects : JSON illisible"
                           ) from None
        if isinstance(doc, dict) and isinstance(
                doc.get("compositions"), list):
            comps = []
            for comp in doc["compositions"][:100]:
                if not isinstance(comp, dict):
                    continue
                fps = _num(comp.get("fps"), 30.0) or 30.0
                layers = []
                for layer in (comp.get("layers") or [])[:500]:
                    if not isinstance(layer, dict):
                        continue
                    layers.append({
                        "name": str(layer.get("name")
                                    or "calque")[:120],
                        "type": str(layer.get("type")
                                    or "unknown")[:40],
                        "text": str(layer.get("text") or "")[:200],
                        "ip": (_num(layer.get("in_s"), 0.0)
                               or 0.0) * fps,
                        "op": (_num(layer.get("out_s"),
                                    _num(comp.get("duration_s"),
                                         2.0)) or 2.0) * fps,
                        "opacity": _num(layer.get("opacity"), 100.0),
                        "position": layer.get("position")
                        or [0, 0],
                        "keyframes": len(
                            layer.get("keyframes") or [])})
                comps.append({
                    "name": str(comp.get("name")
                                or "composition")[:120],
                    "width": int(_num(comp.get("width"), 640)
                                 or 640),
                    "height": int(_num(comp.get("height"), 360)
                                  or 360),
                    "fps": fps, "ip": 0.0,
                    "op": (_num(comp.get("duration_s"), 2.0)
                           or 2.0) * fps,
                    "layers": layers})
            if not comps:
                raise _invalid("import_after_effects : JSON AE "
                               "sans composition")
            losses.append("effets/plugins AE non convertis")
            return "ae_json", comps, losses
        if not isinstance(doc, dict) or not isinstance(
                doc.get("layers"), list):
            raise _invalid("import_after_effects : JSON Lottie "
                           "(layers[]) ou AE (compositions[]) "
                           "attendu")
        fps = _num(doc.get("fr"), 30.0) or 30.0
        layers, keyframes = [], 0
        for layer in doc["layers"][:500]:
            if not isinstance(layer, dict):
                continue
            ks = layer.get("ks") or {}
            kf = 0
            for prop in ks.values():
                k = prop.get("k") if isinstance(prop, dict) else None
                if isinstance(k, list):
                    kf += sum(1 for item in k
                              if isinstance(item, dict)
                              and "t" in item)
            keyframes += kf
            text = ""
            if isinstance(layer.get("t"), dict):
                try:
                    text = str(layer["t"]["d"]["k"][0]["s"]["t"]
                               )[:200]
                except (KeyError, IndexError, TypeError):
                    text = ""
            layers.append({
                "name": str(layer.get("nm") or "calque")[:120],
                "type": {4: "shape", 5: "text", 2: "footage",
                         1: "solid", 3: "null"}.get(
                             layer.get("ty"), "unknown"),
                "text": text,
                "ip": _num(layer.get("ip"), _num(doc.get("ip"), 0)),
                "op": _num(layer.get("op"), _num(doc.get("op"), 60)),
                "ks": ks, "keyframes": kf})
        comps = [{
            "name": str(doc.get("nm") or "Lottie")[:120],
            "width": int(_num(doc.get("w"), 640) or 640),
            "height": int(_num(doc.get("h"), 360) or 360),
            "fps": fps,
            "ip": _num(doc.get("ip"), 0.0) or 0.0,
            "op": _num(doc.get("op"), 60.0) or 60.0,
            "layers": layers}]
        losses.append("expressions AE ignorées (jamais exécutées) ; "
                      "masques/effets Lottie non rendus")
        return "lottie_json", comps, losses
    raise _invalid("import_after_effects : .aepx ou JSON ouvert "
                   "seulement (.aep binaire refusé)")


_PALETTE = [(124, 58, 237), (56, 189, 248), (52, 211, 153),
            (251, 191, 36), (248, 113, 113), (167, 139, 250)]


def ae_timeline_import(path: Path, work: Path, *, frames: int,
                       width: int, height: int):
    """381 : import AE ouvert -> timeline clips + frames rendues."""
    fmt, comps, losses = _parse_ae(path)
    comp = comps[0]
    fps = comp["fps"] or 30.0
    span = max(1.0, comp["op"] - comp["ip"])
    clips = []
    for i, layer in enumerate(comp["layers"]):
        start_ms = int(round(max(0.0, layer["ip"] - comp["ip"])
                             / fps * 1000))
        end_ms = int(round(max(layer["ip"] + 1, layer["op"])
                           / fps * 1000))
        clips.append({
            "clip_id": f"ae_clip_{i + 1}", "track": f"V{i + 1}",
            "name": layer["name"], "type": layer["type"],
            "text": layer.get("text", ""),
            "start_ms": start_ms,
            "duration_ms": max(1, end_ms - start_ms),
            "keyframes": layer.get("keyframes", 0)})
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
    images, active_counts, opacities = [], [], []
    for f in range(frames):
        frame_no = comp["ip"] + span * (
            f / max(1, frames - 1))
        img = Image.new("RGB", (width, height), (18, 16, 38))
        draw = ImageDraw.Draw(img, "RGBA")
        active = 0
        for i, layer in enumerate(comp["layers"]):
            if not (layer["ip"] <= frame_no < layer["op"]):
                continue
            active += 1
            ks = layer.get("ks") or {}
            opacity = _kf_value(ks.get("o"), frame_no,
                                layer.get("opacity", 100.0))
            if isinstance(opacity, list):
                opacity = opacity[0] if opacity else 100.0
            opacity = max(0.0, min(100.0, float(opacity or 0)))
            opacities.append(round(opacity, 2))
            pos = _kf_value(ks.get("p"), frame_no,
                            layer.get("position") or [0, 0])
            if not isinstance(pos, list) or len(pos) < 2:
                pos = [0, 0]
            scale_x = width / max(1, comp["width"])
            scale_y = height / max(1, comp["height"])
            x = float(pos[0]) * scale_x
            y = float(pos[1]) * scale_y
            if x == 0 and y == 0:
                x, y = width / 2, height / 2
            color = _PALETTE[i % len(_PALETTE)] + (
                int(255 * opacity / 100),)
            label = layer.get("text") or layer["name"]
            draw.rounded_rectangle(
                [x - 110, y - 26 + i * 8, x + 110,
                 y + 26 + i * 8], radius=10, fill=color)
            draw.text((x, y + i * 8), str(label)[:40],
                      fill=(255, 255, 255, 255), font=font,
                      anchor="mm")
        active_counts.append(active)
        images.append(img)
    timeline = {
        "format": "yourcut.ae_timeline_import/1",
        "source_format": fmt, "composition": comp["name"],
        "width": comp["width"], "height": comp["height"],
        "fps": fps, "duration_ms": int(round(span / fps * 1000)),
        "clips": clips, "losses_fr": losses,
        "note_fr": "Import format ouvert converti en timeline "
                   "YourCut (clips par calque) + frames rendues ; "
                   "pas un moteur Adobe, .aep refusé."}
    out = work / "ae_timeline.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("timeline.json", json.dumps(
            timeline, ensure_ascii=False, indent=1))
        for i, img in enumerate(images):
            frame_path = work / f"ae_{i:04d}.png"
            img.save(frame_path)
            z.write(frame_path, f"frame_{i:04d}.png")
    changed = 0.0
    if len(images) >= 2:
        a, b = images[0].tobytes(), images[-1].tobytes()
        changed = round(sum(
            1 for i in range(0, len(a), 3)
            if a[i:i + 3] != b[i:i + 3]) / (len(a) / 3), 4)
    measurements = {
        "format": fmt, "compositions": len(comps),
        "layers": sum(len(c["layers"]) for c in comps),
        "keyframes": sum(c.get("keyframes", 0)
                         for c in clips),
        "timeline_clips": clips,
        "duration_ms": timeline["duration_ms"],
        "frames_rendered": len(images),
        "active_layers_per_frame": active_counts,
        "opacity_min": min(opacities) if opacities else None,
        "opacity_max": max(opacities) if opacities else None,
        "changed_pixel_ratio": changed,
        "losses_fr": losses, "adobe_engine_used": False,
        "matrix_promotable": True,
        "limite_fr": "381 borné : import AE en format ouvert "
                     "(Lottie/AE JSON/.aepx) converti en timeline "
                     "+ frames rendues, keyframes opacité/position "
                     "interpolés ; .aep propriétaire, effets/"
                     "plugins/expressions non convertis."}
    return out, "zip", measurements


# ---------------------------------------------------------------- 382
def dynamic_watch(clean, bundle: Path, asset_path: Path,
                  work: Path):
    """382 : watch polling confiné, aperçu régénéré versionné."""
    mode = clean.get("watch_mode") or "poll"
    digest = hashlib.sha256(asset_path.read_bytes()).hexdigest()
    catalog_path = bundle / "catalogs" / "dynamic_links.json"
    catalog = {"format": "yourcut.dynamic_links/1", "links": []}
    if catalog_path.is_file():
        try:
            loaded = json.loads(catalog_path.read_text(
                encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(
                    loaded.get("links"), list):
                catalog = loaded
        except (OSError, json.JSONDecodeError):
            pass
    key = f"{clean['app']}:{clean['asset_id']}"
    previous = next((link for link in catalog["links"]
                     if isinstance(link, dict)
                     and link.get("key") == key), None)
    changed = bool(previous
                   and previous.get("revision") != digest)
    version = int(previous.get("version", 1)) if previous else 1
    if changed:
        version += 1
    preview_rel = None
    preview_mean = None
    if mode in ("register", "poll") and (changed or not previous
                                         or not previous.get(
                                             "preview")):
        preview_dir = bundle / "catalogs" / "dynamic_previews"
        preview_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", key)
        preview_path = preview_dir / f"{safe}_v{version}.png"
        try:
            from PIL import Image
            with Image.open(asset_path) as img:
                thumb = img.convert("RGB")
                thumb.thumbnail((320, 320))
                thumb.save(preview_path)
                px = list(thumb.resize((1, 1)).getdata())[0]
                preview_mean = [int(c) for c in px]
        except Exception:
            from PIL import Image, ImageDraw
            img = Image.new("RGB", (320, 180), (30, 27, 75))
            ImageDraw.Draw(img).text(
                (12, 12), f"{clean['asset_id']} v{version}\n"
                f"{digest[:16]}", fill=(255, 255, 255))
            img.save(preview_path)
            preview_mean = [30, 27, 75]
        preview_rel = str(preview_path.relative_to(bundle))
    elif previous:
        preview_rel = previous.get("preview")
        preview_mean = previous.get("preview_mean_rgb")
    entry = {"key": key, "app": clean["app"],
             "asset_id": clean["asset_id"], "revision": digest,
             "history": (int(previous.get("history", 1)) + 1
                         if previous else 1),
             "version": version, "changed": changed,
             "watch_mode": mode, "preview": preview_rel,
             "preview_mean_rgb": preview_mean,
             "watched_at": datetime.now(timezone.utc).isoformat()}
    catalog["links"] = [link for link in catalog["links"]
                        if not (isinstance(link, dict)
                                and link.get("key") == key)]
    catalog["links"].append(entry)
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(json.dumps(
        catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    out = work / "dynamic_watch.json"
    out.write_text(json.dumps(entry, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    measurements = {
        "app": clean["app"], "asset_id": clean["asset_id"],
        "watch_mode": mode, "revision": digest,
        "changed": changed, "version": version,
        "preview": preview_rel,
        "preview_mean_rgb": preview_mean,
        "preview_refreshed": bool(preview_rel and (changed
                                                   or not previous)),
        "app_launched": False, "network_used": False,
        "catalog": "catalogs/dynamic_links.json",
        "matrix_promotable": True,
        "limite_fr": "382 borné : liaison par watch polling "
                     "confiné au bundle (empreinte relue, aperçu "
                     "régénéré versionné) ; aucune app externe "
                     "lancée, pas de Dynamic Link Adobe."}
    return out, "json", measurements


# ---------------------------------------------------------------- 606
def _read_wav_mono(path: Path):
    try:
        with wave.open(str(path), "rb") as w:
            ch, n, sr, width = (w.getnchannels(), w.getnframes(),
                                w.getframerate(), w.getsampwidth())
            raw = w.readframes(n)
    except (wave.Error, EOFError, OSError):
        return None, None
    if width != 2 or not raw:
        return None, None
    vals = struct.unpack(f"<{len(raw) // 2}h",
                         raw[:len(raw) // 2 * 2])
    mono = [sum(vals[i:i + ch]) / ch / 32768.0
            for i in range(0, len(vals), ch)]
    return mono, sr


def _f0_autocorr(samples, sr):
    if not samples or not sr or len(samples) < sr // 20:
        return None
    seg = samples[:min(len(samples), sr)]
    mean = sum(seg) / len(seg)
    seg = [s - mean for s in seg]
    energy = sum(s * s for s in seg)
    if energy <= 1e-9:
        return None
    best_lag, best = None, 0.0
    for lag in range(sr // 400, sr // 60):
        corr = sum(seg[i] * seg[i + lag]
                   for i in range(0, len(seg) - lag, 2))
        if corr > best:
            best, best_lag = corr, lag
    return round(sr / best_lag, 2) if best_lag else None


def _spectral_centroid(samples, sr):
    if not samples or not sr:
        return None
    seg = samples[:min(len(samples), 8192)]
    num = den = 0.0
    for k in range(1, 256):
        re_ = sum(seg[i] * math.cos(2 * math.pi * k * i
                                    / len(seg))
                  for i in range(0, len(seg), 4))
        im_ = sum(seg[i] * math.sin(2 * math.pi * k * i
                                    / len(seg))
                  for i in range(0, len(seg), 4))
        mag = math.hypot(re_, im_)
        freq = k * sr / len(seg)
        num += freq * mag
        den += mag
    return round(num / den, 2) if den else None


def validate_clone_consent(consent_path: Path, reference_path: Path,
                           voice_profile_id: str) -> dict:
    """Porte 606 avant approbation : liaison hash/profil/expiration
    relue sur le document fourni. N'autorise jamais à elle seule :
    sans magasin de confiance hôte, authorization_verified=false."""
    try:
        doc = json.loads(consent_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise _invalid("clone_authorized : consentement JSON "
                       "illisible") from None
    if not isinstance(doc, dict):
        raise _invalid("clone_authorized : consentement objet "
                       "requis")
    ref_hash = hashlib.sha256(
        reference_path.read_bytes()).hexdigest()
    if doc.get("reference_audio_sha256") != ref_hash:
        raise VoixAeError(
            "consent_reference_mismatch",
            "clone_authorized refusé : le consentement ne couvre "
            "pas cet enregistrement de référence exact "
            "(hash différent). Aucun audio produit.")
    if doc.get("voice_profile_id") != voice_profile_id:
        raise VoixAeError(
            "consent_profile_mismatch",
            "clone_authorized refusé : consentement pour un "
            "autre profil vocal. Aucun audio produit.")
    attest = doc.get("attestations") or {}
    if not attest or not all(attest.values()):
        raise VoixAeError(
            "consent_incomplete",
            "clone_authorized refusé : attestations du "
            "consentement incomplètes. Aucun audio produit.")
    expires = doc.get("expires_at")
    try:
        exp = datetime.fromisoformat(
            str(expires).replace("Z", "+00:00"))
        if exp.tzinfo is None or exp <= datetime.now(timezone.utc):
            raise ValueError
    except (ValueError, TypeError):
        raise VoixAeError(
            "consent_expired",
            "clone_authorized refusé : consentement expiré ou "
            "sans expiration valide. Aucun audio produit."
            ) from None
    return {"consent_schema": doc.get("schema"),
            "consent_id": doc.get("consent_id"),
            "reference_sha256": ref_hash,
            "expires_at": expires,
            "purposes": doc.get("purposes"),
            "languages": doc.get("languages")}


def clone_gate_measure(consent_info: Mapping, reference_path: Path,
                       source_path: Path | None, work: Path):
    """606 : mesure réelle, aucun audio cloné sans autorisation
    vérifiée par l'hôte + runner Pocket (absents ici)."""
    ref, sr = _read_wav_mono(reference_path)
    src, sr2 = (_read_wav_mono(source_path)
                if source_path else (None, None))
    ref_f0 = _f0_autocorr(ref, sr) if ref else None
    src_f0 = _f0_autocorr(src, sr2) if src else None
    result = {
        "format": "yourcut.voice_clone_gate/1",
        "matrix_id": 606, "matrix_promotable": False,
        "authorization_verified": False,
        "cloned_audio_produced": False,
        "consent": dict(consent_info),
        "measurement": {
            "reference_f0_hz": ref_f0,
            "source_f0_hz": src_f0,
            "f0_distance_hz": (round(abs(ref_f0 - src_f0), 2)
                               if ref_f0 and src_f0 else None),
            "reference_spectral_centroid_hz":
                _spectral_centroid(ref, sr) if ref else None,
            "source_spectral_centroid_hz":
                _spectral_centroid(src, sr2) if src else None,
            "reference_duration_ms": (
                int(len(ref) * 1000 / sr) if ref and sr else None),
            "source_duration_ms": (
                int(len(src) * 1000 / sr2) if src and sr2 else None),
        },
        "disclosure_fr": "Voix IA : aucun clonage produit ici.",
        "note_fr": "Clonage vocal (606) NON promu : consentement "
                   "lié au hash et mesuré, mais autorisation non "
                   "vérifiée par un magasin de confiance hôte et "
                   "runner Pocket absent — aucun audio cloné, "
                   "rien inventé. L'IA ne déclare jamais "
                   "l'autorisation en paramètre."}
    out = work / "voice_clone_gate.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    return out, "json", result


# ------------------------------------------------------------ 901-903
_OAUTH_ACTIONS = ("start", "authorize", "exchange", "accounts",
                  "revoke")
_LABEL = re.compile(r"^[^\s<>:\"/\\|?*][^<>:\"/\\|?*]{0,79}$")


def validate_oauth_mock(payload: Any) -> dict:
    if not isinstance(payload, Mapping):
        raise _invalid("oauth_mock : objet requis")
    unknown = sorted(set(payload) - {
        "action", "platform", "account_label", "channel_id",
        "channel_label", "code", "code_verifier", "state",
        "code_challenge", "scopes"})
    if unknown:
        raise _invalid("oauth_mock : clé(s) non autorisée(s) : "
                       + ", ".join(unknown))
    action = payload.get("action")
    if action not in _OAUTH_ACTIONS:
        raise _invalid("oauth_mock.action : "
                       + "/".join(_OAUTH_ACTIONS))
    clean: dict[str, Any] = {"action": action}
    for key in ("platform", "account_label", "channel_id",
                "channel_label"):
        value = payload.get(key)
        if value is not None:
            if not isinstance(value, str) or not _LABEL.match(
                    value.strip()):
                raise _invalid(f"oauth_mock.{key} : libellé "
                               "simple requis (sans secret/URL)")
            clean[key] = value.strip()
    for key, maxlen in (("code", 128), ("code_verifier", 128),
                        ("state", 128), ("code_challenge", 128)):
        value = payload.get(key)
        if value is not None:
            if not isinstance(value, str) or not (
                    8 <= len(value) <= maxlen) or any(
                        ord(c) < 33 for c in value):
                raise _invalid(f"oauth_mock.{key} : texte "
                               "8..128 sans espace requis")
            clean[key] = value
    scopes = payload.get("scopes")
    if scopes is not None:
        if not isinstance(scopes, list) or not 1 <= len(scopes) <= 8 \
                or any(s not in ("read", "upload", "manage")
                       for s in scopes):
            raise _invalid("oauth_mock.scopes : sous-ensemble "
                           "read/upload/manage")
        clean["scopes"] = sorted(set(scopes))
    if action == "start":
        for key in ("platform", "account_label", "state",
                    "code_challenge"):
            if not clean.get(key):
                raise _invalid(f"oauth_mock.{key} requis pour "
                               "start (flux mock)")
    if action in ("authorize", "exchange", "revoke") \
            and not clean.get("platform"):
        raise _invalid("oauth_mock.platform requis")
    if action == "exchange" and not (
            clean.get("code") and clean.get("code_verifier")):
        raise _invalid("oauth_mock code + code_verifier requis "
                       "pour exchange (PKCE)")
    return clean


def _mock_store(root: Path) -> tuple[Path, dict]:
    path = root / ".yourcut-mcp" / "oauth-mock.json"
    store = {"format": "yourcut.oauth_mock/1", "flows": [],
             "accounts": []}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                store = loaded
        except (OSError, json.JSONDecodeError):
            pass
    return path, store


def _save_mock(path: Path, store: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.replace(path)


def oauth_mock_flow(root: Path, clean: Mapping[str, Any]) -> dict:
    """901/902/903 : flux OAuth MOCK confiné, aucun vrai compte."""
    path, store = _mock_store(Path(root))
    now = datetime.now(timezone.utc)
    action = clean["action"]
    base = {"mock": True, "connected": False,
            "network_used": False, "external_call_made": False,
            "real_account": False, "matrix_promotable": False,
            "note_fr": "OAuth MOCK local confiné seulement "
                       "(901/902/903) : aucun vrai compte, aucune "
                       "plateforme contactée, connected=false. "
                       "Non promu."}
    flows = store.setdefault("flows", [])
    accounts = store.setdefault("accounts", [])
    if action == "start":
        flow_id = "mockflow_" + secrets.token_hex(8)
        flows.append({
            "flow_id": flow_id, "platform": clean["platform"],
            "account_label": clean["account_label"],
            "channel_id": clean.get("channel_id"),
            "channel_label": clean.get("channel_label"),
            "scopes": clean.get("scopes") or ["read"],
            "state_sha256": hashlib.sha256(
                clean["state"].encode()).hexdigest(),
            "code_challenge": clean["code_challenge"],
            "status": "awaiting_authorize",
            "expires_at": (now + timedelta(minutes=10)
                           ).isoformat()})
        _save_mock(path, store)
        return {**base, "action": action, "flow_id": flow_id,
                "status": "awaiting_authorize",
                "pkce_method": "S256",
                "authorization_url": None,
                "browser_opened": False}
    if action == "accounts":
        out = []
        for acc in accounts:
            expired = acc.get("expires_at") and \
                acc["expires_at"] <= now.isoformat()
            out.append({
                "platform": acc["platform"],
                "account_label": acc["account_label"],
                "channels": acc.get("channels") or [],
                "scopes": acc.get("scopes") or [],
                "status": ("expired" if expired
                           else acc.get("status")),
                "connected": False, "mock": True,
                "token_sha256": acc.get("token_sha256")})
        return {**base, "action": action, "accounts": out,
                "total_accounts": len(out),
                "total_channels": sum(len(a["channels"])
                                      for a in out)}
    flow = next((f for f in reversed(flows)
                 if f.get("platform") == clean.get("platform")
                 and f.get("status") in (
                     "awaiting_authorize", "authorized")), None)
    if action == "authorize":
        if flow is None or flow["status"] != "awaiting_authorize":
            raise _invalid("oauth_mock : aucun flux en attente "
                           "pour cette plateforme (start d'abord)")
        if flow["expires_at"] <= now.isoformat():
            flow["status"] = "expired"
            _save_mock(path, store)
            raise _invalid("oauth_mock : flux expiré, recommencer")
        code = secrets.token_urlsafe(24)
        flow["code_sha256"] = hashlib.sha256(
            code.encode()).hexdigest()
        flow["status"] = "authorized"
        _save_mock(path, store)
        return {**base, "action": action,
                "flow_id": flow["flow_id"], "code": code,
                "code_single_use": True,
                "status": "authorized"}
    if action == "exchange":
        if flow is None or flow["status"] != "authorized":
            raise _invalid("oauth_mock : aucun code autorisé en "
                           "attente (authorize d'abord)")
        if hashlib.sha256(clean["code"].encode()).hexdigest() \
                != flow.get("code_sha256"):
            raise _invalid("oauth_mock : code invalide ou déjà "
                           "utilisé")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(
            clean["code_verifier"].encode()).digest()
        ).decode().rstrip("=")
        if challenge != flow.get("code_challenge"):
            raise _invalid("oauth_mock : PKCE S256 refusé "
                           "(code_verifier ne correspond pas)")
        flow["status"] = "exchanged"
        flow.pop("code_sha256", None)
        token = secrets.token_urlsafe(32)
        channels = []
        if flow.get("channel_id"):
            channels.append({
                "channel_id": flow["channel_id"],
                "channel_label": flow.get("channel_label")})
        account = {
            "platform": flow["platform"],
            "account_label": flow["account_label"],
            "channels": channels, "scopes": flow["scopes"],
            "status": "mock_connected",
            "token_sha256": hashlib.sha256(
                token.encode()).hexdigest(),
            "expires_at": (now + timedelta(hours=1)).isoformat()}
        accounts[:] = [a for a in accounts if not (
            a.get("platform") == account["platform"]
            and a.get("account_label")
            == account["account_label"])]
        accounts.append(account)
        _save_mock(path, store)
        return {**base, "action": action,
                "flow_id": flow["flow_id"],
                "status": "mock_connected",
                "account_label": account["account_label"],
                "channels": channels, "scopes": flow["scopes"],
                "token_sha256": account["token_sha256"],
                "token_returned": False,
                "expires_at": account["expires_at"]}
    if action == "revoke":
        before = len(accounts)
        accounts[:] = [a for a in accounts
                       if a.get("platform")
                       != clean.get("platform")]
        _save_mock(path, store)
        return {**base, "action": action,
                "revoked": before - len(accounts),
                "status": "revoked"}
    raise _invalid(f"oauth_mock action inconnue : {action}")

"""Bibliothèques d'assets créatifs YourCut (agent 82, ids 713-721).

Pure logique stdlib : registre typé d'assets (asset_id seulement, aucun
chemin libre), validation de licence, recherche, et générateurs
procéduraux déterministes (SVG fonds/cadres/masques/illustrations,
paramètres textures/particules, WAV bruitages synthétisés).
Aucun asset tiers n'est embarqué : les entrées externes exigent une
licence libre explicite et une attribution quand elle l'impose.
Musiques (720) et voix (721) : registre seulement — le contenu musical
licencié et les poids TTS restent externes (voir spec.json).
"""
from __future__ import annotations

import hashlib
import io
import math
import random
import struct
import wave
from dataclasses import dataclass, field

KINDS = ("illustration", "texture", "background", "frame", "mask",
         "particle", "sfx", "music", "voice")
FREE_LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT",
                 "Apache-2.0", "OFL-1.1", "procedural-yourcut"}
ATTRIBUTION_REQUIRED = {"CC-BY-4.0", "CC-BY-SA-4.0", "OFL-1.1"}


@dataclass(frozen=True)
class AssetEntry:
    asset_id: str
    kind: str
    title: str
    license: str
    attribution: str = ""
    tags: tuple = ()
    params: dict = field(default_factory=dict)

    def validate(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"kind inconnu: {self.kind}")
        if not self.asset_id or "/" in self.asset_id or ".." in self.asset_id:
            raise ValueError("asset_id invalide (identifiant opaque seulement)")
        if self.license not in FREE_LICENSES:
            raise ValueError(f"licence non libre/refusée: {self.license}")
        if self.license in ATTRIBUTION_REQUIRED and not self.attribution:
            raise ValueError("attribution requise pour cette licence")


class Library:
    def __init__(self) -> None:
        self._entries: dict[str, AssetEntry] = {}

    def add(self, entry: AssetEntry) -> str:
        entry.validate()
        if entry.asset_id in self._entries:
            raise ValueError(f"asset_id en double: {entry.asset_id}")
        self._entries[entry.asset_id] = entry
        return entry.asset_id

    def search(self, kind: str, query: str = "", tag: str = "") -> list[AssetEntry]:
        if kind not in KINDS:
            raise ValueError(f"kind inconnu: {kind}")
        q = query.lower()
        return [e for e in self._entries.values() if e.kind == kind
                and (not q or q in e.title.lower())
                and (not tag or tag in e.tags)]


def _seeded(seed: int) -> random.Random:
    return random.Random(seed)


def procedural_svg(kind: str, seed: int, width: int = 1920, height: int = 1080,
                   color: str = "#1D4ED8") -> str:
    """SVG déterministe pour illustration/fond/cadre/masque (713/715/716/717)."""
    if kind not in ("illustration", "background", "frame", "mask"):
        raise ValueError(f"SVG procédural non supporté: {kind}")
    if not (16 <= width <= 7680 and 16 <= height <= 4320):
        raise ValueError("dimensions hors limites")
    rng = _seeded(seed)
    shapes = []
    if kind == "background":
        shapes.append(f'<rect width="{width}" height="{height}" fill="{color}"/>')
        for _ in range(24):
            shapes.append(f'<circle cx="{rng.randint(0,width)}" cy="{rng.randint(0,height)}" '
                          f'r="{rng.randint(20,180)}" fill="#FFFFFF" opacity="0.08"/>')
    elif kind == "frame":
        m = max(8, width // 48)
        shapes.append(f'<rect x="{m}" y="{m}" width="{width-2*m}" height="{height-2*m}" '
                      f'fill="none" stroke="{color}" stroke-width="{m//2}"/>')
    elif kind == "mask":
        shapes.append(f'<rect width="{width}" height="{height}" fill="#000000"/>')
        shapes.append(f'<ellipse cx="{width//2}" cy="{height//2}" rx="{width//3}" '
                      f'ry="{height//3}" fill="#FFFFFF"/>')
    else:  # illustration: composition géométrique abstraite, aucun asset tiers
        shapes.append(f'<rect width="{width}" height="{height}" fill="#0B1220"/>')
        for _ in range(12):
            shapes.append(f'<rect x="{rng.randint(0,width)}" y="{rng.randint(0,height)}" '
                          f'width="{rng.randint(40,320)}" height="{rng.randint(40,320)}" '
                          f'fill="{color}" opacity="0.55"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
            f'height="{height}">' + "".join(shapes) + "</svg>")


def procedural_params(kind: str, seed: int) -> dict:
    """Paramètres déterministes textures (714) / particules (718)."""
    rng = _seeded(seed)
    if kind == "texture":
        return {"type": rng.choice(["grain", "paper", "brushed", "noise"]),
                "scale": round(rng.uniform(0.5, 4.0), 3),
                "opacity": round(rng.uniform(0.05, 0.6), 3), "seed": seed}
    if kind == "particle":
        return {"emitter": rng.choice(["point", "line", "area"]),
                "count": rng.randint(50, 2000),
                "gravity": round(rng.uniform(-2.0, 2.0), 3),
                "lifetime_s": round(rng.uniform(0.5, 5.0), 3), "seed": seed}
    raise ValueError(f"paramètres procéduraux non supportés: {kind}")


def synth_sfx_wav(preset: str, duration_s: float = 0.5, sample_rate: int = 22050) -> bytes:
    """Bruitage synthétisé (719) : whoosh/pop/click, WAV PCM16 stdlib."""
    if preset not in ("whoosh", "pop", "click"):
        raise ValueError(f"preset sfx inconnu: {preset}")
    if not (0.05 <= duration_s <= 5.0):
        raise ValueError("durée hors limites")
    n = int(duration_s * sample_rate)
    rng = _seeded(int(hashlib.sha256(preset.encode()).hexdigest()[:8], 16))
    frames = bytearray()
    prev = 0.0
    for i in range(n):
        t = i / sample_rate
        env = math.sin(math.pi * i / max(1, n - 1))
        if preset == "whoosh":  # bruit filtré passe-bas simple
            prev = 0.85 * prev + 0.15 * rng.uniform(-1, 1)
            v = prev * env
        elif preset == "pop":
            v = math.sin(2 * math.pi * (600 - 400 * t / duration_s) * t) * env
        else:
            v = (1.0 if i < sample_rate // 200 else 0.0) * math.exp(-60 * t)
        frames += struct.pack("<h", int(max(-1, min(1, v)) * 32767))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sample_rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()

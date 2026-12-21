"""Prototype pur « contrat proxy média mobile » (YourCut AI by Quantum).

Simulation mémoire seulement, aucun branchement produit, aucun
transcodage : un proxy est un enregistrement lié à l'empreinte SHA-256
et à la version de l'asset original, à résolution et fps bornés pour
mobile, basculable proxy/original sans perte d'identifiants ni de
temps (le clip reste exprimé en images de la base de temps originale).

L'IA ne fournit jamais de chemin : demande fermée ``{asset_id,
asset_sha256, preset}`` ou ``{asset_id, asset_sha256, largeur, hauteur,
fps_num, fps_den}``. Toute clé de chemin libre est refusée nommément,
toute clé inconnue aussi (fail-closed, jamais d'exception sur entrée
hostile).

Contrat documenté dans ``docs/catalogue/proxy-media-sim.md``.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import Mapping, Optional

# --- Bornes mobile (plafonds de contrat, pas des mesures appareil). ---
PROXY_MAX_LONG_EDGE = 1280          # 720p, portrait ou paysage
PROXY_MAX_SHORT_EDGE = 720
PROXY_MAX_PIXELS = 1280 * 720
PROXY_MIN_DIMENSION = 90
PROXY_MAX_FPS = Fraction(30, 1)
PROXY_MIN_FPS = Fraction(10, 1)     # sauf si l'original est plus lent
FPS_RATIO_MAX = 4                   # original/proxy entier, 1..4
ORIGINAL_MAX_DIMENSION = 16384
ORIGINAL_MAX_FPS = Fraction(240, 1)
DURATION_MAX_FRAMES = 240 * 4 * 3600  # 4 h à 240 fps : borne anti-DoS
VERSION_MAX = 10 ** 6

# Presets mobile : hauteur cible du petit côté, jamais d'upscale.
PRESETS: Mapping[str, int] = MappingProxyType({
    "mobile_360": 360,
    "mobile_540": 540,
    "mobile_720": 720,
})

# Estimation taille : intervalle, jamais un point ni une promesse.
# Bits/pixel/image H.264 proxy basse qualité + audio AAC borné.
BPP_BAS = Fraction(4, 100)
BPP_HAUT = Fraction(12, 100)
AUDIO_BPS_BAS = 64_000
AUDIO_BPS_HAUT = 96_000
SURCOUT_CONTENEUR = Fraction(2, 100)  # +2 % borne haute seulement

_ASSET_ID_RE = re.compile(r"asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]\Z")
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")
_CLES_PRESET = frozenset({"asset_id", "asset_sha256", "preset"})
_CLES_CUSTOM = frozenset({"asset_id", "asset_sha256", "largeur", "hauteur",
                          "fps_num", "fps_den"})
_CLES_CHEMIN = frozenset({
    "path", "filepath", "file_path", "chemin", "source", "source_path",
    "proxy_path", "output", "output_path", "url", "uri", "filename",
    "file_name", "nom_fichier", "dossier", "repertoire", "directory",
    "folder", "location", "emplacement", "ffmpeg_args", "filter",
})


def _est_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@dataclass(frozen=True)
class Resultat:
    statut: str            # "ok" | "refuse"
    code: str              # code stable
    proxy: Optional["Proxy"] = None
    clip: Optional["ClipResolu"] = None
    estimation: Optional[tuple] = None  # (bas, haut) octets

    def to_dict(self) -> dict:
        d = {"statut": self.statut, "code": self.code}
        if self.proxy is not None:
            d["proxy"] = self.proxy.to_dict()
        if self.clip is not None:
            d["clip"] = self.clip.to_dict()
        if self.estimation is not None:
            d["estimation_octets"] = {"bas": self.estimation[0],
                                      "haut": self.estimation[1]}
        return d


def _refus(code: str) -> Resultat:
    return Resultat("refuse", code)


@dataclass(frozen=True)
class AssetOriginal:
    """Original déposé par l'hôte (fixture mémoire, jamais un chemin)."""
    asset_id: str
    sha256: str
    largeur: int
    hauteur: int
    fps: Fraction
    duree_images: int      # en images de la base de temps originale
    version: int = 1
    type_media: str = "video"

    def __post_init__(self):
        # Erreur de programmation de l'hôte, pas entrée IA : on lève.
        if not isinstance(self.asset_id, str) \
                or not _ASSET_ID_RE.match(self.asset_id):
            raise ValueError("asset_id invalide")
        if not isinstance(self.sha256, str) \
                or not _HASH_RE.match(self.sha256):
            raise ValueError("sha256 invalide")
        for nom in ("largeur", "hauteur"):
            v = getattr(self, nom)
            if not _est_int(v) or not (2 <= v <= ORIGINAL_MAX_DIMENSION):
                raise ValueError(f"dimension invalide: {nom}")
        if not isinstance(self.fps, Fraction) \
                or not (Fraction(1, 2) <= self.fps <= ORIGINAL_MAX_FPS) \
                or self.fps.numerator > 240_000 \
                or self.fps.denominator > 1001:
            raise ValueError("fps invalide")
        if not _est_int(self.duree_images) \
                or not (1 <= self.duree_images <= DURATION_MAX_FRAMES):
            raise ValueError("duree_images invalide")
        if not _est_int(self.version) \
                or not (1 <= self.version <= VERSION_MAX):
            raise ValueError("version invalide")
        if self.type_media not in ("video", "audio", "image"):
            raise ValueError("type_media invalide")

    @property
    def duree_s(self) -> Fraction:
        return Fraction(self.duree_images, 1) / self.fps


@dataclass(frozen=True)
class Proxy:
    """Proxy lié à (asset_id, sha256, version) — aucun chemin stocké."""
    proxy_id: str
    asset_id: str
    asset_sha256: str
    asset_version: int
    largeur: int
    hauteur: int
    fps: Fraction
    duree_images_original: int  # temps toujours en base originale

    def __post_init__(self):
        # Même une fixture hôte ne peut pas créer un proxy hors bornes
        # mobile : la bascule ne doit jamais résoudre du 8K/60 « proxy ».
        if not isinstance(self.proxy_id, str) \
                or not re.match(r"proxy_[a-z0-9][a-z0-9_-]{0,62}\Z",
                                self.proxy_id):
            raise ValueError("proxy_id invalide")
        if not isinstance(self.asset_id, str) \
                or not _ASSET_ID_RE.match(self.asset_id) \
                or not isinstance(self.asset_sha256, str) \
                or not _HASH_RE.match(self.asset_sha256):
            raise ValueError("liaison asset invalide")
        if not _est_int(self.asset_version) \
                or not (1 <= self.asset_version <= VERSION_MAX):
            raise ValueError("asset_version invalide")
        if not _est_int(self.largeur) or not _est_int(self.hauteur) \
                or self.largeur % 2 or self.hauteur % 2 \
                or min(self.largeur, self.hauteur) < PROXY_MIN_DIMENSION \
                or max(self.largeur, self.hauteur) > PROXY_MAX_LONG_EDGE \
                or min(self.largeur, self.hauteur) > PROXY_MAX_SHORT_EDGE \
                or self.largeur * self.hauteur > PROXY_MAX_PIXELS:
            raise ValueError("geometrie proxy hors bornes")
        if not isinstance(self.fps, Fraction) \
                or not (0 < self.fps <= PROXY_MAX_FPS) \
                or self.fps.numerator > 240_000 \
                or self.fps.denominator > 1001:
            raise ValueError("fps proxy hors bornes")
        if not _est_int(self.duree_images_original) \
                or not (1 <= self.duree_images_original
                        <= DURATION_MAX_FRAMES):
            raise ValueError("duree proxy invalide")

    def to_dict(self) -> dict:
        return {
            "proxy_id": self.proxy_id, "asset_id": self.asset_id,
            "asset_sha256": self.asset_sha256,
            "asset_version": self.asset_version,
            "largeur": self.largeur, "hauteur": self.hauteur,
            "fps_num": self.fps.numerator, "fps_den": self.fps.denominator,
            "duree_images_original": self.duree_images_original,
        }


@dataclass(frozen=True)
class Clip:
    """Référence timeline : temps en images originales, [entree, sortie)."""
    clip_id: str
    asset_id: str
    entree_image: int
    sortie_image: int
    debut_timeline_image: int


@dataclass(frozen=True)
class ClipResolu:
    clip_id: str
    asset_id: str
    entree_image: int
    sortie_image: int
    debut_timeline_image: int
    source: str            # "proxy" | "original"
    proxy_id: Optional[str]
    largeur: int
    hauteur: int
    fps: Fraction

    def to_dict(self) -> dict:
        return {
            "clip_id": self.clip_id, "asset_id": self.asset_id,
            "entree_image": self.entree_image,
            "sortie_image": self.sortie_image,
            "debut_timeline_image": self.debut_timeline_image,
            "source": self.source, "proxy_id": self.proxy_id,
            "largeur": self.largeur, "hauteur": self.hauteur,
            "fps_num": self.fps.numerator, "fps_den": self.fps.denominator,
        }

    def identite_timeline(self) -> tuple:
        """Ce qui ne doit jamais changer lors d'une bascule."""
        return (self.clip_id, self.asset_id, self.entree_image,
                self.sortie_image, self.debut_timeline_image)


def _proxy_id(asset: AssetOriginal, largeur, hauteur, fps) -> str:
    graine = "|".join((asset.asset_id, asset.sha256, str(asset.version),
                       str(largeur), str(hauteur),
                       f"{fps.numerator}/{fps.denominator}"))
    return "proxy_" + hashlib.sha256(graine.encode()).hexdigest()[:16]


def _pair(v: int) -> int:
    return v if v % 2 == 0 else v - 1


def dimensions_preset(asset: AssetOriginal, preset: str) -> tuple:
    """Petit côté -> cible du preset, ratio préservé, pair, sans upscale."""
    cible = PRESETS[preset]
    petit = min(asset.largeur, asset.hauteur)
    if petit <= cible:
        return _pair(asset.largeur), _pair(asset.hauteur)
    echelle = Fraction(cible, petit)
    return (_pair(math.floor(asset.largeur * echelle)),
            _pair(math.floor(asset.hauteur * echelle)))


def fps_preset(asset: AssetOriginal) -> Fraction:
    """fps original divisé par le plus petit entier qui passe <= 30."""
    ratio = 1
    while asset.fps / ratio > PROXY_MAX_FPS and ratio < FPS_RATIO_MAX:
        ratio += 1
    return asset.fps / ratio


def estimer_taille(largeur, hauteur, fps: Fraction,
                   duree_s: Fraction) -> tuple:
    """Intervalle (bas, haut) en octets, déterministe et monotone."""
    pixels = largeur * hauteur
    video_bas = Fraction(pixels) * fps * duree_s * BPP_BAS / 8
    video_haut = Fraction(pixels) * fps * duree_s * BPP_HAUT / 8
    bas = video_bas + Fraction(AUDIO_BPS_BAS) * duree_s / 8
    haut = (video_haut + Fraction(AUDIO_BPS_HAUT) * duree_s / 8) \
        * (1 + SURCOUT_CONTENEUR)
    return math.floor(bas), math.ceil(haut)


class RegistreProxy:
    """État simulé : originaux courants + proxies liés par empreinte."""

    def __init__(self):
        self._originaux = {}
        self._proxies = {}   # proxy_id -> Proxy

    def __len__(self):
        return len(self._proxies)

    # -- côté hôte (fixtures) -------------------------------------------
    def deposer_original(self, asset: AssetOriginal) -> None:
        """Dépose/remplace l'original. Un remplacement (nouvelle version
        ou nouvelle empreinte) rend les anciens proxies périmés : ils
        restent connus mais toute résolution proxy est refusée."""
        if not isinstance(asset, AssetOriginal):
            raise ValueError("asset invalide")
        actuel = self._originaux.get(asset.asset_id)
        if actuel is not None and asset.version < actuel.version:
            raise ValueError("version en recul interdite")
        self._originaux[asset.asset_id] = asset

    def deposer_proxy_fixture(self, proxy: Proxy) -> None:
        """Injection hôte pour tester hash divergent / périmé. Un Proxy
        ne porte aucun champ chemin : rien à confiner ici."""
        if not isinstance(proxy, Proxy):
            raise ValueError("proxy invalide")
        self._proxies[proxy.proxy_id] = proxy

    # -- validation commune ---------------------------------------------
    def _valider_demande(self, demande):
        """-> (asset, None) ou (None, Resultat refus). Jamais d'exception."""
        if not isinstance(demande, dict):
            return None, _refus("demande_invalide")
        cles = set()
        for k in demande:
            if not isinstance(k, str):
                return None, _refus("demande_invalide")
            cles.add(k)
        if cles & _CLES_CHEMIN:
            return None, _refus("chemin_libre_interdit")
        if cles not in (_CLES_PRESET, _CLES_CUSTOM):
            return None, _refus("cle_inconnue_ou_manquante")
        asset_id, sha = demande["asset_id"], demande["asset_sha256"]
        if not isinstance(asset_id, str) or not _ASSET_ID_RE.match(asset_id):
            return None, _refus("asset_id_invalide")
        if not isinstance(sha, str) or not _HASH_RE.match(sha):
            return None, _refus("hash_invalide")
        asset = self._originaux.get(asset_id)
        if asset is None:
            return None, _refus("asset_inconnu")
        if sha != asset.sha256:
            return None, _refus("hash_divergent")
        if asset.type_media != "video":
            return None, _refus("type_media_sans_proxy")
        return asset, None

    def _valider_geometrie(self, asset, largeur, hauteur, fps):
        """-> code de refus ou None. Bornes mobile + ratio + fps entier."""
        if not _est_int(largeur) or not _est_int(hauteur):
            return "resolution_invalide"
        if largeur % 2 or hauteur % 2:
            return "resolution_impaire"
        if min(largeur, hauteur) < PROXY_MIN_DIMENSION \
                or max(largeur, hauteur) > PROXY_MAX_LONG_EDGE \
                or min(largeur, hauteur) > PROXY_MAX_SHORT_EDGE \
                or largeur * hauteur > PROXY_MAX_PIXELS:
            return "resolution_hors_bornes"
        if largeur > asset.largeur or hauteur > asset.hauteur:
            return "upscale_interdit"
        # Ratio préservé à l'arrondi pair près : écart relatif <= 1 %.
        if abs(Fraction(largeur, hauteur)
               - Fraction(asset.largeur, asset.hauteur)) \
                > Fraction(asset.largeur, asset.hauteur) / 100:
            return "ratio_non_preserve"
        if not isinstance(fps, Fraction) or fps <= 0:
            return "fps_invalide"
        if fps > PROXY_MAX_FPS or fps > asset.fps:
            return "fps_hors_bornes"
        if fps < min(PROXY_MIN_FPS, asset.fps):
            return "fps_hors_bornes"
        ratio = asset.fps / fps
        if ratio.denominator != 1 or not (1 <= ratio <= FPS_RATIO_MAX):
            return "fps_ratio_non_entier"
        return None

    # -- côté IA ---------------------------------------------------------
    def estimer(self, demande) -> Resultat:
        """Estimation avant création, mêmes refus que creer_proxy."""
        cible = self._cible(demande)
        if isinstance(cible, Resultat):
            return cible
        asset, largeur, hauteur, fps = cible
        return Resultat("ok", "estimation",
                        estimation=estimer_taille(
                            largeur, hauteur, fps, asset.duree_s))

    def _cible(self, demande):
        asset, refus = self._valider_demande(demande)
        if refus is not None:
            return refus
        if "preset" in demande:
            preset = demande["preset"]
            if not isinstance(preset, str) or preset not in PRESETS:
                return _refus("preset_inconnu")
            largeur, hauteur = dimensions_preset(asset, preset)
            fps = fps_preset(asset)
        else:
            largeur, hauteur = demande["largeur"], demande["hauteur"]
            num, den = demande["fps_num"], demande["fps_den"]
            if not _est_int(num) or not _est_int(den) \
                    or not (1 <= num <= 240_000) or not (1 <= den <= 1001):
                return _refus("fps_invalide")
            fps = Fraction(num, den)
        code = self._valider_geometrie(asset, largeur, hauteur, fps)
        if code is not None:
            return _refus(code)
        return asset, largeur, hauteur, fps

    def creer_proxy(self, demande) -> Resultat:
        """Crée (idempotent) le proxy lié à l'empreinte courante."""
        cible = self._cible(demande)
        if isinstance(cible, Resultat):
            return cible
        asset, largeur, hauteur, fps = cible
        proxy = Proxy(
            proxy_id=_proxy_id(asset, largeur, hauteur, fps),
            asset_id=asset.asset_id, asset_sha256=asset.sha256,
            asset_version=asset.version, largeur=largeur, hauteur=hauteur,
            fps=fps, duree_images_original=asset.duree_images)
        self._proxies[proxy.proxy_id] = proxy  # même demande -> même id
        return Resultat("ok", "proxy_cree", proxy=proxy,
                        estimation=estimer_taille(
                            largeur, hauteur, fps, asset.duree_s))

    def _proxy_courant(self, asset_id, proxy_id=None):
        """Proxy utilisable pour l'asset, ou refus typé.

        Périmé = lié à une version antérieure de l'original remplacé.
        Hash divergent = même version, empreinte différente (altération).
        Plusieurs proxies courants sans ``proxy_id`` explicite = ambigu,
        jamais un choix silencieux du premier créé.
        """
        asset = self._originaux.get(asset_id) \
            if isinstance(asset_id, str) else None
        if asset is None:
            return None, _refus("asset_inconnu")
        candidats = [p for p in self._proxies.values()
                     if p.asset_id == asset_id]
        if proxy_id is not None:
            candidats = [p for p in candidats if p.proxy_id == proxy_id]
            if not candidats:
                return None, _refus("proxy_inconnu")
        if not candidats:
            return None, _refus("proxy_absent")
        courants = [p for p in candidats
                    if p.asset_version == asset.version
                    and p.asset_sha256 == asset.sha256]
        if courants:
            if len(courants) > 1:
                return None, _refus("proxy_ambigu")
            p = courants[0]
            if p.duree_images_original != asset.duree_images \
                    or self._valider_geometrie(asset, p.largeur, p.hauteur,
                                               p.fps) is not None:
                return None, _refus("proxy_incoherent")
            return p, None
        if any(p.asset_version < asset.version for p in candidats):
            return None, _refus("proxy_perime")
        return None, _refus("hash_divergent")

    def resoudre_clip(self, clip, source, proxy_id=None) -> Resultat:
        """Bascule proxy/original : identité timeline inchangée.

        ``source`` fermée {"proxy", "original"} ; un chemin ou tout
        autre libellé est refusé. En mode original, un proxy périmé ne
        bloque rien ; en mode proxy, périmé/divergent = refus.
        """
        if not isinstance(clip, Clip) \
                or not isinstance(clip.clip_id, str) \
                or not re.match(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z",
                                clip.clip_id):
            return _refus("clip_invalide")
        if proxy_id is not None and (
                not isinstance(proxy_id, str)
                or not re.match(r"proxy_[a-z0-9][a-z0-9_-]{0,62}\Z",
                                proxy_id)):
            if isinstance(proxy_id, str) and ("/" in proxy_id
                                              or "\\" in proxy_id):
                return _refus("chemin_libre_interdit")
            return _refus("proxy_inconnu")
        if source not in ("proxy", "original"):
            if isinstance(source, str) and ("/" in source or "\\" in source
                                            or ":" in source):
                return _refus("chemin_libre_interdit")
            return _refus("source_inconnue")
        asset = self._originaux.get(clip.asset_id) \
            if isinstance(clip.asset_id, str) else None
        if asset is None:
            return _refus("asset_inconnu")
        if not all(_est_int(v) for v in (clip.entree_image,
                                          clip.sortie_image,
                                          clip.debut_timeline_image)) \
                or not (0 <= clip.entree_image < clip.sortie_image
                        <= asset.duree_images) \
                or not (0 <= clip.debut_timeline_image
                        <= DURATION_MAX_FRAMES):
            return _refus("clip_hors_limites")
        if source == "original":
            resolu = ClipResolu(clip.clip_id, clip.asset_id,
                                clip.entree_image, clip.sortie_image,
                                clip.debut_timeline_image, "original",
                                None, asset.largeur, asset.hauteur,
                                asset.fps)
            return Resultat("ok", "resolu_original", clip=resolu)
        proxy, refus = self._proxy_courant(clip.asset_id, proxy_id)
        if refus is not None:
            return refus
        resolu = ClipResolu(clip.clip_id, clip.asset_id,
                            clip.entree_image, clip.sortie_image,
                            clip.debut_timeline_image, "proxy",
                            proxy.proxy_id, proxy.largeur, proxy.hauteur,
                            proxy.fps)
        return Resultat("ok", "resolu_proxy", clip=resolu)


def fixtures() -> tuple:
    """Fixtures déterministes : mêmes entrées -> mêmes empreintes/ids."""
    def asset(nom, largeur, hauteur, fps, images, version=1):
        return AssetOriginal(
            asset_id=nom,
            sha256=hashlib.sha256(f"fixture:{nom}:v{version}".encode())
            .hexdigest(),
            largeur=largeur, hauteur=hauteur, fps=fps,
            duree_images=images, version=version)
    return (
        asset("asset_uhd_60", 3840, 2160, Fraction(60), 3600),      # 60 s
        asset("asset_vertical_30", 1080, 1920, Fraction(30), 900),  # 30 s
        asset("asset_ntsc_5994", 1920, 1080, Fraction(60000, 1001), 3596),
        asset("asset_petit_24", 640, 360, Fraction(24), 240),       # 10 s
    )

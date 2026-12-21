"""Prototype pur « contrat import asset confiné » (YourCut AI by Quantum).

Simulation mémoire seulement, sans aucun branchement produit : l'IA ne
fournit jamais de chemin, seulement un ``asset_id`` stable, l'empreinte
SHA-256 attendue et la licence source déclarée. L'hôte (côté produit,
simulé ici par des fixtures mémoire) dépose au préalable le média dans
une zone confinée ; le contrat vérifie confinement, taille, empreinte,
format détecté par magic-bytes et probe bornée avant tout import.

Contexte catalogue : id 73 rétrogradé ``codee_non_prouvee`` car
``yourcut.asset_import`` est non branché (``_NOT_WIRED``) et
``asset_probe`` relit le stocké — voir
``docs/catalogue/plan-correction-statuts.md`` (lecture seule). Ce
prototype ne re-promouvoit rien : il simule le contrat à brancher.

Limites assumées : la probe est une fixture fournie par l'hôte, pas un
vrai probeur média ; le stockage produit réel n'est pas simulé.
Contrat documenté dans ``docs/catalogue/asset-import-sim.md``.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping, Optional

# --- Bornes par défaut (le produit pourra les resserrer, pas les élargir
# --- sans revue : ce sont des plafonds de contrat, pas des mesures).
MAX_BYTES_DEFAUT = 512 * 1024 * 1024
MAX_DUREE_S_DEFAUT = 4 * 3600.0
MAX_DIMENSION_DEFAUT = 16384
MAX_FREQUENCE_HZ_DEFAUT = 192000
ATTRIBUTION_MAX = 200
NOM_INTERNE_MAX = 255

LICENCES = frozenset({
    "utilisateur_propre",
    "domaine_public",
    "cc0",
    "cc_by",
    "cc_by_sa",
    "licence_commerciale",
})
LICENCES_ATTRIBUTION_REQUISE = frozenset({"cc_by", "cc_by_sa"})
# La licence est déclarée par le demandeur : jamais présentée comme vérifiée.
PROVENANCE_LICENCE = "declaree_par_demandeur_non_verifiee"

# format -> (type, codecs admis). Liste fermée : tout le reste est refusé.
FORMATS: Mapping[str, tuple] = MappingProxyType({
    "mp4": ("video", frozenset({"h264", "hevc", "av1", "mpeg4", "aac"})),
    "mov": ("video", frozenset({"h264", "hevc", "prores", "aac"})),
    "webm": ("video", frozenset({"vp8", "vp9", "av1", "opus", "vorbis"})),
    "wav": ("audio", frozenset({"pcm_s16le", "pcm_s24le", "pcm_f32le"})),
    "mp3": ("audio", frozenset({"mp3"})),
    "png": ("image", frozenset({"png"})),
    "jpeg": ("image", frozenset({"mjpeg"})),
})

# Marques ftyp reconnues -> format. Toute autre marque : format inconnu.
_MARQUES_FTYP = {
    b"isom": "mp4", b"iso2": "mp4", b"iso5": "mp4", b"avc1": "mp4",
    b"mp41": "mp4", b"mp42": "mp4", b"M4V ": "mp4", b"dash": "mp4",
    b"qt  ": "mov",
}
# Extension du nom interne -> format attendu (simple avertissement si
# elle contredit les magic-bytes, qui font foi : id 73).
_EXTENSIONS = {
    "mp4": "mp4", "m4v": "mp4", "mov": "mov", "webm": "webm",
    "wav": "wav", "mp3": "mp3", "png": "png", "jpg": "jpeg",
    "jpeg": "jpeg",
}

_ASSET_ID_RE = re.compile(r"asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_HASH_RE = re.compile(r"[0-9a-f]{64}")
_LECTEUR_RE = re.compile(r"^[A-Za-z]:")
_CHAMPS_DEMANDE = frozenset({"asset_id", "sha256", "licence", "attribution"})
_CHAMPS_CHEMIN = frozenset({
    "path", "filepath", "file_path", "chemin", "source", "source_path",
    "url", "uri", "filename", "file_name", "nom_fichier", "dossier",
    "repertoire", "directory", "folder", "location", "emplacement",
})
# Noms réservés Windows : refusés comme nom interne (confinement).
_NOMS_RESERVES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)})
_CHAMPS_PROBE = frozenset({
    "format", "codec", "duration_s", "width", "height", "sample_rate_hz",
})


@dataclass(frozen=True)
class BornesImport:
    """Plafonds du contrat. Erreur de programmation si invalides."""

    max_bytes: int = MAX_BYTES_DEFAUT
    max_duree_s: float = MAX_DUREE_S_DEFAUT
    max_dimension: int = MAX_DIMENSION_DEFAUT
    max_frequence_hz: int = MAX_FREQUENCE_HZ_DEFAUT

    def __post_init__(self) -> None:
        for nom in ("max_bytes", "max_dimension", "max_frequence_hz"):
            valeur = getattr(self, nom)
            if isinstance(valeur, bool) or not isinstance(valeur, int) \
                    or valeur <= 0:
                raise ValueError(f"borne invalide: {nom}")
        if isinstance(self.max_duree_s, bool) \
                or not isinstance(self.max_duree_s, (int, float)) \
                or not math.isfinite(self.max_duree_s) \
                or self.max_duree_s <= 0:
            raise ValueError("borne invalide: max_duree_s")


@dataclass(frozen=True)
class AssetEnAttente:
    """Média déposé par l'hôte dans la zone confinée (fixture mémoire).

    ``nom_interne`` et les drapeaux de confinement décrivent ce que
    l'hôte a résolu de son côté ; ils ne sont jamais exposés à l'IA ni
    repris dans les rapports.
    """

    asset_id: str
    contenu: bytes
    probe: Mapping
    nom_interne: str
    licence_enregistree: Optional[str] = None
    est_lien_symbolique: bool = False
    resolu_dans_racine: bool = True
    taille_declaree: Optional[int] = None


@dataclass(frozen=True)
class AssetImporte:
    """Enregistrement maître (format JSON stable, sans aucun chemin)."""

    asset_id: str
    sha256: str
    format: str
    codec: str
    type_media: str
    taille_bytes: int
    licence: str
    attribution: Optional[str]
    duree_s: Optional[float] = None
    largeur: Optional[int] = None
    hauteur: Optional[int] = None
    frequence_hz: Optional[int] = None
    avertissements: tuple = ()
    licence_provenance: str = PROVENANCE_LICENCE

    def to_dict(self) -> dict:
        return {
            "asset_id": self.asset_id,
            "sha256": self.sha256,
            "format": self.format,
            "codec": self.codec,
            "type_media": self.type_media,
            "taille_bytes": self.taille_bytes,
            "duree_s": self.duree_s,
            "largeur": self.largeur,
            "hauteur": self.hauteur,
            "frequence_hz": self.frequence_hz,
            "licence": self.licence,
            "attribution": self.attribution,
            "licence_provenance": self.licence_provenance,
            "avertissements": list(self.avertissements),
        }


@dataclass(frozen=True)
class ResultatImport:
    """Issue honnête d'une demande : jamais un succès fabriqué.

    ``statut`` ∈ {importe, deduplique, media_manquant, refuse} ;
    ``code`` est stable et testable ; aucun chemin n'y figure.
    """

    statut: str
    code: str
    message: str
    asset: Optional[AssetImporte] = None
    asset_id_demande: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "statut": self.statut,
            "code": self.code,
            "message": self.message,
            "asset_id_demande": self.asset_id_demande,
            "asset": self.asset.to_dict() if self.asset else None,
        }


def _refus(code: str, message: str,
           asset_id: Optional[str] = None) -> ResultatImport:
    return ResultatImport("refuse", code, message, None, asset_id)


def detecter_format(contenu) -> Optional[str]:
    """Sniff magic-bytes borné à l'en-tête. ``None`` = inconnu/refusé.

    L'extension ne joue aucun rôle. Limite connue : l'en-tête EBML est
    commun à WebM et Matroska ; ici il vaut ``webm`` et la probe
    simulée doit confirmer — un vrai probeur tranchera au branchement.
    """
    if not isinstance(contenu, bytes) or len(contenu) < 4:
        return None
    if len(contenu) >= 12 and contenu[4:8] == b"ftyp":
        return _MARQUES_FTYP.get(contenu[8:12])
    if contenu[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if len(contenu) >= 12 and contenu[:4] == b"RIFF" \
            and contenu[8:12] == b"WAVE":
        return "wav"
    if contenu[:3] == b"ID3" or contenu[:2] in (b"\xff\xfb", b"\xff\xf3",
                                                b"\xff\xf2"):
        return "mp3"
    if contenu[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if contenu[:3] == b"\xff\xd8\xff":
        return "jpeg"
    return None


def _ressemble_a_un_chemin(valeur: str) -> bool:
    return ("/" in valeur or "\\" in valeur or ".." in valeur
            or valeur.startswith("~") or bool(_LECTEUR_RE.match(valeur))
            or "\x00" in valeur)


def _valider_demande(brut):
    """Retourne (demande_normalisee, None) ou (None, ResultatImport)."""
    if not isinstance(brut, dict):
        return None, _refus("demande_invalide", "demande non-objet")
    for cle in brut:
        if not isinstance(cle, str):
            return None, _refus("demande_invalide", "clé non textuelle")
        if cle in _CHAMPS_CHEMIN:
            return None, _refus(
                "chemin_libre_interdit",
                "aucun chemin libre pour l'IA : asset_id + hash seulement")
        if cle not in _CHAMPS_DEMANDE:
            return None, _refus("champ_inconnu", f"champ non admis: {cle}")
    for requis in ("asset_id", "sha256", "licence"):
        if requis not in brut:
            return None, _refus("champ_manquant", f"champ requis: {requis}")

    asset_id = brut["asset_id"]
    if not isinstance(asset_id, str):
        return None, _refus("asset_id_invalide", "asset_id non textuel")
    if _ressemble_a_un_chemin(asset_id):
        return None, _refus("chemin_libre_interdit",
                            "asset_id ne doit pas être un chemin")
    if not _ASSET_ID_RE.fullmatch(asset_id):
        return None, _refus("asset_id_invalide",
                            "asset_id hors format stable asset_…")

    empreinte = brut["sha256"]
    if not isinstance(empreinte, str) or not _HASH_RE.fullmatch(empreinte):
        return None, _refus(
            "hash_invalide",
            "sha256 canonique requis : 64 hex minuscules", asset_id)

    licence = brut["licence"]
    if not isinstance(licence, str) or licence not in LICENCES:
        return None, _refus(
            "licence_invalide",
            "licence source déclarée requise, liste fermée "
            "(inconnue/autre refusées)", asset_id)

    attribution = brut.get("attribution")
    if attribution is not None:
        if not isinstance(attribution, str):
            return None, _refus("attribution_invalide",
                                "attribution non textuelle", asset_id)
        attribution = attribution.strip()
        if not attribution or len(attribution) > ATTRIBUTION_MAX or any(
                ord(c) < 32 or ord(c) == 127 for c in attribution):
            return None, _refus(
                "attribution_invalide",
                "attribution vide, trop longue ou caractères de contrôle",
                asset_id)
    if licence in LICENCES_ATTRIBUTION_REQUISE and attribution is None:
        return None, _refus("attribution_manquante",
                            f"attribution requise pour {licence}", asset_id)

    return {
        "asset_id": asset_id, "sha256": empreinte, "licence": licence,
        "attribution": attribution,
    }, None


@dataclass
class RegistreImportConfine:
    """Zone confinée simulée + registre maître, mémoire seulement."""

    bornes: BornesImport = field(default_factory=BornesImport)
    _en_attente: dict = field(default_factory=dict)
    _par_id: dict = field(default_factory=dict)
    _par_hash: dict = field(default_factory=dict)

    # -- côté hôte (jamais exposé à l'IA) -------------------------------
    def deposer(self, asset: AssetEnAttente) -> None:
        """Dépose une fixture hôte. Erreur hôte si id invalide/doublon."""
        if not isinstance(asset, AssetEnAttente) \
                or not isinstance(asset.asset_id, str) \
                or not _ASSET_ID_RE.fullmatch(asset.asset_id):
            raise ValueError("dépôt hôte invalide: asset_id")
        if asset.asset_id in self._en_attente:
            raise ValueError("dépôt hôte en doublon: asset_id déjà en attente")
        self._en_attente[asset.asset_id] = asset

    # -- lecture honnête -------------------------------------------------
    def __len__(self) -> int:
        return len(self._par_id)

    def obtenir(self, asset_id: str) -> Optional[AssetImporte]:
        return self._par_id.get(asset_id)

    def etat(self, asset_id) -> dict:
        """État sans fabrication : manquant/en attente/importé, sans probe."""
        if not isinstance(asset_id, str) or not _ASSET_ID_RE.fullmatch(asset_id):
            return {"asset_id": None, "statut": "asset_id_invalide"}
        if asset_id in self._par_id:
            return {"asset_id": asset_id, "statut": "importe",
                    "asset": self._par_id[asset_id].to_dict()}
        if asset_id in self._en_attente:
            return {"asset_id": asset_id, "statut": "en_attente_non_importe"}
        return {"asset_id": asset_id, "statut": "media_manquant"}

    # -- contrat IA ------------------------------------------------------
    def importer(self, brut) -> ResultatImport:
        demande, refus = _valider_demande(brut)
        if refus is not None:
            return refus
        asset_id = demande["asset_id"]
        en_attente = self._en_attente.get(asset_id)
        if en_attente is None:
            # Idempotence/déduplication sans média, sinon rapport honnête.
            issue = self._verifier_registre(demande)
            if issue is not None:
                return issue
            return ResultatImport(
                "media_manquant", "media_manquant",
                "aucun média déposé pour cet asset_id : rien importé, "
                "aucune probe fabriquée", None, asset_id)

        refus = self._valider_confinement(en_attente, asset_id)
        if refus is not None:
            return refus
        contenu = en_attente.contenu
        if len(contenu) == 0:
            return _refus("media_vide", "média de taille zéro", asset_id)
        if len(contenu) > self.bornes.max_bytes:
            return _refus("taille_excessive",
                          f"taille > plafond {self.bornes.max_bytes} octets",
                          asset_id)
        if en_attente.taille_declaree is not None:
            declaree = en_attente.taille_declaree
            if isinstance(declaree, bool) or not isinstance(declaree, int):
                return _refus("entree_invalide",
                              "taille déclarée non entière", asset_id)
            if declaree != len(contenu):
                return _refus("taille_incoherente",
                              "taille déclarée ≠ taille réelle", asset_id)
        if hashlib.sha256(contenu).hexdigest() != demande["sha256"]:
            return _refus("hash_incoherent",
                          "empreinte réelle ≠ empreinte demandée", asset_id)

        format_detecte = detecter_format(contenu)
        if format_detecte is None:
            return _refus("format_inconnu",
                          "magic-bytes non reconnus (extension ignorée)",
                          asset_id)
        avertissements = []
        extension = en_attente.nom_interne.rsplit(".", 1)[-1].lower() \
            if "." in en_attente.nom_interne else ""
        if extension and _EXTENSIONS.get(extension) != format_detecte:
            avertissements.append(
                "extension_trompeuse" if extension in _EXTENSIONS
                else "extension_non_reconnue")

        probe, refus = self._valider_probe(
            en_attente.probe, format_detecte, asset_id)
        if refus is not None:
            return refus

        if en_attente.licence_enregistree is not None:
            if en_attente.licence_enregistree not in LICENCES:
                return _refus("entree_invalide",
                              "licence enregistrée hors liste fermée",
                              asset_id)
            if en_attente.licence_enregistree != demande["licence"]:
                return _refus("licence_incoherente",
                              "licence déclarée ≠ licence enregistrée",
                              asset_id)

        issue = self._verifier_registre(demande)
        if issue is not None:
            return issue

        type_media = FORMATS[format_detecte][0]
        asset = AssetImporte(
            asset_id=asset_id, sha256=demande["sha256"],
            format=format_detecte, codec=probe["codec"],
            type_media=type_media, taille_bytes=len(contenu),
            licence=demande["licence"], attribution=demande["attribution"],
            duree_s=probe.get("duration_s"), largeur=probe.get("width"),
            hauteur=probe.get("height"),
            frequence_hz=probe.get("sample_rate_hz"),
            avertissements=tuple(avertissements))
        self._par_id[asset_id] = asset
        self._par_hash[asset.sha256] = asset
        del self._en_attente[asset_id]
        return ResultatImport("importe", "importe",
                              "import confiné accepté", asset, asset_id)

    # -- internes ---------------------------------------------------------
    def _verifier_registre(self, demande) -> Optional[ResultatImport]:
        asset_id = demande["asset_id"]
        meme_id = self._par_id.get(asset_id)
        if meme_id is not None:
            if meme_id.sha256 != demande["sha256"]:
                return _refus("conflit_asset_id",
                              "asset_id stable déjà lié à une autre "
                              "empreinte : réassignation refusée", asset_id)
            if (meme_id.licence, meme_id.attribution) != \
                    (demande["licence"], demande["attribution"]):
                return _refus("conflit_licence",
                              "déclaration de licence différente pour un "
                              "asset déjà importé", asset_id)
            return ResultatImport("deduplique", "deja_present",
                                  "déjà importé : aucun doublon créé",
                                  meme_id, asset_id)
        meme_hash = self._par_hash.get(demande["sha256"])
        if meme_hash is not None:
            if (meme_hash.licence, meme_hash.attribution) != \
                    (demande["licence"], demande["attribution"]):
                return _refus("conflit_licence",
                              "même empreinte déjà importée sous une autre "
                              "déclaration de licence", asset_id)
            return ResultatImport(
                "deduplique", "doublon_hash",
                f"empreinte déjà importée sous {meme_hash.asset_id} : "
                "réutiliser cet asset_id canonique", meme_hash, asset_id)
        return None

    def _valider_confinement(self, en_attente, asset_id):
        if not isinstance(en_attente.est_lien_symbolique, bool) \
                or not isinstance(en_attente.resolu_dans_racine, bool):
            return _refus("entree_invalide",
                          "drapeaux de confinement non booléens", asset_id)
        if en_attente.est_lien_symbolique:
            return _refus("lien_symbolique_interdit",
                          "lien symbolique refusé dans la zone confinée",
                          asset_id)
        if not en_attente.resolu_dans_racine:
            return _refus("hors_racine_confinee",
                          "résolution hors de la racine confinée", asset_id)
        nom = en_attente.nom_interne
        if not isinstance(nom, str) or not nom \
                or len(nom) > NOM_INTERNE_MAX or nom in (".", "..") \
                or "/" in nom or "\\" in nom or "\x00" in nom \
                or _LECTEUR_RE.match(nom) \
                or nom.rsplit(".", 1)[0].lower() in _NOMS_RESERVES \
                or nom != nom.strip() or nom.endswith(".") \
                or any(ord(c) < 32 or ord(c) == 127 for c in nom):
            return _refus("traversee_chemin",
                          "nom interne non confiné (traversée/absolu)",
                          asset_id)
        if not isinstance(en_attente.contenu, bytes):
            return _refus("entree_invalide",
                          "contenu mémoire non-octets", asset_id)
        return None

    def _valider_probe(self, probe, format_detecte, asset_id):
        if not isinstance(probe, Mapping):
            return None, _refus("probe_invalide", "probe absente/non-objet",
                                asset_id)
        for cle in probe:
            if cle not in _CHAMPS_PROBE:
                return None, _refus("probe_invalide",
                                    f"champ probe non admis: {cle}", asset_id)
        if probe.get("format") != format_detecte:
            return None, _refus(
                "probe_incoherente",
                "format probe ≠ format détecté par magic-bytes", asset_id)
        type_media, codecs = FORMATS[format_detecte]
        codec = probe.get("codec")
        if not isinstance(codec, str) or codec not in codecs:
            return None, _refus("codec_non_supporte",
                                "codec absent ou hors liste fermée du format",
                                asset_id)

        duree = probe.get("duration_s")
        largeur, hauteur = probe.get("width"), probe.get("height")
        frequence = probe.get("sample_rate_hz")
        if type_media == "image":
            if duree is not None or frequence is not None:
                return None, _refus("probe_incoherente",
                                    "image sans durée ni fréquence",
                                    asset_id)
        else:
            if isinstance(duree, bool) \
                    or not isinstance(duree, (int, float)) \
                    or not math.isfinite(duree) or duree <= 0 \
                    or duree > self.bornes.max_duree_s:
                return None, _refus(
                    "duree_invalide",
                    f"durée requise, finie, 0 < durée ≤ "
                    f"{self.bornes.max_duree_s} s", asset_id)
        if type_media == "audio":
            if largeur is not None or hauteur is not None:
                return None, _refus("probe_incoherente",
                                    "audio sans dimensions", asset_id)
            if isinstance(frequence, bool) \
                    or not isinstance(frequence, int) \
                    or not 8000 <= frequence <= self.bornes.max_frequence_hz:
                return None, _refus("frequence_invalide",
                                    "fréquence audio bornée requise",
                                    asset_id)
        else:
            for dimension in (largeur, hauteur):
                if isinstance(dimension, bool) \
                        or not isinstance(dimension, int) \
                        or not 1 <= dimension <= self.bornes.max_dimension:
                    return None, _refus(
                        "dimensions_invalides",
                        f"dimensions entières 1..{self.bornes.max_dimension}",
                        asset_id)
            if frequence is not None and (
                    isinstance(frequence, bool)
                    or not isinstance(frequence, int)
                    or not 8000 <= frequence <= self.bornes.max_frequence_hz):
                return None, _refus("frequence_invalide",
                                    "fréquence bornée si présente", asset_id)
        normalisee = {"codec": codec}
        if duree is not None:
            normalisee["duration_s"] = float(duree)
        for cle, valeur in (("width", largeur), ("height", hauteur),
                            ("sample_rate_hz", frequence)):
            if valeur is not None:
                normalisee[cle] = valeur
        return normalisee, None


def _fixture_mp4(octets_supplementaires: int = 64) -> bytes:
    return b"\x00\x00\x00\x18ftypisom" + b"\x00" * octets_supplementaires


def main() -> int:
    """Preuve rejouable mémoire : import, dédup, refus, manquant."""
    registre = RegistreImportConfine(BornesImport(max_bytes=4096))
    contenu = _fixture_mp4()
    empreinte = hashlib.sha256(contenu).hexdigest()
    probe = {"format": "mp4", "codec": "h264", "duration_s": 12.5,
             "width": 1920, "height": 1080, "sample_rate_hz": 48000}
    registre.deposer(AssetEnAttente(
        "asset_clip_demo", contenu, probe, "clip.png",
        licence_enregistree="cc_by"))
    demande = {"asset_id": "asset_clip_demo", "sha256": empreinte,
               "licence": "cc_by", "attribution": "Exemple"}
    ok = registre.importer(demande)
    doublon = registre.importer(demande)
    chemin = registre.importer({**demande, "path": "/tmp/clip.mp4"})
    manquant = registre.importer({
        "asset_id": "asset_absent_demo", "sha256": "0" * 64,
        "licence": "cc0"})
    registre.deposer(AssetEnAttente(
        "asset_lien_demo", contenu, probe, "lien.mp4",
        est_lien_symbolique=True))
    lien = registre.importer({
        "asset_id": "asset_lien_demo", "sha256": empreinte,
        "licence": "cc_by", "attribution": "Exemple"})
    print(f"import: {ok.statut}/{ok.code} format={ok.asset.format} "
          f"codec={ok.asset.codec} duree={ok.asset.duree_s} "
          f"avertissements={list(ok.asset.avertissements)}")
    print(f"dedup: {doublon.statut}/{doublon.code} "
          f"registre={len(registre)}")
    print(f"chemin libre: {chemin.statut}/{chemin.code}")
    print(f"media manquant: {manquant.statut}/{manquant.code} "
          f"asset={manquant.asset}")
    print(f"symlink: {lien.statut}/{lien.code}")
    print("aucun fichier lu/ecrit, aucun chemin expose, "
          "probe simulee (pas de vrai probeur)")
    attendu = (ok.statut, doublon.code, chemin.code, manquant.statut,
               lien.code, len(registre)) == (
                   "importe", "deja_present", "chemin_libre_interdit",
                   "media_manquant", "lien_symbolique_interdit", 1)
    return 0 if attendu else 1


if __name__ == "__main__":
    raise SystemExit(main())

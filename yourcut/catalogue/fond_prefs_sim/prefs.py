"""Contrat simulé « préférences fond modifiable » — logique pure, fail-closed.

Prototype catalogue (voir ``docs/catalogue/fond-prefs-sim.md``) : le fond de
l'interface YourCut au style Quantum bleu royal translucide peut être une
couleur, une photo (référencée par hash seul), une vidéo muette en boucle
bornée ou un motif « trend » tactile procédural. Un voile de lisibilité
d'alpha >= 0,45 est toujours imposé par-dessus, le contraste WCAG du texte
est calculé sur la couleur moyenne déclarée, et toute préférence invalide,
tout asset sans licence / trop grand / avec audio retombe sur le repli bleu
royal — jamais d'exception propagée à l'interface, jamais de fond illisible
silencieux.

Limites assumées du prototype : le contraste est calculé sur la couleur
*moyenne déclarée* de l'asset, pas pixel par pixel ; une zone locale claire
d'une photo sombre peut donc rester sous AA. Aucun décodage d'image/vidéo,
aucun rendu GUI, aucun tactile réel ici.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

SCHEMA = 1
VOILE_MIN = 0.45          # borne du contrat, imposée (jamais négociable)
VOILE_MAX = 0.95
SEUIL_AA = 4.5            # WCAG AA, texte normal
JSON_MAX_OCTETS = 1024    # persistance du choix seul, bornée

# Style Quantum bleu royal translucide (skill quantum-royal-glass-style).
ROYAL_CLAIR = "#1D4ED8"
ROYAL_SOMBRE = "#3B82F6"
TEXTE = {"clair": "#0F172A", "sombre": "#F8FAFC"}
VOILE_COULEUR = {"clair": "#FFFFFF", "sombre": "#060A14"}
REPLI_COULEUR = {"clair": ROYAL_CLAIR, "sombre": ROYAL_SOMBRE}

KINDS = ("couleur", "photo", "video", "trend")
THEMES = ("clair", "sombre")
MOTIFS_TREND = ("orbes", "ruban", "particules")
# Licence explicite obligatoire pour tout asset ; "inconnue"/absente = refus.
LICENCES_OK = frozenset({"personnelle", "cc0", "cc-by", "cc-by-sa", "libre"})

# Bornes asset (dimensions excessives = refus, pas de redimensionnement muet).
PHOTO_DIM_MAX, PHOTO_PIXELS_MAX, PHOTO_OCTETS_MAX = 8192, 33_177_600, 25 * 1024**2
VIDEO_LARG_MAX, VIDEO_HAUT_MAX = 3840, 2160
VIDEO_PIXELS_MAX, VIDEO_OCTETS_MAX = 8_294_400, 100 * 1024**2
VIDEO_DUREE_MAX_S, VIDEO_FPS_MAX = 60.0, 60.0

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")  # sha256 hex minuscule, rien d'autre


class ErreurFond(ValueError):
    """Refus typé du contrat ; ``codes`` liste les motifs stables."""

    def __init__(self, codes):
        self.codes = tuple(codes)
        super().__init__(", ".join(self.codes))


@dataclass(frozen=True)
class AssetRef:
    """Référence d'asset par hash seul : ni chemin, ni URL, ni octets."""

    hash: str
    largeur: int
    hauteur: int
    octets: int
    licence: str | None
    couleur_moyenne: str
    duree_s: float | None = None   # vidéo uniquement
    fps: float | None = None       # vidéo uniquement
    audio: bool | None = None      # vidéo : doit valoir False exactement
    boucle: bool | None = None     # vidéo : doit valoir True exactement


@dataclass(frozen=True)
class BackgroundPrefs:
    kind: str
    theme: str = "clair"
    couleur: str | None = None        # kind couleur / trend
    asset: AssetRef | None = None     # kind photo / video
    voile_demande: float = VOILE_MIN
    motif: str | None = None          # kind trend
    tactile: bool = False             # kind trend : réagit au pointeur
    intensite: float = 0.5            # kind trend, bornée 0..1


@dataclass(frozen=True)
class Verdict:
    ok: bool
    codes: tuple = ()


@dataclass(frozen=True)
class Resolution:
    """Ce que l'interface doit réellement afficher (après garde)."""

    kind_effectif: str
    couleur_fond: str          # couleur de base avant voile
    voile_alpha: float         # >= VOILE_MIN, relevé si le contraste l'exige
    couleur_composite: str     # fond + voile, ce que le texte voit
    texte: str
    contraste: float           # ratio WCAG texte / composite
    animation: bool            # False si reduced-motion ou fond statique
    pointer_events: str = "none"   # invariant : le fond ne capte jamais
    repli: bool = False
    raisons: tuple = field(default_factory=tuple)


# --- Couleur / contraste WCAG ----------------------------------------------

def _rgb(hex_couleur: str) -> tuple:
    return tuple(int(hex_couleur[i:i + 2], 16) for i in (1, 3, 5))


def _luminance(hex_couleur: str) -> float:
    def canal(v: int) -> float:
        c = v / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(v) for v in _rgb(hex_couleur))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste_hex(a: str, b: str) -> float:
    """Ratio de contraste WCAG 2.x entre deux couleurs #RRGGBB."""
    if not (isinstance(a, str) and isinstance(b, str)
            and _HEX.match(a) and _HEX.match(b)):
        raise ErreurFond(("couleur_invalide",))
    la, lb = _luminance(a), _luminance(b)
    haut, bas = max(la, lb), min(la, lb)
    return (haut + 0.05) / (bas + 0.05)


def melanger(base: str, dessus: str, alpha: float) -> str:
    """Composite alpha de ``dessus`` sur ``base`` (arrondi au plus proche)."""
    out = [round(b + (d - b) * alpha) for b, d in zip(_rgb(base), _rgb(dessus))]
    return "#%02X%02X%02X" % tuple(out)


# --- Validation -------------------------------------------------------------

def _nombre(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(v)


def _entier(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _codes_asset(kind: str, a: AssetRef) -> list:
    codes = []
    if not isinstance(a.hash, str) or not _HASH.match(a.hash):
        codes.append("hash_invalide")
    if a.licence not in LICENCES_OK:
        codes.append("licence_absente_ou_inconnue")
    if not isinstance(a.couleur_moyenne, str) or not _HEX.match(a.couleur_moyenne):
        codes.append("couleur_moyenne_invalide")
    if not (_entier(a.largeur) and _entier(a.hauteur)
            and a.largeur >= 1 and a.hauteur >= 1):
        codes.append("dimensions_invalides")
        return codes  # les bornes suivantes supposent des entiers positifs
    if not _entier(a.octets) or a.octets < 1:
        codes.append("octets_invalides")
    if kind == "photo":
        if max(a.largeur, a.hauteur) > PHOTO_DIM_MAX \
                or a.largeur * a.hauteur > PHOTO_PIXELS_MAX:
            codes.append("dimensions_excessives")
        if _entier(a.octets) and a.octets > PHOTO_OCTETS_MAX:
            codes.append("fichier_trop_lourd")
        if a.duree_s is not None or a.fps is not None \
                or a.audio is not None or a.boucle is not None:
            codes.append("champs_video_sur_photo")
    if kind == "video":
        if a.largeur > VIDEO_LARG_MAX or a.hauteur > VIDEO_HAUT_MAX \
                or a.largeur * a.hauteur > VIDEO_PIXELS_MAX:
            codes.append("dimensions_excessives")
        if _entier(a.octets) and a.octets > VIDEO_OCTETS_MAX:
            codes.append("fichier_trop_lourd")
        if not _nombre(a.duree_s) or not (0 < a.duree_s <= VIDEO_DUREE_MAX_S):
            codes.append("duree_hors_bornes")
        if not _nombre(a.fps) or not (0 < a.fps <= VIDEO_FPS_MAX):
            codes.append("fps_hors_bornes")
        if a.audio is not False:      # True ou inconnu (None) : refus
            codes.append("video_avec_audio_ou_inconnu")
        if a.boucle is not True:
            codes.append("video_sans_boucle")
    return codes


def valider(prefs) -> Verdict:
    """Valide une préférence ; ne lève jamais, rend des codes stables."""
    if not isinstance(prefs, BackgroundPrefs):
        return Verdict(False, ("type_invalide",))
    codes = []
    if prefs.kind not in KINDS:
        codes.append("kind_inconnu")
    if prefs.theme not in THEMES:
        codes.append("theme_inconnu")
    if not _nombre(prefs.voile_demande) \
            or not (0.0 <= prefs.voile_demande <= VOILE_MAX):
        codes.append("voile_hors_bornes")
    if prefs.kind in ("couleur", "trend"):
        if not isinstance(prefs.couleur, str) or not _HEX.match(prefs.couleur):
            codes.append("couleur_invalide")
        if prefs.asset is not None:
            codes.append("asset_sur_fond_sans_asset")
    if prefs.kind in ("photo", "video"):
        if prefs.couleur is not None:
            codes.append("couleur_sur_fond_asset")
        if not isinstance(prefs.asset, AssetRef):
            codes.append("asset_absent")
        else:
            codes += _codes_asset(prefs.kind, prefs.asset)
    if prefs.kind == "trend":
        if prefs.motif not in MOTIFS_TREND:
            codes.append("motif_inconnu")
        if not isinstance(prefs.tactile, bool):
            codes.append("tactile_invalide")
        if not _nombre(prefs.intensite) or not (0.0 <= prefs.intensite <= 1.0):
            codes.append("intensite_hors_bornes")
    elif prefs.motif is not None or prefs.tactile:
        codes.append("champs_trend_sur_autre_fond")
    return Verdict(not codes, tuple(codes))


# --- Résolution (garde + repli bleu royal) ----------------------------------

def _resoudre_couleur(theme: str, base: str, voile_demande: float,
                      kind: str, animation: bool, repli: bool,
                      raisons: tuple) -> Resolution:
    """Impose le voile minimum, le relève par pas de 0,01 jusqu'à AA."""
    texte, voile_c = TEXTE[theme], VOILE_COULEUR[theme]
    alpha = max(VOILE_MIN, voile_demande)
    while True:
        composite = melanger(base, voile_c, alpha)
        ratio = contraste_hex(texte, composite)
        if ratio >= SEUIL_AA or alpha >= VOILE_MAX:
            break
        alpha = round(alpha + 0.01, 2)
    if ratio < SEUIL_AA:
        # Inatteignable avec les voiles par thème actuels ; garde de sécurité
        # si les tokens changent : repli royal plutôt que texte illisible.
        return _repli(theme, raisons + ("contraste_insuffisant",))
    return Resolution(kind, base.upper(), alpha, composite, texte, ratio,
                      animation, "none", repli, raisons)


def _repli(theme: str, raisons: tuple) -> Resolution:
    theme = theme if theme in THEMES else "clair"
    return _resoudre_couleur(theme, REPLI_COULEUR[theme], VOILE_MIN,
                             "couleur", False, True, raisons)


def resoudre(prefs, hashes_disponibles=None, licences_revoquees=frozenset(),
             reduced_motion: bool = False) -> Resolution:
    """Résout la préférence en fond affichable ; fail-closed vers le royal.

    ``hashes_disponibles`` : ensemble des hash présents localement (None =
    pas de contrôle de présence). Un asset absent ou dont la licence a été
    révoquée depuis le choix déclenche le repli, pas une erreur.
    """
    verdict = valider(prefs)
    theme = prefs.theme if isinstance(prefs, BackgroundPrefs) else "clair"
    if not verdict.ok:
        return _repli(theme, verdict.codes)
    if prefs.kind in ("photo", "video"):
        if hashes_disponibles is not None \
                and prefs.asset.hash not in hashes_disponibles:
            return _repli(theme, ("asset_absent_localement",))
        if prefs.asset.licence in licences_revoquees:
            return _repli(theme, ("licence_revoquee",))
        base = prefs.asset.couleur_moyenne
        animation = prefs.kind == "video" and not reduced_motion
        raisons = ("reduced_motion_fige",) if prefs.kind == "video" \
            and reduced_motion else ()
        return _resoudre_couleur(theme, base, prefs.voile_demande,
                                 prefs.kind, animation, False, raisons)
    animation = prefs.kind == "trend" and not reduced_motion
    raisons = ("reduced_motion_fige",) if prefs.kind == "trend" \
        and reduced_motion else ()
    return _resoudre_couleur(theme, prefs.couleur, prefs.voile_demande,
                             prefs.kind, animation, False, raisons)


# --- Persistance : le choix seul --------------------------------------------
# Seul le choix est persisté (kind, thème, couleur ou référence d'asset par
# hash + métadonnées de garde). Aucun chemin, URL, nom de fichier ni octet
# d'asset : toute clé inconnue est refusée, la taille JSON est bornée.

_CLES_PREFS = {"schema", "kind", "theme", "couleur", "asset", "voile",
               "motif", "tactile", "intensite"}
_CLES_ASSET = {"hash", "largeur", "hauteur", "octets", "licence",
               "couleur_moyenne", "duree_s", "fps", "audio", "boucle"}


def vers_dict(prefs: BackgroundPrefs) -> dict:
    verdict = valider(prefs)
    if not verdict.ok:
        raise ErreurFond(verdict.codes)
    d = {"schema": SCHEMA, "kind": prefs.kind, "theme": prefs.theme,
         "voile": prefs.voile_demande}
    if prefs.couleur is not None:
        d["couleur"] = prefs.couleur.upper()
    if prefs.asset is not None:
        a = prefs.asset
        d["asset"] = {"hash": a.hash, "largeur": a.largeur,
                      "hauteur": a.hauteur, "octets": a.octets,
                      "licence": a.licence,
                      "couleur_moyenne": a.couleur_moyenne.upper()}
        if prefs.kind == "video":
            d["asset"].update(duree_s=a.duree_s, fps=a.fps,
                              audio=a.audio, boucle=a.boucle)
    if prefs.kind == "trend":
        d.update(motif=prefs.motif, tactile=prefs.tactile,
                 intensite=prefs.intensite)
    return d


def depuis_dict(d) -> BackgroundPrefs:
    """Relit un choix persisté ; strict : clé inconnue ou schéma autre = refus."""
    if not isinstance(d, dict):
        raise ErreurFond(("type_invalide",))
    if set(d) - _CLES_PREFS:
        raise ErreurFond(("cles_inconnues",))
    if d.get("schema") != SCHEMA or isinstance(d.get("schema"), bool):
        raise ErreurFond(("schema_inconnu",))
    asset = None
    if "asset" in d:
        brut = d["asset"]
        if not isinstance(brut, dict) or set(brut) - _CLES_ASSET:
            raise ErreurFond(("cles_asset_inconnues",))
        asset = AssetRef(
            hash=brut.get("hash"), largeur=brut.get("largeur"),
            hauteur=brut.get("hauteur"), octets=brut.get("octets"),
            licence=brut.get("licence"),
            couleur_moyenne=brut.get("couleur_moyenne"),
            duree_s=brut.get("duree_s"), fps=brut.get("fps"),
            audio=brut.get("audio"), boucle=brut.get("boucle"))
    prefs = BackgroundPrefs(
        kind=d.get("kind"), theme=d.get("theme", "clair"),
        couleur=d.get("couleur"), asset=asset,
        voile_demande=d.get("voile", VOILE_MIN), motif=d.get("motif"),
        tactile=d.get("tactile", False), intensite=d.get("intensite", 0.5))
    verdict = valider(prefs)
    if not verdict.ok:
        raise ErreurFond(verdict.codes)
    return prefs


def serialiser(prefs: BackgroundPrefs) -> str:
    """JSON compact du choix seul, borné à JSON_MAX_OCTETS."""
    texte = json.dumps(vers_dict(prefs), ensure_ascii=True,
                       separators=(",", ":"), sort_keys=True)
    if len(texte.encode("utf-8")) > JSON_MAX_OCTETS:
        raise ErreurFond(("choix_trop_gros",))
    return texte


def deserialiser(texte) -> BackgroundPrefs:
    if not isinstance(texte, str) \
            or len(texte.encode("utf-8")) > JSON_MAX_OCTETS:
        raise ErreurFond(("choix_trop_gros",))
    try:
        d = json.loads(texte)
    except (ValueError, TypeError):
        raise ErreurFond(("json_invalide",)) from None
    return depuis_dict(d)

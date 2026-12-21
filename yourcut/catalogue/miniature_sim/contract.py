"""Prototype — contrat miniature / thumbnail IA SIMULÉ (logique pure, non câblé).

Valide une proposition de miniature *déclarative* avant tout rendu réel :

1. Texte borné : nombre de blocs, caractères, mots et lignes plafonnés ;
   taille de police minimale relative au canevas ; estimation grossière
   d'encombrement (ce n'est PAS une mesure de rendu).
2. Contraste mesuré : le ratio WCAG est *recalculé* ici à partir de la
   couleur du texte et de la couleur de fond échantillonnée déclarée
   (avec nombre d'échantillons) ; un ratio simplement déclaré n'est
   jamais cru — s'il contredit le recalcul, la proposition est refusée.
   Seuil strict 4,5:1 pour tout texte de miniature (lisibilité en petit).
3. Zone sûre : chaque bloc de texte doit tenir entièrement dans la zone
   sûre (marge de 5 % sur chaque bord) et hors des zones réservées
   déclarées (ex. badge de durée), sans chevaucher un autre bloc.
4. ``asset_id`` seulement : l'image de fond (et l'aperçu) ne sont
   référencés que par un identifiant opaque. Aucun chemin, aucune URL,
   aucun octet d'image n'entre dans ce contrat — donc rien à charger,
   rien à fuiter, rien à publier depuis ici.
5. Refus explicites : texte trompeur déclaré, contraste insuffisant ou
   non mesuré, licence d'image inconnue / sans preuve, origine IA non
   divulguée, caractères de contrôle ou bidirectionnels trompeurs.
6. Aperçu obligatoire : une proposition valide n'aboutit qu'à
   ``PREVIEW_REQUIRED``. Seule une confirmation humaine d'aperçu, liée
   par empreinte au contenu exact prévisualisé, mène à
   ``APPROVED_FOR_MANUAL_USE``. Il n'existe aucune fonction de
   publication et ``auto_publish`` vaut toujours ``False`` : demander
   une publication automatique est un refus, pas une option.

Frontière erreurs / violations : modèle structurellement invalide
(types, booléen passé comme nombre, NaN/infini, couleur illisible ou
avec alpha, ``asset_id`` ressemblant à un chemin/URL, identifiants en
double, dimensions hors bornes) → ``ValueError``/``TypeError``.
Modèle valide mais non conforme → ``MiniatureReport(passed=False, …)``
avec violations triées de façon déterministe.

Aucun câblage produit : pas de génération d'image, pas de rendu, pas
d'accès fichier/réseau, pas de plateforme. Le MCP reste la dernière
étape ; rien ici ne le touche.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

# --- Bornes du contrat (déclarées, pas des mesures de plateforme) ---
MAX_TEXT_BLOCKS = 3
MAX_CHARS_PER_BLOCK = 40
MAX_CHARS_TOTAL = 60
MAX_WORDS_TOTAL = 8
MAX_LINES_PER_BLOCK = 3
SAFE_ZONE_MARGIN_RATIO = 0.05
MIN_CONTRAST_RATIO = 4.5
CONTRAST_DECLARED_TOLERANCE = 0.05
MIN_BG_SAMPLES = 100
MIN_FONT_HEIGHT_RATIO = 0.08   # police >= 8 % de la hauteur du canevas
MAX_FONT_HEIGHT_RATIO = 0.45
MIN_CANVAS_W, MAX_CANVAS_W = 320, 3840
MIN_CANVAS_H, MAX_CANVAS_H = 180, 3840
# Estimation d'encombrement seulement (rendu réel non prouvé) :
_EST_CHAR_WIDTH_RATIO = 0.62   # largeur moyenne d'un glyphe / corps
_EST_LINE_HEIGHT_RATIO = 1.2

ALLOWED_LICENSES = frozenset({
    "own_work", "cc0", "cc_by", "cc_by_sa", "licensed_stock",
    "ai_generated_terms_accepted",
})
_ATTRIBUTION_LICENSES = frozenset({"cc_by", "cc_by_sa"})
KNOWN_ORIGINS = frozenset({"photo", "illustration", "ai_generated"})

_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
# asset_id opaque : ni chemin, ni URL, ni extension de fichier.
_ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
# Contrôles bidi / invisibles pouvant tromper sur le texte affiché.
_DECEPTIVE_CHARS = frozenset(
    chr(c) for c in (
        list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A))
        + [0x200B, 0x200C, 0x200D, 0xFEFF, 0x00AD]
    )
)


def _check_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} doit être un nombre, pas {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} doit être fini (ni NaN ni infini)")
    return number


def _check_bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} doit être un booléen")
    return value


def _check_asset_id(value: object, name: str) -> str:
    if not isinstance(value, str) or not _ASSET_ID_RE.match(value):
        raise ValueError(
            f"{name} doit être un asset_id opaque "
            "([A-Za-z0-9_-], 128 max) — ni chemin, ni URL, ni fichier"
        )
    return value


def _parse_color(value: object, name: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not _COLOR_RE.match(value):
        raise ValueError(f"{name} doit être #RGB ou #RRGGBB (alpha refusée)")
    hexpart = value[1:]
    if len(hexpart) == 3:
        hexpart = "".join(ch * 2 for ch in hexpart)
    return (int(hexpart[0:2], 16), int(hexpart[2:4], 16), int(hexpart[4:6], 16))


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(foreground: str, background: str) -> float:
    """Ratio de contraste WCAG recalculé (jamais un ratio déclaré)."""
    lum_fg = _relative_luminance(_parse_color(foreground, "foreground"))
    lum_bg = _relative_luminance(_parse_color(background, "background"))
    lighter, darker = max(lum_fg, lum_bg), min(lum_fg, lum_bg)
    return (lighter + 0.05) / (darker + 0.05)


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        for field in ("x", "y", "width", "height"):
            _check_number(getattr(self, field), f"Rect.{field}")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Rect.width/height doivent être > 0")

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    def intersects(self, other: "Rect") -> bool:
        return (self.x < other.right and other.x < self.right
                and self.y < other.bottom and other.y < self.bottom)


@dataclass(frozen=True)
class TextBlock:
    """Bloc de texte déclaratif. ``bg_sample_color`` est la couleur de
    fond *échantillonnée* derrière le texte (mesure déclarée par
    l'appelant, avec son nombre d'échantillons) ; le ratio est
    recalculé ici. ``declared_contrast_ratio`` est optionnel et, s'il
    est fourni, doit concorder avec le recalcul."""

    block_id: str
    text: str
    bbox: Rect
    font_px: float
    foreground: str
    bg_sample_color: Optional[str] = None
    bg_sample_count: int = 0
    declared_contrast_ratio: Optional[float] = None

    def __post_init__(self) -> None:
        if not isinstance(self.block_id, str) or not _ID_RE.match(self.block_id):
            raise ValueError("TextBlock.block_id invalide")
        if not isinstance(self.text, str):
            raise TypeError("TextBlock.text doit être une chaîne")
        if not isinstance(self.bbox, Rect):
            raise TypeError("TextBlock.bbox doit être un Rect")
        if _check_number(self.font_px, "TextBlock.font_px") <= 0:
            raise ValueError("TextBlock.font_px doit être > 0")
        _parse_color(self.foreground, "TextBlock.foreground")
        if self.bg_sample_color is not None:
            _parse_color(self.bg_sample_color, "TextBlock.bg_sample_color")
        if isinstance(self.bg_sample_count, bool) or not isinstance(
                self.bg_sample_count, int):
            raise TypeError("TextBlock.bg_sample_count doit être un entier")
        if self.bg_sample_count < 0:
            raise ValueError("TextBlock.bg_sample_count ne peut pas être négatif")
        if self.declared_contrast_ratio is not None:
            if _check_number(self.declared_contrast_ratio,
                             "TextBlock.declared_contrast_ratio") < 1.0:
                raise ValueError("declared_contrast_ratio doit être >= 1")


@dataclass(frozen=True)
class MiniatureProposal:
    """Proposition de miniature. L'image n'existe ici que comme
    ``image_asset_id`` ; licence et origine sont des déclarations
    contrôlées, pas des vérités vérifiées sur la plateforme."""

    proposal_id: str
    image_asset_id: str
    canvas_width: int
    canvas_height: int
    text_blocks: tuple[TextBlock, ...]
    image_license: Optional[str] = None        # None/inconnu = refus
    license_evidence_id: Optional[str] = None  # asset_id de la preuve
    attribution_text: Optional[str] = None     # requis si CC-BY(-SA)
    image_origin: str = "unknown"              # photo/illustration/ai_generated
    ai_disclosure_declared: bool = False
    misleading_declared: bool = False          # texte trompeur déclaré
    reserved_zones: tuple[Rect, ...] = ()
    request_auto_publish: bool = False         # True = refus, toujours

    def __post_init__(self) -> None:
        if not isinstance(self.proposal_id, str) or not _ID_RE.match(
                self.proposal_id):
            raise ValueError("MiniatureProposal.proposal_id invalide")
        _check_asset_id(self.image_asset_id, "image_asset_id")
        for name, lo, hi in (("canvas_width", MIN_CANVAS_W, MAX_CANVAS_W),
                             ("canvas_height", MIN_CANVAS_H, MAX_CANVAS_H)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} doit être un entier")
            if not lo <= value <= hi:
                raise ValueError(f"{name} hors bornes [{lo}, {hi}]")
        if not isinstance(self.text_blocks, tuple) or not all(
                isinstance(b, TextBlock) for b in self.text_blocks):
            raise TypeError("text_blocks doit être un tuple de TextBlock")
        ids = [b.block_id for b in self.text_blocks]
        if len(set(ids)) != len(ids):
            raise ValueError("block_id en double dans text_blocks")
        if self.image_license is not None and not isinstance(
                self.image_license, str):
            raise TypeError("image_license doit être une chaîne ou None")
        if self.license_evidence_id is not None:
            _check_asset_id(self.license_evidence_id, "license_evidence_id")
        if self.attribution_text is not None and not isinstance(
                self.attribution_text, str):
            raise TypeError("attribution_text doit être une chaîne ou None")
        if not isinstance(self.image_origin, str):
            raise TypeError("image_origin doit être une chaîne")
        _check_bool(self.ai_disclosure_declared, "ai_disclosure_declared")
        _check_bool(self.misleading_declared, "misleading_declared")
        _check_bool(self.request_auto_publish, "request_auto_publish")
        if not isinstance(self.reserved_zones, tuple) or not all(
                isinstance(z, Rect) for z in self.reserved_zones):
            raise TypeError("reserved_zones doit être un tuple de Rect")

    def fingerprint(self) -> str:
        """Empreinte du contenu exact : tout changement après l'aperçu
        invalide la confirmation d'aperçu."""
        payload = {
            "proposal_id": self.proposal_id,
            "image_asset_id": self.image_asset_id,
            "canvas": [self.canvas_width, self.canvas_height],
            "blocks": [{
                "id": b.block_id, "text": b.text,
                "bbox": [b.bbox.x, b.bbox.y, b.bbox.width, b.bbox.height],
                "font_px": b.font_px, "fg": b.foreground.upper(),
                "bg": (b.bg_sample_color or "").upper(),
                "samples": b.bg_sample_count,
                "declared_ratio": b.declared_contrast_ratio,
            } for b in self.text_blocks],
            "license": self.image_license,
            "evidence": self.license_evidence_id,
            "attribution": self.attribution_text,
            "origin": self.image_origin,
            "ai_disclosure": self.ai_disclosure_declared,
            "misleading": self.misleading_declared,
            "auto_publish_requested": self.request_auto_publish,
            "reserved": [[z.x, z.y, z.width, z.height]
                         for z in self.reserved_zones],
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Finding:
    code: str
    subject: str
    detail: str


@dataclass(frozen=True)
class MiniatureReport:
    passed: bool
    status: str  # "BLOCKED" | "PREVIEW_REQUIRED" (jamais publié)
    violations: tuple[Finding, ...]
    warnings: tuple[Finding, ...]
    fingerprint: str
    min_contrast_ratio: Optional[float]
    auto_publish: bool = False  # invariant : jamais True


@dataclass(frozen=True)
class PreviewApproval:
    """Confirmation humaine d'aperçu. N'autorise qu'un usage manuel ;
    ce n'est ni une publication, ni un envoi vers une plateforme."""

    proposal_id: str
    preview_asset_id: str
    fingerprint: str
    status: str = "APPROVED_FOR_MANUAL_USE"
    auto_publish: bool = False  # invariant : jamais True


def evaluate(proposal: MiniatureProposal) -> MiniatureReport:
    if not isinstance(proposal, MiniatureProposal):
        raise TypeError("evaluate attend une MiniatureProposal")
    violations: list[Finding] = []
    warnings: list[Finding] = []
    w, h = proposal.canvas_width, proposal.canvas_height
    margin_x, margin_y = SAFE_ZONE_MARGIN_RATIO * w, SAFE_ZONE_MARGIN_RATIO * h

    # --- Refus de principe ---
    if proposal.request_auto_publish:
        violations.append(Finding(
            "AUTO_PUBLISH_FORBIDDEN", proposal.proposal_id,
            "publication automatique demandée : refusée, aperçu humain "
            "et usage manuel uniquement"))
    if proposal.misleading_declared:
        violations.append(Finding(
            "MISLEADING_TEXT_DECLARED", proposal.proposal_id,
            "texte trompeur déclaré par le proposant : refus"))
    if proposal.image_license not in ALLOWED_LICENSES:
        violations.append(Finding(
            "IMAGE_LICENSE_UNKNOWN", proposal.proposal_id,
            f"licence d'image inconnue ou non reconnue : "
            f"{proposal.image_license!r}"))
    else:
        if proposal.license_evidence_id is None:
            violations.append(Finding(
                "LICENSE_EVIDENCE_MISSING", proposal.proposal_id,
                "licence déclarée sans asset_id de preuve"))
        if proposal.image_license in _ATTRIBUTION_LICENSES and not (
                proposal.attribution_text
                and proposal.attribution_text.strip()):
            violations.append(Finding(
                "LICENSE_ATTRIBUTION_MISSING", proposal.proposal_id,
                f"licence {proposal.image_license} sans texte d'attribution"))
    if proposal.image_origin not in KNOWN_ORIGINS:
        violations.append(Finding(
            "IMAGE_ORIGIN_UNKNOWN", proposal.proposal_id,
            f"origine d'image inconnue : {proposal.image_origin!r}"))
    elif proposal.image_origin == "ai_generated" and not (
            proposal.ai_disclosure_declared):
        violations.append(Finding(
            "AI_DISCLOSURE_MISSING", proposal.proposal_id,
            "image générée par IA sans divulgation déclarée"))

    # --- Texte borné ---
    blocks = proposal.text_blocks
    if not blocks:
        violations.append(Finding(
            "NO_TEXT_BLOCK", proposal.proposal_id,
            "aucun bloc de texte : ce contrat couvre les miniatures "
            "avec texte borné"))
    if len(blocks) > MAX_TEXT_BLOCKS:
        violations.append(Finding(
            "TOO_MANY_TEXT_BLOCKS", proposal.proposal_id,
            f"{len(blocks)} blocs > {MAX_TEXT_BLOCKS}"))
    total_chars = sum(len(b.text.strip()) for b in blocks)
    total_words = sum(len(b.text.split()) for b in blocks)
    if total_chars > MAX_CHARS_TOTAL:
        violations.append(Finding(
            "TEXT_TOO_LONG_TOTAL", proposal.proposal_id,
            f"{total_chars} caractères > {MAX_CHARS_TOTAL}"))
    if total_words > MAX_WORDS_TOTAL:
        violations.append(Finding(
            "TOO_MANY_WORDS", proposal.proposal_id,
            f"{total_words} mots > {MAX_WORDS_TOTAL}"))

    ratios: list[float] = []
    for block in blocks:
        subject = block.block_id
        text = block.text
        stripped = text.strip()
        if not stripped:
            violations.append(Finding("EMPTY_TEXT", subject,
                                      "texte vide ou blancs seulement"))
        if len(stripped) > MAX_CHARS_PER_BLOCK:
            violations.append(Finding(
                "TEXT_TOO_LONG_BLOCK", subject,
                f"{len(stripped)} caractères > {MAX_CHARS_PER_BLOCK}"))
        lines = text.split("\n")
        if len(lines) > MAX_LINES_PER_BLOCK:
            violations.append(Finding(
                "TOO_MANY_LINES", subject,
                f"{len(lines)} lignes > {MAX_LINES_PER_BLOCK}"))
        bad = [ch for ch in text
               if ch in _DECEPTIVE_CHARS
               or (unicodedata.category(ch) == "Cc" and ch != "\n")]
        if bad:
            violations.append(Finding(
                "DECEPTIVE_CHARACTERS", subject,
                "caractères de contrôle/bidi/invisibles dans le texte"))
        letters = [ch for ch in stripped if ch.isalpha()]
        if len(letters) >= 8 and all(ch.isupper() for ch in letters):
            warnings.append(Finding(
                "ALL_CAPS_TEXT", subject,
                "texte entièrement en capitales (lisibilité)"))

        # Police bornée relativement au canevas.
        if block.font_px < MIN_FONT_HEIGHT_RATIO * h:
            violations.append(Finding(
                "FONT_TOO_SMALL", subject,
                f"police {block.font_px:g}px < "
                f"{MIN_FONT_HEIGHT_RATIO:.0%} de la hauteur ({h}px)"))
        if block.font_px > MAX_FONT_HEIGHT_RATIO * h:
            violations.append(Finding(
                "FONT_TOO_LARGE", subject,
                f"police {block.font_px:g}px > "
                f"{MAX_FONT_HEIGHT_RATIO:.0%} de la hauteur ({h}px)"))

        # Zone sûre + zones réservées + estimation d'encombrement.
        bbox = block.bbox
        if (bbox.x < margin_x or bbox.y < margin_y
                or bbox.right > w - margin_x or bbox.bottom > h - margin_y):
            violations.append(Finding(
                "TEXT_OUTSIDE_SAFE_ZONE", subject,
                f"bbox ({bbox.x:g},{bbox.y:g})-({bbox.right:g},"
                f"{bbox.bottom:g}) hors zone sûre "
                f"[{margin_x:g},{margin_y:g}]-"
                f"[{w - margin_x:g},{h - margin_y:g}]"))
        for zone in proposal.reserved_zones:
            if bbox.intersects(zone):
                violations.append(Finding(
                    "TEXT_IN_RESERVED_ZONE", subject,
                    "le texte chevauche une zone réservée déclarée"))
                break
        longest = max((len(line.strip()) for line in lines), default=0)
        est_width = longest * _EST_CHAR_WIDTH_RATIO * block.font_px
        est_height = len(lines) * _EST_LINE_HEIGHT_RATIO * block.font_px
        if est_width > bbox.width or est_height > bbox.height:
            violations.append(Finding(
                "TEXT_OVERFLOWS_BBOX_ESTIMATE", subject,
                f"encombrement estimé {est_width:.0f}x{est_height:.0f}px "
                f"> bbox {bbox.width:g}x{bbox.height:g}px "
                "(estimation, pas un rendu)"))

        # Contraste mesuré : recalcul, jamais le ratio déclaré seul.
        if block.bg_sample_color is None or (
                block.bg_sample_count < MIN_BG_SAMPLES):
            violations.append(Finding(
                "CONTRAST_UNMEASURED", subject,
                f"fond non échantillonné ou échantillons "
                f"{block.bg_sample_count} < {MIN_BG_SAMPLES}"))
        else:
            ratio = contrast_ratio(block.foreground, block.bg_sample_color)
            ratios.append(ratio)
            if ratio < MIN_CONTRAST_RATIO:
                violations.append(Finding(
                    "CONTRAST_INSUFFICIENT", subject,
                    f"contraste mesuré {ratio:.2f}:1 < "
                    f"{MIN_CONTRAST_RATIO}:1 "
                    f"({block.foreground} sur {block.bg_sample_color})"))
            if block.declared_contrast_ratio is not None and abs(
                    block.declared_contrast_ratio - ratio) > (
                    CONTRAST_DECLARED_TOLERANCE):
                violations.append(Finding(
                    "CONTRAST_DECLARED_MISMATCH", subject,
                    f"ratio déclaré {block.declared_contrast_ratio:.2f}:1 "
                    f"≠ ratio recalculé {ratio:.2f}:1"))

    # Chevauchements entre blocs.
    for i, first in enumerate(blocks):
        for second in blocks[i + 1:]:
            if first.bbox.intersects(second.bbox):
                violations.append(Finding(
                    "TEXT_BLOCKS_OVERLAP", f"{first.block_id}+{second.block_id}",
                    "deux blocs de texte se chevauchent"))

    key = lambda f: (f.code, f.subject, f.detail)  # noqa: E731
    violations_t = tuple(sorted(violations, key=key))
    passed = not violations_t
    return MiniatureReport(
        passed=passed,
        status="PREVIEW_REQUIRED" if passed else "BLOCKED",
        violations=violations_t,
        warnings=tuple(sorted(warnings, key=key)),
        fingerprint=proposal.fingerprint(),
        min_contrast_ratio=min(ratios) if ratios else None,
        auto_publish=False,
    )


def confirm_preview(proposal: MiniatureProposal, report: MiniatureReport,
                    *, preview_asset_id: str, preview_fingerprint: str,
                    human_confirmed: bool) -> PreviewApproval:
    """Confirme l'aperçu obligatoire. Refuse (``ValueError``) si le
    rapport est bloqué, si l'humain n'a pas confirmé, ou si le contenu
    a changé depuis l'aperçu (empreinte différente). Le résultat
    n'autorise qu'un usage manuel — jamais une publication."""
    if not isinstance(proposal, MiniatureProposal):
        raise TypeError("confirm_preview attend une MiniatureProposal")
    if not isinstance(report, MiniatureReport):
        raise TypeError("confirm_preview attend un MiniatureReport")
    _check_asset_id(preview_asset_id, "preview_asset_id")
    _check_bool(human_confirmed, "human_confirmed")
    # Ré-évaluation systématique : un rapport forgé ou périmé ne suffit
    # jamais, même avec la bonne empreinte.
    fresh = evaluate(proposal)
    if not fresh.passed:
        raise ValueError("aperçu impossible : proposition bloquée "
                         f"({', '.join(v.code for v in fresh.violations)})")
    if not report.passed or report.status != "PREVIEW_REQUIRED":
        raise ValueError("aperçu impossible : proposition bloquée")
    if report.fingerprint != proposal.fingerprint():
        raise ValueError("rapport périmé : la proposition a changé")
    if not human_confirmed:
        raise ValueError("aperçu non confirmé par un humain")
    if preview_fingerprint != proposal.fingerprint():
        raise ValueError(
            "l'aperçu ne correspond pas au contenu actuel (empreinte "
            "différente) : nouvel aperçu obligatoire")
    return PreviewApproval(
        proposal_id=proposal.proposal_id,
        preview_asset_id=preview_asset_id,
        fingerprint=proposal.fingerprint(),
    )

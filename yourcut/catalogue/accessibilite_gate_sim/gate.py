"""Prototype — garde accessibilité interface SIMULÉE (logique pure, non câblée).

Valide un modèle UI *déclaratif* (aucune GUI, aucun DOM, aucun lecteur
d'écran réel) contre les règles d'accessibilité de l'interface Quantum
(mobile d'abord, bleu royal) :

1. Ordre de focus clavier : tabulation déterministe, aucun piège
   (graphe ``focus_next`` explicite ou modale sans sortie), aucun
   contrôle interactif injoignable au clavier (hors motif roving
   tabindex déclaré et valide), tabindex positif signalé.
2. Labels lecteur d'écran : nom accessible non vide pour tout contrôle
   interactif visible, unicité (normalisation casse/espaces) parmi les
   contrôles interactifs visibles, labels génériques signalés.
3. Aucun contrôle icône seule sans nom accessible (règle dédiée).
4. Cibles tactiles >= 44 x 44 px pour tout contrôle interactif visible
   (Apple HIG / WCAG 2.5.5 ; plus strict que le AA 2.5.8 à 24 px).
5. Contraste AA (WCAG 1.4.3) : >= 4,5:1 texte normal, >= 3:1 texte
   large (>= 18 pt, ou >= 14 pt gras) ; icônes seules >= 3:1
   (WCAG 1.4.11 non-texte). Luminance relative WCAG, couleurs
   ``#RGB`` / ``#RRGGBB`` uniquement : toute alpha est refusée
   (fail-closed, pas de composition devinée).
6. ``prefers-reduced-motion`` : toute animation non essentielle doit
   déclarer une variante réduite ; les animations infinies non
   essentielles sans variante sont refusées au même titre.

Frontière erreurs / violations : un modèle *structurellement* invalide
(types, NaN, tailles négatives, couleur illisible, borne dépassée) lève
``ValueError``/``TypeError`` à la construction ou à l'évaluation — la
garde ne devine jamais. Un modèle valide mais inaccessible retourne un
``GateReport`` avec ``passed=False`` et des violations triées de façon
déterministe (code, élément, détail). Aucun câblage produit : rien
n'importe ce package hors de sa zone ; le branchement sur la vraie GUI
et un vrai lecteur d'écran reste à faire et à prouver séparément.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

MIN_TOUCH_PX = 44.0
CONTRAST_AA_NORMAL = 4.5
CONTRAST_AA_LARGE = 3.0
CONTRAST_NON_TEXT = 3.0
LARGE_TEXT_PT = 18.0
LARGE_TEXT_BOLD_PT = 14.0
MAX_ELEMENTS = 5000

_INTERACTIVE_ROLES = frozenset({
    "button", "link", "checkbox", "radio", "switch", "slider",
    "textbox", "combobox", "tab", "menuitem", "spinbutton",
})
_KNOWN_ROLES = _INTERACTIVE_ROLES | frozenset({
    "text", "heading", "image", "list", "listitem", "dialog",
    "region", "separator", "progressbar", "none",
})
_GENERIC_LABELS = frozenset({
    "bouton", "button", "cliquez ici", "click here", "ici", "here",
    "lien", "link", "image", "icône", "icone", "icon", "ok",
})
_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


def _check_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} doit être un nombre, pas {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} doit être fini (ni NaN ni infini)")
    return number


@dataclass(frozen=True)
class Animation:
    """Animation déclarative d'un élément.

    ``iterations=None`` signifie infinie. ``essential=True`` (ex. spinner
    de chargement) exempte de la variante réduite mais reste signalée
    en avertissement si elle est infinie.
    """

    name: str
    duration_ms: float
    respects_reduced_motion: bool = False
    essential: bool = False
    iterations: Optional[int] = 1

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Animation.name doit être une chaîne non vide")
        duration = _check_number(self.duration_ms, "Animation.duration_ms")
        if duration < 0:
            raise ValueError("Animation.duration_ms ne peut pas être négative")
        for flag in ("respects_reduced_motion", "essential"):
            if not isinstance(getattr(self, flag), bool):
                raise TypeError(f"Animation.{flag} doit être un booléen")
        if self.iterations is not None:
            if isinstance(self.iterations, bool) or not isinstance(self.iterations, int):
                raise TypeError("Animation.iterations doit être un entier ou None")
            if self.iterations < 1:
                raise ValueError("Animation.iterations doit être >= 1 ou None (infini)")


@dataclass(frozen=True)
class UIElement:
    """Élément UI déclaratif. Les champs de rendu sont des déclarations
    à prouver sur la GUI réelle, pas des mesures."""

    element_id: str
    role: str
    label: Optional[str] = None          # nom accessible (lecteur d'écran)
    icon_only: bool = False              # contrôle rendu par icône seule
    focusable: bool = False
    tab_index: Optional[int] = None      # None = ordre déclaré
    focus_next: Optional[str] = None     # cible Tab explicite (graphe)
    roving_group: Optional[str] = None   # motif roving tabindex déclaré
    visible: bool = True
    disabled: bool = False
    width_px: Optional[float] = None
    height_px: Optional[float] = None
    foreground: Optional[str] = None     # #RGB / #RRGGBB
    background: Optional[str] = None
    font_size_pt: float = 12.0
    bold: bool = False
    traps_focus: bool = False            # modale qui retient le focus
    has_escape: bool = False             # sortie clavier (Échap/fermer)
    animations: tuple[Animation, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.element_id, str) or not _ID_RE.match(self.element_id):
            raise ValueError(f"element_id invalide: {self.element_id!r}")
        if self.role not in _KNOWN_ROLES:
            raise ValueError(f"role inconnu: {self.role!r} (fail-closed)")
        if self.label is not None and not isinstance(self.label, str):
            raise TypeError("label doit être une chaîne ou None")
        for flag in ("icon_only", "focusable", "visible", "disabled",
                     "bold", "traps_focus", "has_escape"):
            if not isinstance(getattr(self, flag), bool):
                raise TypeError(f"{flag} doit être un booléen")
        if self.tab_index is not None:
            if isinstance(self.tab_index, bool) or not isinstance(self.tab_index, int):
                raise TypeError("tab_index doit être un entier ou None")
            if self.tab_index < -1:
                raise ValueError("tab_index < -1 n'a pas de sens")
        for name in ("focus_next", "roving_group"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} doit être une chaîne non vide ou None")
        for name in ("width_px", "height_px"):
            value = getattr(self, name)
            if value is not None:
                number = _check_number(value, name)
                if number < 0:
                    raise ValueError(f"{name} ne peut pas être négatif")
        for name in ("foreground", "background"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str)
                                      or not _COLOR_RE.match(value)):
                raise ValueError(
                    f"{name} doit être #RGB ou #RRGGBB sans alpha: {value!r}")
        size = _check_number(self.font_size_pt, "font_size_pt")
        if size <= 0:
            raise ValueError("font_size_pt doit être > 0")
        if not isinstance(self.animations, tuple) or not all(
                isinstance(a, Animation) for a in self.animations):
            raise TypeError("animations doit être un tuple d'Animation")

    @property
    def interactive(self) -> bool:
        return self.role in _INTERACTIVE_ROLES

    @property
    def accessible_name(self) -> str:
        return " ".join((self.label or "").split())


@dataclass(frozen=True)
class Screen:
    name: str
    elements: tuple[UIElement, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Screen.name doit être une chaîne non vide")
        if not isinstance(self.elements, tuple) or not all(
                isinstance(e, UIElement) for e in self.elements):
            raise TypeError("Screen.elements doit être un tuple d'UIElement")
        if len(self.elements) > MAX_ELEMENTS:
            raise ValueError(f"écran trop grand: > {MAX_ELEMENTS} éléments")


@dataclass(frozen=True)
class Finding:
    code: str
    element_id: Optional[str]
    detail: str


@dataclass(frozen=True)
class GateReport:
    screen: str
    passed: bool
    violations: tuple[Finding, ...]
    warnings: tuple[Finding, ...]
    focus_order: tuple[str, ...]        # ordre Tab simulé (ids)
    min_contrast_ratio: Optional[float]  # sur les paires déclarées
    min_touch_px: Optional[float]        # plus petite dimension tactile

    def codes(self) -> tuple[str, ...]:
        return tuple(f.code for f in self.violations)


def _relative_luminance(color: str) -> float:
    digits = color[1:]
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    channels = [int(digits[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(foreground: str, background: str) -> float:
    """Ratio de contraste WCAG entre deux couleurs #RGB/#RRGGBB."""
    for color in (foreground, background):
        if not isinstance(color, str) or not _COLOR_RE.match(color):
            raise ValueError(f"couleur invalide (alpha refusée): {color!r}")
    lum_fg = _relative_luminance(foreground)
    lum_bg = _relative_luminance(background)
    lighter, darker = max(lum_fg, lum_bg), min(lum_fg, lum_bg)
    return (lighter + 0.05) / (darker + 0.05)


def _is_large_text(element: UIElement) -> bool:
    return (element.font_size_pt >= LARGE_TEXT_PT
            or (element.bold and element.font_size_pt >= LARGE_TEXT_BOLD_PT))


def evaluate(screen: Screen) -> GateReport:
    """Évalue l'écran déclaratif. Ne lève que sur modèle structurellement
    invalide déjà rejeté à la construction ; les défauts d'accessibilité
    sont rapportés, jamais levés."""
    if not isinstance(screen, Screen):
        raise TypeError("evaluate attend un Screen")
    violations: list[Finding] = []
    warnings: list[Finding] = []
    elements = screen.elements

    if not elements:
        violations.append(Finding("EMPTY_SCREEN", None, "aucun élément déclaré"))

    seen_ids: set[str] = set()
    for element in elements:
        if element.element_id in seen_ids:
            violations.append(Finding(
                "DUPLICATE_ID", element.element_id,
                "identifiant d'élément dupliqué"))
        seen_ids.add(element.element_id)
    by_id = {e.element_id: e for e in elements}

    interactive_visible = [e for e in elements if e.interactive and e.visible]
    if elements and not interactive_visible:
        warnings.append(Finding(
            "NO_INTERACTIVE", None,
            "aucun contrôle interactif visible (écran passif ?)"))

    # --- Labels lecteur d'écran + icônes sans nom ---------------------
    label_owners: dict[str, str] = {}
    for element in interactive_visible:
        name = element.accessible_name
        if element.icon_only and not name:
            violations.append(Finding(
                "ICON_WITHOUT_NAME", element.element_id,
                "contrôle icône seule sans nom accessible"))
        elif not name:
            violations.append(Finding(
                "MISSING_LABEL", element.element_id,
                "nom accessible vide pour un contrôle interactif"))
        else:
            key = name.casefold()
            if key in label_owners:
                violations.append(Finding(
                    "DUPLICATE_LABEL", element.element_id,
                    f"label {name!r} déjà porté par {label_owners[key]!r}"))
            else:
                label_owners[key] = element.element_id
            if key in _GENERIC_LABELS:
                warnings.append(Finding(
                    "GENERIC_LABEL", element.element_id,
                    f"label générique {name!r} peu descriptif"))

    # --- Cibles tactiles ----------------------------------------------
    touch_dims: list[float] = []
    for element in interactive_visible:
        if element.width_px is None or element.height_px is None:
            violations.append(Finding(
                "TOUCH_TARGET_UNDECLARED", element.element_id,
                "taille tactile non déclarée (fail-closed, pas devinée)"))
            continue
        touch_dims.append(min(float(element.width_px), float(element.height_px)))
        if element.width_px < MIN_TOUCH_PX or element.height_px < MIN_TOUCH_PX:
            violations.append(Finding(
                "TOUCH_TARGET_TOO_SMALL", element.element_id,
                f"cible {element.width_px:g}x{element.height_px:g}px "
                f"< {MIN_TOUCH_PX:g}px"))

    # --- Contraste AA ---------------------------------------------------
    ratios: list[float] = []
    for element in elements:
        # WCAG 1.4.3 exempte les composants inactifs (désactivés).
        if not element.visible or element.disabled:
            continue
        if element.foreground is None and element.background is None:
            if element.interactive or element.role in ("text", "heading"):
                violations.append(Finding(
                    "CONTRAST_UNDECLARED", element.element_id,
                    "couleurs non déclarées (fail-closed, pas devinées)"))
            continue
        if element.foreground is None or element.background is None:
            violations.append(Finding(
                "CONTRAST_UNDECLARED", element.element_id,
                "une seule couleur déclarée sur deux"))
            continue
        ratio = contrast_ratio(element.foreground, element.background)
        ratios.append(ratio)
        if element.icon_only:
            threshold, kind = CONTRAST_NON_TEXT, "non-texte"
        elif _is_large_text(element):
            threshold, kind = CONTRAST_AA_LARGE, "texte large"
        else:
            threshold, kind = CONTRAST_AA_NORMAL, "texte normal"
        if ratio < threshold:
            violations.append(Finding(
                "CONTRAST_AA_FAIL", element.element_id,
                f"contraste {ratio:.2f}:1 < {threshold:g}:1 ({kind}) "
                f"{element.foreground} sur {element.background}"))

    # --- Reduced motion -------------------------------------------------
    for element in elements:
        if not element.visible:
            continue
        for animation in element.animations:
            if animation.duration_ms == 0:
                continue
            if not animation.essential and not animation.respects_reduced_motion:
                violations.append(Finding(
                    "REDUCED_MOTION_IGNORED", element.element_id,
                    f"animation {animation.name!r} sans variante "
                    "prefers-reduced-motion"))
            elif animation.essential and animation.iterations is None:
                warnings.append(Finding(
                    "ESSENTIAL_INFINITE_ANIMATION", element.element_id,
                    f"animation essentielle infinie {animation.name!r} "
                    "à confirmer sur appareil"))

    # --- Focus clavier : ordre, pièges, joignabilité -------------------
    for element in elements:
        if element.focusable and not element.visible:
            violations.append(Finding(
                "FOCUSABLE_HIDDEN", element.element_id,
                "élément focusable mais masqué"))
        if element.interactive and element.visible and not element.disabled \
                and not element.focusable:
            violations.append(Finding(
                "NOT_FOCUSABLE", element.element_id,
                "contrôle interactif visible non focusable au clavier"))
        if element.tab_index is not None and element.tab_index > 0:
            warnings.append(Finding(
                "POSITIVE_TAB_INDEX", element.element_id,
                f"tab_index={element.tab_index} réordonne la tabulation"))
        if element.traps_focus and not element.has_escape:
            violations.append(Finding(
                "FOCUS_TRAP_MODAL", element.element_id,
                "modale retenant le focus sans sortie clavier déclarée"))

    tabbable = [e for e in elements
                if e.focusable and e.visible and not e.disabled
                and (e.tab_index is None or e.tab_index >= 0)]
    declared_index = {e.element_id: i for i, e in enumerate(elements)}
    positive = sorted((e for e in tabbable if (e.tab_index or 0) > 0),
                      key=lambda e: (e.tab_index, declared_index[e.element_id]))
    natural = [e for e in tabbable if not (e.tab_index or 0) > 0]
    sequential = positive + natural
    sequential_ids = [e.element_id for e in sequential]

    # Motif roving : exactement un tabbable par groupe, les autres -1.
    roving_groups: dict[str, list[UIElement]] = {}
    for element in elements:
        if element.roving_group and element.visible and not element.disabled:
            roving_groups.setdefault(element.roving_group, []).append(element)
    for group, members in sorted(roving_groups.items()):
        tabbable_members = [m for m in members if m.element_id in sequential_ids]
        if len(tabbable_members) != 1:
            violations.append(Finding(
                "ROVING_GROUP_INVALID", None,
                f"groupe roving {group!r}: {len(tabbable_members)} "
                "tabbable(s), exactement 1 attendu"))

    for element in interactive_visible:
        if element.disabled or element.element_id in sequential_ids:
            continue
        if element.tab_index == -1 and element.roving_group:
            continue  # joignable par flèches dans le groupe (déclaré)
        if element.focusable:  # tab_index=-1 sans roving
            violations.append(Finding(
                "UNREACHABLE_BY_KEYBOARD", element.element_id,
                "tab_index=-1 sans motif roving déclaré"))

    # Simulation Tab : suit focus_next explicite sinon l'ordre séquentiel.
    # La tabulation réelle quitte l'écran après le dernier élément ; un
    # retour sur un élément déjà visité avant d'avoir tout visité, ou une
    # cible inconnue/non tabbable, est un piège ou une rupture.
    focus_order: list[str] = []
    if sequential_ids:
        position = {eid: i for i, eid in enumerate(sequential_ids)}
        current: Optional[str] = sequential_ids[0]
        visited: set[str] = set()
        while current is not None:
            if current in visited:
                violations.append(Finding(
                    "FOCUS_TRAP_CYCLE", current,
                    "la tabulation boucle avant d'avoir visité tous les "
                    f"contrôles ({len(visited)}/{len(sequential_ids)} visités)"))
                break
            visited.add(current)
            focus_order.append(current)
            element = by_id[current]
            if element.focus_next is not None:
                target = element.focus_next
                if target not in position:
                    violations.append(Finding(
                        "FOCUS_NEXT_INVALID", current,
                        f"focus_next={target!r} inconnu ou non tabbable"))
                    break
                current = target
            else:
                nxt = position[current] + 1
                current = sequential_ids[nxt] if nxt < len(sequential_ids) else None
        unvisited = [eid for eid in sequential_ids if eid not in visited]
        # Un cycle/rupture explique déjà les non-visités ; ne signaler
        # l'injoignabilité que si la traversée s'est terminée proprement
        # (saut explicite par-dessus des contrôles).
        if unvisited and not any(
                f.code in ("FOCUS_TRAP_CYCLE", "FOCUS_NEXT_INVALID")
                for f in violations):
            for eid in unvisited:
                violations.append(Finding(
                    "UNREACHABLE_BY_KEYBOARD", eid,
                    "jamais atteint par la tabulation simulée"))

    violations.sort(key=lambda f: (f.code, f.element_id or "", f.detail))
    warnings.sort(key=lambda f: (f.code, f.element_id or "", f.detail))
    return GateReport(
        screen=screen.name,
        passed=not violations,
        violations=tuple(violations),
        warnings=tuple(warnings),
        focus_order=tuple(focus_order),
        min_contrast_ratio=min(ratios) if ratios else None,
        min_touch_px=min(touch_dims) if touch_dims else None,
    )

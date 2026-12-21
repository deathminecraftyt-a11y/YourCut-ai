"""Prototype — contrat d'analyse de composition IA SIMULÉE (logique pure).

Analyse *déclarative* de composition : l'hôte décrit des boîtes sujet et
des lignes déjà connues (règle des tiers, headroom, espace de regard /
mouvement déclaré, équilibre gauche/droite/haut/bas, chevauchement
sujet/zones texte, horizon déclaré). Aucun pixel n'est lu, aucun fichier
n'est ouvert, aucune composition n'est réellement mesurée : la confiance
est toujours ``declare_non_verifie``.

Frontière fail-closed : toute entrée hors contrat (champ inconnu, chemin,
recadrage automatique, identité/biométrie, booléen déguisé, flottant
ambigu, boîte hors cadre/inversée/dupliquée, direction incohérente avec
le rôle, seuil hors bornes) lève :class:`CompositionRefusal` avec un code
nommé, sans aucun résultat partiel. Les rationnels sont exacts
(``fractions.Fraction``) ; les flottants sont refusés partout car ils
rendraient les décisions d'égalité ambiguës.

Sortie = proposition seulement : verdicts par règle calculés depuis les
déclarations, recommandations bornées de revue / recadrage *à tester*,
jamais appliquées, aucun élément désigné pour suppression. Un éventuel
recadrage futur exigerait un plan exact, un aperçu et une approbation
humaine — hors de ce prototype. Aucun verdict « safe » n'est revendiqué :
le meilleur verdict global est ``conforme_declare``.

Voir ``docs/catalogue/composition-sim.md``. Aucun code produit n'importe
ce package ; aucun MCP n'est câblé ici.
"""
from __future__ import annotations

import copy
import re
from fractions import Fraction

# ---------------------------------------------------------------- bornes
MAX_SUBJECTS = 32
MAX_TEXT_ZONES = 16
MAX_WARNINGS = 32
MAX_RECOMMENDATIONS = 16
MIN_FRAME_PX = 16
MAX_FRAME_PX = 16384
MAX_RATIONAL_PART = 1_000_000
MIN_BOX_SIDE = Fraction(1, 1000)

ROLES = frozenset({
    "sujet_principal", "sujet_secondaire", "objet", "groupe",
    "element_arriere_plan",
})
# Rôles pouvant porter un regard / un mouvement déclaré.
_GAZE_ROLES = frozenset({"sujet_principal", "sujet_secondaire", "groupe"})
_MOTION_ROLES = frozenset({
    "sujet_principal", "sujet_secondaire", "objet", "groupe",
})
DIRECTIONS = frozenset({"gauche", "droite", "haut", "bas", "aucune"})
TEXT_ZONE_KINDS = frozenset({"texte", "captions"})
HORIZON_TILTS = frozenset({"plat", "penche_gauche", "penche_droite"})

# Ordre canonique des règles : la sortie ne dépend pas de l'ordre d'entrée.
RULES = (
    "regle_des_tiers", "headroom", "espace_regard", "espace_mouvement",
    "equilibre", "chevauchement_texte", "horizon",
)

# Seuils exacts par profil fermé (fractions, jamais de flottants).
PROFILES = {
    "equilibre_classique": {
        "tiers_tolerance": Fraction(1, 12),
        "headroom_min": Fraction(1, 20),
        "headroom_max": Fraction(1, 3),
        "look_space_min": Fraction(1, 10),
        "balance_tolerance": Fraction(1, 3),
        "text_overlap_max": Fraction(1, 20),
    },
    "centre_documentaire": {
        "tiers_tolerance": Fraction(1, 4),
        "headroom_min": Fraction(1, 50),
        "headroom_max": Fraction(2, 5),
        "look_space_min": Fraction(1, 20),
        "balance_tolerance": Fraction(1, 2),
        "text_overlap_max": Fraction(1, 10),
    },
    "vertical_social": {
        "tiers_tolerance": Fraction(1, 10),
        "headroom_min": Fraction(1, 10),
        "headroom_max": Fraction(2, 5),
        "look_space_min": Fraction(1, 20),
        "balance_tolerance": Fraction(2, 5),
        "text_overlap_max": Fraction(1, 50),
    },
}
_THRESHOLD_KEYS = frozenset(next(iter(PROFILES.values())).keys())

_HOST_KEYS = frozenset({
    "asset_id", "frame_width", "frame_height", "declared_ratio",
    "subjects", "text_zones", "horizon",
})
_SUBJECT_KEYS = frozenset({"subject_id", "role", "box", "gaze", "motion"})
_ZONE_KEYS = frozenset({"zone_id", "kind", "box"})
_BOX_KEYS = frozenset({"x0", "y0", "x1", "y1"})
_HORIZON_KEYS = frozenset({"y", "tilt"})
_REQUEST_KEYS = frozenset({"profile", "thresholds", "rules"})

# Clés interdites où qu'elles apparaissent, avec code nommé dédié plutôt
# qu'un simple « champ inconnu » : chemins, recadrage/suppression
# automatiques, identité/biométrie.
_FORBIDDEN_KEYS = {
    "path": "chemin_interdit", "chemin": "chemin_interdit",
    "file": "chemin_interdit", "fichier": "chemin_interdit",
    "url": "chemin_interdit", "uri": "chemin_interdit",
    "auto_crop": "recadrage_automatique_interdit",
    "autocrop": "recadrage_automatique_interdit",
    "recadrage_automatique": "recadrage_automatique_interdit",
    "apply_crop": "recadrage_automatique_interdit",
    "appliquer": "recadrage_automatique_interdit",
    "delete": "suppression_interdite", "remove": "suppression_interdite",
    "supprimer": "suppression_interdite",
    "suppression": "suppression_interdite",
    "identity": "identite_interdite", "identite": "identite_interdite",
    "person_name": "identite_interdite", "nom_personne": "identite_interdite",
    "biometrie": "identite_interdite", "biometrics": "identite_interdite",
    "face_id": "identite_interdite", "embedding": "identite_interdite",
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_RATIONAL_RE = re.compile(r"^-?(0|[1-9][0-9]{0,6})(/([1-9][0-9]{0,6}))?$")
_RATIO_RE = re.compile(r"^([1-9][0-9]{0,4})/([1-9][0-9]{0,4})$")

CONFIDENCE = "declare_non_verifie"


class CompositionRefusal(ValueError):
    """Refus nommé, fail-closed : aucun résultat partiel n'est produit."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _refuse(code: str, detail: str):
    raise CompositionRefusal(code, detail)


# ------------------------------------------------------------- pré-scan
def _prescan(value, where: str, depth: int = 0) -> None:
    """Refuse partout : booléens, flottants, clés interdites, profondeur.

    La profondeur est bornée avant toute récursion profonde (et avant le
    deepcopy de l'appelant) : une imbrication hostile donne un refus
    nommé, jamais un ``RecursionError``.
    """
    if depth > 8:
        _refuse("borne_depassee", f"imbrication trop profonde ({where})")
    if isinstance(value, bool):
        _refuse("booleen_deguise", f"booléen interdit ({where})")
    if isinstance(value, float):
        _refuse("flottant_ambigu",
                f"flottant interdit, rationnel exact requis ({where})")
    if isinstance(value, dict):
        if len(value) > 64:
            _refuse("borne_depassee", f"trop de clés ({where})")
        for key, item in value.items():
            if not isinstance(key, str) or len(key) > 64:
                _refuse("cle_invalide",
                        f"clé textuelle de 64 caractères max ({where})")
            code = _FORBIDDEN_KEYS.get(key.strip().lower())
            if code:
                _refuse(code, f"clé interdite {key!r} ({where})")
            _prescan(item, f"{where}.{key}", depth + 1)
    elif isinstance(value, (list, tuple)):
        if len(value) > 128:
            _refuse("borne_depassee", f"liste trop longue ({where})")
        for i, item in enumerate(value):
            _prescan(item, f"{where}[{i}]", depth + 1)
    elif value is not None and not isinstance(value, (str, int)):
        _refuse("type_invalide", f"type {type(value).__name__} ({where})")


def _check_keys(obj, allowed, where: str) -> None:
    if not isinstance(obj, dict):
        _refuse("type_invalide", f"objet attendu ({where})")
    unknown = sorted(set(obj) - allowed)
    if unknown:
        _refuse("champ_inconnu", f"champs inconnus {unknown} ({where})")


def _require(obj, keys, where: str) -> None:
    missing = [k for k in keys if k not in obj]
    if missing:
        _refuse("champ_manquant", f"champs manquants {missing} ({where})")


def _parse_rational(value, where: str) -> Fraction:
    """Rationnel exact : entier JSON ou chaîne ``p`` / ``p/q`` canonique."""
    if isinstance(value, bool):  # déjà filtré, défense en profondeur
        _refuse("booleen_deguise", where)
    if isinstance(value, int):
        if abs(value) > MAX_RATIONAL_PART:
            _refuse("borne_depassee", f"entier trop grand ({where})")
        return Fraction(value)
    if not isinstance(value, str) or len(value) > 15:
        _refuse("rationnel_invalide", f"rationnel exact requis ({where})")
    m = _RATIONAL_RE.match(value)
    if not m:
        _refuse("rationnel_invalide",
                f"format p ou p/q sans espace ni décimale ({where})")
    num = int(m.group(1)) * (-1 if value.startswith("-") else 1)
    den = int(m.group(3)) if m.group(3) else 1
    if abs(num) > MAX_RATIONAL_PART or den > MAX_RATIONAL_PART:
        _refuse("borne_depassee", f"rationnel trop grand ({where})")
    return Fraction(num, den)


def _fmt(fr: Fraction) -> str:
    return f"{fr.numerator}/{fr.denominator}"


def _parse_id(value, where: str) -> str:
    if not isinstance(value, str):
        _refuse("identifiant_invalide", f"identifiant opaque requis ({where})")
    if "/" in value or "\\" in value or ".." in value:
        _refuse("chemin_interdit", f"identifiant ressemblant à un chemin ({where})")
    if not _ID_RE.match(value):
        _refuse("identifiant_invalide",
                f"[A-Za-z0-9_-], 64 caractères max ({where})")
    return value


def _parse_box(value, where: str) -> tuple:
    _check_keys(value, _BOX_KEYS, where)
    _require(value, ("x0", "y0", "x1", "y1"), where)
    x0 = _parse_rational(value["x0"], f"{where}.x0")
    y0 = _parse_rational(value["y0"], f"{where}.y0")
    x1 = _parse_rational(value["x1"], f"{where}.x1")
    y1 = _parse_rational(value["y1"], f"{where}.y1")
    if x0 >= x1 or y0 >= y1:
        _refuse("boite_inversee_ou_vide",
                f"x0<x1 et y0<y1 requis ({where})")
    if x0 < 0 or y0 < 0 or x1 > 1 or y1 > 1:
        _refuse("boite_hors_cadre",
                f"coordonnées normalisées dans [0,1] ({where})")
    if x1 - x0 < MIN_BOX_SIDE or y1 - y0 < MIN_BOX_SIDE:
        _refuse("boite_trop_petite",
                f"côté minimal {_fmt(MIN_BOX_SIDE)} ({where})")
    return (x0, y0, x1, y1)


def _box_area(box) -> Fraction:
    return (box[2] - box[0]) * (box[3] - box[1])


def _overlap_area(a, b) -> Fraction:
    dx = min(a[2], b[2]) - max(a[0], b[0])
    dy = min(a[3], b[3]) - max(a[1], b[1])
    if dx <= 0 or dy <= 0:
        return Fraction(0)
    return dx * dy


# ------------------------------------------------------------ validation
def _validate_host(host):
    _check_keys(host, _HOST_KEYS, "host")
    _require(host, ("asset_id", "frame_width", "frame_height", "subjects"),
             "host")
    asset_id = _parse_id(host["asset_id"], "host.asset_id")
    dims = []
    for key in ("frame_width", "frame_height"):
        v = host[key]
        if not isinstance(v, int) or isinstance(v, bool):
            _refuse("dimension_invalide", f"entier exact requis (host.{key})")
        if not MIN_FRAME_PX <= v <= MAX_FRAME_PX:
            _refuse("dimension_hors_bornes",
                    f"{MIN_FRAME_PX}..{MAX_FRAME_PX} px (host.{key})")
        dims.append(v)
    width, height = dims
    ratio = Fraction(width, height)
    if ratio < Fraction(1, 5) or ratio > 5:
        _refuse("ratio_hors_bornes", "ratio du cadre entre 1/5 et 5")
    if host.get("declared_ratio") is not None:
        declared = host["declared_ratio"]
        if not isinstance(declared, str) or not _RATIO_RE.match(declared):
            _refuse("ratio_invalide", "declared_ratio au format p/q positif")
        num, den = declared.split("/")
        if Fraction(int(num), int(den)) != ratio:
            _refuse("ratio_incoherent",
                    "declared_ratio ne correspond pas aux dimensions exactes")

    raw_subjects = host["subjects"]
    if not isinstance(raw_subjects, list):
        _refuse("type_invalide", "host.subjects doit être une liste")
    if not 1 <= len(raw_subjects) <= MAX_SUBJECTS:
        _refuse("borne_depassee",
                f"1..{MAX_SUBJECTS} sujets (reçu {len(raw_subjects)})")
    subjects, seen_ids, seen_boxes = [], set(), set()
    for i, raw in enumerate(raw_subjects):
        where = f"host.subjects[{i}]"
        _check_keys(raw, _SUBJECT_KEYS, where)
        _require(raw, ("subject_id", "role", "box"), where)
        sid = _parse_id(raw["subject_id"], f"{where}.subject_id")
        if sid in seen_ids:
            _refuse("sujet_duplique", f"subject_id dupliqué {sid!r}")
        seen_ids.add(sid)
        role = raw["role"]
        if role not in ROLES:
            _refuse("role_inconnu", f"rôle fermé requis ({where}.role)")
        box = _parse_box(raw["box"], f"{where}.box")
        if box in seen_boxes:
            _refuse("boite_dupliquee",
                    f"boîte identique déjà déclarée ({where}.box)")
        seen_boxes.add(box)
        gaze = raw.get("gaze")
        motion = raw.get("motion")
        for name, direction, roles in (
                ("gaze", gaze, _GAZE_ROLES), ("motion", motion, _MOTION_ROLES)):
            if direction is None:
                continue
            if direction not in DIRECTIONS:
                _refuse("direction_inconnue",
                        f"direction fermée requise ({where}.{name})")
            if direction != "aucune" and role not in roles:
                _refuse("direction_incoherente",
                        f"{name} incompatible avec le rôle {role} ({where})")
        subjects.append({
            "subject_id": sid, "role": role, "box": box,
            "gaze": gaze, "motion": motion,
        })
    principals = [s for s in subjects if s["role"] == "sujet_principal"]
    if len(principals) != 1:
        _refuse("principal_unique_requis",
                f"exactement un sujet_principal (reçu {len(principals)})")

    zones = []
    raw_zones = host.get("text_zones")
    if raw_zones is not None:
        if not isinstance(raw_zones, list):
            _refuse("type_invalide", "host.text_zones doit être une liste")
        if len(raw_zones) > MAX_TEXT_ZONES:
            _refuse("borne_depassee",
                    f"{MAX_TEXT_ZONES} zones texte max (reçu {len(raw_zones)})")
        seen_zone_boxes = set()
        for i, raw in enumerate(raw_zones):
            where = f"host.text_zones[{i}]"
            _check_keys(raw, _ZONE_KEYS, where)
            _require(raw, ("zone_id", "kind", "box"), where)
            zid = _parse_id(raw["zone_id"], f"{where}.zone_id")
            if zid in seen_ids:
                _refuse("identifiant_en_collision",
                        f"zone_id {zid!r} déjà utilisé par un sujet/zone")
            seen_ids.add(zid)
            if raw["kind"] not in TEXT_ZONE_KINDS:
                _refuse("zone_texte_inconnue",
                        f"kind fermé texte/captions ({where}.kind)")
            box = _parse_box(raw["box"], f"{where}.box")
            if box in seen_zone_boxes:
                _refuse("boite_dupliquee",
                        f"zone texte identique déjà déclarée ({where}.box)")
            seen_zone_boxes.add(box)
            zones.append({"zone_id": zid, "kind": raw["kind"], "box": box})

    horizon = None
    if host.get("horizon") is not None:
        raw = host["horizon"]
        _check_keys(raw, _HORIZON_KEYS, "host.horizon")
        _require(raw, ("y", "tilt"), "host.horizon")
        y = _parse_rational(raw["y"], "host.horizon.y")
        if not 0 <= y <= 1:
            _refuse("horizon_hors_cadre", "horizon.y dans [0,1]")
        if raw["tilt"] not in HORIZON_TILTS:
            _refuse("horizon_incline_inconnu",
                    "tilt fermé plat/penche_gauche/penche_droite")
        horizon = {"y": y, "tilt": raw["tilt"]}

    return {
        "asset_id": asset_id, "width": width, "height": height,
        "ratio": ratio, "subjects": subjects, "zones": zones,
        "horizon": horizon, "principal": principals[0],
    }


def _validate_request(request):
    _check_keys(request, _REQUEST_KEYS, "request")
    _require(request, ("rules",), "request")
    has_profile = request.get("profile") is not None
    has_thresholds = request.get("thresholds") is not None
    if has_profile == has_thresholds:
        _refuse("profil_ou_seuils_requis",
                "exactement un de profile / thresholds")
    if has_profile:
        profile = request["profile"]
        if profile not in PROFILES:
            _refuse("profil_inconnu", "profil fermé requis (request.profile)")
        thresholds = dict(PROFILES[profile])
        profile_name = profile
    else:
        raw = request["thresholds"]
        _check_keys(raw, _THRESHOLD_KEYS, "request.thresholds")
        _require(raw, tuple(sorted(_THRESHOLD_KEYS)), "request.thresholds")
        thresholds = {
            k: _parse_rational(raw[k], f"request.thresholds.{k}")
            for k in sorted(_THRESHOLD_KEYS)
        }
        profile_name = None
        bounds = {
            "tiers_tolerance": (Fraction(0), Fraction(1, 2), False),
            "headroom_min": (Fraction(0), Fraction(1, 2), True),
            "headroom_max": (Fraction(0), Fraction(1), False),
            "look_space_min": (Fraction(0), Fraction(1), True),
            "balance_tolerance": (Fraction(0), Fraction(1), True),
            "text_overlap_max": (Fraction(0), Fraction(1), True),
        }
        for key, (lo, hi, lo_ok) in bounds.items():
            v = thresholds[key]
            if v > hi or v < lo or (v == lo and not lo_ok):
                _refuse("seuil_hors_bornes",
                        f"{key} hors bornes exactes (request.thresholds)")
        if thresholds["headroom_min"] >= thresholds["headroom_max"]:
            _refuse("seuils_incoherents",
                    "headroom_min doit être < headroom_max")

    rules = request["rules"]
    if not isinstance(rules, list) or not rules:
        _refuse("regles_requises", "request.rules : liste non vide")
    if len(rules) > len(RULES):
        _refuse("borne_depassee", f"{len(RULES)} règles max")
    for rule in rules:
        if not isinstance(rule, str) or len(rule) > 64 or rule not in RULES:
            _refuse("regle_inconnue", "règle fermée requise (request.rules)")
    if len(set(rules)) != len(rules):
        _refuse("regle_dupliquee", "chaque règle au plus une fois")
    ordered = [r for r in RULES if r in set(rules)]
    return profile_name, thresholds, ordered


# ---------------------------------------------------------------- calculs
def _space_in_direction(box, direction):
    """(espace devant, espace derrière) exacts selon la direction déclarée."""
    x0, y0, x1, y1 = box
    return {
        "droite": (1 - x1, x0),
        "gauche": (x0, 1 - x1),
        "bas": (1 - y1, y0),
        "haut": (y0, 1 - y1),
    }[direction]


def _balance(subjects):
    """Masses déclarées (aires) réparties exactement de chaque côté des
    médianes x=1/2 et y=1/2 ; une boîte à cheval est coupée au prorata.
    Les chevauchements entre sujets comptent double (signalé en warning)."""
    half = Fraction(1, 2)
    left = right = top = bottom = Fraction(0)
    for s in subjects:
        x0, y0, x1, y1 = s["box"]
        w, h = x1 - x0, y1 - y0
        left_w = max(Fraction(0), min(x1, half) - x0)
        top_h = max(Fraction(0), min(y1, half) - y0)
        left += left_w * h
        right += (w - left_w) * h
        top += w * top_h
        bottom += w * (h - top_h)
    total = left + right
    ecart_lr = abs(left - right) / total if total else Fraction(0)
    ecart_tb = abs(top - bottom) / total if total else Fraction(0)
    return left, right, top, bottom, ecart_lr, ecart_tb


def analyze_composition(host, request) -> dict:
    """Analyse déclarative fail-closed. Ne mute pas ses entrées, est
    idempotente (même entrée, y compris règles/sujets permutés, même
    sortie), ne lit aucun média et n'applique rien."""
    if not isinstance(host, dict) or not isinstance(request, dict):
        _refuse("type_invalide", "host et request doivent être des objets")
    # Pré-scan borné d'abord : le deepcopy ne voit jamais une structure
    # hostile profondément imbriquée.
    _prescan(host, "host")
    _prescan(request, "request")
    host = copy.deepcopy(host)
    request = copy.deepcopy(request)
    h = _validate_host(host)
    profile_name, th, rules = _validate_request(request)

    principal = h["principal"]
    pbox = principal["box"]
    cx = (pbox[0] + pbox[2]) / 2
    cy = (pbox[1] + pbox[3]) / 2
    warnings = []

    def warn(code, subject=None, zone=None):
        warnings.append({"code": code, "sujet": subject, "zone": zone})

    if pbox == (0, 0, 1, 1):
        warn("sujet_principal_plein_cadre", principal["subject_id"])
    opposite = {("gauche", "droite"), ("droite", "gauche"),
                ("haut", "bas"), ("bas", "haut")}
    if (principal["gaze"], principal["motion"]) in opposite:
        warn("regard_contre_mouvement_declare", principal["subject_id"])
    ordered_subjects = sorted(h["subjects"], key=lambda s: s["subject_id"])
    for i, a in enumerate(ordered_subjects):
        for b in ordered_subjects[i + 1:]:
            if _overlap_area(a["box"], b["box"]) > 0:
                warn("chevauchement_sujets_masses_double_comptees",
                     a["subject_id"], b["subject_id"])

    # Mesures exactes (toujours calculées, indépendantes des règles).
    thirds = (Fraction(1, 3), Fraction(2, 3))
    intersections = [(x, y) for x in thirds for y in thirds]
    nearest = min(intersections,
                  key=lambda p: ((cx - p[0]) ** 2 + (cy - p[1]) ** 2, p))
    dist2_nearest = (cx - nearest[0]) ** 2 + (cy - nearest[1]) ** 2
    dist2_centre = (cx - Fraction(1, 2)) ** 2 + (cy - Fraction(1, 2)) ** 2
    headroom = pbox[1]
    left, right, top, bottom, ecart_lr, ecart_tb = _balance(h["subjects"])
    p_area = _box_area(pbox)
    zone_overlaps = []
    for zone in sorted(h["zones"], key=lambda z: z["zone_id"]):
        overlap = _overlap_area(pbox, zone["box"])
        zone_overlaps.append({
            "zone_id": zone["zone_id"], "kind": zone["kind"],
            "chevauchement": _fmt(overlap),
            "part_du_sujet_principal": _fmt(overlap / p_area),
            "part_de_la_zone": _fmt(overlap / _box_area(zone["box"])),
            "_part_sujet": overlap / p_area,
            "_part_zone": overlap / _box_area(zone["box"]),
        })
    max_text_part = max((z["_part_sujet"] for z in zone_overlaps),
                        default=None)
    max_zone_part = max((z["_part_zone"] for z in zone_overlaps),
                        default=None)

    def direction_measure(direction):
        if direction is None or direction == "aucune":
            return None
        devant, derriere = _space_in_direction(pbox, direction)
        return {"direction": direction, "espace_devant": _fmt(devant),
                "espace_derriere": _fmt(derriere), "_devant": devant}

    gaze_m = direction_measure(principal["gaze"])
    motion_m = direction_measure(principal["motion"])

    mesures = {
        "cadre": {"largeur": h["width"], "hauteur": h["height"],
                  "ratio": _fmt(h["ratio"])},
        "sujet_principal": {
            "subject_id": principal["subject_id"],
            "centre": {"x": _fmt(cx), "y": _fmt(cy)},
            "aire_declaree": _fmt(p_area),
            "distance2_intersection_tiers_proche": _fmt(dist2_nearest),
            "intersection_tiers_proche": {"x": _fmt(nearest[0]),
                                          "y": _fmt(nearest[1])},
            "distance2_centre": _fmt(dist2_centre),
            "distance_ligne_tiers_verticale": _fmt(
                min(abs(cx - t) for t in thirds)),
            "distance_ligne_tiers_horizontale": _fmt(
                min(abs(cy - t) for t in thirds)),
            "headroom": _fmt(headroom),
            "espace_regard": ({k: v for k, v in gaze_m.items()
                               if not k.startswith("_")}
                              if gaze_m else None),
            "espace_mouvement": ({k: v for k, v in motion_m.items()
                                  if not k.startswith("_")}
                                 if motion_m else None),
        },
        "sujets": [{
            "subject_id": s["subject_id"], "role": s["role"],
            "centre": {"x": _fmt((s["box"][0] + s["box"][2]) / 2),
                       "y": _fmt((s["box"][1] + s["box"][3]) / 2)},
            "aire_declaree": _fmt(_box_area(s["box"])),
        } for s in ordered_subjects],
        "equilibre_masses_declarees": {
            "gauche": _fmt(left), "droite": _fmt(right),
            "haut": _fmt(top), "bas": _fmt(bottom),
            "ecart_gauche_droite": _fmt(ecart_lr),
            "ecart_haut_bas": _fmt(ecart_tb),
        },
        "chevauchements_texte": [
            {k: v for k, v in z.items() if not k.startswith("_")}
            for z in zone_overlaps],
        "horizon": ({"y": _fmt(h["horizon"]["y"]),
                     "incline": h["horizon"]["tilt"],
                     "distance_ligne_tiers": _fmt(
                         min(abs(h["horizon"]["y"] - t) for t in thirds))}
                    if h["horizon"] else None),
    }

    # Verdicts par règle : conforme / a_revoir / non_evaluable.
    verdicts = {}
    recommendations = []

    def recommend(code, rule, action="revue_humaine", **extra):
        rec = {"code": code, "regle": rule, "action": action,
               "appliquee": False,
               "exige_apercu_et_approbation_humaine": True}
        rec.update(extra)
        recommendations.append(rec)

    for rule in rules:
        if rule == "regle_des_tiers":
            ok = dist2_nearest <= th["tiers_tolerance"] ** 2
            verdicts[rule] = "conforme" if ok else "a_revoir"
            if not ok:
                recommend("tester_deplacement_vers_intersection_tiers", rule,
                          action="recadrage_a_tester",
                          deplacement_centre={"x": _fmt(nearest[0] - cx),
                                              "y": _fmt(nearest[1] - cy)},
                          note="vérifier que le sujet reste dans le cadre")
        elif rule == "headroom":
            ok = th["headroom_min"] <= headroom <= th["headroom_max"]
            verdicts[rule] = "conforme" if ok else "a_revoir"
            if headroom < th["headroom_min"]:
                recommend("tester_plus_de_headroom", rule,
                          action="recadrage_a_tester",
                          manque=_fmt(th["headroom_min"] - headroom))
            elif headroom > th["headroom_max"]:
                recommend("tester_moins_de_headroom", rule,
                          action="recadrage_a_tester",
                          exces=_fmt(headroom - th["headroom_max"]))
        elif rule in ("espace_regard", "espace_mouvement"):
            measure = gaze_m if rule == "espace_regard" else motion_m
            if measure is None:
                verdicts[rule] = "non_evaluable"
                warn(f"{rule}_non_declare", principal["subject_id"])
                recommend(f"declarer_direction_{rule}", rule)
            else:
                ok = measure["_devant"] >= th["look_space_min"]
                verdicts[rule] = "conforme" if ok else "a_revoir"
                if not ok:
                    recommend(f"tester_plus_espace_{rule}", rule,
                              action="recadrage_a_tester",
                              manque=_fmt(th["look_space_min"]
                                          - measure["_devant"]))
        elif rule == "equilibre":
            ok = (ecart_lr <= th["balance_tolerance"]
                  and ecart_tb <= th["balance_tolerance"])
            verdicts[rule] = "conforme" if ok else "a_revoir"
            if not ok:
                cote = ("gauche" if left > right else "droite") \
                    if ecart_lr > th["balance_tolerance"] else \
                    ("haut" if top > bottom else "bas")
                recommend("revoir_equilibre_masses", rule,
                          cote_plus_lourd_declare=cote)
        elif rule == "chevauchement_texte":
            if max_text_part is None:
                verdicts[rule] = "non_evaluable"
                warn("aucune_zone_texte_declaree", principal["subject_id"])
                recommend("declarer_zones_texte", rule)
            else:
                # Double critère : part du sujet principal au seuil, et
                # jamais plus de la moitié d'une zone texte sur le sujet
                # (sinon une petite zone 100 % sur un grand sujet
                # passerait « conforme » de façon trompeuse).
                ok = (max_text_part <= th["text_overlap_max"]
                      and max_zone_part <= Fraction(1, 2))
                verdicts[rule] = "conforme" if ok else "a_revoir"
                if not ok:
                    worst = max(zone_overlaps, key=lambda z: (
                        max(z["_part_sujet"], z["_part_zone"]), z["zone_id"]))
                    recommend("revoir_zone_texte_sur_sujet", rule,
                              zone=worst["zone_id"])
        elif rule == "horizon":
            if h["horizon"] is None:
                verdicts[rule] = "non_evaluable"
                warn("horizon_non_declare")
                recommend("declarer_horizon", rule)
            else:
                dist = min(abs(h["horizon"]["y"] - t) for t in thirds)
                ok = dist <= th["tiers_tolerance"] \
                    and h["horizon"]["tilt"] == "plat"
                verdicts[rule] = "conforme" if ok else "a_revoir"
                if h["horizon"]["tilt"] != "plat":
                    warn("horizon_penche_declare")
                if not ok:
                    recommend("revoir_horizon_declare", rule)

    values = list(verdicts.values())
    if "a_revoir" in values:
        global_verdict = "a_revoir"
    elif "non_evaluable" in values:
        global_verdict = "partiellement_evaluable"
    else:
        global_verdict = "conforme_declare"

    warnings_sorted = sorted(
        warnings, key=lambda w: (w["code"], w["sujet"] or "", w["zone"] or ""))
    recommendations_sorted = sorted(
        recommendations, key=lambda r: (RULES.index(r["regle"]), r["code"]))

    return {
        "asset_id": h["asset_id"],
        "confiance": CONFIDENCE,
        "profil": profile_name,
        "seuils": {k: _fmt(v) for k, v in sorted(th.items())},
        "mesures": mesures,
        "regles": [{"regle": rule, "verdict": verdicts[rule]}
                   for rule in rules],
        "verdict_global": global_verdict,
        "avertissements": warnings_sorted[:MAX_WARNINGS],
        "avertissements_total": len(warnings_sorted),
        "avertissements_tronques": len(warnings_sorted) > MAX_WARNINGS,
        "recommandations": recommendations_sorted[:MAX_RECOMMENDATIONS],
        "recommandations_total": len(recommendations_sorted),
        "recommandations_tronquees":
            len(recommendations_sorted) > MAX_RECOMMENDATIONS,
        "applique": False,
        "recadrage_automatique": False,
        "suppression": "aucune",
        "recadrage_futur_exige": ["plan_exact", "apercu",
                                  "approbation_humaine"],
    }

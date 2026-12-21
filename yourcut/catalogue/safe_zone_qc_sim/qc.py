"""Contrat QC déclaratif des zones sûres — prototype logique pure.

YourCut AI by Quantum, catalogue : simulation seulement, aucun câblage
produit, aucun MCP, aucune analyse de pixels, aucun média réel, aucun
déplacement automatique. On contrôle des boîtes déjà décrites (texte,
logo, sujet…) contre des zones interdites déclarées par un profil fermé
PROVISOIRE (jamais présenté comme règle officielle d'une plateforme) ou
par des marges exactes déclarées par l'appelant.

Contrat fail-closed : toute entrée hors contrat est refusée avec un code
nommé (``SafeZoneQcError.code``), jamais corrigée en silence. Tous les
calculs sont exacts (``fractions.Fraction``) ; les flottants sont refusés
à l'entrée et absents de la sortie (rationnels rendus en chaînes
``"num/den"`` réduites). La sortie est une proposition de revue,
``applique=False``, sans nouvelle coordonnée proposée.
"""

from __future__ import annotations

import re
from fractions import Fraction

CONTRACT_VERSION = "safe-zone-qc/1"
MODE_REVUE = "revue_seulement"

MAX_ELEMENTS = 64
MAX_ID_LEN = 64
MAX_RATIONAL_LEN = 32
MAX_RATIONAL_PART = 1_000_000
MAX_FINDINGS = 48
MAX_WARNINGS = 32
MAX_DEPTH = 6

ROLES = frozenset(
    {"texte", "logo", "sujet", "visage", "produit", "sous_titre", "decor"}
)
CRITICALITIES = frozenset({"critique", "important", "decoratif"})
_CRIT_RANK = {"critique": 0, "important": 1, "decoratif": 2}

# Seuils exacts du verdict (choix du prototype, documentés, à revalider).
SEUIL_IMPORTANT = Fraction(1, 20)   # > 5 % recouvert -> non conforme
SEUIL_DECORATIF = Fraction(1, 4)    # > 25 % recouvert -> avertissement

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_RATIONAL_RE = re.compile(r"^(-?\d+)(?:/(\d+))?$")
_DECIMAL_RE = re.compile(r"^(-?)(\d+)\.(\d+)$")

_PATH_KEYS = frozenset(
    {"path", "chemin", "fichier", "file", "url", "source", "media",
     "image", "video", "dossier", "folder", "lien"}
)
_AUTO_KEYS = frozenset(
    {"auto_fix", "correction_automatique", "deplacer", "deplacement",
     "appliquer", "apply", "move", "fix", "corriger", "repositionner",
     "nouvelle_boite", "new_box", "cible", "target_box"}
)

_TOP_KEYS = frozenset(
    {"contract_version", "mode", "profile", "declared_margins", "elements"}
)
_ELEMENT_KEYS = frozenset({"id", "role", "criticality", "box"})
_BOX_KEYS = frozenset({"x_min", "y_min", "x_max", "y_max"})
_MARGIN_KEYS = frozenset({"gauche", "droite", "haut", "bas"})


class SafeZoneQcError(ValueError):
    """Refus nommé du contrat ; ``code`` est stable et testable."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _refuse(code: str, detail: str):
    raise SafeZoneQcError(code, detail)


# ---------------------------------------------------------------- profils
# Zones interdites PROVISOIRES, inventées pour le prototype afin d'exercer
# le contrat. Ce ne sont PAS les règles officielles d'une plateforme :
# chaque profil devra être revalidé contre la documentation officielle
# avant tout usage produit. Coordonnées normalisées, origine haut-gauche,
# y croissant vers le bas. (nom, x_min, y_min, x_max, y_max)
_F = Fraction
PROFILES = {
    "vertical_9_16_provisoire": (
        ("bande_haut", _F(0), _F(0), _F(1), _F(1, 16)),
        ("bande_bas", _F(0), _F(4, 5), _F(1), _F(1)),
        ("rail_droit", _F(7, 8), _F(1, 2), _F(1), _F(4, 5)),
    ),
    "carre_1_1_provisoire": (
        ("marge_haut", _F(0), _F(0), _F(1), _F(1, 20)),
        ("marge_bas", _F(0), _F(19, 20), _F(1), _F(1)),
        ("marge_gauche", _F(0), _F(0), _F(1, 20), _F(1)),
        ("marge_droite", _F(19, 20), _F(0), _F(1), _F(1)),
    ),
    "horizontal_16_9_provisoire": (
        ("marge_haut", _F(0), _F(0), _F(1), _F(1, 20)),
        ("marge_bas", _F(0), _F(9, 10), _F(1), _F(1)),
        ("marge_gauche", _F(0), _F(0), _F(1, 20), _F(1)),
        ("marge_droite", _F(19, 20), _F(0), _F(1), _F(1)),
    ),
}
PROFILE_DECLARED = "marges_declarees"
ALL_PROFILES = frozenset(PROFILES) | {PROFILE_DECLARED}


# ------------------------------------------------------------- validation
def _scan_types(value, depth=0):
    """Refuse flottants, booléens et types hors contrat, partout."""
    if depth > MAX_DEPTH:
        _refuse("PROFONDEUR_EXCESSIVE", "structure trop imbriquée")
    if isinstance(value, bool):
        _refuse("BOOLEEN_DEGUISE", "aucun booléen n'est accepté dans le contrat")
    if isinstance(value, float):
        _refuse(
            "FLOTTANT_AMBIGU",
            "flottant refusé : donner un rationnel exact (entier, "
            "'num/den' ou décimal en chaîne)",
        )
    if isinstance(value, dict):
        if len(value) > 16:
            _refuse("STRUCTURE_TROP_GRANDE", "objet hors bornes du contrat")
        for key, item in value.items():
            if not isinstance(key, str):
                _refuse("TYPE_INVALIDE", "clé non textuelle")
            _scan_types(item, depth + 1)
    elif isinstance(value, list):
        if len(value) > MAX_ELEMENTS:
            _refuse("TROP_ELEMENTS", f"max {MAX_ELEMENTS} éléments")
        for item in value:
            _scan_types(item, depth + 1)
    elif isinstance(value, str):
        if len(value) > 128:
            _refuse("TEXTE_TROP_LONG", "chaîne hors bornes du contrat")
    elif not isinstance(value, int):
        _refuse("TYPE_INVALIDE", f"type hors contrat : {type(value).__name__}")


def _check_keys(mapping, allowed, where):
    keys = set(mapping)
    for key in sorted(keys):
        if key in _PATH_KEYS:
            _refuse("CHEMIN_INTERDIT", f"{where}.{key} : aucun chemin/média")
        if key in _AUTO_KEYS:
            _refuse(
                "CORRECTION_AUTO_INTERDITE",
                f"{where}.{key} : revue seulement, jamais de déplacement",
            )
    unknown = keys - allowed
    if unknown:
        _refuse("CHAMP_INCONNU", f"{where} : {sorted(unknown)}")
    missing = allowed - keys
    return missing


def _parse_rational(value, where) -> Fraction:
    if isinstance(value, bool):  # déjà filtré, ceinture et bretelles
        _refuse("BOOLEEN_DEGUISE", where)
    if isinstance(value, int):
        if abs(value) > MAX_RATIONAL_PART:
            _refuse("RATIONNEL_INVALIDE", f"{where} : entier trop grand")
        return Fraction(value)
    if not isinstance(value, str):
        _refuse("TYPE_INVALIDE", f"{where} : rationnel attendu")
    if len(value) > MAX_RATIONAL_LEN:
        _refuse("RATIONNEL_INVALIDE", f"{where} : chaîne trop longue")
    if ("://" in value or "\\" in value or ".." in value
            or value.startswith(("~", "/"))):
        _refuse("CHEMIN_INTERDIT", f"{where} : valeur en forme de chemin")
    match = _RATIONAL_RE.match(value)
    if match:
        num = int(match.group(1))
        den = int(match.group(2)) if match.group(2) else 1
        if den == 0 or abs(num) > MAX_RATIONAL_PART or den > MAX_RATIONAL_PART:
            _refuse("RATIONNEL_INVALIDE", f"{where} : {value!r}")
        return Fraction(num, den)
    match = _DECIMAL_RE.match(value)
    if match:
        sign, whole, frac = match.groups()
        if len(whole) + len(frac) > 12:
            _refuse("RATIONNEL_INVALIDE", f"{where} : trop de chiffres")
        num = int(whole + frac)
        if sign:
            num = -num
        return Fraction(num, 10 ** len(frac))
    _refuse("RATIONNEL_INVALIDE", f"{where} : {value!r}")


def _parse_box(raw, where):
    if not isinstance(raw, dict):
        _refuse("TYPE_INVALIDE", f"{where} : objet boîte attendu")
    missing = _check_keys(raw, _BOX_KEYS, where)
    if missing:
        _refuse("CHAMP_MANQUANT", f"{where} : {sorted(missing)}")
    box = tuple(_parse_rational(raw[k], f"{where}.{k}")
                for k in ("x_min", "y_min", "x_max", "y_max"))
    x_min, y_min, x_max, y_max = box
    if not (0 <= x_min <= 1 and 0 <= x_max <= 1
            and 0 <= y_min <= 1 and 0 <= y_max <= 1):
        _refuse("BOITE_HORS_CADRE", f"{where} : coordonnées hors [0, 1]")
    if x_min >= x_max or y_min >= y_max:
        _refuse("BOITE_INVERSEE_OU_VIDE", f"{where} : min doit être < max")
    return box


def _zones_from_margins(raw):
    if not isinstance(raw, dict):
        _refuse("TYPE_INVALIDE", "declared_margins : objet attendu")
    missing = _check_keys(raw, _MARGIN_KEYS, "declared_margins")
    if missing:
        _refuse("CHAMP_MANQUANT", f"declared_margins : {sorted(missing)}")
    m = {k: _parse_rational(raw[k], f"declared_margins.{k}")
         for k in sorted(_MARGIN_KEYS)}
    for key, val in m.items():
        if not (0 <= val < Fraction(1, 2)):
            _refuse("MARGES_INVALIDES", f"{key} hors [0, 1/2)")
    if m["gauche"] + m["droite"] >= 1 or m["haut"] + m["bas"] >= 1:
        _refuse("MARGES_INVALIDES", "marges opposées sans zone sûre restante")
    if all(val == 0 for val in m.values()):
        _refuse("MARGES_INVALIDES", "toutes les marges sont nulles : QC vide")
    zones = []
    if m["haut"] > 0:
        zones.append(("marge_haut", _F(0), _F(0), _F(1), m["haut"]))
    if m["bas"] > 0:
        zones.append(("marge_bas", _F(0), 1 - m["bas"], _F(1), _F(1)))
    if m["gauche"] > 0:
        zones.append(("marge_gauche", _F(0), _F(0), m["gauche"], _F(1)))
    if m["droite"] > 0:
        zones.append(("marge_droite", 1 - m["droite"], _F(0), _F(1), _F(1)))
    return tuple(zones)


def _parse_request(request):
    if not isinstance(request, dict):
        _refuse("TYPE_INVALIDE", "la demande doit être un objet")
    _scan_types(request)
    missing = _check_keys(request, _TOP_KEYS, "demande")
    # declared_margins est conditionnel, pas toujours requis.
    missing -= {"declared_margins"}
    if missing:
        _refuse("CHAMP_MANQUANT", f"demande : {sorted(missing)}")
    if request["contract_version"] != CONTRACT_VERSION:
        _refuse("VERSION_INCONNUE", repr(request["contract_version"]))
    if request["mode"] != MODE_REVUE:
        _refuse(
            "CORRECTION_AUTO_INTERDITE",
            "mode doit valoir 'revue_seulement'",
        )
    profile = request["profile"]
    if not isinstance(profile, str) or profile not in ALL_PROFILES:
        _refuse("PROFIL_INCONNU", repr(profile))
    if profile == PROFILE_DECLARED:
        if "declared_margins" not in request:
            _refuse("CHAMP_MANQUANT", "declared_margins requis pour ce profil")
        zones = _zones_from_margins(request["declared_margins"])
        provisional = False
    else:
        if "declared_margins" in request:
            _refuse(
                "CHAMP_INCONNU",
                "declared_margins interdit avec un profil prédéfini",
            )
        zones = PROFILES[profile]
        provisional = True

    raw_elements = request["elements"]
    if not isinstance(raw_elements, list):
        _refuse("TYPE_INVALIDE", "elements : liste attendue")
    if not raw_elements:
        _refuse("AUCUN_ELEMENT", "QC sans élément : refusé, pas un succès vide")
    if len(raw_elements) > MAX_ELEMENTS:
        _refuse("TROP_ELEMENTS", f"max {MAX_ELEMENTS}, reçu {len(raw_elements)}")

    elements = []
    seen_ids, seen_boxes = set(), set()
    for index, raw in enumerate(raw_elements):
        where = f"elements[{index}]"
        if not isinstance(raw, dict):
            _refuse("TYPE_INVALIDE", f"{where} : objet attendu")
        missing = _check_keys(raw, _ELEMENT_KEYS, where)
        if missing:
            _refuse("CHAMP_MANQUANT", f"{where} : {sorted(missing)}")
        eid = raw["id"]
        if (not isinstance(eid, str) or not (1 <= len(eid) <= MAX_ID_LEN)
                or not _ID_RE.match(eid)):
            _refuse("ID_INVALIDE", f"{where}.id : {eid!r}")
        if eid in seen_ids:
            _refuse("ID_DUPLIQUE", eid)
        seen_ids.add(eid)
        if raw["role"] not in ROLES:
            _refuse("ROLE_INCONNU", f"{where}.role : {raw['role']!r}")
        if raw["criticality"] not in CRITICALITIES:
            _refuse("CRITICITE_INCONNUE", f"{where}.criticality")
        box = _parse_box(raw["box"], f"{where}.box")
        if box in seen_boxes:
            _refuse("BOITE_DUPLIQUEE", f"{where}.box identique à une autre")
        seen_boxes.add(box)
        elements.append(
            {"id": eid, "role": raw["role"],
             "criticality": raw["criticality"], "box": box}
        )
    return profile, provisional, zones, elements


# ---------------------------------------------------------------- calculs
def _intersect(a, b):
    x_min, y_min = max(a[0], b[0]), max(a[1], b[1])
    x_max, y_max = min(a[2], b[2]), min(a[3], b[3])
    if x_min >= x_max or y_min >= y_max:
        return None  # contact de bord = aire nulle, pas un recouvrement
    return (x_min, y_min, x_max, y_max)


def _area(rect) -> Fraction:
    return (rect[2] - rect[0]) * (rect[3] - rect[1])


def _union_area(rects) -> Fraction:
    """Aire exacte de l'union par compression de coordonnées."""
    if not rects:
        return Fraction(0)
    xs = sorted({r[0] for r in rects} | {r[2] for r in rects})
    total = Fraction(0)
    for x0, x1 in zip(xs, xs[1:]):
        spans = sorted((r[1], r[3]) for r in rects if r[0] <= x0 and r[2] >= x1)
        covered_y, cur_start, cur_end = Fraction(0), None, None
        for y0, y1 in spans:
            if cur_start is None:
                cur_start, cur_end = y0, y1
            elif y0 <= cur_end:
                cur_end = max(cur_end, y1)
            else:
                covered_y += cur_end - cur_start
                cur_start, cur_end = y0, y1
        if cur_start is not None:
            covered_y += cur_end - cur_start
        total += (x1 - x0) * covered_y
    return total


def _fmt(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _element_verdict(criticality: str, share: Fraction) -> str:
    if share == 0:
        return "conforme"
    if criticality == "critique":
        return "non_conforme"
    if criticality == "important":
        return "non_conforme" if share > SEUIL_IMPORTANT else "avertissement"
    return "avertissement" if share > SEUIL_DECORATIF else "conforme"


def evaluate_safe_zones(request) -> dict:
    """Évalue la demande et rend une proposition de revue, jamais appliquée.

    Ne mute pas ``request`` ; déterministe et idempotent : même entrée,
    même sortie, aucun état conservé.
    """
    profile, provisional, zones, elements = _parse_request(request)

    warnings = []
    if provisional:
        warnings.append({
            "code": "PROFIL_PROVISOIRE_NON_OFFICIEL",
            "element": None,
            "detail": "zones provisoires du prototype, à revalider contre "
                      "la documentation officielle de la plateforme",
        })
    else:
        warnings.append({
            "code": "MARGES_DECLAREES_NON_VERIFIEES",
            "element": None,
            "detail": "marges déclarées par l'appelant, non vérifiées",
        })

    summaries, findings = [], []
    for element in elements:
        box, box_area = element["box"], _area(element["box"])
        hits, rects = [], []
        for name, *zone in zones:
            inter = _intersect(box, tuple(zone))
            if inter is not None:
                rects.append(inter)
                hits.append((name, _area(inter)))
        covered = _union_area(rects)  # zones qui se chevauchent comptées 1 fois
        share = covered / box_area
        verdict = _element_verdict(element["criticality"], share)
        summaries.append({
            "id": element["id"],
            "role": element["role"],
            "criticality": element["criticality"],
            "box": {k: _fmt(v) for k, v in
                    zip(("x_min", "y_min", "x_max", "y_max"), box)},
            "aire": _fmt(box_area),
            "aire_recouverte": _fmt(covered),
            "part_recouverte": _fmt(share),
            "zones_touchees": [name for name, _ in hits],
            "verdict": verdict,
        })
        for name, area in hits:
            findings.append({
                "element": element["id"],
                "zone": name,
                "aire_intersection": _fmt(area),
                "part_element": _fmt(area / box_area),
                "_sort": (area / box_area, element["id"], name),
            })
        if verdict == "avertissement":
            warnings.append({
                "code": "RECOUVREMENT_TOLERE_A_REVOIR",
                "element": element["id"],
                "detail": f"part recouverte {_fmt(share)} "
                          f"({element['criticality']})",
            })
        elif share > 0 and element["criticality"] == "decoratif":
            warnings.append({
                "code": "DECOR_EN_ZONE_INTERDITE",
                "element": element["id"],
                "detail": f"part recouverte {_fmt(share)}, sous le seuil",
            })
        if share == 0:
            # Contact exact avec un bord de zone : conforme, mais fragile.
            for name, *zone in zones:
                z = tuple(zone)
                touches = (
                    (box[2] == z[0] or box[0] == z[2])
                    and box[1] < z[3] and z[1] < box[3]
                ) or (
                    (box[3] == z[1] or box[1] == z[3])
                    and box[0] < z[2] and z[0] < box[2]
                )
                # Un bord du cadre lui-même n'est pas un contact de zone.
                inner = (z[0] not in (0, 1) or z[2] not in (0, 1)
                         or z[1] not in (0, 1) or z[3] not in (0, 1))
                if touches and inner:
                    warnings.append({
                        "code": "CONTACT_BORD_ZONE",
                        "element": element["id"],
                        "detail": f"bord exactement sur la limite de {name}",
                    })
                    break

    summaries.sort(key=lambda s: s["id"])
    findings.sort(key=lambda f: (-f["_sort"][0], f["_sort"][1], f["_sort"][2]))
    for finding in findings:
        del finding["_sort"]
    findings_total = len(findings)
    findings = findings[:MAX_FINDINGS]

    warnings.sort(key=lambda w: (w["code"], w["element"] or ""))
    warnings_total = len(warnings)
    warnings = warnings[:MAX_WARNINGS]

    verdicts = {s["verdict"] for s in summaries}
    if "non_conforme" in verdicts:
        verdict = "non_conforme"
    elif "avertissement" in verdicts or warnings_total > 1:
        verdict = "conforme_avec_avertissements"
    else:
        verdict = "conforme"

    worst = min(
        summaries,
        key=lambda s: (
            -Fraction(s["part_recouverte"]),
            _CRIT_RANK[s["criticality"]],
            s["id"],
        ),
    )

    return {
        "contract_version": CONTRACT_VERSION,
        "statut": "proposition_de_revue",
        "applique": False,
        "deplacement_automatique": False,
        "action_revue": "relecture_sans_deplacement_automatique",
        "profil": {
            "nom": profile,
            "provisoire": provisional,
            "officiel": False,
            "zones_interdites": [
                {"nom": name, "x_min": _fmt(z[0]), "y_min": _fmt(z[1]),
                 "x_max": _fmt(z[2]), "y_max": _fmt(z[3])}
                for name, *z in zones
            ],
        },
        "verdict": verdict,
        "pire_element": {
            "id": worst["id"],
            "part_recouverte": worst["part_recouverte"],
            "verdict": worst["verdict"],
        },
        "elements": summaries,
        "intersections": findings,
        "avertissements": warnings,
        "troncatures": {
            "intersections_total": findings_total,
            "intersections_tronquees": findings_total > MAX_FINDINGS,
            "avertissements_total": warnings_total,
            "avertissements_tronques": warnings_total > MAX_WARNINGS,
        },
    }

"""Contrat simulé « rapport QA loudness » — logique pure, aucune mesure de fichier.

Contexte : le loudness a été mesuré localement (−13,97 LUFS) mais
``qa_report`` ne mesure rien de façon prouvée pour l'IA (id 553 du
catalogue 1320 rétrogradé « planifié »). Ce prototype définit le
contrat honnête qu'un futur rapport devra respecter, sans prétendre
mesurer quoi que ce soit ici.

Règles fail-closed :
- méthode de mesure déclarée obligatoire, dans un ensemble fermé
  (étiquettes du contrat ; ce module n'implémente ni BS.1770 ni
  EBU R128, il vérifie seulement que la méthode est déclarée) ;
- unités déclarées obligatoires et exactes par grandeur
  (LUFS / dBTP / LU) ; unité absente ou fausse = refus ;
- seuils plateforme = paramètres fournis par l'appelant, AUCUN
  défaut inventé : un seuil requis absent = refus, un seuil
  optionnel à ``None`` = critère « non_evalue », jamais « conforme » ;
- mesure absente (``None``) = rapport honnête ``non_mesure`` /
  ``partiellement_mesure``, JAMAIS ``conforme`` ;
- NaN / Inf / booléen / non-numérique = refus de toute la demande
  (donnée corrompue ≠ mesure absente) ;
- valeurs hors bornes physiques dures = refus (absurde, pas « fort »).

Calculs de référence sur signaux synthétiques
(``reference_measurements``) : RMS non pondéré (pas de pondération K,
pas de gating BS.1770), pic échantillon sans sur-échantillonnage
(sous-estime le true peak inter-échantillon), LRA simplifié par
percentiles de fenêtres 3 s sans gating. La méthode déclarée le dit
explicitement pour qu'aucun consommateur ne confonde ces valeurs
avec une mesure plateforme. Voir docs/catalogue/qa-loudness-sim.md.
"""

from __future__ import annotations

import math

SCHEMA = "yourcut.qa-loudness/1"

# Étiquettes de méthode acceptées. Déclarer une méthode n'affirme pas
# que ce module l'implémente : seul "reference_synthetique" est
# calculé ici, et il n'est PAS comparable tel quel à un LUFS plateforme.
METHODS = frozenset(
    {
        "bs1770-4",
        "ebu_r128",
        "ffmpeg_loudnorm",
        "reference_synthetique",
    }
)

# Grandeur -> unité exacte exigée.
UNITS = {
    "integrated_lufs": "LUFS",
    "momentary_max_lufs": "LUFS",
    "true_peak_dbtp": "dBTP",
    "lra_lu": "LU",
}

# Bornes physiques dures (au-delà : donnée absurde, refus).
HARD_BOUNDS = {
    "integrated_lufs": (-80.0, 10.0),
    "momentary_max_lufs": (-80.0, 10.0),
    "true_peak_dbtp": (-80.0, 12.0),
    "lra_lu": (0.0, 60.0),
}

# Mesures sans lesquelles « conforme » est impossible.
REQUIRED_MEASUREMENTS = ("integrated_lufs", "true_peak_dbtp")

# Seuils requis (aucun défaut) et optionnels (None = non évalué).
REQUIRED_THRESHOLDS = (
    "integrated_target_lufs",
    "integrated_tolerance_lu",
    "true_peak_max_dbtp",
)
OPTIONAL_THRESHOLDS = ("momentary_max_lufs", "lra_max_lu")

THRESHOLD_BOUNDS = {
    "integrated_target_lufs": (-80.0, 10.0),
    "integrated_tolerance_lu": (0.0, 30.0),
    "true_peak_max_dbtp": (-80.0, 12.0),
    "momentary_max_lufs": (-80.0, 10.0),
    "lra_max_lu": (0.0, 60.0),
}

MAX_SAMPLES = 4_800_000  # 100 s à 48 kHz, borne de calcul du prototype
MOMENTARY_WINDOW_S = 0.4
SHORT_TERM_WINDOW_S = 3.0


class LoudnessContractError(ValueError):
    """Refus fail-closed du contrat (donnée invalide ou malhonnête)."""


def _finite_number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LoudnessContractError(f"{field}: nombre attendu, reçu {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        raise LoudnessContractError(f"{field}: NaN/Inf refusé (corrompu ≠ absent)")
    return number


def _validate_measurements(measurements):
    if not isinstance(measurements, dict):
        raise LoudnessContractError("measurements: dict attendu")
    unknown = set(measurements) - set(UNITS) - {"method", "units"}
    if unknown:
        raise LoudnessContractError(f"measurements: champs inconnus {sorted(unknown)}")

    method = measurements.get("method")
    if method not in METHODS:
        raise LoudnessContractError(
            f"method: déclarée et dans {sorted(METHODS)} attendue, reçu {method!r}"
        )

    units = measurements.get("units")
    if not isinstance(units, dict):
        raise LoudnessContractError("units: dict d'unités déclarées attendu")
    for field, unit in UNITS.items():
        if units.get(field) != unit:
            raise LoudnessContractError(
                f"units.{field}: {unit!r} attendu, reçu {units.get(field)!r}"
            )
    extra_units = set(units) - set(UNITS)
    if extra_units:
        raise LoudnessContractError(f"units: champs inconnus {sorted(extra_units)}")

    values = {}
    for field in UNITS:
        raw = measurements.get(field)
        if raw is None:
            values[field] = None  # absent : honnête, pas conforme
            continue
        number = _finite_number(raw, field)
        lo, hi = HARD_BOUNDS[field]
        if not lo <= number <= hi:
            raise LoudnessContractError(
                f"{field}: {number} hors bornes physiques [{lo}, {hi}]"
            )
        values[field] = number
    return method, values


def _validate_thresholds(thresholds):
    if not isinstance(thresholds, dict):
        raise LoudnessContractError("thresholds: dict attendu")
    unknown = set(thresholds) - set(REQUIRED_THRESHOLDS) - set(OPTIONAL_THRESHOLDS) - {"platform"}
    if unknown:
        raise LoudnessContractError(f"thresholds: champs inconnus {sorted(unknown)}")

    platform = thresholds.get("platform")
    if not isinstance(platform, str) or not platform.strip():
        raise LoudnessContractError(
            "thresholds.platform: étiquette non vide attendue "
            "(les seuils sont des paramètres, pas une vérité du module)"
        )

    values = {"platform": platform}
    for field in REQUIRED_THRESHOLDS:
        if thresholds.get(field) is None:
            raise LoudnessContractError(
                f"thresholds.{field}: requis, aucun défaut inventé par le contrat"
            )
        number = _finite_number(thresholds[field], f"thresholds.{field}")
        lo, hi = THRESHOLD_BOUNDS[field]
        if not lo <= number <= hi:
            raise LoudnessContractError(f"thresholds.{field}: {number} hors [{lo}, {hi}]")
        values[field] = number
    for field in OPTIONAL_THRESHOLDS:
        raw = thresholds.get(field)
        if raw is None:
            values[field] = None
            continue
        number = _finite_number(raw, f"thresholds.{field}")
        lo, hi = THRESHOLD_BOUNDS[field]
        if not lo <= number <= hi:
            raise LoudnessContractError(f"thresholds.{field}: {number} hors [{lo}, {hi}]")
        values[field] = number
    return values


def _check(criterion, measured, unit, result, detail):
    return {
        "criterion": criterion,
        "measured": measured,
        "unit": unit,
        "result": result,  # "conforme" | "non_conforme" | "non_mesure" | "non_evalue"
        "detail": detail,
    }


def build_report(measurements, thresholds):
    """Rapport QA loudness honnête à partir de mesures déclarées.

    Ne mesure rien : juge des valeurs fournies contre des seuils
    fournis. Statuts : ``conforme`` (toutes les mesures requises
    présentes et dans les seuils), ``non_conforme``,
    ``partiellement_mesure`` (au moins une requise absente),
    ``non_mesure`` (aucune mesure). Un critère dont le seuil
    optionnel est ``None`` est ``non_evalue``, jamais conforme.
    """
    method, values = _validate_measurements(measurements)
    limits = _validate_thresholds(thresholds)

    checks = []

    integrated = values["integrated_lufs"]
    if integrated is None:
        checks.append(_check("integrated", None, "LUFS", "non_mesure",
                             "LUFS intégré absent : conformité impossible à affirmer"))
    else:
        delta = integrated - limits["integrated_target_lufs"]
        ok = abs(delta) <= limits["integrated_tolerance_lu"]
        checks.append(_check(
            "integrated", integrated, "LUFS",
            "conforme" if ok else "non_conforme",
            f"écart {delta:+.2f} LU vs cible {limits['integrated_target_lufs']} "
            f"± {limits['integrated_tolerance_lu']} (paramètres appelant)",
        ))

    true_peak = values["true_peak_dbtp"]
    if true_peak is None:
        checks.append(_check("true_peak", None, "dBTP", "non_mesure",
                             "true peak absent : conformité impossible à affirmer"))
    else:
        ok = true_peak <= limits["true_peak_max_dbtp"]
        checks.append(_check(
            "true_peak", true_peak, "dBTP",
            "conforme" if ok else "non_conforme",
            f"max {limits['true_peak_max_dbtp']} dBTP (paramètre appelant)",
        ))

    for criterion, field, limit_field in (
        ("momentary_max", "momentary_max_lufs", "momentary_max_lufs"),
        ("lra", "lra_lu", "lra_max_lu"),
    ):
        measured = values[field]
        limit = limits[limit_field]
        if limit is None:
            checks.append(_check(criterion, measured, UNITS[field], "non_evalue",
                                 "aucun seuil fourni : critère non évalué, pas conforme"))
        elif measured is None:
            checks.append(_check(criterion, None, UNITS[field], "non_mesure",
                                 "seuil fourni mais mesure absente"))
        else:
            ok = measured <= limit
            checks.append(_check(
                criterion, measured, UNITS[field],
                "conforme" if ok else "non_conforme",
                f"max {limit} {UNITS[field]} (paramètre appelant)",
            ))

    missing_required = [f for f in REQUIRED_MEASUREMENTS if values[f] is None]
    # Un critère optionnel évalué (seuil fourni) mais non mesuré bloque
    # aussi « conforme » : on ne peut pas affirmer ce qu'on n'a pas mesuré.
    blocking_missing = [c["criterion"] for c in checks if c["result"] == "non_mesure"]
    any_measured = any(v is not None for v in values.values())
    any_fail = any(c["result"] == "non_conforme" for c in checks)

    if not any_measured:
        status = "non_mesure"
    elif any_fail:
        # Un échec mesuré est prouvé : il domine, même si une autre
        # mesure manque (missing_required reste listé dans le rapport).
        status = "non_conforme"
    elif blocking_missing:
        status = "partiellement_mesure"
    else:
        status = "conforme"

    suggested_gain = None
    projected_true_peak = None
    gain_would_clip = None
    if integrated is not None:
        suggested_gain = round(limits["integrated_target_lufs"] - integrated, 2)
        if true_peak is not None:
            projected_true_peak = round(true_peak + suggested_gain, 2)
            gain_would_clip = projected_true_peak > limits["true_peak_max_dbtp"]

    return {
        "schema": SCHEMA,
        "status": status,
        "method": method,
        "platform": limits["platform"],
        "measurements": dict(values),
        "units": dict(UNITS),
        "thresholds": {k: v for k, v in limits.items() if k != "platform"},
        "checks": checks,
        "missing_required": missing_required,
        "suggested_gain_db": suggested_gain,
        "projected_true_peak_dbtp": projected_true_peak,
        "gain_would_exceed_true_peak": gain_would_clip,
    }


def assert_report_honest(report):
    """Refuse un rapport qui présente l'absent/corrompu comme conforme.

    Re-vérifie la cohérence interne d'un rapport (par ex. reçu d'un
    autre outil) : statut ``conforme`` exige mesures requises
    présentes, finies, et aucun critère ``non_conforme``/``non_mesure``.
    Lève ``LoudnessContractError`` sinon ; retourne le rapport si honnête.
    """
    if not isinstance(report, dict):
        raise LoudnessContractError("report: dict attendu")
    if report.get("schema") != SCHEMA:
        raise LoudnessContractError(f"report.schema: {SCHEMA!r} attendu")
    status = report.get("status")
    if status not in {"conforme", "non_conforme", "partiellement_mesure", "non_mesure"}:
        raise LoudnessContractError(f"report.status: inconnu {status!r}")
    if report.get("method") not in METHODS:
        raise LoudnessContractError("report.method: méthode déclarée valide attendue")

    measurements = report.get("measurements")
    if not isinstance(measurements, dict):
        raise LoudnessContractError("report.measurements: dict attendu")
    for field in UNITS:
        raw = measurements.get(field)
        if raw is not None:
            _finite_number(raw, f"report.measurements.{field}")  # NaN/Inf = refus

    checks = report.get("checks")
    if not isinstance(checks, list) or not checks:
        raise LoudnessContractError("report.checks: liste non vide attendue")
    for check in checks:
        if not isinstance(check, dict) or check.get("result") not in {
            "conforme", "non_conforme", "non_mesure", "non_evalue"
        }:
            raise LoudnessContractError(f"report.checks: résultat invalide {check!r}")
        if check.get("result") == "conforme" and check.get("measured") is None:
            raise LoudnessContractError(
                f"critère {check.get('criterion')!r} « conforme » sans mesure : refus"
            )

    if status == "conforme":
        for field in REQUIRED_MEASUREMENTS:
            if measurements.get(field) is None:
                raise LoudnessContractError(
                    f"statut conforme mais {field} absent : refus"
                )
        bad = [c["criterion"] for c in checks
               if c["result"] in {"non_conforme", "non_mesure"}]
        if bad:
            raise LoudnessContractError(
                f"statut conforme mais critères {bad} non conformes/non mesurés : refus"
            )
    if status == "non_mesure" and any(
        measurements.get(f) is not None for f in UNITS
    ):
        raise LoudnessContractError("statut non_mesure mais des mesures existent : refus")
    return report


def _window_loudness_db(samples):
    mean_square = sum(s * s for s in samples) / len(samples)
    if mean_square == 0.0:
        return None  # silence : −inf, représenté honnêtement par None
    return 10.0 * math.log10(mean_square)


def _percentile(sorted_values, pct):
    if not sorted_values:
        return None
    rank = (len(sorted_values) - 1) * pct / 100.0
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_values[int(rank)]
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (rank - low)


def reference_measurements(samples, sample_rate):
    """Mesures de référence sur signal synthétique mono (logique pure).

    RMS non pondéré en dBFS (étiqueté LUFS par le contrat, méthode
    ``reference_synthetique`` déclarée : PAS de pondération K ni de
    gating, donc pas comparable tel quel à un LUFS plateforme),
    momentané = max des fenêtres 400 ms, pic = pic échantillon sans
    sur-échantillonnage (sous-estime le true peak), LRA = écart
    percentiles 95−10 des fenêtres 3 s non chevauchantes (``None``
    si moins de 2 fenêtres pleines, soit < 6 s).
    Silence = ``None`` partout (jamais un faux nombre fini).
    """
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
        raise LoudnessContractError("sample_rate: entier attendu")
    if not 1_000 <= sample_rate <= 384_000:
        raise LoudnessContractError(f"sample_rate: {sample_rate} hors [1000, 384000]")
    if not isinstance(samples, (list, tuple)):
        raise LoudnessContractError("samples: liste/tuple de flottants attendu")
    if len(samples) == 0:
        raise LoudnessContractError("samples: signal vide refusé (rien à mesurer)")
    if len(samples) > MAX_SAMPLES:
        raise LoudnessContractError(f"samples: {len(samples)} > plafond {MAX_SAMPLES}")

    clean = []
    for i, raw in enumerate(samples):
        value = _finite_number(raw, f"samples[{i}]")
        if not -1.0 <= value <= 1.0:
            raise LoudnessContractError(
                f"samples[{i}]: {value} hors [-1, 1] (signal synthétique normalisé attendu)"
            )
        clean.append(value)

    integrated = _window_loudness_db(clean)

    momentary = None
    window = max(1, round(MOMENTARY_WINDOW_S * sample_rate))
    for start in range(0, len(clean), window):
        level = _window_loudness_db(clean[start:start + window])
        if level is not None and (momentary is None or level > momentary):
            momentary = level

    peak = max(abs(s) for s in clean)
    true_peak = 20.0 * math.log10(peak) if peak > 0.0 else None

    lra = None
    st_window = round(SHORT_TERM_WINDOW_S * sample_rate)
    if len(clean) >= st_window:
        levels = []
        for start in range(0, len(clean) - st_window + 1, st_window):
            level = _window_loudness_db(clean[start:start + st_window])
            if level is not None:
                levels.append(level)
        if len(levels) >= 2:
            levels.sort()
            lra = _percentile(levels, 95) - _percentile(levels, 10)

    def rounded(v):
        return None if v is None else round(v, 2)

    return {
        "method": "reference_synthetique",
        "units": dict(UNITS),
        "integrated_lufs": rounded(integrated),
        "momentary_max_lufs": rounded(momentary),
        "true_peak_dbtp": rounded(true_peak),
        "lra_lu": rounded(lra),
    }

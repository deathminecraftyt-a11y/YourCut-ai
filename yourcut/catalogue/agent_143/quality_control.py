"""Agent 143 — contrôle qualité (1250-1258), logique pure fermée.

S'appuie sur le rapport de ``yourcut.qa.analyze`` (checks code/severity)
sans l'exécuter : classement par gravité, suggestions fermées, plan de
corrections réversibles, comparaison à une référence, gates pré/post
export, validation humaine des corrections importantes.

Sécurité (vibe-coding-security-audit) : rapport exportable expurgé
(chemins absolus, secrets), aucun code libre, fail-closed sur entrée
inconnue, jamais d'auto-approbation. Design premium : feedback clair
en français, annulation (snapshot) avant toute correction, pire moment
(fail) bloquant et expliqué, jamais de correction silencieuse.
"""
from __future__ import annotations

import copy
import math
import re

SEVERITY_RANK = {"fail": 0, "warn": 1, "ok": 2}
# code fermé -> (suggestion_fr, correction, importante)
# correction: None = manuelle ; sinon type fermé réversible via snapshot.
SUGGESTIONS = {
    "duration_mismatch": ("Vérifier les points d'entrée/sortie et la durée demandée.", None, True),
    "resolution_mismatch": ("Réexporter à la résolution du preset.", "reexport", True),
    "fps_mismatch": ("Réexporter au fps de la séquence/preset.", "reexport", True),
    "codec_mismatch": ("Réexporter avec le codec du preset.", "reexport", True),
    "audio_missing": ("Ajouter la piste audio attendue.", None, True),
    "audio_format": ("Rééchantillonner l'audio au format du preset.", "audio_resample", False),
    "decode_error": ("Fichier corrompu : réexporter depuis la timeline.", "reexport", True),
    "unreadable": ("Fichier illisible : vérifier le rendu puis réexporter.", None, True),
    "black_interval": ("Supprimer ou déclarer le plan noir intentionnel.", "trim_interval", True),
    "freeze_interval": ("Vérifier le plan gelé ou le déclarer intentionnel.", None, False),
    "silence": ("Vérifier la piste audio ou déclarer le silence intentionnel.", None, False),
    "leading_silence": ("Couper le silence initial.", "trim_interval", False),
    "loudness_off_target": ("Appliquer le gain suggéré (dB) puis re-mesurer.", "gain_db", False),
    "true_peak": ("Baisser le gain pour repasser sous le plafond true peak.", "gain_db", False),
    "clipping": ("Baisser le gain : écrêtage détecté.", "gain_db", True),
}
MAX_AUTO_GAIN_DB = 6.0  # au-delà : correction importante, humain requis
_SECRET_RE = re.compile(r"(?i)(token|secret|password|api[_-]?key|bearer)\s*[:=]?\s*\S+")
_ABS_PATH_RE = re.compile(r"(?:/[\w.\-]+)+/?|[A-Za-z]:\\(?:[\w.\-]+\\)*")


def _checks(report):
    if not isinstance(report, dict) or not isinstance(report.get("checks"), list):
        raise ValueError("rapport QA invalide: checks[] requis")
    out = []
    for c in report["checks"]:
        if not isinstance(c, dict) or c.get("severity") not in SEVERITY_RANK \
                or not isinstance(c.get("code"), str):
            raise ValueError("check invalide (code/severity fermés requis)")
        out.append(c)
    return out


def rank_anomalies(report):
    """1252 — anomalies triées fail>warn>ok, ordre stable à gravité égale."""
    ranked = sorted(enumerate(_checks(report)),
                    key=lambda p: (SEVERITY_RANK[p[1]["severity"]], p[0]))
    return [dict(c, rank=i + 1) for i, (_, c) in enumerate(ranked)]


def duration_error(report, expected_s, warn_s=0.1, fail_s=0.5):
    """1250 — miroir des seuils analyze.py:141-148, entrée validée."""
    for v, name in ((expected_s, "expected_s"), (warn_s, "warn_s"), (fail_s, "fail_s")):
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v) or v < 0:
            raise ValueError(f"{name} invalide")
    if warn_s > fail_s:
        raise ValueError("warn_s > fail_s")
    probe = report.get("probe") if isinstance(report, dict) else None
    actual = probe.get("duration_s") if isinstance(probe, dict) else None
    if isinstance(actual, bool) or not isinstance(actual, (int, float)) \
            or not math.isfinite(actual):
        return {"code": "duration_unknown", "severity": "fail",
                "detail_fr": "Durée réelle inconnue (probe absent)."}
    diff = abs(actual - expected_s)
    sev = "fail" if diff > fail_s else "warn" if diff > warn_s else "ok"
    return {"code": "duration_mismatch" if sev != "ok" else "duration_ok",
            "severity": sev, "actual_s": round(actual, 3),
            "expected_s": expected_s, "diff_s": round(diff, 3)}


def suggest_corrections(report):
    """1253 — suggestions fermées par code ; code inconnu = manuel, jamais inventé."""
    out = []
    for c in rank_anomalies(report):
        if c["severity"] == "ok":
            continue
        sug = SUGGESTIONS.get(c["code"])
        if sug is None:
            out.append({"code": c["code"], "severity": c["severity"],
                        "suggestion_fr": "Anomalie inconnue : revue manuelle requise.",
                        "correction": None, "important": True})
        else:
            out.append({"code": c["code"], "severity": c["severity"],
                        "suggestion_fr": sug[0], "correction": sug[1],
                        "important": sug[2] or c["severity"] == "fail"})
    return out


def correction_plan(report, *, snapshot_id, approved_by=None, actor=None):
    """1254+1258 — plan réversible ; rien n'est appliqué ici.

    Chaque correction exige un snapshot (annulation). Une correction
    importante (fail, trim/reexport, gain > 6 dB, code inconnu) exige
    une validation humaine distincte de l'acteur — jamais d'auto-approbation.
    """
    if not isinstance(snapshot_id, str) or not snapshot_id.strip():
        raise ValueError("snapshot_id requis: correction réversible seulement")
    gain = None
    loud = report.get("loudness") if isinstance(report, dict) else None
    if isinstance(loud, dict) and isinstance(loud.get("suggested_gain_db"), (int, float)) \
            and not isinstance(loud.get("suggested_gain_db"), bool) \
            and math.isfinite(loud["suggested_gain_db"]):
        gain = float(loud["suggested_gain_db"])
    steps, blocked = [], []
    for s in suggest_corrections(report):
        important = s["important"] or (
            s["correction"] == "gain_db" and (gain is None or abs(gain) > MAX_AUTO_GAIN_DB))
        step = {**s, "important": important, "snapshot_id": snapshot_id,
                "reversible": True, "applied": False}
        if s["correction"] is None and not important:
            step["state"] = "manual"
        elif important and not (approved_by and actor and approved_by != actor):
            step["state"] = "awaiting_human_validation"
            blocked.append(s["code"])
        else:
            step["state"] = "ready"
            if s["correction"] == "gain_db":
                step["gain_db"] = round(gain, 2)
        steps.append(step)
    return {"steps": steps, "blocked_codes": blocked,
            "human_validation_required": bool(blocked),
            "undo": {"snapshot_id": snapshot_id, "label_fr": "Annuler les corrections"}}


def compare_reference(report, reference, tolerances=None):
    """1255 — comparaison fermée probe/loudness vs référence, tolérances bornées."""
    tol = {"duration_s": 0.5, "integrated_lufs": 1.0, "true_peak_dbtp": 0.5}
    if tolerances is not None:
        if not isinstance(tolerances, dict) or set(tolerances) - set(tol):
            raise ValueError("tolérances: clés fermées duration_s/integrated_lufs/true_peak_dbtp")
        for k, v in tolerances.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) \
                    or not math.isfinite(v) or not (0 <= v <= 60):
                raise ValueError(f"tolérance {k} hors bornes")
            tol[k] = float(v)
    if not isinstance(reference, dict):
        raise ValueError("référence invalide")
    cur_p = report.get("probe") or {} if isinstance(report, dict) else {}
    ref_p = reference.get("probe") or {}
    cur_l = report.get("loudness") or {} if isinstance(report, dict) else {}
    ref_l = reference.get("loudness") or {}
    diffs = []
    for field, cur, ref in (("width", cur_p.get("width"), ref_p.get("width")),
                            ("height", cur_p.get("height"), ref_p.get("height")),
                            ("fps", cur_p.get("fps"), ref_p.get("fps")),
                            ("vcodec", cur_p.get("vcodec"), ref_p.get("vcodec")),
                            ("acodec", cur_p.get("acodec"), ref_p.get("acodec"))):
        if ref is not None and cur != ref:
            diffs.append({"field": field, "current": cur, "reference": ref,
                          "severity": "fail"})
    for field, cur, ref in (("duration_s", cur_p.get("duration_s"), ref_p.get("duration_s")),
                            ("integrated_lufs", cur_l.get("integrated_lufs"), ref_l.get("integrated_lufs")),
                            ("true_peak_dbtp", cur_l.get("true_peak_dbtp"), ref_l.get("true_peak_dbtp"))):
        if ref is None:
            continue
        if isinstance(cur, bool) or not isinstance(cur, (int, float)) or not math.isfinite(cur):
            diffs.append({"field": field, "current": None, "reference": ref,
                          "severity": "fail"})
        elif abs(cur - ref) > tol[field]:
            diffs.append({"field": field, "current": cur, "reference": ref,
                          "diff": round(cur - ref, 3), "severity": "warn"})
    return {"match": not diffs, "diffs": diffs,
            "reference_sha256": reference.get("file_sha256")}


def export_gate(report, phase):
    """1256/1257 — gate pré/post export : fail bloque, warn exige acquittement."""
    if phase not in ("pre_export", "post_export"):
        raise ValueError("phase fermée: pre_export|post_export")
    ranked = rank_anomalies(report)
    fails = [c["code"] for c in ranked if c["severity"] == "fail"]
    warns = [c["code"] for c in ranked if c["severity"] == "warn"]
    if fails:
        return {"phase": phase, "decision": "blocked", "fail_codes": fails,
                "warn_codes": warns,
                "message_fr": "Export bloqué : corriger les anomalies critiques."}
    if warns:
        return {"phase": phase, "decision": "ack_required", "fail_codes": [],
                "warn_codes": warns,
                "message_fr": "Avertissements : acquittement humain requis avant de continuer."}
    return {"phase": phase, "decision": "pass", "fail_codes": [], "warn_codes": [],
            "message_fr": "Contrôle qualité passé."}


def exportable_report(report):
    """1251 — copie JSON expurgée : ni chemin absolu ni secret, unverified conservé."""
    _checks(report)
    clean = copy.deepcopy(report)

    def scrub(v):
        if isinstance(v, str):
            v = _SECRET_RE.sub("[expurgé]", v)
            return _ABS_PATH_RE.sub("[chemin]", v)
        if isinstance(v, list):
            return [scrub(x) for x in v]
        if isinstance(v, dict):
            return {k: scrub(x) for k, x in v.items()
                    if k not in ("path", "render_path", "file_path")}
        return v

    clean = scrub(clean)
    clean["anomalies_ranked"] = rank_anomalies(clean)
    clean["suggestions"] = suggest_corrections(clean)
    clean.setdefault("unverified", ["Visionnage complet", "Rendu sur l'appareil de Nlox"])
    return clean

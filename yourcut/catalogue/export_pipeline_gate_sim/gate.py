"""Prototype pur « gate pipeline export unique » — simulation.

Une seule porte, dans un ordre imposé, avant tout encodage (qui n'a
jamais lieu ici) :

1. **route** — jugée par le validateur existant
   ``export_route_sim.validate_route`` (réutilisé, pas dupliqué) ;
2. **FFmpeg déclaré** — l'appelant déclare ``declared_present``
   vrai/faux et, si vrai, une version déclarée. Rien n'est sondé :
   aucun processus, aucun binaire cherché sur le disque. Déclaré
   absent = bloqué, sans repli inventé ;
3. **licences** — encodeur, licence du binaire, notices/sources ;
   ``--enable-nonfree`` (toute variante) toujours refusé, y compris
   si FFmpeg est déclaré absent (l'absence ne masque pas un build
   non redistribuable) ;
4. **qualité CRF/CQP** — décision id 856 **marquée, non tranchée** :
   le mode doit être déclaré explicitement par l'appelant (aucun
   défaut), et chaque rapport porte le marqueur
   ``product_decision_pending_id856`` ;
5. **job** — créé seulement si 1–4 passent, un seul job actif
   (pipeline unique) ;
6. **aperçu** — requis, lié à l'empreinte du job ;
7. **approbation** — requise après l'aperçu, liée au job, à
   l'aperçu courant et à la même empreinte. Seulement alors :
   ``ready_simulated_not_encoded``.

Logique pure : aucune E/S, aucun processus, aucune commande
construite, aucun encodage, aucun branchement produit/MCP. Les
entrées hostiles (clés libres type chemin/commande, types ambigus,
valeurs non hachables) donnent un refus typé, jamais une exception.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from yourcut.catalogue.export_route_sim import validate_route

# Étapes, dans l'ordre imposé de la porte.
STAGES = ("route", "ffmpeg_declared", "licences", "quality_decision",
          "job", "preview", "approval")
PASS, BLOCKED, PENDING = "pass", "blocked", "pending"

PREVIEW_KINDS = ("poster_frame", "thumbnail_strip", "proxy_clip")
QUALITY_DECISION_ID = "856"  # CRF vs CQP : marqué, jamais tranché ici

_REQUEST_KEYS = frozenset({"project_id", "sequence_id", "output_label",
                           "route", "ffmpeg"})
_FFMPEG_KEYS = frozenset({"declared_present", "declared_version", "build"})
_PREVIEW_KEYS = frozenset({"job_id", "preview_id", "preview_kind",
                           "fingerprint"})
_APPROVAL_KEYS = frozenset({"job_id", "approver_id", "preview_id",
                            "fingerprint"})
_JOB_REF_KEYS = frozenset({"job_id"})
# Chemins/commandes libres : refusés comme toute clé inconnue, nommés ici.
_FORBIDDEN_KEYS = frozenset({
    "path", "output_path", "command", "ffmpeg_args", "ffmpeg_path",
    "filter", "filter_complex",
})
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
# Version déclarée bornée : chiffres et suffixe simple, jamais une
# chaîne libre (rien qui ressemble à un chemin ou une commande).
_VERSION_RE = re.compile(r"^[0-9]+(\.[0-9]+){1,3}([.-][A-Za-z0-9.-]+)?$")

# Classement des raisons du validateur de routes par étape de la porte.
_LICENCE_PREFIXES = (
    "ffmpeg_nonfree_forbidden", "build_", "encoders_available_invalid",
    "encoder_not_in_build", "encoder_flag_missing",
    "gpl_encoder_without_enable_gpl", "licence_notices_missing",
    "gpl_sources_not_offered", "version3_without_gpl_not_modelled",
)
_QUALITY_PREFIXES = (
    "bitrate_mode_undecided_or_unknown", "crf_and_qp_both_set",
    "quality_out_of_bounds", "prores_quality_mode_unsupported",
    "missing_key:bitrate_mode", "missing_key:crf", "missing_key:qp",
)

# Build vide pour juger route+qualité quand aucun descripteur n'est
# fourni : ses raisons licence/encodeur sont filtrées et remplacées
# par le motif explicite d'absence (jamais un build de référence qui
# prétendrait les encodeurs présents).
_EMPTY_BUILD = {"build_flags": [], "encoders_available": [],
                "licence_notices_present": False,
                "corresponding_sources_offered": False}


@dataclass(frozen=True)
class Stage:
    name: str
    status: str            # pass | blocked | pending
    reasons: tuple = ()    # codes stables, vide si pass/pending simple


@dataclass(frozen=True)
class GateReport:
    status: str            # blocked | eligible_for_job | awaiting_preview
                           # | awaiting_approval | ready_simulated_not_encoded
                           # | cancelled | closed | idle
    ok_to_create_job: bool
    ready: bool            # vrai seulement après job+aperçu+approbation
    reasons: tuple         # motifs bloquants/refus, vide si tout passe
    warnings: tuple        # marqueurs non bloquants (id 856, brevets…)
    stages: tuple          # Stage, dans l'ordre STAGES
    quality_decision: dict  # marqueur id 856, présent dans tout rapport
    fingerprint: str | None
    job_id: str | None
    video_encoder: str | None
    encoder_licence: str | None
    binary_licence: str | None
    patent_review_required: bool
    size_estimate_bytes: tuple | None  # intervalle du validateur, ou None


def _key_reasons(mapping, allowed, prefix):
    reasons = []
    for key in sorted(set(mapping) - allowed, key=repr):
        tag = "forbidden_key" if key in _FORBIDDEN_KEYS else "unknown_key"
        reasons.append(f"{prefix}{tag}:{key}")
    for key in sorted(allowed - set(mapping)):
        reasons.append(f"{prefix}missing_key:{key}")
    return reasons


def _is_slug(v) -> bool:
    return isinstance(v, str) and bool(_SLUG_RE.match(v))


def _quality_marker(route) -> dict:
    """Marqueur id 856 : toujours présent, ne choisit jamais un mode."""
    mode = value = None
    codec = None
    if isinstance(route, dict):
        codec = route.get("video_codec")
        if route.get("bitrate_mode") in ("crf", "cqp"):
            mode = route["bitrate_mode"]
            raw = route.get("crf" if mode == "crf" else "qp")
            if isinstance(raw, int) and not isinstance(raw, bool):
                value = raw
    if codec == "prores422hq" and mode is None:
        declared = "not_applicable_prores_profile_fixed"
    elif mode is None:
        declared = "undecided_no_default"
    elif value is None or not 0 <= value <= 51:
        declared = f"caller_declared_{mode}_invalid_value"
    else:
        declared = f"caller_declared_{mode}"
    return {"decision_id": QUALITY_DECISION_ID, "mode": mode,
            "value": value, "declared": declared,
            "status": "product_decision_pending_id856"}


def _canonical(value):
    """Forme canonique pour l'empreinte : 60 ≡ 60.0, listes triées."""
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        items = [_canonical(v) for v in value]
        if all(isinstance(v, str) for v in items):
            items.sort()
        return items
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _fingerprint(request) -> str:
    payload = json.dumps(_canonical(request), sort_keys=True,
                         separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def evaluate(request) -> GateReport:
    """Juge les étapes 1–4 sans créer de job. ``ready`` reste faux :
    job, aperçu et approbation sont encore requis."""
    route_reasons: list[str] = []
    ffmpeg_reasons: list[str] = []
    licence_reasons: list[str] = []
    quality_reasons: list[str] = []

    if not isinstance(request, dict):
        stages = tuple(Stage(name, BLOCKED if name == "route" else PENDING,
                             ("request_not_a_mapping",) if name == "route"
                             else ())
                       for name in STAGES)
        return GateReport("blocked", False, False,
                          ("request_not_a_mapping",), (), stages,
                          _quality_marker(None), None, None, None, None,
                          None, False, None)

    route_reasons += _key_reasons(request, _REQUEST_KEYS, "")
    for key in ("project_id", "sequence_id", "output_label"):
        if key in request and not _is_slug(request[key]):
            route_reasons.append(f"invalid_slug:{key}")
    route = request.get("route")
    if "route" in request and not isinstance(route, dict):
        route_reasons.append("route_not_a_mapping")

    ffmpeg = request.get("ffmpeg")
    present = version = build = None
    build_supplied = False
    if "ffmpeg" in request:
        if not isinstance(ffmpeg, dict):
            ffmpeg_reasons.append("ffmpeg_not_a_mapping")
        else:
            ffmpeg_reasons += _key_reasons(ffmpeg, _FFMPEG_KEYS, "ffmpeg:")
            present = ffmpeg.get("declared_present")
            version = ffmpeg.get("declared_version")
            build = ffmpeg.get("build")
            build_supplied = build is not None
            if not isinstance(present, bool):
                ffmpeg_reasons.append("ffmpeg_declared_present_not_bool")
                present = None
            elif present:
                if not (isinstance(version, str)
                        and len(version) <= 32
                        and _VERSION_RE.match(version)):
                    ffmpeg_reasons.append(
                        "ffmpeg_declared_version_invalid_or_missing")
                if not build_supplied:
                    ffmpeg_reasons.append(
                        "ffmpeg_build_descriptor_missing_declared_present")
            else:
                ffmpeg_reasons.append(
                    "ffmpeg_declared_absent_no_fallback")
                if version is not None:
                    ffmpeg_reasons.append(
                        "ffmpeg_version_declared_but_absent")

    # Route + licences + qualité : délégués au validateur existant.
    verdict = validate_route(route, build if build_supplied
                             else dict(_EMPTY_BUILD))
    for reason in verdict.reasons:
        if reason.startswith(_LICENCE_PREFIXES):
            if build_supplied:
                licence_reasons.append(reason)
            # Sans descripteur, les raisons du build vide sont
            # remplacées ci-dessous par le motif d'absence explicite.
        elif reason.startswith(_QUALITY_PREFIXES):
            quality_reasons.append(reason)
        else:
            route_reasons.append(f"route:{reason}")
    if not build_supplied:
        licence_reasons.append(
            "licences_unverifiable_no_build_descriptor")
    elif present is False:
        # Build décrit mais binaire déclaré absent : les raisons
        # licence du descripteur (dont nonfree) restent visibles,
        # et la conformité sur place reste non vérifiable.
        licence_reasons.append("licences_unverifiable_ffmpeg_absent")

    marker = _quality_marker(route)
    warnings = [f"quality_decision_id856_pending:{marker['declared']}"]
    if verdict.patent_review_required:
        warnings.append("patent_review_required_not_covered_by_licence")

    def stage(name, reasons):
        return Stage(name, BLOCKED if reasons else PASS, tuple(reasons))

    stages = (
        stage("route", route_reasons),
        stage("ffmpeg_declared", ffmpeg_reasons),
        stage("licences", licence_reasons),
        stage("quality_decision", quality_reasons),
        Stage("job", PENDING, ("job_not_created",)),
        Stage("preview", PENDING, ("preview_required",)),
        Stage("approval", PENDING, ("approval_required",)),
    )
    reasons = tuple(route_reasons + ffmpeg_reasons + licence_reasons
                    + quality_reasons)
    ok = not reasons
    return GateReport(
        status="eligible_for_job" if ok else "blocked",
        ok_to_create_job=ok, ready=False, reasons=reasons,
        warnings=tuple(warnings), stages=stages, quality_decision=marker,
        fingerprint=_fingerprint(request) if ok else None,
        job_id=None, video_encoder=verdict.video_encoder,
        encoder_licence=verdict.encoder_licence,
        binary_licence=verdict.binary_licence if build_supplied else None,
        patent_review_required=verdict.patent_review_required,
        size_estimate_bytes=verdict.size_estimate_bytes if ok else None)


@dataclass
class _Job:
    job_id: str
    fingerprint: str
    report: GateReport          # rapport d'éligibilité figé à la création
    status: str = "awaiting_preview"
    preview_id: str | None = None
    preview_kind: str | None = None
    approver_id: str | None = None


class ExportPipelineGate:
    """Pipeline unique : un seul job actif à la fois, en mémoire.

    Mono-thread, sans persistance : ni reprise après redémarrage, ni
    verrou, ni encodage. ``ready`` signifie seulement « les sept
    étapes simulées sont satisfaites », jamais « fichier produit ».
    """

    def __init__(self):
        self._job: _Job | None = None
        self._last_status = "idle"

    # -- rapports ----------------------------------------------------
    def _snapshot(self, reasons=(), warnings=()) -> GateReport:
        job = self._job
        if job is None:
            stages = tuple(Stage(name, PENDING) for name in STAGES)
            return GateReport(self._last_status, False, False,
                              tuple(reasons), tuple(warnings), stages,
                              _quality_marker(None), None, None, None,
                              None, None, False, None)
        base = job.report
        job_stage = Stage("job", PASS)
        if job.status == "awaiting_preview":
            preview_stage = Stage("preview", PENDING,
                                  ("preview_required",))
            approval_stage = Stage("approval", PENDING,
                                   ("approval_required",))
        elif job.status == "awaiting_approval":
            preview_stage = Stage("preview", PASS)
            approval_stage = Stage("approval", PENDING,
                                   ("approval_required",))
        else:  # ready_simulated_not_encoded
            preview_stage = Stage("preview", PASS)
            approval_stage = Stage("approval", PASS)
        stages = base.stages[:4] + (job_stage, preview_stage,
                                    approval_stage)
        return GateReport(
            status=job.status, ok_to_create_job=False,
            ready=job.status == "ready_simulated_not_encoded",
            reasons=tuple(reasons),
            warnings=base.warnings + tuple(warnings), stages=stages,
            quality_decision=dict(base.quality_decision),
            fingerprint=job.fingerprint, job_id=job.job_id,
            video_encoder=base.video_encoder,
            encoder_licence=base.encoder_licence,
            binary_licence=base.binary_licence,
            patent_review_required=base.patent_review_required,
            size_estimate_bytes=base.size_estimate_bytes)

    def snapshot(self) -> GateReport:
        return self._snapshot()

    # -- étapes ------------------------------------------------------
    def submit(self, request) -> GateReport:
        """Étapes 1–4 puis création du job unique (étape 5)."""
        report = evaluate(request)
        if self._job is not None:
            if (report.ok_to_create_job
                    and report.fingerprint == self._job.fingerprint):
                return self._snapshot(
                    warnings=("duplicate_submit_ignored_same_job",))
            return self._snapshot(
                reasons=("pipeline_busy_single_export",))
        if not report.ok_to_create_job:
            self._last_status = "blocked"
            return report
        job_id = "job-" + report.fingerprint[:16]
        self._job = _Job(job_id=job_id, fingerprint=report.fingerprint,
                         report=report)
        return self._snapshot()

    def _check_ref(self, payload, allowed):
        """Retourne (raisons, job) ; job None si la référence est refusée."""
        if not isinstance(payload, dict):
            return ["payload_not_a_mapping"], None
        reasons = _key_reasons(payload, allowed, "")
        if self._job is None:
            reasons.append("no_active_job")
            return reasons, None
        if payload.get("job_id") != self._job.job_id:
            reasons.append("job_not_active_or_unknown")
            return reasons, None
        return reasons, self._job

    def record_preview(self, payload) -> GateReport:
        """Étape 6 : aperçu lié à l'empreinte du job courant."""
        reasons, job = self._check_ref(payload, _PREVIEW_KEYS)
        if job is None:
            return self._snapshot(reasons=reasons)
        if not _is_slug(payload.get("preview_id")):
            reasons.append("invalid_slug:preview_id")
        if payload.get("preview_kind") not in PREVIEW_KINDS:
            reasons.append(f"preview_kind_not_allowed:"
                           f"{payload.get('preview_kind')!r}")
        if payload.get("fingerprint") != job.fingerprint:
            reasons.append("preview_fingerprint_mismatch_stale")
        if job.status == "ready_simulated_not_encoded":
            if (payload.get("preview_id") == job.preview_id
                    and payload.get("preview_kind") == job.preview_kind
                    and not reasons):
                return self._snapshot(
                    warnings=("duplicate_preview_ignored",))
            reasons.append("preview_change_after_approval_refused")
        if reasons:
            return self._snapshot(reasons=reasons)
        if (job.status == "awaiting_approval"
                and payload["preview_id"] == job.preview_id
                and payload["preview_kind"] == job.preview_kind):
            return self._snapshot(warnings=("duplicate_preview_ignored",))
        # Nouvel aperçu avant approbation : remplace l'ancien, qui ne
        # pourra plus servir à approuver.
        job.preview_id = payload["preview_id"]
        job.preview_kind = payload["preview_kind"]
        job.status = "awaiting_approval"
        return self._snapshot()

    def approve(self, payload) -> GateReport:
        """Étape 7 : approbation après aperçu, liée job+aperçu+empreinte."""
        reasons, job = self._check_ref(payload, _APPROVAL_KEYS)
        if job is None:
            return self._snapshot(reasons=reasons)
        if not _is_slug(payload.get("approver_id")):
            reasons.append("invalid_slug:approver_id")
        if payload.get("fingerprint") != job.fingerprint:
            reasons.append("approval_fingerprint_mismatch_stale")
        if job.status == "awaiting_preview":
            reasons.append("approval_before_preview_refused")
        elif payload.get("preview_id") != job.preview_id:
            reasons.append("approval_preview_mismatch")
        if job.status == "ready_simulated_not_encoded":
            if (payload.get("approver_id") == job.approver_id
                    and not reasons):
                return self._snapshot(
                    warnings=("duplicate_approval_ignored",))
            reasons.append("approval_already_recorded")
        if reasons:
            return self._snapshot(reasons=reasons)
        job.approver_id = payload["approver_id"]
        job.status = "ready_simulated_not_encoded"
        return self._snapshot()

    def _release(self, payload, final_status) -> GateReport:
        reasons, job = self._check_ref(payload, _JOB_REF_KEYS)
        if job is None or reasons:
            return self._snapshot(reasons=reasons)
        self._job = None
        self._last_status = final_status
        return self._snapshot()

    def cancel(self, payload) -> GateReport:
        """Annule le job actif et libère le pipeline unique."""
        return self._release(payload, "cancelled")

    def close(self, payload) -> GateReport:
        """Ferme le dossier du job (prêt ou non) et libère le pipeline.

        Ne signifie ni encodé, ni publié : aucune de ces actions
        n'existe dans ce prototype.
        """
        return self._release(payload, "closed")

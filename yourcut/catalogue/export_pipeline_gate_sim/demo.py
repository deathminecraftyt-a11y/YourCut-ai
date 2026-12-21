"""Démo déterministe du gate pipeline export unique (simulation).

Lancer : python3 -m yourcut.catalogue.export_pipeline_gate_sim.demo
Aucun encodage, aucun binaire FFmpeg exercé : FFmpeg est seulement
*déclaré* présent/absent par les scénarios ci-dessous.
"""
from __future__ import annotations

import copy

from yourcut.catalogue.export_route_sim import reference_build

from .gate import ExportPipelineGate, evaluate


def base_request() -> dict:
    return {
        "project_id": "projet-demo",
        "sequence_id": "sequence-1",
        "output_label": "export-16-9",
        "route": {
            "video_codec": "h264", "container": "mp4", "ratio": "16:9",
            "audio_codec": "aac", "bitrate_mode": "crf", "crf": 23,
            "qp": None, "width": 1920, "height": 1080, "fps": 30,
            "duration_s": 60, "audio_bitrate_kbps": 192, "channels": 2,
            "sample_rate": 48000,
        },
        "ffmpeg": {
            "declared_present": True,
            "declared_version": "7.1",
            "build": reference_build(),
        },
    }


def _line(label, report) -> str:
    stages = " ".join(f"{s.name}={s.status}" for s in report.stages)
    return (f"{label}: status={report.status} ready={report.ready} "
            f"reasons={list(report.reasons)} "
            f"quality={report.quality_decision['declared']}/"
            f"{report.quality_decision['status']} [{stages}]")


def run_demo() -> list:
    lines = []

    # 1. Chemin complet : job -> aperçu -> approbation -> prêt simulé.
    gate = ExportPipelineGate()
    submitted = gate.submit(base_request())
    lines.append(_line("1 job créé", submitted))
    early = gate.approve({"job_id": submitted.job_id,
                          "approver_id": "nlox",
                          "preview_id": "apercu-1",
                          "fingerprint": submitted.fingerprint})
    lines.append(_line("2 approbation avant aperçu", early))
    previewed = gate.record_preview(
        {"job_id": submitted.job_id, "preview_id": "apercu-1",
         "preview_kind": "proxy_clip",
         "fingerprint": submitted.fingerprint})
    lines.append(_line("3 aperçu enregistré", previewed))
    approved = gate.approve({"job_id": submitted.job_id,
                             "approver_id": "nlox",
                             "preview_id": "apercu-1",
                             "fingerprint": submitted.fingerprint})
    lines.append(_line("4 approuvé (pas encodé)", approved))

    # 2. FFmpeg déclaré absent : bloqué, aucun repli.
    absent = base_request()
    absent["ffmpeg"] = {"declared_present": False,
                        "declared_version": None, "build": None}
    lines.append(_line("5 ffmpeg déclaré absent", evaluate(absent)))

    # 3. nonfree : toujours refusé, même déclaré absent.
    nonfree = base_request()
    nonfree["ffmpeg"]["build"] = copy.deepcopy(reference_build())
    nonfree["ffmpeg"]["build"]["build_flags"].append("--enable-nonfree")
    lines.append(_line("6 build nonfree", evaluate(nonfree)))

    # 4. CRF/CQP non déclaré : bloqué, décision marquée non tranchée.
    undecided = base_request()
    undecided["route"]["bitrate_mode"] = None
    undecided["route"]["crf"] = None
    lines.append(_line("7 crf/cqp non décidé", evaluate(undecided)))

    # 5. CQP déclaré par l'appelant : accepté, toujours marqué id 856.
    cqp = base_request()
    cqp["route"].update(bitrate_mode="cqp", crf=None, qp=23)
    lines.append(_line("8 cqp déclaré appelant", evaluate(cqp)))
    return lines


def main() -> None:
    for line in run_demo():
        print(line)


if __name__ == "__main__":
    main()

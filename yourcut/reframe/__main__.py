"""CLI reframe : ``python3 -m yourcut.reframe entrée.mp4 sortie.mp4``.

Codes de retour : 0 rendu prouvé, 3 outpainting IA indisponible (modèle
absent — aucun fichier de sortie, aperçu d'indisponibilité si demandé),
2 erreur d'usage/validation.
"""
import argparse
import json
import sys

from .core import (OutpaintUnavailable, fetch_migan_model, make_preview,
                   outpaint_status, reframe_video)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="yourcut.reframe",
        description="Reframe 16:9 vers 9:16 (fond flou ou IA outpainting)")
    parser.add_argument("input", nargs="?")
    parser.add_argument("output", nargs="?")
    parser.add_argument("--mode", choices=("blur", "ai_outpaint"),
                        default="blur")
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--blur-sigma", type=float, default=28.0)
    parser.add_argument("--bg-style", choices=("mirror", "cover"),
                        default="mirror",
                        help="fond flou : miroir (défaut) ou cover zoomé")
    parser.add_argument("--preview", help="planche avant/après PNG")
    parser.add_argument("--preview-at", type=float, default=0.5)
    parser.add_argument("--model",
                        help="modèle local : fichier .onnx MI-GAN ou "
                             "dossier diffusers")
    parser.add_argument("--fetch-migan", metavar="CHEMIN",
                        help="télécharger explicitement MI-GAN (28 Mo, "
                             "MIT, SHA-256 vérifié) vers CHEMIN puis "
                             "afficher le statut ; aucun rendu")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-ai-frames", type=int, default=300)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--status", action="store_true",
                        help="état de disponibilité IA seulement")
    args = parser.parse_args(argv)
    if args.fetch_migan:
        try:
            result = fetch_migan_model(args.fetch_migan)
        except (FileExistsError, RuntimeError, OSError) as exc:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False),
                  file=sys.stderr)
            return 2
        result["status"] = outpaint_status(result["path"])
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.status:
        print(json.dumps(outpaint_status(args.model),
                         ensure_ascii=False, indent=2))
        return 0
    if not args.input or not args.output:
        parser.error("input et output requis (ou --status)")
    try:
        report = reframe_video(
            args.input, args.output, mode=args.mode,
            target=(args.width, args.height), blur_sigma=args.blur_sigma,
            bg_style=args.bg_style,
            overwrite=args.overwrite, model_path=args.model,
            prompt=args.prompt, seed=args.seed,
            max_ai_frames=args.max_ai_frames, preview_path=args.preview,
            preview_at_s=args.preview_at)
    except OutpaintUnavailable as exc:
        report = {"mode": args.mode, "ai_rendered": False,
                  "status": exc.status, "output_created": False}
        if args.preview:
            report["preview"] = make_preview(
                args.input, None, args.preview, at_s=args.preview_at,
                after_label="APRÈS 9:16 — IA",
                unavailable_reason="Modèle absent : " + " ; ".join(
                    exc.status["reasons"]))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 3
    except (ValueError, FileNotFoundError, FileExistsError,
            RuntimeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False),
              file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Adaptateurs MCP médias (captions/voix/silences/scènes), hors
serveur principal : le serveur enregistre ``TOOL_SPECS`` et route
``tools/call`` vers ``MediaAdapters.handle`` ; ce module ne mute
jamais la timeline lui-même.

Contrat d'approbation inchangé : les outils ``*_apply`` et
``captions_transcribe`` retournent un lot d'opérations typées à
passer par ``yourcut.plan_preview`` + approbation humaine hors MCP.
Aucun argument ne déclare une approbation ni un consentement : le
clonage Pocket n'est pas un outil MCP (consentement v3 fourni par
l'hôte via ``voice_pocket``, jamais par l'IA). ``voice_generate``
ne couvre que Kokoro (voix prédéfinies du catalogue fermé).
"""
import copy
import uuid

from yourcut.engines.captions import (BurnInJob, CaptionSpan,
                                      CaptionsEngine, TranscribeJob)
from yourcut.engines.scenes import (Detector, SceneJob, ScenesEngine,
                                    apply_scenes_remove,
                                    apply_scenes_split)
from yourcut.engines.silences import (SilenceJob, SilenceParams,
                                      SilencesEngine,
                                      apply_approved_silences)
from yourcut.engines.voice import (EngineKind, VoiceEngine, VoiceJob,
                                   make_kokoro_runner)
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key
from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE

_ID = {"type": "string",
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_FORBIDDEN = {"approved", "approval", "consent", "user_approved",
              "path", "command", "shell", "url", "filtergraph"}
_PLAN_NOTE = (" Retourne un lot d'opérations à soumettre à "
              "yourcut.plan_preview puis approbation humaine hors "
              "MCP ; ne mute rien directement.")


def _spec(name, description, scope, *, idempotent, read_only=False,
          destructive=False, properties, required):
    return {
        "name": name, "description": description, "scope": scope,
        "annotations": {"readOnlyHint": read_only,
                        "destructiveHint": destructive,
                        "idempotentHint": idempotent,
                        "openWorldHint": False},
        "inputSchema": {"type": "object",
                        "properties": copy.deepcopy(properties),
                        "required": list(required),
                        "additionalProperties": False},
        "outputSchema": {"type": "object"},
    }


TOOL_SPECS = [
    _spec("yourcut.captions_transcribe",
          "Transcrit un asset audio/vidéo (faster-whisper local, "
          "hors réseau) en captions 2-3 mots zone sûre Shorts." +
          _PLAN_NOTE,
          SCOPE_WRITE, idempotent=False,
          properties={
              "asset_id": _ID,
              "language": {"type": "string",
                           "pattern": r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$"},
              "script_asset_id": _ID,
              "keep_phrases": {"type": "array", "maxItems": 50,
                               "items": {"type": "string",
                                         "maxLength": 80}},
              "width": {"type": "integer", "minimum": 16,
                        "maximum": 16384},
              "height": {"type": "integer", "minimum": 16,
                         "maximum": 16384},
              "fps": {"type": "integer", "minimum": 1, "maximum": 240},
              "offset_ms": {"type": "integer", "minimum": 0},
          }, required=["asset_id"]),
    _spec("yourcut.captions_burn_in",
          "Incruste des captions dans une vidéo (ffmpeg/libass, "
          "style shorts-quantum ou broadcast). Source: "
          "transcribe_id d'un appel captions_transcribe, ou spans "
          "explicites. Produit un nouvel asset, source intacte.",
          SCOPE_WRITE, idempotent=False,
          properties={
              "video_asset_id": _ID,
              "transcribe_id": _ID,
              "captions": {"type": "array", "minItems": 1,
                           "maxItems": 10000, "items": {
                               "type": "object",
                               "properties": {
                                   "start_ms": {"type": "integer",
                                                "minimum": 0},
                                   "end_ms": {"type": "integer",
                                              "minimum": 1},
                                   "text": {"type": "string",
                                            "minLength": 1,
                                            "maxLength": 500}},
                               "required": ["start_ms", "end_ms",
                                            "text"],
                               "additionalProperties": False}},
              "style": {"type": "string",
                        "enum": ["shorts-quantum", "broadcast"]},
              "output_name": {"type": "string",
                              "pattern": r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$"},
          }, required=["video_asset_id"]),
    _spec("yourcut.voice_generate",
          "Génère une voix Kokoro locale (voix prédéfinie du "
          "catalogue fermé, poids externes de l'utilisateur). "
          "Aucun clonage par cet outil. Approbation renforcée.",
          SCOPE_WRITE, idempotent=False,
          properties={
              "text": {"type": "string", "minLength": 1,
                       "maxLength": 10000},
              "voice_id": _ID,
              "language": {"type": "string",
                           "pattern": r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$"},
              "speed": {"type": "number", "minimum": 0.5,
                        "maximum": 2},
              "output_name": {"type": "string",
                              "pattern": r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$"},
          }, required=["text", "voice_id", "language"]),
    _spec("yourcut.silences_detect",
          "Détecte les silences d'un asset et propose des coupes "
          "(pending_approval, rien n'est appliqué).",
          SCOPE_READ, idempotent=True, read_only=True,
          properties={
              "asset_id": _ID,
              "noise_db": {"type": "number", "minimum": -90,
                           "maximum": 0},
              "min_silence_s": {"type": "number", "minimum": 0.05,
                                "maximum": 60},
              "margin_s": {"type": "number", "minimum": 0,
                           "maximum": 5},
              "min_cut_s": {"type": "number", "minimum": 0,
                            "maximum": 60},
          }, required=["asset_id"]),
    _spec("yourcut.silences_apply",
          "Calcule le lot timeline (ripple) des propositions de "
          "silence explicitement listées." + _PLAN_NOTE,
          SCOPE_WRITE, idempotent=True, destructive=True,
          properties={
              "report_id": _ID, "clip_id": _ID,
              "approved_proposal_ids": {
                  "type": "array", "minItems": 1,
                  "items": {"type": "string"}},
              "source_offset_ms": {"type": "integer", "minimum": 0},
          }, required=["report_id", "clip_id",
                       "approved_proposal_ids"]),
    _spec("yourcut.scenes_detect",
          "Détecte les plans d'un asset vidéo (PySceneDetect, "
          "repli ffmpeg consigné).",
          SCOPE_READ, idempotent=True, read_only=True,
          properties={
              "asset_id": _ID,
              "detector": {"type": "string",
                           "enum": ["auto", "pyscenedetect", "ffmpeg"]},
              "min_scene_len_s": {"type": "number", "minimum": 0,
                                  "maximum": 60},
          }, required=["asset_id"]),
    _spec("yourcut.scenes_apply",
          "Calcule le lot timeline des scènes: mode split (un clip "
          "par plan) ou remove (plans choisis, ripple)." + _PLAN_NOTE,
          SCOPE_WRITE, idempotent=True, destructive=True,
          properties={
              "result_id": _ID, "clip_id": _ID,
              "mode": {"type": "string", "enum": ["split", "remove"]},
              "remove_scene_indexes": {
                  "type": "array", "items": {"type": "integer",
                                             "minimum": 0}},
              "source_offset_ms": {"type": "integer", "minimum": 0},
          }, required=["result_id", "clip_id", "mode"]),
]

_SPECS_BY_NAME = {s["name"]: s for s in TOOL_SPECS}


class AdapterRefusal(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.payload = {"code": code, "message": message}


def _closed_args(name, args):
    if not isinstance(args, dict):
        raise AdapterRefusal("invalid_params", "arguments objet requis")
    forbidden = _FORBIDDEN & set(args)
    if forbidden:
        raise AdapterRefusal(
            "invalid_params",
            f"arguments interdits: {sorted(forbidden)}")
    allowed = set(_SPECS_BY_NAME[name]["inputSchema"]["properties"])
    unknown = set(args) - allowed
    if unknown:
        raise AdapterRefusal(
            "invalid_params", f"arguments inconnus: {sorted(unknown)}")
    required = _SPECS_BY_NAME[name]["inputSchema"]["required"]
    missing = [r for r in required if r not in args]
    if missing:
        raise AdapterRefusal(
            "invalid_params", f"arguments manquants: {missing}")
    return args


class MediaAdapters:
    """Handlers branchés sur les moteurs réels. ``state`` (snapshot
    timeline) est fourni par l'hôte/serveur, jamais par l'IA."""

    def __init__(self, *, captions_engine, voice_engine,
                 silences_engine, scenes_engine):
        self.captions = captions_engine
        self.voice = voice_engine
        self.silences = silences_engine
        self.scenes = scenes_engine
        self._cache = {}

    def _store(self, kind, value):
        key = f"{kind}_{uuid.uuid4().hex[:16]}"
        self._cache[key] = value
        while len(self._cache) > 32:
            self._cache.pop(next(iter(self._cache)))
        return key

    def _fetch(self, key, kind):
        value = self._cache.get(key)
        if value is None or not str(key).startswith(kind + "_"):
            raise AdapterRefusal(
                "unknown_result",
                f"{kind} inconnu ou expiré: relancer la détection")
        return value

    # -- hôte uniquement (jamais MCP) -----------------------------------
    def voice_pocket(self, job, consent_document):
        """Clonage Pocket: consentement v3 fourni par l'hôte.

        Le VoiceEngine doit porter un ConsentTrust(min_version=3) ;
        sans runner Pocket provisionné, refus fail-closed après
        validation du consentement."""
        return self.voice.run(job, consent_document)

    # -- dispatch ---------------------------------------------------------
    def handle(self, name, args, *, state=None):
        # Garde allowlist : brut refusé avant l'allowlist média,
        # y compris clé brute imbriquée (défense en profondeur).
        if is_raw_dispatch_name(name) or raw_argument_key(args) is not None:
            raise AdapterRefusal(
                "raw_command_refused",
                "exécution brute refusée (profil YourCut)")
        if name not in _SPECS_BY_NAME:
            raise AdapterRefusal("unknown_tool", f"outil inconnu: {name}")
        args = _closed_args(name, args)
        try:
            return getattr(self, "_do_" + name.rsplit(".", 1)[1])(
                args, state)
        except AdapterRefusal:
            raise
        except Exception as exc:  # refus typé, jamais de faux succès
            code = getattr(exc, "code", "engine_refusal")
            raise AdapterRefusal(code, str(exc)) from None

    def _do_captions_transcribe(self, args, state):
        result = self.captions.transcribe(TranscribeJob(
            asset_id=args["asset_id"],
            language=args.get("language", "fr"),
            width=args.get("width", 1080),
            height=args.get("height", 1920),
            fps=args.get("fps", 30),
            script_asset_id=args.get("script_asset_id"),
            keep_phrases=tuple(args.get("keep_phrases", ())),
            offset_ms=args.get("offset_ms", 0)))
        transcribe_id = self._store("transcribe", result)
        return {"transcribe_id": transcribe_id, **result.to_dict(),
                "operations": [
                    {"op": op.kind, "params": dict(op.params)}
                    for op in result.operations()],
                "requires_approval": True, "applied": False}

    def _do_captions_burn_in(self, args, state):
        if "transcribe_id" in args:
            spans = self._fetch(args["transcribe_id"],
                                "transcribe").captions
        elif "captions" in args:
            spans = [CaptionSpan(c["start_ms"], c["end_ms"], c["text"])
                     for c in args["captions"]]
        else:
            raise AdapterRefusal(
                "invalid_params",
                "transcribe_id ou captions requis")
        result = self.captions.burn_in(BurnInJob(
            video_asset_id=args["video_asset_id"],
            captions=tuple(spans),
            output_name=args.get("output_name", "burnin"),
            style=args.get("style", "shorts-quantum")))
        return {**result.to_dict(), "output_path": result.output_path}

    def _do_voice_generate(self, args, state):
        result = self.voice.run(VoiceJob(
            engine=EngineKind.KOKORO, text=args["text"],
            language=args["language"],
            output_name=args.get("output_name", "voix"),
            voice_id=args["voice_id"],
            speed=args.get("speed", 1.0)))
        return {"output_path": result.output_path,
                "engine": result.engine.value,
                "voice_id": result.voice_id,
                "duration_s": result.duration_s,
                "sample_rate": result.sample_rate,
                "output_sha256": result.output_sha256,
                "character_count": result.character_count,
                "unverified": list(result.unverified)}

    def _do_silences_detect(self, args, state):
        params = SilenceParams(
            noise_db=args.get("noise_db", -50.0),
            min_silence_s=args.get("min_silence_s", 0.8),
            margin_s=args.get("margin_s", 0.12),
            min_cut_s=args.get("min_cut_s", 0.3))
        report = self.silences.run(
            SilenceJob(args["asset_id"], params))
        return {"report_id": self._store("silences", report),
                **report.to_dict()}

    def _do_silences_apply(self, args, state):
        if state is None:
            raise AdapterRefusal(
                "state_required",
                "snapshot timeline hôte requis pour calculer le lot")
        report = self._fetch(args["report_id"], "silences")
        result = apply_approved_silences(
            state, args["clip_id"], report,
            approved_proposal_ids=args["approved_proposal_ids"],
            source_offset_ms=args.get("source_offset_ms"))
        return {"operations": result.operations_as_dicts(),
                "segment_map": list(result.segment_map),
                "removed_ms": result.removed_ms,
                "warnings": list(result.warnings),
                "unverified": list(result.unverified),
                "requires_approval": True, "applied": False}

    def _do_scenes_detect(self, args, state):
        detector = {"auto": Detector.AUTO,
                    "pyscenedetect": Detector.PYSCENEDETECT,
                    "ffmpeg": Detector.FFMPEG}[args.get("detector",
                                                        "auto")]
        result = self.scenes.run(SceneJob(
            asset_id=args["asset_id"], detector=detector,
            min_scene_len_s=args.get("min_scene_len_s", 0.5)))
        return {"result_id": self._store("scenes", result),
                **result.to_dict()}

    def _do_scenes_apply(self, args, state):
        if state is None:
            raise AdapterRefusal(
                "state_required",
                "snapshot timeline hôte requis pour calculer le lot")
        result = self._fetch(args["result_id"], "scenes")
        if args["mode"] == "split":
            applied = apply_scenes_split(
                state, args["clip_id"], result,
                source_offset_ms=args.get("source_offset_ms"))
        else:
            applied = apply_scenes_remove(
                state, args["clip_id"], result,
                remove_scene_indexes=args.get("remove_scene_indexes",
                                              []),
                source_offset_ms=args.get("source_offset_ms"))
        return {"operations": applied.operations_as_dicts(),
                "segment_map": list(applied.segment_map),
                "removed_ms": applied.removed_ms,
                "warnings": list(applied.warnings),
                "unverified": list(applied.unverified),
                "requires_approval": True, "applied": False}


def build_media_adapters(*, assets_root, jobs_root, registry,
                         captions_python=None, captions_model_dir=None,
                         kokoro_python=None, kokoro_model_dir=None,
                         scenes_python=None, consent_trust=None):
    """Câblage produit : moteurs réels, consentement v3 épinglé.

    Sans ``consent_trust`` explicite, un magasin vide
    ``min_version=3`` refuse tout clonage (fail-closed)."""
    from yourcut.engines.voice import ConsentTrust
    voice = VoiceEngine(
        assets_root, jobs_root, registry,
        model_dirs=({EngineKind.KOKORO: kokoro_model_dir}
                    if kokoro_model_dir else {}),
        runner=make_kokoro_runner(kokoro_python),
        consent_trust=consent_trust or ConsentTrust(min_version=3))
    return MediaAdapters(
        captions_engine=CaptionsEngine(
            assets_root, jobs_root, registry,
            python_bin=captions_python, model_dir=captions_model_dir),
        voice_engine=voice,
        silences_engine=SilencesEngine(assets_root, registry),
        scenes_engine=ScenesEngine(
            assets_root, jobs_root, registry,
            python_bin=scenes_python))

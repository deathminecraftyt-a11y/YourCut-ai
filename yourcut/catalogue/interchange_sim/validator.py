"""Validateur pur d'interchange timeline (simulation, aucun format réel).

Contrat simulé, logique pure sans E/S ni processus :

- format maître JSON YourCut versionné (``yourcut-master`` v1) ;
- modèle interchange simplifié (``yourcut-interchange-sim`` v1), inspiré
  des concepts d'OpenTimelineIO (Apache-2.0, interchange seulement) mais
  qui n'est ni OTIO, ni EDL, ni FCPXML, ni AAF : aucun de ces formats
  réels n'est lu ni écrit ici ;
- aller-retour maître -> interchange -> maître ;
- temps rationnels exacts (``fractions.Fraction``), jamais de flottant ;
- IDs stables, préservés verbatim, uniques globalement ;
- pertes déclarées explicitement : tout effet non représentable dans le
  modèle interchange est listé dans ``Result.losses`` ET embarqué dans
  le document interchange (``declared_losses``), jamais silencieux ;
- refus typés (fail-closed, jamais d'exception sur entrée hostile) :
  timecode négatif, fps incohérent (invalide ou frontières de clip non
  alignées sur la grille d'images), référence d'asset absente, etc.

Une clé inconnue est un refus, pas une perte silencieuse : ce prototype
ne sait pas représenter ce qu'il ne connaît pas, donc il ne le jette pas.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from fractions import Fraction

MASTER_FORMAT = "yourcut-master"
INTERCHANGE_FORMAT = "yourcut-interchange-sim"
FORMAT_VERSION = 1

# Effets représentables dans le modèle interchange simplifié, avec leurs
# paramètres exacts. Tout autre type d'effet = perte déclarée.
REPRESENTABLE_EFFECTS = {
    "opacity": {"params": {"value"}, "kinds": {"video"}},
    "volume_gain": {"params": {"value"}, "kinds": {"audio"}},
    "fade_in": {"params": {"duration"}, "kinds": {"video", "audio"}},
    "fade_out": {"params": {"duration"}, "kinds": {"video", "audio"}},
}

TRACK_KINDS = {"video", "audio"}
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_RATIONAL_RE = re.compile(r"^-?\d{1,18}(/\d{1,18})?$")

_MAX_ITEMS = 10_000          # assets+pistes+clips+effets, anti-DoS
_MAX_FPS = Fraction(240, 1)  # borne politique du prototype
_MAX_TIME = Fraction(24 * 3600, 1)  # 24 h, borne politique


@dataclass(frozen=True)
class Result:
    """Résultat typé : jamais d'exception, des raisons stables."""

    ok: bool
    document: dict | None      # interchange (export) ou maître (import)
    losses: tuple              # pertes déclarées, ordre de traversée
    reasons: tuple             # codes de refus stables, déterministes


def _refused(reasons):
    return Result(False, None, (), tuple(reasons))


# ---------------------------------------------------------------- rationnels

def _parse_rational(value):
    """Fraction exacte ou None. Flottants et bool refusés (inexacts/ambigus)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Fraction(value) if abs(value) <= 10**18 else None
    if isinstance(value, str) and _RATIONAL_RE.match(value):
        try:
            return Fraction(value)
        except (ValueError, ZeroDivisionError):
            return None
    return None


def _fmt(frac: Fraction) -> str:
    """Forme canonique ``num/den`` réduite, dénominateur toujours présent."""
    return f"{frac.numerator}/{frac.denominator}"


def dumps_canonical(document) -> str:
    """JSON déterministe (clés triées) pour comparer deux documents."""
    return json.dumps(document, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


# ---------------------------------------------------------------- validation

class _Checker:
    def __init__(self, *, interchange: bool):
        self.interchange = interchange
        self.reasons: list[str] = []
        self.ids: set[str] = set()
        self.count = 0

    def err(self, code: str):
        if code not in self.reasons:
            self.reasons.append(code)

    def keys(self, obj, required: set, where: str) -> bool:
        if not isinstance(obj, dict):
            self.err(f"not_a_mapping:{where}")
            return False
        for k in obj:
            if not isinstance(k, str):
                self.err(f"non_string_key:{where}")
                return False
        for k in sorted(required - set(obj)):
            self.err(f"missing_key:{where}.{k}")
        for k in sorted(set(obj) - required):
            self.err(f"unknown_key:{where}.{k}")
        return not (required ^ set(obj))

    def ident(self, value, where: str):
        if not isinstance(value, str) or not _ID_RE.match(value):
            self.err(f"invalid_id:{where}")
            return None
        if value in self.ids:
            self.err(f"duplicate_id:{value}")
            return None
        self.ids.add(value)
        return value

    def text(self, value, where: str):
        if not isinstance(value, str) or not value or len(value) > 512:
            self.err(f"invalid_text:{where}")
            return None
        return value

    def time(self, value, where: str, *, allow_zero: bool):
        frac = _parse_rational(value)
        if frac is None:
            self.err(f"invalid_rational:{where}")
            return None
        if frac < 0:
            self.err(f"negative_timecode:{where}")
            return None
        if frac == 0 and not allow_zero:
            self.err(f"zero_duration:{where}")
            return None
        if frac > _MAX_TIME:
            self.err(f"time_out_of_bounds:{where}")
            return None
        return frac


def _check_effect(chk: _Checker, eff, where: str, track_kind, clip_duration):
    """Retourne (effet canonique | None, perte déclarée | None)."""
    if not chk.keys(eff, {"id", "type", "params"}, where):
        return None, None
    eid = chk.ident(eff["id"], f"{where}.id")
    etype = eff["type"]
    if not isinstance(etype, str) or not etype or len(etype) > 128:
        chk.err(f"invalid_effect_type:{where}")
        return None, None
    if not isinstance(eff["params"], dict) or not all(
            isinstance(k, str) for k in eff["params"]):
        chk.err(f"invalid_effect_params:{where}")
        return None, None
    if etype not in REPRESENTABLE_EFFECTS:
        if chk.interchange:
            # Un effet non représentable ne doit pas exister côté
            # interchange : le refuser plutôt que le perdre en silence.
            chk.err(f"unrepresentable_effect_in_interchange:{etype}")
            return None, None
        # Perte déclarée, jamais silencieuse. Les paramètres ne sont pas
        # recopiés (contenu arbitraire) mais l'identité complète l'est.
        loss = {"clip_id": None, "effect_id": eid, "effect_type": etype,
                "reason": "effect_not_representable_in_interchange_sim"}
        return None, loss
    spec = REPRESENTABLE_EFFECTS[etype]
    if track_kind not in spec["kinds"]:
        chk.err(f"effect_kind_mismatch:{etype}_on_{track_kind}")
        return None, None
    if not chk.keys(eff["params"], spec["params"], f"{where}.params"):
        return None, None
    params = {}
    for name in sorted(spec["params"]):
        frac = _parse_rational(eff["params"][name])
        if frac is None:
            chk.err(f"invalid_rational:{where}.params.{name}")
            return None, None
        if etype == "opacity" and not 0 <= frac <= 1:
            chk.err(f"effect_param_out_of_bounds:{etype}.{name}")
            return None, None
        if etype == "volume_gain" and not 0 <= frac <= 4:
            chk.err(f"effect_param_out_of_bounds:{etype}.{name}")
            return None, None
        if etype in ("fade_in", "fade_out"):
            if frac < 0:
                chk.err(f"negative_timecode:{where}.params.{name}")
                return None, None
            if clip_duration is not None and frac > clip_duration:
                chk.err(f"fade_longer_than_clip:{etype}")
                return None, None
        params[name] = _fmt(frac)
    return {"id": eid, "type": etype, "params": params}, None


def _validate(document, *, interchange: bool):
    """Retourne (document canonique | None, pertes, raisons).

    Le document canonique est dans le même format que l'entrée, rationnels
    normalisés, effets non représentables retirés (maître uniquement) et
    listés dans les pertes.
    """
    chk = _Checker(interchange=interchange)
    top = {"format", "version", "fps", "assets", "tracks"}
    if interchange:
        top = top | {"declared_losses"}
    if not chk.keys(document, top, "document"):
        return None, (), tuple(chk.reasons)
    expected = INTERCHANGE_FORMAT if interchange else MASTER_FORMAT
    if document["format"] != expected:
        chk.err(f"unknown_format:{document['format']!r}"[:80])
    version = document["version"]
    if type(version) is not int or version != FORMAT_VERSION:
        chk.err(f"unsupported_version:{version!r}"[:80])
    fps = _parse_rational(document["fps"])
    if fps is None or fps <= 0 or fps > _MAX_FPS:
        chk.err("incoherent_fps")
        fps = None

    # --- assets
    assets, asset_by_id = [], {}
    if not isinstance(document["assets"], list):
        chk.err("not_a_list:assets")
        document = {**document, "assets": []}
    for i, asset in enumerate(document["assets"]):
        chk.count += 1
        where = f"assets[{i}]"
        if not chk.keys(asset, {"id", "kind", "uri", "duration"}, where):
            continue
        aid = chk.ident(asset["id"], f"{where}.id")
        if not isinstance(asset["kind"], str) or asset["kind"] not in TRACK_KINDS:
            chk.err(f"unknown_asset_kind:{where}")
            continue
        uri = chk.text(asset["uri"], f"{where}.uri")
        duration = chk.time(asset["duration"], f"{where}.duration",
                            allow_zero=False)
        if aid is None or uri is None or duration is None:
            continue
        canon = {"id": aid, "kind": asset["kind"], "uri": uri,
                 "duration": _fmt(duration)}
        assets.append(canon)
        asset_by_id[aid] = (asset["kind"], duration)

    # --- pistes et clips
    tracks, losses, clip_ids = [], [], set()
    if not isinstance(document["tracks"], list):
        chk.err("not_a_list:tracks")
        document = {**document, "tracks": []}
    for ti, track in enumerate(document["tracks"]):
        chk.count += 1
        where = f"tracks[{ti}]"
        if not chk.keys(track, {"id", "kind", "name", "clips"}, where):
            continue
        tid = chk.ident(track["id"], f"{where}.id")
        if not isinstance(track["kind"], str) or track["kind"] not in TRACK_KINDS:
            chk.err(f"unknown_track_kind:{where}")
            continue
        name = chk.text(track["name"], f"{where}.name")
        if not isinstance(track["clips"], list):
            chk.err(f"not_a_list:{where}.clips")
            continue
        clips, prev_end = [], None
        for ci, clip in enumerate(track["clips"]):
            chk.count += 1
            cwhere = f"{where}.clips[{ci}]"
            if not chk.keys(clip, {"id", "asset_id", "timeline_start",
                                   "source_in", "duration", "effects"},
                            cwhere):
                continue
            cid = chk.ident(clip["id"], f"{cwhere}.id")
            if cid is not None:
                clip_ids.add(cid)
            start = chk.time(clip["timeline_start"],
                             f"{cwhere}.timeline_start", allow_zero=True)
            source_in = chk.time(clip["source_in"], f"{cwhere}.source_in",
                                 allow_zero=True)
            duration = chk.time(clip["duration"], f"{cwhere}.duration",
                                allow_zero=False)
            asset_ref = clip["asset_id"]
            if not isinstance(asset_ref, str) or asset_ref not in asset_by_id:
                chk.err(f"missing_asset_reference:{asset_ref!r}"[:80])
                asset_kind = asset_duration = None
            else:
                asset_kind, asset_duration = asset_by_id[asset_ref]
                if asset_kind != track["kind"]:
                    chk.err(f"asset_kind_mismatch:{cwhere}")
            if None not in (source_in, duration) and asset_duration is not None:
                if source_in + duration > asset_duration:
                    chk.err(f"source_range_beyond_asset:{cwhere}")
            if fps is not None:
                for label, frac in (("timeline_start", start),
                                    ("source_in", source_in),
                                    ("duration", duration)):
                    if frac is not None and (frac * fps).denominator != 1:
                        chk.err(f"fps_incoherent_not_frame_aligned:"
                                f"{cwhere}.{label}")
            if start is not None and prev_end is not None:
                if start < prev_end:
                    chk.err(f"clips_overlap_or_out_of_order:{cwhere}")
            if start is not None and duration is not None:
                prev_end = start + duration
                if prev_end > _MAX_TIME:
                    chk.err(f"time_out_of_bounds:{cwhere}.timeline_end")
            if not isinstance(clip["effects"], list):
                chk.err(f"not_a_list:{cwhere}.effects")
                continue
            effects, seen_types, fade_total = [], set(), Fraction(0)
            for ei, eff in enumerate(clip["effects"]):
                chk.count += 1
                canon_eff, loss = _check_effect(
                    chk, eff, f"{cwhere}.effects[{ei}]",
                    track["kind"], duration)
                if canon_eff is not None:
                    if canon_eff["type"] in seen_types:
                        chk.err(f"duplicate_effect_type:{canon_eff['type']}")
                    seen_types.add(canon_eff["type"])
                    if canon_eff["type"] in ("fade_in", "fade_out"):
                        fade_total += Fraction(
                            canon_eff["params"]["duration"])
                    effects.append(canon_eff)
                if loss is not None:
                    loss["clip_id"] = cid
                    losses.append(loss)
            if duration is not None and fade_total > duration:
                chk.err(f"fades_longer_than_clip:{cwhere}")
            if None in (cid, start, source_in, duration) or name is None:
                continue
            clips.append({
                "id": cid, "asset_id": asset_ref,
                "timeline_start": _fmt(start),
                "source_in": _fmt(source_in),
                "duration": _fmt(duration),
                "effects": effects,
            })
        if tid is not None and name is not None:
            tracks.append({"id": tid, "kind": track["kind"], "name": name,
                           "clips": clips})

    declared = []
    if interchange:
        declared = _check_declared_losses(chk, document["declared_losses"],
                                          clip_ids)
    if chk.count > _MAX_ITEMS:
        chk.err("too_many_items")

    if chk.reasons:
        return None, (), tuple(chk.reasons)
    canon = {"format": expected, "version": FORMAT_VERSION,
             "fps": _fmt(fps), "assets": assets, "tracks": tracks}
    if interchange:
        canon["declared_losses"] = declared
        return canon, tuple(declared), ()
    return canon, tuple(losses), ()


def _check_declared_losses(chk: _Checker, raw, clip_ids: set):
    if not isinstance(raw, list):
        chk.err("not_a_list:declared_losses")
        return []
    chk.count += len(raw)
    declared, seen = [], set()
    for i, entry in enumerate(raw):
        where = f"declared_losses[{i}]"
        if not chk.keys(entry, {"clip_id", "effect_id", "effect_type",
                                "reason"}, where):
            continue
        if not isinstance(entry["clip_id"], str) or entry["clip_id"] not in clip_ids:
            chk.err(f"declared_loss_unknown_clip:{where}")
            continue
        if not isinstance(entry["effect_type"], str) or entry["effect_type"] in REPRESENTABLE_EFFECTS:
            chk.err(f"declared_loss_but_representable:{where}")
            continue
        if entry["reason"] != "effect_not_representable_in_interchange_sim":
            chk.err(f"declared_loss_unknown_reason:{where}")
            continue
        eid = entry["effect_id"]
        if not isinstance(eid, str) or not _ID_RE.match(eid):
            chk.err(f"invalid_id:{where}.effect_id")
            continue
        if eid in chk.ids or eid in seen:
            # L'effet perdu ne peut pas aussi exister dans le document.
            chk.err(f"declared_loss_effect_also_present:{eid}")
            continue
        seen.add(eid)
        declared.append({"clip_id": entry["clip_id"], "effect_id": eid,
                         "effect_type": entry["effect_type"],
                         "reason": entry["reason"]})
    return declared


# ---------------------------------------------------------------- API

def export_master(master) -> Result:
    """Maître JSON -> interchange simplifié + pertes déclarées."""
    canon, losses, reasons = _validate(master, interchange=False)
    if reasons:
        return _refused(reasons)
    document = {**canon, "format": INTERCHANGE_FORMAT,
                "declared_losses": [dict(loss) for loss in losses]}
    return Result(True, document, losses, ())


def import_interchange(document) -> Result:
    """Interchange simplifié -> maître JSON ; pertes relues, pas inventées."""
    canon, losses, reasons = _validate(document, interchange=True)
    if reasons:
        return _refused(reasons)
    master = {k: v for k, v in canon.items() if k != "declared_losses"}
    master["format"] = MASTER_FORMAT
    return Result(True, master, losses, ())


def canonical_master(master) -> Result:
    """Maître normalisé (rationnels réduits, effets perdus retirés)."""
    canon, losses, reasons = _validate(master, interchange=False)
    if reasons:
        return _refused(reasons)
    return Result(True, canon, losses, ())


def roundtrip(master) -> Result:
    """Aller-retour complet ; ok seulement si le retour égale le maître
    canonique, c'est-à-dire l'original modulo les pertes déclarées."""
    exported = export_master(master)
    if not exported.ok:
        return exported
    imported = import_interchange(exported.document)
    if not imported.ok:
        return Result(False, None, exported.losses,
                      ("roundtrip_import_refused",) + imported.reasons)
    canon = canonical_master(master)
    if dumps_canonical(imported.document) != dumps_canonical(canon.document):
        return Result(False, imported.document, exported.losses,
                      ("roundtrip_mismatch_beyond_declared_losses",))
    if imported.losses != exported.losses:
        return Result(False, imported.document, exported.losses,
                      ("roundtrip_losses_mismatch",))
    return Result(True, imported.document, exported.losses, ())


# ---------------------------------------------------------------- fixtures

def fixture_simple() -> dict:
    """Timeline 25 fps sans perte : 2 pistes, effets représentables."""
    return {
        "format": MASTER_FORMAT, "version": 1, "fps": "25/1",
        "assets": [
            {"id": "asset-plan-a", "kind": "video", "uri": "media/plan-a.mov",
             "duration": "20/1"},
            {"id": "asset-voix", "kind": "audio", "uri": "media/voix.wav",
             "duration": "20/1"},
        ],
        "tracks": [
            {"id": "track-v1", "kind": "video", "name": "V1", "clips": [
                {"id": "clip-001", "asset_id": "asset-plan-a",
                 "timeline_start": "0/1", "source_in": "2/1",
                 "duration": "4/1",
                 "effects": [{"id": "fx-opacite", "type": "opacity",
                              "params": {"value": "4/5"}}]},
                {"id": "clip-002", "asset_id": "asset-plan-a",
                 "timeline_start": "4/1", "source_in": "8/1",
                 "duration": "2/1", "effects": []},
            ]},
            {"id": "track-a1", "kind": "audio", "name": "A1", "clips": [
                {"id": "clip-003", "asset_id": "asset-voix",
                 "timeline_start": "0/1", "source_in": "0/1",
                 "duration": "6/1",
                 "effects": [
                     {"id": "fx-gain", "type": "volume_gain",
                      "params": {"value": "3/2"}},
                     {"id": "fx-fade", "type": "fade_out",
                      "params": {"duration": "1/2"}},
                 ]},
            ]},
        ],
    }


def fixture_with_losses() -> dict:
    """Effets non représentables : pertes à déclarer, jamais silencieuses."""
    master = fixture_simple()
    master["tracks"][0]["clips"][0]["effects"] += [
        {"id": "fx-flou", "type": "gaussian_blur",
         "params": {"radius": "12/1"}},
        {"id": "fx-lut", "type": "color_lut",
         "params": {"lut": "quantum-royal.cube"}},
        {"id": "fx-rampe", "type": "speed_ramp",
         "params": {"curve": "ease-in-out"}},
    ]
    return master


def fixture_ntsc() -> dict:
    """30000/1001 fps : frontières exactes en 1001/30000 s par image."""
    frame = Fraction(1001, 30000)
    return {
        "format": MASTER_FORMAT, "version": 1, "fps": "30000/1001",
        "assets": [
            {"id": "asset-ntsc", "kind": "video", "uri": "media/ntsc.mov",
             "duration": _fmt(frame * 3000)},
        ],
        "tracks": [
            {"id": "track-v1", "kind": "video", "name": "V1", "clips": [
                {"id": "clip-n1", "asset_id": "asset-ntsc",
                 "timeline_start": "0/1", "source_in": _fmt(frame * 30),
                 "duration": _fmt(frame * 90), "effects": []},
                {"id": "clip-n2", "asset_id": "asset-ntsc",
                 "timeline_start": _fmt(frame * 90),
                 "source_in": _fmt(frame * 300),
                 "duration": _fmt(frame * 45), "effects": []},
            ]},
        ],
    }

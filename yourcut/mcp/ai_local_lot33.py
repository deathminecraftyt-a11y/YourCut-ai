"""Lot 33 (wave50, 2026-12-27) : IA locale déterministe, IDs matrice
607, 610, 611, 612, 614, 615, 628, 630, 631, 632, 633, 634, 635,
636, 637 — branchés SANS nouvel outil, comme opérations
``ai_operation`` de l'outil existant ``yourcut.publish_metadata_generate``
(écriture approuvée renforcée, artefact bundle, aucune plateforme
contactée, aucune publication).

Honnêteté d'étiquetage (demande Mahmoudi : algorithmes locaux
déterministes étiquetés, aucun cloud, aucun faux LLM) :

- 607 traduction vocale : dictionnaire/phrases FR<->EN local borné
  (couverture mesurée et rapportée, mots inconnus marqués) sur les
  captions du bundle (transcription déjà présente, pas de STT
  inventé) + voix flite locale (ffmpeg, voix prédéfinie anglaise,
  aucun clonage/préservation de voix) alignée par cue ; cible FR :
  SRT traduit seulement, TTS FR local absent dit tel quel.
- 610/611/612 scripts/scénarios/storyboards : gabarits déterministes
  (logique catalogue agent_070 réutilisée), storyboard rendu PNG
  (PIL + images extraites ffmpeg si asset fourni).
- 614/615 montage prompt/script : plan agent_070 borné par les
  durées réelles probées, appliqué en NOUVELLE timeline persistée
  dans le bundle (non destructif), rendu ensuite par render_create.
- 628 mouvements : frame-diff ffmpeg mesuré (gris 64x36) +
  ``motion_segments`` agent_072.
- 630/631 recherche vidéo/audio langage naturel : recherche
  lexicale TF accent-insensible (``search_segments`` agent_072) sur
  captions + métadonnées d'assets ; aucun embedding, dit tel quel.
- 632 classement : signaux réels probés (résolution, récence,
  étoiles/favori d'organisation, pertinence lexicale) +
  ``sort_media`` agent_072 ; ordre persisté en ``custom_order``.
- 633 résumé : extractif (``summarize_segments`` agent_072), aucun
  texte inventé.
- 634 moments forts : signaux mesurés (mouvement frame-diff,
  loudness RMS décodée, densité de parole des captions, silence) +
  ``extract_highlights`` agent_073, bobine MP4 rendue ffmpeg.
- 635/636/637 Shorts/Reels/TikToks : meilleur moment (ou fenêtre
  fournie), crop vertical 9:16 suivant le centroïde de mouvement
  mesuré, captions incrustées au-dessus de la zone sûre basse de la
  plateforme (``vertical_plan`` agent_073), MP4 rendu ffmpeg.
  Aucun envoi plateforme.

Chaque résultat porte ``algorithm`` {kind: deterministe_local,
cloud: false, llm: false}, ``matrix_id`` et ``limits_fr``.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import shutil
import subprocess
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.catalogue.agent_070.ai_edit_planner import (
    plan_from_prompt, plan_from_script, scenario_structure,
    script_outline, storyboard_from_scenes)
from yourcut.catalogue.agent_072.analysis_logic import (
    motion_segments, search_segments, sort_media, summarize_segments)
from yourcut.catalogue.agent_073.highlights import (
    PLATFORMS, Segment, extract_highlights, vertical_plan)
from yourcut.mcp.asset_import import _atomic_write_json

__all__ = ["AiLocalError", "OPERATIONS", "validate_operation",
           "execute_operation"]

TICKS = 254_016_000_000

OPERATIONS: dict[str, dict[str, Any]] = {
    "voice_translate": {"matrix_id": 607,
                        "algorithm": "dictionnaire FR<->EN local + "
                                     "flite (ffmpeg) aligné cues"},
    "script_generate": {"matrix_id": 610,
                        "algorithm": "gabarit beats agent_070"},
    "scenario_generate": {"matrix_id": 611,
                          "algorithm": "gabarit actes par genre "
                                       "agent_070"},
    "storyboard_generate": {"matrix_id": 612,
                            "algorithm": "panneaux agent_070 + "
                                         "rendu PNG PIL/ffmpeg"},
    "edit_from_prompt": {"matrix_id": 614,
                         "algorithm": "plan agent_070 borné "
                                      "durées probées, timeline "
                                      "persistée"},
    "edit_from_script": {"matrix_id": 615,
                         "algorithm": "plan agent_070 horodaté, "
                                      "timeline + captions "
                                      "persistées"},
    "motion_detect": {"matrix_id": 628,
                      "algorithm": "frame-diff ffmpeg mesuré + "
                                   "motion_segments agent_072"},
    "video_search": {"matrix_id": 630,
                     "algorithm": "recherche lexicale TF "
                                  "agent_072 (captions/tags)"},
    "audio_search": {"matrix_id": 631,
                     "algorithm": "recherche lexicale TF "
                                  "agent_072 (captions/tags)"},
    "media_sort": {"matrix_id": 632,
                   "algorithm": "signaux probés + sort_media "
                                "agent_072"},
    "video_summarize": {"matrix_id": 633,
                        "algorithm": "résumé extractif "
                                     "agent_072"},
    "highlights_extract": {"matrix_id": 634,
                           "algorithm": "signaux mesurés "
                                        "mouvement/RMS/parole + "
                                        "agent_073, bobine ffmpeg"},
    "shorts_create": {"matrix_id": 635,
                      "algorithm": "highlight + crop 9:16 "
                                   "centroïde mouvement + "
                                   "captions zone sûre, ffmpeg"},
    "reels_create": {"matrix_id": 636,
                     "algorithm": "highlight + crop 9:16 "
                                  "centroïde mouvement + "
                                  "captions zone sûre, ffmpeg"},
    "tiktok_create": {"matrix_id": 637,
                      "algorithm": "highlight + crop 9:16 "
                                   "centroïde mouvement + "
                                   "captions zone sûre, ffmpeg"},
}

_PLATFORM_FOR = {"shorts_create": ("shorts", "youtube"),
                 "reels_create": ("reels", "instagram"),
                 "tiktok_create": ("tiktok", "tiktok")}
_VIDEO_OPS = {"motion_detect", "highlights_extract", "shorts_create",
              "reels_create", "tiktok_create"}


class AiLocalError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> AiLocalError:
    return AiLocalError("invalid_argument", message)


# ---------------------------------------------------------------------------
# Bundle : captions, assets, persistance
# ---------------------------------------------------------------------------

def _cues(doc: Mapping, language: Optional[str] = None,
          strict: bool = False) -> list[dict]:
    tracks = [t for t in doc.get("captions") or []
              if isinstance(t, dict)]
    if language:
        exact = [t for t in tracks if t.get("language") == language]
        if exact or strict:
            tracks = exact
    out = []
    for track in tracks:
        for cue in track.get("cues") or []:
            if not isinstance(cue, dict) or not cue.get("text"):
                continue
            start = cue.get("start_ticks") or 0
            end = cue.get("end_ticks") or start
            out.append({
                "id": cue.get("id"),
                "language": track.get("language"),
                "start_s": round(start / TICKS, 3),
                "end_s": round(max(end, start) / TICKS, 3),
                "text": str(cue["text"]).strip()})
    out.sort(key=lambda c: (c["start_s"], c["end_s"]))
    return out


def _assets(doc: Mapping) -> list[dict]:
    return [a for a in doc.get("assets") or [] if isinstance(a, dict)]


def _persist(bundle: Path, doc: dict, params: Mapping,
             label: str) -> int:
    """Mutation bundle atomique : révision +1, historique append."""
    revision = doc.get("revision")
    new_revision = revision + 1 if isinstance(revision, int) \
        else revision
    doc["revision"] = new_revision
    history = doc.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_ai33_{params['ai_operation']}_{new_revision}",
            "revision_after": new_revision,
            "label": label,
            "created_at": datetime.now(timezone.utc).isoformat()})
    _atomic_write_json(bundle / "yourcut.json", doc)
    return new_revision


def _ffmpeg(args: list[str], *, timeout: int = 300) -> bytes:
    if not shutil.which("ffmpeg"):
        raise AiLocalError("engine_unavailable",
                           "ffmpeg absent : rendu local impossible.")
    proc = subprocess.run(["ffmpeg", "-y", "-v", "error", *args],
                          capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise AiLocalError(
            "engine_failed",
            "ffmpeg a échoué : "
            + proc.stderr.decode("utf-8", "replace")[-400:])
    return proc.stdout


def _has_flite() -> bool:
    if not shutil.which("ffmpeg"):
        return False
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-filters"],
                          capture_output=True, text=True, timeout=30)
    return " flite " in proc.stdout


# ---------------------------------------------------------------------------
# Signaux mesurés (ffmpeg décodage local borné)
# ---------------------------------------------------------------------------

def _motion_samples(path: Path, duration_s: float,
                    fps: float = 5.0) -> list[dict]:
    """Frame-diff gris 64x36 : score 0..1 + centroïde x du mouvement."""
    width, height = 64, 36
    raw = _ffmpeg(["-i", str(path), "-vf",
                   f"fps={fps},scale={width}:{height},format=gray",
                   "-f", "rawvideo", "-"], timeout=180)
    frame = width * height
    count = min(len(raw) // frame, int(duration_s * fps) + 2)
    samples = []
    prev = None
    for i in range(count):
        cur = raw[i * frame:(i + 1) * frame]
        if prev is None:
            score, cx = 0.0, 0.5
        else:
            total = 0
            weighted_x = 0.0
            for y in range(height):
                row = y * width
                for x in range(width):
                    diff = abs(cur[row + x] - prev[row + x])
                    total += diff
                    weighted_x += diff * x
            score = total / (frame * 255.0)
            cx = (weighted_x / total / (width - 1)) if total else 0.5
        samples.append({"t_s": round(i / fps, 3),
                        "score": round(min(1.0, score * 4.0), 4),
                        "raw_score": round(score, 4),
                        "centroid_x": round(cx, 4)})
        prev = cur
    return samples


def _audio_rms_windows(path: Path, duration_s: float,
                       window_s: float = 0.5) -> list[dict]:
    """RMS par fenêtre, décodage mono 8 kHz s16le borné."""
    raw = _ffmpeg(["-i", str(path), "-vn", "-ac", "1", "-ar", "8000",
                   "-f", "s16le", "-"], timeout=180)
    import array
    samples = array.array("h")
    samples.frombytes(raw[:len(raw) - len(raw) % 2])
    per = int(8000 * window_s)
    out = []
    for i in range(0, max(1, len(samples)), per):
        chunk = samples[i:i + per]
        if not chunk:
            break
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        out.append({"start_s": round(i / 8000, 3),
                    "end_s": round((i + len(chunk)) / 8000, 3),
                    "rms": round(rms / 32768.0, 4),
                    "silence": rms / 32768.0 < 0.01})
    return out


def _highlight_windows(doc: Mapping, path: Path, duration_s: float,
                       target_s: float) -> list[Segment]:
    """Fenêtres candidates scorées par signaux réels mesurés."""
    motion = _motion_samples(path, duration_s)
    try:
        rms = _audio_rms_windows(path, duration_s)
    except AiLocalError:
        rms = []
    cues = _cues(doc)
    max_rms = max((w["rms"] for w in rms), default=0.0) or 1.0
    segments = []
    step = max(0.5, target_s / 2.0)
    start = 0.0
    while start + min(target_s, duration_s) <= duration_s + 0.01:
        end = min(duration_s, start + target_s)
        if end - start < 0.5:
            break
        mvals = [s["score"] for s in motion
                 if start <= s["t_s"] < end]
        rvals = [w for w in rms
                 if w["start_s"] < end and w["end_s"] > start]
        words = sum(len(c["text"].split()) for c in cues
                    if c["start_s"] < end and c["end_s"] > start)
        segments.append(Segment(
            start_s=round(start, 3), end_s=round(end, 3),
            loudness=min(1.0, (sum(w["rms"] for w in rvals)
                               / max(1, len(rvals))) / max_rms),
            speech_density=min(1.0, words / max(1.0, (end - start))
                               / 3.0),
            scene_change=min(1.0, max(mvals) if mvals else 0.0),
            silence_ratio=(sum(1 for w in rvals if w["silence"])
                           / max(1, len(rvals))) if rvals else 0.0))
        start += step
    return segments


# ---------------------------------------------------------------------------
# 607 : dictionnaire FR<->EN borné
# ---------------------------------------------------------------------------

_PHRASES_FR_EN = {
    "bonjour a tous": "hello everyone",
    "bienvenue dans": "welcome to",
    "merci beaucoup": "thank you very much",
    "au revoir": "goodbye",
    "a bientot": "see you soon",
    "c est": "it is",
    "il y a": "there is",
    "aujourd hui": "today",
    "bonne chance": "good luck",
    "en direct": "live",
}
_WORDS_FR_EN = {
    "bonjour": "hello", "merci": "thanks", "bienvenue": "welcome",
    "video": "video", "montage": "editing", "musique": "music",
    "voix": "voice", "texte": "text", "image": "image",
    "chat": "cat", "chien": "dog", "maison": "house",
    "ville": "city", "jardin": "garden", "pluie": "rain",
    "soleil": "sun", "jour": "day", "nuit": "night",
    "matin": "morning", "soir": "evening", "monde": "world",
    "histoire": "story", "projet": "project", "travail": "work",
    "equipe": "team", "ami": "friend", "amis": "friends",
    "famille": "family", "enfant": "child", "homme": "man",
    "femme": "woman", "temps": "time", "annee": "year",
    "semaine": "week", "heure": "hour", "minute": "minute",
    "seconde": "second", "debut": "beginning", "fin": "end",
    "nouveau": "new", "nouvelle": "new", "grand": "big",
    "petit": "small", "beau": "beautiful", "bon": "good",
    "mauvais": "bad", "rapide": "fast", "lent": "slow",
    "fort": "strong", "premier": "first", "dernier": "last",
    "chaque": "each", "tous": "all", "tout": "all",
    "avec": "with", "sans": "without", "pour": "for",
    "dans": "in", "sur": "on", "sous": "under", "chez": "at",
    "vers": "towards", "entre": "between", "avant": "before",
    "apres": "after", "pendant": "during", "depuis": "since",
    "toujours": "always", "jamais": "never", "souvent": "often",
    "maintenant": "now", "demain": "tomorrow", "hier": "yesterday",
    "ici": "here", "la": "there", "comment": "how",
    "pourquoi": "why", "quand": "when", "qui": "who",
    "quoi": "what", "quel": "which", "vrai": "true",
    "faux": "false", "important": "important",
    "possible": "possible", "simple": "simple",
    "regarde": "look", "regardez": "look", "ecoute": "listen",
    "parle": "speaks", "dit": "says", "fait": "does",
    "faire": "to do", "aller": "to go", "venir": "to come",
    "voir": "to see", "savoir": "to know", "vouloir": "to want",
    "pouvoir": "can", "devoir": "must", "aimer": "to love",
    "jouer": "to play", "travailler": "to work",
    "commencer": "to start", "finir": "to finish",
    "montrer": "to show", "expliquer": "to explain",
    "apprendre": "to learn", "creer": "to create",
    "le": "the", "la": "the", "les": "the", "un": "a",
    "une": "a", "des": "some", "de": "of", "du": "of the",
    "et": "and", "ou": "or", "mais": "but", "donc": "so",
    "je": "i", "tu": "you", "il": "he", "elle": "she",
    "nous": "we", "vous": "you", "ils": "they",
    "mon": "my", "ton": "your", "son": "his",
    "ce": "this", "cette": "this", "ces": "these",
    "est": "is", "sont": "are", "suis": "am", "es": "are",
    "sommes": "are", "etes": "are", "ai": "have", "as": "have",
    "a": "has", "avons": "have", "avez": "have", "ont": "have",
    "ne": "not", "pas": "not", "plus": "more", "tres": "very",
    "bien": "well", "mal": "badly", "aussi": "also",
    "comme": "like", "si": "if", "que": "that", "qui": "who",
    "au": "to the", "aux": "to the", "en": "in",
    "volcan": "volcano", "volcans": "volcanoes",
    "montagne": "mountain", "riviere": "river", "mer": "sea",
    "ciel": "sky", "terre": "earth", "feu": "fire",
    "eau": "water", "air": "air", "lumiere": "light",
    "couleur": "color", "rouge": "red", "bleu": "blue",
    "vert": "green", "jaune": "yellow", "noir": "black",
    "blanc": "white", "violet": "purple",
    "ecole": "school", "livre": "book", "film": "movie",
    "jeu": "game", "sport": "sport", "cuisine": "kitchen",
    "voyage": "trip", "route": "road", "pont": "bridge",
    "arbre": "tree", "fleur": "flower", "animal": "animal",
    "oiseau": "bird", "poisson": "fish", "cheval": "horse",
    "joie": "joy", "peur": "fear", "amour": "love",
    "reve": "dream", "idee": "idea", "question": "question",
    "reponse": "answer", "exemple": "example",
    "probleme": "problem", "solution": "solution",
    "resultat": "result", "moment": "moment",
    "partie": "part", "point": "point", "cote": "side",
    "main": "hand", "oeil": "eye", "coeur": "heart",
    "tete": "head", "corps": "body",
    "lot": "batch", "test": "test", "reel": "real",
    "local": "local", "automatique": "automatic",
    "intelligent": "smart", "recherche": "search",
    "resume": "summary", "moment": "moment",
    "fort": "strong", "forts": "strong",
}
_WORDS_EN_FR = {}
for _fr, _en in _WORDS_FR_EN.items():
    _WORDS_EN_FR.setdefault(_en.split()[0], _fr)
_PHRASES_EN_FR = {v: k for k, v in _PHRASES_FR_EN.items()}


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", plain).strip()


def _translate(text: str, source: str, target: str) -> tuple[str, dict]:
    phrases = _PHRASES_FR_EN if source == "fr" else _PHRASES_EN_FR
    words = _WORDS_FR_EN if source == "fr" else _WORDS_EN_FR
    folded = " " + _fold(text) + " "
    for phrase in sorted(phrases, key=len, reverse=True):
        folded = folded.replace(f" {phrase} ", f" {phrases[phrase]} ")
    tokens = folded.split()
    out, known = [], 0
    for token in tokens:
        if token.isdigit():
            out.append(token)
            known += 1
        elif token in words:
            out.append(words[token])
            known += 1
        else:
            out.append(f"[{token}?]")
    translated = " ".join(out)
    if translated:
        translated = translated[0].upper() + translated[1:]
    coverage = round(known / len(tokens), 4) if tokens else 0.0
    return translated, {"tokens": len(tokens), "known": known,
                        "coverage": coverage}


def _srt(cues: list[dict]) -> str:
    def stamp(seconds: float) -> str:
        ms = int(round(max(0.0, seconds) * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    blocks = []
    for i, cue in enumerate(cues, 1):
        blocks.append(f"{i}\n{stamp(cue['start_s'])} --> "
                      f"{stamp(max(cue['end_s'], cue['start_s'] + 0.1))}"
                      f"\n{cue['text']}\n")
    return "\n".join(blocks)


def _ass(cues: list[dict], width: int, height: int,
         margin_v: int) -> str:
    def stamp(seconds: float) -> str:
        cs = int(round(max(0.0, seconds) * 100))
        h, cs = divmod(cs, 360000)
        m, cs = divmod(cs, 6000)
        s, cs = divmod(cs, 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"
    size = max(16, round(height * 0.035))
    lines = [
        "[Script Info]", "ScriptType: v4.00+",
        f"PlayResX: {width}", f"PlayResY: {height}", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding",
        f"Style: YourCutAI,DejaVu Sans,{size},&H00FFFFFF,"
        f"&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,"
        f"2,0,2,24,24,{margin_v},1", "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text"]
    for cue in cues:
        text = cue["text"].replace("{", "(").replace("}", ")") \
            .replace("\n", " ")
        lines.append(
            f"Dialogue: 0,{stamp(cue['start_s'])},"
            f"{stamp(max(cue['end_s'], cue['start_s'] + 0.1))},"
            f"YourCutAI,,0,0,0,,{text}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Validation avant approbation (aucune mutation, choix figés)
# ---------------------------------------------------------------------------

def validate_operation(params: dict, doc: Mapping,
                       resolve: Callable, probe: Callable) -> dict:
    """Contrôles métier + résolution assets. Retourne le dict assets.

    ``resolve(asset_id, kinds) -> (asset, rel, path)`` et
    ``probe(path)`` sont fournis par registry_tools (confinement,
    hash, ffprobe déjà branchés). Les choix dérivés déterministes
    sont figés dans params (``ai_frozen``) pour que l'approbation
    couvre exactement ce qui sera exécuté.
    """
    op = params["ai_operation"]
    assets: dict[str, Any] = {}
    text = (params.get("text") or "").strip()
    topic = (params.get("topic") or "").strip()

    if op in _PLATFORM_FOR:
        _platform, expected = _PLATFORM_FOR[op]
        if params.get("platform") != expected:
            raise _invalid(
                f"{op} : platform doit valoir {expected!r} "
                f"(reçu {params.get('platform')!r}).")
    if op in _VIDEO_OPS or op in ("video_summarize", "audio_search",
                                  "video_search", "storyboard_generate",
                                  "voice_translate"):
        asset_id = params.get("asset_id")
        if op in _VIDEO_OPS or op in ("video_summarize",
                                      "audio_search"):
            if not asset_id:
                raise _invalid(f"{op} : asset_id requis.")
        if asset_id:
            kinds = ("video",) if op in _VIDEO_OPS else \
                ("audio", "video")
            assets["source"] = resolve(asset_id, kinds)
            info = probe(assets["source"][2])
            assets["probe"] = info
            if op in _VIDEO_OPS and not info.video_codec:
                raise AiLocalError("media_unreadable",
                                   "Asset sans piste vidéo.")
            if op == "audio_search" and not info.audio_codec:
                raise AiLocalError("media_unreadable",
                                   "Asset sans piste audio.")
    if op in ("edit_from_prompt", "edit_from_script", "media_sort"):
        ids = params.get("asset_ids") or []
        if not ids:
            kinds = ("video", "audio") if op == "media_sort" \
                else ("video",)
            ids = [a["id"] for a in _assets(doc)
                   if a.get("kind") in kinds]
            params["asset_ids"] = ids
        if not ids:
            raise _invalid(f"{op} : aucun asset vidéo/audio.")
        resolved = {}
        for asset_id in ids:
            resolved[asset_id] = resolve(asset_id,
                                         ("video", "audio", "image"))
        assets["many"] = resolved

    if op == "voice_translate":
        source = params.get("source_language") or "fr"
        target = params.get("target_language") or "en"
        if source == target:
            raise _invalid("voice_translate : langues source et "
                           "cible identiques.")
        if params.get("preserve_voice"):
            raise _invalid(
                "voice_translate : préservation/clonage de voix non "
                "pris en charge (voix prédéfinie locale seulement, "
                "aucun consentement de clonage contourné).")
        cues = _cues(doc, source, strict=True)
        if not cues and text:
            lines = [ln.strip() for ln in text.splitlines()
                     if ln.strip()]
            cues = [{"start_s": round(i * 2.0, 3),
                     "end_s": round(i * 2.0 + 1.8, 3), "text": ln}
                    for i, ln in enumerate(lines)]
        if not cues:
            raise _invalid(
                "voice_translate : aucune caption source dans le "
                "bundle et aucun text fourni (transcription STT "
                "non inventée ; captions_generate provisionné ou "
                "text requis).")
        if target == "en" and not _has_flite():
            raise AiLocalError(
                "engine_unavailable",
                "voice_translate : filtre flite ffmpeg absent, "
                "voix locale anglaise impossible.")
        params["ai_frozen"] = {"source_language": source,
                               "target_language": target,
                               "cue_count": len(cues)}
    elif op == "script_generate":
        if not (topic or text):
            raise _invalid("script_generate : topic ou text requis.")
    elif op == "scenario_generate":
        if not (topic or text):
            raise _invalid("scenario_generate : topic ou text "
                           "(synopsis) requis.")
    elif op == "storyboard_generate":
        if not (_cues(doc) or text or topic):
            raise _invalid("storyboard_generate : captions, text "
                           "ou topic requis.")
    elif op == "edit_from_prompt":
        if len(text) < 3:
            raise _invalid("edit_from_prompt : text (prompt) requis.")
    elif op == "edit_from_script":
        if not text:
            raise _invalid("edit_from_script : text (script) requis.")
    elif op in ("video_search", "audio_search"):
        if len(text) < 2:
            raise _invalid(f"{op} : text (requête) requis.")
        if not _cues(doc) and not _assets(doc):
            raise _invalid(f"{op} : rien à indexer (ni captions "
                           "ni assets).")
    elif op == "video_summarize":
        if not _cues(doc):
            raise _invalid("video_summarize : aucune caption à "
                           "résumer (résumé extractif, texte non "
                           "inventé).")
    elif op in ("shorts_create", "reels_create", "tiktok_create"):
        width = params.get("width") or 1080
        height = params.get("height") or 1920
        if width % 2 or height % 2:
            raise _invalid(f"{op} : width/height pairs requis.")
        if abs(width / height - 9 / 16) > 0.02:
            raise _invalid(f"{op} : format 9:16 requis "
                           f"(reçu {width}x{height}).")
        start, end = params.get("start_s"), params.get("end_s")
        if (start is None) != (end is None):
            raise _invalid(f"{op} : start_s et end_s ensemble.")
        if start is not None and not 0 <= start < end:
            raise _invalid(f"{op} : fenêtre start_s/end_s invalide.")
        duration = assets["probe"].duration_s
        if end is not None and end > duration + 0.05:
            raise _invalid(f"{op} : end_s au-delà de la durée "
                           f"({duration:.3f} s).")
    elif op == "highlights_extract":
        if assets["probe"].duration_s < 1.0:
            raise _invalid("highlights_extract : asset trop court.")
    return assets


# ---------------------------------------------------------------------------
# Exécution (après approbation signée)
# ---------------------------------------------------------------------------

def _result(op: str, artifacts: list[dict], payload: dict,
            limits: list[str]) -> dict:
    meta = OPERATIONS[op]
    return {
        "ai_operation": op,
        "matrix_id": meta["matrix_id"],
        "algorithm": {"kind": "deterministe_local",
                      "name": meta["algorithm"],
                      "cloud": False, "llm": False},
        "artifact": artifacts[0] if artifacts else None,
        "artifacts": artifacts,
        "result": payload,
        "limits_fr": limits,
        "published": False,
    }


def _write_json(work: Path, name: str, payload: Mapping) -> Path:
    path = work / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def execute_operation(params: dict, bundle: Path, doc: dict,
                      assets: dict, work: Path,
                      publish: Callable) -> dict:
    """Exécute l'opération approuvée ; ``publish(path, kind, fmt,
    measurements) -> artifact`` publie dans bundle/exports/."""
    op = params["ai_operation"]
    text = (params.get("text") or "").strip()
    topic = (params.get("topic") or "").strip()
    language = params.get("language") or "fr"
    limit = params.get("limit") or 10
    handler = _HANDLERS[op]
    try:
        return handler(params, bundle, doc, assets, work, publish,
                       text=text, topic=topic, language=language,
                       limit=limit)
    except ValueError as exc:
        raise _invalid(f"{op} : {exc}") from exc


def _op_voice_translate(params, bundle, doc, assets, work, publish,
                        **kw):
    frozen = params.get("ai_frozen") or {}
    source = frozen.get("source_language") or \
        params.get("source_language") or "fr"
    target = frozen.get("target_language") or \
        params.get("target_language") or "en"
    cues = _cues(doc, source, strict=True)
    if not cues and kw["text"]:
        lines = [ln.strip() for ln in kw["text"].splitlines()
                 if ln.strip()]
        cues = [{"start_s": round(i * 2.0, 3),
                 "end_s": round(i * 2.0 + 1.8, 3), "text": ln}
                for i, ln in enumerate(lines)]
    translated, coverages = [], []
    for cue in cues:
        text_out, stats = _translate(cue["text"], source, target)
        translated.append({**cue, "text": text_out,
                           "source_text": cue["text"]})
        coverages.append(stats)
    total_tokens = sum(c["tokens"] for c in coverages)
    known = sum(c["known"] for c in coverages)
    coverage = round(known / total_tokens, 4) if total_tokens else 0.0
    artifacts = []
    srt_path = work / "traduction.srt"
    srt_path.write_text(_srt(translated), encoding="utf-8")
    artifacts.append(publish(srt_path, "voice_translate_srt", "srt",
                             {"coverage": coverage,
                              "cue_count": len(translated)}))
    voice_status = "unavailable_local_fr_tts"
    wav_info = None
    if target == "en":
        total_s = max(c["end_s"] for c in translated)
        inputs, filters = [], []
        for i, cue in enumerate(translated):
            spoken = re.sub(r"\[(.*?)\?\]", r"\1", cue["text"])
            txt = work / f"cue_{i}.txt"
            txt.write_text(spoken, encoding="utf-8")
            inputs += ["-f", "lavfi", "-i",
                       f"flite=textfile={txt}:voice=slt"]
            delay = int(cue["start_s"] * 1000)
            filters.append(
                f"[{i}:a]aresample=48000,adelay={delay}:all=1,"
                f"apad=whole_dur={total_s:.3f}[a{i}]")
        mix = "".join(f"[a{i}]" for i in range(len(translated)))
        filters.append(f"{mix}amix=inputs={len(translated)}:"
                       "normalize=0,alimiter=limit=0.95[out]")
        wav_path = work / "voix_traduite.wav"
        _ffmpeg([*inputs, "-filter_complex", ";".join(filters),
                 "-map", "[out]", "-t", f"{total_s:.3f}",
                 "-c:a", "pcm_s16le", str(wav_path)])
        rms = _audio_rms_windows(wav_path, total_s)
        wav_info = {"duration_s": round(total_s, 3),
                    "voice": "flite:slt (prédéfinie, aucun clonage)",
                    "max_rms": max((w["rms"] for w in rms),
                                   default=0.0)}
        artifacts.append(publish(wav_path, "voice_translate_wav",
                                 "wav", wav_info))
        voice_status = "flite_local_en"
        if assets.get("source") and \
                assets["source"][0].get("kind") == "video":
            dubbed = work / "video_doublee.mp4"
            _ffmpeg(["-i", str(assets["source"][2]), "-i",
                     str(wav_path), "-map", "0:v", "-map", "1:a",
                     "-c:v", "copy", "-c:a", "aac", "-shortest",
                     str(dubbed)])
            artifacts.append(publish(dubbed, "voice_translate_mp4",
                                     "mp4", wav_info))
    # Persistance : piste captions traduite dans le bundle.
    new_doc = copy.deepcopy(doc)
    track_id = f"cap_ai33_{target}_{params['expected_revision']}"
    new_doc.setdefault("captions", []).append({
        "id": track_id, "language": target,
        "name": f"Traduction locale {source}->{target} (lot33)",
        "cues": [{"id": f"cue_ai33_{i}",
                  "start_ticks": int(c["start_s"] * TICKS),
                  "end_ticks": int(c["end_s"] * TICKS),
                  "text": c["text"]}
                 for i, c in enumerate(translated)]})
    revision = _persist(bundle, new_doc, params,
                        f"Traduction vocale locale {source}->{target}")
    report = {"source_language": source, "target_language": target,
              "coverage": coverage, "cue_count": len(translated),
              "cues": translated, "voice_status": voice_status,
              "wav": wav_info, "caption_track_id": track_id,
              "revision": revision}
    artifacts.append(publish(
        _write_json(work, "traduction.json", report),
        "voice_translate_report", "json", {"coverage": coverage}))
    return _result("voice_translate", artifacts, report, [
        "Dictionnaire FR<->EN borné : mots inconnus marqués [mot?], "
        "couverture rapportée, grammaire non garantie.",
        "Source = captions existantes du bundle (aucun STT inventé).",
        "Voix flite anglaise prédéfinie, aucun clonage ni "
        "préservation de la voix d'origine.",
        "Cible FR : SRT traduit seulement (TTS FR local absent).",
    ])


_BEAT_LINES = {
    "accroche": "Aujourd'hui, on parle de {topic}. Restez jusqu'au "
                "bout, le meilleur arrive à la fin.",
    "contexte": "D'abord le contexte : {topic}, pourquoi c'est "
                "important maintenant.",
    "developpement": "Entrons dans le détail de {topic}, point par "
                     "point, avec des exemples concrets.",
    "climax": "Le moment clé sur {topic} : ce que presque "
              "personne ne montre.",
    "conclusion": "Pour conclure sur {topic} : l'essentiel à "
                  "retenir et la suite au prochain épisode.",
}
_BEAT_SHOTS = {"accroche": "plan serré, regard caméra",
               "contexte": "plan large, décor visible",
               "developpement": "plan moyen + inserts",
               "climax": "plan serré, zoom lent",
               "conclusion": "plan moyen, sourire, appel à l'action"}


def _op_script_generate(params, bundle, doc, assets, work, publish,
                        **kw):
    topic = kw["topic"] or kw["text"]
    duration = params.get("duration_s") or 60
    outline = script_outline(topic, duration,
                             tone=params.get("style") or "neutre",
                             language=kw["language"])
    lines = [f"# Script — {topic}", "",
             f"Durée cible : {duration} s · langue : "
             f"{kw['language']} · gabarit déterministe local "
             "(aucun LLM), à relire et personnaliser.", ""]
    beats = []
    for beat in outline["beats"]:
        dialogue = _BEAT_LINES[beat["beat"]].format(topic=topic)
        beats.append({**beat, "dialogue": dialogue,
                      "shot": _BEAT_SHOTS[beat["beat"]]})
        lines += [f"## {beat['beat']} "
                  f"({beat['start_s']:.0f}s, "
                  f"{beat['duration_s']:.0f}s)",
                  f"Plan : {_BEAT_SHOTS[beat['beat']]}",
                  f"« {dialogue} »", ""]
    md = work / "script.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    payload = {"topic": topic, "duration_s": duration,
               "beats": beats}
    artifacts = [publish(md, "ai_script", "md",
                         {"beat_count": len(beats)}),
                 publish(_write_json(work, "script.json", payload),
                         "ai_script_json", "json", {})]
    return _result("script_generate", artifacts, payload, [
        "Gabarit beats déterministe : dialogues types à réécrire, "
        "aucune génération LLM."])


_GENRE_ACTS = {
    "drame": [("Situation initiale", "Présenter le personnage et "
               "son manque"),
              ("Élément perturbateur", "L'événement qui change tout"),
              ("Péripéties", "Obstacles croissants, choix difficiles"),
              ("Climax", "Confrontation décisive"),
              ("Dénouement", "Nouvel équilibre, leçon du parcours")],
    "comedie": [("Situation", "Personnage et défaut comique"),
                ("Malentendu", "Le quiproquo s'installe"),
                ("Escalade", "Situations absurdes en chaîne"),
                ("Climax", "Le malentendu explose en public"),
                ("Résolution", "Tout s'explique, rire final")],
    "documentaire": [("Accroche", "Question centrale du film"),
                     ("Contexte", "Faits, chiffres, terrain"),
                     ("Témoignages", "Voix des personnes concernées"),
                     ("Analyse", "Causes et conséquences"),
                     ("Ouverture", "Perspectives et appel")],
    "action": [("Mission", "Objectif et enjeu immédiat"),
               ("Complication", "L'adversaire prend l'avantage"),
               ("Course-poursuite", "Action centrale"),
               ("Affrontement", "Duel final"),
               ("Épilogue", "Retour au calme, suite possible")],
    "educatif": [("Question", "Le problème posé simplement"),
                 ("Concepts", "Notions clés une par une"),
                 ("Exemples", "Cas concrets guidés"),
                 ("Exercice", "Application par le spectateur"),
                 ("Synthèse", "Récapitulatif et ressources")],
}


def _op_scenario_generate(params, bundle, doc, assets, work, publish,
                          **kw):
    title = kw["topic"] or kw["text"].splitlines()[0][:120]
    synopsis = kw["text"] or kw["topic"]
    genre = params.get("genre") or "drame"
    duration = params.get("duration_s") or 300
    template = _GENRE_ACTS[genre]
    weights = [0.15, 0.15, 0.35, 0.2, 0.15]
    acts = [{"title": name,
             "objective": f"{objective} — {synopsis[:200]}",
             "duration_s": round(duration * w, 1)}
            for (name, objective), w in zip(template, weights)]
    scenario = scenario_structure(title, acts)
    lines = [f"# Scénario — {title}", "",
             f"Genre : {genre} · durée cible : {duration} s · "
             "gabarit déterministe local (aucun LLM).", "",
             f"Synopsis fourni : {synopsis}", ""]
    for act in scenario["acts"]:
        lines += [f"## Acte {act['act']} — {act['title']} "
                  f"({act['duration_s']:.0f}s)",
                  act["objective"], ""]
    md = work / "scenario.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    payload = {"title": title, "genre": genre, "synopsis": synopsis,
               **scenario}
    artifacts = [publish(md, "ai_scenario", "md",
                         {"act_count": len(acts)}),
                 publish(_write_json(work, "scenario.json", payload),
                         "ai_scenario_json", "json", {})]
    return _result("scenario_generate", artifacts, payload, [
        "Structure d'actes par gabarit de genre : objectifs types "
        "branchés sur le synopsis fourni, aucun LLM."])


def _op_storyboard_generate(params, bundle, doc, assets, work,
                            publish, **kw):
    cues = _cues(doc)
    if kw["text"]:
        scenes = [{"description": ln.strip(), "duration_s": 3}
                  for ln in kw["text"].splitlines() if ln.strip()]
    elif cues:
        scenes = [{"description": c["text"],
                   "duration_s": max(0.5, c["end_s"] - c["start_s"])}
                  for c in cues[:12]]
    else:
        outline = script_outline(kw["topic"],
                                 params.get("duration_s") or 60)
        scenes = [{"description": b["prompt"],
                   "duration_s": b["duration_s"]}
                  for b in outline["beats"]]
    if assets.get("source"):
        for scene in scenes:
            scene["asset_id"] = params["asset_id"]
    board = storyboard_from_scenes(scenes[:12])
    # Rendu PNG : grille de panneaux, image extraite si asset vidéo.
    from PIL import Image, ImageDraw, ImageFont
    panels = board["panels"]
    cols = 3
    rows = math.ceil(len(panels) / cols)
    pw, ph = 420, 300
    sheet = Image.new("RGB", (cols * pw, rows * ph), (24, 24, 36))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
        small = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
    except OSError:
        font = small = ImageFont.load_default()
    frames_used = 0
    for i, panel in enumerate(panels):
        x, y = (i % cols) * pw, (i // cols) * ph
        if assets.get("source"):
            frame = work / f"panel_{i}.png"
            try:
                _ffmpeg(["-ss", f"{panel['start_s']:.2f}", "-i",
                         str(assets["source"][2]), "-frames:v", "1",
                         "-vf", "scale=400:200", str(frame)])
                sheet.paste(Image.open(frame).convert("RGB"),
                            (x + 10, y + 10))
                frames_used += 1
            except AiLocalError:
                pass
        draw.rectangle([x + 10, y + 218, x + pw - 10, y + ph - 10],
                       fill=(38, 38, 56))
        draw.text((x + 18, y + 224),
                  f"#{panel['panel']} {panel['start_s']:.1f}s "
                  f"{panel['shot']}", fill=(255, 220, 120),
                  font=small)
        desc = panel["description"][:90]
        wrapped = [desc[j:j + 38] for j in range(0, len(desc), 38)]
        for j, line in enumerate(wrapped[:3]):
            draw.text((x + 18, y + 248 + j * 18), line,
                      fill=(235, 235, 245), font=small)
    png = work / "storyboard.png"
    sheet.save(png)
    payload = {**board, "frames_extracted": frames_used}
    artifacts = [publish(png, "ai_storyboard", "png",
                         {"panel_count": len(panels),
                          "frames_extracted": frames_used}),
                 publish(_write_json(work, "storyboard.json",
                                     payload),
                         "ai_storyboard_json", "json", {})]
    return _result("storyboard_generate", artifacts, payload, [
        "Panneaux gabarit + images extraites de l'asset si fourni ; "
        "aucune image générée par modèle."])


def _apply_timeline(bundle, doc, params, clips, name,
                    caption_cues=None):
    new_doc = copy.deepcopy(doc)
    timeline_id = (f"tl_ai33_{params['ai_operation']}_"
                   f"{params['expected_revision']}")
    new_doc.setdefault("timelines", []).append({
        "id": timeline_id, "name": name,
        "sequence_id": f"seq_{timeline_id}", "clips": clips})
    track_id = None
    if caption_cues:
        track_id = f"cap_ai33_edit_{params['expected_revision']}"
        new_doc.setdefault("captions", []).append({
            "id": track_id, "language": params.get("language")
            or "fr", "name": name,
            "cues": [{"id": f"cue_ai33_edit_{i}",
                      "start_ticks": int(c["start_s"] * TICKS),
                      "end_ticks": int(c["end_s"] * TICKS),
                      "text": c["text"]}
                     for i, c in enumerate(caption_cues)]})
    revision = _persist(bundle, new_doc, params, name)
    return timeline_id, track_id, revision


def _clips_from_plan(plan_ops, assets, probe_cache):
    clips, cursor = [], 0.0
    for i, op in enumerate(plan_ops):
        asset_id = op.get("asset_id")
        if not asset_id or asset_id not in assets["many"]:
            continue
        duration = min(float(op["duration_s"]),
                       probe_cache[asset_id])
        if duration <= 0.05:
            continue
        source_in = (cursor % max(0.1, probe_cache[asset_id]
                                  - duration)) \
            if probe_cache[asset_id] > duration else 0.0
        clips.append({
            "id": f"clip_ai33_{i}", "track": "V1",
            "asset": asset_id,
            "start_ticks": int(cursor * TICKS),
            "source_in_ticks": int(source_in * TICKS),
            "duration_ticks": int(duration * TICKS),
            "speed": 1, "effects": [], "gain_db": 0})
        cursor += duration
    return clips, round(cursor, 3)


def _probe_many(assets, probe_fn=None):
    return assets.get("durations") or {}


def _op_edit_from_prompt(params, bundle, doc, assets, work, publish,
                         **kw):
    prompt = kw["text"]
    style = params.get("style")
    if not style:
        folded = _fold(prompt)
        style = next((s for s in ("rapide", "calme", "dynamique",
                                  "documentaire") if s in folded),
                     "rapide")
    duration = params.get("duration_s")
    if not duration:
        match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:s|sec|secondes)",
                          prompt.lower())
        duration = float(match.group(1).replace(",", ".")) \
            if match else 30
    duration = max(5.0, min(3600.0, float(duration)))
    # Pertinence lexicale prompt vs nom/tags : ordre déterministe.
    prompt_tokens = set(_fold(prompt).split())
    by_id = {a["id"]: a for a in _assets(doc)}

    def relevance(asset_id):
        asset = by_id.get(asset_id) or {}
        org = asset.get("organization") or {}
        hay = _fold(" ".join([str(asset.get("name") or ""),
                              " ".join(org.get("tags") or [])]))
        return -len(prompt_tokens & set(hay.split())), asset_id
    ordered = sorted(params["asset_ids"], key=relevance)
    plan = plan_from_prompt(prompt, ordered, style, duration)
    durations = assets["durations"]
    clips, total = _clips_from_plan(plan["operations"], assets,
                                    durations)
    if not clips:
        raise _invalid("edit_from_prompt : aucun clip applicable "
                       "(assets trop courts ?).")
    timeline_id, _track, revision = _apply_timeline(
        bundle, doc, params, clips,
        f"Montage prompt local : {prompt[:60]}")
    payload = {"prompt": prompt, "style": style,
               "target_duration_s": duration,
               "asset_order": ordered, "plan": plan,
               "timeline_id": timeline_id, "clip_count": len(clips),
               "duration_s": total, "revision": revision}
    artifacts = [publish(_write_json(work, "montage_prompt.json",
                                     payload),
                         "ai_edit_prompt", "json",
                         {"clip_count": len(clips)})]
    return _result("edit_from_prompt", artifacts, payload, [
        "Prompt interprété par mots-clés (style/durée/pertinence "
        "lexicale des noms d'assets), aucun LLM.",
        "Nouvelle timeline persistée, montage existant intact ; "
        "rendu via render_create timeline_id."])


def _op_edit_from_script(params, bundle, doc, assets, work, publish,
                         **kw):
    plan = plan_from_script(kw["text"], params["asset_ids"],
                            seconds_per_line=params.get(
                                "duration_s") or 3.0)
    clips, total = _clips_from_plan(plan["operations"], assets,
                                    assets["durations"])
    if not clips:
        raise _invalid("edit_from_script : aucun clip applicable.")
    cues = [{"start_s": op["start_s"],
             "end_s": op["start_s"] + op["duration_s"],
             "text": (f"{op['speaker']}: {op['text']}"
                      if op.get("speaker") else op["text"])}
            for op in plan["operations"]]
    timeline_id, track_id, revision = _apply_timeline(
        bundle, doc, params, clips, "Montage script local",
        caption_cues=cues)
    payload = {"plan": plan, "timeline_id": timeline_id,
               "caption_track_id": track_id,
               "clip_count": len(clips), "duration_s": total,
               "revision": revision}
    artifacts = [publish(_write_json(work, "montage_script.json",
                                     payload),
                         "ai_edit_script", "json",
                         {"clip_count": len(clips)})]
    return _result("edit_from_script", artifacts, payload, [
        "Alignement script = horodatages [s] du script ou "
        "secondes/ligne, aucune reconnaissance vocale.",
        "Nouvelle timeline + piste captions persistées."])


def _op_motion_detect(params, bundle, doc, assets, work, publish,
                      **kw):
    info = assets["probe"]
    samples = _motion_samples(assets["source"][2], info.duration_s)
    threshold = params.get("threshold") or 0.08
    segments = motion_segments(params["asset_id"], samples,
                               threshold=threshold,
                               min_duration_s=0.2)
    payload = {"asset_id": params["asset_id"],
               "duration_s": info.duration_s,
               "threshold": threshold,
               "sample_count": len(samples),
               "max_score": max((s["score"] for s in samples),
                                default=0.0),
               "segments": segments,
               "samples": samples[:500]}
    artifacts = [publish(_write_json(work, "mouvements.json",
                                     payload),
                         "ai_motion", "json",
                         {"segment_count": len(segments)})]
    return _result("motion_detect", artifacts, payload, [
        "Frame-diff global 64x36 : détecte le changement d'image, "
        "pas d'objet ni de personne identifiés."])


def _search(op, params, bundle, doc, assets, work, publish, **kw):
    kind = "video" if op == "video_search" else "audio"
    cues = _cues(doc)
    segments = []
    fallback = params.get("asset_id") or next(
        (a["id"] for a in _assets(doc) if a.get("kind") == kind),
        None)
    for cue in cues:
        if fallback:
            segments.append({
                "asset_id": fallback, "start_s": cue["start_s"],
                "end_s": cue["end_s"], "text": cue["text"],
                "tags": [], "media_kind": kind})
    for asset in _assets(doc):
        if asset.get("kind") != kind:
            continue
        org = asset.get("organization") or {}
        segments.append({
            "asset_id": asset["id"], "start_s": 0.0, "end_s": 0.0,
            "text": str(asset.get("name") or ""),
            "tags": list(org.get("tags") or [])
            + list(org.get("collections") or [])
            + ([org["folder"]] if org.get("folder") else [])
            + ([org["note"]] if org.get("note") else []),
            "media_kind": kind})
    hits = search_segments(kw["text"], segments, media_kind=kind,
                           limit=kw["limit"])
    payload = {"query": kw["text"], "media_kind": kind,
               "indexed_segments": len(segments), "hits": hits}
    artifacts = [publish(_write_json(work, f"recherche_{kind}.json",
                                     payload),
                         f"ai_{kind}_search", "json",
                         {"hit_count": len(hits)})]
    return _result(op, artifacts, payload, [
        "Recherche lexicale TF accent-insensible sur captions + "
        "noms/tags/notes ; aucun embedding sémantique, aucun "
        "modèle vision/audio."])


def _op_media_sort(params, bundle, doc, assets, work, publish, **kw):
    by_id = {a["id"]: a for a in _assets(doc)}
    query_tokens = set(_fold(kw["text"]).split()) if kw["text"] \
        else set()
    items, detail = [], {}
    mtimes = []
    for asset_id in params["asset_ids"]:
        path = assets["many"][asset_id][2]
        mtimes.append(path.stat().st_mtime)
    lo, hi = min(mtimes), max(mtimes)
    max_pixels = 1.0
    probes = {}
    for asset_id in params["asset_ids"]:
        info = assets["probes"][asset_id]
        probes[asset_id] = info
        max_pixels = max(max_pixels,
                         (info.width or 0) * (info.height or 0))
    for asset_id in params["asset_ids"]:
        asset = by_id.get(asset_id) or {}
        org = asset.get("organization") or {}
        info = probes[asset_id]
        quality = ((info.width or 0) * (info.height or 0)
                   / max_pixels) if info.width else 0.3
        hay = set(_fold(" ".join(
            [str(asset.get("name") or "")]
            + list(org.get("tags") or []))).split())
        relevance = (len(query_tokens & hay)
                     / max(1, len(query_tokens))) if query_tokens \
            else (0.5 + 0.1 * (org.get("rating") or 0)
                  + (0.2 if org.get("favorite") else 0.0))
        recency = ((assets["many"][asset_id][2].stat().st_mtime - lo)
                   / (hi - lo)) if hi > lo else 0.5
        item = {"asset_id": asset_id,
                "quality": round(min(1.0, quality), 4),
                "relevance": round(min(1.0, relevance), 4),
                "recency": round(recency, 4),
                "duration_s": info.duration_s or 0.0}
        items.append(item)
        detail[asset_id] = item
    ranked = sort_media(items)
    for entry in ranked:
        entry["signals"] = detail[entry["asset_id"]]
    # Persistance : custom_order = rang, relu par asset_list.
    new_doc = copy.deepcopy(doc)
    order = {e["asset_id"]: i for i, e in enumerate(ranked)}
    for asset in new_doc.get("assets") or []:
        if asset.get("id") in order:
            org = asset.get("organization") \
                if isinstance(asset.get("organization"), dict) \
                else {}
            org["custom_order"] = order[asset["id"]]
            asset["organization"] = org
    revision = _persist(bundle, new_doc, params,
                        "Classement médias local (lot33)")
    payload = {"query": kw["text"] or None, "ranked": ranked,
               "revision": revision}
    artifacts = [publish(_write_json(work, "classement.json",
                                     payload),
                         "ai_media_sort", "json",
                         {"count": len(ranked)})]
    return _result("media_sort", artifacts, payload, [
        "Score pondéré qualité 0.4 / pertinence 0.4 / récence 0.2 "
        "sur signaux probés ; sans requête, pertinence = étoiles/"
        "favori d'organisation."])


def _op_video_summarize(params, bundle, doc, assets, work, publish,
                        **kw):
    cues = _cues(doc)
    summary = summarize_segments(params["asset_id"], cues,
                                 max_items=kw["limit"])
    chapters, current = [], None
    for cue in cues:
        if current is None or cue["start_s"] - current["end_s"] > 5:
            current = {"start_s": cue["start_s"],
                       "end_s": cue["end_s"],
                       "title": cue["text"][:60]}
            chapters.append(current)
        else:
            current["end_s"] = cue["end_s"]
    lines = [f"# Résumé extractif — {params['asset_id']}", "",
             summary["summary"], "", "## Chapitres (pauses > 5 s)"]
    for chapter in chapters:
        lines.append(f"- {chapter['start_s']:.1f}s "
                     f"{chapter['title']}")
    md = work / "resume.md"
    md.write_text("\n".join(lines), encoding="utf-8")
    payload = {**summary, "chapters": chapters,
               "cue_count": len(cues)}
    artifacts = [publish(md, "ai_summary", "md",
                         {"cue_count": len(cues)}),
                 publish(_write_json(work, "resume.json", payload),
                         "ai_summary_json", "json", {})]
    return _result("video_summarize", artifacts, payload, [
        "Résumé extractif : phrases de captions sélectionnées par "
        "centralité lexicale, aucun texte réécrit/inventé."])


def _best_highlights(params, doc, assets, max_clips):
    info = assets["probe"]
    target = params.get("duration_s") or 4.0
    target = min(float(target), info.duration_s)
    windows = _highlight_windows(doc, assets["source"][2],
                                 info.duration_s, target)
    result = extract_highlights(
        params["asset_id"], windows, max_clips=max_clips,
        min_duration_s=min(1.0, target), max_duration_s=target + 0.1,
        min_gap_s=0.5)
    return result, windows


def _op_highlights_extract(params, bundle, doc, assets, work,
                           publish, **kw):
    result, windows = _best_highlights(params, doc, assets,
                                       kw["limit"])
    highlights = result["highlights"]
    artifacts = []
    reel_info = None
    if highlights:
        inputs, filters = [], []
        for i, hl in enumerate(highlights):
            inputs += ["-i", str(assets["source"][2])]
            filters.append(
                f"[{i}:v]trim=start={hl['start_s']}:"
                f"end={hl['end_s']},setpts=PTS-STARTPTS,"
                "scale=640:360:force_original_aspect_ratio=decrease,"
                "pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                f"fps=30[v{i}]")
            if assets["probe"].audio_codec:
                filters.append(
                    f"[{i}:a]atrim=start={hl['start_s']}:"
                    f"end={hl['end_s']},asetpts=PTS-STARTPTS[a{i}]")
        n = len(highlights)
        if assets["probe"].audio_codec:
            concat_in = "".join(f"[v{i}][a{i}]" for i in range(n))
            filters.append(f"{concat_in}concat=n={n}:v=1:a=1"
                           "[vout][aout]")
            maps = ["-map", "[vout]", "-map", "[aout]",
                    "-c:a", "aac"]
        else:
            concat_in = "".join(f"[v{i}]" for i in range(n))
            filters.append(f"{concat_in}concat=n={n}:v=1:a=0[vout]")
            maps = ["-map", "[vout]"]
        reel = work / "moments_forts.mp4"
        _ffmpeg([*inputs, "-filter_complex", ";".join(filters),
                 *maps, "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 str(reel)])
        reel_info = {"duration_s": round(
            sum(h["duration_s"] for h in highlights), 3),
            "clip_count": n}
        artifacts.append(publish(reel, "ai_highlights_reel", "mp4",
                                 reel_info))
    payload = {**result, "windows_scored": len(windows),
               "reel": reel_info}
    artifacts.append(publish(
        _write_json(work, "moments_forts.json", payload),
        "ai_highlights", "json",
        {"highlight_count": len(highlights)}))
    return _result("highlights_extract", artifacts, payload, [
        "Score = 0.35 loudness RMS + 0.35 densité parole captions "
        "+ 0.30 mouvement max - 0.50 silence (agent_073), fenêtres "
        "mesurées localement."])


def _op_vertical(op, params, bundle, doc, assets, work, publish,
                 **kw):
    platform, _expected = _PLATFORM_FOR[op]
    info = assets["probe"]
    if params.get("start_s") is not None:
        start, end = params["start_s"], params["end_s"]
        chosen = {"start_s": start, "end_s": end,
                  "duration_s": round(end - start, 3),
                  "source": "fenêtre fournie"}
    else:
        result, _windows = _best_highlights(params, doc, assets, 1)
        if not result["highlights"]:
            raise _invalid(f"{op} : aucun moment candidat.")
        hl = result["highlights"][0]
        start, end = hl["start_s"], hl["end_s"]
        chosen = {**hl, "source": "meilleur moment mesuré"}
    plan = vertical_plan(params["asset_id"], platform,
                         {"start_s": start, "end_s": end})
    width = params.get("width") or plan["width"]
    height = params.get("height") or plan["height"]
    # Centroïde de mouvement moyen sur la fenêtre -> crop x.
    samples = _motion_samples(assets["source"][2], info.duration_s)
    in_window = [s for s in samples if start <= s["t_s"] < end]
    weighted = sum(s["centroid_x"] * s["score"] for s in in_window)
    weight = sum(s["score"] for s in in_window)
    centroid_x = weighted / weight if weight else 0.5
    src_w, src_h = info.width or 320, info.height or 180
    crop_w = int(min(src_w, src_h * 9 / 16)) // 2 * 2
    crop_x = int(min(max(centroid_x * src_w - crop_w / 2, 0),
                     src_w - crop_w)) // 2 * 2
    cues = [{**c, "start_s": round(c["start_s"] - start, 3),
             "end_s": round(c["end_s"] - start, 3)}
            for c in _cues(doc)
            if c["start_s"] < end and c["end_s"] > start]
    for cue in cues:
        cue["start_s"] = max(0.0, cue["start_s"])
        cue["end_s"] = min(end - start, cue["end_s"])
    safe_bottom = round(plan["safe_zone_px"]["bottom"]
                        * height / plan["height"])
    ass_path = work / f"{platform}.ass"
    ass_path.write_text(_ass(cues, width, height,
                             safe_bottom + 24), encoding="utf-8")
    out = work / f"{platform}.mp4"
    vf = (f"trim=start={start}:end={end},setpts=PTS-STARTPTS,"
          f"crop={crop_w}:{src_h}:{crop_x}:0,"
          f"scale={width}:{height},setsar=1,fps=30")
    if cues:
        vf += f",subtitles={ass_path}:charenc=UTF-8"
    args = ["-i", str(assets["source"][2]), "-vf", vf,
            "-map", "0:v", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if info.audio_codec:
        args += ["-af", f"atrim=start={start}:end={end},"
                        "asetpts=PTS-STARTPTS",
                 "-map", "0:a", "-c:a", "aac"]
    args += ["-t", f"{end - start:.3f}", str(out)]
    _ffmpeg(args)
    payload = {"platform": platform, "plan": plan, "chosen": chosen,
               "width": width, "height": height,
               "crop": {"x": crop_x, "width": crop_w,
                        "centroid_x": round(centroid_x, 4)},
               "captions_burned": len(cues),
               "safe_zone_px_scaled": {
                   "top": round(plan["safe_zone_px"]["top"]
                                * height / plan["height"]),
                   "bottom": safe_bottom}}
    artifacts = [publish(out, f"ai_{platform}", "mp4",
                         {"width": width, "height": height,
                          "duration_s": chosen["duration_s"]}),
                 publish(_write_json(work, f"{platform}.json",
                                     payload),
                         f"ai_{platform}_json", "json", {})]
    return _result(op, artifacts, payload, [
        "Crop vertical fixe sur centroïde de mouvement moyen de la "
        "fenêtre (pas de suivi image par image ni détection de "
        "visage).",
        "Captions incrustées au-dessus de la zone sûre basse "
        "plateforme ; aucun envoi, fichier local seulement."])


_HANDLERS = {
    "voice_translate": _op_voice_translate,
    "script_generate": _op_script_generate,
    "scenario_generate": _op_scenario_generate,
    "storyboard_generate": _op_storyboard_generate,
    "edit_from_prompt": _op_edit_from_prompt,
    "edit_from_script": _op_edit_from_script,
    "motion_detect": _op_motion_detect,
    "video_search": lambda *a, **k: _search("video_search", *a, **k),
    "audio_search": lambda *a, **k: _search("audio_search", *a, **k),
    "media_sort": _op_media_sort,
    "video_summarize": _op_video_summarize,
    "highlights_extract": _op_highlights_extract,
    "shorts_create": lambda *a, **k: _op_vertical(
        "shorts_create", *a, **k),
    "reels_create": lambda *a, **k: _op_vertical(
        "reels_create", *a, **k),
    "tiktok_create": lambda *a, **k: _op_vertical(
        "tiktok_create", *a, **k),
}

"""Contrat simulé « génération de musique IA » — logique pure.

But : définir ce qu'une IA peut proposer pour générer une musique
(matrice 602 ``yourcut.music_generate``) et ce qui doit être refusé,
AVANT tout branchement moteur. Aucune génération réelle : aucun
modèle, aucun réseau, aucun fichier, aucun échantillon audio. Le
contrat valide la demande, produit un aperçu de métadonnées
(structure, durée, taille PCM estimée) et, après approbation
explicite concordante, un enregistrement *simulé* qui déclare
``generated: False`` et ne contient aucun asset.

Règles fail-closed :
- schéma versionné, clés inconnues refusées partout (une clé
  ``audio_path``/``api_key``/``reference_track`` est donc refusée) ;
- prompt borné (3 à 500 caractères, aucun caractère de contrôle ou
  invisible, aucune URL, aucun secret apparent), imitation d'un
  artiste identifiable et matériel sous droits refusés (déclaration
  explicite ``False`` exigée + motifs textuels évidents refusés —
  heuristique, pas une preuve juridique) ;
- durée rationnelle exacte ``{"num","den"}`` dans [1, 180] s,
  variations 1 à 4, total <= 600 s ; aucun float accepté ;
- licence modèle épinglée et vérifiée : version exacte (jamais
  ``latest``/``1.x``), ``sha256`` des poids épinglé, source https
  sans identifiants, date de vérification non future, usage vidéo
  commercial ``allowed`` exigé dans tous les cas (une vidéo YourCut
  peut être monétisée plus tard) ; NC/ND/SA refusés en attente de
  revue, copyleft seulement en processus séparé, cloud seulement
  avec consentement explicite d'envoi du prompt ;
- divulgation IA obligatoire : étiquette, texte mentionnant
  explicitement la génération IA, affichage dans la vidéo et tag
  métadonnées — les trois, exactement ``True`` ;
- voix refusée en simulation (``vocals`` doit valoir ``"none"``) :
  une voix synthétique relève d'un contrat de consentement séparé ;
- aperçu d'abord : ``propose_music_generation`` retourne
  ``applied: False``/``generated: False``, la structure en segments
  (somme rationnelle exacte = durée) et l'aperçu de divulgation.
  ``simulate_music_generation`` exige un plan approuvé concordant
  (même ``proposal_id``, approbateur nommé, accusés divulgation +
  licence + simulation) et reste simulée.

Les ``proposal_id`` sont des SHA-256 du contenu normalisé : ils
détectent une altération incohérente, ce ne sont pas des signatures
(aucun secret) — l'autorisation reste le plan approuvé, à composer
avec les prototypes d'approbation. La garde vérifie la cohérence
d'une déclaration de licence, pas sa vérité : la vérification réelle
(source officielle datée) reste un processus humain en amont.

Voir docs/catalogue/music-generate-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, datetime
from fractions import Fraction

SCHEMA = "yourcut.music-generate/1"
PROPOSAL_SCHEMA = "yourcut.music-generate-proposal/1"
PLAN_SCHEMA = "yourcut.music-generate-plan/1"
SIMULATED_SCHEMA = "yourcut.music-generate-simulated/1"

MIN_PROMPT_CHARS = 3
MAX_PROMPT_CHARS = 500
MIN_DURATION = Fraction(1)
MAX_DURATION = Fraction(180)
MAX_TOTAL_DURATION = Fraction(600)
MIN_VARIATIONS = 1
MAX_VARIATIONS = 4
MIN_TEMPO_BPM = Fraction(40)
MAX_TEMPO_BPM = Fraction(240)
MAX_SEED = 2**31 - 1
MAX_DENOMINATOR = 1000

GENRES = frozenset({
    "ambient", "cinematic", "electronic", "folk", "hip_hop", "jazz",
    "lofi", "orchestral", "pop", "rock", "synthwave", "trailer",
})
MOODS = frozenset({
    "calm", "dark", "energetic", "epic", "happy", "melancholic",
    "tense", "uplifting",
})
INSTRUMENTS = frozenset({
    "bass", "brass", "drums", "guitar", "harp", "percussion",
    "piano", "strings", "synth", "woodwinds",
})
MAX_INSTRUMENTS = 8
STRUCTURES = frozenset({"loop", "intro_main_outro", "verse_chorus"})
OUTPUT_FORMATS = frozenset({"wav", "flac", "mp3"})
SAMPLE_RATES = frozenset({22050, 44100, 48000})
DISTRIBUTIONS = frozenset({"bundled", "local_separate_process", "cloud_byok"})
KEYS = frozenset({
    "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B",
    "Cm", "C#m", "Dm", "D#m", "Em", "Fm", "F#m", "Gm", "G#m", "Am",
    "A#m", "Bm",
})

_MODEL_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_VERSION = re.compile(r"^[0-9]+(\.[0-9]+){1,3}([-.][a-z0-9]+)?$")
_LICENCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{1,63}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")

# Motifs évidents, comparés sur prompt désaccentué en minuscules.
_FORBIDDEN_PROMPT = (
    (re.compile(r"\b(in the style of|a la maniere de|dans le style de"
                r"|sounds like|sonne comme|imitate|imite l[ae]|clone"
                r"( the)? voice|voix de)\b"), "artist_imitation"),
    (re.compile(r"\b(lyrics of|paroles de la chanson|copyrighted"
                r" lyrics|reprendre les paroles)\b"),
     "copyrighted_material"),
    (re.compile(r"(sk-[a-z0-9]|api[_ -]?key|password|mot de passe"
                r"|bearer [a-z0-9])"), "secret_in_prompt"),
    (re.compile(r"https?://|www\."), "url_in_prompt"),
)
_DISCLOSURE_MENTIONS = (
    "genere par ia", "generee par ia", "musique ia", "generated by ai",
    "ai-generated", "ai generated", "ai music",
)


class MusicGenerateError(ValueError):
    """Refus fail-closed ; ``code`` est stable et testable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code, message):
    raise MusicGenerateError(code, message)


def _exact_keys(obj, expected, where):
    if not isinstance(obj, dict):
        _fail("not_an_object", f"{where} doit être un objet")
    keys = set(obj)
    if keys != set(expected):
        _fail("unknown_or_missing_keys",
              f"{where}: clés {sorted(keys)} != {sorted(expected)}")


def _exact_bool(value, where):
    if type(value) is not bool:
        _fail("not_a_bool", f"{where} doit être un booléen exact")
    return value


def _bounded_text(value, where, lo, hi):
    if not isinstance(value, str):
        _fail("not_a_string", f"{where} doit être une chaîne")
    if len(value) > hi + 1000:  # borne brute avant tout traitement
        _fail("text_length", f"{where}: longueur brute excessive")
    text = " ".join(value.split())
    if not lo <= len(text) <= hi:
        _fail("text_length", f"{where}: longueur hors [{lo}, {hi}]")
    for ch in value:
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs"):
            _fail("invisible_character", f"{where}: caractère invisible")
    return text


def _rational(value, where):
    _exact_keys(value, {"num", "den"}, where)
    num, den = value["num"], value["den"]
    if type(num) is not int or type(den) is not int:
        _fail("not_a_rational", f"{where}: num/den entiers exacts requis")
    if den <= 0 or den > MAX_DENOMINATOR or abs(num) > 10**9:
        _fail("rational_out_of_bounds", f"{where}: rationnel hors bornes")
    return Fraction(num, den)


def _rat_out(frac):
    return {"num": frac.numerator, "den": frac.denominator}


def _closed_list(value, allowed, where, lo, hi):
    if not isinstance(value, list) or not lo <= len(value) <= hi:
        _fail("list_bounds", f"{where}: liste de {lo} à {hi} éléments")
    if any(not isinstance(v, str) or v not in allowed for v in value):
        _fail("value_not_allowed", f"{where}: valeur hors ensemble fermé")
    if len(set(value)) != len(value):
        _fail("duplicate_value", f"{where}: doublon")
    return sorted(value)


def _desaccent(text):
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _validate_prompt(req):
    prompt = _bounded_text(req["prompt"], "prompt",
                           MIN_PROMPT_CHARS, MAX_PROMPT_CHARS)
    folded = _desaccent(prompt)
    for pattern, code in _FORBIDDEN_PROMPT:
        if pattern.search(folded):
            _fail(code, f"prompt refusé ({code})")
    if _exact_bool(req["imitates_identifiable_artist"],
                   "imitates_identifiable_artist") is not False:
        _fail("artist_imitation", "imitation d'artiste refusée")
    if _exact_bool(req["uses_copyrighted_material"],
                   "uses_copyrighted_material") is not False:
        _fail("copyrighted_material", "matériel sous droits refusé")
    if req["rights_basis"] != "original_prompt_only":
        _fail("rights_basis", "rights_basis doit être original_prompt_only")
    if req["vocals"] != "none":
        _fail("vocals_not_supported",
              "voix refusée en simulation (contrat séparé requis)")
    return prompt


def _validate_model(model, today):
    _exact_keys(model, {
        "model_id", "version", "distribution", "licence_id",
        "licence_verified", "verified_on", "source_url",
        "weights_sha256", "commercial_video_use",
        "attribution_required", "attribution_text",
        "cloud_prompt_consent",
    }, "model")
    if not isinstance(model["model_id"], str) \
            or not _MODEL_ID.match(model["model_id"]):
        _fail("model_id", "model_id mal formé")
    if not isinstance(model["version"], str) \
            or not _VERSION.match(model["version"]):
        _fail("version_not_pinned", "version modèle non épinglée")
    if model["distribution"] not in DISTRIBUTIONS:
        _fail("distribution", "distribution hors ensemble fermé")
    licence = model["licence_id"]
    if not isinstance(licence, str) or not _LICENCE_ID.match(licence) \
            or not licence.isascii():
        _fail("licence_id", "licence_id mal formé ou non ASCII")
    upper = licence.upper()
    tokens = set(re.split(r"[-.+]", upper))
    if tokens & {"NC", "NCSA", "NCND", "NC-SA", "NC-ND"} \
            or "NONCOMMERCIAL" in re.sub(r"[^A-Z]", "", upper):
        _fail("licence_noncommercial",
              "licence NonCommercial refusée (monétisation possible)")
    if tokens & {"ND", "SA", "BYND", "BYSA"}:
        _fail("licence_pending_review",
              "licence ND/SA refusée en attente de revue")
    if any(t.startswith(("GPL", "AGPL", "LGPL")) for t in tokens) \
            and model["distribution"] != "local_separate_process":
        _fail("copyleft_distribution",
              "copyleft seulement en processus séparé")
    if _exact_bool(model["licence_verified"], "licence_verified") is not True:
        _fail("licence_unverified", "licence modèle non vérifiée")
    if model["commercial_video_use"] != "allowed":
        _fail("commercial_use_not_allowed",
              "usage vidéo commercial doit être allowed")
    if not isinstance(model["verified_on"], str) \
            or not _DATE.match(model["verified_on"]):
        _fail("verified_on", "verified_on doit être AAAA-MM-JJ")
    try:
        verified_on = date.fromisoformat(model["verified_on"])
    except ValueError:
        _fail("verified_on", "verified_on invalide")
    if verified_on > today:
        _fail("verified_on_future", "vérification datée dans le futur")
    url = model["source_url"]
    if not isinstance(url, str) or len(url) > 500 \
            or not url.startswith("https://") \
            or any(c.isspace() for c in url):
        _fail("source_url", "source_url doit être https sans espaces")
    host = url[len("https://"):].split("/", 1)[0]
    if "@" in host or "." not in host or ":" in host:
        _fail("source_url", "source_url: hôte invalide ou identifiants")
    sha = model["weights_sha256"]
    if not isinstance(sha, str) or not _SHA256.match(sha) \
            or set(sha) == {"0"}:
        _fail("weights_not_pinned", "sha256 des poids non épinglé")
    required = _exact_bool(model["attribution_required"],
                           "attribution_required")
    if upper.startswith("CC-BY") and not required:
        _fail("attribution_incoherent",
              "CC-BY exige attribution_required=True")
    text = model["attribution_text"]
    if required:
        text = _bounded_text(text, "attribution_text", 3, 300)
    elif text is not None:
        _fail("attribution_incoherent",
              "attribution_text doit être null si non requise")
    consent = _exact_bool(model["cloud_prompt_consent"],
                          "cloud_prompt_consent")
    if model["distribution"] == "cloud_byok" and not consent:
        _fail("cloud_without_consent",
              "cloud sans consentement d'envoi du prompt")
    if model["distribution"] != "cloud_byok" and consent:
        _fail("cloud_consent_incoherent",
              "consentement cloud sans distribution cloud")
    return {
        "model_id": model["model_id"], "version": model["version"],
        "distribution": model["distribution"], "licence_id": licence,
        "licence_verified": True, "verified_on": model["verified_on"],
        "source_url": url, "weights_sha256": sha,
        "commercial_video_use": "allowed",
        "attribution_required": required, "attribution_text": text,
        "cloud_prompt_consent": consent,
    }


def _validate_disclosure(disclosure):
    _exact_keys(disclosure, {
        "ai_generated_label", "disclosure_text",
        "will_be_shown_in_video", "metadata_tag",
    }, "disclosure")
    if _exact_bool(disclosure["ai_generated_label"],
                   "ai_generated_label") is not True:
        _fail("disclosure_missing", "étiquette IA obligatoire")
    if _exact_bool(disclosure["will_be_shown_in_video"],
                   "will_be_shown_in_video") is not True:
        _fail("disclosure_not_shown",
              "divulgation doit être affichée dans la vidéo")
    if _exact_bool(disclosure["metadata_tag"], "metadata_tag") is not True:
        _fail("disclosure_metadata_missing", "tag métadonnées obligatoire")
    text = _bounded_text(disclosure["disclosure_text"],
                         "disclosure_text", 10, 200)
    if not any(m in _desaccent(text) for m in _DISCLOSURE_MENTIONS):
        _fail("disclosure_text_vague",
              "le texte doit mentionner explicitement la génération IA")
    return {
        "ai_generated_label": True, "disclosure_text": text,
        "will_be_shown_in_video": True, "metadata_tag": True,
        "metadata_value": "ai-generated-music",
    }


def _segments(structure, duration):
    if structure == "loop":
        parts = [("loop", Fraction(1))]
    elif structure == "intro_main_outro":
        parts = [("intro", Fraction(1, 8)), ("main", Fraction(3, 4)),
                 ("outro", Fraction(1, 8))]
    else:  # verse_chorus
        parts = [("verse_1", Fraction(1, 4)), ("chorus_1", Fraction(1, 4)),
                 ("verse_2", Fraction(1, 4)), ("chorus_2", Fraction(1, 4))]
    segments, start = [], Fraction(0)
    for name, share in parts:
        length = duration * share
        segments.append({
            "name": name,
            "start_seconds": _rat_out(start),
            "duration_seconds": _rat_out(length),
            "end_seconds": _rat_out(start + length),
        })
        start += length
    assert start == duration  # somme exacte, par construction
    return segments


def _canonical_id(normalized):
    blob = json.dumps(normalized, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def propose_music_generation(request, today=None):
    """Valide la demande et retourne l'aperçu (aucune génération)."""
    if today is None:
        today = date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        _fail("today", "today doit être une date (pas datetime)")
    _exact_keys(request, {
        "schema", "prompt", "imitates_identifiable_artist",
        "uses_copyrighted_material", "rights_basis", "vocals",
        "genre", "moods", "instruments", "structure",
        "duration_seconds", "variations", "tempo_bpm", "key",
        "seed", "output", "monetized_video", "model", "disclosure",
    }, "request")
    if request["schema"] != SCHEMA:
        _fail("schema", f"schema doit être {SCHEMA}")
    prompt = _validate_prompt(request)
    if request["genre"] not in GENRES:
        _fail("genre", "genre hors ensemble fermé")
    moods = _closed_list(request["moods"], MOODS, "moods", 1, 4)
    instruments = _closed_list(request["instruments"], INSTRUMENTS,
                               "instruments", 1, MAX_INSTRUMENTS)
    if request["structure"] not in STRUCTURES:
        _fail("structure", "structure hors ensemble fermé")
    duration = _rational(request["duration_seconds"], "duration_seconds")
    if not MIN_DURATION <= duration <= MAX_DURATION:
        _fail("duration_out_of_bounds", "durée hors [1, 180] s")
    variations = request["variations"]
    if type(variations) is not int \
            or not MIN_VARIATIONS <= variations <= MAX_VARIATIONS:
        _fail("variations", "variations entier dans [1, 4]")
    if duration * variations > MAX_TOTAL_DURATION:
        _fail("total_duration", "durée totale des variations > 600 s")
    tempo = request["tempo_bpm"]
    if tempo is not None:
        tempo = _rational(tempo, "tempo_bpm")
        if not MIN_TEMPO_BPM <= tempo <= MAX_TEMPO_BPM:
            _fail("tempo_out_of_bounds", "tempo hors [40, 240] BPM")
    if request["key"] is not None and request["key"] not in KEYS:
        _fail("key", "tonalité hors ensemble fermé")
    seed = request["seed"]
    if seed is not None and (type(seed) is not int
                             or not 0 <= seed <= MAX_SEED - variations + 1):
        _fail("seed", "seed entier borné (seed+variations sans débordement)")
    _exact_keys(request["output"], {"format", "sample_rate_hz", "channels"},
                "output")
    output = request["output"]
    if output["format"] not in OUTPUT_FORMATS:
        _fail("output_format", "format hors ensemble fermé")
    if type(output["sample_rate_hz"]) is not int \
            or output["sample_rate_hz"] not in SAMPLE_RATES:
        _fail("sample_rate", "sample_rate_hz hors ensemble fermé")
    if type(output["channels"]) is not int or output["channels"] not in (1, 2):
        _fail("channels", "channels doit valoir 1 ou 2")
    monetized = _exact_bool(request["monetized_video"], "monetized_video")
    model = _validate_model(request["model"], today)
    disclosure = _validate_disclosure(request["disclosure"])

    normalized = {
        "schema": SCHEMA, "prompt": prompt,
        "imitates_identifiable_artist": False,
        "uses_copyrighted_material": False,
        "rights_basis": "original_prompt_only", "vocals": "none",
        "genre": request["genre"], "moods": moods,
        "instruments": instruments, "structure": request["structure"],
        "duration_seconds": _rat_out(duration), "variations": variations,
        "tempo_bpm": _rat_out(tempo) if tempo is not None else None,
        "key": request["key"], "seed": seed,
        "output": {"format": output["format"],
                   "sample_rate_hz": output["sample_rate_hz"],
                   "channels": output["channels"]},
        "monetized_video": monetized, "model": model,
        "disclosure": {k: disclosure[k] for k in (
            "ai_generated_label", "disclosure_text",
            "will_be_shown_in_video", "metadata_tag")},
        "evaluation_date": today.isoformat(),
    }
    # Taille PCM exacte seulement pour WAV 16 bits ; sinon inconnue
    # (débit non déclaré) plutôt qu'inventée.
    if output["format"] == "wav":
        frames = -(-duration * output["sample_rate_hz"] // 1)
        estimated_bytes = int(frames) * output["channels"] * 2 + 44
    else:
        estimated_bytes = None
    return {
        "schema": PROPOSAL_SCHEMA,
        "proposal_id": _canonical_id(normalized),
        "applied": False,
        "generated": False,
        "request": normalized,
        "preview": {
            "kind": "metadata_only",
            "audio_available": False,
            "prompt": prompt,
            "duration_seconds": _rat_out(duration),
            "total_duration_seconds": _rat_out(duration * variations),
            "variations": [
                {"index": i,
                 "seed": seed + i if seed is not None else None}
                for i in range(variations)
            ],
            "segments": _segments(request["structure"], duration),
            "estimated_bytes_per_variation": estimated_bytes,
            "licence_summary": {
                "model_id": model["model_id"],
                "version": model["version"],
                "licence_id": model["licence_id"],
                "attribution_text": model["attribution_text"],
            },
            "disclosure_preview": disclosure,
        },
    }


def simulate_music_generation(proposal, plan):
    """Après approbation concordante : enregistrement simulé, sans audio."""
    _exact_keys(proposal, {"schema", "proposal_id", "applied",
                           "generated", "request", "preview"}, "proposal")
    if proposal["schema"] != PROPOSAL_SCHEMA \
            or proposal["applied"] is not False \
            or proposal["generated"] is not False \
            or not isinstance(proposal["request"], dict):
        _fail("proposal", "proposition mal formée")
    request = dict(proposal["request"])
    evaluation = request.pop("evaluation_date", None)
    if not isinstance(evaluation, str) or not _DATE.match(evaluation):
        _fail("proposal", "evaluation_date manquante")
    # Revalidation complète : toute altération de la proposition
    # (aperçu, licence, divulgation) fait échouer la concordance.
    rebuilt = propose_music_generation(
        request, today=date.fromisoformat(evaluation))
    if rebuilt != proposal:
        _fail("proposal_tampered", "proposition altérée ou incohérente")
    _exact_keys(plan, {
        "schema", "proposal_id", "decision", "approver",
        "acknowledges_ai_disclosure", "acknowledges_licence",
        "acknowledges_simulation_only",
    }, "plan")
    if plan["schema"] != PLAN_SCHEMA:
        _fail("plan_schema", f"schema plan doit être {PLAN_SCHEMA}")
    if plan["proposal_id"] != proposal["proposal_id"]:
        _fail("plan_mismatch", "plan pour une autre proposition")
    if plan["decision"] != "approved":
        _fail("plan_not_approved", "décision non approuvée")
    approver = _bounded_text(plan["approver"], "approver", 1, 80)
    for field in ("acknowledges_ai_disclosure", "acknowledges_licence",
                  "acknowledges_simulation_only"):
        if _exact_bool(plan[field], field) is not True:
            _fail("acknowledgement_missing", f"{field} doit être True")
    model = proposal["request"]["model"]
    return {
        "schema": SIMULATED_SCHEMA,
        "proposal_id": proposal["proposal_id"],
        "status": "simulated_not_generated",
        "generated": False,
        "asset_id": None,
        "audio_bytes": None,
        "approver": approver,
        "evaluation_date": evaluation,
        "disclosure_record": proposal["preview"]["disclosure_preview"],
        "licence_record": {
            "model_id": model["model_id"], "version": model["version"],
            "licence_id": model["licence_id"],
            "weights_sha256": model["weights_sha256"],
            "attribution_text": model["attribution_text"],
        },
        "fingerprint": _canonical_id({
            "proposal_id": proposal["proposal_id"],
            "approver": approver, "schema": SIMULATED_SCHEMA,
        }),
    }

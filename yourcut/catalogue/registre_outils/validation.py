"""Validation pure des noms d'outils canoniques ``yourcut.*`` (prototype).

Implémente, sans aucun enregistrement MCP ni effet de bord, les règles de
``docs/catalogue/plan-registre-outils.md`` (§2 convention, §3 verbes fermés,
§4 plafond 120, §8 contrôle anti-doublon) :

- nom **plat** : ``yourcut.<objet>[_<qualificatif>]_<verbe>``, un seul point ;
  le nom nu (sans préfixe) est accepté, c'est la forme ``ai_tool`` de la matrice ;
- **verbe final** dans la liste fermée du §3 (+ verbes métier justifiés) ;
- **bannis** : ``manage``/``plan`` et assimilés, segments français, suffixes
  valeurs (conteneur/codec/plateforme/genre/rôle/standard = arguments enum),
  abréviations bannies (``qc``, ``a11y``…) ;
- **quasi-homonymes** : empreinte normalisée (préfixe retiré, point→underscore,
  singularisation, tri des segments, synonymes ``qc``→``qa``) et
  Jaro-Winkler ≥ 0,90 — voir la note ci-dessous ;
- **plafond dur 120** outils ``branche`` + ``canonique`` ;
- **hérités gelés** : les noms existants non conformes restent valides,
  listés explicitement, jamais réutilisables pour un nouvel outil.

Note Jaro-Winkler (critic-loop, mesuré) : appliqué littéralement en erreur,
le seuil 0,90 du plan §8.3 rejette les noms canoniques du plan lui-même
(``render_estimate_size``/``render_estimate_time`` = 0,960, résolution P0.1 ;
``project_archive_create``/``_restore`` = 0,956 ; ``share_link_create``/
``_revoke`` = 0,929 ; ``render_create``/``render_batch_create`` = 0,906).
Donc : empreinte égale = erreur ; Jaro-Winkler ≥ 0,90 avec même verbe final
et même nombre de segments (variante typo/pluriel/-ise) = erreur ;
Jaro-Winkler ≥ 0,90 sinon = **avertissement** ``quasi_homonym_warning``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = [
    "PREFIX", "MAX_TOOLS", "NAME_RE", "VERBS", "VERB_EFFECTS",
    "BANNED_SEGMENTS", "FRENCH_SEGMENTS", "VALUE_SEGMENTS",
    "BANNED_ABBREVIATIONS", "ALLOWED_ABBREVIATIONS",
    "EXISTING_TOOLS", "FROZEN_LEGACY", "REQUIRED_DISCRIMINANTS",
    "Issue", "ValidationResult", "RegistryResult",
    "normalize_name", "split_verb", "fingerprint", "jaro_winkler",
    "validate_tool_name", "validate_ai_tool_reference",
    "validate_registry", "validate_call",
]

PREFIX = "yourcut."
MAX_TOOLS = 120  # plafond dur, plan §4
NAME_RE = re.compile(r"^yourcut\.[a-z][a-z0-9]*(_[a-z0-9]+)+$")

# --- §3 : liste fermée des verbes finaux -------------------------------------
# Verbes composés : l'unité fait partie du verbe (P0.1).
COMPOUND_VERBS = ("estimate_size", "estimate_time")
VERBS = frozenset({
    # lecture
    "list", "get", "probe", "check", "preview",
    # écriture
    "create", "update", "set", "import", "export", "generate", "apply",
    "send", "acquire", "release", "decide",
    # destructeur
    "delete", "revoke", "cancel", "remove",
    # verbes métier existants (plan §3, dernière ligne)
    "trim", "split", "move", "undo", "redo", "start",
    # verbes métier proposés par le plan lui-même (§5.5), justifiés car
    # l'effet/scope diffère du verbe générique le plus proche :
    # install = code tiers (scope renforcé), duplicate/restore = copie/
    # restauration d'archive (artefact différent d'un create).
    "install", "duplicate", "restore",
})

VERB_EFFECTS = {
    **{v: "read" for v in ("list", "get", "probe", "check", "preview",
                           "estimate_size", "estimate_time")},
    **{v: "destructive" for v in ("delete", "revoke", "cancel", "remove")},
}
# tout autre verbe fermé = "write"

# --- §2 : bannis --------------------------------------------------------------
# Segments bannis où qu'ils soient (effet indéterminable / fourre-tout).
BANNED_SEGMENTS = frozenset({
    "manage", "handle", "process", "do", "run", "plan",
})
BANNED_ABBREVIATIONS = frozenset({"qc", "dam", "mgmt", "db", "intl", "a11y"})
ALLOWED_ABBREVIATIONS = frozenset({"qa", "fps", "lut", "srt", "vtt", "edl", "aaf"})

# Lexique français (forme ASCII, les accents échouent déjà au format).
FRENCH_SEGMENTS = frozenset({
    "idees", "personnages", "personnage", "montage", "projet", "projets",
    "fichier", "fichiers", "calendrier", "attente", "publier", "titre",
    "titres", "voix", "miniature", "miniatures", "parametres", "reglages",
    "bibliotheque", "apercu", "rendu", "tache", "taches", "utilisateur",
    "utilisateurs", "membre", "membres", "commentaire", "commentaires",
    "partage", "verrou", "historique", "sous", "dossier", "dossiers",
    "nouveau", "nouvelle", "supprimer", "ajouter", "creer", "modifier",
    "exporter", "importer", "generer", "appliquer", "envoyer", "lire",
    "ecrire", "chercher", "liste", "rapport", "qualite", "couleur",
    "couleurs", "effet", "effets",
    # "transition"/"dossier" exclus : mots anglais valides aussi.
})
# Suffixes français/britanniques rejetés (plan §8.5) : -isation toujours,
# -ise seulement sur des radicaux connus (évite "noise", "promise"…).
_ISE_STEMS = frozenset({
    "customise", "organise", "optimise", "synchronise", "normalise",
    "initialise", "personnalise", "centralise", "automatise", "utilise",
})

# Valeurs d'énumération déguisées en outil (plan §1.2, §8.4) : ce sont des
# arguments, jamais des segments de nom. Suggestion = outil famille + argument.
VALUE_SEGMENTS = {
    # conteneurs / formats
    "mp4": "render_create(container=mp4)", "mov": "render_create(container=mov)",
    "mkv": "render_create(container=mkv)", "webm": "render_create(container=webm)",
    "gif": "render_create(container=gif)", "avi": "render_create(container=avi)",
    "mxf": "render_create(container=mxf)",
    "srt": "export_interchange(format=srt)", "vtt": "export_interchange(format=vtt)",
    "edl": "interchange_import/export_interchange(format=edl)",
    "aaf": "interchange_import(format=aaf)", "otio": "interchange_import(format=otio)",
    "fcpxml": "interchange_import(format=fcpxml)", "xml": "interchange_import(format=xml)",
    # codecs
    "h264": "render_create(video_codec=h264)", "hevc": "render_create(video_codec=hevc)",
    "h265": "render_create(video_codec=hevc)", "av1": "render_create(video_codec=av1)",
    "prores": "render_create(video_codec=prores)", "vp9": "render_create(video_codec=vp9)",
    "mp3": "render_create(audio_codec=mp3)", "aac": "render_create(audio_codec=aac)",
    "flac": "render_create(audio_codec=flac)", "wav": "render_create(audio_codec=wav)",
    "opus": "render_create(audio_codec=opus)", "vorbis": "render_create(audio_codec=vorbis)",
    # plateformes
    "youtube": "publish_create(platform=youtube)",
    "tiktok": "publish_create(platform=tiktok)",
    "instagram": "publish_create(platform=instagram)",
    "facebook": "publish_create(platform=facebook)",
    "linkedin": "publish_create(platform=linkedin)",
    "twitter": "publish_create(platform=x)", "x": "publish_create(platform=x)",
    # genres / rôles / standards
    "comedy": "template_apply(kind=genre, genre=comedy)",
    "drama": "template_apply(kind=genre, genre=drama)",
    "horror": "template_apply(kind=genre, genre=horror)",
    "documentary": "template_apply(kind=genre, genre=documentary)",
    "viewer": "collab_member_update(role=viewer)",
    "editor": "collab_member_update(role=editor)",
    "admin": "collab_member_update(role=admin)",
    "broadcast": "qa_check(standard=broadcast)",
    "hdr": "render_create(preset_id=<hdr>) / qa_file_check(standard=hdr)",
    "sdr": "qa_file_check(standard=sdr)", "dcp": "qa_file_check(standard=dcp)",
    "imf": "qa_file_check(standard=imf)",
}

# Verbe final refusé -> verbe canonique suggéré (plan §3, colonne "Remplace").
SUGGESTED_VERB = {
    "audit": "check", "validate": "check", "verify": "check", "gate": "check",
    "inspect": "probe", "analyze": "probe", "analyse": "probe",
    "status": "get", "snapshot": "get", "report": "get",
    "history": "list", "calendar": "list", "queue": "list",
    "catalogue": "list", "catalog": "list",
    "new": "create", "add": "create", "edit": "update",
    "customise": "update", "customize": "update",
    "expire": "revoke", "clear": "delete", "reset": "delete",
    "reuse": "apply", "route": "apply", "estimate": "estimate_size|estimate_time",
}

# Objets au pluriel tolérés (pluralia tantum / nom métier figé).
PLURAL_EXCEPTIONS = frozenset({"captions", "series", "news", "canvas", "lens", "atlas"})

# --- Registre réel existant (38 outils, plan §2) et hérités gelés -------------
EXISTING_TOOLS = (
    "asset_import", "asset_list", "asset_probe", "audio_mix_update",
    "audio_waveform", "captions_get", "captions_update", "clip_move",
    "clip_split", "clip_trim", "color_update", "effect_add", "effect_catalog",
    "effect_update", "export_interchange", "history_list", "history_redo",
    "history_undo", "job_cancel", "job_list", "job_start", "job_status",
    "keyframe_set", "plan_preview", "preview_contact_sheet", "preview_frame",
    "project_create", "project_get", "project_list", "project_snapshot",
    "qa_report", "render_create", "render_status", "timeline_apply_operations",
    "timeline_get", "transition_catalog", "transition_set", "voice_generate",
)
# Non conformes à la convention §2/§3 mais branchés/testés : gel, pas de
# renommage (arbitrage §9.5). Leur sémantique est resserrée, pas élargie.
FROZEN_LEGACY = frozenset({
    "audio_waveform",        # pas de verbe
    "captions_get",          # objet pluriel figé
    "captions_update",       # objet pluriel figé
    "effect_add",            # "add" hors liste fermée (-> create)
    "effect_catalog",        # pas de verbe (-> list)
    "export_interchange",    # verbe médian, ordre inversé
    "job_status",            # "status" hors liste (-> get)
    "plan_preview",          # segment "plan" banni pour les nouveaux
    "preview_contact_sheet", # pas de verbe
    "preview_frame",         # pas de verbe
    "project_snapshot",      # "snapshot" hors liste (-> get)
    "qa_report",             # pas de verbe ; lecture de rapport stocké (P0.2)
    "render_status",         # "status" hors liste (-> get)
    "timeline_apply_operations",  # verbe médian + pluriel
    "transition_catalog",    # pas de verbe (-> list)
})

# Discriminants obligatoires à l'appel (P0.6) : sans eux, l'outil est un
# homonyme déguisé. Valeurs = énumération fermée quand le plan la fixe.
REQUIRED_DISCRIMINANTS = {
    "qa_check": {"kind": None, "phase": ("pre_edit", "pre_export", "pre_publish")},
    "qa_file_check": {"kind": None, "phase": ("post_export",)},
    "collab_review_create": {"target_type": ("changes", "export")},
    "collab_review_decide": {"decision": ("approve", "reject")},
    "share_link_create": {"resource_type": ("project", "media", "library", "preview")},
    "comment_create": {"anchor": None},
    "publish_create": {"platform": ("youtube", "tiktok", "instagram",
                                     "facebook", "x", "linkedin")},
    "marketplace_item_list": {"kind": ("plugin", "template")},
    "marketplace_item_install": {"kind": ("plugin", "template")},
    "collab_lock_acquire": {"resource_type": ("clip", "track", "sequence")},
    "collab_member_update": {"role": ("viewer", "editor", "admin", "none")},
    "template_apply": {"kind": None},
    "integration_handoff_create": {"target": None},
}


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    suggestion: str = ""


@dataclass
class ValidationResult:
    name: object
    normalized: str = ""          # nom nu, sans préfixe yourcut.
    ok: bool = False
    errors: tuple = ()
    warnings: tuple = ()
    verb: str = ""
    effect: str = ""              # read | write | destructive | ""
    is_legacy_frozen: bool = False

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)


@dataclass
class RegistryResult:
    ok: bool = False
    errors: tuple = ()
    warnings: tuple = ()
    tool_count: int = 0           # branche + canonique (plafond)
    results: dict = field(default_factory=dict)  # nom nu -> ValidationResult

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)


def normalize_name(name):
    """Nom nu en minuscules, préfixe ``yourcut.`` retiré ; '' si inexploitable."""
    if not isinstance(name, str):
        return ""
    n = name.strip().lower()
    return n[len(PREFIX):] if n.startswith(PREFIX) else n


def split_verb(bare):
    """(segments_objet, verbe) ; verbe '' si le dernier segment n'est pas fermé."""
    segments = bare.split("_") if bare else []
    for compound in COMPOUND_VERBS:
        if bare.endswith("_" + compound):
            return segments[:-2], compound
    if segments and segments[-1] in VERBS:
        return segments[:-1], segments[-1]
    return segments, ""


def _singular(segment):
    if segment in PLURAL_EXCEPTIONS or len(segment) <= 3:
        return segment
    if segment.endswith("ies"):
        return segment[:-3] + "y"
    if segment.endswith(("ss", "us", "is")):
        return segment
    if segment.endswith("s"):
        return segment[:-1]
    return segment


_SYNONYMS = {"qc": "qa", "catalogue": "catalog"}


def fingerprint(name):
    """Empreinte quasi-homonyme (plan §8.3) : préfixe retiré, point→underscore,
    singularisation, synonymes tranchés, -ise→-ize, tri des segments."""
    bare = normalize_name(name).replace(".", "_")
    segments = []
    for seg in bare.split("_"):
        seg = _SYNONYMS.get(seg, seg)
        if seg.endswith("isation"):
            seg = seg[:-7] + "ization"
        elif seg in _ISE_STEMS:
            seg = seg[:-3] + "ize"
        segments.append(_singular(seg))
    return "_".join(sorted(s for s in segments if s))


def jaro_winkler(s, t):
    """Similarité de Jaro-Winkler, implémentation pure (aucune dépendance)."""
    if s == t:
        return 1.0
    ls, lt = len(s), len(t)
    if not ls or not lt:
        return 0.0
    window = max(ls, lt) // 2 - 1
    s_match = [False] * ls
    t_match = [False] * lt
    matches = 0
    for i, ch in enumerate(s):
        for j in range(max(0, i - window), min(lt, i + window + 1)):
            if not t_match[j] and t[j] == ch:
                s_match[i] = t_match[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    k = transpositions = 0
    for i in range(ls):
        if s_match[i]:
            while not t_match[k]:
                k += 1
            if s[i] != t[k]:
                transpositions += 1
            k += 1
    transpositions //= 2
    jaro = (matches / ls + matches / lt + (matches - transpositions) / matches) / 3
    if jaro <= 0.7:
        return jaro
    prefix = 0
    for a, b in zip(s, t):
        if a == b and prefix < 4:
            prefix += 1
        else:
            break
    return jaro + prefix * 0.1 * (1 - jaro)


def _quasi_homonym_issues(bare, verb, existing, aliases, limit=10):
    errors, warnings = [], []
    fp = fingerprint(bare)
    for other in existing:
        if len(errors) + len(warnings) >= limit:
            warnings.append(Issue(
                "quasi_homonym_truncated",
                f"plus de {limit} quasi-homonymes, liste tronquée"))
            break
        other_bare = normalize_name(other)
        if not other_bare or other_bare in aliases:
            continue
        if other_bare == bare:
            errors.append(Issue("duplicate_exact",
                                f"'{bare}' existe déjà dans le registre"))
            continue
        if fingerprint(other_bare) == fp:
            errors.append(Issue(
                "quasi_homonym",
                f"'{bare}' a la même empreinte normalisée que '{other_bare}' "
                "(pluriel/ordre des mots/synonyme)",
                f"réutiliser '{other_bare}' ou déclarer un alias"))
            continue
        if min(len(bare), len(other_bare)) / max(len(bare), len(other_bare)) < 0.7:
            continue  # Jaro-Winkler >= 0,90 impossible, évite le calcul
        similarity = jaro_winkler(bare, other_bare)
        if similarity >= 0.90:
            _, other_verb = split_verb(other_bare)
            same_shape = (verb and verb == other_verb
                          and len(bare.split("_")) == len(other_bare.split("_")))
            issue = Issue(
                "quasi_homonym" if same_shape else "quasi_homonym_warning",
                f"'{bare}' est à {similarity:.3f} de Jaro-Winkler de "
                f"'{other_bare}' (seuil 0,90)",
                "vérifier qu'il ne s'agit pas du même outil"
                if same_shape else
                "frère de famille admis, choix IA à surveiller")
            (errors if same_shape else warnings).append(issue)
    return errors, warnings


def validate_tool_name(name, existing=(), aliases=(), is_new=False):
    """Valide un nom d'outil. Ne lève jamais : tout défaut est un ``Issue``.

    ``existing`` : noms déjà au registre (quasi-homonymes, doublons).
    ``aliases`` : noms d'alias déclarés, exemptés du contrôle quasi-homonyme.
    ``is_new`` : un nom hérité gelé ne peut pas être proposé comme nouveau.
    """
    errors, warnings = [], []
    if not isinstance(name, str) or not name.strip():
        return ValidationResult(name, errors=(Issue(
            "format", "nom absent ou non textuel"),))
    raw = name.strip()
    if raw != raw.lower():
        errors.append(Issue(
            "format", "majuscules interdites : convention minuscules ASCII"))
    if raw != name or any(c in raw for c in " \t/()[]=,;"):
        errors.append(Issue(
            "format",
            "texte libre, slash ou paramètres dans le nom : un nom nu seul, "
            "les paramètres vont dans des champs séparés (P0.7)"))
    if raw.count(".") > 1 or ("." in raw and not raw.startswith(PREFIX)):
        errors.append(Issue(
            "not_flat",
            "nom non plat : un seul point, après 'yourcut' ; le domaine vit "
            "dans les métadonnées du registre, pas dans le nom",
            "convertir 'domaine.nom' en nom plat objet_verbe"))
    bare = normalize_name(raw)
    full = PREFIX + bare
    # Un segment unique ("checklist") passe jusqu'au contrôle de verbe :
    # le défaut est l'absence de verbe, pas le format.
    if not errors and not NAME_RE.match(full) \
            and not re.fullmatch(r"[a-z][a-z0-9]*", bare):
        errors.append(Issue(
            "format",
            "ne matche pas ^yourcut\\.[a-z][a-z0-9]*(_[a-z0-9]+)+$ "
            "(minuscules ASCII, underscores, au moins objet_verbe)"))
    if errors:
        return ValidationResult(name, normalized=bare, errors=tuple(errors))

    if bare in FROZEN_LEGACY:
        if is_new:
            errors.append(Issue(
                "legacy_frozen_reused",
                f"'{bare}' est un hérité gelé : il ne peut pas être proposé "
                "comme nouvel outil ni élargi sémantiquement"))
        else:
            warnings.append(Issue(
                "legacy_frozen",
                f"'{bare}' est un hérité gelé (branché, non conforme, "
                "renommage seulement en version majeure, §9.5)"))
        q_errors, q_warnings = _quasi_homonym_issues(bare, "", existing, aliases)
        errors += [e for e in q_errors if e.code == "duplicate_exact"]
        return ValidationResult(name, normalized=bare, ok=not errors,
                                errors=tuple(errors),
                                warnings=tuple(warnings + q_warnings),
                                is_legacy_frozen=True)

    segments = bare.split("_")
    object_segments, verb = split_verb(bare)
    if not verb:
        last = segments[-1]
        suggestion = SUGGESTED_VERB.get(last, "")
        errors.append(Issue(
            "verb_not_closed",
            f"verbe final '{last}' absent de la liste fermée du §3",
            f"utiliser '_{suggestion}'" if suggestion else
            "terminer par un verbe de la liste fermée (list/get/check/create…)"))
        object_segments = segments[:-1]
    if verb and not object_segments:
        errors.append(Issue("format", "objet absent avant le verbe"))

    for seg in segments:
        if seg in BANNED_SEGMENTS:
            errors.append(Issue(
                "banned_segment",
                f"segment banni '{seg}' : effet indéterminable / fourre-tout",
                "simulation sans effet = *_preview ; sinon verbe précis du §3"))
        if seg in BANNED_ABBREVIATIONS:
            errors.append(Issue(
                "banned_abbreviation",
                f"abréviation bannie '{seg}'",
                "qa (pas qc) ; kind=accessibility (pas a11y)"))
        if seg in FRENCH_SEGMENTS:
            errors.append(Issue(
                "french_segment",
                f"segment français '{seg}' : convention anglaise US"))
        if seg in _ISE_STEMS or seg.endswith("isation"):
            errors.append(Issue(
                "french_segment",
                f"suffixe -ise/-isation dans '{seg}' : anglais US en -ize, "
                "et le verbe doit rester dans la liste fermée"))
        if seg in VALUE_SEGMENTS:
            errors.append(Issue(
                "value_as_tool",
                f"'{seg}' est une valeur d'énumération, pas un outil (§1.2)",
                VALUE_SEGMENTS[seg]))

    for seg in object_segments:
        if _singular(seg) != seg:
            errors.append(Issue(
                "plural_object",
                f"objet au pluriel '{seg}' : objet au singulier, le pluriel "
                "ne vit que dans le résultat de *_list",
                f"'{_singular(seg)}'"))
    if len(bare) > 40:
        warnings.append(Issue(
            "long_name", f"nom de {len(bare)} caractères : coût de choix IA"))

    q_errors, q_warnings = _quasi_homonym_issues(bare, verb, existing, aliases)
    errors += q_errors
    warnings += q_warnings
    effect = VERB_EFFECTS.get(verb, "write" if verb else "")
    return ValidationResult(name, normalized=bare, ok=not errors,
                            errors=tuple(errors), warnings=tuple(warnings),
                            verb=verb, effect=effect)


def validate_ai_tool_reference(value, registry_names=(), aliases=()):
    """Champ ``ai_tool`` d'une fonctionnalité : nom du registre, alias connu,
    ou ``ui_only`` (plan §8.1). Tout le reste est rejeté."""
    if value == "ui_only":
        return ValidationResult(value, normalized="ui_only", ok=True)
    if isinstance(value, str) and normalize_name(value) in set(aliases):
        # Un alias connu est résolu par la matrice (§7) même si sa forme
        # serait invalide comme outil : il n'est jamais enregistré au MCP.
        return ValidationResult(
            value, normalized=normalize_name(value), ok=True,
            warnings=(Issue("alias_resolved",
                            "alias connu, résolu vers l'outil canonique"),))
    result = validate_tool_name(value)
    if not result.ok:
        return result
    known = {normalize_name(n) for n in registry_names} | set(aliases)
    if known and result.normalized not in known:
        result.ok = False
        result.errors += (Issue(
            "unknown_tool",
            f"'{result.normalized}' absent du registre canonique et des alias",
            "ajouter une ligne au registre avec justification, ou ui_only"),)
    return result


def validate_registry(entries, aliases=None):
    """Valide un registre entier : noms, doublons, quasi-homonymes, plafond.

    ``entries`` : noms (str) ou dicts ``{name, status, is_new, justification,
    effect, domains}`` ; status ∈ branche|canonique|ui_only|deprecie
    (défaut canonique). ``aliases`` : dict alias -> nom canonique (jamais
    enregistrés comme outils MCP, plan §7). Plafond : branche+canonique ≤ 120.
    """
    aliases = dict(aliases or {})
    errors, warnings, results = [], [], {}
    parsed = []
    for entry in entries or ():
        if isinstance(entry, dict):
            parsed.append((entry.get("name"), entry.get("status", "canonique"),
                           bool(entry.get("is_new")), entry))
        elif isinstance(entry, str):
            parsed.append((entry, "canonique", False, {}))
        else:
            errors.append(Issue("format", f"entrée de registre illisible : {entry!r}"))

    counted = [p for p in parsed if p[1] in ("branche", "canonique")]
    if len(counted) > MAX_TOOLS:
        errors.append(Issue(
            "budget_exceeded",
            f"{len(counted)} outils branche+canonique > plafond dur {MAX_TOOLS} (§4)",
            "tout ajout au-delà exige une fusion ou un retrait dans la même "
            "proposition"))

    seen = []
    for name, status, is_new, meta in parsed:
        if status == "ui_only":
            continue
        result = validate_tool_name(name, existing=seen, is_new=is_new)
        seen.append(result.normalized or normalize_name(name))
        if result.normalized:
            results[result.normalized] = result
        errors += list(result.errors)
        warnings += list(result.warnings)
        if is_new and not str(meta.get("justification") or "").strip():
            errors.append(Issue(
                "missing_justification",
                f"nouvel outil '{result.normalized}' sans justification (§8.8)",
                "dire pourquoi un argument d'un outil existant ne suffit pas"))
        declared = meta.get("effect")
        if declared and result.effect and declared != result.effect:
            errors.append(Issue(
                "effect_mismatch",
                f"'{result.normalized}' : effet déclaré '{declared}' != effet "
                f"déduit du verbe '{result.effect}' (lecture/écriture jamais "
                "partagées, §1.4)"))
        domains = meta.get("domains") or ()
        if len(domains) > 3:
            warnings.append(Issue(
                "semantic_overload",
                f"'{result.normalized}' réclamé par {len(domains)} domaines "
                "(> 3, §8.6) : surcharge sémantique probable"))

    canonical = {normalize_name(n) for n, s, _, _ in parsed if s != "ui_only"}
    for alias, target in aliases.items():
        if normalize_name(alias) in canonical:
            errors.append(Issue(
                "alias_shadow",
                f"l'alias '{alias}' est aussi un outil canonique"))
        if normalize_name(target) not in canonical:
            errors.append(Issue(
                "alias_target_unknown",
                f"l'alias '{alias}' pointe vers '{target}', absent du registre"))
    return RegistryResult(ok=not errors, errors=tuple(errors),
                          warnings=tuple(warnings), tool_count=len(counted),
                          results=results)


def validate_call(name, arguments=None):
    """Valide un appel : nom + discriminants obligatoires (P0.6).

    Un discriminant absent ou hors énumération = homonyme déguisé, rejeté.
    Les arguments inconnus ne sont pas jugés ici (schéma de l'outil)."""
    result = validate_tool_name(name)
    if not result.ok:
        return result
    args = arguments if isinstance(arguments, dict) else {}
    for key, allowed in REQUIRED_DISCRIMINANTS.get(result.normalized, {}).items():
        value = args.get(key)
        if value is None or value == "":
            result.errors += (Issue(
                "missing_discriminant",
                f"'{result.normalized}' exige l'argument discriminant '{key}'",
                f"{key} ∈ {'|'.join(allowed)}" if allowed else f"fournir {key}"),)
        elif allowed and value not in allowed:
            result.errors += (Issue(
                "invalid_discriminant",
                f"{key}='{value}' hors énumération {'|'.join(allowed)}"),)
    result.ok = not result.errors
    return result

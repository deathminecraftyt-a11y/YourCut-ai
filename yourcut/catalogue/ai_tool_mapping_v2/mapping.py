"""Mapping pur v2 d'un champ ``ai_tool`` composite vers une forme structurée.

Prototype successeur de ``ai_tool_mapping`` (v1), corrigeant les 4 P1 et
les P2 de la QA adversariale, amendés par Q1-Q7 (voir
``docs/catalogue/ai-tool-mapping-v2.md`` pour le contrat complet et le
contrat consommateur). Principes : signaler plutôt que deviner, aucune
perte ni invention silencieuse, ``raw`` préservé verbatim, ``to_dict()``
JSON strict (``json.dumps(..., allow_nan=False)``) pour toute entrée.

Aucune E/S, aucun JSON réel lu ni modifié ici. ``map_ai_tool`` ne lève
jamais, quelle que soit l'entrée ; ``map_many`` refuse un conteneur
ambigu (erreur de programmation) par ``TypeError`` explicite.

Bornes : le parseur ne tronque pas l'entrée (tronquer serait perdre) ;
le consommateur doit refuser un ``ai_tool`` de plus de 4096 caractères
avant mapping (contrat consommateur). En interne, les messages d'issue
plafonnent les valeurs à 80 caractères, la représentation d'un ``raw``
non-chaîne à 200, et la copie défensive du ``raw`` invalide à une
profondeur de 100 (au-delà, référence gardée, documenté).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional, Tuple

PREFIX = "yourcut."

# Codes d'issue exportés : le consommateur filtre sur ces constantes,
# jamais sur des chaînes recopiées.
NOT_A_STRING = "not_a_string"
EMPTY = "empty"
NO_TOOL_FOUND = "no_tool_found"
GLUED_SUFFIX = "glued_suffix"
NON_FLAT_NAME = "non_flat_name"
SLASH_SUFFIX_EXPANDED = "slash_suffix_expanded"
ORPHAN_PARAM = "orphan_param"
PARAM_CONFLICT = "param_conflict"
MENTIONED_TOOL_NOT_PROMOTED = "mentioned_tool_not_promoted"
MENTIONED_TOOL_TRUNCATED = "mentioned_tool_truncated"
MENTIONED_SLASH_EXPANDED = "mentioned_slash_expanded"
UNBALANCED_PARENTHESES = "unbalanced_parentheses"
EMPTY_PARENTHESES = "empty_parentheses"
UNBALANCED_QUOTE = "unbalanced_quote"

ALL_CODES = (
    NOT_A_STRING, EMPTY, NO_TOOL_FOUND, GLUED_SUFFIX, NON_FLAT_NAME,
    SLASH_SUFFIX_EXPANDED, ORPHAN_PARAM, PARAM_CONFLICT,
    MENTIONED_TOOL_NOT_PROMOTED, MENTIONED_TOOL_TRUNCATED,
    MENTIONED_SLASH_EXPANDED, UNBALANCED_PARENTHESES, EMPTY_PARENTHESES,
    UNBALANCED_QUOTE,
)

# ok=False : canonical/tools inutilisables par le consommateur.
ERROR_CODES = frozenset({NOT_A_STRING, EMPTY, NO_TOOL_FOUND, GLUED_SUFFIX})

# Origines d'une mention (MentionedRef.origin).
ORIGIN_PARENTHESIZED = "parenthesized"
ORIGIN_TAIL = "tail"
ORIGIN_NO_TOOL_SEGMENT = "no_tool_segment"

# Nom d'outil : yourcut.<segment>[.<segment>...] éventuellement suivi
# d'un suffixe slash court (get/set, list/install).
_TOOL_RE = re.compile(
    r"yourcut\.([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)(?:/([a-z][a-z0-9_]*))?"
)
_PARAM_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)=([^\s,;()]+)$")
_QUOTED_START_RE = re.compile(r"([A-Za-z][A-Za-z0-9_]*)=(['\"])")
_INT_RE = re.compile(r"-?(0|[1-9][0-9]*)$")
_FLOAT_RE = re.compile(r"-?(0|[1-9][0-9]*)\.[0-9]+$")
_SEPARATORS = (" + ", " / ", ";")
# Liste fermée Q2 : reste collé ressemblant à un fragment de nom.
_GLUED_CHARS = frozenset("-./")
_VALUE_CAP = 80
_REPR_CAP = 200
_COPY_DEPTH_CAP = 100


@dataclass(frozen=True)
class MappingIssue:
    code: str
    message: str
    segment_index: Optional[int] = None

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message,
                "segment_index": self.segment_index}


@dataclass(frozen=True)
class ToolRef:
    """Un outil cité (ou développé par slash) dans un segment."""

    name: str  # sans préfixe yourcut.
    params: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({}))
    note: str = ""
    raw_segment: str = ""
    expanded: bool = False  # True : fabriqué par développement slash
    segment_index: int = 0  # rang parmi les segments non vides

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "params": dict(self.params),
            "note": self.note,
            "raw_segment": self.raw_segment,
            "expanded": self.expanded,
            "segment_index": self.segment_index,
        }


@dataclass(frozen=True)
class MentionedRef:
    """Un outil cité hors tête de segment, jamais promu dans ``tools``."""

    name: str
    segment_index: int = 0
    origin: str = ORIGIN_PARENTHESIZED
    expanded: bool = False   # fabriqué par développement slash
    truncated: bool = False  # suivi d'un reste collé (liste fermée Q2)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "segment_index": self.segment_index,
            "origin": self.origin,
            "expanded": self.expanded,
            "truncated": self.truncated,
        }


@dataclass(frozen=True)
class AiToolMapping:
    raw: Any
    canonical: Optional[str]
    tools: Tuple[str, ...]
    tool_refs: Tuple[ToolRef, ...]
    params: Mapping[str, Any]
    note: str
    category: str
    categories: Tuple[str, ...]
    mentioned_tools: Tuple[str, ...] = ()
    mentioned_refs: Tuple[MentionedRef, ...] = ()
    issues: Tuple[MappingIssue, ...] = ()

    @property
    def ok(self) -> bool:
        return self.canonical is not None and not any(
            i.code in ERROR_CODES for i in self.issues)

    @property
    def codes(self) -> Tuple[str, ...]:
        return tuple(i.code for i in self.issues)

    def to_dict(self) -> dict:
        """Dict JSON strict pour toute entrée, valide ou non.

        ``raw`` chaîne est verbatim (``raw_type="str"``) ; ``None``
        devient ``null`` ; tout autre type est une représentation sûre
        plafonnée, discriminée par ``raw_type`` (jamais la valeur).
        """
        if isinstance(self.raw, str):
            raw_json, raw_type = self.raw, "str"
        elif self.raw is None:
            raw_json, raw_type = None, "NoneType"
        else:
            raw_json, raw_type = _safe_repr(self.raw), type(self.raw).__name__
        return {
            "raw": raw_json,
            "raw_type": raw_type,
            "canonical": self.canonical,
            "tools": list(self.tools),
            "tool_refs": [t.to_dict() for t in self.tool_refs],
            "params": dict(self.params),
            "note": self.note,
            "category": self.category,
            "categories": list(self.categories),
            "mentioned_tools": list(self.mentioned_tools),
            "mentioned_refs": [r.to_dict() for r in self.mentioned_refs],
            "ok": self.ok,
            "issues": [i.to_dict() for i in self.issues],
        }


def _cap(text: str, cap: int) -> str:
    if len(text) <= cap:
        return text
    marker = "…[tronqué]"
    return text[:cap - len(marker)] + marker


def _cap_value(value: Any) -> str:
    try:
        return _cap(repr(value), _VALUE_CAP)
    except Exception:
        return f"<{type(value).__name__}>"


_KNOWN_CONTAINERS = (list, dict, tuple, set, frozenset, bytes, bytearray)


def _safe_repr(value: Any) -> str:
    """Représentation bornée, sans contenu pour les conteneurs connus."""
    if isinstance(value, _KNOWN_CONTAINERS):
        return f"<{type(value).__name__} len={len(value)}>"
    try:
        text = repr(value)
    except Exception:
        return f"<{type(value).__name__} repr failed>"
    return _cap(text, _REPR_CAP)


def _bounded_copy(value: Any, memo: dict, depth: int = 0) -> Any:
    """Copie récursive des seuls conteneurs connus (cycles préservés).

    Feuilles inconnues gardées par référence : aucun ``__deepcopy__``
    arbitraire exécuté. Au-delà de la profondeur plafond, la référence
    d'origine est gardée (égalité préservée, mutation possible).
    """
    if isinstance(value, (str, bytes)) or value is None:
        return value
    if depth > _COPY_DEPTH_CAP:
        return value
    vid = id(value)
    if vid in memo:
        return memo[vid]
    if isinstance(value, list):
        out: list = []
        memo[vid] = out
        out.extend(_bounded_copy(v, memo, depth + 1) for v in value)
        return out
    if isinstance(value, dict):
        out_d: dict = {}
        memo[vid] = out_d
        for k, v in value.items():
            out_d[_bounded_copy(k, memo, depth + 1)] = _bounded_copy(
                v, memo, depth + 1)
        return out_d
    if isinstance(value, tuple):
        out_t = tuple(_bounded_copy(v, memo, depth + 1) for v in value)
        memo[vid] = out_t
        return out_t
    if isinstance(value, (set, frozenset)):
        out_s = type(value)(
            _bounded_copy(v, memo, depth + 1) for v in value)
        memo[vid] = out_s
        return out_s
    if isinstance(value, bytearray):
        out_b = bytearray(value)
        memo[vid] = out_b
        return out_b
    return value


def _coerce_value(text: str) -> Any:
    """Coercition seulement en forme canonique (grammaire Q4).

    bool insensible à la casse ; int ``-?(0|[1-9][0-9]*)`` sauf ``-0`` ;
    float décimal ordinaire fini non sous-débordé. Tout le reste
    (``007``, ``+1``, ``1_000``, chiffres Unicode, ``.5``, ``5.``,
    exposants ``1e3``/``1e999``/``1e-999``, ``nan``, ``inf``) reste la
    chaîne d'origine verbatim : zéro perte, JSON strict garanti.
    """
    lowered = text.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if _INT_RE.match(text) and text != "-0":
        try:
            return int(text)
        except ValueError:
            # Au-delà de la limite de conversion Python (4300 chiffres) :
            # chaîne verbatim, jamais d'exception.
            return text
    if _FLOAT_RE.match(text):
        value = float(text)
        if math.isfinite(value) and not (
                value == 0.0 and any(c in "123456789" for c in text)):
            return value
    return text


# Paires de verbes contrastés : le dernier composant est remplacé.
# Hors paire connue, le suffixe est ajouté (b_y/set -> b_y_set, jamais
# b_set : on n'écrase pas un composant qui n'est pas le verbe opposé).
_SLASH_VERB_PAIRS = frozenset({
    "get", "set", "list", "install", "create", "delete", "open",
    "close", "start", "stop", "enable", "disable", "add", "remove",
    "read", "write", "show", "hide", "lock", "unlock",
})


def _expand_slash(name: str, suffix: str) -> str:
    """workspace_layout_get/set -> workspace_layout_set ; b_y/set ->
    b_y_set ; foo/set -> foo_set (règle unique, mentions incluses)."""
    stem, sep, last = name.rpartition("_")
    if sep and last in _SLASH_VERB_PAIRS and last != suffix:
        return f"{stem}_{suffix}"
    return f"{name}_{suffix}"


def _is_glued(ch: str) -> bool:
    return ch in _GLUED_CHARS or ch.isalpha()


def _split_top_level(text: str) -> list:
    """Découpe sur `` + ``, `` / `` et ``;`` hors parenthèses.

    Retourne [(segment, séparateur_qui_précède)] ; segments vides
    filtrés (``segment_index`` sans trou). Quote-aveugle par décision
    Q4 : une valeur quotée contenant `` + ``/``;`` est découpée ici et
    signalée ensuite par ``unbalanced_quote``.
    """
    parts, buf, depth, sep = [], [], 0, ""
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0:
            matched = next(
                (s for s in _SEPARATORS if text.startswith(s, i)), None)
            if matched:
                parts.append(("".join(buf).strip(), sep))
                buf, sep = [], matched.strip()
                i += len(matched)
                continue
        buf.append(ch)
        i += 1
    parts.append(("".join(buf).strip(), sep))
    return [(seg, s) for seg, s in parts if seg]


def _pieces(segment: str):
    """Fragments positionnés du segment (refactor à spans Q3).

    Retourne ([(offset, nature, texte)], parenthèses) où nature vaut
    ``outside`` ou ``paren`` (contenu, parenthèses imbriquées verbatim)
    et parenthèses est un dict de signaux : ``unclosed`` (offset ou
    None), ``orphan_close`` (bool), ``empty`` ([offsets]).
    """
    pieces, empty = [], []
    unclosed, orphan_close = None, False
    i, outside_start, n = 0, 0, len(segment)
    while i < n:
        ch = segment[i]
        if ch == "(":
            if i > outside_start:
                pieces.append((outside_start, "outside",
                               segment[outside_start:i]))
            depth, j = 1, i + 1
            while j < n and depth:
                if segment[j] == "(":
                    depth += 1
                elif segment[j] == ")":
                    depth -= 1
                j += 1
            if depth:
                unclosed = i
                pieces.append((i, "paren", segment[i + 1:]))
                i = outside_start = n
            else:
                content = segment[i + 1:j - 1]
                if content.strip():
                    pieces.append((i, "paren", content))
                else:
                    empty.append(i)
                i = outside_start = j
        else:
            if ch == ")":
                orphan_close = True
            i += 1
    if outside_start < n:
        pieces.append((outside_start, "outside", segment[outside_start:]))
    return pieces, {"unclosed": unclosed, "orphan_close": orphan_close,
                    "empty": empty}


class _Parser:
    """État d'un mapping : issues, mentions, fragments de note, conflits."""

    def __init__(self) -> None:
        self.issues: list = []
        self.mentioned: list = []
        # (segment_index, offset, texte) — assemblage trié = ordre réel.
        self.note_fragments: list = []
        self._conflict_seen: set = set()

    def issue(self, code: str, message: str,
              segment_index: Optional[int] = None) -> None:
        self.issues.append(MappingIssue(code, message, segment_index))

    def param_conflict(self, segment_index: int, tool: str, key: str,
                       kept: Any, rejected: Any) -> None:
        """Conflit sensible au type, dédupliqué par segment (Q1)."""
        dedup = (segment_index, key, type(kept).__name__, kept,
                 type(rejected).__name__, rejected)
        if dedup in self._conflict_seen:
            return
        self._conflict_seen.add(dedup)
        self.issue(
            PARAM_CONFLICT,
            f"paramètre {key!r} de {tool!r} (segment {segment_index}) "
            f"cité avec deux valeurs ({_cap_value(kept)} puis "
            f"{_cap_value(rejected)}) ; première gardée",
            segment_index)

    def scan_mentions(self, token: str, segment_index: int,
                      origin: str) -> None:
        for m in _TOOL_RE.finditer(token):
            name, suffix = m.group(1), m.group(2)
            glued = (m.end() < len(token) and _is_glued(token[m.end()]))
            if suffix:
                self.mentioned.append(MentionedRef(
                    name, segment_index, origin, expanded=False,
                    truncated=False))
                self.mentioned.append(MentionedRef(
                    _expand_slash(name, suffix), segment_index, origin,
                    expanded=True, truncated=glued))
            else:
                self.mentioned.append(MentionedRef(
                    name, segment_index, origin, expanded=False,
                    truncated=glued))

    def classify(self, text: str, offset: int, segment_index: int,
                 origin: str, params: Optional[dict],
                 tool_name: str) -> None:
        """Classe un fragment : params / orphelins / note / mentions.

        ``params=None`` : segment sans outil, tout paramètre est
        orphelin (verbatim en note + ``orphan_param``, jamais attribué,
        aucun ``param_conflict`` entre orphelins). Sinon les paramètres
        vont à l'outil du segment. La note est normalisée exactement
        (Q3) : tokens découpés sur virgules/blancs et ``;`` (chaque
        morceau ``;`` est un fragment), rejoints par un espace dans un
        fragment et `` ; `` entre fragments ; parenthèses imbriquées et
        tout autre caractère conservés ; ``raw`` fait foi verbatim.
        """
        chunk_start = 0
        for chunk in text.split(";"):
            self._classify_chunk(chunk, offset + chunk_start,
                                 segment_index, origin, params, tool_name)
            chunk_start += len(chunk) + 1

    def _classify_chunk(self, chunk: str, offset: int, segment_index: int,
                        origin: str, params: Optional[dict],
                        tool_name: str) -> None:
        note_tokens: list = []
        note_start = [offset]

        def add_note(token: str, abs_offset: int) -> None:
            if not note_tokens:
                note_start[0] = abs_offset
            note_tokens.append(token)

        def flush() -> None:
            if note_tokens:
                self.note_fragments.append(
                    (segment_index, note_start[0], " ".join(note_tokens)))
                note_tokens.clear()

        i, n = 0, len(chunk)
        while i < n:
            while i < n and (chunk[i].isspace() or chunk[i] == ","):
                i += 1
            if i >= n:
                break
            quoted = _QUOTED_START_RE.match(chunk, i)
            if quoted:
                i = self._classify_quoted(
                    chunk, i, quoted, segment_index, origin, params,
                    tool_name, add_note, offset, flush)
                continue
            j = i
            while j < n and not chunk[j].isspace() and chunk[j] != ",":
                j += 1
            token_start, token, i = i, chunk[i:j], j
            m = _PARAM_RE.match(token)
            if m:
                self._accept_param(m.group(1), _coerce_value(m.group(2)),
                                   token, segment_index, params, tool_name,
                                   offset + token_start, flush)
            else:
                add_note(token, offset + token_start)
                self.scan_mentions(token, segment_index, origin)
        flush()

    def _classify_quoted(self, chunk: str, i: int, quoted: Any,
                         segment_index: int, origin: str,
                         params: Optional[dict], tool_name: str,
                         add_note, offset: int, flush) -> int:
        """Valeur quotée : protège les espaces seuls (décision Q4).

        Valeur déquotée chaîne verbatim, jamais coercée. Quote non
        fermée, contenu structurel (``,;()``) ou reste collé :
        ``unbalanced_quote``, candidat verbatim en note, aucun param.
        Balayage borné : le candidat est consommé, jamais rescanné.
        """
        key, quote = quoted.group(1), quoted.group(2)
        start = quoted.end()
        close = chunk.find(quote, start)
        if close == -1:
            candidate = chunk[i:].strip()
            self.issue(UNBALANCED_QUOTE,
                       f"quote non fermée pour {key!r} "
                       f"(segment {segment_index}) ; token en note",
                       segment_index)
            add_note(candidate, offset + i)
            self.scan_mentions(candidate, segment_index, origin)
            return len(chunk)
        content = chunk[start:close]
        end = close + 1
        glued_junk = end < len(chunk) and not (
            chunk[end].isspace() or chunk[end] == ",")
        if glued_junk:
            while end < len(chunk) and not (
                    chunk[end].isspace() or chunk[end] == ","):
                end += 1
        if glued_junk or any(c in content for c in ",;()"):
            candidate = chunk[i:end]
            self.issue(UNBALANCED_QUOTE,
                       f"valeur quotée structurelle ou mal fermée pour "
                       f"{key!r} (segment {segment_index}) ; token en note",
                       segment_index)
            add_note(candidate, offset + i)
            self.scan_mentions(candidate, segment_index, origin)
            return end
        self._accept_param(key, content, chunk[i:end], segment_index,
                           params, tool_name, offset + i, flush)
        return end

    def _accept_param(self, key: str, value: Any, token: str,
                      segment_index: int, params: Optional[dict],
                      tool_name: str, token_offset: int, flush) -> None:
        if params is None:
            flush()
            self.issue(ORPHAN_PARAM,
                       f"paramètre orphelin {key!r} sans outil "
                       f"(segment {segment_index}) ; verbatim en note, "
                       f"attribué à aucun outil",
                       segment_index)
            self.note_fragments.append((segment_index, token_offset, token))
            return
        if key in params:
            kept = params[key]
            if type(kept) is not type(value) or kept != value:
                self.param_conflict(segment_index, tool_name, key,
                                    kept, value)
        else:
            params[key] = value



def _invalid(raw: Any, code: str, message: str) -> AiToolMapping:
    return AiToolMapping(
        raw=_bounded_copy(raw, {}), canonical=None, tools=(), tool_refs=(),
        params=MappingProxyType({}), note="", category="invalid",
        categories=("invalid",),
        issues=(MappingIssue(code, message),))


def map_ai_tool(raw: Any) -> AiToolMapping:
    """Décompose un ``ai_tool`` composite. Pure, ne lève jamais."""
    if not isinstance(raw, str):
        return _invalid(raw, NOT_A_STRING,
                        f"ai_tool non textuel: {type(raw).__name__}")
    if not raw.strip():
        return _invalid(raw, EMPTY, "ai_tool vide")

    parser = _Parser()
    refs: list = []
    separators: set = set()
    saw_slash_suffix = False
    saw_dotted = False
    saw_glued = False

    for segment_index, (segment, sep) in enumerate(
            _split_top_level(raw.strip())):
        if sep:
            separators.add(sep)
        pieces, parens = _pieces(segment)
        if parens["unclosed"] is not None:
            parser.issue(UNBALANCED_PARENTHESES,
                         f"parenthèse ouvrante non fermée "
                         f"(segment {segment_index}) ; contenu en note",
                         segment_index)
        if parens["orphan_close"]:
            parser.issue(UNBALANCED_PARENTHESES,
                         f"parenthèse fermante orpheline "
                         f"(segment {segment_index}) ; caractère en note",
                         segment_index)
        for _off in parens["empty"]:
            parser.issue(EMPTY_PARENTHESES,
                         f"parenthèse vide (segment {segment_index})",
                         segment_index)

        m = _TOOL_RE.match(segment)
        if not m:
            # Segment sans outil en tête : rien promu, rien jeté.
            for offset, kind, text in pieces:
                origin = (ORIGIN_PARENTHESIZED if kind == "paren"
                          else ORIGIN_NO_TOOL_SEGMENT)
                parser.classify(text, offset, segment_index, origin,
                                None, "")
            continue

        name, suffix = m.group(1), m.group(2)
        names = [(name, False)]
        if suffix:
            saw_slash_suffix = True
            fabricated = _expand_slash(name, suffix)
            names.append((fabricated, True))
            parser.issue(
                SLASH_SUFFIX_EXPANDED,
                f"suffixe slash {name}/{suffix} développé en "
                f"{fabricated!r} (segment {segment_index}) ; outil "
                f"fabriqué, à valider contre le registre",
                segment_index)
        if "." in name:
            saw_dotted = True
            parser.issue(NON_FLAT_NAME,
                         f"nom non plat {name!r} (segment "
                         f"{segment_index}) ; gardé tel quel",
                         segment_index)
        if m.end() < len(segment) and _is_glued(segment[m.end()]):
            saw_glued = True
            parser.issue(
                GLUED_SUFFIX,
                f"reste collé {segment[m.end()]!r} après {name!r} "
                f"(segment {segment_index}) ; canonique tronqué, "
                f"inutilisable, reste en note",
                segment_index)

        params: dict = {}
        frag_mark = len(parser.note_fragments)
        for offset, kind, text in pieces:
            if kind == "outside" and offset == 0:
                tail = text[m.end():]
                if tail.strip():
                    parser.classify(tail, m.end(), segment_index,
                                    ORIGIN_TAIL, params, name)
            elif kind == "paren":
                parser.classify(text, offset, segment_index,
                                ORIGIN_PARENTHESIZED, params, name)
            else:
                parser.classify(text, offset, segment_index,
                                ORIGIN_TAIL, params, name)
        segment_note = " ; ".join(
            t for (si, _o, t) in parser.note_fragments[frag_mark:]
            if si == segment_index)
        for ref_name, expanded in names:
            refs.append(ToolRef(
                name=ref_name,
                params=MappingProxyType(dict(params)),
                note=segment_note,
                raw_segment=segment,
                expanded=expanded,
                segment_index=segment_index,
            ))

    tools: list = []
    seen: set = set()
    for ref in refs:
        if ref.name not in seen:
            seen.add(ref.name)
            tools.append(ref.name)

    merged: dict = {}
    for ref in refs:
        for key, value in ref.params.items():
            if key in merged:
                kept = merged[key]
                if type(kept) is not type(value) or kept != value:
                    parser.param_conflict(ref.segment_index, ref.name,
                                          key, kept, value)
            else:
                merged[key] = value

    # Codes de mention différés : l'exemption « déjà promu » exige tools.
    mentioned_tools: list = []
    mentioned_seen: set = set()
    code_seen: set = set()

    def mention_issue(code: str, ref: MentionedRef, message: str) -> None:
        key = (code, ref.segment_index, ref.name, ref.origin)
        if key not in code_seen:
            code_seen.add(key)
            parser.issue(code, message, ref.segment_index)

    for ref in parser.mentioned:
        promoted_exact = (ref.name in seen and not ref.expanded
                          and not ref.truncated)
        if ref.name not in seen and ref.name not in mentioned_seen:
            mentioned_seen.add(ref.name)
            mentioned_tools.append(ref.name)
        if promoted_exact:
            continue
        if ref.origin == ORIGIN_TAIL and ref.name not in seen:
            mention_issue(
                MENTIONED_TOOL_NOT_PROMOTED, ref,
                f"outil {ref.name!r} cité en queue de segment "
                f"{ref.segment_index} sans séparateur reconnu ; "
                f"mention, jamais promu")
        if ref.truncated:
            mention_issue(
                MENTIONED_TOOL_TRUNCATED, ref,
                f"mention {ref.name!r} tronquée par un reste collé "
                f"(segment {ref.segment_index}) ; inutilisable")
        if ref.expanded:
            mention_issue(
                MENTIONED_SLASH_EXPANDED, ref,
                f"mention développée par slash en {ref.name!r} "
                f"(segment {ref.segment_index}) ; outil fabriqué, "
                f"pas une dépendance")

    note = " ; ".join(
        t for (_si, _o, t) in sorted(
            parser.note_fragments, key=lambda f: (f[0], f[1])))

    form: list = []
    if "+" in separators:
        form.append("plus")
    if "/" in separators:
        form.append("slash_list")
    if ";" in separators:
        form.append("semicolon")
    if saw_slash_suffix:
        form.append("slash_suffix")
    if saw_dotted:
        form.append("dotted")
    if merged:
        form.append("with_params")
    if note:
        form.append("with_note")
    if not form:
        form.append("simple")

    if not tools:
        parser.issue(NO_TOOL_FOUND,
                     "aucun outil yourcut.* identifiable ; rien deviné")
        if not note:
            note = raw.strip()
            if "with_note" not in form:
                form = [c for c in form if c != "simple"] + ["with_note"]
        category = "invalid"
        categories = ("invalid",) + tuple(
            c for c in form if c != "simple")
    elif saw_glued:
        category = form[0]
        categories = tuple(form) + ("invalid",)
    else:
        category = form[0]
        categories = tuple(form)

    return AiToolMapping(
        raw=raw,
        canonical=tools[0] if tools else None,
        tools=tuple(tools),
        tool_refs=tuple(refs),
        params=MappingProxyType(merged),
        note=note,
        category=category,
        categories=categories,
        mentioned_tools=tuple(mentioned_tools),
        mentioned_refs=tuple(parser.mentioned),
        issues=tuple(parser.issues),
    )


def map_many(values: Iterable[Any]) -> Tuple[AiToolMapping, ...]:
    """Mappe une collection de champs ``ai_tool``, dans l'ordre.

    Refuse chaîne/bytes/mapping/set/non-itérable (erreur de
    programmation) par ``TypeError`` nommant le type reçu. Accepte
    liste/tuple/générateur (consommé une fois). « Ne lève jamais »
    vaut pour les éléments, pas pour le conteneur.
    """
    if isinstance(values, (str, bytes, bytearray, Mapping, set,
                           frozenset)):
        raise TypeError(
            f"map_many attend un itérable de champs ai_tool, pas "
            f"{type(values).__name__}")
    try:
        iterator = iter(values)
    except TypeError:
        raise TypeError(
            f"map_many attend un itérable de champs ai_tool, pas "
            f"{type(values).__name__}") from None
    return tuple(map_ai_tool(v) for v in iterator)

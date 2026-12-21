"""Mapping pur d'un champ ``ai_tool`` composite vers une forme structurée.

Les rapports du catalogue (1320 fonctionnalités) écrivent ``ai_tool`` en
texte libre composite, par exemple::

    yourcut.project_create
    yourcut.project_template_list + yourcut.project_create_from_template
    yourcut.history_undo / yourcut.history_redo (existants)
    yourcut.workspace_layout_get/set (proposé)
    yourcut.workspace_mode_set mode=fullscreen (proposé)
    yourcut.track_add (kind=audio)
    yourcut.qa_report (existant); yourcut.audio_loudness_read (propose)
    yourcut.effects.noise.apply
    yourcut.project_open (alias propose de yourcut.project_get)

Ce prototype décompose une telle chaîne, sans E/S ni exception sur entrée
illisible, en :

- ``canonical`` : premier outil cité, sans le préfixe ``yourcut.``
  (``None`` si aucun outil n'est identifiable — on ne devine pas) ;
- ``tools`` : liste ordonnée de tous les outils cités hors parenthèses,
  suffixes ``get/set`` développés, doublons retirés en gardant l'ordre ;
- ``params`` : paramètres ``clé=valeur`` (nus ou parenthésés) fusionnés ;
- ``note`` : tout le reste du texte (statut proposé/existant, précisions,
  segments sans outil), jamais jeté ;
- ``raw`` : la chaîne d'origine, inchangée.

Un outil cité *dans* une parenthèse (``alias propose de yourcut.project_get``)
n'est pas un outil de la liste : il part dans ``mentioned_tools`` et la
parenthèse reste dans la note. Aucun JSON réel n'est lu ni modifié ici.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional, Tuple

PREFIX = "yourcut."

# Nom d'outil : yourcut.<segment>[.<segment>...] éventuellement suivi d'un
# suffixe slash court (get/set, list/install).
_TOOL_RE = re.compile(
    r"yourcut\.([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)(?:/([a-z][a-z0-9_]*))?"
)
_PARAM_RE = re.compile(r"^([a-z][a-z0-9_]*)=([^\s,;()]+)$")
_SEPARATORS = (" + ", " / ", ";")


@dataclass(frozen=True)
class MappingIssue:
    code: str
    message: str


@dataclass(frozen=True)
class ToolRef:
    """Un outil cité dans un segment, avec ses paramètres et sa note."""

    name: str  # sans préfixe yourcut.
    params: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    note: str = ""
    raw_segment: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "params": dict(self.params),
            "note": self.note,
            "raw_segment": self.raw_segment,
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
    issues: Tuple[MappingIssue, ...] = ()

    @property
    def ok(self) -> bool:
        return self.canonical is not None and not any(
            i.code in _ERROR_CODES for i in self.issues
        )

    @property
    def codes(self) -> Tuple[str, ...]:
        return tuple(i.code for i in self.issues)

    def to_dict(self) -> dict:
        return {
            "raw": self.raw,
            "canonical": self.canonical,
            "tools": list(self.tools),
            "tool_refs": [t.to_dict() for t in self.tool_refs],
            "params": dict(self.params),
            "note": self.note,
            "category": self.category,
            "categories": list(self.categories),
            "mentioned_tools": list(self.mentioned_tools),
            "ok": self.ok,
            "issues": [
                {"code": i.code, "message": i.message} for i in self.issues
            ],
        }


_ERROR_CODES = frozenset({"not_a_string", "empty", "no_tool_found"})


def _coerce_value(text: str) -> Any:
    if text in ("true", "True"):
        return True
    if text in ("false", "False"):
        return False
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def _split_top_level(text: str) -> list:
    """Découpe sur `` + ``, `` / `` et ``;`` hors parenthèses.

    Retourne [(segment, séparateur_qui_précède)] ; le premier séparateur
    est ``""``. Un ``+`` collé (``sections.hsl+hsl_show_mask``) ou dans une
    parenthèse ne découpe pas.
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
                (s for s in _SEPARATORS if text.startswith(s, i)), None
            )
            if matched:
                parts.append(("".join(buf).strip(), sep))
                buf, sep = [], matched.strip()
                i += len(matched)
                continue
        buf.append(ch)
        i += 1
    parts.append(("".join(buf).strip(), sep))
    return [(seg, s) for seg, s in parts if seg]


def _extract_parentheses(segment: str):
    """Retourne (texte_hors_parenthèses, [contenus], déséquilibré?)."""
    out, groups, buf, depth = [], [], [], 0
    for ch in segment:
        if ch == "(":
            if depth == 0:
                buf = []
            else:
                buf.append(ch)
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
            if depth == 0:
                groups.append("".join(buf).strip())
            else:
                buf.append(ch)
        elif depth:
            buf.append(ch)
        else:
            out.append(ch)
    unbalanced = depth > 0
    if unbalanced and buf:
        groups.append("".join(buf).strip())
    return "".join(out).strip(), groups, unbalanced


def _parse_params_and_note(text: str, params: dict, notes: list,
                           issues: list, mentioned: list) -> None:
    """Classe un fragment (parenthèse ou queue de segment).

    ``clé=valeur`` (séparés par virgules/espaces) -> params ; un outil cité
    -> mentioned (jamais ajouté à la liste) ; le reste -> note, mot pour mot.
    """
    if not text:
        return
    for m in _TOOL_RE.finditer(text):
        mentioned.append(m.group(1))
    rest = []
    for token in re.split(r"[,\s]+", text.strip()):
        if not token:
            continue
        m = _PARAM_RE.match(token)
        if m:
            key, value = m.group(1), _coerce_value(m.group(2))
            if key in params and params[key] != value:
                issues.append(MappingIssue(
                    "param_conflict",
                    f"paramètre {key!r} cité avec deux valeurs "
                    f"({params[key]!r} puis {value!r}) ; première gardée",
                ))
            else:
                params.setdefault(key, value)
        else:
            rest.append(token)
    if rest:
        notes.append(" ".join(rest))


def map_ai_tool(raw: Any) -> AiToolMapping:
    """Décompose un ``ai_tool`` composite. Pure, ne lève jamais."""
    if not isinstance(raw, str):
        return AiToolMapping(
            raw=raw, canonical=None, tools=(), tool_refs=(),
            params=MappingProxyType({}), note="", category="invalid",
            categories=("invalid",),
            issues=(MappingIssue("not_a_string",
                                 f"ai_tool non textuel: {type(raw).__name__}"),),
        )
    if not raw.strip():
        return AiToolMapping(
            raw=raw, canonical=None, tools=(), tool_refs=(),
            params=MappingProxyType({}), note="", category="invalid",
            categories=("invalid",),
            issues=(MappingIssue("empty", "ai_tool vide"),),
        )

    issues: list = []
    mentioned: list = []
    refs: list = []
    global_notes: list = []
    separators = set()
    saw_slash_suffix = False
    saw_dotted = False

    for segment, sep in _split_top_level(raw.strip()):
        if sep:
            separators.add(sep)
        head, groups, unbalanced = _extract_parentheses(segment)
        if unbalanced:
            issues.append(MappingIssue(
                "unbalanced_parentheses",
                f"parenthèse non fermée dans {segment!r} ; contenu en note"))
        m = _TOOL_RE.search(head)
        if not m or m.start() != 0:
            # Segment sans outil en tête : tout part en note, rien n'est jeté.
            if head:
                _parse_params_and_note(head, {}, global_notes, issues, mentioned)
            for g in groups:
                _parse_params_and_note(g, {}, global_notes, issues, mentioned)
            continue
        name, suffix = m.group(1), m.group(2)
        names = [name]
        if suffix:
            saw_slash_suffix = True
            # workspace_layout_get/set -> ..._get + ..._set ;
            # marketplace_plugin_list/install -> ..._list + ..._install.
            stem = name.rsplit("_", 1)[0] if "_" in name else name
            names.append(f"{stem}_{suffix}")
        if "." in name:
            saw_dotted = True
            issues.append(MappingIssue(
                "non_flat_name",
                f"nom non plat {name!r} (sous-espace pointé) ; gardé tel quel"))
        params: dict = {}
        notes: list = []
        tail = head[m.end():].strip()
        if tail:
            _parse_params_and_note(tail, params, notes, issues, mentioned)
        for g in groups:
            _parse_params_and_note(g, params, notes, issues, mentioned)
        for n in names:
            refs.append(ToolRef(
                name=n,
                params=MappingProxyType(dict(params)),
                note=" ; ".join(notes),
                raw_segment=segment,
            ))

    tools: list = []
    for ref in refs:
        if ref.name not in tools:
            tools.append(ref.name)
    merged: dict = {}
    for ref in refs:
        for key, value in ref.params.items():
            if key in merged and merged[key] != value:
                issues.append(MappingIssue(
                    "param_conflict",
                    f"paramètre {key!r} différent entre outils "
                    f"({merged[key]!r} puis {value!r}) ; voir tool_refs"))
            else:
                merged.setdefault(key, value)
    note_parts = [r.note for r in refs if r.note] + global_notes
    # Notes identiques répétées par développement get/set : une seule fois.
    note = " ; ".join(dict.fromkeys(note_parts))

    categories: list = []
    if "+" in separators:
        categories.append("plus")
    if "/" in separators:
        categories.append("slash_list")
    if ";" in separators:
        categories.append("semicolon")
    if saw_slash_suffix:
        categories.append("slash_suffix")
    if saw_dotted:
        categories.append("dotted")
    if merged:
        categories.append("with_params")
    if note:
        categories.append("with_note")
    if not categories:
        categories.append("simple")
    # Catégorie principale : le séparateur composite prime, puis le suffixe,
    # le pointé, les paramètres, la note, enfin le cas simple.
    category = categories[0]

    if not tools:
        issues.append(MappingIssue(
            "no_tool_found", "aucun outil yourcut.* identifiable ; rien deviné"))
        if not note:
            note = raw.strip()

    return AiToolMapping(
        raw=raw,
        canonical=tools[0] if tools else None,
        tools=tuple(tools),
        tool_refs=tuple(refs),
        params=MappingProxyType(merged),
        note=note,
        category=category,
        categories=tuple(categories),
        mentioned_tools=tuple(dict.fromkeys(mentioned)),
        issues=tuple(issues),
    )


def map_many(values: Iterable[Any]) -> Tuple[AiToolMapping, ...]:
    """Mappe une collection de champs ``ai_tool``, dans l'ordre."""
    return tuple(map_ai_tool(v) for v in values)

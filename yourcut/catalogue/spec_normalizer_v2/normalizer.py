"""Normaliseur ``spec.json`` v2 — logique pure, prototype non appliqué.

Références : ``docs/catalogue/plan-spec-v1.md`` (schéma v1),
``docs/catalogue/qa-spec-normalizer.md`` (P1 pertes silencieuses,
P1-2 divergences, P2 types/bornes),
``docs/catalogue/plan-corrections-spec-normalizer.md`` (arbitrages
hybrides recommandés) et ``docs/catalogue/qa-plan-corrections-spec.md``
(6 bloquants : idempotence ``ai_tool_raw``, ``constraints`` str réels,
``module`` avec chemin réel, tri, ``features_sans_outil``, ``null``).
Le détail des arbitrages retenus par ce prototype est dans
``docs/catalogue/spec-normalizer-v2.md`` ; ils restent à valider par le
coordinateur (porte D0 du plan de corrections) avant tout applicateur.

Contrat : dict JSON-like en entrée, dict en sortie, **aucune I/O**,
entrée jamais mutée, idempotent sur sa propre sortie. Principe
directeur : rien n'est jeté — chaque clé présente est consommée,
préservée verbatim dans ``extra``, ou rejetée par ``SpecError`` /
``SpecConflictError`` explicite. Aucun écrasement silencieux.

``reconstruct_agent_045`` reconstruit **en mémoire** le spec manquant
de l'agent 045 depuis sa slice + son rapport, sans inventer de
paramètres. Elle n'écrit rien.
"""

from __future__ import annotations

import copy
import math
import re

SCHEMA_VERSION = 1
MAX_DEPTH = 100

_CANONICAL_TOOL = re.compile(r"^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
_DICT_KEY_ID = re.compile(r"^(0|[1-9][0-9]*)$")


class SpecError(ValueError):
    """Spec illisible ou hors schéma (type inattendu, borne violée…)."""


class SpecConflictError(SpecError):
    """Alias co-présents ou valeurs incompatibles : refus, pas d'écrasement."""


# --- contrat d'entrée : JSON-like, profondeur bornée, cycles rejetés ------

def _check_json_like(value, where: str) -> None:
    """Rejette non-JSON-like, cycles et profondeur > MAX_DEPTH.

    Itératif (pas de RecursionError brute) ; les messages ne recopient
    jamais la valeur, seulement chemin tronqué, type et longueur.
    """
    stack = [(value, 1, where, False)]
    ancestors: set[int] = set()
    while stack:
        node, depth, path, exiting = stack.pop()
        if exiting:
            ancestors.discard(id(node))
            continue
        if depth > MAX_DEPTH:
            raise SpecError(
                f"{path}: profondeur > {MAX_DEPTH} (limite documentée)")
        if isinstance(node, dict):
            if id(node) in ancestors:
                raise SpecError(f"{path}: structure cyclique rejetée")
            ancestors.add(id(node))
            stack.append((node, depth, path, True))
            for key, sub in node.items():
                if not isinstance(key, str):
                    raise SpecError(
                        f"{path}: clé non-str {type(key).__name__} rejetée")
                stack.append((sub, depth + 1,
                              f"{path}.{key[:40]}", False))
        elif isinstance(node, list):
            if id(node) in ancestors:
                raise SpecError(f"{path}: structure cyclique rejetée")
            ancestors.add(id(node))
            stack.append((node, depth, path, True))
            for index, sub in enumerate(node):
                stack.append((sub, depth + 1, f"{path}[{index}]", False))
        elif isinstance(node, bool) or node is None or isinstance(node, str):
            pass
        elif isinstance(node, int):
            pass
        elif isinstance(node, float):
            if not math.isfinite(node):
                raise SpecError(f"{path}: float non fini rejeté")
        else:
            raise SpecError(
                f"{path}: type {type(node).__name__} hors contrat JSON-like")


def _strict_key(value):
    """Clé d'égalité profonde stricte : 1, True et 1.0 sont distincts."""
    if isinstance(value, bool):
        return ("bool", value)
    if value is None:
        return ("null",)
    if isinstance(value, int):
        return ("int", value)
    if isinstance(value, float):
        return ("float", repr(value))
    if isinstance(value, str):
        return ("str", value)
    if isinstance(value, list):
        return ("list", tuple(_strict_key(v) for v in value))
    if isinstance(value, dict):
        return ("dict", tuple(sorted(
            (k, _strict_key(v)) for k, v in value.items())))
    raise SpecError(f"type {type(value).__name__} hors contrat JSON-like")


def _strict_equal(a, b) -> bool:
    return _strict_key(a) == _strict_key(b)


# --- petits helpers --------------------------------------------------------

def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _pick(raw: dict, aliases: tuple[str, ...], canonical: str):
    """(alias présent, valeur) ou (None, None). Présence compte, null
    compris : plus d'un alias présent = conflit, même à valeurs égales.
    Exceptions documentées (extraction nom/label, conteneurs racine)
    sont gérées hors de ce helper — voir spec-normalizer-v2.md §null."""
    present = [a for a in aliases if a in raw]
    if len(present) > 1:
        raise SpecConflictError(
            f"conflit d'alias pour {canonical!r}: {present} co-présents")
    if not present:
        return None, None
    return present[0], raw[present[0]]


def _put_extra(extra: dict, key: str, value, where: str) -> None:
    """Collision extra : valeurs profondément égales acceptées
    (reprise partielle / idempotence), différentes = conflit."""
    if key in extra:
        if _strict_equal(extra[key], value):
            return
        raise SpecConflictError(
            f"{where}: extra[{key[:40]!r}] déjà présent avec une valeur "
            f"différente ({type(extra[key]).__name__} vs "
            f"{type(value).__name__}), refus d'écraser")
    extra[key] = copy.deepcopy(value)


def _extra_of(raw: dict, where: str) -> dict:
    if "extra" not in raw or raw["extra"] is None:
        return {}
    if not isinstance(raw["extra"], dict):
        raise SpecError(f"{where}.extra: dict attendu, "
                        f"{type(raw['extra']).__name__} reçu")
    return copy.deepcopy(raw["extra"])


def _str_list(value, canonical: str) -> list:
    """null → [] ; str → [str] ; liste de str copiée ; sinon erreur."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return list(value)
    raise SpecError(f"{canonical}: str ou liste de str attendus")


def _container(value, canonical: str, *, dict_as_item: bool = False):
    """null → [] ; str → [str] ; liste copiée ; dict préservé
    (ou [dict] si dict_as_item, cas security) ; sinon erreur."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return copy.deepcopy(value)
    if isinstance(value, dict):
        return [copy.deepcopy(value)] if dict_as_item \
            else copy.deepcopy(value)
    raise SpecError(f"{canonical}: str, liste ou dict attendus, "
                    f"{type(value).__name__} reçu")


def _opt_str(value, canonical: str, *, non_empty: bool = False):
    if value is None:
        return None
    if not isinstance(value, str) or (non_empty and not value.strip()):
        raise SpecError(f"{canonical}: str"
                        f"{' non vide' if non_empty else ''} ou null attendu, "
                        f"{type(value).__name__} reçu")
    return value


def _req_str(value, canonical: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SpecError(f"{canonical}: str non vide requis, "
                        f"{type(value).__name__} reçu")
    return value


# --- outils ----------------------------------------------------------------

_TOOL_ALIASES = {
    "parameters": ("parameters", "params"),
    "approval": ("approval", "approbation"),
    "engine": ("engine", "moteur", "motor"),
    "status": ("status", "state"),
    "constraints": ("constraints", "contraintes"),
}
_TOOL_KNOWN = frozenset(
    {"feature_id", "feature", "id", "name", "tool", "ai_tool",
     "label_fr", "feature_name", "description_fr", "description",
     "ai_tool_raw", "approval_required", "extra"}
    | {a for aliases in _TOOL_ALIASES.values() for a in aliases})


def _parse_tool_name(value: str):
    """(nom canonique ou None, note ou None). Séparateur d'annotation :
    tout blanc (espace, tabulation…), pas seulement l'espace."""
    text = value.strip()
    if _CANONICAL_TOOL.match(text):
        return text, None
    parts = text.split(None, 1)
    if len(parts) == 2 and _CANONICAL_TOOL.match(parts[0]):
        return parts[0], parts[1].strip() or None
    return None, None


def _normalize_tool(raw, *, feature_id_hint=None,
                    feature_meta: dict | None = None) -> dict:
    if not isinstance(raw, dict):
        raise SpecError(f"outil: dict attendu, {type(raw).__name__} reçu")
    extra = _extra_of(raw, "outil")
    if "ai_tool_note" in extra and not isinstance(extra["ai_tool_note"], str):
        raise SpecError("outil.extra.ai_tool_note: str attendu")

    # feature_id : feature_id | id | feature entier. feature booléen /
    # float / autre = SpecError (bool ⊂ int en Python : garde _is_int).
    # feature null = absent ; feature str = libellé (71 cas réels).
    if "feature" in raw and raw["feature"] is not None \
            and not _is_int(raw["feature"]) \
            and not isinstance(raw["feature"], str):
        raise SpecError(f"outil.feature: int ou str attendu, "
                        f"{type(raw['feature']).__name__} reçu")
    fid_aliases = ("feature_id", "id") + (
        ("feature",) if _is_int(raw.get("feature")) else ())
    _, fid = _pick(raw, fid_aliases, "feature_id")
    if fid is not None and (not _is_int(fid) or fid < 1):
        raise SpecError(f"feature_id: int >= 1 attendu, "
                        f"{type(fid).__name__} reçu")
    if feature_id_hint is not None:
        if fid is not None and fid != feature_id_hint:
            raise SpecConflictError(
                f"feature_id {fid} != id de la feature/clé "
                f"{feature_id_hint}")
        fid = feature_id_hint

    # Label : label_fr | feature_name | description_fr | feature str.
    # null = absent (extraction) ; >1 non-null = conflit ; non-str = erreur.
    label_aliases = [k for k in ("label_fr", "feature_name",
                                 "description_fr")
                     if raw.get(k) is not None]
    if isinstance(raw.get("feature"), str):
        label_aliases.append("feature")
    if len(label_aliases) > 1:
        raise SpecConflictError(
            f"conflit d'alias pour 'label_fr': {label_aliases} co-présents")
    label_fr = None
    if label_aliases:
        label_fr = _opt_str(raw[label_aliases[0]], "label_fr",
                            non_empty=True)
    description = _opt_str(raw.get("description"), "description")

    # Candidats nom : name | tool | ai_tool (chaînes). null = absent.
    candidates: dict[str, str] = {}
    for key in ("name", "tool", "ai_tool"):
        if raw.get(key) is not None:
            candidates[key] = _opt_str(raw[key], f"outil.{key}",
                                       non_empty=True)
    raw_in = _opt_str(raw.get("ai_tool_raw"), "ai_tool_raw", non_empty=True)
    parsed = {k: _parse_tool_name(v) for k, v in candidates.items()}
    canonical = {n for n, _ in parsed.values() if n}
    if len(canonical) > 1:
        raise SpecConflictError(
            f"noms d'outil canoniques divergents: {sorted(canonical)}")

    name = None
    ai_tool_raw = None
    if canonical:
        name = canonical.pop()
        if extra.get("ai_tool_note") == "a_trancher":
            raise SpecConflictError(
                "outil: marqueur a_trancher incompatible avec un nom "
                "canonique")
        notes = {note for n, note in parsed.values() if n == name and note}
        if len(notes) > 1:
            keys = [k for k, (n, note) in parsed.items()
                    if n == name and note]
            raise SpecConflictError(
                f"annotations divergentes du même outil via {keys}: "
                f"{len(notes)} notes différentes")
        derived_note = notes.pop() if notes else None
        if raw_in is not None:
            raw_name, raw_note = _parse_tool_name(raw_in)
            coherent = (raw_in in candidates.values()
                        or raw_name == name
                        or raw_in == label_fr)
            if not coherent:
                raise SpecConflictError(
                    "ai_tool_raw incohérent: ni égal à un candidat, ni "
                    "extraction donnant name, ni égal à label_fr")
            ai_tool_raw = raw_in
            if raw_name == name and raw_note:
                if derived_note and derived_note != raw_note:
                    raise SpecConflictError(
                        "annotation de ai_tool_raw divergente de celle "
                        "du candidat")
                derived_note = raw_note
        else:
            for key in ("name", "tool", "ai_tool"):
                if key in parsed and parsed[key][0] == name:
                    ai_tool_raw = candidates[key]
                    break
        if derived_note:
            _put_extra(extra, "ai_tool_note", derived_note, "outil")
        # Comptabilité des candidats : chacun est raw, label, ou extra.
        for key, value in candidates.items():
            if value in (ai_tool_raw, label_fr, name):
                continue
            if parsed[key][0] == name:
                _put_extra(extra, f"name_from_{key}", value, "outil")
            elif label_fr is None:
                label_fr = value
            else:
                _put_extra(extra, f"label_from_{key}", value, "outil")
    elif candidates:
        # Aucun nom canonique : name null marqué a_trancher, rien
        # d'inventé (segment numérique agent_039, libellé seul).
        tool_like = [k for k, v in candidates.items()
                     if v.strip().startswith("yourcut.")]
        label_like = [k for k in candidates if k not in tool_like]
        if label_fr is None and label_like:
            label_fr = candidates[label_like[0]]
        if raw_in is not None:
            raw_name, _ = _parse_tool_name(raw_in)
            coherent = (raw_in in candidates.values()
                        or raw_in == label_fr
                        or extra.get("ai_tool_note") == "a_trancher")
            if raw_name is not None or not coherent:
                raise SpecConflictError(
                    "ai_tool_raw incohérent avec un item sans nom "
                    "canonique")
            ai_tool_raw = raw_in
        else:
            ai_tool_raw = candidates[tool_like[0]] if tool_like \
                else candidates[label_like[0]]
        _put_extra(extra, "ai_tool_note", "a_trancher", "outil")
        for key, value in candidates.items():
            if value == ai_tool_raw or value == label_fr:
                continue
            prefix = "name_from" if key in tool_like else "label_from"
            _put_extra(extra, f"{prefix}_{key}", value, "outil")
    else:
        # Aucun candidat : seul un ai_tool_raw marqué/cohérent (relecture
        # v1 annotée, numérique, libellé seul) est admis. tools[{}] vide
        # = SpecError explicite (asymétrie assumée vs feature sans outil,
        # préservée verbatim en extra.features_sans_outil).
        if raw_in is None:
            raise SpecError(
                "outil sans candidat nom ni ai_tool_raw: refus d'inventer")
        ai_tool_raw = raw_in
        raw_name, raw_note = _parse_tool_name(raw_in)
        if raw_name is not None:
            if extra.get("ai_tool_note") == "a_trancher":
                raise SpecConflictError(
                    "outil: marqueur a_trancher incompatible avec un "
                    "ai_tool_raw canonique")
            name = raw_name
            if raw_note:
                _put_extra(extra, "ai_tool_note", raw_note, "outil")
        else:
            if label_fr is None and not raw_in.strip().startswith("yourcut."):
                label_fr = raw_in
            _put_extra(extra, "ai_tool_note", "a_trancher", "outil")

    tool = {
        "feature_id": fid,
        "name": name,
        "label_fr": label_fr,
        "description": description,
        "parameters": None,
        "approval": None,
        "engine": None,
        "status": None,
        "constraints": None,
        "ai_tool_raw": ai_tool_raw,
        "extra": extra,
    }
    for canonical_key, aliases in _TOOL_ALIASES.items():
        _, value = _pick(raw, aliases, canonical_key)
        if value is None:
            continue
        if canonical_key == "parameters":
            if not isinstance(value, (dict, list)):
                raise SpecError("parameters: dict, liste ou null attendus, "
                                f"{type(value).__name__} reçu")
            tool[canonical_key] = copy.deepcopy(value)
        elif canonical_key == "constraints":
            # 26 items réels en str : str → [str] (contenu préservé,
            # type uniformisé), liste/dict préservés, null = non spécifié.
            tool[canonical_key] = _container(value, "constraints")
        else:
            tool[canonical_key] = _opt_str(value, canonical_key)
    if "approval_required" in raw:
        if any(k in raw for k in _TOOL_ALIASES["approval"]):
            raise SpecConflictError(
                "conflit d'alias pour 'approval': approval/approbation "
                "(null compris) et approval_required co-présents")
        if not isinstance(raw["approval_required"], bool):
            raise SpecError("approval_required: bool attendu")
        tool["approval"] = "required" if raw["approval_required"] else "none"
        _put_extra(extra, "approval_required",
                   raw["approval_required"], "outil")

    # Métadonnées de la feature englobante : comblent les trous, sinon
    # extra feature_<clé> — jamais perdues, jamais écrasantes.
    for key, value in (feature_meta or {}).items():
        if key in ("label_fr", "status") and tool[key] is None \
                and value is not None:
            tool[key] = _opt_str(value, f"feature.{key}", non_empty=True)
        elif _strict_equal(tool.get(key), value):
            continue
        else:
            _put_extra(extra, f"feature_{key}", value, "outil")

    for key, value in raw.items():
        if key not in _TOOL_KNOWN:
            _put_extra(extra, key, value, "outil")
    return tool


def _tools_from_features(features):
    """features[] → (outils, ids nus/sans-outil, items sans outil verbatim).

    Comptabilité stricte (P1-1) : clés ai_tool/tool/tools présentes
    (null compris) — plus d'une = conflit ; une seule de forme non
    admise = SpecError ; aucune = item verbatim en
    extra.features_sans_outil, aucun outil inventé.
    """
    tools: list[dict] = []
    bare_ids: list[int] = []
    sans_outil: list[dict] = []
    for item in features:
        if _is_int(item):
            if item < 1:
                raise SpecError("features[]: id int >= 1 attendu")
            bare_ids.append(item)
            continue
        if not isinstance(item, dict) or not _is_int(item.get("id")) \
                or item["id"] < 1:
            raise SpecError("features[]: int >= 1 ou dict avec id int "
                            ">= 1 attendu")
        fid = item["id"]
        meta: dict = {}
        for src, dst in (("name", "label_fr"), ("status", "status"),
                         ("domain", "domain")):
            if item.get(src) is not None:
                meta[dst] = _opt_str(item[src], f"feature.{src}",
                                     non_empty=True)
        for key, value in item.items():
            if key not in ("id", "name", "status", "domain",
                           "ai_tool", "tool", "tools"):
                meta[key] = value
        present = [k for k in ("ai_tool", "tool", "tools") if k in item]
        if len(present) > 1:
            raise SpecConflictError(
                f"feature {fid}: clés d'outil {present} co-présentes, "
                "refus de choisir")
        if not present:
            sans_outil.append(copy.deepcopy(item))
            bare_ids.append(fid)
            continue
        key, value = present[0], item[present[0]]
        if key in ("ai_tool", "tool") and isinstance(value, dict):
            tools.append(_normalize_tool(value, feature_id_hint=fid,
                                         feature_meta=meta))
        elif key in ("ai_tool", "tool") and isinstance(value, str):
            tools.append(_normalize_tool({key: value},
                                         feature_id_hint=fid,
                                         feature_meta=meta))
        elif key == "tools" and isinstance(value, list) and value:
            for sub in value:
                if not isinstance(sub, dict):
                    raise SpecError(
                        f"feature {fid}: tools[] dict attendu, "
                        f"{type(sub).__name__} reçu")
                tools.append(_normalize_tool(sub, feature_id_hint=fid,
                                             feature_meta=meta))
        else:
            raise SpecError(
                f"feature {fid}: {key} de forme non admise "
                f"({type(value).__name__}), refus de perdre l'outil")
    return tools, bare_ids, sans_outil


def _normalize_tools(raw_tools) -> list[dict]:
    if isinstance(raw_tools, dict):
        # Dict indexé par feature_id (054/055/111/112, outils 036).
        # Clé str stricte : "01", " +2 ", "+2" rejetés ; borne >= 1.
        tools = []
        for key, item in raw_tools.items():
            if not _DICT_KEY_ID.match(key):
                raise SpecError(
                    f"tools: clé d'id non stricte (longueur {len(key)})")
            fid = int(key)
            if fid < 1:
                raise SpecError("tools: clé d'id >= 1 attendue")
            tools.append(_normalize_tool(item, feature_id_hint=fid))
        return tools
    if isinstance(raw_tools, list):
        return [_normalize_tool(item) for item in raw_tools]
    raise SpecError(f"tools: liste ou dict attendus, "
                    f"{type(raw_tools).__name__} reçu")


# --- racine ----------------------------------------------------------------

_ROOT_KNOWN = frozenset({
    "schema_version", "agent", "domain", "domaine", "domains",
    "skills", "skill", "skill2", "skills_lus", "skills_read",
    "feature_ids", "ids", "features", "tools", "outils", "module",
    "notes", "note", "note_fr", "notes_fr", "rules", "regles",
    "constraints", "contraintes", "security", "security_notes",
    "security_note", "unverified", "non_verifie", "not_verified",
    "tests", "extra",
})


def _skills_of(raw: dict, extra: dict, where: str) -> list:
    forms = [k for k in ("skills", "skill", "skills_lus", "skills_read")
             if k in raw]
    if len(forms) > 1 or ("skill2" in raw and "skill" not in raw):
        raise SpecConflictError(
            f"conflit de formes skills: {forms + (['skill2'] if 'skill2' in raw else [])}")
    skills: list = []
    if "skills" in raw:
        skills = _str_list(raw["skills"], "skills")
    elif "skill" in raw:
        skills = [_req_str(raw["skill"], "skill")]
        if "skill2" in raw:
            skills.append(_req_str(raw["skill2"], "skill2"))
    elif forms:
        if raw[forms[0]] is not None:
            skills = _str_list(raw[forms[0]], "skills")
            _put_extra(extra, "skills_source", forms[0], where)
    if any(not s.strip() for s in skills):
        raise SpecError("skills: chaînes non vides attendues")
    return list(dict.fromkeys(skills))  # dédup, ordre d'origine


def normalize_spec(raw) -> dict:
    """Spec d'agent (toute variante) → enveloppe canonique v1 réconciliée.

    Logique pure, idempotente. Lève SpecConflictError sur alias
    co-présents / divergences, SpecError sur type ou borne hors schéma.
    """
    _check_json_like(raw, "spec")
    if not isinstance(raw, dict):
        raise SpecError(f"spec: dict attendu, {type(raw).__name__} reçu")
    if "schema_version" in raw and not (
            type(raw["schema_version"]) is int
            and raw["schema_version"] == SCHEMA_VERSION):
        raise SpecError("schema_version: int 1 attendu, "
                        f"{type(raw['schema_version']).__name__} reçu")
    agent = raw.get("agent")
    if not _is_int(agent) or not 1 <= agent <= 150:
        raise SpecError("agent: int 1-150 requis")

    extra = _extra_of(raw, "spec")
    skills = _skills_of(raw, extra, "spec")

    _, domain = _pick(raw, ("domain", "domaine"), "domain")
    domain = _opt_str(domain, "domain", non_empty=True)
    if raw.get("domains") is not None:
        if not isinstance(raw["domains"], list):
            raise SpecError("domains: liste attendue")
        # Pas de premier élément choisi arbitrairement : verbatim en
        # extra, domain reste celui de domain/domaine ou null.
        _put_extra(extra, "domains", raw["domains"], "spec")

    _, ids = _pick(raw, ("feature_ids", "ids"), "feature_ids")
    feature_ids: list[int] = []
    if ids is not None:
        if not isinstance(ids, list) \
                or not all(_is_int(i) and i >= 1 for i in ids):
            raise SpecError("feature_ids: liste d'int >= 1 attendue")
        feature_ids = list(ids)

    # Union tools+features sanctionnée (cas réel agent_018) ; ordre de
    # collecte feature_ids : explicites, ids nus/sans-outil de
    # features[], puis ids d'outils dans l'ordre source (avant tri).
    tools: list[dict] = []
    _, raw_tools = _pick(raw, ("tools", "outils"), "tools")
    if raw_tools is not None:
        tools.extend(_normalize_tools(raw_tools))
    sans_outil: list[dict] = []
    if raw.get("features") is not None:
        if not isinstance(raw["features"], list):
            raise SpecError("features: liste attendue")
        feature_tools, bare_ids, sans_outil = _tools_from_features(
            raw["features"])
        tools.extend(feature_tools)
        feature_ids.extend(bare_ids)
    feature_ids.extend(t["feature_id"] for t in tools
                       if t["feature_id"] is not None)
    feature_ids = list(dict.fromkeys(feature_ids))

    if sans_outil:
        existing = extra.get("features_sans_outil", [])
        if not isinstance(existing, list):
            raise SpecError(
                "extra.features_sans_outil: liste attendue")
        merged = list(existing)
        for item in sans_outil:
            if not any(_strict_equal(item, kept) for kept in merged):
                merged.append(item)
        extra["features_sans_outil"] = merged

    # Déduplication des seuls items strictement identiques (égalité
    # profonde stricte), puis tri stable feature_id croissant, null en
    # dernier, ordre source préservé à égalité (diff réel nul mesuré ;
    # le tri complet par name changerait 18 fichiers / 126 positions).
    seen: set = set()
    deduped = []
    for tool in tools:
        key = _strict_key(tool)
        if key not in seen:
            seen.add(key)
            deduped.append(tool)
    deduped.sort(key=lambda t: (t["feature_id"] is None,
                                t["feature_id"] or 0))

    _, notes = _pick(raw, ("notes", "note", "note_fr", "notes_fr"), "notes")
    _, rules = _pick(raw, ("rules", "regles"), "rules")
    _, constraints = _pick(raw, ("constraints", "contraintes"),
                           "constraints")
    _, security = _pick(
        raw, ("security", "security_notes", "security_note"), "security")
    _, unverified = _pick(
        raw, ("unverified", "non_verifie", "not_verified"), "unverified")

    # module : verbatim str|null. 19/35 modules réels contiennent "/"
    # et 6 sont annotés : rejeter ou extraire le nom de fichier
    # perdrait de l'information. Le normaliseur n'ouvre aucun chemin ;
    # un lecteur qui joindrait ce champ à un chemin doit le valider.
    module = _opt_str(raw.get("module"), "module", non_empty=True)
    if module is not None and "\x00" in module:
        raise SpecError("module: caractère NUL rejeté")

    for key, value in raw.items():
        if key not in _ROOT_KNOWN:
            _put_extra(extra, key, value, "spec")

    return {
        "schema_version": SCHEMA_VERSION,
        "agent": agent,
        "domain": domain,
        "skills": skills,
        "feature_ids": feature_ids,
        "module": module,
        "tools": deduped,
        "notes": _str_list(notes, "notes"),
        "rules": _container(rules, "rules"),
        "constraints": _container(constraints, "constraints"),
        "security": _container(security, "security", dict_as_item=True),
        "unverified": _str_list(unverified, "unverified"),
        "tests": copy.deepcopy(raw.get("tests")),
        "extra": extra,
    }


# --- reconstruction agent_045 ----------------------------------------------

def reconstruct_agent_045(slice_entry: dict, report_rows: list) -> dict:
    """Spec v1 de l'agent 045 reconstruit en mémoire, sans invention.

    Transcription slice + rapport croisés : divergence label/domaine,
    doublon d'id, id absent, forme skills divergente = erreur
    explicite, jamais de choix silencieux. Paramètres non inventés
    (``parameters: {}`` + ``parameters_status: "non_specifie"``),
    ``tests: null``, provenance ``reconstructed_from``. ``module`` est
    la constante propre à cette fonction spécifique 045 (fichier réel
    du dossier), assumée et couverte par la provenance. N'écrit rien.
    """
    _check_json_like(slice_entry, "slice")
    _check_json_like(report_rows, "rapport")
    if not isinstance(slice_entry, dict) \
            or not _is_int(slice_entry.get("agent")) \
            or slice_entry["agent"] != 45:
        raise SpecError("slice agent 45 (int strict) attendue")
    features = slice_entry.get("features")
    if not isinstance(features, list) or not features:
        raise SpecError("slice.features: liste non vide attendue")
    if not isinstance(report_rows, list) or not report_rows:
        raise SpecError("rapport: liste non vide attendue")
    if not any(k in slice_entry for k in
               ("skills", "skill", "skills_lus", "skills_read")):
        raise SpecError("slice: skills absents, refus d'inventer")

    extra: dict = {}
    skills = _skills_of(slice_entry, extra, "slice")

    slice_by_id: dict[int, dict] = {}
    domains: set[str] = set()
    for feature in features:
        if not isinstance(feature, dict) \
                or not _is_int(feature.get("id")) or feature["id"] < 1:
            raise SpecError("slice.features[]: dict avec id int >= 1 "
                            "attendu")
        fid = feature["id"]
        if fid in slice_by_id:
            raise SpecConflictError(f"slice: id {fid} en double")
        _req_str(feature.get("name"), f"slice feature {fid}.name")
        domains.add(_req_str(feature.get("domain"),
                             f"slice feature {fid}.domain"))
        slice_by_id[fid] = feature
    if len(domains) != 1:
        raise SpecConflictError(
            f"slice: domaines non homogènes ({len(domains)} valeurs)")
    domain = domains.pop()
    if slice_entry.get("domain") is not None and \
            slice_entry["domain"] != domain:
        raise SpecConflictError("slice: domain de tête divergent des "
                                "features")

    rows: dict[int, dict] = {}
    for row in report_rows:
        if not isinstance(row, dict) or not _is_int(row.get("id")) \
                or row["id"] < 1:
            raise SpecError("rapport[]: dict avec id int >= 1 attendu")
        if row["id"] in rows:
            raise SpecConflictError(
                f"rapport: id {row['id']} en double, refus d'écraser")
        rows[row["id"]] = row
    if set(rows) != set(slice_by_id):
        raise SpecConflictError(
            f"ids rapport {sorted(rows)} != ids slice "
            f"{sorted(slice_by_id)}")

    tools = []
    for feature in features:  # ordre slice pour feature_ids ci-dessous
        fid = feature["id"]
        row = rows[fid]
        ai_tool = row.get("ai_tool")
        if not isinstance(ai_tool, str) \
                or not _CANONICAL_TOOL.match(ai_tool):
            raise SpecError(f"id {fid}: ai_tool canonique str attendu")
        _req_str(row.get("status"), f"rapport {fid}.status")
        if row.get("name") != feature["name"]:
            raise SpecConflictError(
                f"id {fid}: label slice/rapport divergent")
        if row.get("domain") is not None and row["domain"] != domain:
            raise SpecConflictError(
                f"id {fid}: domaine rapport divergent de la slice")
        tool_extra: dict = {"parameters_status": "non_specifie"}
        for key, value in row.items():
            if key not in ("id", "domain", "name", "status", "ai_tool"):
                _put_extra(tool_extra, key, value, f"rapport {fid}")
        for key, value in feature.items():
            if key not in ("id", "domain", "name"):
                _put_extra(tool_extra, f"slice_{key}", value,
                           f"slice {fid}")
        tools.append({
            "feature_id": fid,
            "name": ai_tool,
            "label_fr": feature["name"],  # nom français de la slice
            "description": None,
            "parameters": {},
            "approval": None,
            "engine": None,
            "status": row["status"],
            "constraints": None,
            "ai_tool_raw": ai_tool,
            "extra": tool_extra,
        })
    tools.sort(key=lambda t: t["feature_id"])  # stable, comme normalize

    for key, value in slice_entry.items():
        if key not in ("agent", "domain", "features", "skills", "skill",
                       "skill2", "skills_lus", "skills_read"):
            _put_extra(extra, f"slice_{key}", value, "slice")
    extra["reconstructed"] = True
    extra["reconstructed_from"] = [
        "slices-150.json#45", "agents/agent-45.json", "text_overlays.py"]

    spec = {
        "schema_version": SCHEMA_VERSION,
        "agent": 45,
        "domain": domain,
        "skills": skills,
        "feature_ids": [f["id"] for f in features],
        "module": "text_overlays.py",
        "tools": tools,
        "notes": [],
        "rules": [],
        "constraints": [],
        "security": [],
        "unverified": [],
        "tests": None,
        "extra": extra,
    }
    if not _strict_equal(normalize_spec(spec), spec):
        raise SpecError("reconstruction 045 non idempotente (bug interne)")
    return spec

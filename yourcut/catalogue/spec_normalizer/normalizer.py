"""Normaliseur ``spec.json`` v1 — logique pure, prototype non appliqué.

Implémente le schéma canonique de ``docs/catalogue/plan-normalisation.md``
§3.3 (enveloppe ``schema_version: 1``) : dict en entrée, dict en sortie,
**aucune I/O**, aucun fichier lu ni écrit, l'entrée n'est jamais mutée.

Principe directeur du plan : rien n'est jeté.

- Alias de clés connus (``note``/``notes_fr``, ``regles``, ``domaine``,
  ``ids``, ``skill``+``skill2``, ``params``, ``state``, ``moteur``…)
  renommés vers la clé canonique, valeur conservée.
- Toute clé inconnue, au niveau racine comme dans un outil, est préservée
  **verbatim** (copie profonde) dans ``extra``.
- Alias co-présents = **conflit** : ``SpecConflictError``, jamais
  d'écrasement silencieux (plan §3.3). Seules exceptions documentées :
  la paire ``skill``+``skill2``, le libellé français dans ``name`` quand
  le vrai outil est dans ``tool``/``ai_tool`` (→ ``label_fr``), et la clé
  d'un ``tools`` dict égale au ``feature_id`` de l'item.
- Nom d'outil annoté (``yourcut.color_update sections.wheels (propose)``,
  cas réel agent_051) : premier token canonique → ``name``, chaîne
  d'origine → ``ai_tool_raw``, reste → ``extra["ai_tool_note"]``.
- ``normalize_spec`` est idempotent : normaliser une sortie v1 la rend
  identique (``extra`` d'entrée fusionné, collision = conflit).

Écarts raisonnés par rapport à l'exemple du plan, consignés dans
``docs/catalogue/spec-normalizer-prototype.md`` : ``outils`` traité comme
alias de ``tools`` (agent_036, absent du plan), ``parameters: null``
quand non spécifié (``{}`` réservé à « spécifié vide » et à la
reconstruction agent_045 marquée ``parameters_status``), ``unverified``
ajouté à l'enveloppe (cible du mapping du plan).

``reconstruct_agent_045`` reconstruit **en mémoire** le spec manquant de
l'agent 045 depuis sa slice + son rapport (plan §2.4/§3.4), sans inventer
de paramètres. Elle n'écrit rien : créer le vrai fichier reste une
décision de migration séparée.
"""

from __future__ import annotations

import copy
import re

SCHEMA_VERSION = 1

_CANONICAL_TOOL = re.compile(r"^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")


class SpecError(ValueError):
    """Spec illisible ou hors schéma (type inattendu, agent absent…)."""


class SpecConflictError(SpecError):
    """Alias co-présents ou valeurs incompatibles : refus, pas d'écrasement."""


# --- petits helpers -------------------------------------------------------

def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _pick(raw: dict, aliases: tuple[str, ...], canonical: str):
    """Valeur de l'unique alias présent, ou None si absent.

    Plus d'un alias présent = conflit, même à valeurs égales : le plan
    exige l'échec du script plutôt qu'un choix silencieux.
    """
    present = [a for a in aliases if a in raw]
    if len(present) > 1:
        raise SpecConflictError(
            f"conflit d'alias pour {canonical!r}: {present} co-présents")
    if not present:
        return None, None
    return present[0], raw[present[0]]


def _as_list(value, canonical: str) -> list:
    """str → liste à 1 élément ; liste copiée ; autre type = erreur."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return copy.deepcopy(value)
    raise SpecError(f"{canonical}: str ou liste attendus, "
                    f"{type(value).__name__} reçu")


def _put_extra(extra: dict, key: str, value, where: str) -> None:
    if key in extra:
        raise SpecConflictError(
            f"{where}: extra[{key!r}] déjà présent, refus d'écraser")
    extra[key] = copy.deepcopy(value)


# --- outils ---------------------------------------------------------------

_TOOL_ALIASES = {
    "parameters": ("parameters", "params"),
    "approval": ("approval", "approbation"),
    "engine": ("engine", "moteur", "motor"),
    "status": ("status", "state"),
    "constraints": ("constraints", "contraintes"),
}
_TOOL_KNOWN = frozenset(
    {"feature_id", "feature", "id", "name", "tool", "ai_tool",
     "label_fr", "feature_name", "description", "ai_tool_raw",
     "approval_required", "extra"}
    | {a for aliases in _TOOL_ALIASES.values() for a in aliases})


def _parse_tool_name(value: str):
    """(nom canonique ou None, note ou None) depuis une chaîne d'outil."""
    text = value.strip()
    if _CANONICAL_TOOL.match(text):
        return text, None
    head, _, rest = text.partition(" ")
    if _CANONICAL_TOOL.match(head):
        return head, rest.strip() or None
    return None, None


def _normalize_tool(raw, *, feature_id_hint=None,
                    feature_meta: dict | None = None) -> dict:
    if not isinstance(raw, dict):
        raise SpecError(f"outil: dict attendu, {type(raw).__name__} reçu")
    extra: dict = {}
    if "extra" in raw:
        if not isinstance(raw["extra"], dict):
            raise SpecError("outil.extra: dict attendu")
        extra = copy.deepcopy(raw["extra"])

    # feature_id : feature_id | id | feature entier (agent_018).
    # ``feature`` chaîne (71 cas réels) est un libellé, pas un id :
    # routé vers label_fr plus bas, jamais confondu.
    if "feature" in raw and not isinstance(raw["feature"], (int, str)):
        raise SpecError(f"outil.feature: int ou str attendu, "
                        f"{type(raw['feature']).__name__} reçu")
    fid_aliases = ("feature_id", "id") + (
        ("feature",) if _is_int(raw.get("feature")) else ())
    _, fid = _pick(raw, fid_aliases, "feature_id")
    if fid is not None and not _is_int(fid):
        raise SpecError(f"feature_id: int attendu, {fid!r} reçu")
    if feature_id_hint is not None:
        if fid is not None and fid != feature_id_hint:
            raise SpecConflictError(
                f"feature_id {fid} != id de la feature/clé {feature_id_hint}")
        fid = feature_id_hint

    # Nom : name | tool | ai_tool (chaîne). Libellé FR dans name + vrai
    # outil ailleurs → label_fr (plan §3.3) ; deux noms canoniques
    # différents = conflit ; aucun canonique = name null, rien d'inventé.
    candidates = {}
    for key in ("name", "tool", "ai_tool"):
        if raw.get(key) is not None:  # null v1 = absent (idempotence)
            if not isinstance(raw[key], str):
                raise SpecError(f"outil.{key}: str attendu")
            candidates[key] = raw[key]
    label_aliases = [k for k in ("label_fr", "feature_name")
                     if raw.get(k) is not None]
    if isinstance(raw.get("feature"), str):
        label_aliases.append("feature")
    if len(label_aliases) > 1:
        raise SpecConflictError(
            f"conflit d'alias pour 'label_fr': {label_aliases} co-présents")
    label_fr = raw[label_aliases[0]] if label_aliases else None
    name = None
    ai_tool_raw = raw.get("ai_tool_raw")
    parsed = {k: _parse_tool_name(v) for k, v in candidates.items()}
    canonical = {n for n, _ in parsed.values() if n}
    if len(canonical) > 1:
        raise SpecConflictError(
            f"noms d'outil canoniques divergents: {sorted(canonical)}")
    if canonical:
        name = canonical.pop()
        for key, (parsed_name, note) in parsed.items():
            if parsed_name == name:
                if ai_tool_raw is None:
                    ai_tool_raw = candidates[key]
                if note:
                    _put_extra(extra, "ai_tool_note", note, "outil")
            elif label_fr is None:
                label_fr = candidates[key]  # libellé français
            elif label_fr != candidates[key]:
                _put_extra(extra, f"label_from_{key}", candidates[key],
                           "outil")
    elif candidates:
        # Aucun nom canonique : le libellé est préservé, name reste null.
        first = next(iter(candidates.values()))
        if first.startswith("yourcut."):
            # Segment numérique (animation.2d/3d, agent_039) : décision
            # humaine en attente (plan §3.2.5), raw + a_trancher.
            _put_extra(extra, "ai_tool_note", "a_trancher", "outil")
        elif label_fr is None:
            label_fr = first
        if ai_tool_raw is None:
            ai_tool_raw = first
        for key, value in candidates.items():
            if value not in (label_fr, ai_tool_raw):
                _put_extra(extra, f"name_from_{key}", value, "outil")

    tool = {
        "feature_id": fid,
        "name": name,
        "label_fr": label_fr,
        "description": copy.deepcopy(raw.get("description")),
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
        if value is not None:
            tool[canonical_key] = copy.deepcopy(value)
    if "approval_required" in raw:
        if tool["approval"] is not None:
            raise SpecConflictError(
                "conflit d'alias pour 'approval': approval/approbation "
                "et approval_required co-présents")
        if not isinstance(raw["approval_required"], bool):
            raise SpecError("approval_required: bool attendu")
        tool["approval"] = "required" if raw["approval_required"] else "none"
        _put_extra(extra, "approval_required",
                   raw["approval_required"], "outil")

    # Métadonnées de la feature englobante (features[] dict) : comblent
    # les trous, sinon préservées dans extra — jamais perdues.
    for key, value in (feature_meta or {}).items():
        if key in ("label_fr", "status") and tool[key] is None:
            tool[key] = copy.deepcopy(value)
        elif tool.get(key) != value:
            _put_extra(extra, f"feature_{key}", value, "outil")

    for key, value in raw.items():
        if key not in _TOOL_KNOWN:
            _put_extra(extra, key, value, "outil")
    return tool


def _tools_from_features(features) -> tuple[list[dict], list[int]]:
    """features[] → (outils, ids sans outil). Aucun contenu jeté."""
    if not isinstance(features, list):
        raise SpecError("features: liste attendue")
    tools: list[dict] = []
    bare_ids: list[int] = []
    for item in features:
        if _is_int(item):
            bare_ids.append(item)
            continue
        if not isinstance(item, dict) or not _is_int(item.get("id")):
            raise SpecError(f"features[]: int ou dict avec id int, "
                            f"{item!r} reçu")
        meta = {}
        if "name" in item:
            meta["label_fr"] = item["name"]
        if "status" in item:
            meta["status"] = item["status"]
        if "domain" in item:
            meta["domain"] = item["domain"]
        for key, value in item.items():
            if key not in ("id", "name", "status", "domain",
                           "ai_tool", "tool", "tools"):
                meta[key] = value
        if isinstance(item.get("ai_tool"), dict):
            tools.append(_normalize_tool(item["ai_tool"],
                                         feature_id_hint=item["id"],
                                         feature_meta=meta))
        elif isinstance(item.get("tool"), dict):
            tools.append(_normalize_tool(item["tool"],
                                         feature_id_hint=item["id"],
                                         feature_meta=meta))
        elif isinstance(item.get("tools"), list):
            if not item["tools"]:
                raise SpecError(f"feature {item['id']}: tools vide")
            for sub in item["tools"]:
                tools.append(_normalize_tool(sub,
                                             feature_id_hint=item["id"],
                                             feature_meta=meta))
        elif isinstance(item.get("ai_tool"), str):
            tools.append(_normalize_tool({"ai_tool": item["ai_tool"]},
                                         feature_id_hint=item["id"],
                                         feature_meta=meta))
        else:
            # Feature sans outil (35 cas réels) : item name=null plutôt
            # que perdre name/domain/status dans un simple feature_id.
            tools.append(_normalize_tool({}, feature_id_hint=item["id"],
                                         feature_meta=meta))
    return tools, bare_ids


def _normalize_tools(raw_tools) -> list[dict]:
    if isinstance(raw_tools, dict):
        # Dict indexé par feature_id (agents 054/055/111/112, outils 036).
        tools = []
        for key, item in raw_tools.items():
            try:
                fid = int(key)
            except (TypeError, ValueError):
                raise SpecError(f"tools: clé non entière {key!r}") from None
            tools.append(_normalize_tool(item, feature_id_hint=fid))
        return tools
    if isinstance(raw_tools, list):
        return [_normalize_tool(item) for item in raw_tools]
    raise SpecError(f"tools: liste ou dict attendus, "
                    f"{type(raw_tools).__name__} reçu")


# --- racine ---------------------------------------------------------------

_ROOT_KNOWN = frozenset({
    "schema_version", "agent", "domain", "domaine", "domains",
    "skills", "skill", "skill2", "skills_lus", "skills_read",
    "feature_ids", "ids", "features", "tools", "outils", "module",
    "notes", "note", "note_fr", "notes_fr", "rules", "regles",
    "constraints", "security", "security_notes", "security_note",
    "unverified", "non_verifie", "not_verified", "tests", "extra",
})


def normalize_spec(raw) -> dict:
    """Spec d'agent (toute variante) → enveloppe canonique v1.

    Logique pure : ``raw`` n'est pas muté, rien n'est lu ni écrit.
    Lève ``SpecConflictError`` sur alias co-présents, ``SpecError`` sur
    type inattendu. Idempotent sur sa propre sortie.
    """
    if not isinstance(raw, dict):
        raise SpecError(f"spec: dict attendu, {type(raw).__name__} reçu")
    if "schema_version" in raw and raw["schema_version"] != SCHEMA_VERSION:
        raise SpecError(f"schema_version {raw['schema_version']!r} "
                        f"non gérée (v{SCHEMA_VERSION} seulement)")
    if not _is_int(raw.get("agent")):
        raise SpecError(f"agent: int requis, {raw.get('agent')!r} reçu")

    extra: dict = {}
    if "extra" in raw:
        if not isinstance(raw["extra"], dict):
            raise SpecError("extra: dict attendu")
        extra = copy.deepcopy(raw["extra"])

    # skills : skills | skill+skill2 | skills_lus | skills_read.
    skill_forms = [k for k in ("skills", "skill", "skills_lus",
                               "skills_read") if k in raw]
    if len(skill_forms) > 1 or ("skill2" in raw and "skill" not in raw):
        forms = skill_forms + (["skill2"] if "skill2" in raw else [])
        raise SpecConflictError(f"conflit de formes skills: {forms}")
    skills: list = []
    if "skills" in raw:
        skills = _as_list(raw["skills"], "skills")
    elif "skill" in raw:
        skills = [raw["skill"]]
        if "skill2" in raw:
            skills.append(raw["skill2"])
    elif skill_forms:  # skills_lus / skills_read (agents 036/037)
        skills = _as_list(raw[skill_forms[0]], "skills")
        _put_extra(extra, "skills_source", skill_forms[0], "spec")
    if not all(isinstance(s, str) for s in skills):
        raise SpecError("skills: liste de str attendue")

    # domain : domain | domaine ; domains (liste) → extra, pas de choix
    # arbitraire du premier (plan §3.3).
    _, domain = _pick(raw, ("domain", "domaine"), "domain")
    if domain is not None and not isinstance(domain, str):
        raise SpecError("domain: str attendu")
    if "domains" in raw:
        _put_extra(extra, "domains", raw["domains"], "spec")

    # feature_ids : feature_ids | ids, complétés par features/outils.
    _, ids = _pick(raw, ("feature_ids", "ids"), "feature_ids")
    feature_ids: list[int] = []
    if ids is not None:
        if not isinstance(ids, list) or not all(_is_int(i) for i in ids):
            raise SpecError("feature_ids: liste d'int attendue")
        feature_ids = list(ids)

    tools: list[dict] = []
    _, raw_tools = _pick(raw, ("tools", "outils"), "tools")
    if raw_tools is not None:
        tools.extend(_normalize_tools(raw_tools))
    if "features" in raw:
        feature_tools, bare_ids = _tools_from_features(raw["features"])
        tools.extend(feature_tools)
        feature_ids.extend(bare_ids)
    for tool in tools:
        if tool["feature_id"] is not None:
            feature_ids.append(tool["feature_id"])
    feature_ids = list(dict.fromkeys(feature_ids))  # dédup, ordre gardé

    _, notes = _pick(raw, ("notes", "note", "note_fr", "notes_fr"), "notes")
    _, rules = _pick(raw, ("rules", "regles"), "rules")
    if isinstance(rules, str):
        rules = [rules]
    elif rules is not None and not isinstance(rules, (list, dict)):
        raise SpecError("rules: str, liste ou dict attendus")
    constraints = raw.get("constraints")
    if constraints is not None and not isinstance(constraints, (list, dict)):
        raise SpecError("constraints: liste ou dict attendus")
    _, security = _pick(
        raw, ("security", "security_notes", "security_note"), "security")
    if isinstance(security, str):
        security = [security]
    elif security is not None and not isinstance(security, (list, dict)):
        raise SpecError("security: str, liste ou dict attendus")
    # dict conservé tel quel (agent_041), comme rules/constraints :
    # normaliser le nom, pas forcer le type (plan §3.3).
    _, unverified = _pick(
        raw, ("unverified", "non_verifie", "not_verified"), "unverified")

    for key, value in raw.items():
        if key not in _ROOT_KNOWN:
            _put_extra(extra, key, value, "spec")

    return {
        "schema_version": SCHEMA_VERSION,
        "agent": raw["agent"],
        "domain": domain,
        "skills": skills,
        "feature_ids": feature_ids,
        "module": copy.deepcopy(raw.get("module")),
        "tools": tools,
        "notes": _as_list(notes, "notes"),
        "rules": copy.deepcopy(rules) if rules is not None else [],
        "constraints": (copy.deepcopy(constraints)
                        if constraints is not None else []),
        "security": copy.deepcopy(security) if security is not None else [],
        "unverified": _as_list(unverified, "unverified"),
        "tests": copy.deepcopy(raw.get("tests")),
        "extra": extra,
    }


def reconstruct_agent_045(slice_entry: dict, report_rows: list) -> dict:
    """Spec v1 de l'agent 045 reconstruit en mémoire (plan §2.4/§3.4).

    Transcription slice + rapport, aucun paramètre inventé
    (``parameters: {}``, ``parameters_status: "non_specifie"``),
    ``extra.reconstructed: true``. N'écrit aucun fichier.
    """
    if not isinstance(slice_entry, dict) or slice_entry.get("agent") != 45:
        raise SpecError("slice agent 45 attendue")
    slice_ids = [f["id"] for f in slice_entry.get("features", [])]
    rows = {row["id"]: row for row in report_rows}
    if sorted(rows) != sorted(slice_ids):
        raise SpecConflictError(
            f"ids rapport {sorted(rows)} != ids slice {sorted(slice_ids)}")
    tools = []
    for fid in slice_ids:
        row = rows[fid]
        if not _CANONICAL_TOOL.match(row.get("ai_tool", "")):
            raise SpecError(f"id {fid}: ai_tool non canonique "
                            f"{row.get('ai_tool')!r}")
        tool_extra = {"parameters_status": "non_specifie"}
        for key in ("evidence", "next_action", "created_files"):
            if key in row:
                tool_extra[key] = copy.deepcopy(row[key])
        tools.append({
            "feature_id": fid,
            "name": row["ai_tool"],
            "label_fr": row.get("name"),
            "description": None,
            "parameters": {},
            "approval": None,
            "engine": None,
            "status": row.get("status"),
            "constraints": None,
            "ai_tool_raw": row["ai_tool"],
            "extra": tool_extra,
        })
    domain = slice_entry["features"][0].get("domain") if slice_ids else None
    spec = {
        "schema_version": SCHEMA_VERSION,
        "agent": 45,
        "domain": domain,
        "skills": [s for s in (slice_entry.get("skill"),
                               slice_entry.get("skill2")) if s],
        "feature_ids": list(slice_ids),
        "module": "text_overlays.py",
        "tools": tools,
        "notes": [],
        "rules": [],
        "constraints": [],
        "security": [],
        "unverified": [],
        "tests": "test_text_overlays.py",
        "extra": {"reconstructed": True},
    }
    # La reconstruction doit être un point fixe du normaliseur.
    if normalize_spec(spec) != spec:
        raise SpecError("reconstruction 045 non idempotente (bug interne)")
    return spec

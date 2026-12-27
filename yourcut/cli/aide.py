"""Aide CLI par paramètre, générée depuis les specs réelles (L11).

Même assemblage de sources que ``docs/mcp-quantum/generer_manifeste.py``
(``tool_specs`` + specs serveur + scopes) : l'aide décrit les 129 outils
branchés sans instancier de serveur, sans ``--root`` et sans filtrage
par scope (le scope requis est annoncé dans l'en-tête). Aucune
sémantique inventée : type, contraintes du schéma, description d'outil,
glossaire limité aux noms fréquents vérifiés par le flux. Anti-dérive :
``test_aide`` compare le hash de chaque ``inputSchema`` au manifeste
déployé (``input_schema_sha256``, même ``_hash_json``).
"""

from __future__ import annotations

import functools
import json
import re
import textwrap
from typing import Any, Optional

from yourcut.cli.descriptions_params import (
    DESCRIPTIONS_PAR_NOM, DESCRIPTIONS_PAR_OUTIL)
from yourcut.mcp import scopes

__all__ = ["specs_toutes", "aide_outil", "contrainte",
           "description_param"]

#: Sens vérifiés par le flux plan/approbation, prioritaires sur les
#: descriptions servies (descriptions_params.py) : aide glossée
#: 1008/1008 au 2026-12-24, glossaire FR 288 occurrences.
GLOSSAIRE = {
    "project_id": "identifiant du projet (project_list)",
    "expected_revision": "révision attendue (relire project_get/"
                         "timeline_get si conflit)",
    "idempotency_key": "clé unique par intention d'écriture "
                       "(rejeu = même clé)",
    "plan_id": "plan approuvé (plan_preview)",
    "plan_hash": "hash exact du plan approuvé",
    "approval_request_id": "demande d'approbation renforcée "
                           "approuvée par l'humain",
    "limit": "taille de page max",
    "asset_id": "identifiant d'asset du projet",
    "clip_id": "identifiant de clip (timeline_get)",
    "timeline_id": "identifiant de timeline",
    "preset_id": "identifiant de preset (preset_list)",
}

def description_param(nom_outil: str, nom_param: str,
                      schema_param: dict[str, Any]) -> str:
    """Glose d'aide d'un paramètre, jamais vide après le lot parité."""
    return (GLOSSAIRE.get(nom_param)
            or schema_param.get("description")
            or DESCRIPTIONS_PAR_OUTIL.get((nom_outil, nom_param))
            or DESCRIPTIONS_PAR_NOM.get(nom_param) or "")


#: Suffixe exact -> unité. Ordre significatif : ``_ms`` avant ``_s``.
UNITES = {"_ms": "ms", "_s": "s", "_db": "dB", "_hz": "Hz",
          "_px": "px", "_pct": "%", "_deg": "degrés"}

APPROBATION_FR = {
    "none": "aucune (lecture / dry-run)",
    "plan": "plan exact approuvé par l'humain (hash, usage unique)",
    "enhanced": "approbation renforcée nommée, réappel avec "
                "approval_request_id",
}


@functools.lru_cache(maxsize=1)
def specs_toutes() -> dict[str, dict[str, Any]]:
    """Les specs branchées, assemblage du générateur de manifeste.

    Mis en cache : ``command_catalog()`` enrichi et l'aide partagent
    le même import (``yourcut.mcp.server``) dans le processus.
    """
    from yourcut.core.read_tools import tool_specs
    from yourcut.mcp import server

    brut = (list(tool_specs()) + server.JOB_READ_SPECS
            + server.CANONICAL_TOOL_SPECS + server.WRITE_TOOL_SPECS
            + server.EXTRA_TOOL_SPECS
            + server.MODES_TOOL_SPECS
            + server.MEDIA_ORGANIZE_TOOL_SPECS)
    return {s["name"]: s for s in brut}


def _motif(pattern: str) -> str:
    """Traduction des motifs reconnus, sinon motif tel quel.

    Un motif d'alternatives ``^(?:a|b|c)$`` (preset_id export/render)
    est rendu en liste de valeurs : tronqué à 60 caractères, il
    cachait les presets acceptés.
    """
    if "sha256:" in pattern:
        return "sha256:<64 hex>"
    if "A-Za-z0-9" in pattern:
        return "identifiant [A-Za-z0-9_.-]"
    m = re.fullmatch(r"\^\(\?:(.+)\)\$?", pattern)
    if m and "|" in m.group(1):
        return "valeurs: " + m.group(1).replace("\\-", "-")
    return pattern


def contrainte(p: dict[str, Any]) -> str:
    """Rendu d'un paramètre depuis son seul schéma JSON."""
    b: list[str] = []
    if "const" in p:
        b.append(f"constante {p['const']!r}")
    if "enum" in p:
        # Jamais de troncature : une valeur cachée est inutilisable
        # (effect_kind : 26 valeurs, 14 cachées avant cycle 12).
        b.append("valeurs: " + "|".join(str(v) for v in p["enum"]))
    if "minimum" in p or "maximum" in p:
        b.append(f"{p.get('minimum', '-inf')}..{p.get('maximum', '+inf')}")
    if "multipleOf" in p:
        b.append(f"multiple de {p['multipleOf']}")
    if "minLength" in p or "maxLength" in p:
        b.append(f"longueur {p.get('minLength', 0)}.."
                 f"{p.get('maxLength', 'inf')}")
    if "minItems" in p or "maxItems" in p:
        b.append(f"{p.get('minItems', 0)}..{p.get('maxItems', 'inf')} "
                 "éléments")
    if "pattern" in p:
        b.append("motif " + _motif(p["pattern"]))
    if "default" in p:
        b.append(f"défaut {p['default']!r}")
    type_ = p.get("type", "?")
    if isinstance(type_, list):
        type_ = "|".join(str(t) for t in type_)
    if type_ == "array":
        items = p.get("items") or {}
        if "oneOf" in items:
            ops = [v["properties"]["op"]["enum"][0]
                   for v in items["oneOf"]
                   if "op" in v.get("properties", {})]
            b.append(f"opérations: {len(ops)} op "
                     f"({', '.join(ops)}) — détail des params "
                     "par op : --filter <op>")
        elif items:
            b.append("de " + contrainte(items))
    if type_ == "object" and not p.get("properties"):
        b.append("sans schéma de champs (voir description d'outil)")
    if type_ == "object" and p.get("properties"):
        requis = set(p.get("required") or [])
        champs = ", ".join(
            f"{n}{'*' if n in requis else ''}"
            for n in p["properties"])
        b.append(f"champs: {champs} (* = requis)")
    for cle in ("anyOf", "oneOf"):
        if cle in p:
            b.append("une des formes: "
                     + " OU ".join(contrainte(v) for v in p[cle]))
    return type_ + (f" [{'; '.join(b)}]" if b else "")


def _contrainte_top(sch: dict[str, Any]) -> Optional[str]:
    """anyOf/oneOf top-level (source exactement une, etc.)."""
    for cle in ("anyOf", "oneOf"):
        if cle in sch:
            formes = []
            for v in sch[cle]:
                requis = v.get("required") or []
                formes.append("+".join(requis) if requis else "{}")
            return ("Exactement une forme acceptée : "
                    + " OU ".join(formes))
    return None


def _champs_detail(schema: dict[str, Any],
                   filtre: Optional[str]) -> list[str]:
    """Lignes contraintes des champs d'un objet imbriqué filtré."""
    props = schema.get("properties") or {}
    requis = set(schema.get("required") or [])
    return [f"      {n}{'*' if n in requis else ''}: "
            f"{contrainte(props[n])}"
            for n in props
            if not filtre or filtre.lower() in n.lower()]


def _detail_imbrique(p: dict[str, Any],
                     filtre: Optional[str]) -> list[str]:
    """Détail des champs imbriqués (ops, items objet) d'un paramètre.

    Sans filtre : une ligne par op (params requis + compteur), les
    247 champs params des 21 ops de plan_preview n'étaient visibles
    nulle part dans l'aide. Avec un filtre nommant une op ou un
    champ, les contraintes champ par champ.
    """
    items = p.get("items") or {}
    lignes: list[str] = []
    if "oneOf" in items:
        for variante in items["oneOf"]:
            vprops = variante.get("properties") or {}
            op = ((vprops.get("op") or {}).get("enum") or ["?"])[0]
            params = vprops.get("params") or {}
            prequis = list(params.get("required") or [])
            poptionnels = [n for n in (params.get("properties") or {})
                           if n not in prequis]
            lignes.append(
                f"    op {op}: params requis "
                f"{', '.join(prequis) or '-'} ; "
                f"{len(poptionnels)} optionnels")
            if filtre and filtre.lower() in op.lower():
                lignes += _champs_detail(params, None)
            elif filtre:
                lignes += _champs_detail(params, filtre)
    elif items.get("properties"):
        if filtre:
            lignes += _champs_detail(items, filtre)
    return lignes


def _filtre_match(nom_param: str, p: dict[str, Any],
                  filtre: str) -> bool:
    """Filtre sur le nom, une op imbriquée ou un champ imbriqué."""
    f = filtre.lower()
    if f in nom_param.lower():
        return True
    items = p.get("items") or {}
    if "oneOf" in items:
        for variante in items["oneOf"]:
            vprops = variante.get("properties") or {}
            op = ((vprops.get("op") or {}).get("enum") or [""])[0]
            if f in op.lower():
                return True
            if any(f in n.lower() for n in
                   ((vprops.get("params") or {})
                    .get("properties") or {})):
                return True
    return any(f in n.lower()
               for n in (items.get("properties") or {}))


def aide_outil(nom: str, filtre: Optional[str] = None,
               requis_seulement: bool = False) -> tuple[int, str]:
    """(code, texte) : 0 aide, 2 outil inconnu (usage)."""
    specs = specs_toutes()
    spec = specs.get(nom) or specs.get(f"yourcut.{nom}")
    if spec is None:
        proches = sorted(n for n in specs if nom in n)[:5]
        aide = (f" Proches : {', '.join(proches)}." if proches else "")
        return 2, (f"Outil inconnu : {nom}.{aide} "
                   "Voir : yourcut tools list")
    sch = spec["inputSchema"]
    props = sch.get("properties") or {}
    requis = list(sch.get("required") or [])
    approbation = scopes.TOOL_APPROVAL[spec["name"]]
    lignes = [
        f"{spec['name']}  scope={scopes.TOOL_SCOPES[spec['name']]}  "
        f"approbation={approbation} "
        f"({APPROBATION_FR.get(approbation, approbation)})",
        textwrap.fill(spec["description"], width=100),
        f"Paramètres : {len(props)} ({len(requis)} requis) — "
        "aucun autre accepté (additionalProperties=false).",
    ]
    top = _contrainte_top(sch)
    if top:
        lignes.append(top)
    sections = [("REQUIS", requis)]
    if not requis_seulement:
        sections.append(("OPTIONNELS",
                         [n for n in props if n not in requis]))
    for titre, noms in sections:
        sel = [n for n in noms
               if not filtre or _filtre_match(n, props[n], filtre)]
        if not sel:
            continue
        lignes.append(f"{titre} :")
        for n in sel:
            unite = next((u for suf, u in UNITES.items()
                          if n.endswith(suf)), "")
            gloss = description_param(spec["name"], n, props[n])
            lignes.append(
                f"  {n}: {contrainte(props[n])}"
                + (f" ({unite})" if unite else "")
                + (f" — {gloss}" if gloss else ""))
            lignes += _detail_imbrique(props[n], filtre)
    if filtre and not any(
            _filtre_match(n, props[n], filtre) for n in props):
        lignes.append(f"Aucun paramètre ne contient « {filtre} ».")
    # Placeholders explicites, jamais de valeur plausible copiable :
    # un squelette collé tel quel échoue la validation en nommant le
    # champ, comportement honnête.
    squelette = {n: f"<{contrainte(props[n])}>" for n in requis}
    lignes.append("Squelette --args (requis seulement, placeholders "
                  "à remplacer) :")
    formes = []
    for cle in ("anyOf", "oneOf"):
        for variante in sch.get(cle) or []:
            formes.append(list(variante.get("required") or []))
    if formes and not requis:
        # music_analyze/asset_scene_list : '{}' serait refusé, une
        # forme par squelette (exactement une acceptée).
        for forme in formes:
            sq = {n: f"<{contrainte(props[n])}>" for n in forme}
            lignes.append(f"  yourcut call {spec['name']} --args '"
                          + json.dumps(sq, ensure_ascii=False) + "'")
    else:
        lignes.append(f"  yourcut call {spec['name']} --args '"
                      + json.dumps(squelette, ensure_ascii=False)
                      + "'")
    return 0, "\n".join(lignes)

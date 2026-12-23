"""Aide CLI par paramètre, générée depuis les specs réelles (L11).

Même assemblage de sources que ``docs/mcp-quantum/generer_manifeste.py``
(``tool_specs`` + specs serveur + scopes) : l'aide décrit les 90 outils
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
import textwrap
from typing import Any, Optional

from yourcut.mcp import scopes

__all__ = ["specs_toutes", "aide_outil", "contrainte"]

#: Sens vérifiés par le flux plan/approbation ; tout autre paramètre
#: n'affiche que ses contraintes (950/952 sans description au
#: 2026-12-23, la description d'outil porte le sens).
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
            + server.CANONICAL_TOOL_SPECS + server.WRITE_TOOL_SPECS)
    return {s["name"]: s for s in brut}


def _motif(pattern: str) -> str:
    """Traduction des motifs reconnus, sinon motif tronqué tel quel."""
    if "sha256:" in pattern:
        return "sha256:<64 hex>"
    if "A-Za-z0-9" in pattern:
        return "identifiant [A-Za-z0-9_.-]"
    return pattern[:60]


def contrainte(p: dict[str, Any]) -> str:
    """Rendu d'un paramètre depuis son seul schéma JSON."""
    b: list[str] = []
    if "const" in p:
        b.append(f"constante {p['const']!r}")
    if "enum" in p:
        vals = [str(v) for v in p["enum"]]
        b.append("valeurs: " + "|".join(vals[:12])
                 + (f" (+{len(vals) - 12})" if len(vals) > 12 else ""))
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
                     f"({', '.join(ops[:6])}…)")
        elif items:
            b.append("de " + contrainte(items))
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
               if not filtre or filtre.lower() in n.lower()]
        if not sel:
            continue
        lignes.append(f"{titre} :")
        for n in sel:
            unite = next((u for suf, u in UNITES.items()
                          if n.endswith(suf)), "")
            gloss = (GLOSSAIRE.get(n)
                     or props[n].get("description") or "")
            lignes.append(
                f"  {n}: {contrainte(props[n])}"
                + (f" ({unite})" if unite else "")
                + (f" — {gloss}" if gloss else ""))
    # Placeholders explicites, jamais de valeur plausible copiable :
    # un squelette collé tel quel échoue la validation en nommant le
    # champ, comportement honnête.
    squelette = {n: f"<{contrainte(props[n])}>" for n in requis}
    lignes.append("Squelette --args (requis seulement, placeholders "
                  "à remplacer) :")
    lignes.append(f"  yourcut call {spec['name']} --args '"
                  + json.dumps(squelette, ensure_ascii=False) + "'")
    return 0, "\n".join(lignes)

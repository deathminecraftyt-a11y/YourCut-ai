"""Contrat pur « manifeste déclaratif de provenance » (simulation).

Proposition de manifeste seulement : rien n'est embarqué dans un export,
rien n'est publié, rien n'est signé. L'empreinte SHA-256 calculée ici est
une empreinte de cohérence interne du manifeste canonique — ce n'est ni
une signature cryptographique, ni un manifeste C2PA, ni une preuve que
les déclarations (origines, licences, contenus IA) sont vraies : elles
sont déclarées par l'hôte et non vérifiées par ce prototype.

Entrées hôte fermées et bornées : identifiants opaques, énumérations
fermées, aucun champ libre, aucun chemin, aucune URL, aucune identité,
aucun secret. Tout écart est un refus nommé (fail-closed), sans
manifeste partiel.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict, deque
from copy import deepcopy

SCHEMA = "yourcut.provenance-manifest-sim/1"

MAX_ASSETS = 64
MAX_OPERATIONS = 128
MAX_DISCLOSURES = 32
MAX_INPUTS_PER_OPERATION = 16
MAX_ASSETS_PER_DISCLOSURE = 64
MAX_WARNINGS_SHOWN = 16
MAX_STRING_LENGTH = 128
MAX_SCAN_DEPTH = 8
MAX_SCAN_NODES = 4096

_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{2,63}$")

ASSET_KINDS = frozenset({"video", "audio", "image", "text", "subtitles", "other"})
ASSET_ORIGINS = frozenset({
    "human_capture", "ai_generated", "ai_modified",
    "stock", "user_import", "unknown",
})
AI_ORIGINS = frozenset({"ai_generated", "ai_modified"})
LICENCES = frozenset({
    "user_owned", "cc0", "cc_by", "cc_by_sa", "cc_by_nc",
    "public_domain", "commercial", "unknown",
})
# Obligations déclaratives par licence (union triée dans le manifeste).
LICENCE_OBLIGATIONS = {
    "user_owned": (),
    "cc0": (),
    "public_domain": (),
    "cc_by": ("attribution",),
    "cc_by_sa": ("attribution", "share_alike"),
    "cc_by_nc": ("attribution", "non_commercial_use_only"),
    "commercial": ("keep_licence_proof",),
    "unknown": ("verify_licence_before_publication",),
}
ATTRIBUTION_LICENCES = frozenset({"cc_by", "cc_by_sa", "cc_by_nc"})

OPERATION_TYPES = frozenset({
    "edit", "cut", "assembly", "ai_generation", "ai_modification",
    "audio_mix", "colour_grade", "subtitling", "export",
})
AI_OPERATION_TYPES = frozenset({"ai_generation", "ai_modification"})

DISCLOSURE_KINDS = frozenset({
    "ai_content", "ai_voice", "ai_image", "ai_music", "ai_text",
    "ai_modification", "licence_attribution",
})
AI_DISCLOSURE_KINDS = DISCLOSURE_KINDS - {"licence_attribution"}
WORDING_CODES = frozenset({
    "ai_generated", "ai_modified", "synthetic_voice",
    "attribution_required", "mixed_human_ai",
})

UNKNOWN_POLICIES = frozenset({"refuse", "warn"})

_TOP_FIELDS = frozenset({
    "schema", "export_id", "export_asset_id",
    "assets", "operations", "disclosures", "policy",
})
_ASSET_FIELDS = frozenset({
    "asset_id", "kind", "origin", "licence", "contains_ai",
})
_OPERATION_FIELDS = frozenset({
    "operation_id", "type", "input_asset_ids", "output_asset_id",
})
_DISCLOSURE_FIELDS = frozenset({
    "disclosure_id", "kind", "wording_code", "asset_ids",
})
_POLICY_FIELDS = frozenset({
    "unknown_licence", "unknown_origin", "require_ai_disclosure",
})

_SECRET_KEY_PARTS = (
    "token", "secret", "password", "passwd", "api_key", "apikey",
    "authorization", "cookie", "private_key", "credential", "session_key",
)
_IDENTITY_KEYS = frozenset({
    "author", "creator", "owner", "user", "username", "email", "name",
    "full_name", "identity", "person", "account", "account_id",
})
_SECRET_VALUE_MARKERS = (
    "bearer ", "sk-", "ghp_", "github_pat_", "akia", "-----begin",
    "private key",
)


def _refuse(code, subject=None):
    result = {"ok": False, "refusal": code, "manifest": None}
    if subject is not None:
        result["subject"] = subject
    return result


def _scan_forbidden(value):
    """Balayage borné : secrets, identité, chemins/URL dans les valeurs.

    Retourne un code de refus ou None. Itératif pour borner la profondeur
    et le nombre de nœuds (entrées hostiles profondément imbriquées).
    """
    stack = [(value, 0)]
    seen = 0
    while stack:
        node, depth = stack.pop()
        seen += 1
        if seen > MAX_SCAN_NODES:
            return "input_too_large"
        if depth > MAX_SCAN_DEPTH:
            return "input_nesting_too_deep"
        if isinstance(node, dict):
            for key, item in node.items():
                if not isinstance(key, str):
                    return "field_name_not_string"
                lowered = key.lower()
                if any(part in lowered for part in _SECRET_KEY_PARTS):
                    return "secret_field_forbidden"
                if lowered in _IDENTITY_KEYS:
                    return "identity_field_forbidden"
                stack.append((item, depth + 1))
        elif isinstance(node, list):
            stack.extend((item, depth + 1) for item in node)
        elif isinstance(node, str):
            if len(node) > MAX_STRING_LENGTH:
                return "string_too_long"
            if unicodedata.normalize("NFC", node) != node:
                return "string_not_nfc"
            if any(unicodedata.category(ch) == "Cc" for ch in node):
                return "control_character_forbidden"
            lowered = node.lower()
            if any(marker in lowered for marker in _SECRET_VALUE_MARKERS):
                return "secret_value_forbidden"
            if node == SCHEMA:
                continue
            if (
                "://" in node or "@" in node or "\\" in node or "/" in node
                or ".." in node or node.startswith("~") or " " in node
            ):
                return "path_url_or_identity_forbidden"
    return None


def _check_fields(obj, allowed, required, label):
    if not isinstance(obj, dict):
        return f"{label}_not_object"
    unknown = sorted(set(obj) - allowed)
    if unknown:
        return f"unknown_field:{label}.{unknown[0]}"
    missing = sorted(required - set(obj))
    if missing:
        return f"missing_field:{label}.{missing[0]}"
    return None


def _valid_id(value):
    return isinstance(value, str) and bool(_ID_RE.match(value))


def _check_id_list(values, label, maximum, minimum=0):
    if not isinstance(values, list):
        return f"{label}_not_list"
    if len(values) < minimum:
        return f"{label}_too_few"
    if len(values) > maximum:
        return f"{label}_too_many"
    for value in values:
        if not _valid_id(value):
            return f"{label}_invalid_id"
    if len(set(values)) != len(values):
        return f"{label}_duplicate"
    return None


def build_provenance_manifest(request):
    """Construit une proposition de manifeste, ou un refus nommé.

    Ne mute jamais `request`. Déterministe et idempotent : même entrée,
    même sortie, empreinte incluse.
    """
    if not isinstance(request, dict):
        return _refuse("request_not_object")
    forbidden = _scan_forbidden(request)
    if forbidden:
        return _refuse(forbidden)
    error = _check_fields(request, _TOP_FIELDS, _TOP_FIELDS - {"policy"}, "request")
    if error:
        return _refuse(error)
    if request["schema"] != SCHEMA:
        return _refuse("schema_mismatch")
    if not _valid_id(request["export_id"]):
        return _refuse("export_id_invalid")
    if not _valid_id(request["export_asset_id"]):
        return _refuse("export_asset_id_invalid")

    # --- Politique fermée (ne peut pas affaiblir la divulgation IA) ---
    policy = request.get("policy", {})
    error = _check_fields(policy, _POLICY_FIELDS, frozenset(), "policy")
    if error:
        return _refuse(error)
    unknown_licence_policy = policy.get("unknown_licence", "refuse")
    unknown_origin_policy = policy.get("unknown_origin", "refuse")
    for value in (unknown_licence_policy, unknown_origin_policy):
        if value not in UNKNOWN_POLICIES:
            return _refuse("policy_value_not_closed")
    if "require_ai_disclosure" in policy:
        required = policy["require_ai_disclosure"]
        if type(required) is not bool:
            return _refuse("require_ai_disclosure_not_bool")
        if required is not True:
            return _refuse("ai_disclosure_cannot_be_disabled")

    # --- Assets ---
    assets_in = request["assets"]
    if not isinstance(assets_in, list):
        return _refuse("assets_not_list")
    if not 1 <= len(assets_in) <= MAX_ASSETS:
        return _refuse("assets_count_out_of_bounds")
    assets = {}
    warnings = []  # (code, subject|None)
    for raw in assets_in:
        error = _check_fields(raw, _ASSET_FIELDS, _ASSET_FIELDS, "asset")
        if error:
            return _refuse(error)
        asset_id = raw["asset_id"]
        if not _valid_id(asset_id):
            return _refuse("asset_id_invalid")
        if asset_id in assets:
            return _refuse("asset_id_duplicate", asset_id)
        if raw["kind"] not in ASSET_KINDS:
            return _refuse("asset_kind_not_closed", asset_id)
        if raw["origin"] not in ASSET_ORIGINS:
            return _refuse("asset_origin_not_closed", asset_id)
        if raw["licence"] not in LICENCES:
            return _refuse("asset_licence_not_closed", asset_id)
        if type(raw["contains_ai"]) is not bool:
            return _refuse("contains_ai_not_bool", asset_id)
        if raw["origin"] in AI_ORIGINS and raw["contains_ai"] is not True:
            return _refuse("ai_origin_without_ai_flag", asset_id)
        if raw["origin"] == "human_capture" and raw["contains_ai"] is True:
            return _refuse("human_capture_with_ai_flag_contradiction", asset_id)
        if raw["licence"] == "unknown":
            if unknown_licence_policy == "refuse":
                return _refuse("unknown_licence_refused_by_policy", asset_id)
            warnings.append(("unknown_licence_declared", asset_id))
        if raw["origin"] == "unknown":
            if unknown_origin_policy == "refuse":
                return _refuse("unknown_origin_refused_by_policy", asset_id)
            warnings.append(("unknown_origin_declared", asset_id))
        assets[asset_id] = {
            "asset_id": asset_id,
            "kind": raw["kind"],
            "origin": raw["origin"],
            "licence": raw["licence"],
            "contains_ai": raw["contains_ai"],
        }
    if request["export_asset_id"] not in assets:
        return _refuse("export_asset_unknown", request["export_asset_id"])

    # --- Opérations et graphe asset -> asset ---
    operations_in = request["operations"]
    if not isinstance(operations_in, list):
        return _refuse("operations_not_list")
    if len(operations_in) > MAX_OPERATIONS:
        return _refuse("operations_count_out_of_bounds")
    operations = {}
    producer = {}  # output_asset_id -> operation_id
    edges = set()  # (input_asset_id, operation_id, output_asset_id)
    children = defaultdict(set)   # asset -> assets dérivés
    parents = defaultdict(set)    # asset -> assets sources
    export_operations = 0
    for raw in operations_in:
        error = _check_fields(raw, _OPERATION_FIELDS, _OPERATION_FIELDS, "operation")
        if error:
            return _refuse(error)
        op_id = raw["operation_id"]
        if not _valid_id(op_id):
            return _refuse("operation_id_invalid")
        if op_id in operations or op_id in assets:
            return _refuse("operation_id_duplicate", op_id)
        if raw["type"] not in OPERATION_TYPES:
            return _refuse("operation_type_not_closed", op_id)
        minimum = 0 if raw["type"] == "ai_generation" else 1
        error = _check_id_list(
            raw["input_asset_ids"], "input_asset_ids",
            MAX_INPUTS_PER_OPERATION, minimum,
        )
        if error:
            return _refuse(error, op_id)
        output_id = raw["output_asset_id"]
        if not _valid_id(output_id):
            return _refuse("output_asset_id_invalid", op_id)
        for ref in list(raw["input_asset_ids"]) + [output_id]:
            if ref not in assets:
                return _refuse("operation_reference_unknown", ref)
        if output_id in raw["input_asset_ids"]:
            return _refuse("operation_self_cycle", op_id)
        if output_id in producer:
            return _refuse("asset_produced_twice_ambiguous", output_id)
        output = assets[output_id]
        if raw["type"] in AI_OPERATION_TYPES and output["contains_ai"] is not True:
            return _refuse("ai_operation_output_without_ai_flag", op_id)
        if raw["type"] == "ai_generation" and output["origin"] not in AI_ORIGINS:
            return _refuse("ai_generation_output_origin_not_ai", op_id)
        if any(assets[ref]["contains_ai"] for ref in raw["input_asset_ids"]) \
                and output["contains_ai"] is not True:
            return _refuse("ai_content_not_propagated_to_output", op_id)
        if raw["type"] == "export":
            export_operations += 1
            if output_id != request["export_asset_id"]:
                return _refuse("export_operation_output_mismatch", op_id)
        producer[output_id] = op_id
        operations[op_id] = {
            "operation_id": op_id,
            "type": raw["type"],
            "input_asset_ids": list(raw["input_asset_ids"]),
            "output_asset_id": output_id,
        }
        for ref in raw["input_asset_ids"]:
            edges.add((ref, op_id, output_id))
            children[ref].add(output_id)
            parents[output_id].add(ref)
    if export_operations > 1:
        return _refuse("multiple_export_operations")

    # Tri topologique déterministe (Kahn, file triée) + profondeur.
    indegree = {asset_id: len(parents.get(asset_id, ())) for asset_id in assets}
    ready = deque(sorted(a for a, d in indegree.items() if d == 0))
    topo = []
    depth = {asset_id: 0 for asset_id in assets}
    while ready:
        node = ready.popleft()
        topo.append(node)
        newly = []
        for child in sorted(children.get(node, ())):
            depth[child] = max(depth[child], depth[node] + 1)
            indegree[child] -= 1
            if indegree[child] == 0:
                newly.append(child)
        ready.extend(sorted(newly))
        ready = deque(sorted(ready))
    if len(topo) != len(assets):
        cyclic = sorted(set(assets) - set(topo))
        return _refuse("provenance_cycle", cyclic[0])

    # Ancêtres de l'export (connectivité déclarée).
    ancestors = set()
    stack = [request["export_asset_id"]]
    while stack:
        node = stack.pop()
        if node in ancestors:
            continue
        ancestors.add(node)
        stack.extend(parents.get(node, ()))
    for asset_id in sorted(set(assets) - ancestors):
        warnings.append(("asset_not_connected_to_export", asset_id))
    if not operations:
        warnings.append(("no_operations_declared", None))

    # --- Divulgations ---
    disclosures_in = request["disclosures"]
    if not isinstance(disclosures_in, list):
        return _refuse("disclosures_not_list")
    if len(disclosures_in) > MAX_DISCLOSURES:
        return _refuse("disclosures_count_out_of_bounds")
    disclosures = {}
    ai_covered = set()
    attribution_covered = set()
    for raw in disclosures_in:
        error = _check_fields(raw, _DISCLOSURE_FIELDS, _DISCLOSURE_FIELDS, "disclosure")
        if error:
            return _refuse(error)
        disc_id = raw["disclosure_id"]
        if not _valid_id(disc_id):
            return _refuse("disclosure_id_invalid")
        if disc_id in disclosures or disc_id in assets or disc_id in operations:
            return _refuse("disclosure_id_duplicate", disc_id)
        if raw["kind"] not in DISCLOSURE_KINDS:
            return _refuse("disclosure_kind_not_closed", disc_id)
        if raw["wording_code"] not in WORDING_CODES:
            return _refuse("disclosure_wording_not_closed", disc_id)
        error = _check_id_list(
            raw["asset_ids"], "disclosure_asset_ids",
            MAX_ASSETS_PER_DISCLOSURE, 1,
        )
        if error:
            return _refuse(error, disc_id)
        for ref in raw["asset_ids"]:
            if ref not in assets:
                return _refuse("disclosure_reference_unknown", ref)
        disclosures[disc_id] = {
            "disclosure_id": disc_id,
            "kind": raw["kind"],
            "wording_code": raw["wording_code"],
            "asset_ids": sorted(raw["asset_ids"]),
        }
        if raw["kind"] in AI_DISCLOSURE_KINDS:
            for ref in raw["asset_ids"]:
                if assets[ref]["contains_ai"]:
                    ai_covered.add(ref)
                else:
                    warnings.append(("ai_disclosure_without_ai_asset", ref))
        if raw["kind"] == "licence_attribution":
            attribution_covered.update(raw["asset_ids"])

    # Divulgation IA requise pour tout asset IA connecté à l'export ;
    # un asset IA non connecté reste signalé mais ne bloque pas l'export.
    for asset_id in sorted(ancestors):
        if assets[asset_id]["contains_ai"] and asset_id not in ai_covered:
            return _refuse("ai_content_without_disclosure", asset_id)
        if assets[asset_id]["licence"] in ATTRIBUTION_LICENCES \
                and asset_id not in attribution_covered:
            return _refuse("attribution_licence_without_disclosure", asset_id)

    # --- Obligations : union triée ---
    obligations = set()
    for asset_id in ancestors:
        obligations.update(LICENCE_OBLIGATIONS[assets[asset_id]["licence"]])
    if any(assets[a]["contains_ai"] for a in ancestors):
        obligations.add("disclose_ai_content")
    if any(operations[op]["type"] in AI_OPERATION_TYPES for op in operations):
        obligations.add("disclose_ai_content")

    warnings.append(("declarations_not_verified", None))
    warnings.append(("not_signed_not_c2pa", None))
    warnings = sorted(set(warnings), key=lambda w: (w[0], w[1] or ""))
    warnings_total = len(warnings)
    warnings_shown = warnings[:MAX_WARNINGS_SHOWN]

    roots = sorted(a for a in assets if not parents.get(a))
    leaves = sorted(a for a in assets if not children.get(a))
    counters = {
        "assets": len(assets),
        "assets_connected_to_export": len(ancestors),
        "ai_assets": sum(1 for a in assets.values() if a["contains_ai"]),
        "ai_assets_connected_to_export": sum(
            1 for a in ancestors if assets[a]["contains_ai"]
        ),
        "operations": len(operations),
        "ai_operations": sum(
            1 for o in operations.values() if o["type"] in AI_OPERATION_TYPES
        ),
        "disclosures": len(disclosures),
        "licences_distinct": len({a["licence"] for a in assets.values()}),
        "graph_nodes": len(assets) + len(operations),
        "graph_edges": len(edges),
        "roots": len(roots),
        "leaves": len(leaves),
        "max_depth": max(depth.values()) if depth else 0,
        "operations_by_type": dict(sorted(Counter(
            o["type"] for o in operations.values()
        ).items())),
    }

    core = {
        "schema": SCHEMA,
        "export_id": request["export_id"],
        "export_asset_id": request["export_asset_id"],
        "policy": {
            "unknown_licence": unknown_licence_policy,
            "unknown_origin": unknown_origin_policy,
            "require_ai_disclosure": True,
        },
        "assets": [assets[a] for a in sorted(assets)],
        "operations": [operations[o] for o in sorted(operations)],
        "disclosures": [disclosures[d] for d in sorted(disclosures)],
        "graph": {
            "nodes": sorted(
                [f"asset:{a}" for a in assets]
                + [f"operation:{o}" for o in operations]
            ),
            "edges": [
                {"from_asset_id": src, "via_operation_id": op, "to_asset_id": dst}
                for src, op, dst in sorted(edges)
            ],
            "topological_asset_order": topo,
            "roots": roots,
            "leaves": leaves,
            "max_depth": counters["max_depth"],
        },
        "counters": counters,
        "obligations": sorted(obligations),
        "warnings": [
            {"code": code, "subject": subject} for code, subject in warnings_shown
        ],
        "warnings_total": warnings_total,
        "warnings_truncated": warnings_total > len(warnings_shown),
    }
    canonical = json.dumps(
        core, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode("utf-8")
    manifest = deepcopy(core)
    manifest.update({
        "status": "proposal_only",
        "declarations_verified": False,
        "embedded_automatically": False,
        "published_automatically": False,
        "coherence_fingerprint": {
            "algorithm": "sha256",
            "value": hashlib.sha256(canonical).hexdigest(),
            "scope": "manifest_internal_coherence_only",
            "is_signature": False,
            "is_c2pa": False,
        },
    })
    return {"ok": True, "refusal": None, "manifest": manifest}

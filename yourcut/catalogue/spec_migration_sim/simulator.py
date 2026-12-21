"""Simulateur dry-run de la migration spec v1 — mémoire uniquement.

Voir ``docs/catalogue/spec-migration-sim.md``,
``docs/catalogue/plan-spec-v1.md`` (§6 validation, §7 rollback) et
``docs/catalogue/spec-normalizer-v2.md`` (normaliseur réconcilié).

Garanties de ce module :

- **Aucune écriture disque, jamais.** Les sources sont lues en octets,
  normalisées en mémoire via ``spec_normalizer_v2``, sérialisées en
  mémoire (plan §2.3 : UTF-8, indent 2, ordre d'insertion, newline
  final), « appliquées » dans un arbre virtuel ``dict[chemin, bytes]``
  puis rollback virtuel vérifié par hashes. Il n'existe aucun mode
  ``--apply`` ici : l'applicateur réel est un chantier séparé, gaté
  par la porte D0 et les décisions humaines du plan §8.
- **Refus si l'empreinte globale change.** L'empreinte est celle des
  QA v1/v2 : SHA-256 des lignes ``<sha256 fichier>  <chemin relatif>``
  triées par chemin, sur les spec sources. Elle est calculée avant
  et après la simulation (relecture disque) ; toute différence —
  spec modifié, ajouté, supprimé, ``agent_045/spec.json`` apparu, ou
  sources de reconstruction (slice/rapport) modifiées — lève
  ``SimulationRefused`` et le rapport est jeté, jamais rendu partiel.
  Une empreinte attendue peut aussi être imposée en entrée.
- **Refus total sur erreur.** Un spec illisible, un conflit du
  normaliseur, un ``agent`` incohérent avec le dossier, un compte de
  spec différent de l'attendu (149 par défaut) ou un
  ``agent_045/spec.json`` déjà présent refusent toute la simulation
  (plan §6 : un seul échec = pas d'écriture, ici pas de rapport).
- Messages d'erreur : chemin, type et compte seulement, aucune
  valeur de spec recopiée.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from ..spec_normalizer_v2 import SpecError, normalize_spec, reconstruct_agent_045

#: Champs racine canoniques v1, ordre plan-spec-v1 §2.1.
ROOT_FIELDS = (
    "schema_version", "agent", "domain", "skills", "feature_ids",
    "module", "tools", "notes", "rules", "constraints", "security",
    "unverified", "tests", "extra",
)

SPEC_GLOB = "yourcut/catalogue/agent_*/spec.json"
AGENT_045_SPEC = "yourcut/catalogue/agent_045/spec.json"
SLICES_PATH = "docs/catalogue/slices-150.json"
REPORT_045_PATH = "docs/catalogue/agents/agent-45.json"
_AGENT_DIR_RE = re.compile(r"^agent_(\d{3})$")


class SimulationRefused(RuntimeError):
    """Simulation refusée : aucun rapport, aucune écriture (il n'y en
    a jamais), état source à re-vérifier avant tout nouvel essai."""


# --- primitives pures -------------------------------------------------------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def global_fingerprint(hashes: dict[str, str]) -> str:
    """Empreinte globale QA v1/v2 : SHA-256 des lignes
    ``<sha256>  <chemin relatif>\\n`` triées par chemin."""
    h = hashlib.sha256()
    for path in sorted(hashes):
        h.update(f"{hashes[path]}  {path}\n".encode("utf-8"))
    return h.hexdigest()


def serialize_spec(spec: dict) -> bytes:
    """Sérialisation plan §2.3 : UTF-8, indent 2, clés dans l'ordre
    d'insertion du normaliseur, newline final, pas d'échappement
    ASCII (les libellés français restent lisibles en diff)."""
    text = json.dumps(spec, ensure_ascii=False, indent=2)
    return (text + "\n").encode("utf-8")


def _strict_key(value):
    """Clé d'égalité stricte : ``1``, ``True`` et ``1.0`` distincts,
    ordre des clés de dict indifférent, ordre des listes significatif."""
    if value is None or isinstance(value, (bool, str)):
        return (type(value).__name__, value)
    if isinstance(value, int):
        return ("int", value)
    if isinstance(value, float):
        return ("float", value)
    if isinstance(value, list):
        return ("list", tuple(_strict_key(v) for v in value))
    if isinstance(value, dict):
        return ("dict", tuple(sorted(
            (k, _strict_key(v)) for k, v in value.items())))
    return (type(value).__name__, repr(value))


def _strict_equal(a, b) -> bool:
    return _strict_key(a) == _strict_key(b)


def diff_stats(original: dict | None, normalized: dict) -> dict:
    """Diff par champ racine entre l'original parsé et le normalisé.

    ``original=None`` = création (agent_045) : tous les champs sont
    ``added``. Sinon, par champ canonique : ``added`` (absent à la
    source — un alias consommé, ex. ``note`` → ``notes``, compte donc
    ``added`` et apparaît dans ``keys_removed``), ``changed`` (présent,
    valeur strictement différente) ou ``unchanged`` (égalité stricte,
    ``1 ≠ True ≠ 1.0``). ``keys_removed`` = clés source non canoniques
    (alias consommés + inconnues routées en ``extra``, jamais jetées
    par le normaliseur) ; ``keys_added`` = champs canoniques absents
    à la source.
    """
    if original is None:
        return {
            "root_fields": {f: "added" for f in ROOT_FIELDS},
            "keys_added": list(ROOT_FIELDS),
            "keys_removed": [],
            "semantic_changed": True,
        }
    root_fields = {}
    for field in ROOT_FIELDS:
        if field not in original:
            root_fields[field] = "added"
        elif _strict_equal(original[field], normalized[field]):
            root_fields[field] = "unchanged"
        else:
            root_fields[field] = "changed"
    return {
        "root_fields": root_fields,
        "keys_added": [f for f in ROOT_FIELDS if f not in original],
        "keys_removed": sorted(k for k in original if k not in ROOT_FIELDS),
        "semantic_changed": not _strict_equal(original, normalized),
    }


def virtual_apply_and_rollback(
        snapshot: dict[str, bytes],
        simulated: dict[str, bytes]) -> dict:
    """Applique ``simulated`` dans un arbre virtuel, vérifie, rollback.

    Rollback = plan §7 en mémoire : les fichiers créés (absents du
    snapshot, ex. agent_045) sont supprimés, les fichiers existants
    restaurés octet pour octet depuis le snapshot. Vérification par
    hashes : après rollback, l'arbre virtuel doit être exactement le
    snapshot (mêmes chemins, mêmes SHA-256, même empreinte globale).
    Toute divergence lève ``SimulationRefused``.
    """
    virtual = dict(snapshot)
    virtual.update(simulated)
    for path, data in simulated.items():
        if sha256_hex(virtual[path]) != sha256_hex(data):
            raise SimulationRefused(
                f"application virtuelle divergente : {path}")
    applied = len(simulated)
    created = sorted(p for p in simulated if p not in snapshot)

    # Rollback : suppression des créations, restauration du snapshot.
    for path in created:
        del virtual[path]
    for path, data in snapshot.items():
        virtual[path] = data

    if set(virtual) != set(snapshot):
        raise SimulationRefused(
            "rollback virtuel : ensemble de chemins divergent "
            f"({len(virtual)} vs {len(snapshot)})")
    restored_hashes = {p: sha256_hex(d) for p, d in virtual.items()}
    snapshot_hashes = {p: sha256_hex(d) for p, d in snapshot.items()}
    if restored_hashes != snapshot_hashes:
        divergents = sorted(
            p for p in snapshot_hashes
            if restored_hashes.get(p) != snapshot_hashes[p])
        raise SimulationRefused(
            f"rollback virtuel : hashes divergents sur {divergents}")
    return {
        "applied_virtual_files": applied,
        "created_files": created,
        "created_removed": created,
        "restored_files": len(snapshot),
        "fingerprint_after_rollback": global_fingerprint(restored_hashes),
        "verified": True,
    }


# --- simulation sur snapshot mémoire ----------------------------------------


def _agent_number(path: str) -> int:
    parts = path.split("/")
    m = _AGENT_DIR_RE.match(parts[-2]) if len(parts) >= 2 else None
    if not m or parts[-1] != "spec.json":
        raise SimulationRefused(f"chemin spec inattendu : {path}")
    return int(m.group(1))


def simulate_snapshot(snapshot: dict[str, bytes], slice_entry,
                      report_rows) -> dict:
    """Simule la migration sur un snapshot mémoire ``chemin → octets``.

    Normalise chaque spec source, reconstruit agent_045, calcule diff
    par fichier/champ, idempotence (second passage strictement égal,
    octets sérialisés stables), puis application + rollback virtuels.
    Ne touche aucun disque. Lève ``SimulationRefused`` au premier
    échec, sans rapport partiel.
    """
    if AGENT_045_SPEC in snapshot:
        raise SimulationRefused(
            f"{AGENT_045_SPEC} déjà présent dans le snapshot : "
            "reconstruction refusée (état déjà migré ou concurrent)")

    per_file: list[dict] = []
    simulated: dict[str, bytes] = {}
    field_stats = {f: {"added": 0, "changed": 0, "unchanged": 0}
                   for f in ROOT_FIELDS}
    idempotence_failures: list[str] = []
    tools_total = tools_canonical = tools_name_null = 0
    parameters_null = 0
    extra_root_keys: set[str] = set()
    extra_tool_keys: set[str] = set()
    bytes_before = bytes_after = 0
    changed_files = unchanged_files = 0

    entries: list[tuple[str, dict | None, dict]] = []
    for path in sorted(snapshot):
        try:
            original = json.loads(snapshot[path].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SimulationRefused(
                f"{path} : JSON illisible ({type(exc).__name__})") from exc
        if not isinstance(original, dict):
            raise SimulationRefused(
                f"{path} : racine {type(original).__name__}, dict attendu")
        try:
            normalized = normalize_spec(original)
        except SpecError as exc:
            raise SimulationRefused(
                f"{path} : normalisation refusée ({exc})") from exc
        expected_agent = _agent_number(path)
        if normalized["agent"] != expected_agent:
            raise SimulationRefused(
                f"{path} : agent {normalized['agent']} != dossier "
                f"{expected_agent}, refus")
        entries.append((path, original, normalized))

    try:
        spec_045 = reconstruct_agent_045(slice_entry, report_rows)
    except SpecError as exc:
        raise SimulationRefused(
            f"reconstruction agent_045 refusée ({exc})") from exc
    entries.append((AGENT_045_SPEC, None, spec_045))
    entries.sort(key=lambda e: e[0])

    for path, original, normalized in entries:
        data_after = serialize_spec(normalized)
        simulated[path] = data_after
        data_before = snapshot.get(path)
        diff = diff_stats(original, normalized)
        if original is not None:
            for field, status in diff["root_fields"].items():
                field_stats[field][status] += 1
            bytes_before += len(data_before)
            if data_before == data_after:
                unchanged_files += 1
            else:
                changed_files += 1
        bytes_after += len(data_after)

        # Idempotence : second passage strictement égal ET octets stables.
        try:
            second = normalize_spec(normalized)
        except SpecError:
            second = None
        idempotent = (
            second is not None
            and _strict_equal(second, normalized)
            and serialize_spec(second) == data_after)
        if not idempotent:
            idempotence_failures.append(path)

        tools = normalized["tools"]
        tools_total += len(tools)
        tools_canonical += sum(1 for t in tools if t["name"] is not None)
        tools_name_null += sum(1 for t in tools if t["name"] is None)
        parameters_null += sum(
            1 for t in tools if t["parameters"] is None)
        extra_root_keys.update(normalized["extra"])
        for tool in tools:
            extra_tool_keys.update(tool["extra"])

        per_file.append({
            "path": path,
            "agent": normalized["agent"],
            "action": "create" if original is None else "modify",
            "sha256_before": (sha256_hex(data_before)
                              if data_before is not None else None),
            "sha256_after_simulated": sha256_hex(data_after),
            "bytes_before": (len(data_before)
                             if data_before is not None else None),
            "bytes_after": len(data_after),
            "bytes_changed": data_before != data_after,
            "semantic_changed": diff["semantic_changed"],
            "root_fields": diff["root_fields"],
            "keys_added": diff["keys_added"],
            "keys_removed": diff["keys_removed"],
            "extra_root_keys": len(normalized["extra"]),
            "tools_after": len(tools),
            "tools_name_null": sum(
                1 for t in tools if t["name"] is None),
            "feature_ids_after": len(normalized["feature_ids"]),
            "idempotent": idempotent,
        })

    if idempotence_failures:
        raise SimulationRefused(
            "idempotence en échec sur "
            f"{len(idempotence_failures)} fichier(s) : "
            f"{sorted(idempotence_failures)}")

    rollback = virtual_apply_and_rollback(snapshot, simulated)
    snapshot_hashes = {p: sha256_hex(d) for p, d in snapshot.items()}
    if rollback["fingerprint_after_rollback"] != global_fingerprint(
            snapshot_hashes):
        raise SimulationRefused(
            "rollback virtuel : empreinte restaurée != empreinte snapshot")

    entry_045 = next(e for e in per_file if e["path"] == AGENT_045_SPEC)
    return {
        "schema": "spec-migration-sim/1",
        "dry_run": True,
        "counts": {
            "specs_source": len(snapshot),
            "reconstructed": 1,
            "specs_simulated": len(per_file),
            "changed_files": changed_files,
            "unchanged_files": unchanged_files,
            "created_files": 1,
        },
        "bytes": {"before": bytes_before, "after_simulated": bytes_after},
        "tools": {
            "total": tools_total,
            "name_canonical": tools_canonical,
            "name_null": tools_name_null,
            "parameters_null": parameters_null,
        },
        "extra_keys_distinct": {
            "root": len(extra_root_keys),
            "tool": len(extra_tool_keys),
        },
        # Stats par champ sur les seuls spec existants (la création
        # agent_045, tous champs « added », est dans per_file).
        "field_stats_existing": field_stats,
        "idempotence": {
            "checked": len(per_file),
            "failures": idempotence_failures,
        },
        "agent_045": {
            "path": AGENT_045_SPEC,
            "action": "create",
            "feature_ids": spec_045["feature_ids"],
            "tools": entry_045["tools_after"],
            "sha256_after_simulated": entry_045["sha256_after_simulated"],
            "bytes_after": entry_045["bytes_after"],
            "idempotent": entry_045["idempotent"],
        },
        "rollback": rollback,
        "per_file": per_file,
    }


# --- lecture disque (read-only) + garde empreinte ---------------------------


def _read_sources(root: Path) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """Lit (spec sources, sources auxiliaires 045) en octets. Read-only."""
    specs: dict[str, bytes] = {}
    for path in sorted(root.glob(SPEC_GLOB)):
        rel = path.relative_to(root).as_posix()
        specs[rel] = path.read_bytes()
    aux: dict[str, bytes] = {}
    for rel in (SLICES_PATH, REPORT_045_PATH):
        aux_path = root / rel
        if not aux_path.is_file():
            raise SimulationRefused(f"source auxiliaire absente : {rel}")
        aux[rel] = aux_path.read_bytes()
    return specs, aux


def run_dry_run(root, *, expected_fingerprint: str | None = None,
                expected_spec_count: int = 149,
                _after_snapshot_hook=None) -> dict:
    """Dry-run complet depuis le disque, en lecture seule.

    Refuse (``SimulationRefused``, aucun rapport) si : compte de spec
    != ``expected_spec_count``, ``agent_045/spec.json`` présent,
    empreinte avant != ``expected_fingerprint`` (si imposée), erreur
    de normalisation/reconstruction, ou **empreinte globale après !=
    avant** (relecture : spec ou source auxiliaire modifié/ajouté/
    supprimé pendant la simulation, agent_045 apparu).

    ``_after_snapshot_hook`` : point d'injection réservé aux tests
    (simuler une modification concurrente sur un arbre temporaire) ;
    jamais utilisé en production.
    """
    root = Path(root)
    specs_before, aux_before = _read_sources(root)
    if AGENT_045_SPEC in specs_before:
        raise SimulationRefused(
            f"{AGENT_045_SPEC} existe déjà : simulation pré-migration "
            "refusée (état déjà migré ou concurrent)")
    if len(specs_before) != expected_spec_count:
        raise SimulationRefused(
            f"{len(specs_before)} spec source(s), "
            f"{expected_spec_count} attendu(s) : refus")
    hashes_before = {p: sha256_hex(d) for p, d in specs_before.items()}
    fingerprint_before = global_fingerprint(hashes_before)
    if (expected_fingerprint is not None
            and expected_fingerprint != fingerprint_before):
        raise SimulationRefused(
            "empreinte globale avant != empreinte attendue : refus "
            f"(avant={fingerprint_before})")
    aux_hashes_before = {p: sha256_hex(d) for p, d in aux_before.items()}

    try:
        slices = json.loads(aux_before[SLICES_PATH].decode("utf-8"))
        report_rows = json.loads(
            aux_before[REPORT_045_PATH].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SimulationRefused(
            f"source auxiliaire illisible ({type(exc).__name__})") from exc
    if not isinstance(slices, list):
        raise SimulationRefused("slices-150.json : liste attendue")
    slice_45 = [s for s in slices
                if isinstance(s, dict) and s.get("agent") == 45]
    if len(slice_45) != 1:
        raise SimulationRefused(
            f"slice agent 45 : {len(slice_45)} entrée(s), 1 attendue")

    report = simulate_snapshot(specs_before, slice_45[0], report_rows)

    if _after_snapshot_hook is not None:
        _after_snapshot_hook()

    # Garde finale : relecture complète, empreinte inchangée exigée.
    specs_after, aux_after = _read_sources(root)
    hashes_after = {p: sha256_hex(d) for p, d in specs_after.items()}
    fingerprint_after = global_fingerprint(hashes_after)
    aux_hashes_after = {p: sha256_hex(d) for p, d in aux_after.items()}
    if fingerprint_after != fingerprint_before:
        raise SimulationRefused(
            "empreinte globale modifiée pendant la simulation : refus, "
            f"rapport jeté (avant={fingerprint_before} "
            f"après={fingerprint_after})")
    if aux_hashes_after != aux_hashes_before:
        changed = sorted(
            p for p in aux_hashes_before
            if aux_hashes_after.get(p) != aux_hashes_before[p])
        raise SimulationRefused(
            f"sources auxiliaires modifiées pendant la simulation : "
            f"{changed} : refus, rapport jeté")
    if (root / AGENT_045_SPEC).exists():
        raise SimulationRefused(
            f"{AGENT_045_SPEC} apparu pendant la simulation : refus")

    report["fingerprint_before"] = fingerprint_before
    report["fingerprint_after"] = fingerprint_after
    report["sources_unchanged"] = True
    report["source_hashes"] = {
        p: {"sha256_before": hashes_before[p],
            "sha256_after": hashes_after[p],
            "bytes": len(specs_before[p])}
        for p in sorted(hashes_before)
    }
    report["aux_source_hashes"] = {
        p: {"sha256_before": aux_hashes_before[p],
            "sha256_after": aux_hashes_after[p]}
        for p in sorted(aux_hashes_before)
    }
    return report


def _summary_lines(report: dict) -> list[str]:
    c, t = report["counts"], report["tools"]
    lines = [
        "spec-migration-sim dry-run (mémoire uniquement, 0 écriture)",
        f"specs_source={c['specs_source']} reconstructed="
        f"{c['reconstructed']} specs_simulated={c['specs_simulated']} "
        f"changed={c['changed_files']} unchanged={c['unchanged_files']} "
        f"created={c['created_files']}",
        f"bytes before={report['bytes']['before']} "
        f"after_simulated={report['bytes']['after_simulated']}",
        f"tools total={t['total']} canonical={t['name_canonical']} "
        f"name_null={t['name_null']} "
        f"parameters_null={t['parameters_null']}",
        f"extra distinct root={report['extra_keys_distinct']['root']} "
        f"tool={report['extra_keys_distinct']['tool']}",
        f"idempotence checked={report['idempotence']['checked']} "
        f"failures={len(report['idempotence']['failures'])}",
        f"agent_045 feature_ids={report['agent_045']['feature_ids']} "
        f"tools={report['agent_045']['tools']} "
        f"sha256_simulated={report['agent_045']['sha256_after_simulated']}",
        f"rollback applied_virtual="
        f"{report['rollback']['applied_virtual_files']} "
        f"restored={report['rollback']['restored_files']} "
        f"created_removed={report['rollback']['created_removed']} "
        f"verified={report['rollback']['verified']}",
        f"fingerprint_before={report['fingerprint_before']}",
        f"fingerprint_after={report['fingerprint_after']}",
        f"sources_unchanged={report['sources_unchanged']}",
        "field_stats_existing (added/changed/unchanged):",
    ]
    for field in ROOT_FIELDS:
        s = report["field_stats_existing"][field]
        lines.append(
            f"  {field}: {s['added']}/{s['changed']}/{s['unchanged']}")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Simulateur dry-run migration spec v1 "
                    "(lecture seule, aucun --apply).")
    parser.add_argument("--root", default=".",
                        help="racine du dépôt YourCut (défaut : .)")
    parser.add_argument("--expected-fingerprint", default=None,
                        help="empreinte globale attendue ; refus si "
                             "l'empreinte avant diffère")
    parser.add_argument("--json", action="store_true",
                        help="rapport complet JSON (per_file inclus)")
    args = parser.parse_args(argv)
    try:
        report = run_dry_run(
            args.root, expected_fingerprint=args.expected_fingerprint)
    except SimulationRefused as exc:
        print(f"REFUS: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("\n".join(_summary_lines(report)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

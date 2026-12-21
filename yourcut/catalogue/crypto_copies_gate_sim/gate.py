"""Garde copies crypto + quarantaine — prototype logique pure, non câblé.

Inventorie par AST (jamais grep : les mentions en docstring/chaînes ne
comptent pas, les alias d'import sont résolus) les copies Ed25519 et les
capacités de mint (signature Ed25519, ``hmac.new``/``hmac.digest``) sous
``yourcut/``, les classe produit/prototype/test-only/quarantaine et échoue
fermé (fail-closed) si :

- une copie ou un mint apparaît hors du registre déclaré (``REGISTRY``) ;
- une entrée déclarée disparaît ou ses capacités dérivent (gain OU perte) ;
- la classification déclarée contredit la zone du fichier ;
- un mint Ed25519 apparaît hors produit/quarantaine/tests — même déclaré :
  on ne peut pas « déclarer » un signataire dans un prototype verify-only
  ni dans ``yourcut/mcp/`` (garde G3 : jamais de signature sur l'hôte MCP),
  à l'exception exacte et unique de ``MCP_MINT_EXCEPTIONS`` ci-dessous
  (signataire du geste humain P0-3, rendue dans la sortie, jamais
  silencieuse ; périmée ou non déclarée au registre = échec) ;
- un module en quarantaine est importé hors tests/quarantaine ;
- un fichier ``.py`` du périmètre est illisible, non parsable ou un lien
  symbolique (fail-closed plutôt qu'ignoré en silence).

Sortie déterministe : chemins POSIX triés, capacités triées, aucune
horloge, aucun ordre de dict non trié. Voir
``docs/catalogue/crypto-copies-gate-sim.md``. Aucun code produit modifié,
aucune copie modifiée : lecture seule de l'arbre scanné.
"""
from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path

# --- Capacités détectées ---------------------------------------------------
ED25519_COPY = "ed25519-copy"    # primitives/constantes de courbe définies ici
ED25519_MINT = "ed25519-mint"    # fonction de signature/dérivation de clé
HMAC_MINT = "hmac-mint"          # hmac.new/digest (mint ou verify : même appel)

PRODUIT = "produit"
PROTOTYPE = "prototype"
TEST_ONLY = "test-only"
QUARANTAINE = "quarantaine"

# Noms de primitives dont la *définition* signe une copie Ed25519.
_PRIMITIVES = frozenset({
    "_xrecover", "_scalarmult", "_decode_point", "_encode_point",
    "_decode_subgroup_point", "_is_small_order", "_petit_ordre",
    "_ed25519_verify", "ed25519_verify", "_verifier_ed25519",
})
# Définitions = capacité de mint Ed25519 (signature ou clé publique depuis seed).
_MINT_DEFS = frozenset({
    "_ed25519_sign", "ed25519_sign", "_signer_ed25519", "sign_consent",
    "signer_document", "signer_revocation", "ed25519_public_key",
    "_ed25519_public_key", "cle_publique_ed25519", "_paire_ed25519",
    "sign_test_only", "public_key_test_only",
    "public_for_seed", "mint_test_proof",
    "mint_attacker_proof", "mint_raw_test_proof", "mint_rotated_proof",
})
# Noms génériques des fixtures TEST ONLY : ne comptent qu'avec un contexte
# Ed25519 dans le fichier (sinon faux positif, ex. _sign d'icônes web).
_GENERIC_MINT_DEFS = frozenset({"_sign", "_keypair"})
_ED_CONTEXT_IMPORTS = frozenset({"_scalarmult", "_B", "_encode_point",
                                 "_decode_point", "_L"})
# Constantes de courbe : attrapent une copie renommée (primitives renommées).
_CURVE_LITERALS = frozenset({
    2**255 - 19,  # p
    2**252 + 27742317777372353535851937790883648493,  # L
    15112221349535400772501151409588531511454091681697610402214313260589591611755,  # By
})


@dataclass(frozen=True)
class Declared:
    classification: str
    capabilities: frozenset


# Registre déclaré — état de l'arbre au 2026-12-21 (balayage lecture seule).
# Toute évolution (extraction A1.1, migration/quarantaine levée) doit passer
# par une modification explicite de ce registre, relue comme du code.
REGISTRY: dict[str, Declared] = {
    # Produit : seule copie Ed25519 produit (x=0 mort rattrapé par small-order,
    # voir audit-consent-crypto.md) + mint HMAC d'approbation.
    "yourcut/engines/voice/consent.py": Declared(
        PRODUIT, frozenset({ED25519_COPY, ED25519_MINT, HMAC_MINT})),
    "yourcut/export/publish.py": Declared(PRODUIT, frozenset({HMAC_MINT})),
    "yourcut/mcp/write_path.py": Declared(PRODUIT, frozenset({HMAC_MINT})),
    # Approbation signée P0-3 : copie + signataire clé appareil du geste
    # humain (CLI/GUI via agent_loop.approve) ; le serveur MCP ne fait que
    # vérifier (épingle publique). Voir MCP_MINT_EXCEPTIONS.
    "yourcut/mcp/approval.py": Declared(
        PRODUIT, frozenset({ED25519_COPY, ED25519_MINT})),
    # Prototypes verify-only : aucun mint Ed25519 toléré, même déclaré.
    "yourcut/catalogue/approval_verifier_v2/verifier.py": Declared(
        PROTOTYPE, frozenset({ED25519_COPY})),
    "yourcut/catalogue/ed25519_core_sim/core.py": Declared(
        PROTOTYPE, frozenset({ED25519_COPY})),
    # Prototypes mint HMAC (MAC d'état/snapshot, TOTP) : déclarés, non câblés.
    "yourcut/catalogue/agent_121/security.py": Declared(
        PROTOTYPE, frozenset({HMAC_MINT})),
    "yourcut/catalogue/approval_cas_sim/store.py": Declared(
        PROTOTYPE, frozenset({HMAC_MINT})),
    "yourcut/catalogue/jti_burned_status/store.py": Declared(
        PROTOTYPE, frozenset({HMAC_MINT})),
    "yourcut/catalogue/jti_store_v2/store.py": Declared(
        PROTOTYPE, frozenset({HMAC_MINT})),
    # Apparu pendant cette tâche (autre agent) : signalé par la garde avant
    # déclaration — preuve du fail-closed sur arbre partagé en mouvement.
    "yourcut/catalogue/template_render_sim/job_contract.py": Declared(
        PROTOTYPE, frozenset({HMAC_MINT})),
    # Quarantaine : x=0 mort sans filet strict (v1 = forgery identité QA ;
    # p0_voix = même défaut + signataire). Aucun import hors tests/quarantaine.
    "yourcut/catalogue/approval_verifier/verifier.py": Declared(
        QUARANTAINE, frozenset({ED25519_COPY})),
    "yourcut/catalogue/p0_voix/consentement.py": Declared(
        QUARANTAINE, frozenset({ED25519_COPY, ED25519_MINT, HMAC_MINT})),
}

# Exception G3 exacte et unique (2026-12-21) : ``yourcut/mcp/approval.py``
# contient le signataire Ed25519 de la clé appareil, mais il n'est exercé
# que par le geste humain d'approbation (CLI/GUI, ``agent_loop.approve``) ;
# le serveur MCP ne lit que l'épingle publique et vérifie. L'exception ne
# vaut que si le fichier est déclaré au registre avec exactement ces
# capacités ; tout autre mint sous ``yourcut/mcp/`` échoue, et une
# exception devenue inutile (mint disparu) échoue aussi (stale-exception).
MCP_MINT_EXCEPTIONS: dict[str, str] = {
    "yourcut/mcp/approval.py":
        "signataire clé appareil du geste humain P0-3, serveur MCP "
        "verify-only (épingle publique)",
}

_QUARANTINE_MODULES = frozenset({
    "yourcut.catalogue.approval_verifier",
    "yourcut.catalogue.p0_voix",
})

# Dette connue au 2026-12-21 : 3 prototypes importent encore le vérificateur
# v1 en quarantaine. Exceptions explicites et exactes (jamais un préfixe) :
# tout nouvel importeur échoue, une exception devenue inutile échoue aussi
# (à retirer quand le prototype migre sur v2/core). Rendues dans la sortie,
# jamais silencieuses.
QUARANTINE_IMPORT_EXCEPTIONS: dict[str, str] = {
    "yourcut/catalogue/agent_loop_approval_sim/simulateur.py":
        "prototype antérieur à v2, migration en attente",
    "yourcut/catalogue/approval_chain_sim/chain.py":
        "prototype antérieur à v2, migration en attente",
    "yourcut/catalogue/claim_send_sim/claim.py":
        "prototype antérieur à v2, migration en attente",
}


@dataclass(frozen=True)
class Finding:
    path: str
    classification: str
    capabilities: frozenset


@dataclass(frozen=True)
class Report:
    findings: tuple  # tuple[Finding], triés par chemin
    violations: tuple  # tuple[str], triées, format "CODE chemin détail"
    exceptions: tuple = ()  # exceptions quarantaine actives, rendues telles quelles

    @property
    def ok(self) -> bool:
        return not self.violations

    def render(self) -> str:
        lines = [
            f"{f.path}|{f.classification}|{','.join(sorted(f.capabilities))}"
            for f in self.findings
        ]
        lines += [f"EXCEPTION {e}" for e in self.exceptions]
        lines += [f"VIOLATION {v}" for v in self.violations]
        lines.append(f"RESULT {'OK' if self.ok else 'FAIL'} "
                     f"findings={len(self.findings)} "
                     f"violations={len(self.violations)}")
        return "\n".join(lines) + "\n"

    def render_json(self) -> str:
        payload = {
            "findings": [
                {"path": f.path, "classification": f.classification,
                 "capabilities": sorted(f.capabilities)}
                for f in self.findings
            ],
            "exceptions": list(self.exceptions),
            "ok": self.ok,
            "violations": list(self.violations),
        }
        return json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n"


def _is_test_only(rel: str) -> bool:
    parts = rel.split("/")
    if "tests" in parts[:-1]:
        return True
    # test_*.py / fixtures_test_only.py : test-only seulement sous catalogue/
    # (un test_*.py produit renommé ne doit pas blanchir un mint).
    return (parts[1:2] == ["catalogue"]
            and (parts[-1].startswith("test_")
                 or parts[-1] == "fixtures_test_only.py"))


def _zone_classification(rel: str, declared: Declared | None) -> str:
    if _is_test_only(rel):
        return TEST_ONLY
    if declared is not None and declared.classification == QUARANTAINE:
        return QUARANTAINE
    if rel.split("/")[1:2] == ["catalogue"]:
        return PROTOTYPE
    return PRODUIT


def _curve_constant(node: ast.AST) -> bool:
    """Constante de courbe : littéral connu ou expression 2**255-19 / 2**252+…"""
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value in _CURVE_LITERALS
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Sub, ast.Add)):
        left = node.left
        if (isinstance(left, ast.BinOp) and isinstance(left.op, ast.Pow)
                and isinstance(left.left, ast.Constant) and left.left.value == 2
                and isinstance(left.right, ast.Constant)
                and left.right.value in (252, 255)):
            return True
    return False


def _file_capabilities(tree: ast.AST) -> frozenset:
    caps: set[str] = set()
    hmac_modules: set[str] = set()   # noms locaux du module hmac (alias résolus)
    hmac_funcs: set[str] = set()     # noms locaux de hmac.new/digest importés
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "hmac":
                    hmac_modules.add(alias.asname or "hmac")
        elif (isinstance(node, ast.Assign)
              and isinstance(node.value, ast.Call)
              and isinstance(node.value.func, ast.Name)
              and node.value.func.id == "__import__"
              and node.value.args
              and isinstance(node.value.args[0], ast.Constant)
              and node.value.args[0].value == "hmac"):
            hmac_modules.update(tg.id for tg in node.targets
                                if isinstance(tg, ast.Name))
        elif isinstance(node, ast.ImportFrom) and node.module == "hmac":
            for alias in node.names:
                if alias.name in ("new", "digest"):
                    hmac_funcs.add(alias.asname or alias.name)
    primitives = 0
    curve = False
    generic_mint = False
    ed_context = any(
        isinstance(n, ast.ImportFrom)
        and any(a.name in _ED_CONTEXT_IMPORTS for a in n.names)
        for n in ast.walk(tree))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in _PRIMITIVES:
                primitives += 1
            if node.name in _MINT_DEFS:
                caps.add(ED25519_MINT)
            if node.name in _GENERIC_MINT_DEFS:
                generic_mint = True
        elif isinstance(node, ast.Assign):
            if _curve_constant(node.value):
                curve = True
            if isinstance(node.value, ast.Lambda):
                primitives += sum(
                    1 for tg in node.targets if isinstance(tg, ast.Name)
                    and tg.id in _PRIMITIVES)
            pass
        elif isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr in ("new", "digest")
                    and isinstance(func.value, ast.Name)
                    and func.value.id in hmac_modules):
                caps.add(HMAC_MINT)
            elif isinstance(func, ast.Name) and func.id in hmac_funcs:
                caps.add(HMAC_MINT)
            elif (isinstance(func, ast.Name) and func.id == "getattr"
                    and len(node.args) >= 2
                    and isinstance(node.args[0], ast.Name)
                    and node.args[0].id in hmac_modules
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value in ("new", "digest")):
                caps.add(HMAC_MINT)
    # Copie = au moins 2 primitives définies, ou constante de courbe +
    # au moins 1 primitive (copie partiellement renommée).
    if generic_mint and (ed_context or curve or primitives >= 1):
        caps.add(ED25519_MINT)
    if primitives >= 2 or (curve and primitives >= 1):
        caps.add(ED25519_COPY)
    elif curve and ED25519_MINT in caps:
        caps.add(ED25519_COPY)
    return frozenset(caps)


def _imports_quarantine(tree: ast.AST, rel: str) -> bool:
    """Import (absolu ou relatif résolu) d'un module en quarantaine."""
    package = rel.rsplit("/", 1)[0].replace("/", ".")
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                keep = base[: len(base) - node.level + 1] if node.level > 1 else base
                prefix = ".".join(keep)
                names = [f"{prefix}.{node.module}" if node.module else prefix]
                names += [f"{names[0]}.{a.name}" for a in node.names]
            elif node.module:
                names = [node.module] + [f"{node.module}.{a.name}"
                                          for a in node.names]
        if isinstance(node, ast.Call) and node.args and isinstance(
                node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            func = node.func
            if (isinstance(func, ast.Name) and func.id == "__import__") or (
                    isinstance(func, ast.Attribute)
                    and func.attr == "import_module"):
                names.append(node.args[0].value)
        for name in names:
            if any(name == q or name.startswith(q + ".")
                   for q in _QUARANTINE_MODULES):
                return True
    return False


def scan(root: Path, registry: dict[str, Declared] = REGISTRY) -> Report:
    """Scanne ``root/yourcut/**/*.py`` en lecture seule, compare au registre."""
    root = Path(root)
    base = root / "yourcut"
    findings: list[Finding] = []
    violations: list[str] = []
    exceptions: list[str] = []
    exception_used: set[str] = set()
    mcp_exception_used: set[str] = set()
    seen: set[str] = set()
    paths = sorted(base.rglob("*.py")) if base.is_dir() else []
    if not base.is_dir():
        violations.append(f"missing-scope yourcut/ absent sous {root}")
    for path in paths:
        rel = path.relative_to(root).as_posix()
        if "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            violations.append(f"symlink {rel} lien symbolique dans le périmètre")
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            violations.append(f"unparseable {rel} {type(exc).__name__}")
            continue
        caps = _file_capabilities(tree)
        declared = registry.get(rel)
        classification = _zone_classification(rel, declared)
        if caps:
            findings.append(Finding(rel, classification, caps))
            seen.add(rel)
        # Quarantaine : import interdit hors tests, hors le paquet en
        # quarantaine lui-même, et hors exceptions exactes déclarées.
        in_quarantine_pkg = any(
            rel.startswith(q.replace(".", "/") + "/")
            for q in _QUARANTINE_MODULES)
        if (classification != TEST_ONLY and not in_quarantine_pkg
                and _imports_quarantine(tree, rel)):
            if rel in QUARANTINE_IMPORT_EXCEPTIONS and classification == PROTOTYPE:
                exception_used.add(rel)
                exceptions.append(
                    f"quarantine-import {rel} "
                    f"({QUARANTINE_IMPORT_EXCEPTIONS[rel]})")
            else:
                violations.append(f"quarantine-import {rel} importe un module "
                                  "en quarantaine")
        if classification == TEST_ONLY:
            continue  # mint en tests : inventorié, pas soumis au registre
        if caps and declared is None:
            violations.append(
                f"undeclared {rel} {','.join(sorted(caps))} hors registre")
        if declared is not None:
            if declared.classification != classification:
                violations.append(
                    f"classification {rel} déclaré={declared.classification} "
                    f"zone={classification}")
            if caps != declared.capabilities:
                violations.append(
                    f"capability-drift {rel} "
                    f"déclaré={','.join(sorted(declared.capabilities)) or '-'} "
                    f"trouvé={','.join(sorted(caps)) or '-'}")
        # Règle dure, non déclarable : mint Ed25519 seulement produit /
        # quarantaine / tests. Prototype ou mcp/ => violation même déclaré,
        # sauf l'exception exacte MCP_MINT_EXCEPTIONS déclarée au registre
        # avec exactement les capacités trouvées (rendue, jamais tue).
        if ED25519_MINT in caps and (classification not in (PRODUIT, QUARANTAINE)
                                     or rel.startswith("yourcut/mcp/")):
            if (rel in MCP_MINT_EXCEPTIONS and declared is not None
                    and declared.classification == PRODUIT
                    and declared.capabilities == caps):
                mcp_exception_used.add(rel)
                exceptions.append(
                    f"mcp-mint {rel} ({MCP_MINT_EXCEPTIONS[rel]})")
            else:
                violations.append(
                    f"ed25519-mint-forbidden {rel} "
                    f"classification={classification}")
    for rel in sorted(registry):
        if rel not in seen and not (root / rel).exists():
            violations.append(f"declared-missing {rel} fichier déclaré absent")
    for rel in sorted(MCP_MINT_EXCEPTIONS):
        if rel not in mcp_exception_used and (root / rel).exists():
            violations.append(f"stale-exception {rel} exception mint MCP "
                              "devenue inutile, à retirer")
    for rel in sorted(QUARANTINE_IMPORT_EXCEPTIONS):
        if rel not in exception_used and (root / rel).exists():
            violations.append(f"stale-exception {rel} exception quarantaine "
                              "devenue inutile, à retirer")
    findings.sort(key=lambda f: f.path)
    return Report(tuple(findings), tuple(sorted(set(violations))),
                  tuple(sorted(set(exceptions))))

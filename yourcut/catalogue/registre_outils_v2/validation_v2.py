"""Registre des outils ``yourcut.*`` v2 — logique pure, fail-closed.

Répond à ``qa-plan-corrections-qa-qa-bde.md`` §2 (statuts sans invariants,
alias en double mécanisme, ``propose_hors_v2`` illimité, registre vide qui
passe) et §4 (discriminants invoqués mais non tenus), sur la base du
prototype v1 (``registre_outils/validation.py``, noms/verbes/plafond 120)
et du prototype alias (``alias_outils/resolution.py``, mécanisme unique).

Aucun enregistrement MCP, aucune E/S, aucun commit : ce module valide des
entrées en mémoire et rend des verdicts. Il ne gèle ni un nom, ni un
scénario de plafond (70/72/82 rapportés, jamais choisis ici : décision
Nlox P1-9/P1-10), ni une décision d'enregistrement.

Invariants statut x palier x registered x enveloppe (rejetés, pas
avertis) — table unique ``STATUS_INVARIANTS`` :

===========  ============  ==========  ===========  ======================
statut       palier        registered  enveloppe    champs en plus
===========  ============  ==========  ===========  ======================
branche      v2|maturite   True        non vide     —
canonique_v2 v2            False       non vide     justification
canonique_   maturite      False       non vide     justification
  maturite
propose_     hors          False       None         justification,
  hors_v2                                            echeance_revue
deprecie     hors          True|False  None         remplacant (existant)
===========  ============  ==========  ===========  ======================

``alias`` et ``ui_only`` ne sont **pas** des statuts d'entrée : l'alias
vit uniquement dans la table séparée du prototype alias (mécanisme
unique, cible canonique directe, jamais exposé au MCP) ; ``ui_only``
est le littéral de la matrice, pas une ligne de registre. Les deux sont
rejetés ``unknown_status`` avec suggestion. Tout statut inconnu idem :
le comptage ne peut plus être choisi en inventant une étiquette.

Champs obligatoires sans défaut (``missing_field``) : ``name``,
``status``, ``palier``, ``enveloppe``, ``proprietaire``, ``registered``
(bool strict, ``0``/``"true"`` refusés). Une entrée chaîne nue est
refusée : pas de statut implicite.

Comptages : plafond dur 120 = branche + canonique_v2 +
canonique_maturite + deprecie registered. Compteur V2 = branche
palier v2 + canonique_v2, rapporté contre les trois scénarios
70/72/82 (``scenario_report``) ; un scénario n'est contraignant que si
l'appelant le passe explicitement (``scenario=``), ce prototype n'en
retient aucun.

``propose_hors_v2`` expire : ``echeance_revue`` (date ISO) obligatoire,
``aujourd_hui`` explicite obligatoire dès qu'un propose est présent
(logique pure, pas d'horloge cachée), échéance passée =
``propose_expired`` (erreur, pas avertissement), échéance à plus de
``MAX_PROPOSE_HORIZON_DAYS`` = ``propose_deadline_too_far`` (revue au
moins semestrielle ; borne de prototype, à confirmer au gel).

Registre vide/absent/illisible = ``empty_registry`` partout, y compris
pour une référence ``ui_only`` : le contrôle ne peut pas être vert sur
un registre fantôme (QA §2.5).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, timedelta

from yourcut.catalogue.alias_outils.resolution import AliasTable
from yourcut.catalogue.registre_outils.validation import (
    MAX_TOOLS, REQUIRED_DISCRIMINANTS, Issue, normalize_name,
    validate_tool_name,
)

__all__ = [
    "STATUSES", "PALIERS", "STATUS_INVARIANTS", "SCENARIO_CEILINGS",
    "MAX_PROPOSE_HORIZON_DAYS", "REQUIRED_DISCRIMINANTS_V2",
    "RENAMED_DISCRIMINANTS", "FORBIDDEN_DISCRIMINANT_VALUES",
    "B_VALIDATED_NAMES", "B_REJECTED_NAMES",
    "RegistryV2Result", "ReferenceV2Result", "CallV2Result",
    "validate_registry_v2", "validate_reference_v2", "validate_call_v2",
    "validate_b_names", "mcp_exposed_names",
]

STATUSES = frozenset({
    "branche", "canonique_v2", "canonique_maturite",
    "propose_hors_v2", "deprecie",
})
PALIERS = frozenset({"v2", "maturite", "hors"})

# statut -> (paliers admis, registered admis, enveloppe: "required"|"none")
STATUS_INVARIANTS = {
    "branche": (frozenset({"v2", "maturite"}), frozenset({True}), "required"),
    "canonique_v2": (frozenset({"v2"}), frozenset({False}), "required"),
    "canonique_maturite": (frozenset({"maturite"}), frozenset({False}),
                           "required"),
    "propose_hors_v2": (frozenset({"hors"}), frozenset({False}), "none"),
    "deprecie": (frozenset({"hors"}), frozenset({True, False}), "none"),
}

_STATUS_SUGGESTIONS = {
    "alias": "mécanisme unique : table d'alias séparée "
             "(alias_outils), jamais une entrée de registre",
    "ui_only": "littéral ui_only dans la matrice, pas une ligne de registre",
    "canonique": "préciser canonique_v2 ou canonique_maturite",
}

# Scénarios de plafond V2 rapportés, aucun retenu (décision Nlox).
# Note d'exactitude : plan-gel-noms-outils.md §5 annonce 70/72/85
# (72 + 13 collaboration), le plan corrigé/QA parlent de 69/70/82.
# 82 != 72 + 13 : l'écart est signalé dans docs/catalogue/
# registre-outils-v2.md, pas tranché ici.
SCENARIO_CEILINGS = (70, 72, 82)

MAX_PROPOSE_HORIZON_DAYS = 180

REQUIRED_FIELDS = ("name", "status", "palier", "enveloppe",
                   "proprietaire", "registered")
# Toute autre clé est refusée : une typo (echeance_revues) ne doit pas
# faire disparaître un champ obligatoire en silence.
ALLOWED_ENTRY_FIELDS = frozenset(REQUIRED_FIELDS) | {
    "justification", "echeance_revue", "remplacant", "effect"}

# --- Discriminants v2 (QA §4) -------------------------------------------------
# Base v1, moins template_apply(kind=…) remplacé, plus les trois lots
# nommés par la QA. Valeurs fermées quand un plan les fixe ; sinon
# présence obligatoire d'une chaîne non vide.
REQUIRED_DISCRIMINANTS_V2 = {
    **{k: dict(v) for k, v in REQUIRED_DISCRIMINANTS.items()
       if k != "template_apply"},
    # 453 : asset_import(kind=lut) — sans kind, la frontière fichier
    # renforcée ne distingue pas une LUT d'une vidéo. Énumération de
    # prototype, à confirmer par le propriétaire de l'import.
    "asset_import": {"kind": ("video", "audio", "image", "lut",
                              "subtitle", "font")},
    # D : template_kind (catégorie réelle), pas kind. Catégories non
    # gelées ici (D les énumère) ; seules les valeurs suspendues sont
    # refusées ci-dessous.
    "template_apply": {"template_kind": None},
    # 475 : le discriminant chroma ne doit pas se perdre dans le
    # renommage color_chroma_denoise -> color_denoise_update.
    "color_denoise_update": {"kind": ("chroma", "luma")},
}
# Ancien nom de discriminant -> nouveau : présence de l'ancien = erreur
# nommée, pas un discriminant manquant mystérieux.
RENAMED_DISCRIMINANTS = {"template_apply": {"kind": "template_kind"}}
# Valeurs suspendues : absorption genre/workflow/broadcast non prouvée
# (aucun template réel ne les porte), genre_profile_* en propose_hors_v2.
FORBIDDEN_DISCRIMINANT_VALUES = {
    "template_apply": {"template_kind": ("genre", "workflow", "broadcast")},
}

# --- Noms B validés (QA §1 : remplacements vérifiés ok, is_new=True) ----------
B_VALIDATED_NAMES = {
    "color_skin_probe": "read",        # 447, ex color_skin_detect
    "color_denoise_update": "write",   # 475, ex color_chroma_denoise
    "color_sample_probe": "read",      # 444, alternative pipette
    "color_node_update": "write",      # 450, ex pluriel
    "color_layer_update": "write",     # 451, ex pluriel
    "color_skin_update": "write",      # 446, repli écrit d'avance
    "lut_list": "read",                # 453, champ secondaire
    "lut_remove": "destructive",       # 453, propose_hors_v2
    "lut_export": "write",             # 453, propose_hors_v2
    "color_scope_list": "read",        # gel B n°1, ex scope_read
    "lut_diff_get": "read",            # gel B n°2, ex lut_compare
    "color_match_apply": "write",      # gel B n°3, ex color_match_shots
    "lut_apply": "write",              # B conforme inchangé
}
B_REJECTED_NAMES = (
    "color_skin_detect", "color_chroma_denoise", "color_pick",
    "scope_read", "lut_compare", "color_match_shots",
    "publish_metrics_get",  # pluriel : publish_metric_get (gel §3)
)


@dataclass
class RegistryV2Result:
    ok: bool = False
    errors: tuple = ()
    warnings: tuple = ()
    counts: dict = field(default_factory=dict)      # statut -> nombre
    plafond_count: int = 0                          # contre MAX_TOOLS
    v2_count: int = 0                               # contre scénarios
    scenario_report: dict = field(default_factory=dict)
    mcp_names: tuple = ()          # branche + deprecie registered, triés
    entries_by_name: dict = field(default_factory=dict)

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)


@dataclass
class ReferenceV2Result:
    value: object = None
    ok: bool = False
    kind: str = ""        # ui_only | alias | branche | canonique_* | propose…
    canonical_name: str = ""
    arguments: dict = field(default_factory=dict)
    errors: tuple = ()
    warnings: tuple = ()

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)


@dataclass
class CallV2Result:
    name: object = None
    normalized: str = ""
    ok: bool = False
    errors: tuple = ()
    warnings: tuple = ()

    @property
    def codes(self):
        return tuple(i.code for i in self.errors)


def _parse_date(value):
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def _entry_issues(entry, aujourd_hui):
    """Invariants d'une entrée dict ; rend (issues, nom_nu_ou_None)."""
    errors = []
    name = entry.get("name")
    bare = normalize_name(name) if isinstance(name, str) else ""
    label = bare or repr(name)
    for f in sorted(set(entry) - ALLOWED_ENTRY_FIELDS):
        errors.append(Issue(
            "unknown_field",
            f"'{label}' : champ inconnu '{f}' refusé (typo probable, "
            "fail-closed)"))
    for f in REQUIRED_FIELDS:
        if f not in entry:
            errors.append(Issue(
                "missing_field",
                f"'{label}' : champ obligatoire '{f}' absent "
                "(aucun défaut, fail-closed)"))
    status = entry.get("status")
    if "status" in entry and status not in STATUSES:
        errors.append(Issue(
            "unknown_status",
            f"'{label}' : statut {status!r} hors énumération fermée "
            f"{sorted(STATUSES)}",
            _STATUS_SUGGESTIONS.get(status, "choisir un statut fermé")))
        return errors, bare or None
    palier = entry.get("palier")
    if "palier" in entry and palier not in PALIERS:
        errors.append(Issue(
            "unknown_palier",
            f"'{label}' : palier {palier!r} hors {sorted(PALIERS)}"))
    registered = entry.get("registered")
    if "registered" in entry and not isinstance(registered, bool):
        errors.append(Issue(
            "invalid_registered",
            f"'{label}' : registered doit être un bool, reçu "
            f"{registered!r}"))
    proprietaire = entry.get("proprietaire")
    if "proprietaire" in entry and not (
            isinstance(proprietaire, str) and proprietaire.strip()):
        errors.append(Issue(
            "missing_proprietaire",
            f"'{label}' : proprietaire non vide obligatoire"))
    if status in STATUSES:
        paliers, registereds, enveloppe_rule = STATUS_INVARIANTS[status]
        if palier in PALIERS and palier not in paliers:
            errors.append(Issue(
                "invariant_palier",
                f"'{label}' : statut {status} exige palier "
                f"{'|'.join(sorted(paliers))}, reçu {palier!r}"))
        if isinstance(registered, bool) and registered not in registereds:
            errors.append(Issue(
                "invariant_registered",
                f"'{label}' : statut {status} exige registered="
                f"{'|'.join(str(r).lower() for r in sorted(registereds))}, "
                f"reçu {registered} ; le statut fait foi, pas le booléen "
                "seul — corriger l'un des deux, jamais compter les deux"))
        if "enveloppe" in entry:
            enveloppe = entry["enveloppe"]
            if enveloppe_rule == "required" and not (
                    isinstance(enveloppe, str) and enveloppe.strip()):
                errors.append(Issue(
                    "invariant_enveloppe",
                    f"'{label}' : statut {status} exige une enveloppe "
                    "non vide (budget par domaine)"))
            if enveloppe_rule == "none" and enveloppe is not None:
                errors.append(Issue(
                    "invariant_enveloppe",
                    f"'{label}' : statut {status} hors enveloppe, "
                    f"enveloppe doit valoir None, reçu {enveloppe!r}"))
        if status in ("canonique_v2", "canonique_maturite",
                      "propose_hors_v2"):
            if not str(entry.get("justification") or "").strip():
                errors.append(Issue(
                    "missing_justification",
                    f"'{label}' : justification obligatoire (pourquoi un "
                    "argument d'un outil existant ne suffit pas)"))
        if status == "propose_hors_v2":
            errors += _propose_expiry_issues(label, entry, aujourd_hui)
        if status == "deprecie" and not str(
                entry.get("remplacant") or "").strip():
            errors.append(Issue(
                "missing_remplacant",
                f"'{label}' : deprecie exige remplacant (nom canonique "
                "à suggérer, jamais une citation ai_tool directe)"))
    return errors, bare or None


def _propose_expiry_issues(label, entry, aujourd_hui):
    errors = []
    raw = entry.get("echeance_revue")
    if raw is None:
        return [Issue(
            "missing_echeance_revue",
            f"'{label}' : propose_hors_v2 sans echeance_revue = parking "
            "illimité hors plafond, refusé")]
    echeance = _parse_date(raw)
    if echeance is None:
        return [Issue(
            "invalid_echeance_revue",
            f"'{label}' : echeance_revue {raw!r} illisible "
            "(date ISO AAAA-MM-JJ attendue)")]
    if aujourd_hui is None:
        return [Issue(
            "expiration_unverifiable",
            f"'{label}' : aujourd_hui explicite obligatoire pour "
            "vérifier l'expiration (logique pure, pas d'horloge cachée)")]
    if echeance < aujourd_hui:
        errors.append(Issue(
            "propose_expired",
            f"'{label}' : propose_hors_v2 expiré le {echeance} "
            f"(aujourd'hui {aujourd_hui}) : promouvoir en canonique_*, "
            "renouveler avec justification, ou retirer — jamais cité "
            "en l'état"))
    elif echeance > aujourd_hui + timedelta(days=MAX_PROPOSE_HORIZON_DAYS):
        errors.append(Issue(
            "propose_deadline_too_far",
            f"'{label}' : echeance_revue {echeance} à plus de "
            f"{MAX_PROPOSE_HORIZON_DAYS} jours : revue au moins "
            "semestrielle, sinon c'est un canonique déguisé hors plafond"))
    return errors


def validate_registry_v2(entries, aliases=(), aujourd_hui=None,
                         scenario=None):
    """Valide un registre v2 entier. Ne lève jamais sur entrée illisible.

    ``entries`` : liste de dicts (champs obligatoires, aucun défaut).
    ``aliases`` : lignes de la table d'alias séparée (mécanisme unique,
    voir ``alias_outils``) ; cible = entrée branche/canonique_* du
    registre, jamais propose/deprecie, jamais exposé au MCP.
    ``aujourd_hui`` : date explicite, obligatoire si un propose_hors_v2
    est présent. ``scenario`` : None (rapport seul, décision non gelée)
    ou 70/72/82 (plafond V2 contraignant pour cet appel).
    """
    errors, warnings = [], []
    if scenario is not None and scenario not in SCENARIO_CEILINGS:
        errors.append(Issue(
            "unknown_scenario",
            f"scénario {scenario!r} hors {SCENARIO_CEILINGS} : aucun "
            "plafond inventé, décision Nlox non gelée par ce prototype"))
    if aujourd_hui is not None and _parse_date(aujourd_hui) is None:
        errors.append(Issue(
            "invalid_aujourd_hui",
            f"aujourd_hui {aujourd_hui!r} illisible (date ISO attendue)"))
    aujourd_hui = _parse_date(aujourd_hui) if aujourd_hui is not None \
        else None
    if not isinstance(entries, (list, tuple)) or not entries:
        errors.append(Issue(
            "empty_registry",
            "registre absent, vide ou illisible : contrôle fermé "
            "(fail-closed), jamais vert sur un registre fantôme"))
        return RegistryV2Result(errors=tuple(errors),
                                scenario_report=_scenario_report(0))

    parsed, seen = [], []
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append(Issue(
                "invalid_entry",
                f"entrée illisible {entry!r} : dict à champs "
                "obligatoires exigé, aucun statut implicite"))
            continue
        entry_errors, bare = _entry_issues(entry, aujourd_hui)
        errors += entry_errors
        status = entry.get("status")
        is_new = status in ("canonique_v2", "canonique_maturite",
                            "propose_hors_v2")
        result = validate_tool_name(entry.get("name"), existing=seen,
                                    is_new=is_new)
        if bare:
            seen.append(bare)
        errors += list(result.errors)
        warnings += list(result.warnings)
        declared = entry.get("effect")
        if declared and result.effect and declared != result.effect:
            errors.append(Issue(
                "effect_mismatch",
                f"'{bare}' : effet déclaré {declared!r} != effet déduit "
                f"du verbe {result.effect!r}"))
        if bare:
            parsed.append((bare, entry))  # doublon: duplicate_exact v1

    by_name = {}
    for bare, entry in parsed:
        by_name.setdefault(bare, entry)

    # remplacant d'un deprecie : doit exister et ne pas être lui-même
    # deprecie/propose (suggestion utilisable, pas une chaîne morte).
    for bare, entry in parsed:
        if entry.get("status") == "deprecie":
            target = normalize_name(entry.get("remplacant") or "")
            target_entry = by_name.get(target)
            if target and (target_entry is None or target_entry.get(
                    "status") not in ("branche", "canonique_v2",
                                      "canonique_maturite")):
                errors.append(Issue(
                    "remplacant_unknown",
                    f"'{bare}' : remplacant '{target}' absent du "
                    "registre ou non canonique/branche"))

    counts = {s: 0 for s in sorted(STATUSES)}
    plafond_count = v2_count = 0
    mcp_names = []
    for bare, entry in parsed:
        status = entry.get("status")
        if status not in STATUSES:
            continue
        counts[status] += 1
        if status in ("branche", "canonique_v2", "canonique_maturite") \
                or (status == "deprecie"
                    and entry.get("registered") is True):
            plafond_count += 1
        if status == "canonique_v2" or (
                status == "branche" and entry.get("palier") == "v2"):
            v2_count += 1
        if status == "branche" or (
                status == "deprecie"
                and entry.get("registered") is True):
            mcp_names.append(bare)
    if plafond_count > MAX_TOOLS:
        errors.append(Issue(
            "budget_exceeded",
            f"{plafond_count} outils comptés au plafond dur "
            f"{MAX_TOOLS} : fusion ou retrait dans la même proposition"))
    if scenario in SCENARIO_CEILINGS and v2_count > scenario:
        errors.append(Issue(
            "budget_scenario_exceeded",
            f"{v2_count} outils V2 > scénario {scenario} "
            f"(scénarios rapportés {SCENARIO_CEILINGS}, aucun gelé ici)"))

    # Alias : mécanisme unique, table séparée du prototype alias.
    canonical_targets = tuple(
        bare for bare, e in parsed
        if e.get("status") in ("branche", "canonique_v2",
                               "canonique_maturite"))
    if aliases:
        table = AliasTable(aliases, canonical_names=canonical_targets)
        for issue in table.errors:
            errors.append(Issue(issue.code, issue.message,
                                issue.suggestion))
        for issue in table.warnings:
            warnings.append(Issue(issue.code, issue.message,
                                  issue.suggestion))

    return RegistryV2Result(
        ok=not errors, errors=tuple(errors), warnings=tuple(warnings),
        counts=counts, plafond_count=plafond_count, v2_count=v2_count,
        scenario_report=_scenario_report(v2_count),
        mcp_names=tuple(sorted(set(mcp_names))),
        entries_by_name=by_name)


def _scenario_report(v2_count):
    return {s: {"ceiling": s, "v2_count": v2_count,
                "headroom": s - v2_count, "within": v2_count <= s}
            for s in SCENARIO_CEILINGS}


def mcp_exposed_names(entries):
    """Noms exposables au MCP : branche + deprecie encore registered.

    Jamais un canonique non branché, jamais un propose, jamais un alias
    (l'alias n'est pas une entrée). Entrées illisibles ignorées ici :
    ``validate_registry_v2`` est le contrôle qui les rejette."""
    names = []
    for entry in entries or ():
        if not isinstance(entry, dict):
            continue
        bare = normalize_name(entry.get("name") or "")
        if not bare:
            continue
        if entry.get("status") == "branche" and \
                entry.get("registered") is True:
            names.append(bare)
        elif entry.get("status") == "deprecie" and \
                entry.get("registered") is True:
            names.append(bare)
    return tuple(sorted(set(names)))


def validate_reference_v2(value, entries, aliases=(), arguments=None,
                          aujourd_hui=None):
    """Champ ``ai_tool`` contre un registre v2 : fail-closed partout.

    Registre vide/invalide = refus même pour ``ui_only``. ``deprecie``
    cité = refus avec remplacant. ``propose_hors_v2`` cité = admis
    seulement non expiré (``aujourd_hui`` explicite). Alias = résolu par
    la table unique, arguments imposés fusionnés, jamais exposé."""
    registry = validate_registry_v2(entries, aliases=aliases,
                                    aujourd_hui=aujourd_hui)
    if not registry.ok:
        return ReferenceV2Result(
            value=value, errors=(Issue(
                "registry_invalid",
                "registre vide ou invalide : aucune référence ne passe, "
                "ui_only compris (fail-closed)",
                "; ".join(sorted(set(registry.codes)))[:200]),))
    if value == "ui_only":
        return ReferenceV2Result(value=value, ok=True, kind="ui_only")
    bare = normalize_name(value) if isinstance(value, str) else ""
    entry = registry.entries_by_name.get(bare)
    if entry is not None:
        status = entry["status"]
        if status == "deprecie":
            return ReferenceV2Result(
                value=value, kind=status, canonical_name=bare,
                errors=(Issue(
                    "deprecated_tool",
                    f"'{bare}' est deprecie : ne pas le citer",
                    f"utiliser {entry.get('remplacant')}"),))
        return ReferenceV2Result(
            value=value, ok=True, kind=status, canonical_name=bare,
            arguments=copy.deepcopy(arguments or {}))
    if aliases:
        canonical_targets = tuple(
            n for n, e in registry.entries_by_name.items()
            if e.get("status") in ("branche", "canonique_v2",
                                   "canonique_maturite"))
        table = AliasTable(aliases, canonical_names=canonical_targets)
        resolved = table.resolve(value, arguments or {})
        if resolved.ok:
            return ReferenceV2Result(
                value=value, ok=True, kind="alias",
                canonical_name=resolved.canonical_name,
                arguments=resolved.arguments,
                warnings=tuple(Issue(w.code, w.message, w.suggestion)
                               for w in resolved.warnings))
        if resolved.is_alias:
            return ReferenceV2Result(
                value=value, kind="alias",
                canonical_name=resolved.canonical_name,
                errors=tuple(Issue(e.code, e.message, e.suggestion)
                             for e in resolved.errors))
    return ReferenceV2Result(
        value=value, errors=(Issue(
            "unknown_tool",
            f"'{value}' absent du registre v2 et de la table d'alias : "
            "aucun outil nouveau n'est créé par citation",
            "ajouter une entrée au registre avec justification, "
            "un alias déclaré, ou ui_only"),))


def validate_call_v2(name, arguments=None):
    """Appel : nom v1 + discriminants v2 (QA §4).

    ``asset_import`` sans ``kind``, ``template_apply`` avec l'ancien
    ``kind`` ou ``template_kind=genre``, ``color_denoise_update`` sans
    ``kind=chroma|luma`` : refusés nommément. La suggestion v1
    ``template_apply(kind=genre, …)`` des segments-valeurs genre est
    réécrite : l'absorption genre est suspendue."""
    result = validate_tool_name(name)
    errors = []
    for issue in result.errors:
        suggestion = issue.suggestion
        if "template_apply(kind=genre" in suggestion:
            suggestion = ("absorption genre suspendue : genre_profile_* "
                          "en propose_hors_v2 jusqu'à templates genre "
                          "prouvés, pas un kind=genre sur template_apply")
        errors.append(Issue(issue.code, issue.message, suggestion))
    warnings = list(result.warnings)
    bare = result.normalized
    if not errors:
        args = arguments if isinstance(arguments, dict) else {}
        for old, new in RENAMED_DISCRIMINANTS.get(bare, {}).items():
            if old in args:
                errors.append(Issue(
                    "discriminant_renamed",
                    f"'{bare}' : discriminant '{old}' renommé '{new}' "
                    "(catégorie réelle du template, pas kind)",
                    f"utiliser {new}=…"))
        for key, allowed in REQUIRED_DISCRIMINANTS_V2.get(bare, {}).items():
            value = args.get(key)
            if value is None or value == "":
                errors.append(Issue(
                    "missing_discriminant",
                    f"'{bare}' exige l'argument discriminant '{key}'",
                    f"{key} ∈ {'|'.join(allowed)}" if allowed
                    else f"fournir {key}"))
            elif allowed and value not in allowed:
                errors.append(Issue(
                    "invalid_discriminant",
                    f"{key}={value!r} hors énumération "
                    f"{'|'.join(allowed)} pour {bare}"))
            elif value in FORBIDDEN_DISCRIMINANT_VALUES.get(
                    bare, {}).get(key, ()):
                errors.append(Issue(
                    "invalid_discriminant",
                    f"{key}={value!r} suspendu pour {bare} : aucun "
                    "template réel ne le porte, absorption non prouvée",
                    "propose_hors_v2 jusqu'à preuve, pas un appel"))
    return CallV2Result(name=name, normalized=bare, ok=not errors,
                        errors=tuple(errors), warnings=tuple(warnings))


def validate_b_names():
    """Verdicts des noms B : validés (effet attendu) et rejetés.

    Rend ``{nom: ValidationResult v1}`` ; les tests figent les effets,
    ce prototype ne gèle pas les noms (gel = approbation P0-7)."""
    results = {}
    for name in list(B_VALIDATED_NAMES) + list(B_REJECTED_NAMES):
        results[name] = validate_tool_name(name, is_new=True)
    return results

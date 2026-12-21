"""Résolution pure du champ ``ai_tool`` de la matrice 1320 — version v2.

Différence avec le prototype v1 (``resolution_matrice/``) : l'entrée
n'est plus une liste de noms canoniques, mais des **entrées de registre
v2** (statut, palier, ``registered``, enveloppe, propriétaire…) jugées
par les invariants de ``registre_outils_v2``. Chaque ligne est classée,
sans E/S ni enregistrement, dans exactement une catégorie :

- ``registre`` : nom présent au registre, statut
  ``branche``/``canonique_v2``/``canonique_maturite``/``propose_hors_v2``
  (le statut cible est porté par la ligne : citer un canonique non
  branché ou un propose spéculatif n'est pas citer un outil MCP) ;
- ``alias`` : ancien nom de la table séparée (mécanisme unique), résolu
  vers une cible ``branche``/``canonique_*`` + arguments imposés, jamais
  exposé au MCP ;
- ``ui_only`` : la valeur exacte ``ui_only``, aucun outil IA ;
- ``refuse`` : texte libre, forme illisible, inconnu bien formé
  (``unknown_tool``, aucun outil créé), ``deprecie`` cité
  (``deprecated_tool`` + remplaçant), alias incomplet/en conflit,
  discriminant v2 absent ou invalide, ligne illisible, id dupliqué.

Fail-closed v2 (registre-outils-v2.md §5) : le registre est validé
**une seule fois** pour toute la matrice ; s'il est vide, invalide
(invariant, statut inconnu, propose expiré, alias vers propose/ombre…)
ou si un scénario de plafond explicitement passé est dépassé/inconnu,
**toutes** les lignes sont refusées ``registry_invalid``, ``ui_only``
compris — le contrôle ne peut pas être vert, même partiellement, sur
un registre fantôme. Les codes du registre restent dans
``erreurs_globales`` et le rapport de scénarios reste lisible pour
l'audit. C'est plus strict que la v1 (lignes saines classées malgré
une table incohérente) : assumé, voir la doc du prototype.

Scénarios de plafond V2 rapportés : **70, 72, 82, 85**, aucun gelé.
70/72/85 viennent de ``plan-gel-noms-outils.md`` §5 (70 = E strict,
72 = +2 système/intégration, 85 = 72 + 13 collaboration si P1-9) ;
82 vient du plan corrigé/QA repris par ``registre_outils_v2``
(70/72/82). L'écart 82 ≠ 72 + 13 n'est pas tranché ici : les quatre
chiffres sont rapportés avec leur source, et un scénario ne devient
contraignant que passé explicitement (``scenario=``), pour cet appel
seulement. Contrairement à ``registre_outils_v2`` qui rejette 85 en
scénario explicite, cette couche l'accepte comme scénario explicite
non gelé, puisque le plan de gel l'annonce — sans le déclarer acquis.

Discriminants : un appel direct (arguments fournis, même ``{}``) et
tout alias résolu (arguments imposés + appel fusionnés) sont jugés par
``validate_call_v2`` (``asset_import(kind=…)``,
``template_apply(template_kind=…)``, ``color_denoise_update(kind=…)``).
Sans arguments, une citation directe reste une référence de matrice
(``qa_check`` passe) ; un alias, lui, doit satisfaire son discriminant
par ses imposés ou l'appel, sinon ``alias_incomplet``.

Prototype de logique pure : aucun branchement ``build_matrix.py``,
aucun enregistrement MCP, aucun JSON lu ou écrit, aucun commit.
L'appelant fournit lignes et entrées déjà lues.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from dataclasses import dataclass, field

from yourcut.catalogue.alias_outils.resolution import (
    AliasEntry, AliasTable, normalize_alias_name,
)
from yourcut.catalogue.registre_outils.validation import (
    fingerprint, normalize_name, validate_tool_name,
)
from yourcut.catalogue.registre_outils_v2.validation_v2 import (
    STATUSES, validate_call_v2, validate_registry_v2,
)

__all__ = [
    "CATEGORIES", "SCENARIOS_V2", "SCENARIO_SOURCES", "CompteursV2",
    "IssueV2", "LigneResolueV2", "RapportResolutionV2",
    "resolve_ai_tool_v2", "resolve_matrice_v2", "scenario_report_v2",
]

CATEGORIES = ("registre", "alias", "ui_only", "refuse")
UI_ONLY = "ui_only"
# Statuts citables directement ; deprecie est refusé, alias/ui_only ne
# sont pas des statuts d'entrée (invariants v2).
STATUTS_CITABLES = ("branche", "canonique_v2", "canonique_maturite",
                    "propose_hors_v2")
# Cibles d'alias admises (durcissement v2) : jamais propose/deprecie.
STATUTS_CIBLE_ALIAS = ("branche", "canonique_v2", "canonique_maturite")

SCENARIOS_V2 = (70, 72, 82, 85)
SCENARIO_SOURCES = {
    70: "plan-gel §5 : E strict, sans les 2 outils système/intégration",
    72: "plan-gel §5 : 70 + system_capability_list + "
        "integration_account_list",
    82: "plan corrigé/QA via registre_outils_v2 (écart avec 85 non "
        "tranché : 82 != 72 + 13)",
    85: "plan-gel §5 : 72 + 13 collaboration, seulement si P1-9 "
        "branche le groupe opt-in",
}

_FORME_RE = re.compile(r"^(yourcut\.)?[a-z][a-z0-9]*([_.][a-z0-9]+)*$")
_TEXTE_LIBRE_RE = re.compile(r"[\s/()+=\[\],;:'\"<>|&*?#@!~`$%^\\]|[^\x00-\x7f]|[A-Z]")


@dataclass(frozen=True)
class IssueV2:
    code: str
    message: str
    suggestion: str = ""


@dataclass(frozen=True)
class LigneResolueV2:
    """Verdict d'une ligne. ``arguments`` n'est rempli que si la ligne
    n'est pas refusée ; ``statut`` est le statut v2 de la cible
    (registre/alias) ou du nom refusé (deprecie), ``""`` sinon."""
    index: int
    identifiant: object = None
    ai_tool: object = None           # valeur brute, telle que fournie
    categorie: str = "refuse"
    canonique: str = ""
    alias: str = ""
    statut: str = ""
    arguments: dict = field(default_factory=dict)
    arguments_imposes: dict = field(default_factory=dict)
    erreurs: tuple = ()              # IssueV2
    avertissements: tuple = ()

    @property
    def ok(self):
        return self.categorie != "refuse" and not self.erreurs

    @property
    def codes(self):
        return tuple(i.code for i in self.erreurs)

    def vers_dict(self):
        return {
            "index": self.index,
            "id": self.identifiant,
            "ai_tool": self.ai_tool if isinstance(self.ai_tool, str)
                       else repr(self.ai_tool),
            "categorie": self.categorie,
            "canonique": self.canonique,
            "alias": self.alias,
            "statut": self.statut,
            "arguments": copy.deepcopy(self.arguments),
            "arguments_imposes": copy.deepcopy(self.arguments_imposes),
            "erreurs": [{"code": i.code, "message": i.message,
                         "suggestion": i.suggestion} for i in self.erreurs],
            "avertissements": [i.code for i in self.avertissements],
        }


@dataclass(frozen=True)
class CompteursV2:
    """Catégories = lignes (somme = ``total``) ; codes = problèmes.
    ``par_statut`` compte les citations par statut cible (lignes
    registre/alias résolues + refus deprecie) : somme <= total.
    ``inconnus`` = nom inconnu normalisé (préfixe retiré) -> lignes."""
    total: int = 0
    par_categorie: dict = field(default_factory=dict)
    par_statut: dict = field(default_factory=dict)
    erreurs_par_code: dict = field(default_factory=dict)
    avertissements_par_code: dict = field(default_factory=dict)
    par_canonique: dict = field(default_factory=dict)
    ai_tool_distincts: int = 0
    alias_distincts: int = 0
    inconnus_distincts: int = 0
    inconnus: dict = field(default_factory=dict)
    ids_doublons: int = 0

    def vers_dict(self):
        return {
            "total": self.total,
            "par_categorie": dict(self.par_categorie),
            "par_statut": dict(self.par_statut),
            "erreurs_par_code": dict(self.erreurs_par_code),
            "avertissements_par_code": dict(self.avertissements_par_code),
            "par_canonique": dict(self.par_canonique),
            "ai_tool_distincts": self.ai_tool_distincts,
            "alias_distincts": self.alias_distincts,
            "inconnus_distincts": self.inconnus_distincts,
            "inconnus": dict(self.inconnus),
            "ids_doublons": self.ids_doublons,
        }


@dataclass(frozen=True)
class RapportResolutionV2:
    lignes: tuple = ()
    compteurs: CompteursV2 = field(default_factory=CompteursV2)
    erreurs_globales: tuple = ()        # registre/scénario : bloquantes
    avertissements_globaux: tuple = ()  # registre (legacy, alias incomplet…)
    registre_counts: dict = field(default_factory=dict)  # statut -> entrées
    plafond_count: int = 0              # contre le plafond dur 120
    v2_count: int = 0                   # contre les scénarios
    scenario_report: dict = field(default_factory=dict)
    mcp_names: tuple = ()   # branche + deprecie registered, jamais alias

    @property
    def ok(self):
        """Fail-closed : erreur globale ou refus = rapport non valide."""
        return not self.erreurs_globales and all(
            l.ok for l in self.lignes)

    def lignes_par_categorie(self, categorie):
        return tuple(l for l in self.lignes if l.categorie == categorie)

    def resume(self):
        return {
            "ok": self.ok,
            "compteurs": self.compteurs.vers_dict(),
            "registre_counts": dict(self.registre_counts),
            "plafond_count": self.plafond_count,
            "v2_count": self.v2_count,
            "scenario_report": {
                s: dict(r) for s, r in self.scenario_report.items()},
            "mcp_names": list(self.mcp_names),
            "erreurs_globales": [
                {"code": i.code, "message": i.message}
                for i in self.erreurs_globales],
            "avertissements_globaux": [
                i.code for i in self.avertissements_globaux],
        }


def scenario_report_v2(v2_count):
    """Les quatre scénarios rapportés, aucun retenu (décision Nlox)."""
    return {s: {"ceiling": s, "v2_count": v2_count,
                "headroom": s - v2_count, "within": v2_count <= s,
                "source": SCENARIO_SOURCES[s], "gele": False}
            for s in SCENARIOS_V2}


def _issue(code, message, suggestion=""):
    return IssueV2(code, message, suggestion)


def _refus(index, identifiant, brut, erreurs, canonique="", alias="",
           statut="", imposes=None):
    return LigneResolueV2(
        index=index, identifiant=identifiant, ai_tool=brut,
        categorie="refuse", canonique=canonique, alias=alias,
        statut=statut,
        arguments_imposes=copy.deepcopy(imposes or {}),
        erreurs=tuple(erreurs))


class _Contexte:
    """Registre v2 validé une fois + table d'alias construite une fois,
    réutilisés pour toutes les lignes (pas de revalidation par ligne)."""

    def __init__(self, registry_entries, alias_entries, aujourd_hui,
                 scenario):
        self.erreurs_globales = []
        alias_entries, alias_illisible = _normaliser_alias(alias_entries)
        if alias_illisible is not None:
            self.erreurs_globales.append(alias_illisible)
            alias_entries = ()
        # scenario géré ici (85 admis en explicite non gelé), jamais
        # passé à validate_registry_v2 qui le rejetterait.
        self.registre = validate_registry_v2(
            registry_entries, aliases=alias_entries,
            aujourd_hui=aujourd_hui)
        self.erreurs_globales += [
            _issue(i.code, i.message, i.suggestion)
            for i in self.registre.errors]
        self.avertissements_globaux = tuple(
            _issue(i.code, i.message, i.suggestion)
            for i in self.registre.warnings)
        if scenario is not None:
            if not isinstance(scenario, int) or isinstance(scenario, bool) \
                    or scenario not in SCENARIOS_V2:
                self.erreurs_globales.append(_issue(
                    "unknown_scenario",
                    f"scénario {scenario!r} hors {SCENARIOS_V2} : aucun "
                    "plafond inventé, aucun scénario gelé ici"))
            elif self.registre.v2_count > scenario:
                self.erreurs_globales.append(_issue(
                    "budget_scenario_exceeded",
                    f"{self.registre.v2_count} outils V2 > scénario "
                    f"explicite {scenario} ({SCENARIO_SOURCES[scenario]})"
                    " ; scénarios rapportés "
                    f"{SCENARIOS_V2}, aucun gelé"))
        self.par_nom = self.registre.entries_by_name
        cibles = tuple(
            nom for nom, e in self.par_nom.items()
            if e.get("status") in STATUTS_CIBLE_ALIAS)
        self.table = AliasTable(alias_entries, canonical_names=cibles)
        self.noms_suggerables = frozenset(cibles) | self.table.alias_names

    @property
    def bloque(self):
        return bool(self.erreurs_globales)

    def statut_de(self, bare):
        entry = self.par_nom.get(bare)
        return entry.get("status", "") if entry else ""


def _normaliser_alias(alias_entries):
    """(entrées, erreur|None) : conteneur illisible refusé avant tout
    appel qui lèverait (fail-closed, pas d'exception)."""
    if alias_entries is None:
        return (), None
    if isinstance(alias_entries, (list, tuple, dict, str, AliasEntry)):
        return alias_entries, None
    return (), _issue(
        "invalid_alias_entries",
        f"table d'alias illisible : {alias_entries!r}")


def _suggestion_empreinte(bare, ctx):
    """Nom citable/alias de même empreinte, suggestion seulement —
    jamais un deprecie/propose, jamais une résolution automatique."""
    cible = fingerprint(bare)
    if not cible:
        return ""
    for nom in sorted(ctx.noms_suggerables):
        if nom != bare and fingerprint(nom) == cible:
            return nom
    return ""


def _resolve_one(value, ctx, arguments=None, *, index=0, identifiant=None):
    brut = value
    if not isinstance(value, str) or not value:
        return _refus(index, identifiant, brut, [_issue(
            "invalid_ai_tool",
            f"ai_tool attendu en chaîne non vide, reçu {value!r}",
            "un nom du registre, un alias déclaré, ou ui_only")])
    if value != value.strip() or not _FORME_RE.match(value):
        libre = bool(_TEXTE_LIBRE_RE.search(value)) or value != value.strip()
        return _refus(index, identifiant, brut, [_issue(
            "free_text" if libre else "invalid_format",
            f"ai_tool en texte libre ou forme illisible : {value!r} — "
            "un seul nom nu, paramètres et commentaires dans des champs "
            "séparés" if libre else
            f"ai_tool de forme illisible : {value!r}",
            "un nom du registre, un alias déclaré, ou ui_only")])
    if arguments is not None and (
            not isinstance(arguments, dict) or any(
                not isinstance(k, str) or not k for k in arguments)):
        return _refus(index, identifiant, brut, [_issue(
            "invalid_arguments",
            f"arguments ai_tool illisibles : {arguments!r}",
            "dict {argument: valeur}")])

    if value == UI_ONLY:
        if arguments:
            return _refus(index, identifiant, brut, [_issue(
                "invalid_arguments",
                "ui_only ne porte aucun outil : arguments refusés plutôt "
                "que jetés en silence")])
        return LigneResolueV2(index=index, identifiant=identifiant,
                              ai_tool=brut, categorie="ui_only")
    if normalize_alias_name(value) == UI_ONLY:
        return _refus(index, identifiant, brut, [_issue(
            "invalid_format",
            f"'{value}' n'est pas ui_only : seule la valeur exacte "
            "'ui_only' (sans préfixe) marque une fonctionnalité sans "
            "outil IA", "ui_only")])

    bare = normalize_name(value)
    alias_form = normalize_alias_name(value)
    entry = ctx.par_nom.get(bare)

    # Alias d'abord si le nom n'est pas aussi une entrée du registre :
    # une ombre aurait déjà invalidé le registre (bloqué en amont).
    if alias_form in ctx.table.alias_names and entry is None:
        resultat = ctx.table.resolve(value, arguments or {})
        statut = ctx.statut_de(resultat.canonical_name)
        if not resultat.ok:
            return _refus(
                index, identifiant, brut,
                [_issue(i.code, i.message, i.suggestion)
                 for i in resultat.errors],
                canonique=resultat.canonical_name, alias=resultat.alias,
                statut=statut, imposes=resultat.forced_arguments)
        # Discriminants v2 sur l'appel fusionné : les imposés font
        # partie de l'identité, ils doivent tenir le discriminant.
        appel = validate_call_v2(resultat.canonical_name,
                                 resultat.arguments)
        if not appel.ok:
            return _refus(
                index, identifiant, brut,
                [_issue(i.code, i.message, i.suggestion)
                 for i in appel.errors],
                canonique=resultat.canonical_name, alias=resultat.alias,
                statut=statut, imposes=resultat.forced_arguments)
        return LigneResolueV2(
            index=index, identifiant=identifiant, ai_tool=brut,
            categorie="alias", canonique=resultat.canonical_name,
            alias=resultat.alias, statut=statut,
            arguments=copy.deepcopy(resultat.arguments),
            arguments_imposes=copy.deepcopy(resultat.forced_arguments),
            avertissements=tuple(
                _issue(i.code, i.message, i.suggestion)
                for i in resultat.warnings))

    if entry is not None:
        statut = entry.get("status", "")
        if statut == "deprecie":
            return _refus(index, identifiant, brut, [_issue(
                "deprecated_tool",
                f"'{bare}' est deprecie : ne pas le citer dans la "
                "matrice, même s'il reste exposé au MCP",
                f"utiliser {entry.get('remplacant')}")],
                canonique=bare, statut=statut)
        if statut not in STATUTS_CITABLES:
            # Inatteignable si le registre est valide (statut inconnu =
            # bloqué en amont) ; refus plutôt que classement inventé.
            return _refus(index, identifiant, brut, [_issue(
                "unknown_status",
                f"'{bare}' : statut {statut!r} hors énumération v2")],
                canonique=bare, statut=statut)
        avertissements = []
        verdict = validate_tool_name(bare)
        avertissements += [_issue(i.code, i.message, i.suggestion)
                           for i in verdict.warnings]
        if statut == "propose_hors_v2":
            avertissements.append(_issue(
                "propose_hors_v2_cite",
                f"'{bare}' est propose_hors_v2 (échéance "
                f"{entry.get('echeance_revue')}) : citation spéculative "
                "hors plafond, pas un outil branché ni canonique",
                "promouvoir en canonique_* ou ui_only avant gel"))
        if arguments is not None:
            appel = validate_call_v2(bare, arguments)
            if not appel.ok:
                return _refus(
                    index, identifiant, brut,
                    [_issue(i.code, i.message, i.suggestion)
                     for i in appel.errors],
                    canonique=bare, statut=statut)
        return LigneResolueV2(
            index=index, identifiant=identifiant, ai_tool=brut,
            categorie="registre", canonique=bare, statut=statut,
            arguments=copy.deepcopy(arguments or {}),
            avertissements=tuple(avertissements))

    diagnostic = validate_tool_name(bare)
    erreurs = [_issue(
        "unknown_tool",
        f"'{value}' absent du registre v2 et de la table d'alias : "
        "aucun outil nouveau n'est créé par citation",
        _suggestion_empreinte(alias_form, ctx)
        or "ajouter une entrée au registre avec justification, "
           "déclarer un alias, ou ui_only")]
    erreurs += [_issue(i.code, i.message, i.suggestion)
                for i in diagnostic.errors if i.code != "not_flat"]
    return _refus(index, identifiant, brut, erreurs, alias=alias_form)


def _extraire_ligne(ligne):
    """(identifiant, ai_tool, arguments|None, erreur|None). Formes :
    dict de matrice, tuple ``(id, ai_tool[, arguments])``, chaîne seule."""
    if isinstance(ligne, str):
        return None, ligne, None, None
    if isinstance(ligne, (tuple, list)) and 2 <= len(ligne) <= 3:
        return ligne[0], ligne[1], (ligne[2] if len(ligne) == 3 else None), None
    if isinstance(ligne, dict):
        if "ai_tool" not in ligne:
            return ligne.get("id"), None, None, _issue(
                "missing_ai_tool", "ligne de matrice sans champ ai_tool",
                "un nom du registre, un alias déclaré, ou ui_only")
        if "ai_tool_arguments" in ligne and "arguments" in ligne:
            if ligne["ai_tool_arguments"] != ligne["arguments"]:
                return ligne.get("id"), ligne["ai_tool"], None, _issue(
                    "invalid_arguments",
                    "ai_tool_arguments et arguments divergent : refus "
                    "plutôt qu'un choix silencieux")
            return ligne.get("id"), ligne["ai_tool"], \
                ligne["ai_tool_arguments"], None
        for cle in ("ai_tool_arguments", "arguments"):
            if cle in ligne:
                return ligne.get("id"), ligne["ai_tool"], ligne[cle], None
        return ligne.get("id"), ligne["ai_tool"], None, None
    return None, ligne, None, _issue(
        "invalid_row", f"ligne de matrice illisible : {ligne!r}")


def _normaliser_lignes(rows):
    """(lignes, erreur|None) : dict avec ``ai_tool`` = ligne unique,
    autre dict = mapping ``{id: ai_tool|ligne}``, chaîne = ligne unique
    (jamais itérée par caractère), générateur consommé une fois."""
    if rows is None:
        return (), _issue("invalid_rows", "lignes de matrice absentes (None)")
    if isinstance(rows, str) or (isinstance(rows, dict)
                                  and "ai_tool" in rows):
        return (rows,), None
    if isinstance(rows, dict):
        lignes = []
        for identifiant, valeur in rows.items():
            if isinstance(valeur, dict):
                ligne = dict(valeur)
                ligne.setdefault("id", identifiant)
                lignes.append(ligne)
            else:
                lignes.append((identifiant, valeur))
        return tuple(lignes), None
    try:
        return tuple(rows), None
    except TypeError:
        return (), _issue(
            "invalid_rows", f"lignes de matrice illisibles : {rows!r}")


def resolve_matrice_v2(rows, registry_entries, alias_entries=(),
                       aujourd_hui=None, scenario=None):
    """Résout toutes les lignes contre un registre v2 validé une fois.

    ``registry_entries`` : entrées dict v2 (invariants
    ``registre_outils_v2``). ``alias_entries`` : table séparée.
    ``aujourd_hui`` : date explicite, obligatoire si un
    ``propose_hors_v2`` est présent. ``scenario`` : None (rapport
    70/72/82/85 seul, aucun gelé) ou un des quatre (contraignant pour
    cet appel). Registre/scénario invalide = toutes lignes refusées
    ``registry_invalid``. Aucune mutation des entrées."""
    ctx = _Contexte(registry_entries, alias_entries, aujourd_hui, scenario)
    brutes, erreur_lignes = _normaliser_lignes(rows)
    erreurs_globales = list(ctx.erreurs_globales)
    if erreur_lignes is not None:
        erreurs_globales.append(erreur_lignes)
    bloque = bool(erreurs_globales)
    codes_bloquants = "; ".join(
        sorted({i.code for i in erreurs_globales}))[:200]

    lignes, ids_vus = [], {}
    for index, brute in enumerate(brutes):
        identifiant, valeur, arguments, erreur = _extraire_ligne(brute)
        if bloque:
            erreurs = [_issue(
                "registry_invalid",
                "registre v2 vide/invalide ou scénario dépassé : "
                "aucune ligne ne passe, ui_only compris (fail-closed)",
                codes_bloquants)]
            if erreur is not None:
                erreurs.append(erreur)
            ligne = _refus(index, identifiant, valeur, erreurs)
        elif erreur is not None:
            ligne = _refus(index, identifiant, valeur, [erreur])
        else:
            ligne = _resolve_one(valeur, ctx, arguments,
                                 index=index, identifiant=identifiant)
        if identifiant is not None:
            try:
                doublon = identifiant in ids_vus
            except TypeError:
                ligne = _refus(index, identifiant, valeur,
                               list(ligne.erreurs) + [_issue(
                                   "invalid_row_id",
                                   f"id de ligne non hachable : "
                                   f"{identifiant!r}")],
                               canonique=ligne.canonique,
                               alias=ligne.alias, statut=ligne.statut)
            else:
                if doublon:
                    ligne = _refus(index, identifiant, valeur,
                                   list(ligne.erreurs) + [_issue(
                                       "duplicate_row_id",
                                       f"id {identifiant!r} déjà vu à "
                                       f"l'index {ids_vus[identifiant]} : "
                                       "aucune occurrence n'écrase les "
                                       "autres")],
                                   canonique=ligne.canonique,
                                   alias=ligne.alias, statut=ligne.statut)
                else:
                    ids_vus[identifiant] = index
        lignes.append(ligne)

    inconnus = Counter(
        normalize_alias_name(l.ai_tool) for l in lignes
        if "unknown_tool" in l.codes and isinstance(l.ai_tool, str))
    par_categorie = Counter(l.categorie for l in lignes)
    par_statut = Counter(
        l.statut for l in lignes
        if l.statut and (l.categorie in ("registre", "alias")
                         or l.statut == "deprecie"))
    compteurs = CompteursV2(
        total=len(lignes),
        par_categorie={c: par_categorie.get(c, 0) for c in CATEGORIES},
        par_statut={s: par_statut.get(s, 0) for s in sorted(STATUSES)},
        erreurs_par_code=dict(sorted(Counter(
            code for l in lignes for code in l.codes).items())),
        avertissements_par_code=dict(sorted(Counter(
            i.code for l in lignes for i in l.avertissements).items())),
        par_canonique=dict(sorted(Counter(
            l.canonique for l in lignes
            if l.categorie in ("registre", "alias")).items())),
        ai_tool_distincts=len({l.ai_tool for l in lignes
                               if isinstance(l.ai_tool, str)}),
        alias_distincts=len({l.alias for l in lignes
                             if l.categorie == "alias"}),
        inconnus_distincts=len(inconnus),
        inconnus=dict(sorted(inconnus.items())),
        ids_doublons=sum(1 for l in lignes
                         if "duplicate_row_id" in l.codes),
    )
    return RapportResolutionV2(
        lignes=tuple(lignes), compteurs=compteurs,
        erreurs_globales=tuple(erreurs_globales),
        avertissements_globaux=ctx.avertissements_globaux,
        registre_counts=dict(ctx.registre.counts),
        plafond_count=ctx.registre.plafond_count,
        v2_count=ctx.registre.v2_count,
        scenario_report=scenario_report_v2(ctx.registre.v2_count),
        mcp_names=ctx.registre.mcp_names)


def resolve_ai_tool_v2(value, registry_entries, alias_entries=(),
                       arguments=None, aujourd_hui=None, scenario=None):
    """Une valeur ``ai_tool`` contre un registre v2 (revalidé pour cet
    appel ; pour une matrice, ``resolve_matrice_v2`` valide une fois).
    Même fail-closed : registre invalide = refus ``registry_invalid``."""
    rapport = resolve_matrice_v2(
        [({"id": 0, "ai_tool": value} if arguments is None else
          {"id": 0, "ai_tool": value, "ai_tool_arguments": arguments})],
        registry_entries, alias_entries=alias_entries,
        aujourd_hui=aujourd_hui, scenario=scenario)
    return rapport.lignes[0]

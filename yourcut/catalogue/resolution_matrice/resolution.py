"""Résolution pure du champ ``ai_tool`` de la matrice 1320 (prototype).

Chaque ligne de matrice est classée, sans aucune E/S ni enregistrement,
dans exactement une catégorie :

- ``registre`` : nom canonique présent au registre fourni (identité) ;
- ``alias`` : ancien nom déclaré dans la table d'alias, résolu vers son
  canonique + arguments imposés (prototype ``alias_outils``, plan §7) ;
- ``ui_only`` : la valeur exacte ``ui_only``, aucun outil IA ;
- ``refuse`` : tout le reste — texte libre (espace, slash, parenthèses,
  ``+``, ``=`` paramètres, majuscules, accents), forme illisible, nom
  bien formé mais inconnu du registre et des alias (``unknown_tool``,
  jamais d'outil nouveau créé), alias incomplet ou discriminant absent
  (``alias_incomplet``, on ne devine pas), arguments illisibles ou en
  conflit avec les arguments imposés de l'alias.

La conformité du nom canonique résolu est en outre jugée par le prototype
registre (``registre_outils.validation.validate_tool_name``) : un nom
présent dans le registre fourni mais non conforme (pluriel, valeur
déguisée…) est refusé, sauf hérité gelé (avertissement
``legacy_frozen``). Une suggestion par empreinte normalisée
(``fingerprint``) peut accompagner un inconnu ; elle ne résout jamais
à la place de l'appelant.

Prototype de logique pure : aucun outil enregistré dans le MCP, aucun
commit, ``build_matrix.py`` et ``server.py`` non touchés. L'appelant
fournit les lignes déjà lues ; ce module ne lit ni n'écrit aucun fichier.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from dataclasses import dataclass, field

from yourcut.catalogue.alias_outils.resolution import (
    AliasIssue, AliasTable, normalize_alias_name,
)
from yourcut.catalogue.registre_outils.validation import (
    fingerprint, normalize_name, validate_call, validate_tool_name,
)

__all__ = [
    "CATEGORIES", "Compteurs", "LigneResolue", "RapportResolution",
    "resolve_ai_tool", "resolve_matrice",
]

CATEGORIES = ("registre", "alias", "ui_only", "refuse")
PREFIX = "yourcut."
UI_ONLY = "ui_only"
# Forme stricte admise avant toute normalisation : préfixe optionnel
# ``yourcut.`` puis segments minuscules séparés par ``_``/``.``
# (alias non plat ``export.mp4`` admis). Tout écart = refus, jamais de
# normalisation silencieuse (majuscules, espaces de bord…).
_FORME_RE = re.compile(r"^(yourcut\.)?[a-z][a-z0-9]*([_.][a-z0-9]+)*$")
_TEXTE_LIBRE_RE = re.compile(r"[\s/()+=\[\],;:'\"<>|&*?#@!~`$%^\\]|[^\x00-\x7f]|[A-Z]")


@dataclass(frozen=True)
class LigneResolue:
    """Verdict d'une ligne. ``arguments`` n'est rempli que si la ligne
    n'est pas refusée : un refus ne rend jamais un appel utilisable."""
    index: int
    identifiant: object = None       # id de matrice si fourni, sinon None
    ai_tool: object = None           # valeur brute, telle que fournie
    categorie: str = "refuse"        # registre | alias | ui_only | refuse
    canonique: str = ""              # outil canonique résolu (nom nu)
    alias: str = ""                  # ancien nom normalisé, si alias
    arguments: dict = field(default_factory=dict)
    arguments_imposes: dict = field(default_factory=dict)
    erreurs: tuple = ()              # AliasIssue (code, message, alias, suggestion)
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
            "arguments": copy.deepcopy(self.arguments),
            "arguments_imposes": copy.deepcopy(self.arguments_imposes),
            "erreurs": [{"code": i.code, "message": i.message,
                         "suggestion": i.suggestion} for i in self.erreurs],
            "avertissements": [i.code for i in self.avertissements],
        }


@dataclass(frozen=True)
class Compteurs:
    """Compteurs du rapport. Les catégories comptent des lignes (somme =
    ``total``) ; ``erreurs_par_code`` compte des problèmes (une ligne
    refusée peut en porter plusieurs)."""
    total: int = 0
    par_categorie: dict = field(default_factory=dict)
    erreurs_par_code: dict = field(default_factory=dict)
    avertissements_par_code: dict = field(default_factory=dict)
    par_canonique: dict = field(default_factory=dict)   # lignes résolues
    ai_tool_distincts: int = 0
    alias_distincts: int = 0
    inconnus_distincts: int = 0
    ids_doublons: int = 0

    def vers_dict(self):
        return {
            "total": self.total,
            "par_categorie": dict(self.par_categorie),
            "erreurs_par_code": dict(self.erreurs_par_code),
            "avertissements_par_code": dict(self.avertissements_par_code),
            "par_canonique": dict(self.par_canonique),
            "ai_tool_distincts": self.ai_tool_distincts,
            "alias_distincts": self.alias_distincts,
            "inconnus_distincts": self.inconnus_distincts,
            "ids_doublons": self.ids_doublons,
        }


@dataclass(frozen=True)
class RapportResolution:
    lignes: tuple = ()
    compteurs: Compteurs = field(default_factory=Compteurs)
    erreurs_globales: tuple = ()     # table/registre incohérents, entrée illisible

    @property
    def ok(self):
        """Fail-closed : un refus ou une erreur globale rend le rapport
        non valide (rien ne doit être réécrit dans la matrice)."""
        return not self.erreurs_globales and all(l.ok for l in self.lignes)

    def lignes_par_categorie(self, categorie):
        return tuple(l for l in self.lignes if l.categorie == categorie)

    def resume(self):
        return {
            "ok": self.ok,
            "compteurs": self.compteurs.vers_dict(),
            "erreurs_globales": [
                {"code": i.code, "message": i.message}
                for i in self.erreurs_globales],
        }


def _issue(code, message, alias="", suggestion=""):
    return AliasIssue(code, message, alias, suggestion)


def _refus(index, identifiant, brut, erreurs, canonique="", alias="",
           imposes=None):
    return LigneResolue(
        index=index, identifiant=identifiant, ai_tool=brut,
        categorie="refuse", canonique=canonique, alias=alias,
        arguments_imposes=copy.deepcopy(imposes or {}),
        erreurs=tuple(erreurs))


def _suggestion_empreinte(bare, table):
    """Nom du registre/des alias de même empreinte normalisée, à titre de
    suggestion seulement (jamais de résolution automatique)."""
    cible = fingerprint(bare)
    if not cible:
        return ""
    for nom in sorted(table.canonical_names | table.alias_names):
        if nom != bare and fingerprint(nom) == cible:
            return nom
    return ""


def _conformite_canonique(canonique):
    """(erreurs, avertissements) du prototype registre pour un canonique
    résolu. Hérité gelé = avertissement ; non conforme = refus."""
    verdict = validate_tool_name(canonique)
    erreurs = tuple(_issue(i.code, i.message, canonique, i.suggestion)
                    for i in verdict.errors)
    avertissements = tuple(_issue(i.code, i.message, canonique, i.suggestion)
                           for i in verdict.warnings)
    return erreurs, avertissements


def resolve_ai_tool(value, table, arguments=None, *, index=0,
                    identifiant=None):
    """Résout une valeur ``ai_tool`` contre une ``AliasTable`` (registre
    canonique + alias). ``arguments`` : ``None`` = référence de matrice
    sans appel ; un dict = arguments fournis, alors jugés (discriminants
    du canonique direct, conflit avec les imposés de l'alias). Ne lève
    pas sur entrée illisible."""
    brut = value
    if not isinstance(value, str) or not value:
        return _refus(index, identifiant, brut, [_issue(
            "invalid_ai_tool",
            f"ai_tool attendu en chaîne non vide, reçu {value!r}",
            suggestion="un nom canonique, un alias déclaré, ou ui_only")])
    if value != value.strip() or not _FORME_RE.match(value):
        libre = bool(_TEXTE_LIBRE_RE.search(value)) or value != value.strip()
        return _refus(index, identifiant, brut, [_issue(
            "free_text" if libre else "invalid_format",
            f"ai_tool en texte libre ou forme illisible : {value!r} — "
            "un seul nom nu, paramètres et commentaires dans des champs "
            "séparés" if libre else
            f"ai_tool de forme illisible : {value!r}",
            suggestion="un nom canonique, un alias déclaré, ou ui_only")])
    if arguments is not None and (
            not isinstance(arguments, dict) or any(
                not isinstance(k, str) or not k for k in arguments)):
        return _refus(index, identifiant, brut, [_issue(
            "invalid_arguments",
            f"arguments ai_tool illisibles : {arguments!r}",
            normalize_alias_name(value), "dict {argument: valeur}")])

    if value == UI_ONLY:
        if arguments:
            return _refus(index, identifiant, brut, [_issue(
                "invalid_arguments",
                "ui_only ne porte aucun outil : arguments refusés plutôt "
                "que jetés en silence", UI_ONLY)])
        return LigneResolue(index=index, identifiant=identifiant,
                            ai_tool=brut, categorie="ui_only")
    if normalize_alias_name(value) == UI_ONLY:
        return _refus(index, identifiant, brut, [_issue(
            "invalid_format",
            f"'{value}' n'est pas ui_only : seule la valeur exacte "
            "'ui_only' (sans préfixe) marque une fonctionnalité sans "
            "outil IA", UI_ONLY, "ui_only")])

    bare = normalize_name(value)
    alias_form = normalize_alias_name(value)

    if alias_form in table.alias_names and alias_form not in table.canonical_names:
        resultat = table.resolve(value, arguments or {})
        if not resultat.ok:
            return _refus(index, identifiant, brut, resultat.errors,
                          canonique=resultat.canonical_name,
                          alias=resultat.alias,
                          imposes=resultat.forced_arguments)
        erreurs, avertissements = _conformite_canonique(
            resultat.canonical_name)
        if erreurs:
            return _refus(index, identifiant, brut, erreurs,
                          canonique=resultat.canonical_name,
                          alias=resultat.alias,
                          imposes=resultat.forced_arguments)
        return LigneResolue(
            index=index, identifiant=identifiant, ai_tool=brut,
            categorie="alias", canonique=resultat.canonical_name,
            alias=resultat.alias,
            arguments=copy.deepcopy(resultat.arguments),
            arguments_imposes=copy.deepcopy(resultat.forced_arguments),
            avertissements=tuple(resultat.warnings) + avertissements)

    if bare in table.canonical_names:
        # Une erreur de table portant ce nom (ombre d'alias…) bloque
        # aussi l'identité, comme dans le prototype alias.
        bloquantes = tuple(i for i in table.errors if i.alias == bare)
        if bloquantes:
            return _refus(index, identifiant, brut, bloquantes,
                          canonique=bare)
        erreurs, avertissements = _conformite_canonique(bare)
        if erreurs:
            return _refus(index, identifiant, brut, erreurs, canonique=bare)
        if arguments is not None:
            appel = validate_call(bare, arguments)
            if not appel.ok:
                return _refus(index, identifiant, brut, [
                    _issue(i.code, i.message, bare, i.suggestion)
                    for i in appel.errors], canonique=bare)
        return LigneResolue(
            index=index, identifiant=identifiant, ai_tool=brut,
            categorie="registre", canonique=bare,
            arguments=copy.deepcopy(arguments or {}),
            avertissements=avertissements)

    # Bien formé mais absent du registre et des alias : refus, aucun
    # outil nouveau. Les défauts de forme du prototype registre
    # (valeur déguisée, pluriel, verbe hors liste…) sont joints comme
    # diagnostic, la suggestion d'empreinte en plus.
    diagnostic = validate_tool_name(bare)
    erreurs = [_issue(
        "unknown_tool",
        f"'{value}' absent du registre canonique et de la table "
        "d'alias : aucun outil nouveau n'est créé", alias_form,
        _suggestion_empreinte(alias_form, table)
        or "ajouter une ligne au registre avec justification, déclarer "
           "un alias, ou ui_only")]
    erreurs += [_issue(i.code, i.message, alias_form, i.suggestion)
                for i in diagnostic.errors
                if i.code not in ("not_flat",)]
    return _refus(index, identifiant, brut, erreurs, alias=alias_form)


def _extraire_ligne(ligne):
    """(identifiant, ai_tool, arguments|None, erreur|None) depuis une
    ligne de matrice. Formes : dict de matrice (``id``/``ai_tool``,
    arguments optionnels ``ai_tool_arguments`` ou ``arguments``), tuple
    ``(id, ai_tool[, arguments])``, chaîne ``ai_tool`` seule."""
    if isinstance(ligne, str):
        return None, ligne, None, None
    if isinstance(ligne, (tuple, list)) and 2 <= len(ligne) <= 3:
        return ligne[0], ligne[1], (ligne[2] if len(ligne) == 3 else None), None
    if isinstance(ligne, dict):
        if "ai_tool" not in ligne:
            return ligne.get("id"), None, None, _issue(
                "missing_ai_tool",
                "ligne de matrice sans champ ai_tool",
                suggestion="un nom canonique, un alias déclaré, ou ui_only")
        arguments = None
        if "ai_tool_arguments" in ligne and "arguments" in ligne:
            if ligne["ai_tool_arguments"] != ligne["arguments"]:
                return ligne.get("id"), ligne["ai_tool"], None, _issue(
                    "invalid_arguments",
                    "ai_tool_arguments et arguments divergent : refus "
                    "plutôt qu'un choix silencieux")
            arguments = ligne["ai_tool_arguments"]
        elif "ai_tool_arguments" in ligne:
            arguments = ligne["ai_tool_arguments"]
        elif "arguments" in ligne:
            arguments = ligne["arguments"]
        return ligne.get("id"), ligne["ai_tool"], arguments, None
    return None, ligne, None, _issue(
        "invalid_row", f"ligne de matrice illisible : {ligne!r}")


def _normaliser_lignes(rows):
    """Itérable de lignes ; un dict portant ``ai_tool`` = ligne unique,
    un autre dict = mapping ``{id: ai_tool | ligne}``, une chaîne =
    ligne unique (jamais itérée caractère par caractère)."""
    if rows is None:
        return (), _issue("invalid_rows", "lignes de matrice absentes (None)")
    if isinstance(rows, (str, dict)) and (
            isinstance(rows, str) or "ai_tool" in rows):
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


def resolve_matrice(rows, canonical_names=(), alias_entries=(),
                    alias_table=None):
    """Résout toutes les lignes et compte. Registre + alias fournis soit
    par ``alias_table`` (``AliasTable`` du prototype alias), soit par
    ``canonical_names`` + ``alias_entries``. Une table incohérente est
    une erreur globale (rapport non valide) mais les lignes saines
    restent classées, pour l'audit ligne par ligne. Aucune mutation des
    entrées."""
    erreurs_globales = []
    if alias_table is not None:
        table = alias_table
        if canonical_names and {
                normalize_name(n) for n in
                (canonical_names if not isinstance(canonical_names, str)
                 else (canonical_names,))} != set(table.canonical_names):
            erreurs_globales.append(_issue(
                "registry_mismatch",
                "canonical_names diverge du registre de la table "
                "d'alias fournie : résolution selon la table, rapport "
                "non valide"))
        if alias_entries:
            erreurs_globales.append(_issue(
                "registry_mismatch",
                "alias_entries fourni en plus d'une table d'alias : "
                "résolution selon la table, rapport non valide"))
    else:
        table = AliasTable(alias_entries, canonical_names)
    erreurs_globales += list(table.errors)

    brutes, erreur_lignes = _normaliser_lignes(rows)
    if erreur_lignes is not None:
        erreurs_globales.append(erreur_lignes)

    lignes, ids_vus = [], {}
    for index, brute in enumerate(brutes):
        identifiant, valeur, arguments, erreur = _extraire_ligne(brute)
        if erreur is not None:
            ligne = _refus(index, identifiant, valeur, [erreur])
        else:
            ligne = resolve_ai_tool(valeur, table, arguments,
                                    index=index, identifiant=identifiant)
        if identifiant is not None:
            try:
                doublon = identifiant in ids_vus
            except TypeError:      # id non hachable : illisible
                doublon = False
                ligne = _refus(index, identifiant, valeur, [_issue(
                    "invalid_row_id",
                    f"id de ligne non hachable : {identifiant!r}")],
                    canonique=ligne.canonique, alias=ligne.alias)
            if doublon:
                ligne = _refus(index, identifiant, valeur, [_issue(
                    "duplicate_row_id",
                    f"id {identifiant!r} déjà vu à l'index "
                    f"{ids_vus[identifiant]} : aucune occurrence "
                    "n'écrase les autres")],
                    canonique=ligne.canonique, alias=ligne.alias)
            else:
                try:
                    ids_vus[identifiant] = index
                except TypeError:
                    pass
        lignes.append(ligne)

    par_categorie = Counter(l.categorie for l in lignes)
    compteurs = Compteurs(
        total=len(lignes),
        par_categorie={c: par_categorie.get(c, 0) for c in CATEGORIES},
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
        inconnus_distincts=len({l.ai_tool for l in lignes
                                if "unknown_tool" in l.codes}),
        ids_doublons=sum(1 for l in lignes
                         if "duplicate_row_id" in l.codes),
    )
    return RapportResolution(lignes=tuple(lignes), compteurs=compteurs,
                             erreurs_globales=tuple(erreurs_globales))

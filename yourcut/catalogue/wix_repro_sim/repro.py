"""Reproductibilité WiX + SHA256SUMS LF — prototype logique pure (P1-D/E).

Répond aux trous de ``docs/catalogue/audit-packaging-windows.md`` §1/§7 et
du plan ``docs/catalogue/plan-corrections-packaging-windows.md`` P1-D/P1-E :

- épinglage conditionnel : un ``wix`` (ou une extension UI) préinstallé
  d'une autre version que 5.0.2 était accepté tel quel ;
- pas de ``-pdbtype none`` : un ``.wixpdb`` pouvait partir dans
  l'artefact, hors ``SHA256SUMS`` ;
- ``SHA256SUMS`` écrit par ``Set-Content`` sous pwsh (CRLF probable)
  et « revérifié » sans jamais relire le fichier. Nuance mesurée le
  2026-12-21 : GNU coreutils 9.4 tolère le CRLF dans ``sha256sum -c``
  (l'audit le disait non vérifié) ; le LF strict reste exigé comme
  format canonique unique, prouvable par ``od -c``, sans dépendre de
  la tolérance du parseur de chaque machine.

Ce module ne fait aucune E/S : il reçoit les sorties brutes
(``wix --version``, ``wix extension list``), les arguments de
``wix build``, les artefacts en mémoire (nom -> octets) et les octets
de ``SHA256SUMS`` **relus** depuis le disque par l'appelant. Il n'est
câblé ni dans ``packaging/windows/build-installer.ps1`` ni en CI :
c'est le prototype à brancher lors de l'exécution de P1-D/E.

Politique fail-closed, décisions du prototype (à confirmer au câblage) :

- version exacte exigée : 5.0.2, métadonnée de build ``+...`` tolérée
  (elle ne change pas la version semver), préversion refusée ;
- ``-pdbtype none`` exigé exactement une fois, toute autre valeur
  refusée même accompagnée d'un ``none`` (sémantique « dernier gagne »
  non supposée) ;
- un pdb (``.wixpdb``/``.pdb``) dans les artefacts est **refusé même
  s'il est couvert par SHA256SUMS** : avec ``-pdbtype none`` sa
  présence prouve que le drapeau n'a pas eu l'effet attendu, et
  l'artefact de référence du plan est MSI + SHA256SUMS + NON-SIGNE.txt ;
- couverture SHA totale : tout artefact sauf ``SHA256SUMS`` lui-même
  doit être listé exactement une fois (``NON-SIGNE.txt`` compris,
  tranchant la « décision documentée » de P1-E dans le sens strict),
  et tout nom listé doit exister ;
- format canonique unique de ``SHA256SUMS`` : ASCII, LF seuls, LF
  final, ``<hash minuscule>  <nom>`` (deux espaces, pas de marqueur
  binaire ``*``), noms triés par point de code (indépendant de la
  locale), aucun doublon même à la casse près (système de fichiers
  Windows insensible à la casse).
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Mapping, Sequence

PINNED_WIX_VERSION = "5.0.2"
PINNED_UI_EXTENSION = "WixToolset.UI.wixext"
PINNED_UI_EXTENSION_VERSION = "5.0.2"
SHA256SUMS_NAME = "SHA256SUMS"
PDB_SUFFIXES = (".wixpdb", ".pdb")

# Nom d'artefact canonique : basename ASCII sans espace ni séparateur,
# commençant par un alphanumérique (pas de « - » initial, pas de « .. »).
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
_LINE_RE = re.compile(r"^([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._+-]*)$")
_SEMVER_RE = re.compile(
    r"^(?P<core>\d+\.\d+\.\d+)"
    r"(?P<pre>-[0-9A-Za-z.-]+)?"
    r"(?P<build>\+[0-9A-Za-z.-]+)?$"
)
# Une entrée d'extension : nom exact (pas un préfixe/suffixe d'un autre
# identifiant), puis version après « / », « = », « : » ou un blanc.
_UI_ENTRY_RE = re.compile(
    r"(?<![A-Za-z0-9._-])"
    + re.escape(PINNED_UI_EXTENSION)
    + r"(?![A-Za-z0-9._-])"
    r"(?:[ \t]*[/=:][ \t]*|[ \t]+)?"
    r"(?P<version>\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?)?"
    r"(?![0-9A-Za-z.+-])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Issue:
    code: str
    message: str


@dataclass(frozen=True)
class ReproResult:
    ok: bool
    errors: tuple[Issue, ...]
    # SHA256SUMS canonique recalculé depuis les artefacts, quand ils
    # sont eux-mêmes valides ; permet à l'appelant de comparer avec le
    # fichier relu sans refaire le tri ni le formatage.
    sha256sums_expected: bytes | None = None

    def codes(self) -> tuple[str, ...]:
        return tuple(issue.code for issue in self.errors)


def _result(errors: list[Issue], expected: bytes | None = None) -> ReproResult:
    return ReproResult(ok=not errors, errors=tuple(errors),
                       sha256sums_expected=expected)


# --- Versions épinglées ----------------------------------------------------

def check_wix_version(raw: str | None) -> list[Issue]:
    """Sortie brute de ``wix --version`` : 5.0.2 exact exigé.

    Une version préinstallée différente est un refus, jamais une
    acceptation silencieuse (cause racine P1-D). Toute sortie non
    reconnue (bannière multi-ligne, préfixe ``v``, version partielle)
    est refusée aussi : à l'intégrateur d'extraire la version, pas au
    prototype de deviner.
    """
    if raw is None or not raw.strip():
        return [Issue("WIX_VERSION_ABSENTE",
                      "aucune version wix fournie (wix absent ou muet)")]
    text = raw.strip()
    match = _SEMVER_RE.match(text)
    if match is None:
        return [Issue("WIX_VERSION_ILLISIBLE",
                      f"sortie wix --version non reconnue : {text!r}")]
    if match.group("core") != PINNED_WIX_VERSION or match.group("pre"):
        return [Issue(
            "WIX_VERSION_DIFFERENTE",
            f"wix {text} préinstallé refusé : {PINNED_WIX_VERSION} "
            "exact exigé (installer la version épinglée ou échouer)")]
    return []


def check_ui_extension(raw: str | None) -> list[Issue]:
    """Sortie brute de ``wix extension list`` (ou version seule).

    Le script actuel ne cherche que le nom de l'extension : une
    extension UI préinstallée d'une autre version passe. Ici le nom
    exact et la version exacte sont exigés ; nom présent sans version
    lisible, ou entrées multiples contradictoires, sont des refus.
    """
    if raw is None or not raw.strip():
        return [Issue("UI_EXT_ABSENTE",
                      "aucune extension listée (sortie vide)")]
    text = raw.strip()
    # Forme « version seule » acceptée pour les appelants qui ont déjà
    # extrait la version de l'extension UI.
    if _SEMVER_RE.match(text):
        if text.split("+", 1)[0] == PINNED_UI_EXTENSION_VERSION:
            return []
        return [Issue(
            "UI_EXT_VERSION_DIFFERENTE",
            f"{PINNED_UI_EXTENSION} {text} refusée : "
            f"{PINNED_UI_EXTENSION_VERSION} exact exigé")]
    versions: list[str | None] = [
        m.group("version") for m in _UI_ENTRY_RE.finditer(text)
    ]
    if not versions:
        return [Issue("UI_EXT_ABSENTE",
                      f"{PINNED_UI_EXTENSION} absente de la liste")]
    if any(v is None for v in versions):
        return [Issue(
            "UI_EXT_VERSION_ILLISIBLE",
            f"{PINNED_UI_EXTENSION} présente sans version lisible : "
            "le nom seul ne prouve pas l'épinglage")]
    distinct = sorted({v.split("+", 1)[0] for v in versions if v})
    if len(distinct) > 1:
        return [Issue(
            "UI_EXT_AMBIGUE",
            f"{PINNED_UI_EXTENSION} listée en versions contradictoires "
            f"{distinct} : refus plutôt que choix silencieux")]
    if distinct[0] != PINNED_UI_EXTENSION_VERSION:
        return [Issue(
            "UI_EXT_VERSION_DIFFERENTE",
            f"{PINNED_UI_EXTENSION} {distinct[0]} préinstallée refusée : "
            f"{PINNED_UI_EXTENSION_VERSION} exact exigé")]
    return []


# --- Arguments wix build ---------------------------------------------------

def check_build_args(args: Sequence[str]) -> list[Issue]:
    """``-pdbtype none`` exigé exactement une fois, rien d'autre.

    Formes reconnues : ``-pdbtype none`` et ``-pdbtype=none`` (valeur
    insensible à la casse). Un ``-pdbtype full``/``embed``/… est refusé
    même si un ``none`` l'accompagne, et un doublon est refusé : la
    sémantique d'écrasement de WiX n'est pas supposée.
    """
    errors: list[Issue] = []
    values: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "-pdbtype":
            if i + 1 >= len(args):
                errors.append(Issue(
                    "PDBTYPE_VALEUR_MANQUANTE",
                    "-pdbtype en fin d'arguments sans valeur"))
                i += 1
                continue
            values.append(args[i + 1])
            i += 2
            continue
        if arg.startswith("-pdbtype="):
            values.append(arg[len("-pdbtype="):])
        i += 1
    if errors:
        return errors
    if not values:
        return [Issue("PDBTYPE_NONE_ABSENT",
                      "-pdbtype none absent des arguments wix build : "
                      "un .wixpdb pourrait partir dans l'artefact")]
    if len(values) > 1:
        errors.append(Issue(
            "PDBTYPE_DUPLIQUE",
            f"-pdbtype répété ({values}) : une seule occurrence exigée"))
    for value in values:
        if value.lower() != "none":
            errors.append(Issue(
                "PDBTYPE_NON_NONE",
                f"-pdbtype {value!r} refusé : seul 'none' est admis"))
    return errors


# --- Artefacts -------------------------------------------------------------

def _is_sums_name(name: str) -> bool:
    return name.casefold() == SHA256SUMS_NAME.casefold()


def _check_artefact_names(artefacts: Mapping[str, bytes]) -> list[Issue]:
    """Noms valides, pas de pdb, pas de doublon de casse, un seul MSI."""
    errors: list[Issue] = []
    seen_casefold: dict[str, str] = {}
    msi_names: list[str] = []
    for name in sorted(artefacts):
        if not _NAME_RE.match(name) or ".." in name or name.endswith("."):
            errors.append(Issue(
                "NOM_ARTEFACT_INVALIDE",
                f"nom d'artefact non canonique refusé : {name!r} "
                "(basename ASCII sans espace ni séparateur exigé)"))
            continue
        folded = name.casefold()
        if folded in seen_casefold:
            errors.append(Issue(
                "ARTEFACT_DOUBLON_CASSE",
                f"{name!r} et {seen_casefold[folded]!r} collisionnent "
                "sur un système de fichiers Windows"))
        else:
            seen_casefold[folded] = name
        if folded.endswith(PDB_SUFFIXES):
            errors.append(Issue(
                "PDB_DANS_ARTEFACTS",
                f"{name} dans les artefacts refusé, même couvert par "
                "SHA256SUMS : -pdbtype none doit l'empêcher d'exister"))
        if folded.endswith(".msi"):
            msi_names.append(name)
        if len(artefacts[name]) == 0:
            errors.append(Issue("ARTEFACT_VIDE",
                                f"{name} est vide (0 octet)"))
    if not msi_names:
        errors.append(Issue("MSI_ABSENT",
                            "aucun artefact .msi : rien à reproduire"))
    elif len(msi_names) > 1:
        errors.append(Issue(
            "MSI_MULTIPLE",
            f"plusieurs .msi {sorted(msi_names)} : l'artefact de "
            "référence contient exactement un MSI"))
    return errors


def build_sha256sums(artefacts: Mapping[str, bytes]) -> bytes:
    """SHA256SUMS canonique : tri déterministe, LF seuls, ASCII.

    Lève ``ValueError`` (codes joints) si les artefacts sont invalides
    plutôt que d'écrire un fichier qui ne passerait pas la relecture.
    ``SHA256SUMS`` ne doit pas figurer dans ``artefacts`` : il ne se
    hache pas lui-même.
    """
    errors = _check_artefact_names(artefacts)
    for name in sorted(artefacts):
        if _is_sums_name(name):
            errors.append(Issue(
                "SHA256SUMS_AUTO_REFERENCE",
                "SHA256SUMS passé en artefact à hacher : refus"))
    if errors:
        raise ValueError("; ".join(f"{e.code}: {e.message}" for e in errors))
    lines = [
        f"{hashlib.sha256(artefacts[name]).hexdigest()}  {name}\n"
        for name in sorted(artefacts)  # tri par point de code, sans locale
    ]
    return "".join(lines).encode("ascii")


# --- Relecture-vérification ------------------------------------------------

def verify_sha256sums(data: bytes,
                      artefacts: Mapping[str, bytes]) -> ReproResult:
    """Relit ``SHA256SUMS`` (octets tels que relus du disque) et vérifie.

    Contrairement au script actuel, qui re-hache le MSI sans relire le
    fichier, chaque ligne est parsée au format strict puis comparée à
    l'empreinte recalculée de l'artefact correspondant. ``artefacts``
    peut contenir ``SHA256SUMS`` : il doit alors être identique à
    ``data`` (le fichier relu est bien celui de l'artefact).
    """
    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("SHA256SUMS doit être relu en octets (bytes)")
    data = bytes(data)
    errors: list[Issue] = []
    errors.extend(_check_artefact_names(
        {n: b for n, b in artefacts.items() if not _is_sums_name(n)}))

    sums_in_artefacts = [n for n in artefacts if _is_sums_name(n)]
    if len(sums_in_artefacts) > 1:
        errors.append(Issue(
            "ARTEFACT_DOUBLON_CASSE",
            f"plusieurs SHA256SUMS à la casse près : {sums_in_artefacts}"))
    for name in sums_in_artefacts:
        if artefacts[name] != data:
            errors.append(Issue(
                "SHA256SUMS_DIVERGENT",
                f"{name} des artefacts différent des octets relus : "
                "la vérification ne porte pas sur le fichier livré"))

    if not data:
        errors.append(Issue("SHA256SUMS_VIDE", "SHA256SUMS vide"))
        return _result(errors)
    if data.startswith(b"\xef\xbb\xbf"):
        errors.append(Issue("SHA256SUMS_BOM",
                            "BOM UTF-8 en tête de SHA256SUMS refusé"))
        return _result(errors)
    if b"\r" in data:
        errors.append(Issue(
            "SHA256SUMS_CRLF",
            "retour chariot (\\r) dans SHA256SUMS refusé : LF seuls "
            "exigés (format canonique, sans dépendre de la tolérance "
            "CRLF du parseur de chaque machine)"))
        return _result(errors)
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        errors.append(Issue("SHA256SUMS_NON_ASCII",
                            "SHA256SUMS non ASCII refusé"))
        return _result(errors)
    if not text.endswith("\n"):
        errors.append(Issue(
            "SHA256SUMS_SANS_LF_FINAL",
            "SHA256SUMS sans LF final : écriture possiblement tronquée"))
        return _result(errors)

    listed: dict[str, str] = {}
    listed_casefold: dict[str, str] = {}
    names_in_order: list[str] = []
    for lineno, line in enumerate(text[:-1].split("\n"), start=1):
        if line == "":
            errors.append(Issue("SHA256SUMS_LIGNE_VIDE",
                                f"ligne {lineno} vide dans SHA256SUMS"))
            continue
        match = _LINE_RE.match(line)
        if match is None:
            errors.append(Issue(
                "SHA256SUMS_FORMAT_LIGNE",
                f"ligne {lineno} hors format strict "
                f"'<sha256 minuscule>  <nom>' : {line!r}"))
            continue
        digest, name = match.groups()
        if _is_sums_name(name):
            errors.append(Issue(
                "SHA256SUMS_AUTO_REFERENCE",
                f"ligne {lineno} : SHA256SUMS ne se liste pas lui-même"))
            continue
        folded = name.casefold()
        if name in listed:
            errors.append(Issue("SHA256SUMS_DOUBLON",
                                f"{name} listé plusieurs fois"))
            continue
        if folded in listed_casefold:
            errors.append(Issue(
                "SHA256SUMS_DOUBLON_CASSE",
                f"{name!r} et {listed_casefold[folded]!r} collisionnent "
                "sur un système de fichiers Windows"))
            continue
        listed[name] = digest
        listed_casefold[folded] = name
        names_in_order.append(name)

    if names_in_order != sorted(names_in_order):
        errors.append(Issue(
            "SHA256SUMS_TRI_NON_DETERMINISTE",
            f"lignes non triées par point de code : {names_in_order} "
            f"au lieu de {sorted(names_in_order)}"))

    expected_names = {n for n in artefacts if not _is_sums_name(n)}
    for name in sorted(set(listed) - expected_names):
        errors.append(Issue(
            "ARTEFACT_LISTE_ABSENT",
            f"{name} listé dans SHA256SUMS mais absent des artefacts"))
    for name in sorted(expected_names - set(listed)):
        errors.append(Issue(
            "COUVERTURE_SHA_MANQUANTE",
            f"{name} présent mais non couvert par SHA256SUMS "
            "(couverture totale exigée, NON-SIGNE.txt compris)"))
    for name in sorted(set(listed) & expected_names):
        actual = hashlib.sha256(artefacts[name]).hexdigest()
        if not hmac.compare_digest(actual, listed[name]):
            errors.append(Issue(
                "HASH_DIVERGENT",
                f"{name} : empreinte relue {listed[name]} != "
                f"empreinte recalculée {actual}"))

    expected_bytes: bytes | None = None
    try:
        expected_bytes = build_sha256sums(
            {n: b for n, b in artefacts.items() if not _is_sums_name(n)})
    except ValueError:
        expected_bytes = None
    return _result(errors, expected_bytes)


# --- Évaluation complète ---------------------------------------------------

def evaluate_repro(*, wix_version_raw: str | None,
                   ui_extension_raw: str | None,
                   build_args: Sequence[str],
                   artefacts: Mapping[str, bytes],
                   sha256sums_bytes: bytes) -> ReproResult:
    """Porte complète P1-D/E, erreurs dans un ordre déterministe.

    Versions épinglées, puis ``-pdbtype``, puis artefacts et
    relecture de ``SHA256SUMS``. Pas de court-circuit entre familles
    de règles ; en revanche une erreur de format bloquante (CRLF,
    BOM…) empêche le parsing des lignes, donc les contrôles de
    couverture/hash de cette passe.
    """
    errors: list[Issue] = []
    errors.extend(check_wix_version(wix_version_raw))
    errors.extend(check_ui_extension(ui_extension_raw))
    errors.extend(check_build_args(build_args))
    sums_result = verify_sha256sums(sha256sums_bytes, artefacts)
    errors.extend(sums_result.errors)
    return _result(errors, sums_result.sha256sums_expected)


def format_report(result: ReproResult) -> str:
    if result.ok:
        return (f"OK reproductibilité WiX {PINNED_WIX_VERSION} + "
                f"{PINNED_UI_EXTENSION} {PINNED_UI_EXTENSION_VERSION}, "
                "-pdbtype none, SHA256SUMS LF relu et vérifié")
    lines = [f"REFUS reproductibilité ({len(result.errors)} erreur(s)) :"]
    lines += [f"- {e.code} : {e.message}" for e in result.errors]
    return "\n".join(lines)

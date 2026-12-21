"""Association de fichiers Windows YourCut — prototype logique pure (P1-A).

Simulation en mémoire uniquement : aucun MSI construit, aucun registre
Windows touché, aucun fichier ``packaging/`` lu ou écrit par ce module.
Il génère et valide (fail-closed) le fragment WiX d'association que le
plan ``docs/catalogue/plan-corrections-packaging-windows.md`` (P1-A)
demande d'ajouter à ``packaging/windows/yourcut.wxs`` :

- ``ProgId`` + ``Extension`` + ``Verb Id="open"`` dont l'argument est
  exactement ``"%1"`` (quoté) ;
- icône du ProgId via un ``Icon`` dédié, Id distinct de l'icône ARP
  ``YourCutIcon.ico`` (hypothèse WIX0094 de l'audit : collision d'Id) ;
- plan de nettoyage à la désinstallation (clés possédées par le
  composant MSI) ;
- périmètre explicite per-machine / per-user / perUserOrMachine.

Constat reproduit statiquement (audit §2) : le ``.wxs`` actuel déclare
``ProgId YourCut.Project`` + ``Extension yourcut`` sans aucun ``Verb``
ni icône ProgId — :func:`validate_wix_fragment` refuse ce fragment.

Décision NON tranchée : ``.yourcut-effets`` et ``.yourcut-audio``
(déclarées dans ``packaging/identity.json``, non associées). Ce module
ne les invente pas comme décidées : les générer exige
``simulation_only=True``, sinon :class:`UndecidedDecisionError`.
Options et recommandation conditionnelle : ``SISTER_DECISION``.

Limites assumées (non vérifiées ici) : sémantique exacte WiX 5.0.2 des
éléments ``ProgId``/``Verb``/``Icon`` contre la doc de la version
épinglée, compilation du fragment, comportement réel du double-clic,
de la désinstallation et de SmartScreen sur Windows réel (P1-F).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional, Tuple
from xml.sax.saxutils import quoteattr

__all__ = [
    "ARP_ICON_ID",
    "DECIDED_EXTENSION",
    "SISTER_DECISION",
    "UNDECIDED_EXTENSIONS",
    "AssocError",
    "AssociationSpec",
    "GeneratedAssociation",
    "Scope",
    "UndecidedDecisionError",
    "build_open_command",
    "default_yourcut_spec",
    "generate_association",
    "generate_collection",
    "sister_variant_specs",
    "validate_collection",
    "validate_open_command",
    "validate_spec",
    "validate_wix_fragment",
]

#: Id de l'icône ARP déjà déclarée dans yourcut.wxs — l'icône ProgId
#: doit porter un Id distinct (hypothèse WIX0094, audit §2/plan P1-A).
ARP_ICON_ID = "YourCutIcon.ico"

#: Seule extension dont l'association est décidée (plan P1-A).
DECIDED_EXTENSION = "yourcut"

#: Extensions sœurs déclarées dans identity.json, association NON tranchée.
UNDECIDED_EXTENSIONS = ("yourcut-effets", "yourcut-audio")

SISTER_DECISION = {
    "status": "non_tranchée",
    "extensions": UNDECIDED_EXTENSIONS,
    "options": (
        "A. Associer chacune à son module (ProgId + Verb + icône "
        "distincts : .yourcut-effets -> yourcut-effets.exe, "
        ".yourcut-audio -> yourcut-audio.exe).",
        "B. Associer les deux à yourcut-montage.exe (un seul point "
        "d'entrée, le montage délègue ou refuse).",
        "C. Exclure les deux de l'association Windows et le documenter "
        "dans identity.json / notes de release (pas de silence).",
    ),
    "recommendation": (
        "Option A, à condition de prouver d'abord que yourcut-effets.exe "
        "et yourcut-audio.exe acceptent un chemin de fichier en argument "
        "(non vérifié) ; sinon option C documentée plutôt qu'une "
        "association qui ouvrirait le mauvais programme. Décision au "
        "coordinateur, pas à ce prototype."
    ),
}

_EXTENSION_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
_PROGID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z][A-Za-z0-9]*)+$")
_WIX_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
_CONTENT_TYPE_RE = re.compile(
    r"^[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*$")
_DRIVE_PATH_RE = re.compile(r"^[A-Za-z]:\\")
_ICON_VAR_RE = re.compile(r"^\$\(var\.[A-Za-z_][A-Za-z0-9_]*\)$")


class AssocError(ValueError):
    """Refus fail-closed : la spécification/fragment est invalide."""


class UndecidedDecisionError(AssocError):
    """Extension sœur générée comme décidée alors qu'elle ne l'est pas."""


class Scope(Enum):
    """Périmètre d'installation, toujours explicite (aucun défaut)."""

    PER_MACHINE = "perMachine"
    PER_USER = "perUser"
    #: Scope actuel du Package (yourcut.wxs) : résolu à l'installation,
    #: les deux portées doivent être prouvées sur Windows réel (P1-F).
    PER_USER_OR_MACHINE = "perUserOrMachine"

    @property
    def registry_root(self) -> str:
        return {
            Scope.PER_MACHINE: r"HKLM\Software\Classes",
            Scope.PER_USER: r"HKCU\Software\Classes",
            Scope.PER_USER_OR_MACHINE: (
                r"HKMU\Software\Classes (HKLM ou HKCU selon ALLUSERS, "
                "résolu à l'installation)"),
        }[self]


@dataclass(frozen=True)
class AssociationSpec:
    """Spécification d'une association extension -> ProgId -> exe."""

    extension: str            # sans point, minuscules : "yourcut"
    progid: str               # "YourCut.Project"
    description: str          # libellé Explorateur
    content_type: str         # "application/x-yourcut-project"
    exe_file_id: str          # Id WiX du File cible du Verb
    exe_path: str             # chemin Windows absolu (modèle de commande)
    icon_id: str              # Id WiX de l'Icon ProgId (≠ ARP)
    icon_source: str          # chemin absolu .ico ou $(var.IconPath)
    verb_id: Optional[str] = "open"
    verb_command: str = "Ouvrir"        # libellé du menu contextuel
    verb_argument: str = '"%1"'         # exactement quoté, rien d'autre


@dataclass(frozen=True)
class GeneratedAssociation:
    spec: AssociationSpec
    scope: Scope
    simulation_only: bool
    icon_wix: str             # élément <Icon .../> (niveau Package)
    progid_wix: str           # élément <ProgId>…</ProgId> (dans le composant exe)
    fragment_wix: str         # les deux, commentés, prêts à relire (pas à coller aveuglément)
    open_command: str         # modèle shell\open\command : "exe" "%1"
    registry_root: str
    uninstall_keys: Tuple[str, ...]   # clés possédées, retirées par MSI
    warnings: Tuple[str, ...]


def default_yourcut_spec() -> AssociationSpec:
    """Spec décidée ``.yourcut`` alignée sur yourcut.wxs/identity.json."""
    return AssociationSpec(
        extension="yourcut",
        progid="YourCut.Project",
        description="Projet YourCut AI by Quantum",
        content_type="application/x-yourcut-project",
        exe_file_id="YourCutExe",
        exe_path=r"C:\Program Files\Quantum\YourCut\yourcut-montage.exe",
        icon_id="YourCutProjectIcon.ico",
        icon_source="$(var.IconPath)",
    )


def sister_variant_specs() -> Tuple[AssociationSpec, ...]:
    """Variantes SIMULATION des extensions sœurs (décision non tranchée).

    Les Id de File (``YourCutEffetsExe``/``YourCutAudioExe``) sont des
    placeholders : le fragment généré par build-installer.ps1 nomme les
    composants des modules Effets/Audio, non vérifiés ici.
    """
    return (
        AssociationSpec(
            extension="yourcut-effets",
            progid="YourCut.Effects",
            description="Composition d'effets YourCut",
            content_type="application/x-yourcut-effects",
            exe_file_id="YourCutEffetsExe",
            exe_path=r"C:\Program Files\Quantum\YourCut\yourcut-effets.exe",
            icon_id="YourCutEffectsIcon.ico",
            icon_source="$(var.IconPath)",
        ),
        AssociationSpec(
            extension="yourcut-audio",
            progid="YourCut.Audio",
            description="Session audio YourCut",
            content_type="application/x-yourcut-audio",
            exe_file_id="YourCutAudioExe",
            exe_path=r"C:\Program Files\Quantum\YourCut\yourcut-audio.exe",
            icon_id="YourCutAudioIcon.ico",
            icon_source="$(var.IconPath)",
        ),
    )


def _check_windows_absolute_path(path: str, what: str, suffix: str) -> None:
    if not path or path != path.strip():
        raise AssocError(f"{what} manquant ou entouré d'espaces: {path!r}")
    if '"' in path or any(ord(c) < 0x20 for c in path):
        raise AssocError(f"{what} contient un caractère interdit: {path!r}")
    if "/" in path:
        raise AssocError(f"{what} avec '/' refusé (séparateur Windows '\\'): {path!r}")
    if "%" in path:
        raise AssocError(f"{what} avec variable %…% refusé (non résolu): {path!r}")
    if path.startswith("\\\\"):
        raise AssocError(f"{what} UNC refusé (exe distant exécuté au "
                         f"double-clic): {path!r}")
    if not _DRIVE_PATH_RE.match(path):
        raise AssocError(f"{what} relatif refusé, chemin absolu exigé: {path!r}")
    parts = [p for p in path.split("\\") if p]
    if ".." in parts or "." in parts:
        raise AssocError(f"{what} avec composant '.'/'..' refusé: {path!r}")
    if not path.lower().endswith(suffix):
        raise AssocError(f"{what} doit se terminer par {suffix}: {path!r}")


def validate_spec(spec: AssociationSpec) -> None:
    """Valide une spec, fail-closed. Lève :class:`AssocError` au 1er écart."""
    ext = spec.extension
    if not ext or ext.startswith(".") or not _EXTENSION_RE.match(ext):
        raise AssocError(
            f"extension malformée (sans point, [a-z0-9-], pas de tiret "
            f"en bord): {ext!r}")
    if not _PROGID_RE.match(spec.progid or ""):
        raise AssocError(f"ProgId malformé (Vendor.App[.Sub]): {spec.progid!r}")
    if not spec.description or not spec.description.strip() \
            or any(ord(c) < 0x20 for c in spec.description):
        raise AssocError(f"description manquante/invalide: {spec.description!r}")
    if not _CONTENT_TYPE_RE.match(spec.content_type or ""):
        raise AssocError(f"ContentType malformé: {spec.content_type!r}")
    if not _WIX_ID_RE.match(spec.exe_file_id or ""):
        raise AssocError(f"exe_file_id (Id WiX) malformé: {spec.exe_file_id!r}")
    _check_windows_absolute_path(spec.exe_path, "exe_path", ".exe")
    # Icône ProgId : obligatoire, Id distinct de l'ARP (WIX0094).
    if not spec.icon_id or not _WIX_ID_RE.match(spec.icon_id):
        raise AssocError(f"icône ProgId manquante ou Id malformé: {spec.icon_id!r}")
    if spec.icon_id == ARP_ICON_ID:
        raise AssocError(
            f"icône ProgId en collision avec l'icône ARP {ARP_ICON_ID!r} "
            "(hypothèse WIX0094) : Id dédié exigé")
    if not spec.icon_source:
        raise AssocError("icône ProgId manquante : icon_source vide")
    if not _ICON_VAR_RE.match(spec.icon_source):
        _check_windows_absolute_path(spec.icon_source, "icon_source", ".ico")
    # Verb open : obligatoire, argument exactement "%1" quoté.
    if not spec.verb_id:
        raise AssocError("Verb absent : pas de shell\\open\\command, "
                         "double-clic sans commande (défaut P1-A actuel)")
    if spec.verb_id != "open":
        raise AssocError(f"Verb Id doit être 'open': {spec.verb_id!r}")
    if not spec.verb_command or not spec.verb_command.strip():
        raise AssocError("Verb Command (libellé) manquant")
    if spec.verb_argument != '"%1"':
        raise AssocError(
            f"argument Verb non quoté ou différent de '\"%1\"': "
            f"{spec.verb_argument!r} (un chemin avec espaces casserait "
            "la commande, %* ouvrirait tous les fichiers)")


def validate_collection(specs: Iterable[AssociationSpec]) -> None:
    """Valide un ensemble : doublons ProgId/extension/icône refusés."""
    specs = list(specs)
    if not specs:
        raise AssocError("collection vide : aucune association")
    seen_progid, seen_ext, seen_icon = {}, {}, {}
    for spec in specs:
        validate_spec(spec)
        for label, value, seen in (
                ("ProgId", spec.progid.lower(), seen_progid),
                ("extension", spec.extension.lower(), seen_ext),
                ("icône", spec.icon_id.lower(), seen_icon)):
            if value in seen:
                raise AssocError(f"doublon {label}: {value!r}")
            seen[value] = spec


def build_open_command(exe_path: str) -> str:
    """Modèle ``shell\\open\\command`` : ``"C:\\…\\exe" "%1"``."""
    _check_windows_absolute_path(exe_path, "exe_path", ".exe")
    return f'"{exe_path}" "%1"'


def validate_open_command(command: str) -> str:
    """Valide une commande d'ouverture ; retourne le chemin exe.

    Refuse : exe non quoté (ambigu dès qu'un espace traîne), ``%1``
    non quoté/absent, ``%*``, chemin relatif, arguments surnuméraires.
    """
    if not command or command != command.strip():
        raise AssocError(f"commande vide ou entourée d'espaces: {command!r}")
    match = re.fullmatch(r'"([^"]+)" "%1"', command)
    if not match:
        raise AssocError(
            f'commande non quotée ou malformée, forme exigée '
            f'"<exe absolu>" "%1" : {command!r}')
    exe_path = match.group(1)
    _check_windows_absolute_path(exe_path, "exe de la commande", ".exe")
    return exe_path


def generate_association(spec: AssociationSpec, *, scope: Scope,
                         simulation_only: bool = False) -> GeneratedAssociation:
    """Génère le fragment WiX d'une association, en mémoire.

    ``scope`` est obligatoire et explicite. Une extension sœur
    (décision non tranchée) exige ``simulation_only=True``.
    """
    if not isinstance(scope, Scope):
        raise AssocError(f"périmètre explicite exigé (Scope), reçu: {scope!r}")
    validate_spec(spec)
    if spec.extension in UNDECIDED_EXTENSIONS and not simulation_only:
        raise UndecidedDecisionError(
            f".{spec.extension} : décision d'association NON tranchée "
            "(options A/B/C dans SISTER_DECISION) — génération en "
            "simulation seulement (simulation_only=True)")
    warnings = []
    if simulation_only:
        warnings.append("SIMULATION seulement : ne pas câbler dans "
                        "packaging/ sans décision du coordinateur.")
    if scope is Scope.PER_USER and spec.exe_path.lower().startswith(
            ("c:\\program files\\", "c:\\program files (x86)\\")):
        warnings.append(
            "perUser mais exe sous Program Files : incohérent sans "
            "élévation (tension audit §1) — chemin d'installation "
            "per-user à définir avant câblage.")
    if scope is Scope.PER_MACHINE:
        warnings.append(
            "perMachine : écriture HKLM, élévation requise à "
            "l'installation (à constater sur Windows réel, P1-F).")
    if scope is Scope.PER_USER_OR_MACHINE:
        warnings.append(
            "perUserOrMachine : racine Classes résolue à l'installation "
            "(HKLM si ALLUSERS, HKCU sinon) ; les deux portées restent à "
            "prouver sur Windows réel (P1-F), tension Program Files "
            "signalée par l'audit §1.")
    icon_wix = (f'<Icon Id={quoteattr(spec.icon_id)} '
                f'SourceFile={quoteattr(spec.icon_source)} />')
    progid_wix = (
        f'<ProgId Id={quoteattr(spec.progid)} '
        f'Description={quoteattr(spec.description)} '
        f'Icon={quoteattr(spec.icon_id)}>\n'
        f'  <Extension Id={quoteattr(spec.extension)} '
        f'ContentType={quoteattr(spec.content_type)} />\n'
        f'  <Verb Id="open" Command={quoteattr(spec.verb_command)} '
        f'TargetFile={quoteattr(spec.exe_file_id)} '
        f'Argument="&quot;%1&quot;" />\n'
        f'</ProgId>')
    fragment_wix = (
        f'<!-- Association .{spec.extension} — périmètre {scope.value} '
        f'({scope.registry_root})'
        f'{" — SIMULATION, décision non tranchée" if simulation_only else ""} -->\n'
        f'<!-- Au niveau Package, à côté de l\'icône ARP {ARP_ICON_ID} : -->\n'
        f'{icon_wix}\n'
        f'<!-- Dans le composant du File {spec.exe_file_id} '
        f'(cycle de vie lié à l\'exe, nettoyage MSI à la désinstallation) : -->\n'
        f'{progid_wix}')
    root = scope.registry_root.split(" (")[0]
    uninstall_keys = (
        f"{root}\\.{spec.extension}",
        f"{root}\\{spec.progid}",
        f"{root}\\{spec.progid}\\DefaultIcon",
        f"{root}\\{spec.progid}\\shell\\open\\command",
    )
    warnings.append(
        "Désinstallation : MSI retire les clés possédées ci-dessus ; ne "
        "jamais supprimer le UserChoice de l'utilisateur (choix d'app "
        "par défaut géré par Windows, hors MSI).")
    return GeneratedAssociation(
        spec=spec, scope=scope, simulation_only=simulation_only,
        icon_wix=icon_wix, progid_wix=progid_wix, fragment_wix=fragment_wix,
        open_command=build_open_command(spec.exe_path),
        registry_root=scope.registry_root,
        uninstall_keys=uninstall_keys, warnings=tuple(warnings))


def generate_collection(specs: Iterable[AssociationSpec], *, scope: Scope,
                        simulation_only: bool = False
                        ) -> Tuple[GeneratedAssociation, ...]:
    specs = list(specs)
    validate_collection(specs)
    return tuple(generate_association(s, scope=scope,
                                      simulation_only=simulation_only)
                 for s in specs)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def validate_wix_fragment(xml_text: str) -> Tuple[str, ...]:
    """Valide un fragment WiX injecté ; retourne les ProgId trouvés.

    Garde prototype pour un futur ``packaging/validate.py`` (non câblé) :
    chaque ProgId doit porter Extension, Verb ``open`` argument
    ``"%1"`` et icône déclarée par un ``Icon`` d'Id distinct de l'ARP.
    Le fragment actuel de yourcut.wxs (sans Verb ni icône) est refusé.
    """
    if not xml_text or not xml_text.strip():
        raise AssocError("fragment WiX vide")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise AssocError(f"fragment WiX illisible (XML): {exc}") from exc
    icon_ids = [el.get("Id") for el in root.iter() if _local(el.tag) == "Icon"]
    if len({i.lower() for i in icon_ids if i}) != len([i for i in icon_ids if i]):
        raise AssocError("doublon d'Id Icon dans le fragment")
    progids = [el for el in root.iter() if _local(el.tag) == "ProgId"]
    if not progids:
        raise AssocError("aucun ProgId dans le fragment")
    seen, seen_ext, found = set(), set(), []
    for progid in progids:
        pid = progid.get("Id") or ""
        if not _PROGID_RE.match(pid):
            raise AssocError(f"ProgId malformé dans le fragment: {pid!r}")
        if pid.lower() in seen:
            raise AssocError(f"doublon ProgId dans le fragment: {pid!r}")
        seen.add(pid.lower())
        found.append(pid)
        icon = progid.get("Icon")
        if not icon:
            raise AssocError(f"icône ProgId manquante pour {pid!r} "
                             "(défaut P1-A actuel)")
        if icon == ARP_ICON_ID:
            raise AssocError(f"icône ProgId {pid!r} en collision avec "
                             f"l'ARP {ARP_ICON_ID!r} (hypothèse WIX0094)")
        if icon not in icon_ids:
            raise AssocError(f"icône ProgId {icon!r} non déclarée par un "
                             f"<Icon> du fragment ({pid!r})")
        extensions = [el for el in progid if _local(el.tag) == "Extension"]
        if not extensions:
            raise AssocError(f"Extension absente sous {pid!r}")
        for ext in extensions:
            ext_id = (ext.get("Id") or "").lower()
            if ext_id in seen_ext:
                raise AssocError(f"doublon extension dans le fragment: {ext_id!r}")
            seen_ext.add(ext_id)
            if not _EXTENSION_RE.match(ext.get("Id") or ""):
                raise AssocError(f"extension malformée dans le fragment: "
                                 f"{ext.get('Id')!r}")
            if not _CONTENT_TYPE_RE.match(ext.get("ContentType") or ""):
                raise AssocError(f"ContentType malformé sous {pid!r}: "
                                 f"{ext.get('ContentType')!r}")
        verbs = [el for el in progid if _local(el.tag) == "Verb"]
        if not verbs:
            raise AssocError(f"Verb absent sous {pid!r} : pas de "
                             "shell\\open\\command (défaut P1-A actuel)")
        open_verbs = [v for v in verbs if v.get("Id") == "open"]
        if len(open_verbs) != 1:
            raise AssocError(f"exactement un Verb 'open' exigé sous "
                             f"{pid!r}, trouvé {len(open_verbs)}")
        verb = open_verbs[0]
        if verb.get("Argument") != '"%1"':
            raise AssocError(f"argument Verb non quoté sous {pid!r}: "
                             f"{verb.get('Argument')!r}")
        if not verb.get("TargetFile"):
            raise AssocError(f"Verb sans TargetFile sous {pid!r}")
        if not (verb.get("Command") or "").strip():
            raise AssocError(f"Verb sans Command (libellé) sous {pid!r}")
    return tuple(found)

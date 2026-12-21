"""Contrat simulé « moteurs séparés » — logique pure, aucun exécutable lancé.

Prototype catalogue YourCut AI by Quantum. Ce module ne lance, ne cherche
et ne sonde aucun binaire : il valide un manifeste moteur déclaré, une
demande typée et produit un *plan* d'exécution simulé (argv sans shell,
environnement minimal, timeout et plafonds bornés). L'exécution réelle,
le confinement processus (G1) et la vérification des binaires réels sont
hors périmètre et restent non vérifiés ici.

Règles héritées de la synthèse P0/P1 (MLT/processus) :
- moteurs GPL/AGPL/LGPL uniquement en processus séparé, jamais de code
  copié ni de liaison dans le processus hôte ;
- aucun argument libre : seuls les champs typés déclarés par opération ;
- aucun chemin brut : seuls des ``asset_id``/``output_id`` résolus dans
  la racine confinée du job ;
- timeout et plafonds finis et plafonnés (un ``NaN`` ne doit jamais
  désactiver une limite, trou ``_proc`` signalé par la synthèse) ;
- environnement minimal construit de zéro, jamais hérité du parent.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

# ---------------------------------------------------------------- constantes

#: Licences connues acceptées pour un moteur séparé. Toute autre chaîne
#: (inconnue, inventée, ``proprietary``, vide…) est refusée : on ne devine
#: jamais une licence. L'ajout d'une licence exige une relecture datée.
LICENCES_CONNUES = frozenset(
    {
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
    }
)

SEPARATION_PROCESSUS = "processus_separe"

TIMEOUT_MAX_S = 3600.0  # plafond synthèse P0 MLT/processus
TIMEOUT_MIN_S = 0.1
CAP_STDOUT_MAX = 10 * 1024 * 1024
CAP_STDERR_MAX = 10 * 1024 * 1024
CAP_SORTIE_FICHIER_MAX = 16 * 1024 * 1024 * 1024
MAX_OPERATIONS = 32
MAX_CHAMPS = 64
MAX_TEXTE = 512

#: Extensions média admises pour un asset déclaré (allowlist, pas denylist).
EXTENSIONS_ASSET = frozenset(
    {".mp4", ".mov", ".mkv", ".webm", ".wav", ".mp3", ".flac", ".ogg",
     ".png", ".jpg", ".jpeg", ".webp", ".srt", ".vtt", ".ass", ".mlt",
     ".blend", ".json"}
)

#: Seules clés d'environnement qu'une demande peut ajuster, et seulement
#: vers des valeurs d'une liste fermée. PATH/HOME/TMPDIR sont imposés.
ENV_AJUSTABLE = {
    "LANG": frozenset({"C.UTF-8", "fr_FR.UTF-8", "en_US.UTF-8"}),
    "LC_ALL": frozenset({"C.UTF-8", "fr_FR.UTF-8", "en_US.UTF-8"}),
    "TZ": frozenset({"UTC"}),
}

_CLES_DEMANDE = frozenset(
    {"engine_id", "operation", "job_id", "arguments", "timeout_s",
     "stdout_max_bytes", "stderr_max_bytes", "output_max_bytes",
     "env", "binaire_observe"}
)

_RE_ID = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_RE_ASSET_ID = re.compile(r"^asset_[0-9a-f]{16,64}$")
_RE_OUTPUT_ID = re.compile(r"^output_[0-9a-f]{16,64}$")
_RE_JOB_ID = re.compile(r"^job_[0-9a-f]{16,64}$")
_RE_VERSION = re.compile(
    r"^\d+\.\d+\.\d+"
    r"(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
    r"(?:\+[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?$"
)
_RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_RE_EXECUTABLE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_RE_NOM_FICHIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_METACHARS_SHELL = frozenset(";&|$`\\<>\n\r\0\"'(){}[]!*?~#")


class RefusContrat(ValueError):
    """Refus fail-closed, avec un code stable testable."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _refus(code: str, detail: str = "") -> RefusContrat:
    return RefusContrat(code, detail)


def _est_nombre_fini(valeur: object) -> bool:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return False
    try:
        return math.isfinite(float(valeur))
    except OverflowError:  # entier géant : refus, jamais d'exception fuyante
        return False


# ------------------------------------------------------------ champs typés

_TYPES_CHAMP = frozenset(
    {"asset_id", "output_id", "entier", "reel", "booleen", "enum", "texte_borne"}
)


@dataclass(frozen=True)
class Champ:
    """Un argument typé déclaré. Aucun champ = aucun argument libre."""

    nom: str
    type: str
    requis: bool = True
    minimum: float | None = None
    maximum: float | None = None
    choix: tuple[str, ...] = ()
    longueur_max: int = MAX_TEXTE

    def __post_init__(self) -> None:
        if not isinstance(self.nom, str) or not _RE_ID.fullmatch(self.nom):
            raise _refus("champ_nom_invalide", repr(self.nom))
        if self.type not in _TYPES_CHAMP:
            raise _refus("champ_type_inconnu", repr(self.type))
        if not isinstance(self.requis, bool):
            raise _refus("champ_requis_invalide", self.nom)
        if not isinstance(self.choix, tuple):
            raise _refus("champ_choix_invalide", self.nom)
        for borne in (self.minimum, self.maximum):
            if borne is not None and not _est_nombre_fini(borne):
                raise _refus("champ_borne_non_finie", self.nom)
        if (
            self.minimum is not None
            and self.maximum is not None
            and self.minimum > self.maximum
        ):
            raise _refus("champ_bornes_inversees", self.nom)
        if self.type == "enum":
            if not self.choix or len(set(self.choix)) != len(self.choix):
                raise _refus("champ_enum_invalide", self.nom)
            for c in self.choix:
                if not isinstance(c, str) or not _RE_ID.fullmatch(c):
                    raise _refus("champ_enum_choix_invalide", repr(c))
        elif self.choix:
            raise _refus("champ_choix_hors_enum", self.nom)
        if (
            isinstance(self.longueur_max, bool)
            or not isinstance(self.longueur_max, int)
            or not (1 <= self.longueur_max <= MAX_TEXTE)
        ):
            raise _refus("champ_longueur_invalide", self.nom)


@dataclass(frozen=True)
class Operation:
    nom: str
    champs: tuple[Champ, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.nom, str) or not _RE_ID.fullmatch(self.nom):
            raise _refus("operation_nom_invalide", repr(self.nom))
        if not isinstance(self.champs, tuple) or not all(
            isinstance(c, Champ) for c in self.champs
        ):
            raise _refus("operation_champs_invalides", self.nom)
        if len(self.champs) > MAX_CHAMPS:
            raise _refus("operation_trop_de_champs", self.nom)
        noms = [c.nom for c in self.champs]
        if len(set(noms)) != len(noms):
            raise _refus("operation_champ_duplique", self.nom)


# ----------------------------------------------------------------- manifeste


@dataclass(frozen=True)
class ManifesteMoteur:
    """Déclaration épinglée d'un moteur séparé.

    ``version_epinglee`` est exacte (jamais ``latest``, une plage ou un
    joker) et ``sha256_binaire`` épingle le binaire attendu. Les sources
    et la notice doivent être incluses (obligations GPL/AGPL/LGPL) ;
    ``code_copie`` doit rester ``False`` et la séparation un processus.
    """

    engine_id: str
    licence_spdx: str
    version_epinglee: str
    sha256_binaire: str
    executable: str
    operations: tuple[Operation, ...]
    separation: str = SEPARATION_PROCESSUS
    code_copie: bool = False
    sources_incluses: bool = False
    notice_incluse: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.engine_id, str) or not _RE_ID.fullmatch(self.engine_id):
            raise _refus("engine_id_invalide", repr(self.engine_id))
        if self.licence_spdx not in LICENCES_CONNUES:
            raise _refus("licence_inconnue", repr(self.licence_spdx))
        if self.separation != SEPARATION_PROCESSUS or self.code_copie is not False:
            raise _refus("separation_non_conforme", self.engine_id)
        if self.sources_incluses is not True or self.notice_incluse is not True:
            raise _refus("sources_ou_notice_absentes", self.engine_id)
        if not isinstance(self.version_epinglee, str) or not _RE_VERSION.fullmatch(
            self.version_epinglee
        ):
            raise _refus("version_non_epinglee", repr(self.version_epinglee))
        if (
            not isinstance(self.sha256_binaire, str)
            or not _RE_SHA256.fullmatch(self.sha256_binaire)
            or set(self.sha256_binaire) == {"0"}
        ):
            raise _refus("hash_binaire_invalide", self.engine_id)
        if (
            not isinstance(self.executable, str)
            or not _RE_EXECUTABLE.fullmatch(self.executable)
            or ".." in self.executable
        ):
            raise _refus("executable_invalide", repr(self.executable))
        if (
            not isinstance(self.operations, tuple)
            or not self.operations
            or len(self.operations) > MAX_OPERATIONS
            or not all(isinstance(o, Operation) for o in self.operations)
        ):
            raise _refus("operations_invalides", self.engine_id)
        noms = [o.nom for o in self.operations]
        if len(set(noms)) != len(noms):
            raise _refus("operation_dupliquee", self.engine_id)

    def operation(self, nom: object) -> Operation:
        for op in self.operations:
            if op.nom == nom:
                return op
        raise _refus("operation_non_declaree", repr(nom))


class RegistreMoteurs:
    """Moteurs déclarés. Un moteur absent du registre est refusé."""

    def __init__(self) -> None:
        self._moteurs: dict[str, ManifesteMoteur] = {}

    def declarer(self, manifeste: ManifesteMoteur) -> None:
        if not isinstance(manifeste, ManifesteMoteur):
            raise _refus("manifeste_type_invalide", type(manifeste).__name__)
        if manifeste.engine_id in self._moteurs:
            raise _refus("moteur_deja_declare", manifeste.engine_id)
        self._moteurs[manifeste.engine_id] = manifeste

    def obtenir(self, engine_id: object) -> ManifesteMoteur:
        if not isinstance(engine_id, str) or engine_id not in self._moteurs:
            raise _refus("moteur_non_declare", repr(engine_id))
        return self._moteurs[engine_id]


# -------------------------------------------------------------------- assets


@dataclass(frozen=True)
class AssetDeclare:
    asset_id: str
    nom_fichier: str  # basename seul, extension en allowlist

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not _RE_ASSET_ID.fullmatch(self.asset_id):
            raise _refus("asset_id_invalide", repr(self.asset_id))
        nom = self.nom_fichier
        if (
            not isinstance(nom, str)
            or not _RE_NOM_FICHIER.fullmatch(nom)
            or ".." in nom
        ):
            raise _refus("asset_nom_invalide", repr(nom))
        point = nom.rfind(".")
        if point <= 0 or nom[point:].lower() not in EXTENSIONS_ASSET:
            raise _refus("asset_extension_refusee", nom)


class RegistreAssets:
    """Résolution confinée : asset_id -> chemin relatif dans le job.

    Aucun chemin fourni par l'appelant n'est accepté ; le chemin produit
    est construit ici, segment par segment, sous ``job/<job_id>/assets``.
    La réalité du système de fichiers (symlinks, hardlinks, TOCTOU)
    n'est pas exercée par ce prototype.
    """

    def __init__(self) -> None:
        self._assets: dict[str, AssetDeclare] = {}

    def declarer(self, asset: AssetDeclare) -> None:
        if not isinstance(asset, AssetDeclare):
            raise _refus("asset_type_invalide", type(asset).__name__)
        if asset.asset_id in self._assets:
            raise _refus("asset_deja_declare", asset.asset_id)
        self._assets[asset.asset_id] = asset

    def resoudre(self, job_id: str, asset_id: object) -> str:
        if not isinstance(asset_id, str) or not _RE_ASSET_ID.fullmatch(asset_id):
            raise _refus("asset_id_invalide", repr(asset_id))
        asset = self._assets.get(asset_id)
        if asset is None:
            raise _refus("asset_non_declare", asset_id)
        return f"job/{job_id}/assets/{asset.asset_id}/{asset.nom_fichier}"


# ---------------------------------------------------------------------- plan


@dataclass(frozen=True)
class PlanExecutionSimule:
    """Plan validé, jamais exécuté par ce module."""

    engine_id: str
    operation: str
    licence_spdx: str
    version_epinglee: str
    sha256_binaire: str
    argv: tuple[str, ...]
    shell: bool
    cwd_confine: str
    environnement: Mapping[str, str]
    timeout_s: float
    stdout_max_bytes: int
    stderr_max_bytes: int
    output_max_bytes: int
    kill_groupe: bool = True
    drain_borne: bool = True
    execute: bool = field(default=False, init=False)


def _valider_timeout(valeur: object) -> float:
    if not _est_nombre_fini(valeur):
        # Couvre NaN, +/-inf, bool, str, None : jamais de limite désactivée.
        raise _refus("timeout_non_fini", repr(valeur))
    timeout = float(valeur)  # type: ignore[arg-type]
    if not (TIMEOUT_MIN_S <= timeout <= TIMEOUT_MAX_S):
        raise _refus("timeout_hors_bornes", repr(valeur))
    return timeout


def _valider_cap(valeur: object, plafond: int, code: str) -> int:
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        raise _refus(code, repr(valeur))
    if not (1 <= valeur <= plafond):
        raise _refus(code, repr(valeur))
    return valeur


def _environnement_minimal(job_id: str, ajustements: object) -> Mapping[str, str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": f"job/{job_id}/home",
        "TMPDIR": f"job/{job_id}/tmp",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TZ": "UTC",
    }
    if ajustements is None:
        return MappingProxyType(env)
    if not isinstance(ajustements, Mapping):
        raise _refus("env_type_invalide", type(ajustements).__name__)
    for cle, valeur in ajustements.items():
        # Toute clé hors liste fermée est refusée, secrets compris :
        # l'environnement parent n'est jamais hérité ni recopié.
        if (
            not isinstance(cle, str)
            or not isinstance(valeur, str)
            or cle not in ENV_AJUSTABLE
            or valeur not in ENV_AJUSTABLE[cle]
        ):
            raise _refus("env_cle_refusee", repr(cle))
        env[cle] = valeur  # type: ignore[assignment]
    return MappingProxyType(env)


def _rendre_champ(
    champ: Champ, valeur: object, job_id: str, assets: RegistreAssets
) -> str:
    nom = champ.nom
    if champ.type == "asset_id":
        return assets.resoudre(job_id, valeur)
    if champ.type == "output_id":
        if not isinstance(valeur, str) or not _RE_OUTPUT_ID.fullmatch(valeur):
            raise _refus("output_id_invalide", repr(valeur))
        return f"job/{job_id}/output/{valeur}"
    if champ.type == "booleen":
        if not isinstance(valeur, bool):
            raise _refus("argument_type_invalide", nom)
        return "true" if valeur else "false"
    if champ.type == "entier":
        if isinstance(valeur, bool) or not isinstance(valeur, int):
            raise _refus("argument_type_invalide", nom)
        if champ.minimum is not None and valeur < champ.minimum:
            raise _refus("argument_hors_bornes", nom)
        if champ.maximum is not None and valeur > champ.maximum:
            raise _refus("argument_hors_bornes", nom)
        return str(valeur)
    if champ.type == "reel":
        if not _est_nombre_fini(valeur):
            raise _refus("argument_non_fini", nom)
        reel = float(valeur)  # type: ignore[arg-type]
        if champ.minimum is not None and reel < champ.minimum:
            raise _refus("argument_hors_bornes", nom)
        if champ.maximum is not None and reel > champ.maximum:
            raise _refus("argument_hors_bornes", nom)
        return repr(reel)
    if champ.type == "enum":
        if valeur not in champ.choix:
            raise _refus("argument_enum_refuse", nom)
        return str(valeur)
    # texte_borne : jamais un chemin, jamais une option, jamais du shell.
    if not isinstance(valeur, str) or not valeur:
        raise _refus("argument_type_invalide", nom)
    if len(valeur) > champ.longueur_max:
        raise _refus("argument_trop_long", nom)
    if (
        valeur.startswith("-")
        or "/" in valeur
        or "\\" in valeur
        or ".." in valeur
        or "://" in valeur
        or any(
            c in _METACHARS_SHELL or ord(c) < 0x20 or ord(c) == 0x7F
            for c in valeur
        )
    ):
        raise _refus("argument_texte_refuse", nom)
    return valeur


def construire_plan(
    demande: object,
    moteurs: RegistreMoteurs,
    assets: RegistreAssets,
) -> PlanExecutionSimule:
    """Valide une demande fermée et produit le plan simulé.

    Toute clé inconnue au niveau demande ou arguments est un argument
    libre et est refusée (``argv``, ``command``, ``shell``, ``cwd``,
    ``kill_groupe``… ne peuvent pas être injectés).
    """
    if not isinstance(demande, Mapping):
        raise _refus("demande_type_invalide", type(demande).__name__)
    inconnues = set(demande) - _CLES_DEMANDE
    if inconnues:
        raise _refus("demande_cle_libre", ",".join(sorted(map(str, inconnues))))

    manifeste = moteurs.obtenir(demande.get("engine_id"))
    operation = manifeste.operation(demande.get("operation"))

    job_id = demande.get("job_id")
    if not isinstance(job_id, str) or not _RE_JOB_ID.fullmatch(job_id):
        raise _refus("job_id_invalide", repr(job_id))

    # Binaire observé (fixture) : doit égaler version + hash épinglés.
    observe = demande.get("binaire_observe")
    if observe is not None:
        if not isinstance(observe, Mapping) or set(observe) != {
            "version",
            "sha256",
        }:
            raise _refus("binaire_observe_invalide", repr(observe))
        if observe["version"] != manifeste.version_epinglee:
            raise _refus("version_observee_differente", repr(observe["version"]))
        if observe["sha256"] != manifeste.sha256_binaire:
            raise _refus("hash_observe_different", manifeste.engine_id)

    arguments = demande.get("arguments", {})
    if not isinstance(arguments, Mapping):
        raise _refus("arguments_type_invalide", type(arguments).__name__)
    declares = {c.nom: c for c in operation.champs}
    libres = set(arguments) - set(declares)
    if libres:
        raise _refus("argument_libre", ",".join(sorted(map(str, libres))))

    argv: list[str] = [manifeste.executable, operation.nom]
    for champ in operation.champs:
        if champ.nom not in arguments:
            if champ.requis:
                raise _refus("argument_requis_absent", champ.nom)
            continue
        rendu = _rendre_champ(champ, arguments[champ.nom], job_id, assets)
        argv.append(f"--{champ.nom}={rendu}")

    timeout = _valider_timeout(demande.get("timeout_s"))
    stdout_cap = _valider_cap(
        demande.get("stdout_max_bytes"), CAP_STDOUT_MAX, "cap_stdout_invalide"
    )
    stderr_cap = _valider_cap(
        demande.get("stderr_max_bytes"), CAP_STDERR_MAX, "cap_stderr_invalide"
    )
    output_cap = _valider_cap(
        demande.get("output_max_bytes"),
        CAP_SORTIE_FICHIER_MAX,
        "cap_sortie_invalide",
    )
    env = _environnement_minimal(job_id, demande.get("env"))

    return PlanExecutionSimule(
        engine_id=manifeste.engine_id,
        operation=operation.nom,
        licence_spdx=manifeste.licence_spdx,
        version_epinglee=manifeste.version_epinglee,
        sha256_binaire=manifeste.sha256_binaire,
        argv=tuple(argv),
        shell=False,
        cwd_confine=f"job/{job_id}/work",
        environnement=env,
        timeout_s=timeout,
        stdout_max_bytes=stdout_cap,
        stderr_max_bytes=stderr_cap,
        output_max_bytes=output_cap,
    )


# ------------------------------------------------------------------ fixtures


def _hash_fixture(nom: str) -> str:
    """Hash de fixture déterministe — ne correspond à aucun binaire réel."""
    return hashlib.sha256(f"fixture-yourcut-{nom}".encode()).hexdigest()


def manifestes_fixtures() -> tuple[ManifesteMoteur, ...]:
    """Fixtures MLT/Blender/OBS/Kdenlive : versions et hash fictifs.

    Elles illustrent le contrat ; elles ne prouvent ni une version
    réelle, ni un binaire, ni une licence vérifiée sur source officielle.
    """
    commun = dict(
        separation=SEPARATION_PROCESSUS,
        code_copie=False,
        sources_incluses=True,
        notice_incluse=True,
    )
    return (
        ManifesteMoteur(
            engine_id="mlt",
            licence_spdx="LGPL-2.1-or-later",
            version_epinglee="1.0.0-fixture",
            sha256_binaire=_hash_fixture("mlt"),
            executable="melt",
            operations=(
                Operation(
                    "probe",
                    (Champ("source", "asset_id"),),
                ),
                Operation(
                    "render",
                    (
                        Champ("source", "asset_id"),
                        Champ("sortie", "output_id"),
                        Champ("largeur", "entier", minimum=16, maximum=7680),
                        Champ("hauteur", "entier", minimum=16, maximum=4320),
                        Champ("fps", "reel", minimum=1, maximum=240),
                        Champ(
                            "profil",
                            "enum",
                            choix=("brouillon", "final"),
                        ),
                    ),
                ),
            ),
            **commun,
        ),
        ManifesteMoteur(
            engine_id="blender",
            licence_spdx="GPL-3.0-or-later",
            version_epinglee="1.0.0-fixture",
            sha256_binaire=_hash_fixture("blender"),
            executable="blender",
            operations=(
                Operation(
                    "render_frame",
                    (
                        Champ("scene", "asset_id"),
                        Champ("sortie", "output_id"),
                        Champ("frame", "entier", minimum=0, maximum=1_000_000),
                        Champ("samples", "entier", minimum=1, maximum=4096),
                    ),
                ),
            ),
            **commun,
        ),
        ManifesteMoteur(
            engine_id="obs",
            licence_spdx="GPL-2.0-or-later",
            version_epinglee="1.0.0-fixture",
            sha256_binaire=_hash_fixture("obs"),
            executable="obs",
            operations=(
                Operation(
                    "record",
                    (
                        Champ("sortie", "output_id"),
                        Champ("duree_s", "entier", minimum=1, maximum=3600),
                        Champ("micro", "booleen", requis=False),
                    ),
                ),
            ),
            **commun,
        ),
        ManifesteMoteur(
            engine_id="kdenlive",
            licence_spdx="GPL-3.0-only",
            version_epinglee="1.0.0-fixture",
            sha256_binaire=_hash_fixture("kdenlive"),
            executable="kdenlive",
            operations=(
                Operation(
                    "render",
                    (
                        Champ("projet", "asset_id"),
                        Champ("sortie", "output_id"),
                        Champ("libelle", "texte_borne", requis=False,
                              longueur_max=64),
                    ),
                ),
            ),
            **commun,
        ),
    )


def registre_fixtures() -> tuple[RegistreMoteurs, RegistreAssets]:
    moteurs = RegistreMoteurs()
    for manifeste in manifestes_fixtures():
        moteurs.declarer(manifeste)
    assets = RegistreAssets()
    assets.declarer(AssetDeclare("asset_" + "a" * 16, "clip.mp4"))
    assets.declarer(AssetDeclare("asset_" + "b" * 16, "scene.blend"))
    assets.declarer(AssetDeclare("asset_" + "c" * 16, "projet.mlt"))
    return moteurs, assets

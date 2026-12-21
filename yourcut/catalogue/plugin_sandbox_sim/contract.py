"""Contrat simulé « sandbox plugins/effets tiers » — logique pure.

Prototype catalogue YourCut AI by Quantum. Ce module ne télécharge,
n'installe, ne charge et n'exécute **aucun code tiers** : il valide un
manifeste déclaré (signature, licence, capacités, limites), une demande
d'installation et une demande d'invocation, puis produit des *décisions*
et un *plan* simulés (``installe=False``, ``execute=False``).

Règles du contrat :

- signature Ed25519 obligatoire, signataire épinglé dans un registre de
  confiance de l'hôte, empreinte du manifeste canonique et hash du paquet
  liés à la signature ; sans vérificateur cryptographique fourni par
  l'hôte, refus par défaut (ce prototype ne fait aucune cryptographie
  réelle et ne prétend pas vérifier une signature) ;
- licence SPDX dans une liste fermée connue ; inconnue, propriétaire ou
  inventée ⇒ refus, on ne devine jamais une licence ; copyleft ⇒ sources
  et notice obligatoires, GPL/AGPL ⇒ processus séparé uniquement ;
- capacités en liste fermée bornée : aucun réseau, aucun fichier libre,
  aucun processus/shell, aucun secret, aucune installation/mise à jour
  par le plugin ; seuls des ``asset_id`` en lecture et un ``output_id``
  en écriture, résolus par l'hôte, jamais un chemin ou une URL ;
- limites de ressources finies et plafonnées (CPU, mémoire, timeout,
  sortie, journal, cache, taille de paquet) : ``NaN``/``inf``/booléen
  ne désactivent jamais une limite ;
- installation par une IA interdite par défaut : il faut à la fois un
  opt-in explicite de la politique de l'hôte **et** une approbation
  humaine exacte (plugin, version, hash, capacités), à usage unique et
  de courte durée ; l'installation automatique (acteur système) est
  toujours refusée dans ce prototype ;
- formats de paquet fermés (``wasm``, ``declaratif_json``) : aucun code
  natif (``.so``/``.dll``/``.dylib``/``.exe``), aucun script
  (``.py``/``.js``/``.sh``), aucune dépendance transitive en v1.

Hors périmètre, donc non vérifiés ici : vérification Ed25519 réelle,
isolation réelle (runtime Wasm/processus, mémoire, CPU, système de
fichiers), extraction d'archive, magasin de plugins, interface
d'approbation, valeur juridique des licences.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Mapping

# ---------------------------------------------------------------- constantes

#: Licences connues, par catégorie. Toute autre chaîne est refusée.
LICENCES_PERMISSIVES = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib"}
)
LICENCES_COPYLEFT_FAIBLE = frozenset(
    {"MPL-2.0", "LGPL-2.1-or-later", "LGPL-3.0-or-later"}
)
LICENCES_COPYLEFT_FORT = frozenset(
    {"GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only",
     "GPL-3.0-or-later", "AGPL-3.0-only", "AGPL-3.0-or-later"}
)
LICENCES_CONNUES = (
    LICENCES_PERMISSIVES | LICENCES_COPYLEFT_FAIBLE | LICENCES_COPYLEFT_FORT
)

GENRES = frozenset({"plugin", "effet"})
FORMATS_PAQUET = frozenset({"wasm", "declaratif_json"})
MODES_EXECUTION = frozenset({"sandbox_wasm", "sandbox_declaratif",
                             "processus_separe_sandbox"})
ALGORITHME_SIGNATURE = "ed25519"

#: Seules capacités accordables. Tout le reste est refusé.
CAPACITES_AUTORISEES = frozenset(
    {
        "lire_frame_entree",
        "ecrire_frame_sortie",
        "lire_audio_entree",
        "ecrire_audio_sortie",
        "parametres_types",
        "journal_borne",
        "cache_temporaire_borne",
    }
)
#: Capacités nommées explicitement interdites (code de refus distinct).
CAPACITES_INTERDITES = frozenset(
    {
        "reseau", "fichier_libre", "processus", "shell", "environnement",
        "secret", "camera", "micro", "presse_papier", "installation",
        "mise_a_jour_auto", "code_natif", "peripherique",
    }
)

EXTENSIONS_FICHIER = frozenset(
    {".wasm", ".json", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3",
     ".ogg", ".txt", ".md"}
)

CPU_MS_MAX = 1_000
MEMOIRE_MIO_MAX = 512
TIMEOUT_MS_MAX = 30_000
SORTIE_MAX_OCTETS = 64 * 1024 * 1024
JOURNAL_MAX_OCTETS = 64 * 1024
CACHE_MAX_OCTETS = 16 * 1024 * 1024
PAQUET_MAX_OCTETS = 64 * 1024 * 1024
MAX_FICHIERS = 128
MAX_PARAMETRES = 64
MAX_ASSETS = 32
MAX_TEXTE = 256
DUREE_APPROBATION_MAX_S = 3_600
API_HOTE_MAX = 100

_CLES_SIGNATURE = frozenset(
    {"algorithme", "signataire_id", "key_id", "signature_hex",
     "empreinte_manifeste", "sha256_paquet"}
)
_CLES_DEMANDE_INSTALLATION = frozenset(
    {"acteur_type", "acteur_id", "manifeste", "signature", "approbation",
     "maintenant", "api_hote"}
)
_CLES_DEMANDE_INVOCATION = frozenset(
    {"plugin_id", "point_entree", "parametres", "asset_ids", "output_id",
     "timeout_ms", "memoire_mio"}
)

_RE_ID = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_RE_POINT_ENTREE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_RE_VERSION = re.compile(
    r"^\d+\.\d+\.\d+"
    r"(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
    r"(?:\+[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?$"
)
_RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_RE_SIGNATURE_HEX = re.compile(r"^[0-9a-f]{128}$")  # 64 octets Ed25519
_RE_NOM_FICHIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_RE_ASSET_ID = re.compile(r"^asset_[0-9a-f]{16,64}$")
_RE_OUTPUT_ID = re.compile(r"^output_[0-9a-f]{16,64}$")
_RE_NONCE = re.compile(r"^[0-9a-f]{32,64}$")


class RefusSandbox(ValueError):
    """Refus fail-closed, avec un code stable testable."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _refus(code: str, detail: str = "") -> RefusSandbox:
    return RefusSandbox(code, detail)


def _est_nombre_fini(valeur: object) -> bool:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return False
    try:
        return math.isfinite(float(valeur))
    except OverflowError:  # entier géant : refus, jamais d'exception fuyante
        return False


def _entier_borne(valeur: object, minimum: int, maximum: int,
                  code: str) -> int:
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        raise _refus(code, repr(valeur))
    if not (minimum <= valeur <= maximum):
        raise _refus(code, repr(valeur))
    return valeur


def _hash_valide(valeur: object) -> bool:
    return (
        isinstance(valeur, str)
        and bool(_RE_SHA256.fullmatch(valeur))
        and set(valeur) != {"0"}  # placeholder tout-zéro refusé
    )


# ------------------------------------------------------------- paramètres

_TYPES_PARAMETRE = frozenset(
    {"entier", "reel", "booleen", "enum", "couleur_rgba"}
)


@dataclass(frozen=True)
class Parametre:
    """Paramètre d'effet typé et borné. Aucun texte libre (donc aucun
    chemin, aucune URL, aucun fragment de code déguisé en paramètre)."""

    nom: str
    type: str
    requis: bool = True
    minimum: float | None = None
    maximum: float | None = None
    choix: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.nom, str) or not _RE_ID.fullmatch(self.nom):
            raise _refus("parametre_nom_invalide", repr(self.nom))
        if not isinstance(self.type, str) or self.type not in _TYPES_PARAMETRE:
            raise _refus("parametre_type_inconnu", repr(self.type))
        if not isinstance(self.requis, bool):
            raise _refus("parametre_requis_invalide", self.nom)
        if not isinstance(self.choix, tuple):
            raise _refus("parametre_choix_invalide", self.nom)
        for borne in (self.minimum, self.maximum):
            if borne is not None and not _est_nombre_fini(borne):
                raise _refus("parametre_borne_non_finie", self.nom)
        if (self.minimum is not None and self.maximum is not None
                and self.minimum > self.maximum):
            raise _refus("parametre_bornes_inversees", self.nom)
        if self.type == "enum":
            if not self.choix or not all(
                isinstance(c, str) and _RE_ID.fullmatch(c) for c in self.choix
            ):
                raise _refus("parametre_enum_choix_invalide", self.nom)
            if len(set(self.choix)) != len(self.choix):
                raise _refus("parametre_enum_invalide", self.nom)
            if self.minimum is not None or self.maximum is not None:
                raise _refus("parametre_bornes_hors_numerique", self.nom)
        elif self.choix:
            raise _refus("parametre_choix_hors_enum", self.nom)
        if self.type in ("booleen", "couleur_rgba") and (
            self.minimum is not None or self.maximum is not None
        ):
            raise _refus("parametre_bornes_hors_numerique", self.nom)


@dataclass(frozen=True)
class LimitesRessources:
    """Plafonds obligatoires, finis et plafonnés par le contrat."""

    cpu_ms_par_appel: int
    memoire_mio: int
    timeout_ms: int
    sortie_max_octets: int
    journal_max_octets: int = 0
    cache_max_octets: int = 0

    def __post_init__(self) -> None:
        _entier_borne(self.cpu_ms_par_appel, 1, CPU_MS_MAX, "limite_cpu_invalide")
        _entier_borne(self.memoire_mio, 1, MEMOIRE_MIO_MAX,
                      "limite_memoire_invalide")
        _entier_borne(self.timeout_ms, 10, TIMEOUT_MS_MAX,
                      "limite_timeout_invalide")
        _entier_borne(self.sortie_max_octets, 1, SORTIE_MAX_OCTETS,
                      "limite_sortie_invalide")
        _entier_borne(self.journal_max_octets, 0, JOURNAL_MAX_OCTETS,
                      "limite_journal_invalide")
        _entier_borne(self.cache_max_octets, 0, CACHE_MAX_OCTETS,
                      "limite_cache_invalide")


@dataclass(frozen=True)
class FichierPaquet:
    """Fichier déclaré du paquet : basename seul, jamais un lien."""

    nom: str
    sha256: str
    taille_octets: int
    type_fichier: str = "fichier"

    def __post_init__(self) -> None:
        nom = self.nom
        if (not isinstance(nom, str) or not _RE_NOM_FICHIER.fullmatch(nom)
                or ".." in nom):
            raise _refus("fichier_nom_invalide", repr(nom))
        point = nom.rfind(".")
        if point <= 0 or nom[point:].lower() not in EXTENSIONS_FICHIER:
            raise _refus("fichier_extension_refusee", nom)
        if not _hash_valide(self.sha256):
            raise _refus("fichier_hash_invalide", nom)
        _entier_borne(self.taille_octets, 1, PAQUET_MAX_OCTETS,
                      "fichier_taille_invalide")
        if self.type_fichier != "fichier":
            # Symlink, hardlink, device, fifo… : refusés dès la déclaration.
            raise _refus("fichier_type_refuse", repr(self.type_fichier))


# ---------------------------------------------------------------- manifeste


@dataclass(frozen=True)
class ManifestePlugin:
    """Déclaration épinglée d'un plugin/effet tiers. Gelé, tuples only."""

    plugin_id: str
    genre: str  # "plugin" | "effet"
    version_epinglee: str
    licence_spdx: str
    format_paquet: str  # "wasm" | "declaratif_json"
    mode_execution: str
    point_entree: str
    sha256_paquet: str
    taille_paquet_octets: int
    fichiers: tuple[FichierPaquet, ...]
    capacites: tuple[str, ...]
    parametres: tuple[Parametre, ...]
    limites: LimitesRessources
    api_hote_min: int
    api_hote_max: int
    licence_texte_inclus: bool = False
    notice_incluse: bool = False
    sources_incluses: bool = False
    dependances: tuple[str, ...] = ()
    reseau: bool = False
    acces_fichier_libre: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.plugin_id, str) or not _RE_ID.fullmatch(
            self.plugin_id
        ):
            raise _refus("plugin_id_invalide", repr(self.plugin_id))
        if not isinstance(self.genre, str) or self.genre not in GENRES:
            raise _refus("genre_inconnu", repr(self.genre))
        if not isinstance(self.version_epinglee, str) or not _RE_VERSION.fullmatch(
            self.version_epinglee
        ):
            raise _refus("version_non_epinglee", repr(self.version_epinglee))
        if not isinstance(self.licence_spdx, str) or self.licence_spdx not in LICENCES_CONNUES:
            raise _refus("licence_inconnue", repr(self.licence_spdx))
        if self.licence_texte_inclus is not True or self.notice_incluse is not True:
            raise _refus("licence_ou_notice_absente", self.plugin_id)
        if self.licence_spdx not in LICENCES_PERMISSIVES and (
            self.sources_incluses is not True
        ):
            raise _refus("sources_copyleft_absentes", self.plugin_id)
        if not isinstance(self.format_paquet, str) or self.format_paquet not in FORMATS_PAQUET:
            raise _refus("format_paquet_refuse", repr(self.format_paquet))
        if not isinstance(self.mode_execution, str) or self.mode_execution not in MODES_EXECUTION:
            raise _refus("mode_execution_refuse", repr(self.mode_execution))
        # Cohérence format/mode, et copyleft fort en processus séparé seul.
        attendu = {"wasm": "sandbox_wasm",
                   "declaratif_json": "sandbox_declaratif"}[self.format_paquet]
        if self.licence_spdx in LICENCES_COPYLEFT_FORT:
            if self.mode_execution != "processus_separe_sandbox":
                raise _refus("copyleft_fort_non_separe", self.plugin_id)
        elif self.mode_execution != attendu:
            raise _refus("mode_execution_incoherent", self.plugin_id)
        if self.reseau is not False or self.acces_fichier_libre is not False:
            raise _refus("reseau_ou_fichier_libre_interdit", self.plugin_id)
        if not isinstance(self.point_entree, str) or not _RE_POINT_ENTREE.fullmatch(
            self.point_entree
        ):
            raise _refus("point_entree_invalide", repr(self.point_entree))
        if not _hash_valide(self.sha256_paquet):
            raise _refus("hash_paquet_invalide", self.plugin_id)
        _entier_borne(self.taille_paquet_octets, 1, PAQUET_MAX_OCTETS,
                      "taille_paquet_invalide")
        if (not isinstance(self.fichiers, tuple) or not self.fichiers
                or len(self.fichiers) > MAX_FICHIERS
                or not all(isinstance(f, FichierPaquet) for f in self.fichiers)):
            raise _refus("fichiers_invalides", self.plugin_id)
        noms = [f.nom for f in self.fichiers]
        if len(set(noms)) != len(noms):
            raise _refus("fichier_duplique", self.plugin_id)
        if sum(f.taille_octets for f in self.fichiers) > self.taille_paquet_octets:
            raise _refus("fichiers_plus_gros_que_paquet", self.plugin_id)
        extension_entree = ".wasm" if self.format_paquet == "wasm" else ".json"
        entrees = [f for f in self.fichiers
                   if f.nom.lower().endswith(extension_entree)]
        if self.format_paquet == "wasm" and len(entrees) != 1:
            raise _refus("module_wasm_unique_requis", self.plugin_id)
        if not entrees:
            raise _refus("fichier_entree_absent", self.plugin_id)
        # Capacités : liste fermée, sans doublon, cohérente avec le genre.
        if not isinstance(self.capacites, tuple) or not self.capacites:
            raise _refus("capacites_invalides", self.plugin_id)
        if not all(isinstance(c, str) for c in self.capacites):
            raise _refus("capacite_inconnue", self.plugin_id)
        if len(set(self.capacites)) != len(self.capacites):
            raise _refus("capacite_dupliquee", self.plugin_id)
        for capacite in self.capacites:
            if capacite in CAPACITES_INTERDITES:
                raise _refus("capacite_interdite", repr(capacite))
            if capacite not in CAPACITES_AUTORISEES:
                raise _refus("capacite_inconnue", repr(capacite))
        caps = set(self.capacites)
        if self.genre == "effet":
            if not (caps & {"lire_frame_entree", "lire_audio_entree"}):
                raise _refus("effet_sans_entree", self.plugin_id)
            if not (caps & {"ecrire_frame_sortie", "ecrire_audio_sortie"}):
                raise _refus("effet_sans_sortie", self.plugin_id)
        if not isinstance(self.parametres, tuple) or len(self.parametres) > MAX_PARAMETRES \
                or not all(isinstance(p, Parametre) for p in self.parametres):
            raise _refus("parametres_invalides", self.plugin_id)
        noms_p = [p.nom for p in self.parametres]
        if len(set(noms_p)) != len(noms_p):
            raise _refus("parametre_duplique", self.plugin_id)
        if self.parametres and "parametres_types" not in caps:
            raise _refus("parametres_sans_capacite", self.plugin_id)
        if not isinstance(self.limites, LimitesRessources):
            raise _refus("limites_invalides", self.plugin_id)
        # Journal/cache : capacité et plafond doivent se correspondre.
        if ("journal_borne" in caps) != (self.limites.journal_max_octets > 0):
            raise _refus("journal_incoherent", self.plugin_id)
        if ("cache_temporaire_borne" in caps) != (
            self.limites.cache_max_octets > 0
        ):
            raise _refus("cache_incoherent", self.plugin_id)
        _entier_borne(self.api_hote_min, 1, API_HOTE_MAX, "api_hote_invalide")
        _entier_borne(self.api_hote_max, 1, API_HOTE_MAX, "api_hote_invalide")
        if self.api_hote_min > self.api_hote_max:
            raise _refus("api_hote_inverse", self.plugin_id)
        if not isinstance(self.dependances, tuple) or self.dependances:
            # v1 : aucune dépendance transitive (chaîne d'approvisionnement
            # non signée/licenciée individuellement = refus).
            raise _refus("dependances_refusees_v1", self.plugin_id)

    def canonique(self) -> dict:
        """Forme canonique déterministe, base de l'empreinte signée."""
        return {
            "plugin_id": self.plugin_id,
            "genre": self.genre,
            "version_epinglee": self.version_epinglee,
            "licence_spdx": self.licence_spdx,
            "format_paquet": self.format_paquet,
            "mode_execution": self.mode_execution,
            "point_entree": self.point_entree,
            "sha256_paquet": self.sha256_paquet,
            "taille_paquet_octets": self.taille_paquet_octets,
            "fichiers": [
                {"nom": f.nom, "sha256": f.sha256,
                 "taille_octets": f.taille_octets}
                for f in sorted(self.fichiers, key=lambda f: f.nom)
            ],
            "capacites": sorted(self.capacites),
            "parametres": [
                {"nom": p.nom, "type": p.type, "requis": p.requis,
                 "minimum": p.minimum, "maximum": p.maximum,
                 "choix": list(p.choix)}
                for p in self.parametres
            ],
            "limites": {
                "cpu_ms_par_appel": self.limites.cpu_ms_par_appel,
                "memoire_mio": self.limites.memoire_mio,
                "timeout_ms": self.limites.timeout_ms,
                "sortie_max_octets": self.limites.sortie_max_octets,
                "journal_max_octets": self.limites.journal_max_octets,
                "cache_max_octets": self.limites.cache_max_octets,
            },
            "api_hote_min": self.api_hote_min,
            "api_hote_max": self.api_hote_max,
            "licence_texte_inclus": self.licence_texte_inclus,
            "notice_incluse": self.notice_incluse,
            "sources_incluses": self.sources_incluses,
        }

    def empreinte(self) -> str:
        brut = json.dumps(self.canonique(), sort_keys=True,
                          separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(brut.encode("utf-8")).hexdigest()


# ------------------------------------------------------- confiance / politique


@dataclass(frozen=True)
class SignataireConfiance:
    """Signataire épinglé par l'hôte. La clé publique réelle et sa
    vérification cryptographique vivent hors de ce prototype."""

    signataire_id: str
    key_id: str
    algorithme: str = ALGORITHME_SIGNATURE
    statut: str = "actif"  # "actif" | "revoque"
    expire_a: int = 0  # epoch secondes, exclusif

    def __post_init__(self) -> None:
        if not isinstance(self.signataire_id, str) or not _RE_ID.fullmatch(
            self.signataire_id
        ):
            raise _refus("signataire_id_invalide", repr(self.signataire_id))
        if not isinstance(self.key_id, str) or not _RE_ID.fullmatch(self.key_id):
            raise _refus("key_id_invalide", repr(self.key_id))
        if self.algorithme != ALGORITHME_SIGNATURE:
            raise _refus("algorithme_signature_refuse", repr(self.algorithme))
        if self.statut not in ("actif", "revoque"):
            raise _refus("signataire_statut_invalide", repr(self.statut))
        _entier_borne(self.expire_a, 1, 4_102_444_800, "signataire_expiration_invalide")


class RegistreConfiance:
    """Racine de confiance de l'hôte : signataires, paquets révoqués,
    nonces d'approbation déjà consommés (anti-rejeu)."""

    def __init__(self) -> None:
        self._signataires: dict[str, SignataireConfiance] = {}
        self._paquets_revoques: set[str] = set()
        self._nonces_consommes: set[str] = set()

    def declarer_signataire(self, signataire: SignataireConfiance) -> None:
        if not isinstance(signataire, SignataireConfiance):
            raise _refus("signataire_type_invalide", type(signataire).__name__)
        if signataire.signataire_id in self._signataires:
            raise _refus("signataire_deja_declare", signataire.signataire_id)
        self._signataires[signataire.signataire_id] = signataire

    def revoquer_paquet(self, sha256_paquet: str) -> None:
        if not _hash_valide(sha256_paquet):
            raise _refus("hash_paquet_invalide", repr(sha256_paquet))
        self._paquets_revoques.add(sha256_paquet)

    def signataire(self, signataire_id: object) -> SignataireConfiance | None:
        if not isinstance(signataire_id, str):
            return None
        return self._signataires.get(signataire_id)

    def paquet_revoque(self, sha256_paquet: str) -> bool:
        return sha256_paquet in self._paquets_revoques

    def nonce_consomme(self, nonce: str) -> bool:
        return nonce in self._nonces_consommes

    def consommer_nonce(self, nonce: str) -> None:
        self._nonces_consommes.add(nonce)


@dataclass(frozen=True)
class PolitiqueInstallation:
    """Politique de l'hôte. Les garde-fous signature/approbation ne sont
    pas désactivables ; seule l'installation par IA est un opt-in."""

    autoriser_installation_ia: bool = False
    exiger_signature: bool = True
    exiger_approbation_humaine: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.autoriser_installation_ia, bool):
            raise _refus("politique_ia_invalide", repr(self.autoriser_installation_ia))
        if self.exiger_signature is not True:
            raise _refus("politique_signature_non_desactivable")
        if self.exiger_approbation_humaine is not True:
            raise _refus("politique_approbation_non_desactivable")


@dataclass(frozen=True)
class ApprobationHumaine:
    """Approbation exacte et à usage unique, émise par un humain.

    Elle lie plugin + version + hash du paquet + empreinte du manifeste
    + ensemble exact des capacités : toute escalade de capacité ou tout
    changement de paquet la rend caduque.
    """

    approbateur_id: str
    approbateur_type: str  # doit valoir "humain"
    plugin_id: str
    version_epinglee: str
    sha256_paquet: str
    empreinte_manifeste: str
    capacites: tuple[str, ...]
    emis_a: int
    expire_a: int
    nonce: str

    def __post_init__(self) -> None:
        if not isinstance(self.approbateur_id, str) or not _RE_ID.fullmatch(
            self.approbateur_id
        ):
            raise _refus("approbateur_id_invalide", repr(self.approbateur_id))
        if not isinstance(self.plugin_id, str) or not _RE_ID.fullmatch(
            self.plugin_id
        ):
            raise _refus("plugin_id_invalide", repr(self.plugin_id))
        if not isinstance(self.capacites, tuple) or not all(
            isinstance(c, str) for c in self.capacites
        ):
            raise _refus("approbation_capacites_invalides", self.plugin_id)
        _entier_borne(self.emis_a, 0, 4_102_444_800, "approbation_emission_invalide")
        _entier_borne(self.expire_a, 0, 4_102_444_800,
                      "approbation_expiration_invalide")
        if not isinstance(self.nonce, str) or not _RE_NONCE.fullmatch(self.nonce):
            raise _refus("approbation_nonce_invalide", self.plugin_id)


@dataclass(frozen=True)
class DecisionInstallation:
    """Décision simulée : rien n'est installé ni exécuté, jamais."""

    statut: str  # "autorisee_simulee" | "refusee"
    codes: tuple[str, ...]
    plugin_id: str | None
    version_epinglee: str | None
    empreinte_manifeste: str | None
    installe: bool = field(default=False, init=False)
    execute: bool = field(default=False, init=False)


#: Vérificateur cryptographique de l'hôte (jamais fourni par le plugin
#: ni par une IA) : (message canonique, signature, key_id) -> bool strict.
VerificateurSignature = Callable[[bytes, bytes, str], bool]


def _motifs_signature(manifeste: ManifestePlugin, signature: object,
                      confiance: RegistreConfiance, maintenant: int,
                      verificateur: VerificateurSignature | None) -> list[str]:
    if not isinstance(signature, Mapping):
        return ["signature_absente"]
    if set(signature) != _CLES_SIGNATURE:
        return ["signature_cles_invalides"]
    motifs: list[str] = []
    if signature.get("algorithme") != ALGORITHME_SIGNATURE:
        motifs.append("algorithme_signature_refuse")
    signataire = confiance.signataire(signature.get("signataire_id"))
    if signataire is None:
        motifs.append("signataire_non_declare")
    else:
        if signature.get("key_id") != signataire.key_id:
            motifs.append("key_id_different")
        if signataire.statut != "actif":
            motifs.append("signataire_revoque")
        if maintenant >= signataire.expire_a:
            motifs.append("signataire_expire")
    if signature.get("empreinte_manifeste") != manifeste.empreinte():
        motifs.append("empreinte_manifeste_differente")
    if signature.get("sha256_paquet") != manifeste.sha256_paquet:
        motifs.append("hash_paquet_signe_different")
    if confiance.paquet_revoque(manifeste.sha256_paquet):
        motifs.append("paquet_revoque")
    signature_hex = signature.get("signature_hex")
    if not isinstance(signature_hex, str) or not _RE_SIGNATURE_HEX.fullmatch(
        signature_hex
    ):
        motifs.append("signature_format_invalide")
        return motifs
    if motifs:
        return motifs
    if verificateur is None:
        # Défaut fermé : sans cryptographie réelle de l'hôte, on ne
        # prétend pas qu'une signature est valide.
        return ["signature_non_verifiee"]
    message = f"{manifeste.empreinte()}:{manifeste.sha256_paquet}".encode()
    try:
        resultat = verificateur(message, bytes.fromhex(signature_hex),
                                str(signature.get("key_id")))
    except Exception:  # le vérificateur hôte ne doit pas fuiter d'erreur
        return ["signature_verification_echouee"]
    if resultat is not True:  # 1 / "oui" / truthy ne suffisent pas
        return ["signature_invalide"]
    return []


def _motifs_approbation(manifeste: ManifestePlugin, approbation: object,
                        confiance: RegistreConfiance,
                        maintenant: int) -> list[str]:
    if approbation is None:
        return ["approbation_humaine_absente"]
    if not isinstance(approbation, ApprobationHumaine):
        return ["approbation_type_invalide"]
    motifs: list[str] = []
    if approbation.approbateur_type != "humain":
        motifs.append("approbateur_non_humain")
    if approbation.plugin_id != manifeste.plugin_id:
        motifs.append("approbation_plugin_different")
    if approbation.version_epinglee != manifeste.version_epinglee:
        motifs.append("approbation_version_differente")
    if approbation.sha256_paquet != manifeste.sha256_paquet:
        motifs.append("approbation_hash_different")
    if approbation.empreinte_manifeste != manifeste.empreinte():
        motifs.append("approbation_empreinte_differente")
    if sorted(approbation.capacites) != sorted(manifeste.capacites):
        motifs.append("approbation_capacites_differentes")
    if approbation.emis_a > maintenant:
        motifs.append("approbation_future")
    if maintenant >= approbation.expire_a:
        motifs.append("approbation_expiree")
    if approbation.expire_a - approbation.emis_a > DUREE_APPROBATION_MAX_S:
        motifs.append("approbation_duree_excessive")
    if confiance.nonce_consomme(approbation.nonce):
        motifs.append("approbation_rejouee")
    return motifs


def evaluer_installation(
    demande: object,
    confiance: RegistreConfiance,
    politique: PolitiqueInstallation | None = None,
    verificateur: VerificateurSignature | None = None,
) -> DecisionInstallation:
    """Évalue une demande d'installation sans rien installer.

    Par défaut (``politique=None``) : installation IA interdite,
    signature et approbation humaine exactes exigées.
    """
    politique = politique if politique is not None else PolitiqueInstallation()
    if not isinstance(politique, PolitiqueInstallation):
        return DecisionInstallation("refusee", ("politique_type_invalide",),
                                    None, None, None)
    if not isinstance(confiance, RegistreConfiance):
        return DecisionInstallation("refusee", ("confiance_type_invalide",),
                                    None, None, None)
    if not isinstance(demande, Mapping):
        return DecisionInstallation("refusee", ("demande_type_invalide",),
                                    None, None, None)
    if set(demande) - _CLES_DEMANDE_INSTALLATION:
        return DecisionInstallation("refusee", ("demande_cle_libre",),
                                    None, None, None)
    manifeste = demande.get("manifeste")
    if not isinstance(manifeste, ManifestePlugin):
        return DecisionInstallation("refusee", ("manifeste_type_invalide",),
                                    None, None, None)
    motifs: list[str] = []
    maintenant = demande.get("maintenant")
    if isinstance(maintenant, bool) or not isinstance(maintenant, int) \
            or not (0 <= maintenant <= 4_102_444_800):
        motifs.append("maintenant_invalide")
        maintenant = 0
    acteur_type = demande.get("acteur_type")
    acteur_id = demande.get("acteur_id")
    if not isinstance(acteur_id, str) or not _RE_ID.fullmatch(acteur_id):
        motifs.append("acteur_id_invalide")
    if acteur_type == "ia":
        if not politique.autoriser_installation_ia:
            motifs.append("installation_ia_interdite_par_defaut")
    elif acteur_type == "humain":
        pass
    elif acteur_type == "systeme":
        motifs.append("installation_automatique_interdite")
    else:
        motifs.append("acteur_type_inconnu")
    api_hote = demande.get("api_hote")
    if isinstance(api_hote, bool) or not isinstance(api_hote, int) \
            or not (manifeste.api_hote_min <= api_hote <= manifeste.api_hote_max):
        motifs.append("api_hote_incompatible")
    motifs += _motifs_signature(manifeste, demande.get("signature"),
                                confiance, maintenant, verificateur)
    motifs += _motifs_approbation(manifeste, demande.get("approbation"),
                                  confiance, maintenant)
    if motifs:
        return DecisionInstallation(
            "refusee", tuple(dict.fromkeys(motifs)), manifeste.plugin_id,
            manifeste.version_epinglee, manifeste.empreinte())
    # Succès simulé : le nonce est consommé (anti-rejeu), rien d'autre.
    confiance.consommer_nonce(demande["approbation"].nonce)  # type: ignore[union-attr]
    return DecisionInstallation(
        "autorisee_simulee", (), manifeste.plugin_id,
        manifeste.version_epinglee, manifeste.empreinte())


def _version_tuple(version: str) -> tuple[int, int, int]:
    coeur = version.split("-", 1)[0].split("+", 1)[0]
    a, b, c = coeur.split(".")
    return (int(a), int(b), int(c))


def comparer_mise_a_jour(ancien: ManifestePlugin,
                         nouveau: ManifestePlugin) -> tuple[str, ...]:
    """Codes bloquants/à réapprouver d'une mise à jour (pure comparaison).

    Toute escalade (capacité ajoutée, limite relevée, licence/format/mode
    changés) exige une nouvelle approbation humaine exacte — de toute
    façon requise à chaque installation — et est signalée explicitement.
    """
    if not isinstance(ancien, ManifestePlugin) or not isinstance(
        nouveau, ManifestePlugin
    ):
        return ("manifeste_type_invalide",)
    codes: list[str] = []
    if nouveau.plugin_id != ancien.plugin_id:
        codes.append("mise_a_jour_plugin_different")
    if _version_tuple(nouveau.version_epinglee) <= _version_tuple(
        ancien.version_epinglee
    ):
        codes.append("mise_a_jour_non_croissante")
    if set(nouveau.capacites) - set(ancien.capacites):
        codes.append("capacites_ajoutees_reapprobation_requise")
    anciennes = ancien.limites
    nouvelles = nouveau.limites
    if (nouvelles.cpu_ms_par_appel > anciennes.cpu_ms_par_appel
            or nouvelles.memoire_mio > anciennes.memoire_mio
            or nouvelles.timeout_ms > anciennes.timeout_ms
            or nouvelles.sortie_max_octets > anciennes.sortie_max_octets
            or nouvelles.journal_max_octets > anciennes.journal_max_octets
            or nouvelles.cache_max_octets > anciennes.cache_max_octets):
        codes.append("limites_relevees_reapprobation_requise")
    if nouveau.licence_spdx != ancien.licence_spdx:
        codes.append("licence_changee_reapprobation_requise")
    if (nouveau.format_paquet != ancien.format_paquet
            or nouveau.mode_execution != ancien.mode_execution):
        codes.append("format_ou_mode_change_reapprobation_requise")
    return tuple(codes)


# ---------------------------------------------------------------- invocation


@dataclass(frozen=True)
class PlanInvocationSimule:
    """Plan d'appel validé, jamais exécuté par ce module."""

    plugin_id: str
    point_entree: str
    parametres: Mapping[str, object]
    asset_ids: tuple[str, ...]
    output_id: str | None
    capacites: tuple[str, ...]
    limites: LimitesRessources
    timeout_ms: int
    memoire_mio: int
    reseau: bool = field(default=False, init=False)
    acces_fichier_libre: bool = field(default=False, init=False)
    shell: bool = field(default=False, init=False)
    environnement: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({}), init=False)
    execute: bool = field(default=False, init=False)


def _valider_valeur_parametre(parametre: Parametre, valeur: object) -> object:
    nom = parametre.nom
    if parametre.type == "booleen":
        if not isinstance(valeur, bool):
            raise _refus("parametre_type_invalide", nom)
        return valeur
    if parametre.type == "entier":
        if isinstance(valeur, bool) or not isinstance(valeur, int):
            raise _refus("parametre_type_invalide", nom)
        if parametre.minimum is not None and valeur < parametre.minimum:
            raise _refus("parametre_hors_bornes", nom)
        if parametre.maximum is not None and valeur > parametre.maximum:
            raise _refus("parametre_hors_bornes", nom)
        return valeur
    if parametre.type == "reel":
        if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
            raise _refus("parametre_type_invalide", nom)
        if not _est_nombre_fini(valeur):
            raise _refus("parametre_non_fini", nom)
        reel = float(valeur)  # type: ignore[arg-type]
        if parametre.minimum is not None and reel < parametre.minimum:
            raise _refus("parametre_hors_bornes", nom)
        if parametre.maximum is not None and reel > parametre.maximum:
            raise _refus("parametre_hors_bornes", nom)
        return reel
    if parametre.type == "enum":
        if valeur not in parametre.choix:
            raise _refus("parametre_enum_refuse", nom)
        return valeur
    # couleur_rgba : tuple de 4 entiers 0-255, rien d'autre.
    if not isinstance(valeur, tuple) or len(valeur) != 4 or any(
        isinstance(v, bool) or not isinstance(v, int) or not (0 <= v <= 255)
        for v in valeur
    ):
        raise _refus("parametre_couleur_invalide", nom)
    return valeur


def evaluer_invocation(manifeste: ManifestePlugin,
                       demande: object) -> PlanInvocationSimule:
    """Valide un appel fermé et produit le plan simulé (non exécuté).

    Toute clé libre (``url``, ``chemin``, ``reseau``, ``commande``…)
    est refusée ; seuls des ``asset_id``/``output_id`` opaques passent.
    """
    if not isinstance(manifeste, ManifestePlugin):
        raise _refus("manifeste_type_invalide", type(manifeste).__name__)
    if not isinstance(demande, Mapping):
        raise _refus("demande_type_invalide", type(demande).__name__)
    if set(demande) - _CLES_DEMANDE_INVOCATION:
        raise _refus("demande_cle_libre",
                     ",".join(sorted(map(str, set(demande)
                                         - _CLES_DEMANDE_INVOCATION))))
    if demande.get("plugin_id") != manifeste.plugin_id:
        raise _refus("plugin_different", repr(demande.get("plugin_id")))
    if demande.get("point_entree") != manifeste.point_entree:
        raise _refus("point_entree_different", repr(demande.get("point_entree")))
    parametres = demande.get("parametres", {})
    if not isinstance(parametres, Mapping):
        raise _refus("parametres_type_invalide", type(parametres).__name__)
    declares = {p.nom: p for p in manifeste.parametres}
    if set(parametres) - set(declares):
        raise _refus("parametre_libre",
                     ",".join(sorted(map(str, set(parametres) - set(declares)))))
    valides: dict[str, object] = {}
    for parametre in manifeste.parametres:
        if parametre.nom not in parametres:
            if parametre.requis:
                raise _refus("parametre_requis_absent", parametre.nom)
            continue
        valides[parametre.nom] = _valider_valeur_parametre(
            parametre, parametres[parametre.nom])
    caps = set(manifeste.capacites)
    asset_ids = demande.get("asset_ids", ())
    if not isinstance(asset_ids, tuple) or len(asset_ids) > MAX_ASSETS:
        raise _refus("asset_ids_invalides", manifeste.plugin_id)
    for asset_id in asset_ids:
        if not isinstance(asset_id, str) or not _RE_ASSET_ID.fullmatch(asset_id):
            raise _refus("asset_id_invalide", repr(asset_id))
    if len(set(asset_ids)) != len(asset_ids):
        raise _refus("asset_id_duplique", manifeste.plugin_id)
    if asset_ids and not (caps & {"lire_frame_entree", "lire_audio_entree"}):
        raise _refus("lecture_non_accordee", manifeste.plugin_id)
    output_id = demande.get("output_id")
    if caps & {"ecrire_frame_sortie", "ecrire_audio_sortie"}:
        if not isinstance(output_id, str) or not _RE_OUTPUT_ID.fullmatch(output_id):
            raise _refus("output_id_invalide", repr(output_id))
    elif output_id is not None:
        raise _refus("ecriture_non_accordee", manifeste.plugin_id)
    timeout_ms = _entier_borne(demande.get("timeout_ms"), 10,
                               manifeste.limites.timeout_ms,
                               "timeout_hors_limites")
    memoire_mio = _entier_borne(demande.get("memoire_mio"), 1,
                                manifeste.limites.memoire_mio,
                                "memoire_hors_limites")
    return PlanInvocationSimule(
        plugin_id=manifeste.plugin_id,
        point_entree=manifeste.point_entree,
        parametres=MappingProxyType(valides),
        asset_ids=tuple(asset_ids),
        output_id=output_id,
        capacites=tuple(sorted(manifeste.capacites)),
        limites=manifeste.limites,
        timeout_ms=timeout_ms,
        memoire_mio=memoire_mio,
    )


# ------------------------------------------------------------------ fixtures


def _hash_fixture(nom: str) -> str:
    """Hash de fixture déterministe — ne correspond à aucun paquet réel."""
    return hashlib.sha256(f"fixture-yourcut-plugin-{nom}".encode()).hexdigest()


MAINTENANT_FIXTURE = 1_800_000_000  # epoch fictif des fixtures


def manifeste_fixture() -> ManifestePlugin:
    """Effet tiers fictif : flou gaussien Wasm, licence MIT déclarée."""
    return ManifestePlugin(
        plugin_id="flou-gaussien-tiers",
        genre="effet",
        version_epinglee="1.2.3",
        licence_spdx="MIT",
        format_paquet="wasm",
        mode_execution="sandbox_wasm",
        point_entree="appliquer_flou",
        sha256_paquet=_hash_fixture("paquet-flou"),
        taille_paquet_octets=200_000,
        fichiers=(
            FichierPaquet("flou.wasm", _hash_fixture("flou.wasm"), 180_000),
            FichierPaquet("notice.txt", _hash_fixture("notice"), 2_000),
        ),
        capacites=("lire_frame_entree", "ecrire_frame_sortie",
                   "parametres_types", "journal_borne"),
        parametres=(
            Parametre("rayon", "reel", minimum=0.0, maximum=64.0),
            Parametre("qualite", "enum", requis=False,
                      choix=("brouillon", "final")),
            Parametre("teinte", "couleur_rgba", requis=False),
        ),
        limites=LimitesRessources(
            cpu_ms_par_appel=100, memoire_mio=64, timeout_ms=2_000,
            sortie_max_octets=16 * 1024 * 1024, journal_max_octets=4_096),
        api_hote_min=1,
        api_hote_max=2,
        licence_texte_inclus=True,
        notice_incluse=True,
    )


def registre_fixture() -> RegistreConfiance:
    registre = RegistreConfiance()
    registre.declarer_signataire(SignataireConfiance(
        signataire_id="editeur-fixture", key_id="cle-fixture-1",
        expire_a=MAINTENANT_FIXTURE + 86_400))
    return registre


def signature_fixture(manifeste: ManifestePlugin) -> dict:
    """Signature fictive : octets dérivés d'un hash de fixture, aucune
    clé réelle, aucune valeur cryptographique."""
    brut = hashlib.sha256(
        f"signature-fixture-{manifeste.empreinte()}".encode()).hexdigest()
    return {
        "algorithme": ALGORITHME_SIGNATURE,
        "signataire_id": "editeur-fixture",
        "key_id": "cle-fixture-1",
        "signature_hex": brut + brut,  # 64 octets fictifs
        "empreinte_manifeste": manifeste.empreinte(),
        "sha256_paquet": manifeste.sha256_paquet,
    }


def verificateur_fixture(manifeste: ManifestePlugin) -> VerificateurSignature:
    """Double de test du vérificateur hôte : n'accepte que la signature
    de fixture exacte. Ne prouve aucune cryptographie réelle."""
    attendue = bytes.fromhex(signature_fixture(manifeste)["signature_hex"])

    def verifier(message: bytes, signature: bytes, key_id: str) -> bool:
        return (key_id == "cle-fixture-1" and signature == attendue
                and message == f"{manifeste.empreinte()}:"
                               f"{manifeste.sha256_paquet}".encode())

    return verifier


def approbation_fixture(manifeste: ManifestePlugin,
                        nonce: str = "a" * 32) -> ApprobationHumaine:
    return ApprobationHumaine(
        approbateur_id="humain-fixture",
        approbateur_type="humain",
        plugin_id=manifeste.plugin_id,
        version_epinglee=manifeste.version_epinglee,
        sha256_paquet=manifeste.sha256_paquet,
        empreinte_manifeste=manifeste.empreinte(),
        capacites=tuple(sorted(manifeste.capacites)),
        emis_a=MAINTENANT_FIXTURE,
        expire_a=MAINTENANT_FIXTURE + 600,
        nonce=nonce,
    )


def demande_fixture(manifeste: ManifestePlugin, acteur_type: str = "humain",
                    nonce: str = "a" * 32) -> dict:
    return {
        "acteur_type": acteur_type,
        "acteur_id": "acteur-fixture",
        "manifeste": manifeste,
        "signature": signature_fixture(manifeste),
        "approbation": approbation_fixture(manifeste, nonce=nonce),
        "maintenant": MAINTENANT_FIXTURE + 60,
        "api_hote": 2,
    }

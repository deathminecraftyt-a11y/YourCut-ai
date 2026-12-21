"""Garde bundle notices — prototype logique pure, fail-closed.

Vérifie qu'un *listing* d'artefact (injecté, jamais lu ici) contient les
13 chemins de notices attendus sous un même préfixe propre au canal :

- ``LICENSE``, ``NOTICE``, ``THIRD-PARTY.md`` ;
- ``LICENSES/Apache-2.0.txt`` (texte Apache unique, non dupliqué) ;
- les 9 notices craft-libs copiées le 2026-12-21 (3 apps x
  ATTRIBUTION/NOTICE/MIT, suffixées par révision courte).

Sources des noms/hashes : ``docs/catalogue/rapport-copie-notices.md``
(9 fichiers, cmp 9/9) et ``rapport-fermeture-notices.md`` (Apache
10 174 o). Préfixes par canal : section « Vérification listing
artefacts » de ``docs/catalogue/plan-copie-notices.md``.

Aucune E/S, aucun réseau, aucun artefact réel lu ou inventé : le listing
est une suite de chaînes injectée par l'appelant. Un listing prouve la
présence, pas le contenu ; ``observed_sha256`` optionnel ajoute le
contrôle de contenu des 10 fichiers épinglés (9 craft-libs + Apache)
quand l'appelant a extrait et haché l'artefact réel.

Fail-closed : tout écart lève :class:`NoticesGateError` (canal inconnu,
listing vide, chemin manquant/en double, préfixes incohérents, notice
craft-libs surnuméraire/périmée, traversée ``..``, hash divergent…).
Aucun câblage packaging/CI : ``packaging/validate.py`` n'appelle pas
ce module (amélioration proposée au propriétaire packaging, hors zone).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Tuple

__all__ = [
    "CHANNELS",
    "CRAFT_LIBS_NOTICES",
    "PINNED_SHA256",
    "REQUIRED_PATHS",
    "GateResult",
    "NoticesGateError",
    "UnknownChannelError",
    "check_listing",
]

# Les 9 destinations copiées (rapport-copie-notices.md, tableau cmp 9/9).
CRAFT_LIBS_NOTICES: Tuple[str, ...] = (
    "LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md",
    "LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md",
    "LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md",
    "LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt",
    "LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt",
    "LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt",
    "LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt",
    "LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt",
    "LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt",
)

APACHE_PATH = "LICENSES/Apache-2.0.txt"

# 13 chemins relatifs au préfixe du canal, ordre stable.
REQUIRED_PATHS: Tuple[str, ...] = (
    "LICENSE",
    "NOTICE",
    "THIRD-PARTY.md",
    APACHE_PATH,
) + CRAFT_LIBS_NOTICES

# Hashes épinglés cités par les rapports (contenu, pas seulement présence).
PINNED_SHA256 = {
    APACHE_PATH: "0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594",
    "LICENSES/craft/craft-libs-ATTRIBUTION-filmcraft-52b9746.md":
        "07f8e3bf19f68eafdc0f993776ff22354ad7122a8fc80c720dc601681f2dcd33",
    "LICENSES/craft/craft-libs-ATTRIBUTION-effectcraft-a754ce6.md":
        "4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e",
    "LICENSES/craft/craft-libs-ATTRIBUTION-soundcraft-abe14c9.md":
        "4165837a07d49d9df12fd90bf2851a168b980b1599a61a1f5e763bd36f09c20e",
    "LICENSES/craft/craft-libs-NOTICE-filmcraft-52b9746.txt":
        "03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54",
    "LICENSES/craft/craft-libs-NOTICE-effectcraft-a754ce6.txt":
        "03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54",
    "LICENSES/craft/craft-libs-NOTICE-soundcraft-abe14c9.txt":
        "03c6852f95c141ac5f28fb1e70a652c164642b182c8f10676efc950876258f54",
    "LICENSES/craft/craft-libs-MIT-filmcraft-52b9746.txt":
        "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26",
    "LICENSES/craft/craft-libs-MIT-effectcraft-a754ce6.txt":
        "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26",
    "LICENSES/craft/craft-libs-MIT-soundcraft-abe14c9.txt":
        "2f42c0cafc8ad394d91373fe1f342aee5453850b151a51405c68cae9ada86d26",
}

# Canal -> (suffixe de préfixe exigé ou None, casse insensible ?).
# None = tout préfixe accepté, mais un seul et même pour les 13 chemins
# (dossier d'installation MSI / racine d'archive zip inconnus d'avance).
CHANNELS = {
    # tar -tf : [dossier-racine/]share/doc/yourcut/…
    "linux-tarball": ("share/doc/yourcut", False),
    # ls du /app buildé : /app/share/doc/yourcut/…
    "flatpak": ("app/share/doc/yourcut", False),
    # dpkg-deb -c / rpm -qlp : /usr/share/doc/yourcut/…
    "linux-deb-rpm": ("usr/share/doc/yourcut", False),
    # find YourCut.app/Contents/Resources
    "macos-dmg": ("YourCut.app/Contents/Resources", False),
    # msiexec /a + dir /s : dossier d'installation, séparateurs \, casse libre
    "windows-msi": (None, True),
    # archive zip générique : racine libre, casse libre (convention Windows)
    "zip": (None, True),
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class NoticesGateError(ValueError):
    """Refus fail-closed : le listing ne prouve pas le bundle complet."""


class UnknownChannelError(NoticesGateError):
    """Canal hors de CHANNELS : refus, jamais de repli permissif."""


@dataclass(frozen=True)
class GateResult:
    channel: str
    prefix: str  # préfixe commun normalisé ("" si racine de l'artefact)
    found: Tuple[str, ...]  # les 13 chemins relatifs, ordre REQUIRED_PATHS
    hashes_checked: int  # 0 si aucun hash observé fourni, sinon 10


def _normalize(raw: object, case_insensitive: bool) -> Optional[str]:
    """Normalise une entrée de listing ; None si dossier/vide.

    Refuse (lève) : non-chaîne, traversée ``..``, segment ``.`` interne
    autre qu'en tête, lettre de lecteur seule… Les ``\\`` deviennent
    ``/`` (listings MSI/zip), les ``/`` multiples et le ``./`` initial
    sont réduits, le ``/`` initial (chemin absolu deb/flatpak) est retiré.
    """
    if not isinstance(raw, str):
        raise NoticesGateError(f"entrée de listing non-chaîne: {raw!r}")
    path = raw.strip().replace("\\", "/")
    if not path or path.endswith("/"):
        return None  # dossier ou ligne vide : ne prouve aucun fichier
    path = re.sub(r"/+", "/", path)
    while path.startswith("./"):
        path = path[2:]
    path = path.lstrip("/")
    # Lettre de lecteur Windows (C:/…) : retirée, le préfixe reste contrôlé.
    path = re.sub(r"^[A-Za-z]:/", "", path)
    segments = path.split("/")
    if any(seg in ("..", ".", "") for seg in segments):
        raise NoticesGateError(f"chemin de listing suspect refusé: {raw!r}")
    return path.lower() if case_insensitive else path


def check_listing(
    listing: Iterable[str],
    channel: str,
    observed_sha256: Optional[Mapping[str, str]] = None,
) -> GateResult:
    """Refuse tout listing qui ne contient pas exactement le bundle.

    ``listing`` : chemins tels que rendus par ``tar -tf``, un listing
    zip, ``dir /s`` après extraction MSI, etc. (injectés).
    ``observed_sha256`` : optionnel, sha256 hex minuscules des 10
    fichiers épinglés extraits de l'artefact, indexés par chemin
    relatif canonique ; manquant/surnuméraire/divergent = refus.
    """
    if channel not in CHANNELS:
        raise UnknownChannelError(
            f"canal inconnu {channel!r} (connus: {sorted(CHANNELS)})")
    suffix, case_insensitive = CHANNELS[channel]
    required = {p.lower() if case_insensitive else p: p
                for p in REQUIRED_PATHS}

    entries = []
    for raw in listing:
        norm = _normalize(raw, case_insensitive)
        if norm is not None:
            entries.append(norm)
    if not entries:
        raise NoticesGateError(f"listing vide ou sans fichier ({channel})")

    # Repérer les 10 chemins épinglés (Apache + 9 craft-libs) : chacun
    # exactement une fois dans tout le listing (Apache non dupliqué,
    # décision du plan), sous un préfixe unique. LICENSE/NOTICE/
    # THIRD-PARTY.md sont ensuite exigés sous ce même préfixe ; une
    # copie homonyme ailleurs (doc d'un tiers) ne les remplace pas et
    # ne fait pas échouer la garde.
    pinned = {p.lower() if case_insensitive else p: p for p in PINNED_SHA256}
    hits = {}  # chemin canonique -> préfixe
    for entry in entries:
        for key, canonical in pinned.items():
            if entry == key or entry.endswith("/" + key):
                if canonical in hits:
                    raise NoticesGateError(
                        f"{canonical} présent en double dans le listing "
                        f"({channel}) : duplication refusée")
                hits[canonical] = entry[: -len(key)].rstrip("/")
                break

    missing = [p for p in PINNED_SHA256 if p not in hits]
    if missing:
        raise NoticesGateError(
            f"bundle notices incomplet ({channel}), manquants: {missing}")

    prefixes = {hits[p] for p in PINNED_SHA256}
    if len(prefixes) != 1:
        raise NoticesGateError(
            f"notices éparpillées sous plusieurs préfixes ({channel}): "
            f"{sorted(prefixes)}")
    prefix = prefixes.pop()
    if suffix is not None:
        wanted = suffix.lower() if case_insensitive else suffix
        if prefix != wanted and not prefix.endswith("/" + wanted):
            raise NoticesGateError(
                f"préfixe {prefix!r} hors emplacement attendu du canal "
                f"{channel} (…/{suffix}/)")

    root_docs = [p for p in REQUIRED_PATHS if p not in PINNED_SHA256]
    for doc in root_docs:
        key = doc.lower() if case_insensitive else doc
        wanted_entry = (prefix + "/" if prefix else "") + key
        count = entries.count(wanted_entry)
        if count == 0:
            raise NoticesGateError(
                f"bundle notices incomplet ({channel}), manquant sous "
                f"le préfixe du bundle: {doc}")
        if count > 1:
            raise NoticesGateError(
                f"{doc} présent en double sous le préfixe du bundle "
                f"({channel}) : duplication refusée")

    # Notice craft-libs surnuméraire (ancienne révision coexistant avec
    # la nouvelle, copie renommée…) sous le préfixe : refus. Le plan
    # interdit ancien + nouveau fichier d'une même app dans une release.
    craft_dir = (prefix + "/" if prefix else "") + "licenses/craft/" \
        if case_insensitive else \
        (prefix + "/" if prefix else "") + "LICENSES/craft/"
    known = {p.lower() if case_insensitive else p
             for p in CRAFT_LIBS_NOTICES}
    for entry in entries:
        if entry.startswith(craft_dir) and "craft-libs-" in entry:
            rel = entry[len(prefix) + 1:] if prefix else entry
            if rel not in known:
                raise NoticesGateError(
                    f"notice craft-libs inconnue/périmée dans le bundle "
                    f"({channel}): {entry!r}")

    hashes_checked = 0
    if observed_sha256 is not None:
        observed = dict(observed_sha256)
        extra = sorted(set(observed) - set(PINNED_SHA256))
        absent = sorted(set(PINNED_SHA256) - set(observed))
        if extra or absent:
            raise NoticesGateError(
                f"hashes observés incomplets/surnuméraires: "
                f"manquants={absent} surnuméraires={extra}")
        for path, expected in PINNED_SHA256.items():
            got = observed[path]
            if not isinstance(got, str) or not _SHA256_RE.match(got):
                raise NoticesGateError(
                    f"sha256 observé mal formé pour {path}: {got!r}")
            if got != expected:
                raise NoticesGateError(
                    f"sha256 divergent pour {path}: observé {got}, "
                    f"épinglé {expected}")
        hashes_checked = len(PINNED_SHA256)

    return GateResult(channel=channel, prefix=prefix,
                      found=REQUIRED_PATHS, hashes_checked=hashes_checked)

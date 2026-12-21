"""Staging Windows anti faux-vert (P1-C) — prototype logique pure.

Né de l'audit ``docs/catalogue/audit-packaging-windows.md`` §6 et du plan
``docs/catalogue/plan-corrections-packaging-windows.md`` P1-C : le staging
actuel (``packaging/windows/build-installer.ps1``, lecture seule ici) peut
être vert avec 6 faux ``.exe`` de 4 octets (non-vide + magic ``MZ``
suffisent), ``-StageOnly`` sort avant WiX/icône/RTF, et la porte
``packaging/validate.py`` est contournée par un simple warning si
``python`` est absent. Ce module simule la garde corrigée, sans toucher
au packaging réel : il valide un staging *simulé* (dict mémoire ou
dossier temporaire chargé en mémoire) et refuse dès qu'un contrôle
bloquant échoue (fail-closed).

Règles bloquantes (codes d'``Issue``) :
- ``PYTHON_ABSENT`` : ``python`` absent = refus, jamais un contournement
  (la porte validate.py ne peut pas être sautée en silence).
- Binaires : présents (les 6 attendus, aucun ``.exe`` inattendu/non
  épinglé), magic ``MZ``, taille >= seuil plausible (défaut 64 Kio),
  en-tête PE parsé (``e_lfanew`` borné, signature ``PE\\0\\0``), machine
  x64 (``0x8664``), et SHA256 **épinglé** par l'appelant : pin absent,
  malformé ou divergent = refus. Non-vide ne suffit jamais ; un faux
  exe de 4 octets est refusé même si son propre hash est épinglé.
- ``ICONE_ABSENTE``/``ICONE_INVALIDE`` : icône présente *avant* verdict,
  en-tête ICO valide, entrées non tronquées, nombre de tailles attendu
  (défaut 9, cf. audit §5).
- ``RTF_ABSENT``/``RTF_INVALIDE`` : licence RTF fr-fr présente avant
  verdict, en-tête ``{\\rtf`` et crédit exact présents (un fichier vide
  ou placeholder ne passe pas).
- ``NOTICE_ABSENTE``/``NOTICE_INVALIDE`` : NOTICE présente, non vide,
  portant le crédit exact.
- ``NOM_INVALIDE`` : chemins absolus, ``..``, antislashs, doublons
  insensibles à la casse (système de fichiers Windows) refusés.
- ``MODE_INCONNU`` : mode autre que ``stage_only``/``complet_simule``
  refusé (fail-closed, pas d'interprétation laxiste).

Verdict : ``REFUSE`` dès qu'il y a une issue, sinon
``STAGING_VALIDE_PAS_PREUVE_WIX``. ``pret_wix`` vaut **toujours**
``False`` dans ce prototype : ni ``-StageOnly`` ni une simulation
complète ne prouvent WiX/MSI — seul un vrai ``wix build`` + installation
Windows (P1-F) le pourra. Aucun verdict « prêt WiX » n'est émis ici.

Limite de confiance assumée : la logique pure ne peut pas vérifier que
``python_disponible`` dit vrai ; l'appelant doit le nourrir de
``detecter_python()`` (injectable pour les tests), pas d'un ``True``
en dur. De même, les hashes épinglés doivent venir d'une source de
confiance (artefacts CI vérifiés), pas du staging lui-même.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Optional, Sequence

CREDIT = "Based on YourCut AI by Quantum, created by Nlox."
TAILLE_MIN_DEFAUT = 64 * 1024
MACHINE_X64 = 0x8664
BINAIRES_ATTENDUS = (
    "yourcut-montage.exe",
    "yourcut-montage-cli.exe",
    "yourcut-effets.exe",
    "yourcut-effets-cli.exe",
    "yourcut-audio.exe",
    "yourcut-audio-cli.exe",
)
MODES = ("stage_only", "complet_simule")
_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")


@dataclass(frozen=True)
class Issue:
    code: str
    detail: str


@dataclass(frozen=True)
class Verdict:
    ok: bool
    statut: str  # "REFUSE" | "STAGING_VALIDE_PAS_PREUVE_WIX"
    pret_wix: bool  # toujours False dans ce prototype (voir docstring)
    mode: str
    issues: tuple[Issue, ...]
    controles: tuple[str, ...]


def detecter_python(
    which: Optional[Callable[[str], Optional[str]]] = None,
    noms: Sequence[str] = ("python",),
) -> bool:
    """True seulement si un exécutable python est réellement trouvé.

    Toute erreur de détection vaut absence (fail-closed) : on ne suppose
    jamais python présent.
    """
    finder = which if which is not None else shutil.which
    try:
        return any(bool(finder(nom)) for nom in noms)
    except Exception:
        return False


def charger_dossier(racine: str | Path) -> dict[str, bytes]:
    """Charge un staging simulé depuis un dossier (fixtures tmp).

    Refuse les liens symboliques (un lien pourrait pointer hors du
    staging et faire valider un autre fichier que celui livré).
    """
    base = Path(racine)
    fichiers: dict[str, bytes] = {}
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        for nom in list(dirnames) + list(filenames):
            chemin = Path(dirpath) / nom
            if chemin.is_symlink():
                raise ValueError(f"lien symbolique refusé dans le staging: {chemin}")
        for nom in filenames:
            chemin = Path(dirpath) / nom
            fichiers[chemin.relative_to(base).as_posix()] = chemin.read_bytes()
    return fichiers


def _nom_invalide(nom: str) -> bool:
    if not nom or nom.strip() != nom or "\\" in nom or "\x00" in nom:
        return True
    parties = nom.split("/")
    return nom.startswith("/") or any(p in ("", ".", "..") for p in parties)


def _valider_binaire(nom, data, pin, taille_min, issues):
    if data[:2] != b"MZ":
        issues.append(Issue("MAGIC_MZ_ABSENT", f"{nom}: magic MZ absent"))
    if len(data) < taille_min:
        issues.append(Issue(
            "TAILLE_IMPLAUSIBLE",
            f"{nom}: {len(data)} octets < seuil plausible {taille_min}"))
    # En-tête PE : e_lfanew (uint32 LE à 0x3C), signature, machine.
    if len(data) < 0x40:
        issues.append(Issue("PE_INVALIDE", f"{nom}: trop court pour un en-tête PE"))
    else:
        (e_lfanew,) = struct.unpack_from("<I", data, 0x3C)
        if e_lfanew + 6 > len(data) or data[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
            issues.append(Issue("PE_INVALIDE", f"{nom}: signature PE absente/tronquée"))
        else:
            (machine,) = struct.unpack_from("<H", data, e_lfanew + 4)
            if machine != MACHINE_X64:
                issues.append(Issue(
                    "MACHINE_NON_X64",
                    f"{nom}: machine 0x{machine:04x} != x64 0x{MACHINE_X64:04x}"))
    if pin is None:
        issues.append(Issue("HASH_NON_EPINGLE", f"{nom}: aucun SHA256 épinglé"))
    elif not isinstance(pin, str) or not _HASH_RE.match(pin):
        issues.append(Issue("HASH_EPINGLE_MALFORME", f"{nom}: pin non-SHA256 {pin!r}"))
    else:
        reel = hashlib.sha256(data).hexdigest()
        if not hmac.compare_digest(reel, pin.lower()):
            issues.append(Issue(
                "HASH_DIVERGENT", f"{nom}: sha256 {reel} != épinglé {pin.lower()}"))


def valider_staging(
    fichiers: Mapping[str, bytes],
    hashes_epingles: Mapping[str, str],
    *,
    python_disponible: bool,
    mode: str = "stage_only",
    taille_min_octets: int = TAILLE_MIN_DEFAUT,
    binaires_attendus: Sequence[str] = BINAIRES_ATTENDUS,
    icone_nom: str = "yourcut.ico",
    icone_tailles_attendues: int = 9,
    rtf_nom: str = "licence-fr.rtf",
    notice_nom: str = "NOTICE",
) -> Verdict:
    """Valide un staging simulé ; collecte toutes les issues (pas d'arrêt
    au premier échec, mais verdict refusé dès la première)."""
    issues: list[Issue] = []
    controles: list[str] = []

    if mode not in MODES:
        issues.append(Issue("MODE_INCONNU", f"mode {mode!r} hors {MODES}"))
    controles.append("mode")

    if not python_disponible:
        issues.append(Issue(
            "PYTHON_ABSENT",
            "python absent: porte validate.py impossible, refus fail-closed"))
    controles.append("python fail-closed")

    # Entrées non-bytes : refus explicite, jamais un crash ni un passage.
    propres: dict[str, bytes] = {}
    for nom, data in fichiers.items():
        if isinstance(data, (bytes, bytearray)):
            propres[nom] = bytes(data)
        else:
            issues.append(Issue("TYPE_INVALIDE", f"{nom}: contenu non-bytes"))
    fichiers = propres

    vus: dict[str, str] = {}
    for nom in fichiers:
        if _nom_invalide(nom):
            issues.append(Issue("NOM_INVALIDE", f"nom de fichier refusé: {nom!r}"))
        cle = nom.casefold()
        if cle in vus:
            issues.append(Issue(
                "NOM_INVALIDE",
                f"doublon insensible à la casse (Windows): {vus[cle]!r} / {nom!r}"))
        vus[cle] = nom
    controles.append("noms")

    attendus = set(binaires_attendus)
    for nom in sorted(attendus):
        if nom not in fichiers:
            issues.append(Issue("BINAIRE_MANQUANT", f"{nom} absent du staging"))
        else:
            _valider_binaire(nom, fichiers[nom], hashes_epingles.get(nom),
                             taille_min_octets, issues)
    for nom in sorted(fichiers):
        if nom.lower().endswith(".exe") and nom not in attendus:
            issues.append(Issue(
                "BINAIRE_INATTENDU", f"{nom}: .exe non attendu/non épinglé"))
    controles.append("binaires MZ+taille+PE x64+hash épinglé")

    icone = fichiers.get(icone_nom)
    if icone is None:
        issues.append(Issue("ICONE_ABSENTE", f"{icone_nom} absente avant verdict"))
    elif len(icone) < 6 or icone[:4] != b"\x00\x00\x01\x00":
        issues.append(Issue("ICONE_INVALIDE", f"{icone_nom}: en-tête ICO invalide"))
    else:
        (compte,) = struct.unpack_from("<H", icone, 4)
        if compte < icone_tailles_attendues:
            issues.append(Issue(
                "ICONE_INVALIDE",
                f"{icone_nom}: {compte} tailles < {icone_tailles_attendues} attendues"))
        elif len(icone) < 6 + 16 * compte:
            issues.append(Issue(
                "ICONE_INVALIDE", f"{icone_nom}: entrées ICO tronquées"))
    controles.append("icône")

    rtf = fichiers.get(rtf_nom)
    if rtf is None:
        issues.append(Issue("RTF_ABSENT", f"{rtf_nom} absent avant verdict"))
    elif not rtf.startswith(b"{\\rtf") or CREDIT.encode() not in rtf:
        issues.append(Issue(
            "RTF_INVALIDE", f"{rtf_nom}: en-tête RTF ou crédit exact absent"))
    controles.append("licence RTF")

    notice = fichiers.get(notice_nom)
    if notice is None:
        issues.append(Issue("NOTICE_ABSENTE", f"{notice_nom} absente avant verdict"))
    elif not notice.strip() or CREDIT.encode() not in notice:
        issues.append(Issue(
            "NOTICE_INVALIDE", f"{notice_nom}: vide ou crédit exact absent"))
    controles.append("NOTICE")

    ok = not issues
    return Verdict(
        ok=ok,
        statut="STAGING_VALIDE_PAS_PREUVE_WIX" if ok else "REFUSE",
        pret_wix=False,  # une simulation ne prouve jamais WiX, même complète
        mode=mode,
        issues=tuple(issues),
        controles=tuple(controles),
    )


def format_rapport(verdict: Verdict) -> str:
    lignes = [f"statut={verdict.statut} pret_wix={verdict.pret_wix} mode={verdict.mode}"]
    lignes += [f"REFUS {i.code}: {i.detail}" for i in verdict.issues]
    if verdict.ok:
        lignes.append("staging simulé valide — ne prouve ni WiX, ni MSI, ni Windows")
    return "\n".join(lignes)

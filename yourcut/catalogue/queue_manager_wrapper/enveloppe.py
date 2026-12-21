"""Enveloppe d'E/S sûre pour ``queue_manager`` — prototype tmp seulement.

Voir ``docs/catalogue/queue-manager-wrapper.md``. Répond aux défauts
mesurés par ``docs/catalogue/audit-queue-manager.md`` sans toucher au
script réel ni à la queue réelle :

- inventaire **total** de ``agents/`` (``iterdir()``, aucun glob) :
  parasite, doublon, nom non paddé, sous-répertoire et symlink sont
  des refus nommés, plus des « manquants » silencieux ;
- toute la validation (inventaire + tranches + cible) a lieu **avant**
  la moindre écriture : refus = rien d'écrit, erreurs nommées sur
  stderr, code retour 1 ;
- succès = écriture **atomique** (temporaire dans ``managers/``,
  fsync, mode préservé, ``os.replace``, fsync du répertoire) ;
- ``--check`` régénère en mémoire et compare aux octets sur disque,
  sans rien écrire (code 1 si écart ou queue absente) ;
- sérialisation inchangée (``ensure_ascii=False, indent=1``, sans
  newline final) : une queue 150/0/0 garde le SHA de référence
  ``0185699b…2385`` mesuré par la clôture managers v2, asserté avant
  écriture.

Garde tmp : ``--root`` est obligatoire, sans valeur par défaut, et la
racine réelle du catalogue (``docs/catalogue/`` du dépôt, ou tout
chemin qui s'y résout par symlink) est refusée nommément
(``cible_reelle_interdite``). Le branchement sur le vrai
``queue_manager.py`` reste le geste coordonné post-clôture décrit par
l'audit ; ce prototype ne l'effectue pas.

Arborescence attendue sous la racine fournie (copie ou fixture tmp) :

    <racine>/agents/agent-NNN.json   (rapports)
    <racine>/slices-150.json         (tranches)
    <racine>/managers/queue.json     (cible ; managers/ créé si absent,
                                      en mode écriture seulement)

États légitimes conservés (sémantique ``queue_manager.py`` via le
prototype ``queue_alignement``) : rapport absent =
``missing_reassigned_next``, rapport illisible ou ids non conformes =
``invalid_to_fix`` — ce sont des états de queue écrits avec code 0,
pas des refus. Seules les anomalies de nom/inventaire/tranches/cible
refusent.
"""

import argparse
import hashlib
import json
import os
import stat
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from yourcut.catalogue.queue_alignement import regenerer_queue

# SHA-256 de la queue 150/0/0 sérialisée comme queue_manager.py
# (cloture-managers-v2.md, mesure G1–G6 du 2026-12-21).
SHA_QUEUE_150 = (
    "0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385"
)

CODE_OK = 0
CODE_REFUS = 1


@dataclass(frozen=True)
class ErreurEnveloppe:
    code: str
    fichier: str | None
    message: str

    def vers_dict(self):
        return {"code": self.code, "fichier": self.fichier,
                "message": self.message}

    def ligne(self):
        cible = f" {self.fichier}" if self.fichier else ""
        return f"refus: {self.code}{cible}: {self.message}"


def _catalogue_reel():
    """Racine réelle du catalogue du dépôt (jamais une cible valide)."""
    return Path(__file__).resolve().parents[3] / "docs" / "catalogue"


def serialiser_queue(queue):
    """Octets exacts écrits par queue_manager.py (sans newline final)."""
    return json.dumps(queue, ensure_ascii=False, indent=1).encode("utf-8")


def _est_dans(chemin, racine):
    return chemin == racine or racine in chemin.parents


def _juger_racine(racine, erreurs):
    """Résout la racine ; refuse la cible réelle et les formes absurdes."""
    if (racine is None
            or (isinstance(racine, str) and not racine.strip())
            or not isinstance(racine, (str, os.PathLike))):
        erreurs.append(ErreurEnveloppe(
            "racine_absente", None,
            "racine explicite requise (aucun défaut vers le catalogue réel)"))
        return None
    try:
        resolue = Path(racine).resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        erreurs.append(ErreurEnveloppe(
            "racine_illisible", str(racine), f"racine illisible : {exc}"))
        return None
    reel = _catalogue_reel()
    if _est_dans(resolue, reel) or _est_dans(reel, resolue):
        erreurs.append(ErreurEnveloppe(
            "cible_reelle_interdite", str(resolue),
            "prototype tmp seulement : la racine réelle du catalogue "
            f"({reel}) et ses parents/enfants sont refusés"))
        return None
    if not resolue.is_dir():
        erreurs.append(ErreurEnveloppe(
            "racine_absente", str(resolue),
            "racine absente ou non-répertoire"))
        return None
    return resolue


def _juger_sous_chemin_reel(chemin, nom, erreurs):
    """Un sous-chemin résolu dans le catalogue réel = refus nommé.

    Attrape les symlinks ``agents``/``managers``/``slices-150.json``/
    ``queue.json`` pointant vers le réel même depuis une racine tmp.
    """
    try:
        resolu = chemin.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        erreurs.append(ErreurEnveloppe(
            "chemin_illisible", nom, f"chemin illisible : {exc}"))
        return False
    if _est_dans(resolu, _catalogue_reel()):
        erreurs.append(ErreurEnveloppe(
            "cible_reelle_interdite", nom,
            f"{nom} se résout dans le catalogue réel : {resolu}"))
        return False
    return True


def _inventaire_total(agents_dir, erreurs):
    """Inventaire total de agents/ : {nom: octets} des fichiers réguliers.

    Aucun filtrage par motif : tout ce qui n'est pas un fichier
    régulier non-symlink est un refus nommé, et tout fichier régulier
    (parasites compris) est transmis au prototype, qui juge les noms.
    """
    inventaire = {}
    if agents_dir.is_symlink():
        erreurs.append(ErreurEnveloppe(
            "lien_symbolique_interdit", "agents",
            "agents/ est un lien symbolique, refusé"))
        return inventaire
    if not agents_dir.is_dir():
        erreurs.append(ErreurEnveloppe(
            "agents_absent", "agents",
            "répertoire agents/ absent ou non-répertoire"))
        return inventaire
    try:
        entrees = sorted(agents_dir.iterdir(), key=lambda p: p.name)
    except OSError as exc:
        erreurs.append(ErreurEnveloppe(
            "agents_illisible", "agents",
            f"inventaire de agents/ impossible : {exc}"))
        return inventaire
    for entree in entrees:
        try:
            mode = os.lstat(entree).st_mode
        except OSError as exc:
            erreurs.append(ErreurEnveloppe(
                "entree_illisible", entree.name,
                f"entrée illisible : {exc}"))
            continue
        if stat.S_ISLNK(mode):
            erreurs.append(ErreurEnveloppe(
                "lien_symbolique_interdit", entree.name,
                f"lien symbolique refusé dans agents/ : {entree.name}"))
            continue
        if not stat.S_ISREG(mode):
            erreurs.append(ErreurEnveloppe(
                "entree_non_reguliere", entree.name,
                "entrée non régulière refusée dans agents/ "
                f"(répertoire, fifo, …) : {entree.name}"))
            continue
        try:
            inventaire[entree.name] = entree.read_bytes()
        except OSError as exc:
            erreurs.append(ErreurEnveloppe(
                "lecture_impossible", entree.name,
                f"rapport illisible : {exc}"))
    return inventaire


def _lire_tranches(slices_path, erreurs):
    """Tranches lues en UTF-8 strict ; None + refus nommé si illisibles."""
    if slices_path.is_symlink():
        erreurs.append(ErreurEnveloppe(
            "lien_symbolique_interdit", "slices-150.json",
            "slices-150.json est un lien symbolique, refusé"))
        return None
    try:
        octets = slices_path.read_bytes()
    except OSError as exc:
        erreurs.append(ErreurEnveloppe(
            "slices_illisible", "slices-150.json",
            f"slices-150.json illisible : {exc}"))
        return None
    try:
        texte = octets.decode("utf-8")
    except UnicodeDecodeError as exc:
        erreurs.append(ErreurEnveloppe(
            "slices_non_utf8", "slices-150.json",
            f"slices-150.json non UTF-8 : {exc}"))
        return None
    try:
        return json.loads(texte)
    except ValueError as exc:
        erreurs.append(ErreurEnveloppe(
            "slices_json_invalide", "slices-150.json",
            f"slices-150.json JSON invalide : {exc}"))
        return None


def _juger_cible(managers_dir, queue_path, check, erreurs):
    """État de la cible avant écriture ; retourne le mode à préserver.

    ``None`` = queue absente (création, mode restrictif du temporaire).
    En ``--check``, une queue absente est un refus nommé et
    ``managers/`` n'est jamais créé.
    """
    if managers_dir.is_symlink():
        erreurs.append(ErreurEnveloppe(
            "lien_symbolique_interdit", "managers",
            "managers/ est un lien symbolique, refusé"))
        return None
    if managers_dir.exists() and not managers_dir.is_dir():
        erreurs.append(ErreurEnveloppe(
            "managers_non_repertoire", "managers",
            "managers existe mais n'est pas un répertoire"))
        return None
    if queue_path.is_symlink():
        erreurs.append(ErreurEnveloppe(
            "lien_symbolique_interdit", "managers/queue.json",
            "queue.json est un lien symbolique, refusé"))
        return None
    if not queue_path.exists():
        if check:
            erreurs.append(ErreurEnveloppe(
                "queue_absente", "managers/queue.json",
                "--check : queue absente, rien à comparer"))
        return None
    try:
        st = os.lstat(queue_path)
    except OSError as exc:
        erreurs.append(ErreurEnveloppe(
            "cible_illisible", "managers/queue.json",
            f"cible illisible : {exc}"))
        return None
    if not stat.S_ISREG(st.st_mode):
        erreurs.append(ErreurEnveloppe(
            "cible_non_reguliere", "managers/queue.json",
            "queue.json existe mais n'est pas un fichier régulier"))
        return None
    return stat.S_IMODE(st.st_mode)


def _ecrire_atomique(managers_dir, queue_path, octets, mode_preserve,
                     erreurs):
    """Temporaire dans managers/ + fsync + os.replace + fsync répertoire.

    En cas d'échec : temporaire supprimé, cible d'origine inchangée,
    refus nommé. Ne crée ``managers/`` qu'ici, après validation complète.
    """
    try:
        managers_dir.mkdir(exist_ok=True)
    except OSError as exc:
        erreurs.append(ErreurEnveloppe(
            "ecriture_impossible", "managers",
            f"création de managers/ impossible : {exc}"))
        return False
    temporaire = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="wb", dir=managers_dir, prefix=".queue.json.",
                suffix=".tmp", delete=False) as flux:
            temporaire = Path(flux.name)
            flux.write(octets)
            flux.flush()
            if mode_preserve is not None:
                os.fchmod(flux.fileno(), mode_preserve)
            os.fsync(flux.fileno())
        os.replace(temporaire, queue_path)
        temporaire = None  # consommé par le replace
    except OSError as exc:
        erreurs.append(ErreurEnveloppe(
            "ecriture_impossible", "managers/queue.json",
            f"écriture atomique impossible, cible inchangée : {exc}"))
        return False
    finally:
        if temporaire is not None:
            try:
                temporaire.unlink()
            except OSError:
                pass
    # Durabilité du rename ; un échec ici ne défait pas l'écriture,
    # il est signalé sans prétendre que rien n'a été écrit.
    try:
        fd = os.open(managers_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as exc:
        erreurs.append(ErreurEnveloppe(
            "fsync_repertoire_impossible", "managers",
            f"queue écrite mais fsync du répertoire impossible : {exc}"))
        return False
    return True


def executer(racine, check=False, stdout=None, stderr=None):
    """Régénère la queue sous ``racine`` (tmp/copie), ou refuse.

    Retourne 0 (écrite, ou ``--check`` conforme) ou 1 (refus nommé /
    écart ``--check`` : rien d'écrit). Compteurs JSON sur stdout après
    écriture ou contrôle conforme ; refus nommés sur stderr.
    """
    sortie = sys.stdout if stdout is None else stdout
    erreurs_sortie = sys.stderr if stderr is None else stderr
    erreurs = []

    resolue = _juger_racine(racine, erreurs)
    if resolue is None:
        return _refuser(erreurs, erreurs_sortie)

    agents_dir = resolue / "agents"
    slices_path = resolue / "slices-150.json"
    managers_dir = resolue / "managers"
    queue_path = managers_dir / "queue.json"
    for chemin, nom in ((agents_dir, "agents"),
                        (slices_path, "slices-150.json"),
                        (managers_dir, "managers"),
                        (queue_path, "managers/queue.json")):
        _juger_sous_chemin_reel(chemin, nom, erreurs)

    inventaire = _inventaire_total(agents_dir, erreurs)
    tranches = _lire_tranches(slices_path, erreurs)
    mode_preserve = _juger_cible(managers_dir, queue_path, check, erreurs)

    queue = None
    if tranches is not None:
        resultat = regenerer_queue(inventaire, tranches)
        erreurs.extend(
            ErreurEnveloppe(e.code, e.fichier, e.message)
            for e in resultat.erreurs)
        queue = resultat.queue

    if erreurs or queue is None:
        if not erreurs:  # défensif : jamais de succès sans queue
            erreurs.append(ErreurEnveloppe(
                "queue_non_produite", None,
                "régénération sans queue ni erreur nommée"))
        return _refuser(erreurs, erreurs_sortie)

    octets = serialiser_queue(queue)
    sha = hashlib.sha256(octets).hexdigest()
    if (queue["agents_done"], queue["agents_missing"],
            queue["agents_invalid"]) == (150, 0, 0) and sha != SHA_QUEUE_150:
        erreurs.append(ErreurEnveloppe(
            "serialisation_inattendue", "managers/queue.json",
            f"queue 150/0/0 au SHA {sha}, attendu {SHA_QUEUE_150} : "
            "sérialisation divergente, rien d'écrit"))
        return _refuser(erreurs, erreurs_sortie)

    if check:
        try:
            sur_disque = queue_path.read_bytes()
        except OSError as exc:
            erreurs.append(ErreurEnveloppe(
                "cible_illisible", "managers/queue.json",
                f"--check : relecture impossible : {exc}"))
            return _refuser(erreurs, erreurs_sortie)
        if sur_disque != octets:
            erreurs.append(ErreurEnveloppe(
                "queue_differente", "managers/queue.json",
                "--check : la queue sur disque diffère de la queue "
                f"régénérée (disque "
                f"{hashlib.sha256(sur_disque).hexdigest()}, régénérée "
                f"{sha}) ; rien d'écrit"))
            return _refuser(erreurs, erreurs_sortie)
        _afficher_compteurs(sortie, queue, sha, check=True, ecrit=False)
        return CODE_OK

    if not _ecrire_atomique(managers_dir, queue_path, octets,
                            mode_preserve, erreurs):
        return _refuser(erreurs, erreurs_sortie)
    _afficher_compteurs(sortie, queue, sha, check=False, ecrit=True)
    return CODE_OK


def _refuser(erreurs, erreurs_sortie):
    for erreur in sorted(erreurs,
                         key=lambda e: (e.fichier or "", e.code, e.message)):
        print(erreur.ligne(), file=erreurs_sortie)
    return CODE_REFUS


def _afficher_compteurs(sortie, queue, sha, check, ecrit):
    print(json.dumps({
        "agents_done": queue["agents_done"],
        "agents_missing": queue["agents_missing"],
        "agents_invalid": queue["agents_invalid"],
        "queue_sha256": sha,
        "check": check,
        "ecrit": ecrit,
    }, ensure_ascii=False), file=sortie)


def main(argv=None, stdout=None, stderr=None):
    """Point d'entrée CLI : ``--root`` obligatoire, ``--check`` optionnel."""
    parseur = argparse.ArgumentParser(
        prog="queue_manager_wrapper",
        description="Enveloppe sûre queue_manager (prototype tmp "
                    "seulement : --root explicite, catalogue réel refusé).")
    parseur.add_argument(
        "--root", required=True,
        help="racine tmp/copie contenant agents/, slices-150.json, "
             "managers/ (aucun défaut)")
    parseur.add_argument(
        "--check", action="store_true",
        help="régénère en mémoire, compare à managers/queue.json, "
             "n'écrit rien ; code 1 si écart")
    args = parseur.parse_args(argv)
    return executer(args.root, check=args.check,
                    stdout=stdout, stderr=stderr)


if __name__ == "__main__":
    raise SystemExit(main())

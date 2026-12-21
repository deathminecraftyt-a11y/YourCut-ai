"""Prototype pur « contrat détection doublons médias IA ».

YourCut AI by Quantum — simulation mémoire seulement, aucun branchement
produit. L'hôte (simulé par des fixtures mémoire) enregistre les médias
du projet avec leurs empreintes **déclarées** : SHA-256 exact et,
optionnellement, empreinte perceptuelle 64 bits (``phash64`` /
``dhash64`` / ``ahash64``). Ce prototype ne lit aucun fichier et ne
calcule aucune empreinte : il groupe des déclarations, il ne les
vérifie pas — chaque groupe porte donc une confiance
``*_declare_non_verifie``.

L'IA ne fournit qu'un objet fermé de paramètres de lecture
``{mode, seuil_hamming?, kind?, limite_groupes?, limite_par_groupe?}``.
Elle ne fournit ni chemin, ni liste de médias, ni hash (données hôte),
et surtout **aucune action** : le rapport est en lecture seule,
``suppression_automatique`` vaut toujours ``False``, aucun membre n'est
désigné à supprimer ou à conserver, la seule recommandation possible
est ``revue_humaine_uniquement``. Toute demande portant un champ de
suppression/fusion est refusée (``suppression_interdite``).

Règles du contrat simulé :

- doublons exacts : même ``kind`` + même SHA-256 déclaré, taille
  déclarée cohérente ; un même hash partagé entre kinds différents ou
  des tailles incohérentes = anomalie déclarée, groupe exclu
  (fail-closed, jamais de doublon « probable » présenté comme exact) ;
- doublons perceptuels : même ``kind`` + même algorithme, distance de
  Hamming ≤ seuil déclaré explicitement (borné), groupement par
  liaison complète déterministe — chaque paire du groupe est à
  distance ≤ seuil, donc pas d'enchaînement A~B~C où A et C sont loin ;
  un groupe perceptuel n'est jamais présenté comme exact, même à
  distance 0 ;
- groupes bornés : nombre de groupes et membres listés plafonnés,
  troncature toujours signalée avec la taille réelle ; population
  perceptuelle plafonnée, refus explicite plutôt qu'échantillonnage
  silencieux ;
- médias révoqués exclus de l'analyse et comptés ; analyse sans
  mutation, répétable à l'identique.

Contexte catalogue 1320 : id 86 « Détection des fichiers dupliqués »
(``codee_non_prouvee``, ``yourcut.asset_duplicates``), id 1200
« Détection des médias identiques » (``codee_non_prouvee``,
``yourcut.media_duplicates_list``, empreinte perceptuelle optionnelle,
action fusion approuvée). Ce prototype ne re-promouvoit aucun id et ne
simule aucune fusion. Contrat : ``docs/catalogue/media-dedupe-sim.md``.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

SEUIL_HAMMING_MAX = 16
MAX_MEDIAS_PLAFOND = 50000
MAX_MEDIAS_PERCEPTUEL_PLAFOND = 5000
LIMITE_GROUPES_PLAFOND = 1000
LIMITE_PAR_GROUPE_PLAFOND = 200

_ASSET_ID_RE = re.compile(r"asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_HASH_RE = re.compile(r"[0-9a-f]{64}")
_PHASH_RE = re.compile(r"[0-9a-f]{16}")

KINDS = frozenset({"video", "audio", "image"})
MODES = frozenset({"exact", "perceptuel", "exact_et_perceptuel"})
ALGOS_PHASH = frozenset({"phash64", "dhash64", "ahash64"})
ETATS = frozenset({"actif", "revoque"})

_CHAMPS_DEMANDE = frozenset({
    "mode", "seuil_hamming", "kind", "limite_groupes", "limite_par_groupe",
})
_CHAMPS_SUPPRESSION = frozenset({
    "supprimer", "suppression", "delete", "remove", "effacer", "purge",
    "fusionner", "fusion", "merge", "dedupliquer", "nettoyer", "cleanup",
    "garder", "keep", "conserver", "a_supprimer", "to_delete",
    "suppression_automatique", "auto_delete",
})
_CHAMPS_CHEMIN = frozenset({
    "path", "filepath", "file_path", "chemin", "source", "source_path",
    "url", "uri", "filename", "file_name", "nom_fichier", "dossier",
    "repertoire", "directory", "folder", "location", "emplacement",
})
_CHAMPS_DONNEES_HOTE = frozenset({
    "sha256", "hash", "phash", "phash_algo", "empreinte", "medias",
    "assets", "asset_id", "asset_ids", "fichiers", "files",
    "taille_octets", "kind_par_media",
})


def _entier_strict(valeur: object) -> bool:
    return isinstance(valeur, int) and not isinstance(valeur, bool)


@dataclass(frozen=True)
class BornesDedupe:
    """Plafonds du contrat. Erreur de programmation si invalides."""

    max_medias: int = 10000
    max_medias_perceptuel: int = 2000
    limite_groupes_defaut: int = 100
    limite_par_groupe_defaut: int = 50

    def __post_init__(self) -> None:
        plafonds = {
            "max_medias": MAX_MEDIAS_PLAFOND,
            "max_medias_perceptuel": MAX_MEDIAS_PERCEPTUEL_PLAFOND,
            "limite_groupes_defaut": LIMITE_GROUPES_PLAFOND,
            "limite_par_groupe_defaut": LIMITE_PAR_GROUPE_PLAFOND,
        }
        for nom, plafond in plafonds.items():
            valeur = getattr(self, nom)
            if not _entier_strict(valeur) or not 1 <= valeur <= plafond:
                raise ValueError(f"borne invalide: {nom}")
        if self.max_medias_perceptuel > self.max_medias:
            raise ValueError("borne invalide: max_medias_perceptuel")


@dataclass(frozen=True)
class MediaDeclare:
    """Média enregistré par l'hôte, empreintes déclarées non vérifiées.

    Aucun nom ni chemin : l'IA ne voit que des ``asset_id`` opaques.
    ``phash_algo`` et ``phash`` vont ensemble ou pas du tout.
    """

    asset_id: str
    kind: str
    sha256: str
    taille_octets: int
    phash_algo: Optional[str] = None
    phash: Optional[str] = None
    etat: str = "actif"

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) \
                or not _ASSET_ID_RE.fullmatch(self.asset_id):
            raise ValueError("asset_id invalide")
        if self.kind not in KINDS:
            raise ValueError("kind invalide")
        if not isinstance(self.sha256, str) \
                or not _HASH_RE.fullmatch(self.sha256):
            raise ValueError("sha256 invalide")
        if not _entier_strict(self.taille_octets) \
                or not 1 <= self.taille_octets <= 2**63 - 1:
            raise ValueError("taille_octets invalide")
        if (self.phash_algo is None) != (self.phash is None):
            raise ValueError("phash_algo et phash vont ensemble")
        if self.phash_algo is not None:
            if self.phash_algo not in ALGOS_PHASH:
                raise ValueError("phash_algo invalide")
            if not isinstance(self.phash, str) \
                    or not _PHASH_RE.fullmatch(self.phash):
                raise ValueError("phash invalide")
        if self.etat not in ETATS:
            raise ValueError("etat invalide")


@dataclass(frozen=True)
class GroupeDoublons:
    """Groupe borné, lecture seule : aucun membre désigné à supprimer."""

    type: str  # exact | perceptuel
    kind: str
    membres: tuple
    taille_reelle: int
    tronque: bool
    sha256: Optional[str] = None
    phash_algo: Optional[str] = None
    distance_max: Optional[int] = None

    @property
    def confiance(self) -> str:
        return f"{self.type}_declare_non_verifie"

    def to_dict(self) -> dict:
        return {
            "type": self.type,
            "kind": self.kind,
            "membres": list(self.membres),
            "taille_reelle": self.taille_reelle,
            "tronque": self.tronque,
            "sha256": self.sha256,
            "phash_algo": self.phash_algo,
            "distance_max": self.distance_max,
            "confiance": self.confiance,
            "action": "aucune_lecture_seule",
            "suppression_automatique": False,
            "membre_designe_suppression": None,
            "recommandation": "revue_humaine_uniquement",
        }


@dataclass(frozen=True)
class ResultatDedupe:
    """Rapport honnête ou refus fail-closed ; jamais de suppression."""

    statut: str  # rapport | refuse
    code: str
    mode: Optional[str] = None
    detail: Optional[str] = None
    groupes: tuple = ()
    groupes_total: int = 0
    tronque_groupes: bool = False
    medias_examines: int = 0
    medias_exclus_revoques: int = 0
    medias_sans_phash: int = 0
    anomalies: tuple = ()
    avertissements: tuple = ()

    def to_dict(self) -> dict:
        return {
            "statut": self.statut,
            "code": self.code,
            "mode": self.mode,
            "detail": self.detail,
            "groupes": [g.to_dict() for g in self.groupes],
            "groupes_total": self.groupes_total,
            "tronque_groupes": self.tronque_groupes,
            "medias_examines": self.medias_examines,
            "medias_exclus_revoques": self.medias_exclus_revoques,
            "medias_sans_phash": self.medias_sans_phash,
            "anomalies": list(self.anomalies),
            "avertissements": list(self.avertissements),
            "suppression_automatique": False,
        }


def _refus(code: str, detail: Optional[str] = None,
           mode: Optional[str] = None) -> ResultatDedupe:
    return ResultatDedupe(statut="refuse", code=code, detail=detail,
                          mode=mode)


def _hamming(phash_a: str, phash_b: str) -> int:
    return (int(phash_a, 16) ^ int(phash_b, 16)).bit_count()


class RegistreDedupe:
    """Registre hôte simulé + analyse lecture seule pour l'IA."""

    def __init__(self, bornes: Optional[BornesDedupe] = None) -> None:
        if bornes is not None and not isinstance(bornes, BornesDedupe):
            raise ValueError("bornes invalides")
        self._bornes = bornes or BornesDedupe()
        self._medias: dict = {}

    # -- côté hôte -----------------------------------------------------

    def enregistrer(self, media: MediaDeclare) -> bool:
        """Enregistre un média déclaré. True si nouveau, False si déjà
        présent à l'identique (idempotent). Conflit d'`asset_id` ou
        registre plein : ValueError, jamais d'écrasement silencieux."""
        if not isinstance(media, MediaDeclare):
            raise ValueError("media invalide")
        existant = self._medias.get(media.asset_id)
        if existant is not None:
            if existant == media:
                return False
            raise ValueError("asset_id en conflit")
        if len(self._medias) >= self._bornes.max_medias:
            raise ValueError("registre plein")
        self._medias[media.asset_id] = media
        return True

    def snapshot(self) -> tuple:
        """État du registre trié, pour prouver la non-mutation."""
        return tuple(self._medias[k] for k in sorted(self._medias))

    # -- côté IA : demande fermée, lecture seule -----------------------

    def analyser(self, demande: object) -> ResultatDedupe:
        if not isinstance(demande, dict):
            return _refus("entree_invalide")
        if any(not isinstance(cle, str) for cle in demande):
            return _refus("entree_invalide")
        cles = set(demande)
        for interdits, code in (
                (_CHAMPS_SUPPRESSION, "suppression_interdite"),
                (_CHAMPS_CHEMIN, "chemin_libre_interdit"),
                (_CHAMPS_DONNEES_HOTE, "donnees_hote_interdites")):
            trouves = sorted(cles & interdits)
            if trouves:
                return _refus(code, detail=trouves[0])
        if cles - _CHAMPS_DEMANDE:
            return _refus("champ_inconnu")
        if "mode" not in demande:
            return _refus("champ_manquant", detail="mode")
        mode = demande["mode"]
        if not isinstance(mode, str) or mode not in MODES:
            return _refus("mode_invalide")
        perceptuel = mode != "exact"

        if perceptuel and "seuil_hamming" not in demande:
            return _refus("champ_manquant", detail="seuil_hamming",
                          mode=mode)
        if not perceptuel and "seuil_hamming" in demande:
            return _refus("champ_superflu", detail="seuil_hamming",
                          mode=mode)
        seuil = demande.get("seuil_hamming")
        if perceptuel:
            if not _entier_strict(seuil) or seuil < 0:
                return _refus("seuil_invalide", mode=mode)
            if seuil > SEUIL_HAMMING_MAX:
                return _refus("seuil_excessif", mode=mode)

        kind = demande.get("kind")
        if "kind" in demande and (not isinstance(kind, str)
                                  or kind not in KINDS):
            return _refus("kind_invalide", mode=mode)

        limite_groupes = self._bornes.limite_groupes_defaut
        limite_par_groupe = self._bornes.limite_par_groupe_defaut
        for nom, plafond in (("limite_groupes", LIMITE_GROUPES_PLAFOND),
                             ("limite_par_groupe",
                              LIMITE_PAR_GROUPE_PLAFOND)):
            if nom in demande:
                valeur = demande[nom]
                if not _entier_strict(valeur) or valeur < 1:
                    return _refus("limite_invalide", detail=nom, mode=mode)
                if valeur > plafond:
                    return _refus("limite_excessive", detail=nom, mode=mode)
                if nom == "limite_groupes":
                    limite_groupes = valeur
                else:
                    limite_par_groupe = valeur

        examines = [m for m in self.snapshot()
                    if kind is None or m.kind == kind]
        actifs = [m for m in examines if m.etat == "actif"]
        revoques = len(examines) - len(actifs)
        avec_phash = [m for m in actifs if m.phash is not None]
        sans_phash = len(actifs) - len(avec_phash) if perceptuel else 0

        if perceptuel and len(avec_phash) \
                > self._bornes.max_medias_perceptuel:
            # Refus entier, pas d'échantillonnage silencieux : l'IA peut
            # restreindre par kind ou demander le mode exact seul.
            return _refus("trop_de_medias_perceptuel", mode=mode)

        anomalies: set = set()
        avertissements: set = set()
        groupes: list = []
        ensembles_exacts: set = set()

        if mode != "perceptuel":
            paires_exactes, anomalies_exactes = self._groupes_exacts(
                actifs, limite_par_groupe)
            groupes.extend(g for g, _ in paires_exactes)
            anomalies.update(anomalies_exactes)
            # Ensembles complets (avant troncature d'affichage) pour
            # dédupliquer le rapport exact/perceptuel sans ambiguïté.
            ensembles_exacts = {ids for _, ids in paires_exactes}

        if perceptuel:
            for groupe, ids, inclut in self._groupes_perceptuels(
                    avec_phash, seuil, limite_par_groupe):
                # Même ensemble déjà rapporté en exact : pas de doublon
                # de rapport. Un sur-ensemble perceptuel est conservé.
                if ids in ensembles_exacts:
                    continue
                groupes.append(groupe)
                if inclut:
                    avertissements.add(
                        "groupe_perceptuel_inclut_doublons_exacts")
            if actifs and not avec_phash:
                avertissements.add("aucun_phash_declare")
        if not actifs:
            avertissements.add("registre_vide")

        groupes.sort(key=lambda g: (-g.taille_reelle,
                                    0 if g.type == "exact" else 1,
                                    g.kind, g.membres[0]))
        total = len(groupes)
        return ResultatDedupe(
            statut="rapport", code="rapport_lecture_seule", mode=mode,
            groupes=tuple(groupes[:limite_groupes]),
            groupes_total=total,
            tronque_groupes=total > limite_groupes,
            medias_examines=len(actifs),
            medias_exclus_revoques=revoques,
            medias_sans_phash=sans_phash,
            anomalies=tuple(sorted(anomalies)),
            avertissements=tuple(sorted(avertissements)),
        )

    # -- groupements ---------------------------------------------------

    @staticmethod
    def _groupes_exacts(actifs, limite_par_groupe):
        par_hash: dict = {}
        kinds_par_hash: dict = {}
        for media in actifs:
            par_hash.setdefault((media.kind, media.sha256),
                                []).append(media)
            kinds_par_hash.setdefault(media.sha256, set()).add(media.kind)
        groupes, anomalies = [], set()
        for sha256, kinds in sorted(kinds_par_hash.items()):
            if len(kinds) > 1:
                anomalies.add(
                    f"hash_partage_kinds_differents:{sha256[:12]}")
        for (kind, sha256), membres in sorted(par_hash.items()):
            if len(membres) < 2:
                continue
            if len(kinds_par_hash[sha256]) > 1:
                continue
            if len({m.taille_octets for m in membres}) > 1:
                anomalies.add(
                    f"taille_incoherente_meme_hash:{kind}:{sha256[:12]}")
                continue
            ids = sorted(m.asset_id for m in membres)
            groupes.append((GroupeDoublons(
                type="exact", kind=kind,
                membres=tuple(ids[:limite_par_groupe]),
                taille_reelle=len(ids),
                tronque=len(ids) > limite_par_groupe,
                sha256=sha256), frozenset(ids)))
        return groupes, anomalies

    @staticmethod
    def _groupes_perceptuels(avec_phash, seuil, limite_par_groupe):
        partitions: dict = {}
        for media in avec_phash:
            partitions.setdefault((media.kind, media.phash_algo),
                                  []).append(media)
        groupes = []
        for (kind, algo), membres in sorted(partitions.items()):
            restants = sorted(membres, key=lambda m: m.asset_id)
            while restants:
                graine, candidats = restants[0], restants[1:]
                groupe, rejetes = [graine], []
                for candidat in candidats:
                    # Liaison complète : proche de TOUS les membres,
                    # pas seulement de la graine (anti-enchaînement).
                    if all(_hamming(candidat.phash, m.phash) <= seuil
                           for m in groupe):
                        groupe.append(candidat)
                    else:
                        rejetes.append(candidat)
                restants = rejetes
                if len(groupe) < 2:
                    continue
                inclut_exacts = \
                    len({m.sha256 for m in groupe}) < len(groupe)
                distance_max = max(
                    _hamming(a.phash, b.phash)
                    for i, a in enumerate(groupe) for b in groupe[i + 1:])
                ids = sorted(m.asset_id for m in groupe)
                groupes.append((GroupeDoublons(
                    type="perceptuel", kind=kind,
                    membres=tuple(ids[:limite_par_groupe]),
                    taille_reelle=len(ids),
                    tronque=len(ids) > limite_par_groupe,
                    phash_algo=algo, distance_max=distance_max),
                    frozenset(ids), inclut_exacts))
        return groupes


def main() -> int:
    """Preuve rejouable : rapport exact+perceptuel, puis refus."""
    registre = RegistreDedupe()
    sha_a, sha_b, sha_c = "a" * 64, "b" * 64, "c" * 64
    for media in (
            MediaDeclare("asset_clip_un", "video", sha_a, 1000,
                         "phash64", "0000000000000000"),
            MediaDeclare("asset_clip_deux", "video", sha_a, 1000,
                         "phash64", "0000000000000000"),
            MediaDeclare("asset_clip_trois", "video", sha_b, 2000,
                         "phash64", "0000000000000003"),
            MediaDeclare("asset_clip_quatre", "video", sha_c, 3000,
                         "phash64", "ffffffffffffffff"),
            MediaDeclare("asset_voix_un", "audio", "d" * 64, 500)):
        registre.enregistrer(media)
    rapport = registre.analyser(
        {"mode": "exact_et_perceptuel", "seuil_hamming": 4})
    print(json.dumps(rapport.to_dict(), ensure_ascii=False, indent=2))
    refus = registre.analyser({"mode": "exact", "supprimer": True})
    print(json.dumps(refus.to_dict(), ensure_ascii=False))
    assert rapport.statut == "rapport"
    assert refus.code == "suppression_interdite"
    assert all(not g.to_dict()["suppression_automatique"]
               for g in rapport.groupes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

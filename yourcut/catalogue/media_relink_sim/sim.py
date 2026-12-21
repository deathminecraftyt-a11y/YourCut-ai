"""Prototype pur « contrat reliaison médias manquants par hash ».

YourCut AI by Quantum — simulation mémoire seulement, aucun branchement
produit. L'IA ne fournit jamais de chemin libre : uniquement un objet
fermé ``{asset_id, sha256, candidat_id?}``. L'hôte (simulé par des
fixtures mémoire) a au préalable enregistré les assets du projet avec
leur empreinte attendue et déposé les candidats trouvés dans une zone
approuvée, sous des ``candidat_id`` opaques ; ni nom interne ni chemin
n'est jamais exposé à l'IA ni repris dans un rapport ou le journal.

Règles du contrat simulé :

- reliaison seulement si l'asset est ``manquant``, si le hash demandé
  égale l'empreinte enregistrée, et si exactement un candidat confiné
  a cette empreinte réelle (calculée sur le contenu fixture) ;
- ambiguïté (plusieurs candidats valides, même hash) refusée sans
  mutation, sauf sélection explicite d'un ``candidat_id`` opaque
  renvoyé par la proposition — jamais un chemin ;
- aucun candidat : rapport honnête ``toujours_manquant``, rien fabriqué ;
- journal append-only (séquence logique, aucun horodatage inventé) et
  undo d'une reliaison précise, qui restaure ``manquant`` en ajoutant
  une entrée d'annulation, sans jamais effacer l'historique.

Contexte catalogue 1320 : id 75 « Relier des médias manquants »
(``codee_non_prouvee``), id 110 médias hors ligne, id 1205
relocalisation par empreinte exacte, ambiguïté refusée. Ce prototype
ne re-promouvoit aucun id. Contrat : ``docs/catalogue/media-relink-sim.md``.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional

MAX_BYTES_DEFAUT = 512 * 1024 * 1024
MAX_CANDIDATS_DEFAUT = 10000
NOM_INTERNE_MAX = 255

_ASSET_ID_RE = re.compile(r"asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_CANDIDAT_ID_RE = re.compile(r"cand_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_HASH_RE = re.compile(r"[0-9a-f]{64}")
_LECTEUR_RE = re.compile(r"^[A-Za-z]:")
_CHAMPS_RELIAISON = frozenset({"asset_id", "sha256", "candidat_id"})
_CHAMPS_ANNULATION = frozenset({"asset_id", "seq"})
_CHAMPS_CHEMIN = frozenset({
    "path", "filepath", "file_path", "chemin", "source", "source_path",
    "url", "uri", "filename", "file_name", "nom_fichier", "dossier",
    "repertoire", "directory", "folder", "location", "emplacement",
    "ancien_chemin", "nouveau_chemin", "old_path", "new_path",
})
_NOMS_RESERVES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)})

ETATS = frozenset({"en_ligne", "manquant", "relie"})


@dataclass(frozen=True)
class BornesReliaison:
    """Plafonds du contrat. Erreur de programmation si invalides."""

    max_bytes: int = MAX_BYTES_DEFAUT
    max_candidats: int = MAX_CANDIDATS_DEFAUT

    def __post_init__(self) -> None:
        for nom in ("max_bytes", "max_candidats"):
            valeur = getattr(self, nom)
            if isinstance(valeur, bool) or not isinstance(valeur, int) \
                    or valeur <= 0:
                raise ValueError(f"borne invalide: {nom}")


@dataclass(frozen=True)
class CandidatHote:
    """Candidat déposé par l'hôte après balayage d'une zone approuvée.

    ``nom_interne`` et les drapeaux de confinement décrivent ce que
    l'hôte a résolu de son côté ; jamais exposés à l'IA.
    """

    candidat_id: str
    contenu: bytes
    nom_interne: str
    est_lien_symbolique: bool = False
    resolu_dans_racine: bool = True
    taille_declaree: Optional[int] = None


@dataclass(frozen=True)
class EntreeJournal:
    """Entrée append-only, sans chemin ni horodatage fabriqué."""

    seq: int
    type: str  # reliaison | annulation
    asset_id: str
    sha256: str
    candidat_id: str
    etat_avant: str
    etat_apres: str
    seq_annulee: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "seq": self.seq, "type": self.type,
            "asset_id": self.asset_id, "sha256": self.sha256,
            "candidat_id": self.candidat_id,
            "etat_avant": self.etat_avant, "etat_apres": self.etat_apres,
            "seq_annulee": self.seq_annulee,
        }


@dataclass(frozen=True)
class ResultatReliaison:
    """Issue honnête : jamais un succès fabriqué, aucun chemin.

    ``statut`` ∈ {relie, proposition, deduplique, toujours_manquant,
    ambigu, annule, refuse} ; ``code`` stable et testable.
    """

    statut: str
    code: str
    message: str
    asset_id: Optional[str] = None
    candidat_id: Optional[str] = None
    candidats: tuple = ()
    seq_journal: Optional[int] = None
    avertissements: tuple = ()

    def to_dict(self) -> dict:
        return {
            "statut": self.statut, "code": self.code,
            "message": self.message, "asset_id": self.asset_id,
            "candidat_id": self.candidat_id,
            "candidats": list(self.candidats),
            "seq_journal": self.seq_journal,
            "avertissements": list(self.avertissements),
        }


def _refus(code, message, asset_id=None, candidats=()):
    return ResultatReliaison("refuse", code, message, asset_id,
                             None, tuple(candidats))


def _ressemble_a_un_chemin(valeur: str) -> bool:
    return ("/" in valeur or "\\" in valeur or ".." in valeur
            or valeur.startswith("~") or bool(_LECTEUR_RE.match(valeur))
            or "\x00" in valeur)


def _valider_objet_ferme(brut, champs_admis, champs_requis):
    """Retourne un ResultatReliaison de refus, ou None si l'objet est fermé."""
    if not isinstance(brut, dict):
        return _refus("demande_invalide", "demande non-objet")
    for cle in brut:
        if not isinstance(cle, str):
            return _refus("demande_invalide", "clé non textuelle")
        if cle in _CHAMPS_CHEMIN:
            return _refus(
                "chemin_libre_interdit",
                "aucun chemin libre pour l'IA : asset_id + hash seulement")
        if cle not in champs_admis:
            return _refus("champ_inconnu", f"champ non admis: {cle}")
    for requis in champs_requis:
        if requis not in brut:
            return _refus("champ_manquant", f"champ requis: {requis}")
    return None


def _valider_asset_id(valeur):
    """Retourne (asset_id, None) ou (None, refus)."""
    if not isinstance(valeur, str):
        return None, _refus("asset_id_invalide", "asset_id non textuel")
    if _ressemble_a_un_chemin(valeur):
        return None, _refus("chemin_libre_interdit",
                            "asset_id ne doit pas être un chemin")
    if not _ASSET_ID_RE.fullmatch(valeur):
        return None, _refus("asset_id_invalide",
                            "asset_id hors format stable asset_…")
    return valeur, None


@dataclass
class _Asset:
    asset_id: str
    sha256_attendu: str
    etat: str
    candidat_id: Optional[str] = None
    seq_reliaison: Optional[int] = None


@dataclass
class RegistreReliaison:
    """Assets du projet + candidats hôtes + journal, mémoire seulement."""

    bornes: BornesReliaison = field(default_factory=BornesReliaison)
    _assets: dict = field(default_factory=dict)
    _candidats: dict = field(default_factory=dict)
    # Empreinte calculée une fois au dépôt (l'hôte réel indexera par
    # hash) : une reliaison ne re-hache pas tout le dépôt.
    _hash_candidats: dict = field(default_factory=dict)
    _journal: list = field(default_factory=list)

    # -- côté hôte (jamais exposé à l'IA) -------------------------------
    def enregistrer_asset(self, asset_id, sha256_attendu,
                          etat="manquant") -> None:
        """Enregistre un asset du projet. Erreur hôte si invalide/doublon."""
        if not isinstance(asset_id, str) \
                or not _ASSET_ID_RE.fullmatch(asset_id):
            raise ValueError("enregistrement hôte invalide: asset_id")
        if not isinstance(sha256_attendu, str) \
                or not _HASH_RE.fullmatch(sha256_attendu):
            raise ValueError("enregistrement hôte invalide: sha256")
        if etat not in ("en_ligne", "manquant"):
            raise ValueError("enregistrement hôte invalide: etat initial")
        if asset_id in self._assets:
            raise ValueError("enregistrement hôte en doublon: asset_id")
        self._assets[asset_id] = _Asset(asset_id, sha256_attendu, etat)

    def deposer_candidat(self, candidat: CandidatHote) -> None:
        """Dépose un candidat balayé par l'hôte. Erreur hôte si doublon."""
        if not isinstance(candidat, CandidatHote) \
                or not isinstance(candidat.candidat_id, str) \
                or not _CANDIDAT_ID_RE.fullmatch(candidat.candidat_id):
            raise ValueError("dépôt hôte invalide: candidat_id")
        if candidat.candidat_id in self._candidats:
            raise ValueError("dépôt hôte en doublon: candidat_id")
        if len(self._candidats) >= self.bornes.max_candidats:
            raise ValueError("dépôt hôte refusé: plafond de candidats")
        self._candidats[candidat.candidat_id] = candidat
        self._hash_candidats[candidat.candidat_id] = (
            hashlib.sha256(candidat.contenu).hexdigest()
            if isinstance(candidat.contenu, bytes) else None)

    def retirer_candidat(self, candidat_id) -> bool:
        """L'hôte retire un candidat (zone débranchée…). True si présent.

        Ne touche ni aux assets déjà reliés ni au journal : l'undo reste
        possible, l'état relié n'est pas réécrit en silence.
        """
        self._hash_candidats.pop(candidat_id, None)
        return self._candidats.pop(candidat_id, None) is not None

    # -- lecture honnête -------------------------------------------------
    def etat(self, asset_id) -> dict:
        if not isinstance(asset_id, str) \
                or not _ASSET_ID_RE.fullmatch(asset_id):
            return {"asset_id": None, "statut": "asset_id_invalide"}
        asset = self._assets.get(asset_id)
        if asset is None:
            return {"asset_id": asset_id, "statut": "asset_inconnu"}
        return {"asset_id": asset_id, "statut": asset.etat,
                "sha256": asset.sha256_attendu,
                "candidat_id": asset.candidat_id,
                "seq_reliaison": asset.seq_reliaison}

    def rapport_manquants(self) -> tuple:
        """Assets manquants, asset_id + hash seulement, ordre stable."""
        return tuple(
            {"asset_id": a.asset_id, "sha256": a.sha256_attendu}
            for a in sorted(self._assets.values(),
                            key=lambda a: a.asset_id)
            if a.etat == "manquant")

    def journal(self) -> tuple:
        """Copie du journal append-only (entrées gelées)."""
        return tuple(self._journal)

    # -- contrat IA ------------------------------------------------------
    def proposer(self, brut) -> ResultatReliaison:
        """Dry-run : aucune mutation, aucune entrée de journal."""
        return self._evaluer(brut, appliquer=False)

    def relier(self, brut) -> ResultatReliaison:
        return self._evaluer(brut, appliquer=True)

    def annuler(self, brut) -> ResultatReliaison:
        """Undo d'une reliaison précise : restaure ``manquant``."""
        refus = _valider_objet_ferme(brut, _CHAMPS_ANNULATION,
                                     ("asset_id", "seq"))
        if refus is not None:
            return refus
        asset_id, refus = _valider_asset_id(brut["asset_id"])
        if refus is not None:
            return refus
        seq = brut["seq"]
        if isinstance(seq, bool) or not isinstance(seq, int) or seq <= 0:
            return _refus("seq_invalide", "seq entière strictement positive",
                          asset_id)
        entree = next((e for e in self._journal if e.seq == seq), None)
        if entree is None:
            return _refus("seq_inconnue", "aucune entrée de journal à ce seq",
                          asset_id)
        if entree.type != "reliaison":
            return _refus("undo_non_reliaison",
                          "seule une reliaison peut être annulée", asset_id)
        if entree.asset_id != asset_id:
            return _refus("undo_asset_incoherent",
                          "le seq visé concerne un autre asset", asset_id)
        if any(e.type == "annulation" and e.seq_annulee == seq
               for e in self._journal):
            return _refus("deja_annulee", "reliaison déjà annulée", asset_id)
        asset = self._assets.get(asset_id)
        if asset is None or asset.etat != "relie" \
                or asset.seq_reliaison != seq \
                or asset.candidat_id != entree.candidat_id:
            return _refus(
                "undo_etat_incoherent",
                "l'état courant ne correspond plus à cette reliaison "
                "(reliaison plus récente ou état modifié)", asset_id)
        asset.etat = "manquant"
        asset.candidat_id = None
        asset.seq_reliaison = None
        annulation = self._ajouter_journal(
            "annulation", asset, entree.candidat_id,
            "relie", "manquant", seq_annulee=seq)
        return ResultatReliaison(
            "annule", "annule",
            "reliaison annulée : asset de nouveau manquant, "
            "historique conservé",
            asset_id, entree.candidat_id, (), annulation.seq)

    # -- internes ---------------------------------------------------------
    def _ajouter_journal(self, type_, asset, candidat_id,
                         etat_avant, etat_apres, seq_annulee=None):
        entree = EntreeJournal(
            seq=len(self._journal) + 1, type=type_,
            asset_id=asset.asset_id, sha256=asset.sha256_attendu,
            candidat_id=candidat_id, etat_avant=etat_avant,
            etat_apres=etat_apres, seq_annulee=seq_annulee)
        self._journal.append(entree)
        return entree

    def _evaluer(self, brut, appliquer: bool) -> ResultatReliaison:
        refus = _valider_objet_ferme(brut, _CHAMPS_RELIAISON,
                                     ("asset_id", "sha256"))
        if refus is not None:
            return refus
        asset_id, refus = _valider_asset_id(brut["asset_id"])
        if refus is not None:
            return refus
        empreinte = brut["sha256"]
        if not isinstance(empreinte, str) \
                or not _HASH_RE.fullmatch(empreinte):
            return _refus("hash_invalide",
                          "sha256 canonique requis : 64 hex minuscules",
                          asset_id)
        candidat_demande = brut.get("candidat_id")
        if "candidat_id" in brut and candidat_demande is None:
            return _refus("candidat_id_invalide",
                          "candidat_id null explicite refusé", asset_id)
        if candidat_demande is not None:
            if not isinstance(candidat_demande, str):
                return _refus("candidat_id_invalide",
                              "candidat_id non textuel", asset_id)
            if _ressemble_a_un_chemin(candidat_demande):
                return _refus("chemin_libre_interdit",
                              "candidat_id ne doit pas être un chemin",
                              asset_id)
            if not _CANDIDAT_ID_RE.fullmatch(candidat_demande):
                return _refus("candidat_id_invalide",
                              "candidat_id hors format opaque cand_…",
                              asset_id)

        asset = self._assets.get(asset_id)
        if asset is None:
            return _refus("asset_inconnu",
                          "asset_id absent du projet : rien relié", asset_id)
        if empreinte != asset.sha256_attendu:
            return _refus(
                "hash_incoherent",
                "hash demandé ≠ empreinte enregistrée pour cet asset : "
                "reliaison vers un autre contenu refusée", asset_id)
        if asset.etat == "en_ligne":
            return _refus("asset_deja_en_ligne",
                          "asset non manquant : reliaison sans objet",
                          asset_id)
        if asset.etat == "relie":
            if candidat_demande is None \
                    or candidat_demande == asset.candidat_id:
                return ResultatReliaison(
                    "deduplique", "deja_relie",
                    "déjà relié à ce candidat : aucun doublon, "
                    "aucune entrée de journal ajoutée",
                    asset_id, asset.candidat_id, (),
                    asset.seq_reliaison)
            return _refus(
                "deja_relie_autre_candidat",
                "déjà relié à un autre candidat : annuler (undo) "
                "avant toute autre reliaison", asset_id)

        # Candidats dont l'empreinte réelle égale l'empreinte attendue,
        # partagés entre confinés valides et rejetés (fail-closed).
        valides, rejetes = [], []
        invalides_sans_hash = {}
        for candidat in self._candidats.values():
            if not isinstance(candidat.contenu, bytes):
                # Sans octets, aucune empreinte calculable : ce candidat
                # ne correspond à aucun asset. Il n'est signalé que s'il
                # est explicitement choisi, jamais en bruit de fond.
                invalides_sans_hash[candidat.candidat_id] = (
                    "entree_invalide", "contenu mémoire non-octets")
                continue
            if self._hash_candidats.get(candidat.candidat_id) != empreinte:
                continue  # autre contenu : pas un candidat pour cet asset
            code = self._code_rejet_candidat(candidat)
            if code is None:
                valides.append(candidat.candidat_id)
            else:
                rejetes.append((candidat.candidat_id, code[0], code[1]))
        valides.sort()
        rejetes.sort()
        avertissements = tuple(
            f"candidat_rejete:{cid}:{code}" for cid, code, _ in rejetes)

        if candidat_demande is not None:
            if candidat_demande not in self._candidats:
                return _refus("candidat_inconnu",
                              "candidat_id absent du dépôt hôte", asset_id)
            if candidat_demande in valides:
                choisi = candidat_demande
            elif any(cid == candidat_demande for cid, _, _ in rejetes):
                _, code, message = next(
                    r for r in rejetes if r[0] == candidat_demande)
                return _refus(code, message, asset_id)
            elif candidat_demande in invalides_sans_hash:
                code, message = invalides_sans_hash[candidat_demande]
                return _refus(code, message, asset_id)
            else:
                return _refus(
                    "candidat_hash_incoherent",
                    "le candidat choisi n'a pas l'empreinte attendue",
                    asset_id)
        elif not valides:
            if rejetes:
                # Seuls des candidats non confinés correspondent :
                # refus explicite, jamais d'usage silencieux.
                _, code, message = rejetes[0]
                return ResultatReliaison(
                    "refuse", code, message, asset_id, None,
                    tuple(cid for cid, _, _ in rejetes), None,
                    avertissements)
            return ResultatReliaison(
                "toujours_manquant", "toujours_manquant",
                "aucun candidat avec cette empreinte : asset toujours "
                "manquant, rien fabriqué", asset_id)
        elif len(valides) > 1:
            return ResultatReliaison(
                "ambigu", "ambiguite_refusee",
                "plusieurs candidats confinés ont la même empreinte : "
                "reliaison refusée sans sélection explicite d'un "
                "candidat_id opaque", asset_id, None, tuple(valides),
                None, avertissements)
        else:
            choisi = valides[0]

        if not appliquer:
            return ResultatReliaison(
                "proposition", "proposition_unique",
                "candidat unique (ou sélection explicite) : "
                "aucune mutation, aucun journal",
                asset_id, choisi, tuple(valides), None, avertissements)
        asset.etat = "relie"
        asset.candidat_id = choisi
        entree = self._ajouter_journal("reliaison", asset, choisi,
                                       "manquant", "relie")
        asset.seq_reliaison = entree.seq
        return ResultatReliaison(
            "relie", "relie", "média manquant relié par empreinte exacte",
            asset_id, choisi, tuple(valides), entree.seq, avertissements)

    def _code_rejet_candidat(self, candidat):
        """None si confiné/utilisable, sinon (code, message)."""
        if not isinstance(candidat.est_lien_symbolique, bool) \
                or not isinstance(candidat.resolu_dans_racine, bool):
            return ("entree_invalide",
                    "drapeaux de confinement non booléens")
        if candidat.est_lien_symbolique:
            return ("lien_symbolique_interdit",
                    "lien symbolique refusé comme cible de reliaison")
        if not candidat.resolu_dans_racine:
            return ("hors_racine_confinee",
                    "résolution hors de la racine approuvée")
        nom = candidat.nom_interne
        if not isinstance(nom, str) or not nom \
                or len(nom) > NOM_INTERNE_MAX or nom in (".", "..") \
                or "/" in nom or "\\" in nom or "\x00" in nom \
                or _LECTEUR_RE.match(nom) \
                or nom.rsplit(".", 1)[0].lower() in _NOMS_RESERVES \
                or nom != nom.strip() or nom.endswith(".") \
                or any(ord(c) < 32 or ord(c) == 127 for c in nom):
            return ("traversee_chemin",
                    "nom interne non confiné (traversée/absolu)")
        if len(candidat.contenu) == 0:
            return ("media_vide", "candidat de taille zéro")
        if len(candidat.contenu) > self.bornes.max_bytes:
            return ("taille_excessive",
                    f"taille > plafond {self.bornes.max_bytes} octets")
        if candidat.taille_declaree is not None:
            declaree = candidat.taille_declaree
            if isinstance(declaree, bool) or not isinstance(declaree, int):
                return ("entree_invalide", "taille déclarée non entière")
            if declaree != len(candidat.contenu):
                return ("taille_incoherente",
                        "taille déclarée ≠ taille réelle")
        return None


def main() -> int:
    """Preuve rejouable mémoire : proposition, reliaison, ambiguïté,
    toujours manquant, chemin libre refusé, undo, journal."""
    registre = RegistreReliaison(BornesReliaison(max_bytes=4096))
    contenu = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
    empreinte = hashlib.sha256(contenu).hexdigest()
    autre = hashlib.sha256(b"autre contenu").hexdigest()
    registre.enregistrer_asset("asset_clip_demo", empreinte)
    registre.enregistrer_asset("asset_perdu_demo", autre)
    registre.deposer_candidat(
        CandidatHote("cand_zone_un", contenu, "clip-retrouve.mp4"))
    demande = {"asset_id": "asset_clip_demo", "sha256": empreinte}
    proposition = registre.proposer(demande)
    journal_apres_proposition = len(registre.journal())
    relie = registre.relier(demande)
    doublon = registre.relier(demande)
    manquant = registre.relier(
        {"asset_id": "asset_perdu_demo", "sha256": autre})
    chemin = registre.relier({**demande, "path": "/tmp/clip.mp4"})
    annule = registre.annuler(
        {"asset_id": "asset_clip_demo", "seq": relie.seq_journal})
    # Ambiguïté : deux copies confinées du même contenu.
    registre.deposer_candidat(
        CandidatHote("cand_zone_deux", contenu, "copie.mp4"))
    ambigu = registre.relier(demande)
    choisi = registre.relier({**demande, "candidat_id": "cand_zone_deux"})
    print(f"proposition: {proposition.statut}/{proposition.code} "
          f"candidat={proposition.candidat_id} "
          f"journal={journal_apres_proposition}")
    print(f"reliaison: {relie.statut}/{relie.code} "
          f"candidat={relie.candidat_id} seq={relie.seq_journal}")
    print(f"dedup: {doublon.statut}/{doublon.code}")
    print(f"toujours manquant: {manquant.statut}/{manquant.code}")
    print(f"chemin libre: {chemin.statut}/{chemin.code}")
    print(f"undo: {annule.statut}/{annule.code} seq={annule.seq_journal} "
          f"etat={registre.etat('asset_perdu_demo')['statut']}")
    print(f"ambiguite: {ambigu.statut}/{ambigu.code} "
          f"candidats={list(ambigu.candidats)}")
    print(f"selection explicite: {choisi.statut}/{choisi.code} "
          f"candidat={choisi.candidat_id} seq={choisi.seq_journal}")
    print("journal: " + ", ".join(
        f"{e.seq}:{e.type}:{e.asset_id}->{e.candidat_id}"
        for e in registre.journal()))
    print("aucun fichier lu/ecrit, aucun chemin/nom interne expose")
    attendu = (
        proposition.code, relie.statut, doublon.code, manquant.statut,
        chemin.code, annule.statut, ambigu.code, choisi.candidat_id,
        len(registre.journal()),
        registre.etat("asset_clip_demo")["statut"],
    ) == (
        "proposition_unique", "relie", "deja_relie", "toujours_manquant",
        "chemin_libre_interdit", "annule", "ambiguite_refusee",
        "cand_zone_deux", 3, "relie",
    )
    return 0 if attendu else 1


if __name__ == "__main__":
    raise SystemExit(main())

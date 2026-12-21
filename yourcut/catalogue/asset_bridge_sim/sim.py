"""Prototype pur « pont asset_id » (asset_bridge_sim).

YourCut AI by Quantum — simulation mémoire seulement, aucun branchement
produit, aucun commit/push/MCP. Le pont relie une référence externe
(timeline, interchange, autre outil) à un asset du registre d'UN projet
confiné, uniquement par identité déclarée ``{reference_id, project_id,
asset_id, version, sha256, candidat_id?}``.

Règles du contrat simulé :

- **aucun chemin libre** : tout champ de chemin/URL/contenu est refusé,
  les identifiants sont opaques et validés en ``fullmatch`` ;
- **hash/version** : l'identité est le triplet (asset_id, version,
  sha256 canonique). Aucune substitution silencieuse vers une autre
  version, même plus récente ; un hash différent pour la même version
  est un refus, jamais une reliaison « au plus proche » ;
- **confinement projet** : le pont ne sert qu'un seul ``project_id`` ;
  une demande ou un candidat d'un autre projet est refusé sans révéler
  l'existence ni les identifiants de l'autre projet ;
- **média manquant honnête** : asset/version absent ou média absent ->
  rapport ``toujours_manquant``, rien fabriqué, aucune liaison, journal
  inchangé (les versions présentes du même asset, dans le projet, sont
  listées à titre d'information, jamais substituées) ;
- **reliaison ambiguë refusée** : plusieurs candidats valides de même
  identité -> refus sans mutation, sauf choix explicite d'un
  ``candidat_id`` opaque renvoyé par le rapport d'ambiguïté ;
- **journal/undo déclaré** : journal append-only à séquence logique
  (aucun horodatage inventé), undo d'une liaison précise par
  ``{reference_id, seq}`` qui ajoute une entrée d'annulation sans
  effacer l'historique.

**Aucun fichier média n'est lu** : les hash sont des chaînes déclarées
par l'hôte simulé ; ce prototype ne prouve donc pas qu'un hash
correspond à un fichier réel (vérification à la charge de l'hôte
produit). Contrat : ``docs/catalogue/asset-bridge-sim.md``.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass

VERSION_MAX = 999_999
MAX_ASSETS_DEFAUT = 10_000
MAX_CANDIDATS_DEFAUT = 10_000
MAX_LIAISONS_DEFAUT = 10_000

_PROJET_RE = re.compile(r"proj_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_ASSET_RE = re.compile(r"asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_REFERENCE_RE = re.compile(r"ref_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_CANDIDAT_RE = re.compile(r"cand_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_HASH_RE = re.compile(r"[0-9a-f]{64}")
_LECTEUR_RE = re.compile(r"^[A-Za-z]:")

_CHAMPS_LIAISON = frozenset(
    {"reference_id", "project_id", "asset_id", "version", "sha256",
     "candidat_id"})
_CHAMPS_REQUIS = frozenset(
    {"reference_id", "project_id", "asset_id", "version", "sha256"})
_CHAMPS_ANNULATION = frozenset({"reference_id", "seq"})
_CHAMPS_INTERDITS = frozenset({
    "path", "filepath", "file_path", "chemin", "source", "source_path",
    "url", "uri", "filename", "file_name", "nom_fichier", "dossier",
    "repertoire", "directory", "folder", "location", "emplacement",
    "ancien_chemin", "nouveau_chemin", "old_path", "new_path",
    "content", "contenu", "bytes", "data", "blob",
})


def _refus(code: str, **details) -> dict:
    return {"statut": "refuse", "code": code, **details}


def _ressemble_chemin(valeur: str) -> bool:
    return ("/" in valeur or "\\" in valeur or ".." in valeur
            or valeur.startswith("~") or "\x00" in valeur
            or bool(_LECTEUR_RE.match(valeur)))


def _valider_id(valeur, motif: re.Pattern, code_format: str):
    """Retourne un dict de refus ou None si l'identifiant est valide."""
    if not isinstance(valeur, str):
        return _refus("entree_invalide")
    if _ressemble_chemin(valeur):
        return _refus("chemin_libre_interdit")
    if not motif.fullmatch(valeur):
        return _refus(code_format)
    return None


def _valider_version(valeur):
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        return _refus("version_invalide")
    if not 1 <= valeur <= VERSION_MAX:
        return _refus("version_invalide")
    return None


def _valider_hash(valeur):
    if not isinstance(valeur, str) or not _HASH_RE.fullmatch(valeur):
        return _refus("hash_invalide")
    return None


def _valider_objet_ferme(demande, champs: frozenset, requis: frozenset):
    if not isinstance(demande, dict):
        return _refus("entree_invalide")
    cles = set(demande)
    if cles & _CHAMPS_INTERDITS:
        return _refus("chemin_libre_interdit")
    if cles - champs:
        return _refus("champ_inconnu")
    if requis - cles:
        return _refus("champ_manquant")
    return None


@dataclass(frozen=True)
class BornesPont:
    max_assets: int = MAX_ASSETS_DEFAUT
    max_candidats: int = MAX_CANDIDATS_DEFAUT
    max_liaisons: int = MAX_LIAISONS_DEFAUT

    def __post_init__(self):
        for nom in ("max_assets", "max_candidats", "max_liaisons"):
            valeur = getattr(self, nom)
            if isinstance(valeur, bool) or not isinstance(valeur, int) \
                    or valeur < 1:
                raise ValueError(f"borne invalide: {nom}")


class PontAssetSim:
    """Pont confiné à un projet. Non thread-safe (déclaré).

    Côté hôte simulé (jamais exposé à l'IA) : ``enregistrer_asset`` et
    ``deposer_candidat`` déclarent identité, hash et présence. Aucun
    contenu média n'entre ni n'est lu.
    """

    def __init__(self, project_id: str, bornes: BornesPont | None = None):
        refus = _valider_id(project_id, _PROJET_RE, "project_id_invalide")
        if refus is not None:
            raise ValueError(refus["code"])
        self._project_id = project_id
        self._bornes = bornes or BornesPont()
        # (asset_id, version) -> {"sha256": str, "present": bool}
        self._assets: dict[tuple[str, int], dict] = {}
        # candidat_id -> {project_id, asset_id, version, sha256, present}
        self._candidats: dict[str, dict] = {}
        # reference_id -> {asset_id, version, sha256, candidat_id, seq}
        self._liaisons: dict[str, dict] = {}
        self._journal: list[dict] = []
        self._seq = 0

    # -- côté hôte simulé -------------------------------------------------
    def enregistrer_asset(self, asset_id, version, sha256, present) -> dict:
        for refus in (_valider_id(asset_id, _ASSET_RE, "asset_id_invalide"),
                      _valider_version(version), _valider_hash(sha256)):
            if refus is not None:
                return refus
        if not isinstance(present, bool):
            return _refus("entree_invalide")
        cle = (asset_id, version)
        existant = self._assets.get(cle)
        if existant is not None:
            if existant == {"sha256": sha256, "present": present}:
                return {"statut": "deduplique", "code": "deja_enregistre"}
            return _refus("conflit_enregistrement")
        if len(self._assets) >= self._bornes.max_assets:
            return _refus("capacite_atteinte")
        self._assets[cle] = {"sha256": sha256, "present": present}
        return {"statut": "enregistre", "code": "ok"}

    def deposer_candidat(self, candidat_id, project_id, asset_id, version,
                         sha256, present) -> dict:
        for refus in (
                _valider_id(candidat_id, _CANDIDAT_RE, "candidat_id_invalide"),
                _valider_id(project_id, _PROJET_RE, "project_id_invalide"),
                _valider_id(asset_id, _ASSET_RE, "asset_id_invalide"),
                _valider_version(version), _valider_hash(sha256)):
            if refus is not None:
                return refus
        if not isinstance(present, bool):
            return _refus("entree_invalide")
        fiche = {"project_id": project_id, "asset_id": asset_id,
                 "version": version, "sha256": sha256, "present": present}
        existant = self._candidats.get(candidat_id)
        if existant is not None:
            if existant == fiche:
                return {"statut": "deduplique", "code": "deja_depose"}
            return _refus("conflit_enregistrement")
        if len(self._candidats) >= self._bornes.max_candidats:
            return _refus("capacite_atteinte")
        self._candidats[candidat_id] = fiche
        return {"statut": "depose", "code": "ok"}

    # -- côté IA : liaison ------------------------------------------------
    def lier(self, demande) -> dict:
        refus = _valider_objet_ferme(demande, _CHAMPS_LIAISON, _CHAMPS_REQUIS)
        if refus is not None:
            return refus
        reference_id = demande["reference_id"]
        project_id = demande["project_id"]
        asset_id = demande["asset_id"]
        version = demande["version"]
        sha256 = demande["sha256"]
        candidat_id = demande.get("candidat_id")
        for refus in (
                _valider_id(reference_id, _REFERENCE_RE,
                            "reference_id_invalide"),
                _valider_id(project_id, _PROJET_RE, "project_id_invalide"),
                _valider_id(asset_id, _ASSET_RE, "asset_id_invalide"),
                _valider_version(version), _valider_hash(sha256)):
            if refus is not None:
                return refus
        if "candidat_id" in demande:
            refus = _valider_id(candidat_id, _CANDIDAT_RE,
                                "candidat_id_invalide")
            if refus is not None:
                return refus
        # Confinement : un autre projet ne reçoit aucune information.
        if project_id != self._project_id:
            return _refus("hors_projet")

        cible = {"asset_id": asset_id, "version": version, "sha256": sha256,
                 "candidat_id": candidat_id}
        existante = self._liaisons.get(reference_id)
        if existante is not None:
            meme_cible = all(existante[k] == cible[k] for k in
                             ("asset_id", "version", "sha256")) and (
                candidat_id is None
                or existante["candidat_id"] == candidat_id)
            if meme_cible:
                return {"statut": "deduplique", "code": "deja_lie",
                        "reference_id": reference_id,
                        "seq": existante["seq"]}
            return _refus("deja_lie_autre_cible",
                          reference_id=reference_id)
        if len(self._liaisons) >= self._bornes.max_liaisons:
            return _refus("capacite_atteinte")

        fiche = self._assets.get((asset_id, version))
        if fiche is not None and fiche["sha256"] != sha256:
            # Même version, autre contenu : refus, candidat ou non.
            return _refus("hash_incoherent", reference_id=reference_id,
                          asset_id=asset_id, version=version)
        if candidat_id is None and fiche is not None and fiche["present"]:
            return self._consigner(reference_id, cible, via="registre")

        # Média absent du registre (ou choix explicite) : candidats.
        raison = self._raison_manquant(asset_id, version, fiche)
        if candidat_id is not None:
            return self._lier_candidat_explicite(reference_id, cible, raison)
        valides, rejetes_hors_projet = [], 0
        for cid, cand in self._candidats.items():
            if (cand["asset_id"], cand["version"], cand["sha256"]) != \
                    (asset_id, version, sha256) or not cand["present"]:
                continue
            if cand["project_id"] != self._project_id:
                rejetes_hors_projet += 1
            else:
                valides.append(cid)
        valides.sort()
        if len(valides) > 1:
            return {"statut": "ambigu", "code": "ambiguite_refusee",
                    "reference_id": reference_id, "asset_id": asset_id,
                    "version": version, "candidat_ids": valides}
        if len(valides) == 1:
            cible["candidat_id"] = valides[0]
            resultat = self._consigner(reference_id, cible, via="candidat")
            if rejetes_hors_projet:
                resultat["avertissements"] = [
                    f"candidats_hors_projet_ignores:{rejetes_hors_projet}"]
            return resultat
        if rejetes_hors_projet:
            # Ni identifiant ni détail de l'autre projet : code + compte.
            return _refus("hors_projet", reference_id=reference_id,
                          candidats_hors_projet=rejetes_hors_projet)
        return {"statut": "manquant", "code": "toujours_manquant",
                "raison": raison, "reference_id": reference_id,
                "asset_id": asset_id, "version": version,
                "versions_presentes": self._versions_presentes(asset_id)}

    def _lier_candidat_explicite(self, reference_id, cible, raison) -> dict:
        cand = self._candidats.get(cible["candidat_id"])
        if cand is None:
            return _refus("candidat_inconnu", reference_id=reference_id)
        if cand["project_id"] != self._project_id:
            return _refus("hors_projet", reference_id=reference_id)
        if (cand["asset_id"], cand["version"], cand["sha256"]) != (
                cible["asset_id"], cible["version"], cible["sha256"]):
            return _refus("candidat_incoherent", reference_id=reference_id)
        if not cand["present"]:
            return {"statut": "manquant", "code": "toujours_manquant",
                    "raison": raison, "reference_id": reference_id,
                    "asset_id": cible["asset_id"],
                    "version": cible["version"],
                    "versions_presentes":
                        self._versions_presentes(cible["asset_id"])}
        return self._consigner(reference_id, cible, via="candidat")

    def _raison_manquant(self, asset_id, version, fiche) -> str:
        if fiche is not None:
            return "media_manquant" if not fiche["present"] \
                else "hash_incoherent"
        if any(a == asset_id for a, _ in self._assets):
            return "version_manquante"
        return "asset_inconnu"

    def _versions_presentes(self, asset_id) -> list[int]:
        return sorted(v for (a, v), f in self._assets.items()
                      if a == asset_id and f["present"])

    def _consigner(self, reference_id, cible, via) -> dict:
        self._seq += 1
        liaison = {**cible, "seq": self._seq}
        self._liaisons[reference_id] = liaison
        self._journal.append({
            "seq": self._seq, "type": "liaison",
            "reference_id": reference_id, "asset_id": cible["asset_id"],
            "version": cible["version"], "sha256": cible["sha256"],
            "candidat_id": cible["candidat_id"], "via": via})
        return {"statut": "lie", "code": "ok", "reference_id": reference_id,
                "asset_id": cible["asset_id"], "version": cible["version"],
                "candidat_id": cible["candidat_id"], "via": via,
                "seq": self._seq}

    # -- undo déclaré ------------------------------------------------------
    def annuler(self, demande) -> dict:
        refus = _valider_objet_ferme(demande, _CHAMPS_ANNULATION,
                                     _CHAMPS_ANNULATION)
        if refus is not None:
            return refus
        reference_id, seq = demande["reference_id"], demande["seq"]
        refus = _valider_id(reference_id, _REFERENCE_RE,
                            "reference_id_invalide")
        if refus is not None:
            return refus
        if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
            return _refus("seq_invalide")
        liaison = self._liaisons.get(reference_id)
        if liaison is None:
            deja = any(e["type"] == "annulation"
                       and e["reference_id"] == reference_id
                       and e["seq_annulee"] == seq for e in self._journal)
            if deja:
                return {"statut": "deduplique", "code": "deja_annule",
                        "reference_id": reference_id}
            return _refus("reference_inconnue", reference_id=reference_id)
        if liaison["seq"] != seq:
            return _refus("seq_incoherente", reference_id=reference_id)
        del self._liaisons[reference_id]
        self._seq += 1
        self._journal.append({
            "seq": self._seq, "type": "annulation",
            "reference_id": reference_id, "seq_annulee": seq,
            "asset_id": liaison["asset_id"], "version": liaison["version"]})
        return {"statut": "annule", "code": "ok",
                "reference_id": reference_id, "seq": self._seq,
                "seq_annulee": seq}

    # -- lectures (copies profondes) ---------------------------------------
    def etat(self) -> dict:
        return copy.deepcopy({
            "project_id": self._project_id,
            "liaisons": self._liaisons,
            "assets_enregistres": len(self._assets),
            "candidats_deposes": len(self._candidats)})

    def journal(self) -> list[dict]:
        return copy.deepcopy(self._journal)


def demo() -> list[dict]:
    """Démo déterministe, fixtures mémoire, aucun média lu."""
    h = "a" * 64
    pont = PontAssetSim("proj_demo_un")
    pont.enregistrer_asset("asset_clip_un", 2, h, present=True)
    pont.enregistrer_asset("asset_clip_deux", 1, "b" * 64, present=False)
    pont.deposer_candidat("cand_copie_un", "proj_demo_un", "asset_clip_deux",
                          1, "b" * 64, present=True)
    pont.deposer_candidat("cand_copie_deux", "proj_demo_un",
                          "asset_clip_deux", 1, "b" * 64, present=True)
    base = {"project_id": "proj_demo_un"}
    resultats = [
        pont.lier({**base, "reference_id": "ref_plan_un",
                   "asset_id": "asset_clip_un", "version": 2, "sha256": h}),
        pont.lier({**base, "reference_id": "ref_plan_deux",
                   "asset_id": "asset_clip_deux", "version": 1,
                   "sha256": "b" * 64}),  # ambigu : refusé
        pont.lier({**base, "reference_id": "ref_plan_deux",
                   "asset_id": "asset_clip_deux", "version": 1,
                   "sha256": "b" * 64, "candidat_id": "cand_copie_deux"}),
        pont.lier({**base, "reference_id": "ref_plan_trois",
                   "asset_id": "asset_absent", "version": 1,
                   "sha256": "c" * 64}),  # manquant honnête
        pont.lier({**base, "reference_id": "ref_plan_quatre",
                   "asset_id": "asset_clip_un", "version": 2, "sha256": h,
                   "path": "/tmp/x.mp4"}),  # chemin libre refusé
    ]
    resultats.append(pont.annuler({"reference_id": "ref_plan_un", "seq": 1}))
    resultats.append({"journal": pont.journal()})
    return resultats


if __name__ == "__main__":
    import json
    print(json.dumps(demo(), ensure_ascii=False, indent=2, sort_keys=True))

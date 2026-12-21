"""Prototype pur « contrat archive projet IA » (YourCut AI by Quantum).

Simulation seulement, aucun branchement produit : l'IA ne fournit
jamais de chemin, seulement des identifiants stables (``project_id``,
``archive_id``, ``asset_id``) et l'empreinte SHA-256 attendue du
manifeste. Le contrat simulé :

1. **Manifeste hashé** : JSON canonique (clés triées, assets triés par
   ``asset_id``) dont l'empreinte SHA-256 est calculée hors manifeste ;
   toute altération d'un champ invalide l'empreinte.
2. **Assets par ID** : chaque asset est référencé par ``asset_id`` +
   ``kind`` fermé + taille + SHA-256 ; aucun nom de fichier ni chemin
   dans le manifeste.
3. **Restauration en projection** : vérifier manifeste + présence +
   empreintes, puis produire un plan (``a_restaurer`` /
   ``deja_present`` / ``conflit``) sans rien écrire ni écraser.
4. **Refus fail-closed** : schéma inconnu, champ inconnu/manquant,
   doublon, taille incohérente, asset manquant ou altéré, conflit
   d'empreinte sur un ID existant -> refus explicite, jamais de
   restauration partielle silencieuse.
5. **Simulation tmp seulement** : l'aller-retour disque n'écrit que
   sous le répertoire temporaire système, dans un dossier dérivé du
   seul ``archive_id`` validé, sans écrasement, liens symboliques et
   fichiers inattendus refusés à la relecture.

Contexte catalogue (lecture seule, ``docs/catalogue/MATRICE-1320.md``) :
id 1206 « Archivage de projets terminés » (``a_creer``, aucun export
archive en production), 1207 « Réouverture d'archives » et 1208
« Restauration des médias archivés » (``codee_non_prouvee``), 1140
« Gestion des archives » (``a_creer``). Ce prototype ne re-promouvoit
aucun id : il simule le contrat à brancher, MCP en dernier.

Limites assumées : pas de compression, pas de chiffrement, pas de
signature (le hash prouve l'intégrité, pas l'origine), pas de vrai
stockage produit. Contrat : ``docs/catalogue/project-archive-sim.md``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Mapping, Optional

SCHEMA = "yourcut.project_archive/1"

# Plafonds de contrat (alignés sur les bornes bundle existantes :
# 2000 fichiers / 512 Mio) ; le produit pourra les resserrer.
MAX_ASSETS = 2000
MAX_ASSET_BYTES = 512 * 1024 * 1024
MAX_DOCUMENT_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024

KINDS = frozenset({"video", "audio", "image", "texte", "autre"})

_ID_RE = re.compile(r"[a-z][a-z0-9_-]{2,63}")
_ASSET_ID_RE = re.compile(r"asset_[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]")
_HASH_RE = re.compile(r"[0-9a-f]{64}")
_LECTEUR_RE = re.compile(r"^[A-Za-z]:")

_CHAMPS_DEMANDE = frozenset({"project_id", "archive_id", "manifeste_sha256"})
_CHAMPS_CHEMIN = frozenset({
    "path", "filepath", "file_path", "chemin", "source", "source_path",
    "destination", "destination_path", "url", "uri", "filename",
    "nom_fichier", "dossier", "repertoire", "directory", "folder",
})
_CHAMPS_MANIFESTE = frozenset({
    "schema", "project_id", "document", "assets",
    "nombre_assets", "total_taille",
})
_CHAMPS_DOCUMENT = frozenset({"sha256", "taille"})
_CHAMPS_ASSET = frozenset({"asset_id", "kind", "sha256", "taille"})


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonique(obj) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode("utf-8")


def _ressemble_chemin(valeur: str) -> bool:
    return (
        "/" in valeur or "\\" in valeur or ".." in valeur
        or valeur.startswith("~") or bool(_LECTEUR_RE.match(valeur))
        or "\x00" in valeur
    )


@dataclass(frozen=True)
class Refus:
    code: str
    detail: str = ""


@dataclass(frozen=True)
class AssetArchive:
    asset_id: str
    kind: str
    sha256: str
    taille: int

    def vers_dict(self) -> dict:
        return {"asset_id": self.asset_id, "kind": self.kind,
                "sha256": self.sha256, "taille": self.taille}


@dataclass(frozen=True)
class Manifeste:
    project_id: str
    document_sha256: str
    document_taille: int
    assets: tuple  # tuple[AssetArchive, ...] triés par asset_id

    def vers_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "project_id": self.project_id,
            "document": {"sha256": self.document_sha256,
                         "taille": self.document_taille},
            "assets": [a.vers_dict() for a in self.assets],
            "nombre_assets": len(self.assets),
            "total_taille": self.document_taille
            + sum(a.taille for a in self.assets),
        }

    @property
    def sha256(self) -> str:
        return _sha256(_canonique(self.vers_dict()))


@dataclass(frozen=True)
class ResultatArchive:
    ok: bool
    refus: Optional[Refus] = None
    manifeste: Optional[Manifeste] = None
    manifeste_sha256: Optional[str] = None

    def rapport(self) -> dict:
        """Rapport IA : identifiants et empreintes, jamais de chemin."""
        if not self.ok:
            return {"ok": False, "refus": self.refus.code,
                    "detail": self.refus.detail}
        return {"ok": True, "project_id": self.manifeste.project_id,
                "manifeste_sha256": self.manifeste_sha256,
                "nombre_assets": len(self.manifeste.assets),
                "total_taille": self.manifeste.vers_dict()["total_taille"]}


def _refus(code: str, detail: str = "") -> ResultatArchive:
    return ResultatArchive(ok=False, refus=Refus(code, detail))


def valider_demande(demande) -> Optional[Refus]:
    """Demande IA fermée : IDs + hash attendu, aucun chemin libre."""
    if not isinstance(demande, Mapping):
        return Refus("entree_invalide", "demande non objet")
    for champ in demande:
        if champ in _CHAMPS_CHEMIN:
            return Refus("chemin_libre_interdit", str(champ))
        if champ not in _CHAMPS_DEMANDE:
            return Refus("champ_inconnu", str(champ))
    for champ in ("project_id", "archive_id"):
        valeur = demande.get(champ)
        if valeur is None:
            return Refus("champ_manquant", champ)
        if not isinstance(valeur, str):
            return Refus("entree_invalide", champ)
        if _ressemble_chemin(valeur):
            return Refus("chemin_libre_interdit", champ)
        if not _ID_RE.fullmatch(valeur):
            return Refus("id_invalide", champ)
    attendu = demande.get("manifeste_sha256")
    if attendu is not None and (
            not isinstance(attendu, str)
            or not _HASH_RE.fullmatch(attendu)):
        return Refus("hash_invalide", "manifeste_sha256")
    return None


def construire_manifeste(project_id, document: bytes,
                         assets: Mapping) -> ResultatArchive:
    """Construit le manifeste hashé depuis le contenu hôte (mémoire).

    ``assets`` : ``{asset_id: (kind, contenu_bytes)}``. L'ordre
    d'insertion n'influe pas : tri canonique par ``asset_id``.
    """
    if not isinstance(project_id, str) or _ressemble_chemin(project_id) \
            or not _ID_RE.fullmatch(project_id):
        return _refus("id_invalide", "project_id")
    if not isinstance(document, (bytes, bytearray)):
        return _refus("entree_invalide", "document non octets")
    if len(document) == 0:
        return _refus("document_vide")
    if len(document) > MAX_DOCUMENT_BYTES:
        return _refus("taille_excessive", "document")
    if not isinstance(assets, Mapping):
        return _refus("entree_invalide", "assets non objet")
    if len(assets) > MAX_ASSETS:
        return _refus("trop_d_assets", str(len(assets)))
    entrees = []
    total = len(document)
    for asset_id in sorted(assets, key=str):
        if not isinstance(asset_id, str) \
                or _ressemble_chemin(asset_id) \
                or not _ASSET_ID_RE.fullmatch(asset_id):
            return _refus("id_invalide", "asset_id")
        valeur = assets[asset_id]
        if not (isinstance(valeur, tuple) and len(valeur) == 2):
            return _refus("entree_invalide", asset_id)
        kind, contenu = valeur
        if not isinstance(kind, str) or kind not in KINDS:
            return _refus("kind_inconnu", asset_id)
        if not isinstance(contenu, (bytes, bytearray)):
            return _refus("entree_invalide", asset_id)
        if len(contenu) == 0:
            return _refus("asset_vide", asset_id)
        if len(contenu) > MAX_ASSET_BYTES:
            return _refus("taille_excessive", asset_id)
        total += len(contenu)
        if total > MAX_TOTAL_BYTES:
            return _refus("taille_excessive", "total")
        entrees.append(AssetArchive(asset_id, kind, _sha256(bytes(contenu)),
                                    len(contenu)))
    manifeste = Manifeste(project_id, _sha256(bytes(document)),
                          len(document), tuple(entrees))
    return ResultatArchive(ok=True, manifeste=manifeste,
                           manifeste_sha256=manifeste.sha256)


def _entier_positif(valeur, plafond: int) -> bool:
    return isinstance(valeur, int) and not isinstance(valeur, bool) \
        and 0 < valeur <= plafond


def verifier_manifeste(brut, hash_attendu: Optional[str] = None
                       ) -> ResultatArchive:
    """Revalide un manifeste reçu (dict) et son empreinte, fail-closed.

    Exige la forme canonique exacte : assets triés par ``asset_id``,
    compteurs cohérents, aucun champ en trop. Un manifeste non
    canonique est refusé même si son contenu semble équivalent :
    l'empreinte ne doit porter que sur une seule forme.
    """
    if not isinstance(brut, Mapping):
        return _refus("entree_invalide", "manifeste non objet")
    champs = set(brut)
    if champs & _CHAMPS_CHEMIN:
        return _refus("chemin_libre_interdit",
                      sorted(champs & _CHAMPS_CHEMIN)[0])
    if champs - _CHAMPS_MANIFESTE:
        return _refus("champ_inconnu", sorted(champs - _CHAMPS_MANIFESTE)[0])
    if _CHAMPS_MANIFESTE - champs:
        return _refus("champ_manquant",
                      sorted(_CHAMPS_MANIFESTE - champs)[0])
    if brut["schema"] != SCHEMA:
        return _refus("schema_inconnu", str(brut["schema"])[:64])
    project_id = brut["project_id"]
    if not isinstance(project_id, str) or _ressemble_chemin(project_id) \
            or not _ID_RE.fullmatch(project_id):
        return _refus("id_invalide", "project_id")
    document = brut["document"]
    if not isinstance(document, Mapping) \
            or set(document) != _CHAMPS_DOCUMENT:
        return _refus("entree_invalide", "document")
    if not isinstance(document["sha256"], str) \
            or not _HASH_RE.fullmatch(document["sha256"]):
        return _refus("hash_invalide", "document")
    if not _entier_positif(document["taille"], MAX_DOCUMENT_BYTES):
        return _refus("taille_invalide", "document")
    assets_bruts = brut["assets"]
    if not isinstance(assets_bruts, list):
        return _refus("entree_invalide", "assets non liste")
    if len(assets_bruts) > MAX_ASSETS:
        return _refus("trop_d_assets", str(len(assets_bruts)))
    entrees, vus = [], set()
    for entree in assets_bruts:
        if not isinstance(entree, Mapping) \
                or set(entree) != _CHAMPS_ASSET:
            return _refus("entree_invalide", "asset")
        asset_id = entree["asset_id"]
        if not isinstance(asset_id, str) \
                or _ressemble_chemin(asset_id) \
                or not _ASSET_ID_RE.fullmatch(asset_id):
            return _refus("id_invalide", "asset_id")
        if asset_id in vus:
            return _refus("asset_en_double", asset_id)
        vus.add(asset_id)
        if not isinstance(entree["kind"], str) \
                or entree["kind"] not in KINDS:
            return _refus("kind_inconnu", asset_id)
        if not isinstance(entree["sha256"], str) \
                or not _HASH_RE.fullmatch(entree["sha256"]):
            return _refus("hash_invalide", asset_id)
        if not _entier_positif(entree["taille"], MAX_ASSET_BYTES):
            return _refus("taille_invalide", asset_id)
        entrees.append(AssetArchive(asset_id, entree["kind"],
                                    entree["sha256"], entree["taille"]))
    if [a.asset_id for a in entrees] != sorted(vus):
        return _refus("manifeste_non_canonique", "assets non tries")
    manifeste = Manifeste(project_id, document["sha256"],
                          document["taille"], tuple(entrees))
    recalcule = manifeste.vers_dict()
    if not isinstance(brut["nombre_assets"], int) \
            or isinstance(brut["nombre_assets"], bool) \
            or not isinstance(brut["total_taille"], int) \
            or isinstance(brut["total_taille"], bool) \
            or brut["nombre_assets"] != recalcule["nombre_assets"] \
            or brut["total_taille"] != recalcule["total_taille"]:
        return _refus("compteurs_incoherents")
    if recalcule["total_taille"] > MAX_TOTAL_BYTES:
        return _refus("taille_excessive", "total")
    empreinte = manifeste.sha256
    if hash_attendu is not None:
        if not isinstance(hash_attendu, str) \
                or not _HASH_RE.fullmatch(hash_attendu):
            return _refus("hash_invalide", "manifeste_sha256")
        if empreinte != hash_attendu:
            return _refus("manifeste_altere")
    return ResultatArchive(ok=True, manifeste=manifeste,
                           manifeste_sha256=empreinte)


@dataclass(frozen=True)
class ProjectionRestauration:
    ok: bool
    refus: Optional[Refus] = None
    # asset_id -> "a_restaurer" | "deja_present" ; document inclus
    # sous la clé "document" du rapport, pas dans actions.
    actions: Mapping = field(default_factory=lambda: MappingProxyType({}))
    document_action: Optional[str] = None
    conflits: tuple = ()

    def rapport(self) -> dict:
        if not self.ok:
            return {"ok": False, "refus": self.refus.code,
                    "detail": self.refus.detail,
                    "conflits": list(self.conflits)}
        return {"ok": True, "document": self.document_action,
                "actions": dict(self.actions),
                "a_restaurer": sum(1 for a in self.actions.values()
                                   if a == "a_restaurer"),
                "deja_presents": sum(1 for a in self.actions.values()
                                     if a == "deja_present")}


def projeter_restauration(manifeste_brut, hash_attendu,
                          magasin: Mapping,
                          existants: Mapping) -> ProjectionRestauration:
    """Projection de restauration : vérifie tout, n'écrit rien.

    ``magasin`` : ``{asset_id: contenu_bytes}`` de l'archive relue,
    plus la clé ``"document"``. ``existants`` : ``{asset_id: sha256}``
    déjà présents côté cible, plus ``"document"`` éventuel. Un ID
    existant avec une autre empreinte = conflit explicite -> refus
    global (jamais d'écrasement silencieux, id 1208). Asset absent
    ou altéré dans l'archive -> refus global, pas de partiel.
    """
    verif = verifier_manifeste(manifeste_brut, hash_attendu)
    if not verif.ok:
        return ProjectionRestauration(ok=False, refus=verif.refus)
    manifeste = verif.manifeste
    if not isinstance(magasin, Mapping) \
            or not isinstance(existants, Mapping):
        return ProjectionRestauration(
            ok=False, refus=Refus("entree_invalide", "magasin/existants"))
    attendus = {"document": (manifeste.document_sha256,
                             manifeste.document_taille)}
    for a in manifeste.assets:
        attendus[a.asset_id] = (a.sha256, a.taille)
    for cle in magasin:
        if cle not in attendus:
            return ProjectionRestauration(
                ok=False, refus=Refus("contenu_inattendu", str(cle)[:64]))
    for cle, (sha, taille) in attendus.items():
        contenu = magasin.get(cle)
        if contenu is None:
            return ProjectionRestauration(
                ok=False, refus=Refus("contenu_manquant", cle))
        if not isinstance(contenu, (bytes, bytearray)):
            return ProjectionRestauration(
                ok=False, refus=Refus("entree_invalide", cle))
        if len(contenu) != taille:
            return ProjectionRestauration(
                ok=False, refus=Refus("taille_incoherente", cle))
        if _sha256(bytes(contenu)) != sha:
            return ProjectionRestauration(
                ok=False, refus=Refus("contenu_altere", cle))
    actions, conflits = {}, []
    document_action = None
    for cle, (sha, _taille) in attendus.items():
        present = existants.get(cle)
        if present is None:
            action = "a_restaurer"
        elif present == sha:
            action = "deja_present"
        else:
            conflits.append(cle)
            continue
        if cle == "document":
            document_action = action
        else:
            actions[cle] = action
    if conflits:
        return ProjectionRestauration(
            ok=False, refus=Refus("conflit_restauration",
                                  "ecrasement refuse"),
            conflits=tuple(sorted(conflits)))
    return ProjectionRestauration(
        ok=True, actions=MappingProxyType(actions),
        document_action=document_action)


# --- Simulation disque : tmp système seulement -----------------------

def _racine_tmp_valide(racine) -> Optional[Path]:
    """La racine de simulation doit vivre sous le tmp système réel."""
    try:
        chemin = Path(racine)
    except (TypeError, ValueError):
        return None
    if chemin.is_symlink() or not chemin.is_dir():
        return None
    reel = chemin.resolve()
    tmp = Path(tempfile.gettempdir()).resolve()
    if reel != tmp and tmp not in reel.parents:
        return None
    return reel


def simuler_ecriture_tmp(racine_tmp, demande, document: bytes,
                         assets: Mapping) -> ResultatArchive:
    """Écrit l'archive simulée sous tmp : ``<archive_id>/manifeste.json``
    + ``<archive_id>/document.bin`` + ``assets/<asset_id>.bin``.

    Noms dérivés des seuls IDs validés. Refuse tout écrasement :
    dossier d'archive déjà présent -> ``archive_existante``. Écriture
    en dossier de staging puis renommage (pas d'archive à moitié
    visible sous son nom final).
    """
    refus = valider_demande(demande)
    if refus:
        return _refus(refus.code, refus.detail)
    racine = _racine_tmp_valide(racine_tmp)
    if racine is None:
        return _refus("hors_tmp_systeme")
    construit = construire_manifeste(demande["project_id"], document, assets)
    if not construit.ok:
        return construit
    cible = racine / demande["archive_id"]
    if cible.exists() or cible.is_symlink():
        return _refus("archive_existante", demande["archive_id"])
    staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=racine))
    try:
        (staging / "assets").mkdir()
        (staging / "manifeste.json").write_bytes(
            _canonique(construit.manifeste.vers_dict()))
        (staging / "document.bin").write_bytes(bytes(document))
        for asset_id in sorted(assets):
            (staging / "assets" / f"{asset_id}.bin").write_bytes(
                bytes(assets[asset_id][1]))
        os.rename(staging, cible)
    except OSError:
        for reste in sorted(staging.rglob("*"), reverse=True):
            reste.unlink() if reste.is_file() else reste.rmdir()
        staging.rmdir()
        return _refus("ecriture_tmp_echouee")
    return construit


def simuler_relecture_tmp(racine_tmp, demande,
                          existants: Mapping) -> ProjectionRestauration:
    """Relit l'archive simulée sous tmp et projette la restauration.

    Fail-closed : dossier absent, lien symbolique (dossier, manifeste,
    document, asset), fichier inattendu ou manquant, manifeste non
    JSON / altéré -> refus. Aucun chemin dans le rapport.
    """
    refus = valider_demande(demande)
    if refus:
        return ProjectionRestauration(ok=False, refus=refus)
    if demande.get("manifeste_sha256") is None:
        return ProjectionRestauration(
            ok=False, refus=Refus("champ_manquant", "manifeste_sha256"))
    racine = _racine_tmp_valide(racine_tmp)
    if racine is None:
        return ProjectionRestauration(
            ok=False, refus=Refus("hors_tmp_systeme"))
    dossier = racine / demande["archive_id"]
    if dossier.is_symlink():
        return ProjectionRestauration(
            ok=False, refus=Refus("lien_symbolique_interdit", "archive"))
    if not dossier.is_dir():
        return ProjectionRestauration(
            ok=False, refus=Refus("archive_absente", demande["archive_id"]))
    noms = sorted(p.name for p in dossier.iterdir())
    if noms != ["assets", "document.bin", "manifeste.json"]:
        return ProjectionRestauration(
            ok=False, refus=Refus("contenu_inattendu", "archive"))
    for nom in ("manifeste.json", "document.bin", "assets"):
        if (dossier / nom).is_symlink():
            return ProjectionRestauration(
                ok=False, refus=Refus("lien_symbolique_interdit", nom))
    try:
        brut = json.loads((dossier / "manifeste.json").read_bytes())
    except (OSError, ValueError):
        return ProjectionRestauration(
            ok=False, refus=Refus("manifeste_illisible"))
    verif = verifier_manifeste(brut, demande["manifeste_sha256"])
    if not verif.ok:
        return ProjectionRestauration(ok=False, refus=verif.refus)
    if verif.manifeste.project_id != demande["project_id"]:
        return ProjectionRestauration(
            ok=False, refus=Refus("projet_incoherent"))
    attendus_fichiers = sorted(
        f"{a.asset_id}.bin" for a in verif.manifeste.assets)
    presents = sorted(p.name for p in (dossier / "assets").iterdir())
    if presents != attendus_fichiers:
        return ProjectionRestauration(
            ok=False, refus=Refus("contenu_inattendu", "assets"))
    magasin = {}
    try:
        magasin["document"] = (dossier / "document.bin").read_bytes()
        for a in verif.manifeste.assets:
            fichier = dossier / "assets" / f"{a.asset_id}.bin"
            if fichier.is_symlink():
                return ProjectionRestauration(
                    ok=False,
                    refus=Refus("lien_symbolique_interdit", a.asset_id))
            magasin[a.asset_id] = fichier.read_bytes()
    except OSError:
        return ProjectionRestauration(
            ok=False, refus=Refus("lecture_tmp_echouee"))
    return projeter_restauration(brut, demande["manifeste_sha256"],
                                 magasin, existants)


def main() -> int:
    """Preuve rejouable : aller-retour tmp + altération refusée."""
    document = b'{"projet":"demo","pistes":[]}'
    assets = {"asset_clip_un": ("video", b"\x00\x00\x00\x18ftypisomdemo"),
              "asset_voix": ("audio", b"RIFFdemoWAVE")}
    demande = {"project_id": "projet_demo", "archive_id": "archive_demo"}
    with tempfile.TemporaryDirectory(prefix="yourcut-archive-sim-") as tmp:
        ecrit = simuler_ecriture_tmp(tmp, demande, document, assets)
        print("ecriture:", json.dumps(ecrit.rapport(), sort_keys=True))
        demande["manifeste_sha256"] = ecrit.manifeste_sha256
        projection = simuler_relecture_tmp(tmp, demande, {})
        print("projection:", json.dumps(projection.rapport(),
                                        sort_keys=True))
        altere = dict(demande, manifeste_sha256="0" * 64)
        refus = simuler_relecture_tmp(tmp, altere, {})
        print("hash faux:", json.dumps(refus.rapport(), sort_keys=True))
        ok = ecrit.ok and projection.ok and not refus.ok
    print("OK" if ok else "ECHEC")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

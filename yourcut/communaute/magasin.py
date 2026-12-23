"""Catalogue communautaire local : publier, parcourir, installer.

Stockage fichiers sous ``<root>/community/`` (catalogue, installés,
journal chaîné par hash). Même contrat que le futur service
communautaire du MCP Quantum unique (voir README) : publication
directe publique, révocation par l'auteur, suppression admin
uniquement avec un rôle ``admin`` confirmé par le serveur
(payload whoami authentifié) — jamais un e-mail ni un flag local.
Installer un ajout ne l'exécute pas : ses paramètres déclaratifs
sont appliqués par le logiciel, et une fonctionnalité composée
d'outils typés repasse par plan → approbation humaine → apply.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from .ajouts import AjoutInvalide, empreinte, valider


class Refus(Exception):
    """Refus métier typé (code stable pour CLI/MCP)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _lire(chemin, defaut):
    try:
        return json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def _ecrire(chemin, donnees):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=chemin.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(donnees, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, chemin)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class Catalogue:
    def __init__(self, root):
        self.base = Path(root) / "community"
        self._catalogue = self.base / "catalogue.json"
        self._installes = self.base / "installes.json"
        self._journal = self.base / "journal.jsonl"
        self._tombstones = self.base / "tombstones.json"
        self._signalements = self.base / "signalements.json"

    # -- journal chaîné --------------------------------------------
    def _journaliser(self, action, ident, acteur):
        precedent = ""
        try:
            lignes = self._journal.read_text(encoding="utf-8").splitlines()
            if lignes:
                precedent = json.loads(lignes[-1])["hash"]
        except (OSError, ValueError, KeyError):
            precedent = ""
        entree = {"ts": int(time.time()), "action": action,
                  "ajout": ident, "acteur": acteur,
                  "precedent": precedent}
        entree["hash"] = hashlib.sha256(json.dumps(
            entree, sort_keys=True).encode()).hexdigest()
        self.base.mkdir(parents=True, exist_ok=True)
        with open(self._journal, "a", encoding="utf-8") as f:
            f.write(json.dumps(entree, ensure_ascii=False) + "\n")
        return entree

    def journal(self):
        try:
            return [json.loads(l) for l in
                    self._journal.read_text(encoding="utf-8").splitlines()
                    if l.strip()]
        except (OSError, ValueError):
            return []

    # -- catalogue ---------------------------------------------------
    def _items(self):
        return _lire(self._catalogue, [])

    def parcourir(self, type_=None, recherche=None):
        """Ajouts publiés (révoqués/supprimés exclus), triés par titre."""
        items = [i for i in self._items() if i["statut"] == "publie"]
        if type_:
            items = [i for i in items if i["type"] == type_]
        if recherche:
            q = recherche.lower()
            items = [i for i in items if q in i["titre"].lower()
                     or q in i["description"].lower()]
        return sorted(items, key=lambda i: i["titre"].lower())

    def obtenir(self, ident, version=None):
        candidats = [i for i in self._items() if i["id"] == ident
                     and (version is None or i["version"] == version)]
        if not candidats:
            raise Refus("introuvable", f"Ajout introuvable : {ident}")
        return sorted(candidats,
                      key=lambda i: [int(x) for x in i["version"].split(".")])[-1]

    def publier(self, item, plan_hash):
        """Publication directe publique, après approbation du hash exact
        vu en plan_preview. Même id : seul l'auteur d'origine publie
        une nouvelle version ; id+version existants refusés."""
        propre = valider(item)
        if propre["id"] in self.tombstones():
            raise Refus("supprime_admin",
                        "Id supprimé par un admin serveur (tombstone) : "
                        "republication refusée pour tout compte")
        if plan_hash != empreinte(propre):
            raise Refus("hash_invalide",
                        "plan_hash différent du contenu exact : "
                        "refaire plan_preview et approuver ce hash")
        items = self._items()
        for existant in items:
            if existant["id"] == propre["id"]:
                if existant["auteur"]["compte_id"] != \
                        propre["auteur"]["compte_id"]:
                    raise Refus("auteur_different",
                                "Cet id appartient à un autre auteur")
                if existant["version"] == propre["version"]:
                    raise Refus("version_existante",
                                "id+version déjà publiés (immuables)")
        propre["statut"] = "publie"
        propre["publie_le"] = int(time.time())
        items.append(propre)
        _ecrire(self._catalogue, items)
        self._journaliser("publier", propre["id"],
                          propre["auteur"]["compte_id"])
        return propre

    def revoquer(self, ident, acteur_compte_id):
        """L'auteur révoque son ajout ; les installations sont
        désactivées et marquées révoquées."""
        items = self._items()
        cibles = [i for i in items if i["id"] == ident]
        if not cibles:
            raise Refus("introuvable", f"Ajout introuvable : {ident}")
        if cibles[0]["auteur"]["compte_id"] != acteur_compte_id:
            raise Refus("non_auteur",
                        "Seul l'auteur (ou un admin serveur) révoque")
        for i in cibles:
            i["statut"] = "revoque"
        _ecrire(self._catalogue, items)
        self._desactiver_installes(ident, "revoque")
        self._journaliser("revoquer", ident, acteur_compte_id)
        return {"id": ident, "statut": "revoque"}

    def tombstones(self):
        """Suppressions admin définitives : {id: {hashes, raison, ...}}."""
        donnees = _lire(self._tombstones, {})
        return donnees if isinstance(donnees, dict) else {}

    def supprimer_admin(self, ident, whoami_serveur, raison=""):
        """Suppression après publication, admin serveur seulement :
        ``whoami_serveur`` = payload authentifié du serveur Quantum
        avec role == "admin" exact. Un e-mail ne suffit jamais.
        Raison obligatoire (3-500 car.) et tombstone définitif :
        l'id et ses hash ne peuvent être ni republiés (par aucun
        compte) ni réinstallés — même garde-fou que les packs
        (``registre.Registry.moderate``), fusion des deux
        implémentations préparée pour le branchement serveur."""
        if not isinstance(whoami_serveur, dict) \
                or whoami_serveur.get("authenticated") is not True \
                or whoami_serveur.get("role") != "admin":
            raise Refus("admin_serveur_requis",
                        "Rôle admin confirmé par le serveur requis")
        if not isinstance(raison, str) \
                or not (3 <= len(raison.strip()) <= 500):
            raise Refus("raison_requise",
                        "Raison de suppression : 3 à 500 caractères")
        tous = self._items()
        cibles = [i for i in tous if i["id"] == ident]
        if not cibles:
            raise Refus("introuvable", f"Ajout introuvable : {ident}")
        acteur = (whoami_serveur.get("compte_id")
                  or whoami_serveur.get("email") or "admin")
        tombstones = self.tombstones()
        tombstones[ident] = {
            "hashes": sorted({empreinte(i) for i in cibles}),
            "versions": sorted({i["version"] for i in cibles}),
            "raison": raison.strip(), "acteur": acteur,
            "ts": int(time.time()),
        }
        _ecrire(self._tombstones, tombstones)
        _ecrire(self._catalogue,
                [i for i in tous if i["id"] != ident])
        self._desactiver_installes(ident, "supprime")
        self._journaliser("supprimer_admin", ident, acteur)
        return {"id": ident, "statut": "supprime",
                "tombstone": tombstones[ident]}

    # -- signalements -------------------------------------------------
    def signaler(self, ident, raison, acteur_compte_id):
        """Signalement par un compte connecté ; alimente la file
        admin, ne masque rien tout seul (modération après coup)."""
        if not any(i["id"] == ident for i in self._items()):
            raise Refus("introuvable", f"Ajout introuvable : {ident}")
        if not isinstance(raison, str) \
                or not (3 <= len(raison.strip()) <= 500):
            raise Refus("raison_requise",
                        "Raison du signalement : 3 à 500 caractères")
        if not isinstance(acteur_compte_id, str) \
                or not acteur_compte_id.strip():
            raise Refus("compte_requis",
                        "Compte Quantum connecté requis pour signaler")
        signalements = self.signalements()
        entree = {"id": ident, "raison": raison.strip(),
                  "acteur": acteur_compte_id, "ts": int(time.time())}
        signalements.append(entree)
        _ecrire(self._signalements, signalements)
        self._journaliser("signaler", ident, acteur_compte_id)
        return entree

    def signalements(self):
        donnees = _lire(self._signalements, [])
        return donnees if isinstance(donnees, list) else []

    # -- installations ----------------------------------------------
    def _desactiver_installes(self, ident, statut):
        installes = _lire(self._installes, {})
        if ident in installes:
            installes[ident]["actif"] = False
            installes[ident]["statut"] = statut
            _ecrire(self._installes, installes)

    def installes(self):
        return _lire(self._installes, {})

    def installer(self, ident, plan_hash, version=None):
        """Installe après approbation du hash exact de l'ajout.
        Installé ≠ actif, et rien n'est exécuté."""
        if ident in self.tombstones():
            raise Refus("supprime_admin",
                        "Ajout supprimé par un admin serveur "
                        "(tombstone) : réinstallation refusée")
        item = self.obtenir(ident, version)
        if item["statut"] != "publie":
            raise Refus("non_publie", "Ajout révoqué ou supprimé")
        if plan_hash != empreinte(item):
            raise Refus("hash_invalide",
                        "plan_hash différent du contenu exact")
        installes = self.installes()
        installes[ident] = {"version": item["version"], "actif": False,
                            "statut": "installe",
                            "hash": plan_hash}
        _ecrire(self._installes, installes)
        self._journaliser("installer", ident, "local")
        return installes[ident]

    def _basculer(self, ident, actif):
        installes = self.installes()
        if ident not in installes:
            raise Refus("non_installe", f"Ajout non installé : {ident}")
        if actif and installes[ident].get("statut") != "installe":
            raise Refus("non_publie",
                        "Ajout révoqué/supprimé : activation refusée")
        installes[ident]["actif"] = actif
        _ecrire(self._installes, installes)
        self._journaliser("activer" if actif else "desactiver",
                          ident, "local")
        return installes[ident]

    def activer(self, ident):
        return self._basculer(ident, True)

    def desactiver(self, ident):
        return self._basculer(ident, False)

    def desinstaller(self, ident):
        installes = self.installes()
        if ident not in installes:
            raise Refus("non_installe", f"Ajout non installé : {ident}")
        del installes[ident]
        _ecrire(self._installes, installes)
        self._journaliser("desinstaller", ident, "local")
        return {"id": ident, "statut": "desinstalle"}

    def compteur(self):
        """Compteur honnête : uniquement ce que le magasin contient."""
        items = self._items()
        installes = self.installes()
        return {
            "publies": sum(1 for i in items if i["statut"] == "publie"),
            "revoques": sum(1 for i in items if i["statut"] == "revoque"),
            "installes": len(installes),
            "actifs": sum(1 for i in installes.values() if i["actif"]),
        }

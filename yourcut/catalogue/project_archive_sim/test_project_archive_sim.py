"""Tests du prototype pur « contrat archive projet IA ».

Simulation tmp seulement (TemporaryDirectory système) ; aucun fichier
produit touché. Lancer :
``python3 -m unittest yourcut.catalogue.project_archive_sim.test_project_archive_sim``
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.catalogue.project_archive_sim.sim import (
    MAX_ASSETS, SCHEMA, construire_manifeste, projeter_restauration,
    simuler_ecriture_tmp, simuler_relecture_tmp, valider_demande,
    verifier_manifeste,
)

DOC = b'{"projet":"demo","pistes":[{"id":"p1"}]}'
ASSETS = {
    "asset_clip_un": ("video", b"\x00\x00\x00\x18ftypisom" + b"v" * 32),
    "asset_voix_off": ("audio", b"RIFF" + b"a" * 24 + b"WAVE"),
    "asset_affiche": ("image", b"\x89PNG\r\n\x1a\n" + b"i" * 16),
}
DEMANDE = {"project_id": "projet_demo", "archive_id": "archive_demo"}


def manifeste_ok():
    resultat = construire_manifeste("projet_demo", DOC, ASSETS)
    assert resultat.ok, resultat.refus
    return resultat


def magasin_ok():
    magasin = {"document": DOC}
    magasin.update({k: v[1] for k, v in ASSETS.items()})
    return magasin


class TestManifeste(unittest.TestCase):
    def test_construction_et_hash_stable(self):
        r = manifeste_ok()
        d = r.manifeste.vers_dict()
        self.assertEqual(d["schema"], SCHEMA)
        self.assertEqual(d["nombre_assets"], 3)
        self.assertEqual(d["total_taille"],
                         len(DOC) + sum(len(v[1]) for v in ASSETS.values()))
        self.assertEqual([a["asset_id"] for a in d["assets"]],
                         sorted(ASSETS))
        canonique = json.dumps(d, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=True).encode()
        self.assertEqual(r.manifeste_sha256,
                         hashlib.sha256(canonique).hexdigest())

    def test_ordre_insertion_sans_effet(self):
        inverse = dict(reversed(list(ASSETS.items())))
        r = construire_manifeste("projet_demo", DOC, inverse)
        self.assertEqual(r.manifeste_sha256,
                         manifeste_ok().manifeste_sha256)

    def test_aucun_chemin_dans_manifeste_ni_rapport(self):
        r = manifeste_ok()
        for texte in (json.dumps(r.manifeste.vers_dict()),
                      json.dumps(r.rapport())):
            self.assertNotIn("/", texte.replace(SCHEMA, ""))
            self.assertNotIn(".bin", texte)
            self.assertNotIn("clip_un.mp4", texte)

    def test_refus_construction(self):
        cas = [
            (("../evil", DOC, ASSETS), "id_invalide"),
            (("projet_demo", b"", ASSETS), "document_vide"),
            (("projet_demo", "texte", ASSETS), "entree_invalide"),
            (("projet_demo", DOC, {"asset_x": ("video", b"v")}),
             "id_invalide"),
            (("projet_demo", DOC, {"asset_clip": ("executable", b"v")}),
             "kind_inconnu"),
            (("projet_demo", DOC, {"asset_clip": ("video", b"")}),
             "asset_vide"),
            (("projet_demo", DOC, {"asset_clip": ("video", "v")}),
             "entree_invalide"),
        ]
        for args, code in cas:
            with self.subTest(code=code):
                r = construire_manifeste(*args)
                self.assertFalse(r.ok)
                self.assertEqual(r.refus.code, code)

    def test_trop_d_assets(self):
        assets = {f"asset_{i:04d}": ("autre", b"x")
                  for i in range(MAX_ASSETS + 1)}
        r = construire_manifeste("projet_demo", DOC, assets)
        self.assertEqual(r.refus.code, "trop_d_assets")


class TestVerification(unittest.TestCase):
    def setUp(self):
        self.r = manifeste_ok()
        self.brut = self.r.manifeste.vers_dict()

    def test_verification_ok(self):
        v = verifier_manifeste(self.brut, self.r.manifeste_sha256)
        self.assertTrue(v.ok)
        self.assertEqual(v.manifeste_sha256, self.r.manifeste_sha256)

    def test_alteration_refusee(self):
        for mutation in (
                lambda d: d["assets"][0].update(taille=999),
                lambda d: d.update(project_id="projet_autre"),
                lambda d: d["document"].update(sha256="0" * 64)):
            brut = json.loads(json.dumps(self.brut))
            mutation(brut)
            # compteurs recalculés pour isoler le contrôle d'empreinte
            brut["total_taille"] = brut["document"]["taille"] + sum(
                a["taille"] for a in brut["assets"])
            v = verifier_manifeste(brut, self.r.manifeste_sha256)
            self.assertFalse(v.ok)
            self.assertEqual(v.refus.code, "manifeste_altere")

    def test_refus_structure(self):
        cas = []
        d = json.loads(json.dumps(self.brut)); d["extra"] = 1
        cas.append((d, "champ_inconnu"))
        d = json.loads(json.dumps(self.brut)); d["path"] = "/etc/passwd"
        cas.append((d, "chemin_libre_interdit"))
        d = json.loads(json.dumps(self.brut)); del d["assets"]
        cas.append((d, "champ_manquant"))
        d = json.loads(json.dumps(self.brut)); d["schema"] = "autre/9"
        cas.append((d, "schema_inconnu"))
        d = json.loads(json.dumps(self.brut))
        d["assets"] = list(reversed(d["assets"]))
        cas.append((d, "manifeste_non_canonique"))
        d = json.loads(json.dumps(self.brut))
        d["assets"].append(dict(d["assets"][0]))
        d["assets"].sort(key=lambda a: a["asset_id"])
        d["nombre_assets"] += 1
        d["total_taille"] += d["assets"][0]["taille"]
        cas.append((d, "asset_en_double"))
        d = json.loads(json.dumps(self.brut)); d["nombre_assets"] = 99
        cas.append((d, "compteurs_incoherents"))
        d = json.loads(json.dumps(self.brut))
        d["assets"][0]["sha256"] = d["assets"][0]["sha256"].upper()
        cas.append((d, "hash_invalide"))
        d = json.loads(json.dumps(self.brut))
        d["assets"][0]["taille"] = True
        cas.append((d, "taille_invalide"))
        for brut, code in cas:
            with self.subTest(code=code):
                v = verifier_manifeste(brut, self.r.manifeste_sha256)
                self.assertFalse(v.ok)
                self.assertEqual(v.refus.code, code)

    def test_types_hostiles_refuses_sans_crash(self):
        d = json.loads(json.dumps(self.brut))
        d["assets"][0]["kind"] = ["video"]
        self.assertEqual(
            verifier_manifeste(d, self.r.manifeste_sha256).refus.code,
            "kind_inconnu")
        d = json.loads(json.dumps(self.brut))
        d["nombre_assets"] = True
        self.assertEqual(
            verifier_manifeste(d, self.r.manifeste_sha256).refus.code,
            "compteurs_incoherents")
        r = construire_manifeste(
            "projet_demo", DOC, {"asset_clip": (["video"], b"v")})
        self.assertEqual(r.refus.code, "kind_inconnu")

    def test_hash_attendu_malforme(self):
        v = verifier_manifeste(self.brut, "XYZ")
        self.assertEqual(v.refus.code, "hash_invalide")


class TestDemande(unittest.TestCase):
    def test_demande_valide(self):
        self.assertIsNone(valider_demande(DEMANDE))

    def test_refus_demande(self):
        cas = [
            (dict(DEMANDE, path="/tmp/x"), "chemin_libre_interdit"),
            (dict(DEMANDE, archive_id="../archive"),
             "chemin_libre_interdit"),
            (dict(DEMANDE, archive_id="C:\\archive"),
             "chemin_libre_interdit"),
            (dict(DEMANDE, inconnu=1), "champ_inconnu"),
            ({"project_id": "projet_demo"}, "champ_manquant"),
            (dict(DEMANDE, manifeste_sha256="0" * 63), "hash_invalide"),
            ("pas un objet", "entree_invalide"),
        ]
        for demande, code in cas:
            with self.subTest(code=code):
                self.assertEqual(valider_demande(demande).code, code)


class TestProjection(unittest.TestCase):
    def setUp(self):
        self.r = manifeste_ok()
        self.brut = self.r.manifeste.vers_dict()
        self.hash = self.r.manifeste_sha256

    def test_projection_tout_a_restaurer_sans_ecriture(self):
        magasin = magasin_ok()
        avant = dict(magasin)
        p = projeter_restauration(self.brut, self.hash, magasin, {})
        self.assertTrue(p.ok)
        self.assertEqual(p.document_action, "a_restaurer")
        self.assertEqual(set(p.actions.values()), {"a_restaurer"})
        self.assertEqual(magasin, avant)  # projection : rien modifié
        rapport = p.rapport()
        self.assertEqual((rapport["a_restaurer"],
                          rapport["deja_presents"]), (3, 0))

    def test_deja_present(self):
        existants = {"document": hashlib.sha256(DOC).hexdigest(),
                     "asset_voix_off": hashlib.sha256(
                         ASSETS["asset_voix_off"][1]).hexdigest()}
        p = projeter_restauration(self.brut, self.hash, magasin_ok(),
                                  existants)
        self.assertTrue(p.ok)
        self.assertEqual(p.document_action, "deja_present")
        self.assertEqual(p.actions["asset_voix_off"], "deja_present")
        self.assertEqual(p.actions["asset_clip_un"], "a_restaurer")

    def test_conflit_refus_global(self):
        existants = {"asset_clip_un": "f" * 64}
        p = projeter_restauration(self.brut, self.hash, magasin_ok(),
                                  existants)
        self.assertFalse(p.ok)
        self.assertEqual(p.refus.code, "conflit_restauration")
        self.assertEqual(p.conflits, ("asset_clip_un",))

    def test_contenu_manquant_altere_inattendu(self):
        magasin = magasin_ok(); del magasin["asset_affiche"]
        p = projeter_restauration(self.brut, self.hash, magasin, {})
        self.assertEqual(p.refus.code, "contenu_manquant")

        magasin = magasin_ok()
        magasin["asset_affiche"] = b"\x89PNG\r\n\x1a\n" + b"X" * 16
        p = projeter_restauration(self.brut, self.hash, magasin, {})
        self.assertEqual(p.refus.code, "contenu_altere")

        magasin = magasin_ok(); magasin["asset_affiche"] += b"!"
        p = projeter_restauration(self.brut, self.hash, magasin, {})
        self.assertEqual(p.refus.code, "taille_incoherente")

        magasin = magasin_ok(); magasin["asset_surprise"] = b"x"
        p = projeter_restauration(self.brut, self.hash, magasin, {})
        self.assertEqual(p.refus.code, "contenu_inattendu")


class TestSimulationTmp(unittest.TestCase):
    def test_aller_retour_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            ecrit = simuler_ecriture_tmp(tmp, DEMANDE, DOC, ASSETS)
            self.assertTrue(ecrit.ok, ecrit.refus)
            demande = dict(DEMANDE,
                           manifeste_sha256=ecrit.manifeste_sha256)
            p = simuler_relecture_tmp(tmp, demande, {})
            self.assertTrue(p.ok, p.refus)
            self.assertEqual(p.rapport()["a_restaurer"], 3)
            self.assertNotIn(tmp, json.dumps(p.rapport()))

    def test_pas_d_ecrasement(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(
                simuler_ecriture_tmp(tmp, DEMANDE, DOC, ASSETS).ok)
            r = simuler_ecriture_tmp(tmp, DEMANDE, DOC, ASSETS)
            self.assertEqual(r.refus.code, "archive_existante")

    def test_hors_tmp_refuse(self):
        racine = str(Path.home())
        r = simuler_ecriture_tmp(racine, DEMANDE, DOC, ASSETS)
        self.assertEqual(r.refus.code, "hors_tmp_systeme")
        p = simuler_relecture_tmp(
            racine, dict(DEMANDE, manifeste_sha256="0" * 64), {})
        self.assertEqual(p.refus.code, "hors_tmp_systeme")

    def test_relecture_sans_hash_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            simuler_ecriture_tmp(tmp, DEMANDE, DOC, ASSETS)
            p = simuler_relecture_tmp(tmp, DEMANDE, {})
            self.assertEqual(p.refus.code, "champ_manquant")

    def test_archive_absente(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = simuler_relecture_tmp(
                tmp, dict(DEMANDE, manifeste_sha256="0" * 64), {})
            self.assertEqual(p.refus.code, "archive_absente")

    def _archive_ecrite(self, tmp):
        ecrit = simuler_ecriture_tmp(tmp, DEMANDE, DOC, ASSETS)
        assert ecrit.ok
        return Path(tmp) / "archive_demo", dict(
            DEMANDE, manifeste_sha256=ecrit.manifeste_sha256)

    def test_asset_altere_sur_disque_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier, demande = self._archive_ecrite(tmp)
            fichier = dossier / "assets" / "asset_affiche.bin"
            fichier.write_bytes(b"\x89PNG\r\n\x1a\n" + b"X" * 16)
            p = simuler_relecture_tmp(tmp, demande, {})
            self.assertEqual(p.refus.code, "contenu_altere")

    def test_fichier_inattendu_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier, demande = self._archive_ecrite(tmp)
            (dossier / "assets" / "asset_surprise.bin").write_bytes(b"x")
            p = simuler_relecture_tmp(tmp, demande, {})
            self.assertEqual(p.refus.code, "contenu_inattendu")

    def test_manifeste_altere_sur_disque_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier, demande = self._archive_ecrite(tmp)
            brut = json.loads((dossier / "manifeste.json").read_bytes())
            brut["project_id"] = "projet_autre"
            (dossier / "manifeste.json").write_bytes(
                json.dumps(brut).encode())
            p = simuler_relecture_tmp(tmp, demande, {})
            self.assertEqual(p.refus.code, "manifeste_altere")

    def test_lien_symbolique_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            dossier, demande = self._archive_ecrite(tmp)
            cible = dossier / "assets" / "asset_affiche.bin"
            cible.unlink()
            cible.symlink_to("/etc/hostname")
            p = simuler_relecture_tmp(tmp, demande, {})
            self.assertEqual(p.refus.code, "lien_symbolique_interdit")

    def test_projet_incoherent_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            _dossier, demande = self._archive_ecrite(tmp)
            demande["project_id"] = "projet_autre"
            p = simuler_relecture_tmp(tmp, demande, {})
            self.assertEqual(p.refus.code, "projet_incoherent")


if __name__ == "__main__":
    unittest.main()

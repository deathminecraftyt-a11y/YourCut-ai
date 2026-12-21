"""Tests du prototype asset_bridge_sim (logique pure, aucun média lu)."""
import json
import unittest

from yourcut.catalogue.asset_bridge_sim.sim import BornesPont, PontAssetSim, demo

H1, H2, H3 = "a" * 64, "b" * 64, "c" * 64
PROJ = "proj_alpha_un"


def pont_base():
    pont = PontAssetSim(PROJ)
    assert pont.enregistrer_asset("asset_clip_un", 2, H1, True)["code"] == "ok"
    assert pont.enregistrer_asset("asset_clip_un", 3, H2, True)["code"] == "ok"
    assert pont.enregistrer_asset("asset_clip_deux", 1, H2, False)["code"] == "ok"
    return pont


def demande(**kw):
    base = {"reference_id": "ref_plan_un", "project_id": PROJ,
            "asset_id": "asset_clip_un", "version": 2, "sha256": H1}
    base.update(kw)
    return base


class TestLiaisonRegistre(unittest.TestCase):
    def test_liaison_directe_et_journal(self):
        pont = pont_base()
        r = pont.lier(demande())
        self.assertEqual((r["statut"], r["via"], r["seq"]), ("lie", "registre", 1))
        self.assertEqual(pont.journal()[0]["type"], "liaison")
        json.dumps(r); json.dumps(pont.etat())

    def test_dedupe_idempotent_sans_journal(self):
        pont = pont_base(); pont.lier(demande())
        r = pont.lier(demande())
        self.assertEqual(r["code"], "deja_lie")
        self.assertEqual(len(pont.journal()), 1)

    def test_deja_lie_autre_cible_refuse(self):
        pont = pont_base(); pont.lier(demande())
        r = pont.lier(demande(version=3, sha256=H2))
        self.assertEqual(r["code"], "deja_lie_autre_cible")
        self.assertEqual(len(pont.journal()), 1)

    def test_hash_incoherent_meme_version(self):
        pont = pont_base()
        self.assertEqual(pont.lier(demande(sha256=H2))["code"], "hash_incoherent")
        # candidat au hash demandé ne contourne pas l'incohérence registre
        pont.deposer_candidat("cand_copie_un", PROJ, "asset_clip_un", 2, H2, True)
        r = pont.lier(demande(sha256=H2, candidat_id="cand_copie_un"))
        self.assertEqual(r["code"], "hash_incoherent")
        self.assertEqual(pont.journal(), [])

    def test_pas_de_substitution_version(self):
        pont = pont_base()  # v3 présente, v9 demandée
        r = pont.lier(demande(version=9, sha256=H3))
        self.assertEqual((r["statut"], r["raison"]),
                         ("manquant", "version_manquante"))
        self.assertEqual(r["versions_presentes"], [2, 3])
        self.assertEqual(pont.etat()["liaisons"], {})


class TestManquantHonnete(unittest.TestCase):
    def test_asset_inconnu(self):
        pont = pont_base()
        r = pont.lier(demande(asset_id="asset_absent", version=1, sha256=H3))
        self.assertEqual((r["code"], r["raison"]),
                         ("toujours_manquant", "asset_inconnu"))
        self.assertEqual(pont.journal(), [])

    def test_media_manquant_sans_candidat(self):
        pont = pont_base()
        r = pont.lier(demande(asset_id="asset_clip_deux", version=1, sha256=H2))
        self.assertEqual(r["raison"], "media_manquant")
        self.assertEqual(pont.etat()["liaisons"], {})


class TestCandidats(unittest.TestCase):
    def _manquant(self):
        return demande(asset_id="asset_clip_deux", version=1, sha256=H2)

    def test_un_candidat_valide_relie(self):
        pont = pont_base()
        pont.deposer_candidat("cand_copie_un", PROJ, "asset_clip_deux", 1, H2, True)
        r = pont.lier(self._manquant())
        self.assertEqual((r["statut"], r["via"], r["candidat_id"]),
                         ("lie", "candidat", "cand_copie_un"))

    def test_ambiguite_refusee_sans_mutation_puis_choix_explicite(self):
        pont = pont_base()
        for cid in ("cand_copie_deux", "cand_copie_un"):
            pont.deposer_candidat(cid, PROJ, "asset_clip_deux", 1, H2, True)
        r = pont.lier(self._manquant())
        self.assertEqual((r["statut"], r["code"]), ("ambigu", "ambiguite_refusee"))
        self.assertEqual(r["candidat_ids"], ["cand_copie_deux", "cand_copie_un"])
        self.assertEqual((pont.journal(), pont.etat()["liaisons"]), ([], {}))
        r2 = pont.lier({**self._manquant(), "candidat_id": "cand_copie_un"})
        self.assertEqual(r2["statut"], "lie")

    def test_candidat_explicite_inconnu_incoherent_absent(self):
        pont = pont_base()
        self.assertEqual(pont.lier({**self._manquant(),
                         "candidat_id": "cand_absent"})["code"],
                         "candidat_inconnu")
        pont.deposer_candidat("cand_autre_un", PROJ, "asset_clip_un", 2, H1, True)
        self.assertEqual(pont.lier({**self._manquant(),
                         "candidat_id": "cand_autre_un"})["code"],
                         "candidat_incoherent")
        pont.deposer_candidat("cand_vide_un", PROJ, "asset_clip_deux", 1, H2, False)
        r = pont.lier({**self._manquant(), "candidat_id": "cand_vide_un"})
        self.assertEqual(r["code"], "toujours_manquant")

    def test_candidat_autre_version_ou_hash_ignore(self):
        pont = pont_base()
        pont.deposer_candidat("cand_v2_un", PROJ, "asset_clip_deux", 2, H2, True)
        pont.deposer_candidat("cand_hash_un", PROJ, "asset_clip_deux", 1, H3, True)
        self.assertEqual(pont.lier(self._manquant())["code"], "toujours_manquant")


class TestConfinementProjet(unittest.TestCase):
    def test_demande_autre_projet_sans_information(self):
        pont = pont_base()
        r = pont.lier(demande(project_id="proj_autre_un"))
        self.assertEqual(r, {"statut": "refuse", "code": "hors_projet"})

    def test_candidat_autre_projet_jamais_utilise_ni_nomme(self):
        pont = pont_base()
        pont.deposer_candidat("cand_secret_un", "proj_autre_un",
                              "asset_clip_deux", 1, H2, True)
        r = pont.lier(demande(asset_id="asset_clip_deux", version=1, sha256=H2))
        self.assertEqual(r["code"], "hors_projet")
        self.assertNotIn("cand_secret_un", json.dumps(r))
        r2 = pont.lier(demande(asset_id="asset_clip_deux", version=1, sha256=H2,
                               candidat_id="cand_secret_un"))
        self.assertEqual(r2["code"], "hors_projet")
        self.assertEqual(pont.journal(), [])

    def test_candidat_valide_plus_hors_projet_avertissement_compte(self):
        pont = pont_base()
        pont.deposer_candidat("cand_ok_un", PROJ, "asset_clip_deux", 1, H2, True)
        pont.deposer_candidat("cand_secret_un", "proj_autre_un",
                              "asset_clip_deux", 1, H2, True)
        r = pont.lier(demande(asset_id="asset_clip_deux", version=1, sha256=H2))
        self.assertEqual(r["statut"], "lie")
        self.assertEqual(r["avertissements"], ["candidats_hors_projet_ignores:1"])
        self.assertNotIn("cand_secret_un", json.dumps(r))


class TestAucunCheminLibre(unittest.TestCase):
    def test_champs_chemin_et_contenu_refuses(self):
        pont = pont_base()
        for champ in ("path", "chemin", "url", "filename", "dossier",
                      "content", "bytes", "data"):
            r = pont.lier({**demande(), champ: "/tmp/x.mp4"})
            self.assertEqual(r["code"], "chemin_libre_interdit", champ)

    def test_ids_ressemblant_chemin(self):
        pont = pont_base()
        for valeur in ("/etc/passwd", "../asset_clip_un", "asset\\clip",
                       "~/clip", "C:/clip", "asset_clip_un\x00"):
            self.assertEqual(pont.lier(demande(asset_id=valeur))["code"],
                             "chemin_libre_interdit", valeur)

    def test_objet_ferme_et_types_stricts(self):
        pont = pont_base()
        self.assertEqual(pont.lier("ref_plan_un")["code"], "entree_invalide")
        self.assertEqual(pont.lier({**demande(), "extra": 1})["code"],
                         "champ_inconnu")
        d = demande(); del d["version"]
        self.assertEqual(pont.lier(d)["code"], "champ_manquant")
        self.assertEqual(pont.lier(demande(candidat_id=None))["code"],
                         "entree_invalide")
        self.assertEqual(pont.lier(demande(reference_id="ref_plan_un\n"))["code"],
                         "reference_id_invalide")
        self.assertEqual(pont.lier(demande(asset_id={"x": 1}))["code"],
                         "entree_invalide")

    def test_version_et_hash_stricts(self):
        pont = pont_base()
        for v in (True, 2.0, "2", 0, -1, 1_000_000):
            self.assertEqual(pont.lier(demande(version=v))["code"],
                             "version_invalide", v)
        for h in ("A" * 64, "a" * 63, "g" * 64, None, 42):
            self.assertEqual(pont.lier(demande(sha256=h))["code"],
                             "hash_invalide", h)


class TestJournalUndo(unittest.TestCase):
    def test_undo_puis_reliaison_historique_conserve(self):
        pont = pont_base(); pont.lier(demande())
        r = pont.annuler({"reference_id": "ref_plan_un", "seq": 1})
        self.assertEqual((r["statut"], r["seq_annulee"]), ("annule", 1))
        self.assertEqual(pont.etat()["liaisons"], {})
        self.assertEqual([e["type"] for e in pont.journal()],
                         ["liaison", "annulation"])
        self.assertEqual(pont.lier(demande(version=3, sha256=H2))["statut"], "lie")

    def test_undo_dedupe_et_refus(self):
        pont = pont_base(); pont.lier(demande())
        self.assertEqual(pont.annuler(
            {"reference_id": "ref_plan_un", "seq": 99})["code"],
            "seq_incoherente")
        pont.annuler({"reference_id": "ref_plan_un", "seq": 1})
        self.assertEqual(pont.annuler(
            {"reference_id": "ref_plan_un", "seq": 1})["code"], "deja_annule")
        self.assertEqual(pont.annuler(
            {"reference_id": "ref_absente", "seq": 1})["code"],
            "reference_inconnue")
        for mauvaise in ({"reference_id": "ref_plan_un", "seq": True},
                         {"reference_id": "ref_plan_un", "seq": 0},
                         {"reference_id": "ref_plan_un", "seq": 1, "path": "/x"},
                         {"reference_id": "ref_plan_un"}):
            self.assertEqual(pont.annuler(mauvaise)["statut"], "refuse")


class TestHoteBornesCopies(unittest.TestCase):
    def test_enregistrement_conflit_et_dedupe(self):
        pont = pont_base()
        self.assertEqual(pont.enregistrer_asset(
            "asset_clip_un", 2, H1, True)["code"], "deja_enregistre")
        self.assertEqual(pont.enregistrer_asset(
            "asset_clip_un", 2, H2, True)["code"], "conflit_enregistrement")
        self.assertEqual(pont.enregistrer_asset(
            "asset_clip_un", 2, H1, "oui")["code"], "entree_invalide")

    def test_capacites(self):
        pont = PontAssetSim(PROJ, BornesPont(1, 1, 1))
        pont.enregistrer_asset("asset_clip_un", 1, H1, True)
        self.assertEqual(pont.enregistrer_asset(
            "asset_clip_deux", 1, H2, True)["code"], "capacite_atteinte")
        pont.lier(demande(version=1))
        self.assertEqual(pont.lier(demande(
            reference_id="ref_plan_deux", version=1))["code"],
            "capacite_atteinte")
        with self.assertRaises(ValueError):
            BornesPont(0)
        with self.assertRaises(ValueError):
            PontAssetSim("/tmp/projet")

    def test_copies_profondes_et_entree_non_mutee(self):
        pont = pont_base(); d = demande(); avant = dict(d)
        pont.lier(d)
        self.assertEqual(d, avant)
        etat = pont.etat(); etat["liaisons"]["ref_plan_un"]["version"] = 99
        journal = pont.journal(); journal[0]["version"] = 99
        self.assertEqual(pont.etat()["liaisons"]["ref_plan_un"]["version"], 2)
        self.assertEqual(pont.journal()[0]["version"], 2)

    def test_demo_deterministe(self):
        r1, r2 = demo(), demo()
        self.assertEqual(r1, r2)
        codes = [r.get("code") for r in r1[:-1]]
        self.assertEqual(codes, ["ok", "ambiguite_refusee", "ok",
                                 "toujours_manquant", "chemin_libre_interdit",
                                 "ok"])
        self.assertNotIn("/tmp", json.dumps(r1[-1]))


if __name__ == "__main__":
    unittest.main()

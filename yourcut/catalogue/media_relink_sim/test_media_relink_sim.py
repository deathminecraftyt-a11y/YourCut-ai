"""Tests du prototype pur de reliaison par hash (fixtures mémoire)."""
import hashlib
import json
import pathlib
import unittest

from yourcut.catalogue.media_relink_sim.sim import (
    BornesReliaison, CandidatHote, RegistreReliaison,
)

CONTENU = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
HASH = hashlib.sha256(CONTENU).hexdigest()
AUTRE = b"autre contenu sans rapport"
HASH_AUTRE = hashlib.sha256(AUTRE).hexdigest()


def registre_base(**bornes):
    registre = RegistreReliaison(BornesReliaison(**bornes))
    registre.enregistrer_asset("asset_clip_un", HASH)
    return registre


def deposer(registre, candidat_id="cand_zone_un", contenu=CONTENU,
            nom="clip-retrouve.mp4", **kw):
    registre.deposer_candidat(CandidatHote(candidat_id, contenu, nom, **kw))


DEMANDE = {"asset_id": "asset_clip_un", "sha256": HASH}


class TestReliaisonNominale(unittest.TestCase):
    def test_reliaison_unique_et_journal(self):
        r = registre_base()
        deposer(r)
        res = r.relier(dict(DEMANDE))
        self.assertEqual((res.statut, res.code), ("relie", "relie"))
        self.assertEqual(res.candidat_id, "cand_zone_un")
        self.assertEqual(res.seq_journal, 1)
        etat = r.etat("asset_clip_un")
        self.assertEqual(etat["statut"], "relie")
        self.assertEqual(etat["candidat_id"], "cand_zone_un")
        (entree,) = r.journal()
        self.assertEqual(
            (entree.seq, entree.type, entree.etat_avant, entree.etat_apres),
            (1, "reliaison", "manquant", "relie"))
        self.assertEqual(r.rapport_manquants(), ())

    def test_proposition_sans_mutation_ni_journal(self):
        r = registre_base()
        deposer(r)
        res = r.proposer(dict(DEMANDE))
        self.assertEqual((res.statut, res.code),
                         ("proposition", "proposition_unique"))
        self.assertEqual(r.etat("asset_clip_un")["statut"], "manquant")
        self.assertEqual(r.journal(), ())

    def test_idempotence_deja_relie(self):
        r = registre_base()
        deposer(r)
        r.relier(dict(DEMANDE))
        for demande in (dict(DEMANDE),
                        {**DEMANDE, "candidat_id": "cand_zone_un"}):
            res = r.relier(demande)
            self.assertEqual((res.statut, res.code),
                             ("deduplique", "deja_relie"))
            self.assertEqual(res.seq_journal, 1)
        self.assertEqual(len(r.journal()), 1)

    def test_deja_relie_autre_candidat_refuse(self):
        r = registre_base()
        deposer(r)
        deposer(r, "cand_zone_deux", nom="copie.mp4")
        r.relier({**DEMANDE, "candidat_id": "cand_zone_un"})
        res = r.relier({**DEMANDE, "candidat_id": "cand_zone_deux"})
        self.assertEqual(res.code, "deja_relie_autre_candidat")
        self.assertEqual(r.etat("asset_clip_un")["candidat_id"],
                         "cand_zone_un")
        self.assertEqual(len(r.journal()), 1)

    def test_toujours_manquant_honnete(self):
        r = registre_base()
        deposer(r, contenu=AUTRE, nom="autre.mp4")
        res = r.relier(dict(DEMANDE))
        self.assertEqual((res.statut, res.code),
                         ("toujours_manquant", "toujours_manquant"))
        self.assertIsNone(res.candidat_id)
        self.assertEqual(r.journal(), ())
        self.assertEqual(r.rapport_manquants(),
                         ({"asset_id": "asset_clip_un", "sha256": HASH},))

    def test_candidat_partage_deux_assets_meme_hash(self):
        # Même contenu référencé par deux assets : le candidat n'est pas
        # consommé, chaque reliaison est journalisée séparément.
        r = registre_base()
        r.enregistrer_asset("asset_clip_deux", HASH)
        deposer(r)
        self.assertEqual(r.relier(dict(DEMANDE)).statut, "relie")
        res = r.relier({"asset_id": "asset_clip_deux", "sha256": HASH})
        self.assertEqual((res.statut, res.candidat_id),
                         ("relie", "cand_zone_un"))
        self.assertEqual(len(r.journal()), 2)

    def test_rapport_manquants_ordre_stable(self):
        r = registre_base()
        r.enregistrer_asset("asset_aaa_un", HASH_AUTRE)
        r.enregistrer_asset("asset_en_ligne", HASH_AUTRE, etat="en_ligne")
        self.assertEqual(
            [m["asset_id"] for m in r.rapport_manquants()],
            ["asset_aaa_un", "asset_clip_un"])


class TestAmbiguite(unittest.TestCase):
    def test_ambiguite_refusee_sans_mutation(self):
        r = registre_base()
        deposer(r, "cand_zone_deux", nom="copie.mp4")
        deposer(r, "cand_zone_un")
        res = r.relier(dict(DEMANDE))
        self.assertEqual((res.statut, res.code),
                         ("ambigu", "ambiguite_refusee"))
        self.assertEqual(res.candidats,
                         ("cand_zone_deux", "cand_zone_un"))  # tri stable
        self.assertEqual(r.etat("asset_clip_un")["statut"], "manquant")
        self.assertEqual(r.journal(), ())

    def test_selection_explicite_resout_ambiguite(self):
        r = registre_base()
        deposer(r)
        deposer(r, "cand_zone_deux", nom="copie.mp4")
        res = r.relier({**DEMANDE, "candidat_id": "cand_zone_deux"})
        self.assertEqual((res.statut, res.candidat_id),
                         ("relie", "cand_zone_deux"))

    def test_candidat_choisi_hash_incoherent(self):
        r = registre_base()
        deposer(r)
        deposer(r, "cand_autre_un", contenu=AUTRE, nom="autre.mp4")
        res = r.relier({**DEMANDE, "candidat_id": "cand_autre_un"})
        self.assertEqual(res.code, "candidat_hash_incoherent")
        self.assertEqual(r.etat("asset_clip_un")["statut"], "manquant")

    def test_candidat_choisi_inconnu(self):
        r = registre_base()
        deposer(r)
        res = r.relier({**DEMANDE, "candidat_id": "cand_absent_un"})
        self.assertEqual(res.code, "candidat_inconnu")


class TestConfinementCandidats(unittest.TestCase):
    def test_symlink_seul_refuse_explicitement(self):
        r = registre_base()
        deposer(r, est_lien_symbolique=True)
        res = r.relier(dict(DEMANDE))
        self.assertEqual((res.statut, res.code),
                         ("refuse", "lien_symbolique_interdit"))
        self.assertEqual(res.candidats, ("cand_zone_un",))
        self.assertEqual(r.etat("asset_clip_un")["statut"], "manquant")

    def test_hors_racine_et_traversee(self):
        for kw, code in (({"resolu_dans_racine": False},
                          "hors_racine_confinee"),):
            r = registre_base()
            deposer(r, **kw)
            self.assertEqual(r.relier(dict(DEMANDE)).code, code)
        for nom in ("../clip.mp4", "sous/clip.mp4", "C:clip.mp4",
                    "CON.mp4", "clip.mp4 ", "clip.mp4.", ""):
            r = registre_base()
            deposer(r, nom=nom)
            self.assertEqual(r.relier(dict(DEMANDE)).code,
                             "traversee_chemin", nom)

    def test_candidat_rejete_n_empeche_pas_valide_mais_avertit(self):
        r = registre_base()
        deposer(r, "cand_lien_un", nom="lien.mp4", est_lien_symbolique=True)
        deposer(r)
        res = r.relier(dict(DEMANDE))
        self.assertEqual(res.statut, "relie")
        self.assertEqual(res.avertissements,
                         ("candidat_rejete:cand_lien_un:"
                          "lien_symbolique_interdit",))

    def test_candidat_choisi_rejete_refuse_meme_si_valide_existe(self):
        r = registre_base()
        deposer(r, "cand_lien_un", nom="lien.mp4", est_lien_symbolique=True)
        deposer(r)
        res = r.relier({**DEMANDE, "candidat_id": "cand_lien_un"})
        self.assertEqual(res.code, "lien_symbolique_interdit")

    def test_taille_excessive_incoherente_vide(self):
        r = registre_base(max_bytes=len(CONTENU) - 1)
        deposer(r)
        self.assertEqual(r.relier(dict(DEMANDE)).code, "taille_excessive")
        r = registre_base(max_bytes=len(CONTENU))  # plafond exact accepté
        deposer(r)
        self.assertEqual(r.relier(dict(DEMANDE)).statut, "relie")
        r = registre_base()
        deposer(r, taille_declaree=len(CONTENU) + 1)
        self.assertEqual(r.relier(dict(DEMANDE)).code, "taille_incoherente")
        r = RegistreReliaison()
        r.enregistrer_asset("asset_vide_un",
                            hashlib.sha256(b"").hexdigest())
        deposer(r, contenu=b"", nom="vide.mp4")
        res = r.relier({"asset_id": "asset_vide_un",
                        "sha256": hashlib.sha256(b"").hexdigest()})
        self.assertEqual(res.code, "media_vide")

    def test_contenu_non_octets_sans_bruit_de_fond(self):
        r = registre_base()
        deposer(r, "cand_casse_un", contenu="pas des octets", nom="x.mp4")
        res = r.relier(dict(DEMANDE))  # pas de correspondance calculable
        self.assertEqual(res.statut, "toujours_manquant")
        res = r.relier({**DEMANDE, "candidat_id": "cand_casse_un"})
        self.assertEqual(res.code, "entree_invalide")


class TestDemandeFermee(unittest.TestCase):
    def setUp(self):
        self.r = registre_base()
        deposer(self.r)

    def assert_refus(self, demande, code):
        res = self.r.relier(demande)
        self.assertEqual((res.statut, res.code), ("refuse", code), demande)
        self.assertEqual(self.r.journal(), ())
        self.assertEqual(self.r.etat("asset_clip_un")["statut"], "manquant")

    def test_chemins_libres_interdits(self):
        for champ in ("path", "chemin", "url", "filename", "ancien_chemin",
                      "nouveau_chemin", "dossier"):
            self.assert_refus({**DEMANDE, champ: "/tmp/clip.mp4"},
                              "chemin_libre_interdit")
        for asset_id in ("/tmp/clip.mp4", "../asset_clip_un",
                         "C:\\clip.mp4", "~/clip.mp4"):
            self.assert_refus({"asset_id": asset_id, "sha256": HASH},
                              "chemin_libre_interdit")
        self.assert_refus({**DEMANDE, "candidat_id": "/tmp/clip.mp4"},
                          "chemin_libre_interdit")

    def test_champs_inconnus_manquants_non_objet(self):
        self.assert_refus({**DEMANDE, "force": True}, "champ_inconnu")
        self.assert_refus({"asset_id": "asset_clip_un"}, "champ_manquant")
        self.assert_refus({"sha256": HASH}, "champ_manquant")
        self.assert_refus("asset_clip_un", "demande_invalide")
        self.assert_refus({1: "x", **DEMANDE}, "demande_invalide")

    def test_asset_id_et_hash_canoniques(self):
        for asset_id in ("clip_un", "asset_X", "asset_clip_un\n",
                         "asset_a", 42, None):
            self.assert_refus({"asset_id": asset_id, "sha256": HASH},
                              "asset_id_invalide")
        for empreinte in (HASH.upper(), HASH + "\n", HASH[:-1], "0" * 63,
                          42, None):
            self.assert_refus({"asset_id": "asset_clip_un",
                               "sha256": empreinte}, "hash_invalide")
        for candidat_id in ("zone_un", "cand_X", "cand_zone_un\n", 42, None):
            self.assert_refus({**DEMANDE, "candidat_id": candidat_id},
                              "candidat_id_invalide")

    def test_asset_inconnu_hash_incoherent_en_ligne(self):
        self.assert_refus({"asset_id": "asset_absent_un", "sha256": HASH},
                          "asset_inconnu")
        # Hash d'un autre contenu : jamais de reliaison « au plus proche ».
        self.assert_refus({"asset_id": "asset_clip_un",
                           "sha256": HASH_AUTRE}, "hash_incoherent")
        self.r.enregistrer_asset("asset_en_ligne", HASH, etat="en_ligne")
        res = self.r.relier({"asset_id": "asset_en_ligne", "sha256": HASH})
        self.assertEqual(res.code, "asset_deja_en_ligne")


class TestJournalUndo(unittest.TestCase):
    def setUp(self):
        self.r = registre_base()
        deposer(self.r)
        self.relie = self.r.relier(dict(DEMANDE))

    def test_undo_restaure_manquant_historique_conserve(self):
        res = self.r.annuler({"asset_id": "asset_clip_un", "seq": 1})
        self.assertEqual((res.statut, res.code, res.seq_journal),
                         ("annule", "annule", 2))
        etat = self.r.etat("asset_clip_un")
        self.assertEqual((etat["statut"], etat["candidat_id"],
                          etat["seq_reliaison"]), ("manquant", None, None))
        journal = self.r.journal()
        self.assertEqual([e.type for e in journal],
                         ["reliaison", "annulation"])
        self.assertEqual(journal[1].seq_annulee, 1)
        self.assertEqual((journal[1].etat_avant, journal[1].etat_apres),
                         ("relie", "manquant"))
        # Re-reliaison possible après undo, nouveau seq.
        res = self.r.relier(dict(DEMANDE))
        self.assertEqual((res.statut, res.seq_journal), ("relie", 3))

    def test_undo_refus(self):
        cas = [
            ({"asset_id": "asset_clip_un", "seq": 99}, "seq_inconnue"),
            ({"asset_id": "asset_clip_un", "seq": True}, "seq_invalide"),
            ({"asset_id": "asset_clip_un", "seq": 0}, "seq_invalide"),
            ({"asset_id": "asset_clip_un", "seq": "1"}, "seq_invalide"),
            ({"asset_id": "asset_autre_un", "seq": 1},
             "undo_asset_incoherent"),
            ({"asset_id": "asset_clip_un"}, "champ_manquant"),
            ({"asset_id": "asset_clip_un", "seq": 1, "path": "/tmp/x"},
             "chemin_libre_interdit"),
            ({"asset_id": "asset_clip_un", "seq": 1, "force": True},
             "champ_inconnu"),
        ]
        for demande, code in cas:
            self.assertEqual(self.r.annuler(demande).code, code, demande)
        self.assertEqual(len(self.r.journal()), 1)
        self.r.annuler({"asset_id": "asset_clip_un", "seq": 1})
        # Double undo et undo d'une annulation refusés.
        self.assertEqual(
            self.r.annuler({"asset_id": "asset_clip_un", "seq": 1}).code,
            "deja_annulee")
        self.assertEqual(
            self.r.annuler({"asset_id": "asset_clip_un", "seq": 2}).code,
            "undo_non_reliaison")
        self.assertEqual(len(self.r.journal()), 2)

    def test_undo_ancienne_reliaison_apres_nouvelle_refuse(self):
        self.r.annuler({"asset_id": "asset_clip_un", "seq": 1})
        self.r.relier(dict(DEMANDE))  # seq 3
        # seq 1 déjà annulée : refus, état courant intact.
        res = self.r.annuler({"asset_id": "asset_clip_un", "seq": 1})
        self.assertEqual(res.code, "deja_annulee")
        self.assertEqual(self.r.etat("asset_clip_un")["seq_reliaison"], 3)

    def test_undo_apres_retrait_candidat(self):
        self.assertTrue(self.r.retirer_candidat("cand_zone_un"))
        self.assertFalse(self.r.retirer_candidat("cand_zone_un"))
        # L'état relié n'est pas réécrit en silence par le retrait.
        self.assertEqual(self.r.etat("asset_clip_un")["statut"], "relie")
        res = self.r.annuler({"asset_id": "asset_clip_un", "seq": 1})
        self.assertEqual(res.statut, "annule")
        res = self.r.relier(dict(DEMANDE))
        self.assertEqual(res.statut, "toujours_manquant")


class TestHoteEtPurete(unittest.TestCase):
    def test_enregistrements_hote_invalides(self):
        r = registre_base()
        with self.assertRaises(ValueError):
            r.enregistrer_asset("asset_clip_un", HASH)  # doublon
        with self.assertRaises(ValueError):
            r.enregistrer_asset("asset_x_un", HASH.upper())
        with self.assertRaises(ValueError):
            r.enregistrer_asset("asset_x_un", HASH, etat="relie")
        deposer(r)
        with self.assertRaises(ValueError):
            deposer(r)  # candidat en doublon
        with self.assertRaises(ValueError):
            r.deposer_candidat(CandidatHote("zone_un", CONTENU, "x.mp4"))
        petit = RegistreReliaison(BornesReliaison(max_candidats=1))
        deposer(petit)
        with self.assertRaises(ValueError):
            deposer(petit, "cand_zone_deux", nom="copie.mp4")
        for bornes in ({"max_bytes": 0}, {"max_bytes": True},
                       {"max_candidats": -1}):
            with self.assertRaises(ValueError):
                BornesReliaison(**bornes)

    def test_aucun_chemin_ni_nom_interne_expose(self):
        r = registre_base()
        deposer(r, nom="nom-secret-interne.mp4")
        deposer(r, "cand_zone_deux", nom="autre-secret.mp4")
        sorties = [
            r.proposer(dict(DEMANDE)).to_dict(),
            r.relier(dict(DEMANDE)).to_dict(),  # ambigu
            r.relier({**DEMANDE, "candidat_id": "cand_zone_un"}).to_dict(),
            r.etat("asset_clip_un"),
            list(r.rapport_manquants()),
            [e.to_dict() for e in r.journal()],
        ]
        texte = json.dumps(sorties, ensure_ascii=False)
        self.assertNotIn("secret", texte)
        self.assertNotIn("/", texte)
        self.assertNotIn("\\", texte)

    def test_etat_asset_inconnu_et_invalide(self):
        r = registre_base()
        self.assertEqual(r.etat("asset_absent_un")["statut"],
                         "asset_inconnu")
        self.assertEqual(r.etat("/tmp/clip.mp4"),
                         {"asset_id": None, "statut": "asset_id_invalide"})
        self.assertEqual(r.etat(None)["statut"], "asset_id_invalide")

    def test_purete_aucun_acces_systeme(self):
        source = pathlib.Path(__file__).with_name("sim.py").read_text(
            encoding="utf-8")
        for interdit in ("import os", "import pathlib", "import subprocess",
                         "import socket", "open(", "Path("):
            self.assertNotIn(interdit, source)


if __name__ == "__main__":
    unittest.main()

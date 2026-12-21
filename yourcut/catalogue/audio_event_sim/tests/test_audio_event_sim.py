"""Tests du contrat d'evenements audio declares (logique pure)."""

import copy
import unittest

from yourcut.catalogue.audio_event_sim import (
    RefusContrat,
    proposer_evenements_audio,
)


def r(num, den=1):
    return {"num": num, "den": den}


def candidat(cid="ev-1", type_ev="parole", debut=0, fin=10,
             confiance=(3, 4), origine="simulee"):
    d = debut if isinstance(debut, dict) else r(debut)
    f = fin if isinstance(fin, dict) else r(fin)
    c = confiance if isinstance(confiance, dict) else r(*confiance)
    return {"id": cid, "type": type_ev, "debut": d, "fin": f,
            "confiance": c, "origine": origine}


def hote(candidats=None, **surcharge):
    base = {"asset_id": "asset-1", "duree": r(60), "modele": None,
            "candidats": candidats if candidats is not None else [candidat()]}
    base.update(surcharge)
    return base


def demande(**surcharge):
    base = {
        "types_inclus": ["parole", "applaudissements", "silence", "musique"],
        "confiance_minimale": r(1, 2),
        "duree_min_par_evenement": r(1, 2),
        "duree_max_par_evenement": r(30),
        "politique_chevauchements": "signaler",
        "fusion": None,
        "limite_resultats": 50,
    }
    base.update(surcharge)
    return base


MODELE = {
    "identifiant": "detecteur-x",
    "version": "1.2.0",
    "sha256": "a" * 64,
    "licence_code": "Apache-2.0",
    "licence_poids": "CC-BY-4.0",
}


class TestProposition(unittest.TestCase):
    def test_proposition_de_base_non_appliquee(self):
        res = proposer_evenements_audio(hote(), demande())
        self.assertEqual(res["statut"], "proposition_non_appliquee")
        self.assertEqual(res["confiance_statut"], "declaree_non_verifiee")
        self.assertFalse(res["suppression_automatique"])
        self.assertFalse(res["insertion_future"]["autorisee"])
        self.assertEqual(
            res["insertion_future"]["exige"],
            ["plan_exact", "apercu", "approbation_humaine"],
        )
        self.assertFalse(res["manifeste_apercu"]["rendu"])
        self.assertFalse(res["manifeste_apercu"]["applique"])
        self.assertEqual(len(res["evenements"]), 1)
        ev = res["evenements"][0]
        self.assertEqual(ev["duree"], r(10))
        self.assertEqual(ev["sources"], ["ev-1"])
        self.assertEqual(res["marqueurs_proposes"][0]["applique"], False)
        self.assertEqual(res["couverture_par_type"]["parole"]["ratio"], r(1, 6))
        self.assertEqual(res["couverture_totale"]["duree_union"], r(10))

    def test_filtres_comptes_par_motif_premier_motif(self):
        cands = [
            candidat("a", "rires_collectifs", 0, 5, (1, 10)),   # type d'abord
            candidat("b", "parole", 0, 5, (1, 10)),             # confiance
            candidat("c", "parole", 0, r(1, 4), (9, 10)),       # trop courte
            candidat("d", "parole", 0, 40, (9, 10)),            # trop longue
            candidat("e", "parole", 0, 5, (9, 10)),             # retenu
        ]
        res = proposer_evenements_audio(hote(cands), demande())
        self.assertEqual(res["compteurs"]["filtres_par_motif"], {
            "type_non_inclus": 1, "confiance_insuffisante": 1,
            "duree_trop_courte": 1, "duree_trop_longue": 1,
        })
        self.assertEqual([e["id"] for e in res["evenements"]], ["e"])

    def test_bornes_inclusives(self):
        # confiance == seuil, duree == min, fin == duree asset : retenus.
        cands = [candidat("a", "parole", r(119, 2), 60, (1, 2))]
        res = proposer_evenements_audio(hote(cands), demande())
        self.assertEqual(len(res["evenements"]), 1)

    def test_zero_candidat(self):
        res = proposer_evenements_audio(hote([]), demande())
        self.assertEqual(res["evenements"], [])
        self.assertEqual(res["couverture_totale"]["ratio"], r(0))
        self.assertEqual(res["compteurs"]["candidats_recus"], 0)

    def test_tri_et_couverture_union_sans_double_compte(self):
        cands = [
            candidat("b", "musique", 5, 15, (9, 10)),
            candidat("a", "parole", 0, 10, (9, 10)),
        ]
        res = proposer_evenements_audio(hote(cands), demande())
        self.assertEqual([e["id"] for e in res["evenements"]], ["a", "b"])
        self.assertEqual(res["couverture_totale"]["duree_union"], r(15))
        self.assertEqual(res["chevauchements"]["total_paires"], 1)
        paire = res["chevauchements"]["paires"][0]
        self.assertEqual((paire["debut"], paire["fin"], paire["duree"]),
                         (r(5), r(10), r(5)))
        codes = [a["code"] for a in res["avertissements"]]
        self.assertIn("chevauchements_signales", codes)

    def test_bornes_qui_se_touchent_pas_chevauchement(self):
        cands = [candidat("a", "parole", 0, 10), candidat("b", "silence", 10, 12)]
        res = proposer_evenements_audio(
            hote(cands), demande(politique_chevauchements="refuser"))
        self.assertEqual(res["chevauchements"]["total_paires"], 0)

    def test_politique_refuser_aucun_partiel(self):
        cands = [candidat("a", "parole", 0, 10), candidat("b", "musique", 5, 8)]
        with self.assertRaises(RefusContrat) as ctx:
            proposer_evenements_audio(
                hote(cands), demande(politique_chevauchements="refuser"))
        self.assertEqual(ctx.exception.code, "chevauchement_refuse")
        self.assertEqual(ctx.exception.details["total_paires"], 1)

    def test_resoudre_confiance_ecartes_listes(self):
        cands = [
            candidat("faible", "parole", 0, 10, (3, 5)),
            candidat("fort", "musique", 5, 8, (9, 10)),
            candidat("libre", "silence", 20, 22, (1, 2)),
        ]
        res = proposer_evenements_audio(
            hote(cands), demande(politique_chevauchements="resoudre_confiance"))
        self.assertEqual([e["id"] for e in res["evenements"]],
                         ["fort", "libre"])
        self.assertEqual(res["ids_ecartes_chevauchement"],
                         {"total": 1, "ids": ["faible"], "tronque": False})
        self.assertEqual(res["compteurs"]["ecartes_chevauchement"], 1)
        # Paires rapportees = avant resolution (transparence).
        self.assertEqual(res["chevauchements"]["total_paires"], 1)

    def test_fusion_explicite_meme_type_ecart_exact(self):
        cands = [
            candidat("a", "applaudissements", 0, 3, (9, 10)),
            candidat("b", "applaudissements", 4, 6, (4, 5)),   # ecart 1
            candidat("c", "applaudissements", 10, 12, (9, 10)),  # ecart 4
            candidat("d", "parole", 4, 6, (9, 10)),  # autre type, pas fusionne
        ]
        res = proposer_evenements_audio(
            hote(cands), demande(fusion={"ecart_max": r(1)}))
        ids = [e["id"] for e in res["evenements"]]
        self.assertIn("fusion:1", ids)
        fusionne = next(e for e in res["evenements"] if e["id"] == "fusion:1")
        self.assertEqual(fusionne["sources"], ["a", "b"])
        self.assertEqual((fusionne["debut"], fusionne["fin"]), (r(0), r(6)))
        self.assertEqual(fusionne["confiance"], r(4, 5))  # minimum exact
        self.assertEqual(res["compteurs"]["groupes_fusion"], 1)
        self.assertEqual(res["compteurs"]["sources_absorbees_par_fusion"], 1)

    def test_sans_fusion_demandee_aucune_fusion(self):
        cands = [candidat("a", "parole", 0, 3), candidat("b", "parole", 3, 6)]
        res = proposer_evenements_audio(hote(cands), demande(fusion=None))
        self.assertEqual(len(res["evenements"]), 2)
        self.assertFalse(res["fusion_demandee"])

    def test_fusion_transitive_et_depasse_duree_max_signale(self):
        cands = [
            candidat("a", "musique", 0, 10, (9, 10)),
            candidat("b", "musique", 11, 21, (9, 10)),
            candidat("c", "musique", 22, 32, (9, 10)),
        ]
        res = proposer_evenements_audio(
            hote(cands), demande(fusion={"ecart_max": r(1)}))
        self.assertEqual(len(res["evenements"]), 1)
        self.assertEqual(res["evenements"][0]["duree"], r(32))
        codes = [a["code"] for a in res["avertissements"]]
        self.assertIn("fusion_depasse_duree_max", codes)

    def test_fusion_id_sans_collision_avec_candidat(self):
        cands = [
            candidat("fusion-1", "parole", 30, 35),
            candidat("a", "musique", 0, 3),
            candidat("b", "musique", 3, 6),
        ]
        res = proposer_evenements_audio(
            hote(cands), demande(fusion={"ecart_max": r(0)}))
        ids = [e["id"] for e in res["evenements"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("fusion-1", ids)
        self.assertIn("fusion:1", ids)

    def test_troncature_signalee_couverture_avant_troncature(self):
        cands = [candidat(f"ev-{i}", "parole", i * 10, i * 10 + 5)
                 for i in range(5)]
        res = proposer_evenements_audio(hote(cands), demande(limite_resultats=2))
        self.assertEqual(res["compteurs"]["retenus_avant_troncature"], 5)
        self.assertEqual(res["compteurs"]["retournes"], 2)
        self.assertEqual(res["compteurs"]["omis_troncature"], 3)
        self.assertTrue(res["manifeste_apercu"]["tronque"])
        self.assertEqual(res["manifeste_apercu"]["total_lignes"], 5)
        self.assertEqual(res["couverture_totale"]["duree_union"], r(25))
        self.assertEqual(len(res["marqueurs_proposes"]), 2)
        codes = [a["code"] for a in res["avertissements"]]
        self.assertIn("resultats_tronques", codes)

    def test_modele_declare_et_avertissements_origine(self):
        cands = [candidat("a", "parole", 0, 5, (9, 10), "declaree")]
        res = proposer_evenements_audio(hote(cands, modele=dict(MODELE)), demande())
        self.assertEqual(res["modele"]["statut"], "declare_non_verifie")
        self.assertEqual(res["avertissements"], [])
        res2 = proposer_evenements_audio(hote(cands), demande())
        self.assertIn("origine_declaree_sans_modele",
                      [a["code"] for a in res2["avertissements"]])
        res3 = proposer_evenements_audio(
            hote([candidat()], modele=dict(MODELE)), demande())
        self.assertIn("modele_reference_sans_origine_declaree",
                      [a["code"] for a in res3["avertissements"]])

    def test_confiance_nulle_retenue_signalee(self):
        cands = [candidat("a", "parole", 0, 5, (0, 1))]
        res = proposer_evenements_audio(
            hote(cands), demande(confiance_minimale=r(0)))
        self.assertEqual(len(res["evenements"]), 1)
        self.assertIn("confiance_nulle_retenue",
                      [a["code"] for a in res["avertissements"]])

    def test_paires_tronquees_avec_total_exact(self):
        # 150 evenements tous en chevauchement : 150*149/2 = 11175 paires.
        types = ["parole", "musique", "silence", "applaudissements"]
        cands = []
        for i in range(150):
            # confiance canonique distincte : (i+53)/211, 211 premier.
            cands.append(candidat(f"ev-{i}", types[i % 4], 0, 10,
                                  (i + 53, 211)))
        res = proposer_evenements_audio(
            hote(cands), demande(confiance_minimale=r(1, 4)))
        self.assertEqual(res["chevauchements"]["total_paires"], 11_175)
        self.assertEqual(len(res["chevauchements"]["paires"]), 100)
        self.assertTrue(res["chevauchements"]["tronque"])
        avert = next(a for a in res["avertissements"]
                     if a["code"] == "chevauchements_signales")
        self.assertEqual(avert["total"], 11_175)
        self.assertEqual(len(avert["exemples"]), 20)
        self.assertTrue(avert["tronque"])

    def test_fusion_chevauchants_meme_type_origines_mixtes(self):
        cands = [
            candidat("a", "rires_collectifs", 0, 10, (9, 10), "simulee"),
            candidat("b", "rires_collectifs", 5, 12, (4, 5), "declaree"),
        ]
        d = demande(types_inclus=["rires_collectifs"],
                    fusion={"ecart_max": r(0)})
        res = proposer_evenements_audio(hote(cands, modele=dict(MODELE)), d)
        self.assertEqual(len(res["evenements"]), 1)
        self.assertEqual(res["evenements"][0]["origines"],
                         ["declaree", "simulee"])
        self.assertEqual(res["evenements"][0]["fin"], r(12))

    def test_idempotence_non_mutation_ordre_indifferent(self):
        cands = [
            candidat("b", "musique", 5, 15, (9, 10)),
            candidat("a", "parole", 0, 10, (4, 5)),
            candidat("c", "applaudissements", 16, 18, (9, 10)),
            candidat("d", "applaudissements", 19, 21, (4, 5)),
        ]
        h1, d1 = hote(cands), demande(fusion={"ecart_max": r(1)})
        h_copie, d_copie = copy.deepcopy(h1), copy.deepcopy(d1)
        res1 = proposer_evenements_audio(h1, d1)
        res2 = proposer_evenements_audio(h1, d1)
        self.assertEqual(res1, res2)
        self.assertEqual((h1, d1), (h_copie, d_copie))
        h_inverse = hote(list(reversed(copy.deepcopy(cands))))
        self.assertEqual(proposer_evenements_audio(h_inverse, d1), res1)


class TestRefus(unittest.TestCase):
    def assertRefus(self, code, h, d=None):
        with self.assertRaises(RefusContrat) as ctx:
            proposer_evenements_audio(h, d if d is not None else demande())
        self.assertEqual(ctx.exception.code, code)

    def test_champs_inconnus_et_interdits(self):
        h = hote(); h["chemin"] = "/tmp/x.wav"
        self.assertRefus("champ_interdit", h)
        h = hote(); h["surprise"] = 1
        self.assertRefus("champ_inconnu", h)
        c = candidat(); c["emotion"] = "joie"
        self.assertRefus("champ_interdit", hote([c]))
        c = candidat(); c["transcription"] = "..."
        self.assertRefus("champ_interdit", hote([c]))
        c = candidat(); c["locuteur"] = "x"
        self.assertRefus("champ_interdit", hote([c]))
        d = demande(); d["supprimer"] = True
        self.assertRefus("champ_interdit", hote(), d)
        d = demande(); del d["fusion"]
        self.assertRefus("champ_manquant", hote(), d)
        c = candidat(); del c["origine"]
        self.assertRefus("champ_manquant", hote([c]))

    def test_types_fermes_et_origines(self):
        self.assertRefus("candidat_type_ferme_invalide",
                         hote([candidat(type_ev="cri")]))
        self.assertRefus("candidat_origine_invalide",
                         hote([candidat(origine="devinee")]))
        self.assertRefus("types_inclus_ferme_invalide", hote(),
                         demande(types_inclus=["parole", "emotion"]))
        self.assertRefus("types_inclus_invalides", hote(),
                         demande(types_inclus=[]))
        self.assertRefus("types_inclus_dupliques", hote(),
                         demande(types_inclus=["parole", "parole"]))
        self.assertRefus("politique_chevauchements_invalide", hote(),
                         demande(politique_chevauchements="ecraser"))

    def test_rationnels_stricts(self):
        self.assertRefus("candidat[0]_confiance_non_entier",
                         hote([candidat(confiance={"num": 0.5, "den": 1})]))
        self.assertRefus("candidat[0]_confiance_non_entier",
                         hote([candidat(confiance={"num": True, "den": 1})]))
        self.assertRefus("candidat[0]_confiance_non_canonique",
                         hote([candidat(confiance=r(2, 4))]))
        self.assertRefus("candidat[0]_confiance_non_canonique",
                         hote([candidat(confiance=r(0, 2))]))
        self.assertRefus("candidat[0]_debut_denominateur_invalide",
                         hote([candidat(debut=r(1, -2))]))
        self.assertRefus("confiance_minimale_type_invalide", hote(),
                         demande(confiance_minimale=0.5))
        self.assertRefus("limite_resultats_invalide", hote(),
                         demande(limite_resultats=True))
        self.assertRefus("limite_resultats_invalide", hote(),
                         demande(limite_resultats=0))

    def test_bornes_evenements(self):
        self.assertRefus("confiance_hors_bornes",
                         hote([candidat(confiance=r(3, 2))]))
        self.assertRefus("confiance_hors_bornes",
                         hote([candidat(confiance=r(-1, 2))]))
        self.assertRefus("evenement_hors_duree", hote([candidat(fin=61)]))
        self.assertRefus("evenement_hors_duree", hote([candidat(debut=-1)]))
        self.assertRefus("evenement_inverse_ou_vide",
                         hote([candidat(debut=10, fin=10)]))
        self.assertRefus("evenement_inverse_ou_vide",
                         hote([candidat(debut=10, fin=5)]))
        self.assertRefus("duree_hors_bornes", hote(duree=r(0)))
        self.assertRefus("duree_hors_bornes", hote(duree=r(86_401)))

    def test_doublons(self):
        self.assertRefus("candidat_id_duplique",
                         hote([candidat("a"), candidat("a", "musique", 20, 25)]))
        self.assertRefus("candidat_doublon_exact",
                         hote([candidat("a"), candidat("b")]))

    def test_ids_et_chemins(self):
        self.assertRefus("asset_id_invalide", hote(asset_id="../secret"))
        self.assertRefus("asset_id_invalide", hote(asset_id="a/b"))
        self.assertRefus("candidat[0]_id_invalide",
                         hote([candidat(cid="a:b")]))
        self.assertRefus("candidat[0]_id_invalide",
                         hote([candidat(cid="x" * 65)]))

    def test_modele_incomplet_ou_invalide(self):
        m = dict(MODELE); del m["licence_poids"]
        self.assertRefus("champ_manquant", hote(modele=m))
        m = dict(MODELE, sha256="A" * 64)
        self.assertRefus("modele_sha256_invalide", hote(modele=m))
        m = dict(MODELE, licence_code="libre et gratuit")
        self.assertRefus("modele_licence_code_invalide", hote(modele=m))
        m = dict(MODELE, version="../1")
        self.assertRefus("modele_version_invalide", hote(modele=m))

    def test_demande_incoherente(self):
        self.assertRefus("durees_par_evenement_incoherentes", hote(),
                         demande(duree_min_par_evenement=r(10),
                                 duree_max_par_evenement=r(5)))
        self.assertRefus("confiance_minimale_hors_bornes", hote(),
                         demande(confiance_minimale=r(3, 2)))
        self.assertRefus("fusion_ecart_max_hors_bornes", hote(),
                         demande(fusion={"ecart_max": r(-1)}))
        d = demande(fusion={"ecart_max": r(1), "types": ["parole"]})
        self.assertRefus("champ_inconnu", hote(), d)

    def test_bornes_anti_abus_et_types_python(self):
        trop = [candidat(f"ev-{i}", "parole", 0, 1, (i + 1, 1000))
                for i in range(501)]
        # confiances distinctes mais non canoniques possibles : la borne
        # de nombre est verifiee avant le detail des candidats.
        self.assertRefus("trop_de_candidats", hote(trop))
        self.assertRefus("hote_type_invalide", [])
        self.assertRefus("candidats_type_invalide", hote(candidats=()))
        self.assertRefus("candidat[0]_type_invalide", hote(["x"]))
        h = hote(); h["x" * 5000] = 1
        self.assertRefus("champ_trop_long", h)


if __name__ == "__main__":
    unittest.main()

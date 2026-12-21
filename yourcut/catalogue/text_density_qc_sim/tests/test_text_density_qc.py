import copy
import unittest

from yourcut.catalogue.text_density_qc_sim import (
    TextDensityQcError,
    evaluer_densite_texte,
)
from yourcut.catalogue.text_density_qc_sim.fixtures import (
    bloc,
    politique,
    rationnel,
    requete_conforme,
)


def boite(x=(0, 1), y=(0, 1), largeur=(1, 2), hauteur=(1, 2)):
    return {
        "x": rationnel(*x),
        "y": rationnel(*y),
        "largeur": rationnel(*largeur),
        "hauteur": rationnel(*hauteur),
    }


class TestCalculsExacts(unittest.TestCase):
    def test_conforme_mesures_exactes(self):
        r = evaluer_densite_texte(requete_conforme())
        self.assertEqual(r["verdict"], "conforme")
        self.assertFalse(r["proposition_revue"]["appliquee"])
        # aire 4/5 * 1/10 = 2/25 ; 4 mots / 2 s = 2 mots/s
        self.assertEqual(r["mesures"]["aire_totale"]["texte"], "2/25")
        self.assertEqual(r["mesures"]["aire_simultanee_max"]["texte"], "2/25")
        self.assertEqual(r["mesures"]["mots_par_seconde_bloc_max"]["texte"], "2/1")
        self.assertEqual(r["mesures"]["mots_total"], 4)
        self.assertEqual(r["mesures"]["couverture_ms"], 2000)
        self.assertEqual(r["pire_segment"]["blocs"], ["b1"])
        self.assertNotIn("Bonjour", str(r))  # texte jamais échoé

    def test_simultaneite_et_pire_segment(self):
        req = requete_conforme()
        req["blocs"] = [
            bloc("a", debut_ms=0, fin_ms=3000, boite=boite(largeur=(1, 2), hauteur=(1, 2))),
            bloc("b", role="titre", debut_ms=1000, fin_ms=2000,
                 boite=boite(y=(1, 2), largeur=(1, 2), hauteur=(1, 2))),
            bloc("c", role="legende", debut_ms=3000, fin_ms=4000,
                 boite=boite(largeur=(1, 4), hauteur=(1, 4))),
        ]
        r = evaluer_densite_texte(req)
        # segment 1000-2000 : 1/4 + 1/4 = 1/2 > 1/3 -> non conforme
        self.assertEqual(r["mesures"]["aire_simultanee_max"]["texte"], "1/2")
        self.assertEqual(r["mesures"]["aire_totale"]["texte"], "9/16")
        self.assertEqual(r["mesures"]["blocs_simultanes_max"], 2)
        self.assertEqual(
            (r["pire_segment"]["debut_ms"], r["pire_segment"]["fin_ms"]), (1000, 2000)
        )
        self.assertEqual(r["verdict"], "non_conforme")
        codes = {d["code"] for d in r["depassements"]}
        self.assertIn("aire_simultanee", codes)

    def test_blocs_qui_se_touchent_non_simultanes(self):
        req = requete_conforme()
        req["politique"] = politique(chevauchement="interdit_tout")
        req["blocs"] = [
            bloc("a", debut_ms=0, fin_ms=1000),
            bloc("b", debut_ms=1000, fin_ms=2000, texte="Autre phrase ici"),
        ]
        r = evaluer_densite_texte(req)
        self.assertEqual(r["mesures"]["blocs_simultanes_max"], 1)

    def test_metriques_declarees(self):
        req = requete_conforme()
        b = bloc()
        del b["texte"]
        b["metriques"] = {"mots": 6, "caracteres": 35}
        req["blocs"] = [b]
        r = evaluer_densite_texte(req)
        self.assertEqual(r["mesures"]["mots_total"], 6)
        self.assertEqual(r["mesures"]["mots_par_seconde_bloc_max"]["texte"], "3/1")

    def test_avertissement_sans_depassement(self):
        req = requete_conforme()
        # 7 mots / 2 s = 7/2 ; seuil 4/5*4 = 16/5 = 3,2 < 3,5 <= 4
        req["blocs"] = [bloc(texte="un deux trois quatre cinq six sept")]
        r = evaluer_densite_texte(req)
        self.assertEqual(r["verdict"], "a_revoir")
        self.assertTrue(r["avertissements"])
        self.assertFalse(r["depassements"])

    def test_vide_conforme(self):
        req = requete_conforme()
        req["blocs"] = []
        r = evaluer_densite_texte(req)
        self.assertEqual(r["verdict"], "conforme")
        self.assertIsNone(r["pire_segment"])
        self.assertEqual(r["mesures"]["aire_simultanee_max"]["texte"], "0/1")

    def test_idempotence_et_non_mutation(self):
        req = requete_conforme()
        avant = copy.deepcopy(req)
        r1 = evaluer_densite_texte(req)
        r2 = evaluer_densite_texte(req)
        self.assertEqual(r1, r2)
        self.assertEqual(req, avant)

    def test_troncature_signalee(self):
        req = requete_conforme()
        req["duree_totale_ms"] = 86_400_000
        # 40 blocs séquentiels trop rapides : 2 dépassements chacun environ
        req["blocs"] = [
            bloc(f"b{i}", debut_ms=i * 1000, fin_ms=i * 1000 + 500,
                 texte=" ".join(["mot"] * 10))
            for i in range(40)
        ]
        r = evaluer_densite_texte(req)
        self.assertTrue(r["depassements_tronques"])
        self.assertLessEqual(len(r["depassements"]), 32)
        self.assertGreater(r["depassements_total"], 32)
        self.assertEqual(r["verdict"], "non_conforme")


class TestRefusFailClosed(unittest.TestCase):
    def assertRefus(self, req, code):
        with self.assertRaises(TextDensityQcError) as ctx:
            evaluer_densite_texte(req)
        self.assertEqual(ctx.exception.code, code)
        self.assertEqual(str(ctx.exception), code)

    def test_champ_inconnu_et_manquant(self):
        req = requete_conforme(); req["extra"] = 1
        self.assertRefus(req, "champ_inconnu")
        req = requete_conforme(); del req["blocs"]
        self.assertRefus(req, "champ_manquant")
        req = requete_conforme(); req["blocs"][0]["couleur"] = "rouge"
        self.assertRefus(req, "champ_inconnu")

    def test_chemin_et_correction_auto(self):
        req = requete_conforme(); req["blocs"][0]["chemin"] = "x"
        self.assertRefus(req, "chemin_interdit")
        req = requete_conforme(); req["politique"]["correction_auto"] = True
        self.assertRefus(req, "correction_automatique_interdite")
        req = requete_conforme(); req["blocs"][0]["id"] = "../secret"
        self.assertRefus(req, "chemin_interdit")
        req = requete_conforme(); req["blocs"][0]["texte"] = "/etc/passwd affiche"
        self.assertRefus(req, "chemin_interdit")

    def test_booleen_deguise_et_flottant(self):
        req = requete_conforme(); req["duree_totale_ms"] = True
        self.assertRefus(req, "booleen_deguise_interdit")
        req = requete_conforme(); req["blocs"][0]["debut_ms"] = 0.5
        self.assertRefus(req, "flottant_ambigu_interdit")
        req = requete_conforme()
        req["blocs"][0]["boite"]["largeur"] = 0.8
        self.assertRefus(req, "flottant_ambigu_interdit")
        req = requete_conforme()
        req["politique"]["blocs_simultanes_max"] = False
        self.assertRefus(req, "booleen_deguise_interdit")

    def test_boite_hors_ecran_et_role(self):
        req = requete_conforme()
        req["blocs"][0]["boite"] = boite(x=(3, 4), largeur=(1, 2))
        self.assertRefus(req, "boite_hors_ecran")
        req = requete_conforme(); req["blocs"][0]["role"] = "logo"
        self.assertRefus(req, "role_inconnu")
        req = requete_conforme()
        req["blocs"][0]["boite"]["hauteur"] = rationnel(0)
        self.assertRefus(req, "boite_invalide")
        req = requete_conforme()
        req["blocs"][0]["boite"]["x"] = rationnel(1, 0) if False else {
            "numerateur": 1, "denominateur": 0}
        self.assertRefus(req, "boite_invalide")

    def test_hors_duree_et_duree_nulle(self):
        req = requete_conforme(); req["blocs"][0]["fin_ms"] = 10_001
        self.assertRefus(req, "bloc_hors_duree")
        req = requete_conforme()
        req["blocs"][0]["fin_ms"] = req["blocs"][0]["debut_ms"]
        self.assertRefus(req, "duree_bloc_invalide")

    def test_dupliques(self):
        req = requete_conforme(); req["blocs"] = [bloc("a"), bloc("a", texte="Autre texte")]
        self.assertRefus(req, "id_duplique")
        req = requete_conforme()
        req["blocs"] = [bloc("a"), bloc("b")]  # même contenu, ids différents
        self.assertRefus(req, "bloc_duplique")

    def test_texte_et_metriques_ambigus_ou_incoherents(self):
        req = requete_conforme()
        req["blocs"][0]["metriques"] = {"mots": 4, "caracteres": 23}
        self.assertRefus(req, "texte_et_metriques_ambigus")
        req = requete_conforme()
        b = bloc(); del b["texte"]
        b["metriques"] = {"mots": 10, "caracteres": 10}  # < 2*10-1
        req["blocs"] = [b]
        self.assertRefus(req, "metriques_incoherentes")
        req = requete_conforme(); req["blocs"][0]["texte"] = "   "
        self.assertRefus(req, "texte_vide")
        req = requete_conforme(); req["blocs"][0]["texte"] = "x" * 501
        self.assertRefus(req, "texte_hors_bornes")
        req = requete_conforme(); req["blocs"][0]["texte"] = "ligne\ncachee"
        self.assertRefus(req, "texte_controle_interdit")

    def test_chevauchement_selon_politique(self):
        req = requete_conforme()
        req["politique"] = politique(chevauchement="interdit_meme_role")
        req["blocs"] = [
            bloc("a", debut_ms=0, fin_ms=2000),
            bloc("b", debut_ms=1000, fin_ms=3000, texte="Phrase differente ici"),
        ]
        self.assertRefus(req, "chevauchement_temporel_interdit")
        # rôles différents : autorisé sous interdit_meme_role
        req["blocs"][1]["role"] = "titre"
        evaluer_densite_texte(req)
        req["politique"] = politique(chevauchement="parfois")
        self.assertRefus(req, "politique_chevauchement_inconnue")

    def test_bornes(self):
        req = requete_conforme()
        req["blocs"] = [bloc(f"b{i}") for i in range(513)]
        self.assertRefus(req, "trop_de_blocs")
        req = requete_conforme(); req["duree_totale_ms"] = 0
        self.assertRefus(req, "duree_totale_invalide")
        req = requete_conforme()
        req["politique"]["aire_simultanee_max"] = rationnel(3, 2)
        self.assertRefus(req, "politique_invalide")

    def test_imbrication_excessive_refus_nomme(self):
        # Critic-loop : pas de RecursionError, un refus nommé.
        profond = current = []
        for _ in range(200):
            suivant = []
            current.append(suivant)
            current = suivant
        req = requete_conforme(); req["blocs"] = profond
        self.assertRefus(req, "imbrication_excessive")

    def test_caracteres_invisibles_refuses(self):
        req = requete_conforme()
        req["blocs"][0]["texte"] = "mot\u200binvisible ici"
        self.assertRefus(req, "texte_controle_interdit")
        req = requete_conforme()
        req["blocs"][0]["texte"] = "mot\ud800 ici"
        self.assertRefus(req, "texte_controle_interdit")

    def test_texte_jamais_echoe_en_erreur(self):
        req = requete_conforme()
        req["blocs"][0]["texte"] = "MOTSECRET affichage"
        req["blocs"][0]["role"] = "inconnu"
        with self.assertRaises(TextDensityQcError) as ctx:
            evaluer_densite_texte(req)
        self.assertNotIn("MOTSECRET", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

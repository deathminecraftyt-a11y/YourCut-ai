"""Tests du contrat identification de langue — logique pure.

Lançables depuis la racine du dépôt :
    python3 -m unittest yourcut.catalogue.language_id_sim.test_language_id_sim
"""

from __future__ import annotations

import copy
import json
import unittest
from fractions import Fraction

try:
    from yourcut.catalogue.language_id_sim.contract import (
        LANGUES_AUTORISEES,
        MAX_AVERTISSEMENTS,
        ContractError,
        proposer_identification_langue,
    )
    from yourcut.catalogue.language_id_sim.fixtures import demande_exemple
except ImportError:  # import direct dans ce dossier
    from .contract import (  # type: ignore[no-redef]
        LANGUES_AUTORISEES,
        MAX_AVERTISSEMENTS,
        ContractError,
        proposer_identification_langue,
    )
    from .fixtures import demande_exemple  # type: ignore[no-redef]


def rationnel(numerateur, denominateur):
    return {"numerateur": numerateur, "denominateur": denominateur}


def segment_audio(candidats, debut=0, fin=1000, segment_id="seg_1", **kw):
    segment = {
        "segment_id": segment_id, "type_segment": "audio",
        "debut": debut, "fin": fin, "script_declare": None,
        "candidats": [
            {"langue": langue, "score": rationnel(n, d)}
            for langue, n, d in candidats
        ],
    }
    segment.update(kw)
    return segment


class Base(unittest.TestCase):
    def demande(self, segments=None, **kw):
        demande = demande_exemple()
        if segments is not None:
            demande["segments"] = segments
        demande.update(kw)
        return demande

    def assertCode(self, code, demande):
        with self.assertRaises(ContractError) as ctx:
            proposer_identification_langue(demande)
        self.assertEqual(ctx.exception.code, code)


class TestDecision(Base):
    def test_exemple_retenues_et_indetermine(self):
        resultat = proposer_identification_langue(demande_exemple())
        self.assertEqual(resultat["statut"], "proposition_seulement")
        self.assertEqual(resultat["execution"], "aucune")
        self.assertEqual(resultat["confiance"], "declare_non_verifie")
        par_id = {s["segment_id"]: s for s in resultat["segments"]}
        self.assertEqual(par_id["seg_audio_1"]["langue_retenue"], "fr-BE")
        self.assertEqual(par_id["seg_audio_1"]["routage_propose"],
                         "transcription")
        self.assertEqual(par_id["seg_texte_1"]["langue_retenue"], "en")
        self.assertEqual(par_id["seg_texte_1"]["routage_propose"],
                         "traduction")
        # 9/20 < seuil 3/5 : indéterminé honnête, revue humaine.
        self.assertEqual(par_id["seg_audio_2"]["statut"], "indetermine")
        self.assertIsNone(par_id["seg_audio_2"]["langue_retenue"])
        self.assertIn("seuil_non_atteint",
                      par_id["seg_audio_2"]["raisons_indetermination"])
        self.assertEqual(par_id["seg_audio_2"]["routage_propose"],
                         "revue_humaine")
        self.assertEqual(resultat["routage_global_propose"], "revue_humaine")
        self.assertEqual(resultat["totaux"],
                         {"segments": 3, "retenus": 2,
                          "indetermines": 1, "mixtes": 0})

    def test_seuil_et_marge_exactement_atteints(self):
        # 3/5 au seuil, écart 3/5 - 2/5 = 1/5 = marge : retenue.
        demande = self.demande(
            [segment_audio([("fr", 3, 5), ("en", 2, 5)])],
            candidats_exhaustifs=True,
        )
        resultat = proposer_identification_langue(demande)
        self.assertEqual(resultat["segments"][0]["langue_retenue"], "fr")
        self.assertEqual(
            resultat["segments"][0]["ecart_premier_concurrent"],
            {"numerateur": 1, "denominateur": 5},
        )

    def test_marge_insuffisante(self):
        demande = self.demande(
            [segment_audio([("fr", 11, 20), ("en", 9, 20)])],
            seuil_confiance=rationnel(1, 2),
            marge_minimale=rationnel(1, 5),
        )
        segment = proposer_identification_langue(demande)["segments"][0]
        self.assertEqual(segment["statut"], "indetermine")
        self.assertIn("marge_insuffisante",
                      segment["raisons_indetermination"])

    def test_egalite_en_tete_jamais_tranchee_par_tri(self):
        demande = self.demande(
            [segment_audio([("fr", 1, 2), ("en", 1, 2)])],
            seuil_confiance=rationnel(1, 2),
            marge_minimale=rationnel(0, 1),
            candidats_exhaustifs=True,
        )
        segment = proposer_identification_langue(demande)["segments"][0]
        self.assertEqual(segment["statut"], "indetermine")
        self.assertIn("egalite_en_tete",
                      segment["raisons_indetermination"])

    def test_masse_non_declaree_concurrence(self):
        # fr 2/5, en 1/10, masse inconnue 1/2 > fr : pas de retenue
        # malgré seuil 1/3 et marge déclarée confortable.
        demande = self.demande(
            [segment_audio([("fr", 2, 5), ("en", 1, 10)])],
            seuil_confiance=rationnel(1, 3),
            marge_minimale=rationnel(1, 10),
        )
        segment = proposer_identification_langue(demande)["segments"][0]
        self.assertEqual(segment["statut"], "indetermine")
        self.assertEqual(segment["masse_non_declaree"],
                         {"numerateur": 1, "denominateur": 2})
        self.assertIn("masse_non_declaree_concurrente",
                      segment["raisons_indetermination"])

    def test_masse_marge_exactement_satisfaite_retenue(self):
        # Régression critic-loop : fr 3/5 seul, masse 2/5, seuil 3/5,
        # marge 1/5 -> écart exactement égal à la marge, retenue.
        demande = self.demande([segment_audio([("fr", 3, 5)])])
        segment = proposer_identification_langue(demande)["segments"][0]
        self.assertEqual(segment["langue_retenue"], "fr")
        self.assertEqual(segment["raisons_indetermination"], [])

    def test_candidat_unique_probabilite(self):
        demande = self.demande(
            [segment_audio([("fr", 9, 10)])],
        )
        segment = proposer_identification_langue(demande)["segments"][0]
        self.assertEqual(segment["langue_retenue"], "fr")
        self.assertEqual(segment["masse_non_declaree"],
                         {"numerateur": 1, "denominateur": 10})


class TestMixte(Base):
    def _demande_mixte(self, politique):
        # Scores non normalisés : fr 9/10 et en 4/5 tous deux >= 3/5.
        return self.demande(
            [segment_audio([("fr", 9, 10), ("en", 4, 5)])],
            type_scores="scores_non_normalises",
            marge_minimale=rationnel(1, 20),
            politique_mixte=politique,
        )

    def test_signaler_sans_forcer(self):
        segment = proposer_identification_langue(
            self._demande_mixte("signaler_sans_forcer"))["segments"][0]
        self.assertTrue(segment["mixte"])
        self.assertEqual(segment["statut"], "indetermine")
        self.assertIn("mixte_sans_forcer",
                      segment["raisons_indetermination"])
        self.assertEqual(segment["routage_propose"], "revue_humaine")
        self.assertIsNone(segment["masse_non_declaree"])

    def test_retenir_si_marge_satisfaite_explicite(self):
        segment = proposer_identification_langue(
            self._demande_mixte("retenir_si_marge_satisfaite"))["segments"][0]
        self.assertTrue(segment["mixte"])
        self.assertEqual(segment["langue_retenue"], "fr")

    def test_refuser_demande_sans_partiel(self):
        self.assertCode("segment_mixte_refuse",
                        self._demande_mixte("refuser_demande"))


class TestAgregat(Base):
    def test_proportions_par_segment_exactes(self):
        resultat = proposer_identification_langue(demande_exemple())
        categories = resultat["agregat"]["ensemble"]["categories"]
        self.assertEqual(resultat["agregat"]["ensemble"]["total"], 3)
        for categorie in ("fr-BE", "en", "indetermine"):
            self.assertEqual(categories[categorie]["proportion"],
                             {"numerateur": 1, "denominateur": 3})
        somme = sum(
            Fraction(c["proportion"]["numerateur"],
                     c["proportion"]["denominateur"])
            for c in categories.values()
        )
        self.assertEqual(somme, 1)

    def test_agregat_aucun_par_defaut_explicite(self):
        resultat = proposer_identification_langue(
            self.demande(politique_agregat="aucun"))
        self.assertIsNone(resultat["agregat"])

    def test_proportions_ponderees_par_type(self):
        resultat = proposer_identification_langue(
            self.demande(politique_agregat="proportions_ponderees"))
        audio = resultat["agregat"]["par_type_segment"]["audio"]
        # fr-BE 5000 ms retenus, indéterminé 4000 ms : total 9000.
        self.assertEqual(audio["total"], 9000)
        self.assertEqual(audio["categories"]["fr-BE"]["proportion"],
                         {"numerateur": 5, "denominateur": 9})
        self.assertEqual(audio["categories"]["indetermine"]["proportion"],
                         {"numerateur": 4, "denominateur": 9})
        texte = resultat["agregat"]["par_type_segment"]["texte"]
        self.assertEqual(texte["categories"]["en"]["proportion"],
                         {"numerateur": 1, "denominateur": 1})


class TestRefusForme(Base):
    def test_champ_inconnu_et_manquant(self):
        demande = self.demande()
        demande["extra"] = 1
        self.assertCode("champ_inconnu_ou_manquant", demande)
        demande = self.demande()
        del demande["seuil_confiance"]
        self.assertCode("champ_inconnu_ou_manquant", demande)

    def test_identite_et_chemin_nommes(self):
        demande = self.demande()
        demande["segments"][0]["speaker"] = "SPEAKER_00"
        self.assertCode("champ_identite_interdit", demande)
        demande = self.demande()
        demande["path"] = "/tmp/x.wav"
        self.assertCode("champ_chemin_interdit", demande)
        self.assertCode("chemin_ou_url_interdit",
                        self.demande(asset_id="/tmp/x.wav"))
        self.assertCode("chemin_ou_url_interdit",
                        self.demande(asset_id="https://exemple.test/a"))

    def test_flottants_et_booleens_refuses(self):
        self.assertCode("flottant_ambigu_refuse",
                        self.demande(seuil_confiance=0.6))
        self.assertCode("flottant_ambigu_refuse",
                        self.demande(marge_minimale=True))
        demande = self.demande(
            [segment_audio([("fr", 1, 1)])])
        demande["segments"][0]["candidats"][0]["score"] = 0.9
        self.assertCode("flottant_ambigu_refuse", demande)
        demande = self.demande()
        demande["segments"][0]["debut"] = True
        self.assertCode("entier_exact_attendu", demande)
        demande = self.demande()
        demande["segments"][0]["fin"] = 5000.0
        self.assertCode("entier_exact_attendu", demande)

    def test_scores_hors_bornes_et_sommes(self):
        self.assertCode(
            "score_hors_bornes",
            self.demande([segment_audio([("fr", 3, 2)])]))
        self.assertCode(
            "probabilites_somme_incoherente",
            self.demande([segment_audio([("fr", 3, 4), ("en", 1, 2)])]))
        self.assertCode(
            "probabilites_somme_incoherente",
            self.demande([segment_audio([("fr", 1, 2)])],
                         candidats_exhaustifs=True))
        self.assertCode(
            "combinaison_incoherente",
            self.demande(type_scores="scores_non_normalises",
                         candidats_exhaustifs=True))
        self.assertCode("seuil_hors_bornes",
                        self.demande(seuil_confiance=rationnel(0, 1)))
        self.assertCode("marge_hors_bornes",
                        self.demande(marge_minimale=rationnel(1, 1)))

    def test_langues_fermees(self):
        for langue in ("auto", "und", "inconnu"):
            self.assertCode(
                "langue_interdite",
                self.demande([segment_audio([(langue, 1, 1)])]))
        # Aucune normalisation silencieuse, variante non listée refusée.
        for langue in ("FR", "fr_be", "fr-CH", "français", "xx"):
            self.assertCode(
                "langue_hors_liste",
                self.demande([segment_audio([(langue, 1, 1)])]))
        self.assertIn("fr-BE", LANGUES_AUTORISEES)
        self.assertCode("langue_hors_liste",
                        self.demande(langue_attendue="fr-CH"))

    def test_segments_chevauchants_dupliques_hors_bornes(self):
        self.assertCode("segments_chevauchants", self.demande([
            segment_audio([("fr", 1, 1)], 0, 1000, "seg_a"),
            segment_audio([("fr", 1, 1)], 500, 1500, "seg_b"),
        ]))
        self.assertCode("segment_duplique", self.demande([
            segment_audio([("fr", 1, 1)], 0, 1000, "seg_a"),
            segment_audio([("fr", 1, 1)], 1000, 2000, "seg_a"),
        ]))
        self.assertCode("segment_hors_bornes", self.demande(
            [segment_audio([("fr", 1, 1)], 0, 999_999)]))
        self.assertCode("borne_asset_manquante",
                        self.demande(duree_ms=None))
        self.assertCode("bornes_segment_invalides", self.demande(
            [segment_audio([("fr", 1, 1)], 1000, 1000)]))
        self.assertCode("segments_vides", self.demande([]))
        self.assertCode("candidat_duplique", self.demande(
            [segment_audio([("fr", 1, 2), ("fr", 1, 2)])],
            candidats_exhaustifs=True))

    def test_segments_qui_se_touchent_et_types_distincts(self):
        # Adjacence autorisée ; audio et texte ne se chevauchent pas
        # entre types (unités différentes).
        texte = {
            "segment_id": "seg_t", "type_segment": "texte",
            "debut": 0, "fin": 50, "script_declare": "Latn",
            "candidats": [{"langue": "fr", "score": rationnel(9, 10)}],
        }
        resultat = proposer_identification_langue(self.demande([
            segment_audio([("fr", 9, 10)], 0, 1000, "seg_a"),
            segment_audio([("fr", 9, 10)], 1000, 2000, "seg_b"),
            texte,
        ]))
        self.assertEqual(resultat["totaux"]["segments"], 3)
        self.assertEqual(resultat["totaux"]["retenus"], 3)

    def test_modele_epingle(self):
        demande = self.demande()
        demande["modele"]["version"] = "latest"
        self.assertCode("modele_version_non_epinglee", demande)
        demande = self.demande()
        demande["modele"]["sha256"] = "A" * 64
        self.assertCode("modele_sha256_invalide", demande)
        demande = self.demande()
        demande["modele"]["licence_poids"] = "unknown"
        self.assertCode("modele_licence_non_declaree", demande)
        demande = self.demande()
        demande["modele"]["nom"] = "org/modele"
        self.assertCode("chemin_ou_url_interdit", demande)
        # Modèle absent accepté mais signalé, jamais inventé.
        resultat = proposer_identification_langue(self.demande(modele=None))
        self.assertIsNone(resultat["modele"])
        self.assertIn("modele_absent_scores_declares_par_hote",
                      [a["code"] for a in resultat["avertissements"]])

    def test_politiques_fermees(self):
        self.assertCode("politique_mixte_invalide",
                        self.demande(politique_mixte="forcer"))
        self.assertCode("politique_agregat_invalide",
                        self.demande(politique_agregat="moyenne"))
        self.assertCode("script_hors_liste", self.demande(
            [segment_audio([("fr", 1, 1)], script_declare="Latin")]))


class TestAvertissementsEtRoutage(Base):
    def test_script_incompatible_revue_humaine(self):
        demande = self.demande(
            [segment_audio([("fr", 9, 10)], script_declare="Cyrl")])
        resultat = proposer_identification_langue(demande)
        segment = resultat["segments"][0]
        self.assertEqual(segment["langue_retenue"], "fr")
        self.assertEqual(segment["routage_propose"], "revue_humaine")
        self.assertIn("script_incompatible_avec_candidat_principal",
                      [a["code"] for a in resultat["avertissements"]])

    def test_ecart_langue_attendue_et_variantes(self):
        demande = self.demande(
            [segment_audio([("fr", 4, 5), ("fr-BE", 1, 10)])],
            langue_attendue="fr-BE",
        )
        resultat = proposer_identification_langue(demande)
        codes = [a["code"] for a in resultat["avertissements"]]
        self.assertIn("ecart_langue_attendue", codes)
        self.assertIn("variantes_concurrentes_non_fusionnees", codes)
        # fr et fr-BE jamais fusionnés : fr retenu tel quel.
        self.assertEqual(resultat["segments"][0]["langue_retenue"], "fr")

    def test_texte_deja_langue_cible_conserve(self):
        texte = {
            "segment_id": "seg_t", "type_segment": "texte",
            "debut": 0, "fin": 50, "script_declare": "Latn",
            "candidats": [{"langue": "fr-BE", "score": rationnel(9, 10)}],
        }
        resultat = proposer_identification_langue(self.demande([texte]))
        self.assertEqual(resultat["segments"][0]["routage_propose"],
                         "conserver_sans_traduction")
        self.assertEqual(resultat["routage_global_propose"],
                         "conserver_sans_traduction")

    def test_declarations_inutilisees_signalees(self):
        # Audio seul : borne texte et langue cible déclarées mais
        # inutilisées -> avertissements, pas de silence trompeur.
        resultat = proposer_identification_langue(
            self.demande([segment_audio([("fr", 9, 10)])]))
        codes = [a["code"] for a in resultat["avertissements"]]
        self.assertIn("borne_texte_sans_segment_texte", codes)
        self.assertIn("langue_cible_sans_segment_texte", codes)

    def test_avertissements_tronques_avec_total_reel(self):
        segments = [
            segment_audio([("fr", 1, 10)], i * 10, i * 10 + 10,
                          f"seg_{i}")
            for i in range(60)
        ]
        resultat = proposer_identification_langue(
            self.demande(segments, duree_ms=10_000))
        self.assertEqual(len(resultat["avertissements"]),
                         MAX_AVERTISSEMENTS)
        self.assertTrue(resultat["avertissements_tronques"])
        # 60 indéterminés + 60 masses non déclarées + borne texte et
        # langue cible inutilisées (audio seul).
        self.assertEqual(resultat["avertissements_total"], 122)
        # Aucun segment supprimé malgré la troncature des avertissements.
        self.assertEqual(resultat["totaux"]["segments"], 60)


class TestBornesEtPurete(Base):
    def test_bornes_anti_abus(self):
        trop = [
            segment_audio([("fr", 1, 1)], i * 10, i * 10 + 10, f"s{i}")
            for i in range(2001)
        ]
        self.assertCode("segments_trop_nombreux",
                        self.demande(trop, duree_ms=1_000_000))
        candidats = [(langue, 0, 1)
                     for langue in sorted(LANGUES_AUTORISEES)[:17]]
        self.assertCode("candidats_trop_nombreux",
                        self.demande([segment_audio(candidats)]))
        demande = self.demande()
        demande["asset_id"] = "a" * 5000
        self.assertCode("asset_id_invalide", demande)

    def test_payload_trop_grand(self):
        demande = self.demande()
        demande["segments"] = [
            segment_audio([("fr", 1, 1)], i * 10, i * 10 + 10,
                          f"seg_{i:04d}_" + "x" * 50)
            for i in range(2000)
        ]
        demande["duree_ms"] = 1_000_000
        # Gonfle au-delà de 1 Mo via des candidats répétés valides.
        for segment in demande["segments"]:
            segment["candidats"] = [
                {"langue": langue, "score": rationnel(0, 1)}
                for langue in sorted(LANGUES_AUTORISEES)[:16]
            ]
        self.assertCode("payload_trop_grand", demande)

    def test_payload_trop_profond_refuse_nommes(self):
        demande = self.demande()
        racine = []
        courant = racine
        for _ in range(200):
            suivant = []
            courant.append(suivant)
            courant = suivant
        demande["extra"] = racine
        self.assertCode("payload_trop_profond", demande)

    def test_idempotence_non_mutation_json(self):
        demande = demande_exemple()
        avant = copy.deepcopy(demande)
        premier = proposer_identification_langue(demande)
        deuxieme = proposer_identification_langue(demande)
        self.assertEqual(premier, deuxieme)
        self.assertEqual(demande, avant)
        json.dumps(premier)  # sortie JSON-sérialisable, rationnels dict

    def test_aucun_texte_invente_ni_contenu(self):
        resultat = proposer_identification_langue(demande_exemple())
        serialise = json.dumps(resultat)
        for interdit in ("texte_contenu", "transcription_texte",
                         "speaker", "path"):
            self.assertNotIn(interdit, serialise)


if __name__ == "__main__":
    unittest.main()

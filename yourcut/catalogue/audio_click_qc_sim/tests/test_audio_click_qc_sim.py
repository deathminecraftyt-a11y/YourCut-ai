import copy
import unittest

from yourcut.catalogue.audio_click_qc_sim import (
    AudioClickQcError, evaluate_click_qc, validate_report_dict)


def base(events=(), segments=None, duration=60, window=10):
    return {
        "schema_version": 1, "asset_id": "prise_1",
        "duration_s": duration, "window_s": window,
        "segments": segments if segments is not None else
        [{"segment_id": "seg_1", "start_s": 0, "end_s": duration}],
        "events": list(events),
    }


def ev(eid="ev_1", etype="clic", start=1, dur="1/100", amp="1/2"):
    return {"event_id": eid, "type": etype, "start_s": start,
            "duration_s": dur, "amplitude": amp}


class TestCalculs(unittest.TestCase):
    def test_vide_couverture_complete_conforme(self):
        r = evaluate_click_qc(base())
        self.assertEqual(r["verdict"], "conforme")
        self.assertIsNone(r["worst_event"])
        self.assertEqual(r["worst_window"]["density_per_s"], "0")
        self.assertFalse(r["applied"])

    def test_comptes_durees_exactes_par_type(self):
        r = evaluate_click_qc(base([
            ev("a", "clic", 1, "1/100", "1/2"),
            ev("b", "clic", 2, "3/100", "1/4"),
            ev("c", "pop", 3, "1/4", "3/4"),
            ev("d", "coupure", 5, "3/2", 1),
        ]))
        self.assertEqual(r["per_type"]["clic"],
                         {"count": 2, "duration_s": "1/25", "max_amplitude": "1/2"})
        self.assertEqual(r["per_type"]["coupure"]["duration_s"], "3/2")
        self.assertEqual(r["total_event_duration_s"], "179/100")
        self.assertEqual(r["worst_event"]["event_id"], "d")
        self.assertEqual(r["verdict"], "non_conforme")  # amplitude 1 >= 19/20

    def test_densite_pire_fenetre_exacte(self):
        events = [ev(f"e{i}", "clic", i, "1/100", "1/10") for i in range(1, 8)]
        r = evaluate_click_qc(base(events, window=2))
        # Fenêtres [1,3),[2,4)... : 2 débuts chacune, densité 2/2 = 1/s.
        self.assertEqual(r["worst_window"],
                         {"start_s": "1", "event_count": 2, "density_per_s": "1"})
        self.assertEqual(r["verdict"], "a_revoir")  # densité > 1/2

    def test_fenetre_borne_exclue(self):
        # Début exactement à start+window : hors fenêtre.
        r = evaluate_click_qc(base([ev("a", start=0), ev("b", start=10)], window=10))
        self.assertEqual(r["worst_window"]["event_count"], 1)

    def test_couverture_partielle_indetermine_sans_evenement(self):
        r = evaluate_click_qc(base(segments=[
            {"segment_id": "s", "start_s": 0, "end_s": 10}]))
        self.assertEqual(r["coverage_ratio"], "1/6")
        self.assertEqual(r["verdict"], "indetermine")
        self.assertIn("couverture_partielle", r["warnings"])

    def test_couverture_partielle_majoritaire_a_revoir(self):
        r = evaluate_click_qc(base(segments=[
            {"segment_id": "s", "start_s": 0, "end_s": 45}]))
        self.assertEqual(r["verdict"], "a_revoir")

    def test_pire_evenement_egalite_deterministe(self):
        r = evaluate_click_qc(base([
            ev("b", "pop", 5, "1/4", "1/2"),
            ev("a", "clic", 9, "1/100", "1/2"),
        ]))
        self.assertEqual(r["worst_event"]["event_id"], "b")  # durée départage

    def test_propositions_revue_jamais_appliquees(self):
        r = evaluate_click_qc(base([ev()]))
        p = r["review_proposals"][0]
        self.assertEqual(p["action"], "revue_humaine")
        self.assertFalse(p["appliquee"])
        self.assertFalse(p["automatique"])
        self.assertNotIn("reparer", str(r))

    def test_troncatures_signalees(self):
        events = [ev(f"e{i}", "clic", i, "1/100", "9/10") for i in range(60)]
        r = evaluate_click_qc(base(events, duration=120, window=60))
        self.assertEqual(len(r["warnings"]), 20)
        self.assertGreater(r["warnings_total"], 20)
        self.assertTrue(r["warnings_truncated"])
        self.assertEqual(len(r["review_proposals"]), 50)
        self.assertEqual(r["review_proposals_total"], 60)
        self.assertTrue(r["review_proposals_truncated"])

    def test_adjacents_autorises_mais_signales(self):
        r = evaluate_click_qc(base([
            ev("a", "pop", 1, "1/2", "1/10"), ev("b", start="3/2", amp="1/10")]))
        self.assertIn("evenements_adjacents:a:b", r["warnings"])

    def test_couverture_exactement_moitie(self):
        r = evaluate_click_qc(base(segments=[
            {"segment_id": "s", "start_s": 0, "end_s": 30}]))
        self.assertEqual(r["verdict"], "a_revoir")  # pas indéterminé à 1/2

    def test_idempotence_non_mutation_relecture(self):
        payload = base([ev(), ev("b", "coupure", 10, 2, "3/4")])
        snapshot = copy.deepcopy(payload)
        r1, r2 = evaluate_click_qc(payload), evaluate_click_qc(payload)
        self.assertEqual(r1, r2)
        self.assertEqual(payload, snapshot)
        self.assertEqual(validate_report_dict(payload, r1), r1)


class TestRefus(unittest.TestCase):
    def assertCode(self, payload, code):
        with self.assertRaises(AudioClickQcError) as ctx:
            evaluate_click_qc(payload)
        self.assertEqual(ctx.exception.code, code)

    def test_champ_inconnu_et_manquant(self):
        p = base(); p["note"] = "x"
        self.assertCode(p, "champ_inconnu")
        p = base(); del p["window_s"]
        self.assertCode(p, "champ_manquant")
        p = base([ev()]); p["events"][0]["label"] = "x"
        self.assertCode(p, "champ_inconnu")

    def test_correction_auto_et_chemin(self):
        for key in ("auto_fix", "supprimer", "path"):
            p = base(); p[key] = True if key != "path" else "/tmp/x.wav"
            self.assertCode(p, "correction_ou_chemin_interdit")
        p = base(); p["asset_id"] = "../prise.wav"
        self.assertCode(p, "identifiant_invalide_ou_chemin")

    def test_booleen_deguise_et_flottant(self):
        p = base(); p["schema_version"] = True
        self.assertCode(p, "booleen_deguise")
        p = base([ev(amp=0.5)])
        self.assertCode(p, "flottant_ambigu")
        p = base([ev()]); p["events"][0]["amplitude"] = "0.5"
        self.assertCode(p, "rationnel_non_canonique")

    def test_rationnels_non_canoniques(self):
        for bad in ("2/4", "01", "+1", " 1", "1/0", "-0", "1e3", ""):
            self.assertCode(base([ev(start=bad)]),
                            "rationnel_non_reduit" if bad == "2/4"
                            else "rationnel_non_canonique")
        self.assertCode(base([ev(start="9999999999999")]),
                        "rationnel_hors_bornes")

    def test_type_ferme_et_bornes_par_type(self):
        self.assertCode(base([ev(etype="scratch")]), "type_inconnu")
        self.assertCode(base([ev(dur="1/10")]), "valeur_hors_bornes")  # clic > 50 ms
        self.assertCode(base([ev(etype="coupure", dur="1/1000")]),
                        "valeur_hors_bornes")  # coupure < 10 ms
        self.assertCode(base([ev(amp=0)]), "valeur_hors_bornes")
        self.assertCode(base([ev(amp="3/2")]), "valeur_hors_bornes")

    def test_ordre_chevauchement_doublons_hors_duree(self):
        self.assertCode(base([ev("a", start=5), ev("b", start=2)]),
                        "evenements_desordonnes")
        self.assertCode(base([ev("a", "pop", 1, "1/2"), ev("b", start="5/4")]),
                        "evenements_chevauchants")
        self.assertCode(base([ev("a"), ev("a", start=3)]), "evenement_duplique")
        self.assertCode(base([ev("a"), ev("b")]), "evenement_duplique")
        self.assertCode(base([ev(start=60)]), "evenement_hors_duree")
        self.assertCode(base([ev(start=-1)]), "evenement_hors_duree")

    def test_segments(self):
        seg = lambda sid, s, e: {"segment_id": sid, "start_s": s, "end_s": e}
        self.assertCode(base(segments=[]), "segments_hors_bornes")
        self.assertCode(base(segments=[seg("a", 0, 30), seg("b", 20, 60)]),
                        "segments_desordonnes_ou_chevauchants")
        self.assertCode(base(segments=[seg("a", 10, 10)]),
                        "segment_vide_ou_inverse")
        # Événement dans le trou entre segments mesurés.
        self.assertCode(base([ev(start=35)],
                             segments=[seg("a", 0, 30), seg("b", 40, 60)]),
                        "evenement_hors_segment_mesure")
        # Événement à cheval sur la fin d'un segment.
        self.assertCode(base([ev("a", "pop", "119/4", "1/2")],
                             segments=[seg("a", 0, 30), seg("b", 30, 60)]),
                        "evenement_hors_segment_mesure")

    def test_bornes_globales(self):
        self.assertCode(base(window=61), "valeur_hors_bornes")
        self.assertCode(base(duration=5, window=10), "fenetre_superieure_duree")
        self.assertCode(base(duration=0), "valeur_hors_bornes")
        many = [ev(f"e{i}", start=i) for i in range(1001)]
        self.assertCode(base(many, duration=2000), "evenements_hors_bornes")

    def test_rapport_forge_refuse_types_compris(self):
        payload = base([ev(amp="9/10")])  # verdict authentique : a_revoir
        report = evaluate_click_qc(payload)
        self.assertEqual(report["verdict"], "a_revoir")
        for mutate in (
                lambda r: r.update(verdict="conforme"),
                lambda r: r.update(applied=True),
                lambda r: r.update(event_count=1.0),
                lambda r: r.update(applied=0),
                lambda r: r["review_proposals"][0].update(appliquee=True)):
            forged = copy.deepcopy(report)
            mutate(forged)
            with self.assertRaises(AudioClickQcError) as ctx:
                validate_report_dict(payload, forged)
            self.assertEqual(ctx.exception.code,
                             "rapport_non_conforme_au_recalcul")


if __name__ == "__main__":
    unittest.main()

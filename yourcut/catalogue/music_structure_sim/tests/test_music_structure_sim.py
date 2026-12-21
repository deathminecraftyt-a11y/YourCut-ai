"""Tests du contrat structure musicale déclarative IA (logique pure)."""

import copy
import unittest
from fractions import Fraction

from yourcut.catalogue.music_structure_sim import (
    HOST_SCHEMA,
    REQUEST_SCHEMA,
    MusicStructureError,
    propose_music_structure,
)


def section(sid, stype, start, end, energy=(1, 2), confidence=(4, 5)):
    return {
        "section_id": sid, "type": stype, "start": start, "end": end,
        "energy": {"num": energy[0], "den": energy[1]},
        "confidence": {"num": confidence[0], "den": confidence[1]},
    }


def host(sections=None, **overrides):
    base = {
        "schema": HOST_SCHEMA,
        "asset_id": "asset-001",
        "duration": 180,
        "licence": "sous_licence",
        "sections": sections if sections is not None else [
            section("s1", "intro", 0, 12, (1, 5), (9, 10)),
            section("s2", "couplet", 12, 48, (1, 2), (4, 5)),
            section("s3", "refrain", 48, 84, (9, 10), (9, 10)),
            section("s4", "pont", 84, 108, (2, 5), (3, 5)),
            section("s5", "refrain", 108, 156, (9, 10), (9, 10)),
            section("s6", "outro", 156, 180, (1, 4), (4, 5)),
        ],
    }
    base.update(overrides)
    return base


def request(**overrides):
    base = {"schema": REQUEST_SCHEMA, "usage": "montage_court"}
    base.update(overrides)
    return base


def rat(d):
    return Fraction(d["num"], d["den"])


def warning_codes(proposal):
    return [w["code"] for w in proposal["warnings"]]


class TestProposition(unittest.TestCase):
    def test_proposition_seulement_jamais_appliquee(self):
        p = propose_music_structure(host(), request())
        self.assertEqual(p["statut"], "proposition_seulement")
        self.assertFalse(p["applied"])
        self.assertFalse(p["auto_cut"])
        self.assertEqual(p["confiance_statut"], "declare_non_verifie")
        for cand in p["cut_candidates"]["items"]:
            self.assertFalse(cand["applied"])
        blob = str(p).lower()
        self.assertNotIn("delete", blob)
        self.assertNotIn("supprim", blob)

    def test_couverture_complete_et_durees_par_type(self):
        p = propose_music_structure(host(), request())
        self.assertEqual(rat(p["manifest"]["coverage_ratio"]), Fraction(1))
        self.assertEqual(p["manifest"]["gaps"]["total"], 0)
        per_type = {e["type"]: e for e in p["manifest"]["duration_per_type"]}
        self.assertEqual(rat(per_type["refrain"]["total_duration"]),
                         Fraction(84))
        self.assertEqual(per_type["refrain"]["count"], 2)
        self.assertEqual(rat(per_type["intro"]["total_duration"]),
                         Fraction(12))

    def test_trous_signales_tete_milieu_queue(self):
        h = host(sections=[
            section("a", "couplet", 10, 40),
            section("b", "refrain", 50, 90),
        ], duration=100)
        p = propose_music_structure(h, request())
        gaps = p["manifest"]["gaps"]
        self.assertEqual(gaps["total"], 3)
        self.assertEqual(rat(p["manifest"]["covered_duration"]), Fraction(70))
        self.assertEqual(rat(p["manifest"]["coverage_ratio"]),
                         Fraction(7, 10))
        self.assertIn("trous_dans_structure", warning_codes(p))
        self.assertIn("couverture_partielle", warning_codes(p))

    def test_score_frontiere_recalcule_exactement(self):
        # Frontière couplet(12-48, conf 4/5, énergie 1/2) -> refrain
        # (48-84, conf 9/10, énergie 9/10) à t=48 :
        # conf moy 17/20, poids moy (3/5+1)/2=4/5, delta énergie 2/5
        # score = 1/2*17/20 + 3/10*4/5 + 1/5*2/5 = 17/40+6/25+2/25
        expected = Fraction(17, 40) + Fraction(6, 25) + Fraction(2, 25)
        p = propose_music_structure(host(), request())
        cand = [c for c in p["cut_candidates"]["items"]
                if rat(c["time"]) == 48][0]
        self.assertEqual(rat(cand["score"]), expected)
        self.assertEqual(cand["left_section_id"], "s2")
        self.assertEqual(cand["right_section_id"], "s3")
        for c in p["cut_candidates"]["items"]:
            self.assertTrue(Fraction(0) <= rat(c["score"]) <= Fraction(1))

    def test_frontiere_partagee_un_seul_candidat(self):
        p = propose_music_structure(host(), request())
        times = [rat(c["time"]) for c in p["cut_candidates"]["items"]]
        self.assertEqual(sorted(times),
                         [Fraction(t) for t in (12, 48, 84, 108, 156)])
        self.assertEqual(p["cut_candidates"]["total"], 5)

    def test_ecart_minimal_aux_bords(self):
        p = propose_music_structure(host(), request(edge_margin=25))
        times = [rat(c["time"]) for c in p["cut_candidates"]["items"]]
        self.assertNotIn(Fraction(12), times)     # < 25 : exclu
        self.assertNotIn(Fraction(156), times)    # > 180-25=155 : exclu
        self.assertEqual(p["cut_candidates"]["excluded_edge"], 2)
        self.assertIn("candidats_exclus_bords", warning_codes(p))

    def test_candidat_exactement_sur_marge_inclus(self):
        p = propose_music_structure(host(), request(edge_margin=12))
        times = [rat(c["time"]) for c in p["cut_candidates"]["items"]]
        self.assertIn(Fraction(12), times)

    def test_troncature_candidats_avec_totaux(self):
        p = propose_music_structure(host(), request(max_candidates=2))
        cc = p["cut_candidates"]
        self.assertEqual((cc["total"], cc["returned"], cc["truncated"]),
                         (5, 2, 3))
        self.assertIn("candidats_tronques", warning_codes(p))
        ranks = [c["rank"] for c in cc["items"]]
        self.assertEqual(ranks, [1, 2])

    def test_selection_cible_sans_depassement(self):
        p = propose_music_structure(
            host(), request(target_duration=60,
                            preferred_types=["refrain"]))
        sel = p["selection"]
        self.assertLessEqual(rat(sel["selected_total_duration"]),
                             Fraction(60))
        # refrains préférés : s3 (36 s) tient, s5 (48 s) non, puis
        # sections plus petites par énergie décroissante : s2 (36) non,
        # s4 (24) tient -> total 60 exactement.
        ids = [s["section_id"] for s in sel["selected"]]
        self.assertEqual(ids, ["s3", "s4"])  # ordre chronologique
        self.assertEqual(rat(sel["shortfall"]), Fraction(0))
        self.assertIn("sections_non_retenues_cible", warning_codes(p))

    def test_cible_non_atteinte_signalee(self):
        p = propose_music_structure(host(), request(target_duration=50))
        sel = p["selection"]
        self.assertLess(rat(sel["selected_total_duration"]), Fraction(50))
        self.assertEqual(rat(sel["shortfall"]),
                         Fraction(50) - rat(sel["selected_total_duration"]))
        self.assertIn("cible_non_atteinte", warning_codes(p))

    def test_aucune_section_ne_tient(self):
        p = propose_music_structure(host(), request(target_duration=5))
        self.assertEqual(p["selection"]["selected"], [])
        self.assertIn("aucune_section_ne_tient_dans_cible",
                      warning_codes(p))

    def test_cible_superieure_duree_signalee_pas_silencieuse(self):
        p = propose_music_structure(host(), request(target_duration=999))
        self.assertIn("cible_superieure_duree", warning_codes(p))
        self.assertEqual(len(p["selection"]["selected"]), 6)

    def test_usage_fond_energie_basse_d_abord(self):
        p = propose_music_structure(
            host(), request(usage="fond", target_duration=12))
        ids = [s["section_id"] for s in p["selection"]["selected"]]
        self.assertEqual(ids, ["s1"])  # intro, énergie 1/5, 12 s

    def test_types_preferes_absents(self):
        h = host(sections=[section("a", "couplet", 0, 60)], duration=60)
        p = propose_music_structure(h, request(preferred_types=["pont"]))
        self.assertIn("types_preferes_absents", warning_codes(p))

    def test_section_unique_aucun_candidat(self):
        h = host(sections=[section("a", "refrain", 0, 60)], duration=60)
        p = propose_music_structure(h, request())
        self.assertEqual(p["cut_candidates"]["total"], 0)
        self.assertIn("aucun_point_de_coupe_candidat", warning_codes(p))

    def test_licence_inconnue_avertie(self):
        p = propose_music_structure(host(licence="inconnue"), request())
        self.assertIn("licence_inconnue_a_confirmer", warning_codes(p))
        codes = [r["code"] for r in p["review_recommendations"]]
        self.assertIn("resoudre_licence_inconnue", codes)

    def test_confiance_faible_et_section_courte(self):
        h = host(sections=[
            section("a", "intro", 0, {"num": 1, "den": 2},
                    (1, 2), (1, 10)),
            section("b", "refrain", {"num": 1, "den": 2}, 60),
        ], duration=60)
        p = propose_music_structure(h, request())
        self.assertIn("confiance_faible", warning_codes(p))
        self.assertIn("sections_tres_courtes", warning_codes(p))

    def test_tempo_tonalite_declares_echo(self):
        p = propose_music_structure(
            host(tempo_bpm={"num": 245, "den": 2}, key="fa_diese_mineur"),
            request())
        self.assertEqual(rat(p["tempo_bpm"]), Fraction(245, 2))
        self.assertEqual(p["key"], "fa_diese_mineur")

    def test_avertissements_tries_et_revue_bornee(self):
        p = propose_music_structure(host(licence="inconnue"), request())
        codes = warning_codes(p)
        self.assertEqual(codes, sorted(codes))
        self.assertLessEqual(len(p["review_recommendations"]), 8)

    def test_idempotence_et_non_mutation(self):
        h, r = host(), request(target_duration=60,
                               preferred_types=["refrain"])
        h_copy, r_copy = copy.deepcopy(h), copy.deepcopy(r)
        p1 = propose_music_structure(h, r)
        p2 = propose_music_structure(h, r)
        self.assertEqual(p1, p2)
        self.assertEqual(h, h_copy)
        self.assertEqual(r, r_copy)
        p1["manifest"]["sections"].clear()  # muter la sortie...
        p3 = propose_music_structure(h, r)  # ...n'affecte pas l'appel suivant
        self.assertEqual(len(p3["manifest"]["sections"]), 6)

    def test_frontieres_autour_d_un_trou(self):
        # Trou entre 40 et 50 : deux candidats distincts, un seul côté
        # chacun, delta d'énergie nul (pas d'autre côté déclaré).
        h = host(sections=[section("a", "couplet", 0, 40),
                           section("b", "refrain", 50, 90)], duration=90)
        p = propose_music_structure(h, request())
        by_time = {rat(c["time"]): c
                   for c in p["cut_candidates"]["items"]}
        self.assertEqual(by_time[Fraction(40)]["right_section_id"], None)
        self.assertEqual(by_time[Fraction(50)]["left_section_id"], None)
        self.assertEqual(
            rat(by_time[Fraction(40)]["score_components"]["delta_energie"]),
            Fraction(0))
        self.assertEqual(p["cut_candidates"]["boundaries_total"], 2)

    def test_aucun_float_en_sortie(self):
        def walk(obj):
            if isinstance(obj, float):
                self.fail(f"float en sortie : {obj}")
            if isinstance(obj, dict):
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, list):
                for v in obj:
                    walk(v)
        walk(propose_music_structure(host(), request(target_duration=60)))


class TestRefus(unittest.TestCase):
    def assert_refused(self, code, h=None, r=None):
        with self.assertRaises(MusicStructureError) as ctx:
            propose_music_structure(h if h is not None else host(),
                                    r if r is not None else request())
        self.assertEqual(ctx.exception.code, code)

    def test_schema_invalide(self):
        self.assert_refused("bad_host_schema", h=host(schema="autre/9"))
        self.assert_refused("bad_request_schema",
                            r=request(schema="autre/9"))

    def test_champ_inconnu(self):
        self.assert_refused("unknown_field", h=host(bpm_reel=120))
        self.assert_refused("unknown_field", r=request(volume=3))

    def test_coupe_auto_interdite_nommee(self):
        self.assert_refused("auto_cut_forbidden", r=request(auto_cut=True))
        self.assert_refused("auto_cut_forbidden", r=request(apply=True))

    def test_suppression_auto_interdite_nommee(self):
        self.assert_refused("auto_delete_forbidden",
                            r=request(delete_sections=["s1"]))

    def test_identification_interdite_nommee(self):
        self.assert_refused("identification_forbidden",
                            h=host(artist="quelqu'un"))
        self.assert_refused("identification_forbidden",
                            r=request(identify_work=True))

    def test_chemin_interdit_nomme(self):
        self.assert_refused("path_forbidden", h=host(audio_path="/tmp/x.mp3"))
        self.assert_refused("path_forbidden", r=request(path="x.wav"))

    def test_secret_interdit_nomme(self):
        self.assert_refused("secret_forbidden", h=host(token="abc"))

    def test_asset_id_chemin_refuse(self):
        self.assert_refused("invalid_opaque_id",
                            h=host(asset_id="../musique.mp3"))
        self.assert_refused("invalid_opaque_id", h=host(asset_id="a/b"))
        self.assert_refused("invalid_opaque_id", h=host(asset_id=""))

    def test_booleen_deguise(self):
        self.assert_refused("bool_not_number", h=host(duration=True))
        self.assert_refused("max_candidates_not_int",
                            r=request(max_candidates=True))
        bad = host()
        bad["sections"][0]["energy"] = True
        self.assert_refused("bool_not_number", h=bad)

    def test_flottant_ambigu_refuse(self):
        self.assert_refused("float_not_exact", h=host(duration=180.0))
        self.assert_refused("float_not_exact",
                            r=request(target_duration=60.5))

    def test_rationnel_non_canonique(self):
        self.assert_refused("rational_not_canonical",
                            h=host(duration={"num": 360, "den": 2}))
        self.assert_refused("rational_denominator",
                            h=host(duration={"num": 180, "den": -1}))
        self.assert_refused("rational_out_of_bounds",
                            h=host(duration={"num": 10 ** 12, "den": 1}))

    def test_sections_chevauchantes(self):
        h = host(sections=[section("a", "couplet", 0, 60),
                           section("b", "refrain", 50, 90)], duration=90)
        self.assert_refused("sections_overlapping", h=h)

    def test_sections_desordonnees(self):
        h = host(sections=[section("a", "refrain", 60, 90),
                           section("b", "couplet", 0, 60)], duration=90)
        self.assert_refused("sections_unordered", h=h)

    def test_section_inversee_ou_hors_duree(self):
        h = host(sections=[section("a", "couplet", 60, 60)], duration=90)
        self.assert_refused("section_inverted", h=h)
        h = host(sections=[section("a", "couplet", 0, 91)], duration=90)
        self.assert_refused("section_outside_duration", h=h)
        h = host(sections=[section("a", "couplet", -1, 60)], duration=90)
        self.assert_refused("section_outside_duration", h=h)

    def test_doublons(self):
        h = host(sections=[section("a", "couplet", 0, 60),
                           section("a", "refrain", 60, 90)], duration=90)
        self.assert_refused("duplicate_section_id", h=h)
        self.assert_refused("duplicate_preferred_type",
                            r=request(preferred_types=["pont", "pont"]))

    def test_energie_confiance_hors_bornes(self):
        h = host(sections=[section("a", "couplet", 0, 60, (3, 2))],
                 duration=60)
        self.assert_refused("energy_out_of_bounds", h=h)
        h = host(sections=[section("a", "couplet", 0, 60, (1, 2),
                                   (-1, 10))], duration=60)
        self.assert_refused("confidence_out_of_bounds", h=h)

    def test_ensembles_fermes(self):
        h = host(sections=[section("a", "pre_refrain", 0, 60)], duration=60)
        self.assert_refused("unknown_section_type", h=h)
        self.assert_refused("unknown_usage", r=request(usage="remix"))
        self.assert_refused("unknown_licence", h=host(licence="gratuit"))
        self.assert_refused("unknown_key", h=host(key="H_majeur"))
        self.assert_refused("unknown_section_type",
                            r=request(preferred_types=["drop"]))

    def test_licence_requise(self):
        h = host()
        del h["licence"]
        self.assert_refused("missing_field", h=h)

    def test_tempo_hors_bornes(self):
        self.assert_refused("tempo_out_of_bounds", h=host(tempo_bpm=500))
        self.assert_refused("tempo_out_of_bounds", h=host(tempo_bpm=10))

    def test_bornes_anti_abus(self):
        many = [section(f"s{i}", "couplet", i, i + 1) for i in range(65)]
        self.assert_refused("too_many_sections",
                            h=host(sections=many, duration=65))
        self.assert_refused("no_sections", h=host(sections=[]))
        self.assert_refused("max_candidates_out_of_bounds",
                            r=request(max_candidates=33))
        self.assert_refused("max_candidates_out_of_bounds",
                            r=request(max_candidates=0))
        self.assert_refused("duration_out_of_bounds", h=host(duration=20000))

    def test_cible_et_marge_invalides(self):
        self.assert_refused("target_out_of_bounds",
                            r=request(target_duration=0))
        self.assert_refused("edge_margin_negative",
                            r=request(edge_margin=-1))
        self.assert_refused("edge_margin_too_large",
                            r=request(edge_margin=91))

    def test_id_avec_saut_de_ligne_refuse(self):
        # Critic-loop : « $ » regex accepte un \n final, fullmatch non.
        self.assert_refused("invalid_opaque_id", h=host(asset_id="abc\n"))
        self.assert_refused("invalid_opaque_id", h=host(asset_id=" abc"))

    def test_energie_texte_refusee(self):
        bad = host()
        bad["sections"][0]["energy"] = "0.5"
        self.assert_refused("not_a_rational", h=bad)

    def test_types_entree_stricts(self):
        self.assert_refused("not_an_object", h=["pas", "un", "objet"])
        self.assert_refused("sections_not_a_list", h=host(sections="s1"))
        self.assert_refused("preferred_not_a_list",
                            r=request(preferred_types="refrain"))
        bad = host()
        bad["sections"][0]["chemin"] = "x"
        self.assert_refused("unknown_field", h=bad)


if __name__ == "__main__":
    unittest.main()

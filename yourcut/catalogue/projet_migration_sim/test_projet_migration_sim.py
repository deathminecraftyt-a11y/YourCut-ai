"""Tests du prototype pur de migration du projet JSON maître.

Oracles écrits à la main dans ``fixtures.py`` ; hash recalculés ici
indépendamment (hashlib + json) plutôt que crus sur parole.
Aucun disque, aucun format Craft réel.
"""

import copy
import dataclasses
import hashlib
import json
import unittest

from .fixtures import (
    expected_v2_from_v1,
    expected_v3_from_v1,
    expected_v3_from_v2,
    fixture_v1,
    fixture_v1_text,
    fixture_v2,
)
from .sim import (
    CURRENT_VERSION,
    MigrationRefused,
    migrate,
    migrate_text,
    parse_project_json,
    project_hash,
    rollback,
    rollback_text,
    validate_project,
)


def independent_hash(project) -> str:
    canonical = json.dumps(
        project, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def all_ids(project):
    ids = [project["project_id"]]
    for track in project["tracks"]:
        ids.append(track["id"])
        ids.extend(clip["id"] for clip in track["clips"])
    return ids


class MigrationChaineeTest(unittest.TestCase):
    def test_v1_vers_v3_exact_oracle_manuel(self):
        result = migrate(fixture_v1())
        self.assertEqual(result.project, expected_v3_from_v1())
        self.assertEqual(result.steps, ((1, 2), (2, 3)))
        self.assertEqual(result.source_version, 1)
        self.assertEqual(result.target_version, CURRENT_VERSION)

    def test_v1_vers_v2_intermediaire(self):
        result = migrate(fixture_v1(), target_version=2)
        self.assertEqual(result.project, expected_v2_from_v1())
        self.assertEqual(result.steps, ((1, 2),))

    def test_v2_natif_vers_v3_timebase_ntsc(self):
        result = migrate(fixture_v2())
        self.assertEqual(result.project, expected_v3_from_v2())
        self.assertEqual(result.steps, ((2, 3),))
        self.assertEqual(
            result.project["settings"]["timebase"],
            {"num": 30000, "den": 1001},
        )

    def test_ids_stables_et_ordre_preserves(self):
        source = fixture_v1()
        result = migrate(source)
        self.assertEqual(all_ids(result.project), all_ids(source))

    def test_temps_rationnels_preserves_exactement(self):
        result = migrate(fixture_v1())
        clip = result.project["tracks"][0]["clips"][0]
        self.assertEqual(clip["range"]["start"], {"num": 0, "den": 1})
        self.assertEqual(clip["range"]["duration"], {"num": 5, "den": 2})

    def test_entree_jamais_mutee(self):
        source = fixture_v1()
        snapshot = copy.deepcopy(source)
        migrate(source)
        self.assertEqual(source, snapshot)

    def test_deterministe_deux_runs(self):
        a, b = migrate(fixture_v1()), migrate(fixture_v1())
        self.assertEqual(a.project, b.project)
        self.assertEqual(a.hash_before, b.hash_before)
        self.assertEqual(a.hash_after, b.hash_after)

    def test_v3_courant_idempotent(self):
        once = migrate(fixture_v1())
        twice = migrate(once.project)
        self.assertEqual(twice.steps, ())
        self.assertEqual(twice.project, once.project)
        self.assertEqual(twice.hash_before, twice.hash_after)

    def test_inconnu_en_v3_route_extra_puis_idempotent(self):
        project = expected_v3_from_v1()
        project["champ_v4_anticipe"] = {"x": 1}
        project["tracks"][0]["clips"][0]["range"]["poignee"] = 3
        project["settings"]["profil_couleur"] = "rec709"
        once = migrate(project)
        self.assertEqual(
            once.project["extra"]["champ_v4_anticipe"], {"x": 1})
        self.assertEqual(
            once.project["tracks"][0]["clips"][0]["range"]["extra"],
            {"poignee": 3},
        )
        self.assertEqual(
            once.project["settings"]["extra"],
            {"profil_couleur": "rec709"},
        )
        twice = migrate(once.project)
        self.assertEqual(twice.project, once.project)
        self.assertEqual(twice.hash_before, twice.hash_after)

    def test_homonyme_destination_preserve_dans_extra(self):
        # "title" est inconnu en v1 : il part en extra, le renommage
        # name -> title ne l'écrase pas.
        source = fixture_v1()
        source["title"] = "Ancien titre inconnu"
        result = migrate(source)
        self.assertEqual(result.project["title"], "Démo migration")
        self.assertEqual(
            result.project["extra"]["title"], "Ancien titre inconnu")

    def test_extra_vide_preexistant_conserve_sans_extra_invente(self):
        source = fixture_v1()
        source["tracks"][1]["extra"] = {}
        result = migrate(source)
        self.assertEqual(result.project["tracks"][1]["extra"], {})
        # clip-002 n'avait ni inconnu ni extra : aucun extra inventé.
        self.assertNotIn(
            "extra", result.project["tracks"][0]["clips"][1])


class HashEtRollbackTest(unittest.TestCase):
    def test_hash_avant_apres_recalcules_independamment(self):
        source = fixture_v1()
        result = migrate(source)
        self.assertEqual(result.hash_before, independent_hash(source))
        self.assertEqual(
            result.hash_after, independent_hash(expected_v3_from_v1()))
        self.assertNotEqual(result.hash_before, result.hash_after)
        self.assertEqual(project_hash(source), result.hash_before)

    def test_rollback_exact_dict_et_hash(self):
        source = fixture_v1()
        result = migrate(source)
        restored = rollback(result.envelope, current=result.project)
        self.assertEqual(restored, source)
        self.assertEqual(independent_hash(restored), result.hash_before)
        # L'inconnu racine revient à sa place d'origine, pas en extra.
        self.assertIn("champ_inconnu_racine", restored)

    def test_rollback_texte_octet_pour_octet(self):
        text = fixture_v1_text()
        result = migrate_text(text)
        self.assertEqual(result.project["title"], "Texte")
        self.assertEqual(result.project["extra"], {"inconnu": 42})
        restored = rollback_text(result.envelope, current=result.project)
        self.assertEqual(restored, text)
        self.assertEqual(
            result.envelope.original_text_sha256,
            hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )

    def test_rollback_refuse_si_projet_modifie_depuis(self):
        result = migrate(fixture_v1())
        modified = copy.deepcopy(result.project)
        modified["title"] = "Modifié après migration"
        with self.assertRaises(MigrationRefused) as ctx:
            rollback(result.envelope, current=modified)
        self.assertEqual(ctx.exception.code, "rollback_mismatch")

    def test_rollback_refuse_enveloppe_alteree(self):
        result = migrate(fixture_v1())
        tampered = dataclasses.replace(
            result.envelope, original_canonical='{"schema_version":1}')
        with self.assertRaises(MigrationRefused) as ctx:
            rollback(tampered)
        self.assertEqual(ctx.exception.code, "rollback_mismatch")

    def test_rollback_texte_refuse_sans_texte_origine(self):
        result = migrate(fixture_v1())
        with self.assertRaises(MigrationRefused) as ctx:
            rollback_text(result.envelope)
        self.assertEqual(ctx.exception.code, "rollback_mismatch")


class RefusTest(unittest.TestCase):
    def assert_refused(self, code, project, **kwargs):
        with self.assertRaises(MigrationRefused) as ctx:
            migrate(project, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def test_version_future_refusee(self):
        source = fixture_v1()
        source["schema_version"] = CURRENT_VERSION + 1
        self.assert_refused("future_version", source)

    def test_cible_future_refusee(self):
        self.assert_refused(
            "future_version", fixture_v1(),
            target_version=CURRENT_VERSION + 1)

    def test_retrogradation_refusee(self):
        self.assert_refused(
            "downgrade_refused", fixture_v2(), target_version=1)

    def test_versions_invalides(self):
        for bad in (0, -1, True, 2.0, "2", None):
            source = fixture_v1()
            source["schema_version"] = bad
            with self.subTest(bad=bad):
                with self.assertRaises(MigrationRefused):
                    migrate(source)
        source = fixture_v1()
        del source["schema_version"]
        with self.assertRaises(MigrationRefused):
            migrate(source)

    def test_ids_dupliques_toutes_paires(self):
        cases = []
        p = fixture_v1()  # clip = clip d'une autre piste
        p["tracks"][1]["clips"][0]["id"] = "clip-001"
        cases.append(p)
        p = fixture_v1()  # piste = piste
        p["tracks"][1]["id"] = "track-video-1"
        cases.append(p)
        p = fixture_v1()  # clip = projet
        p["tracks"][0]["clips"][0]["id"] = "proj-demo-001"
        cases.append(p)
        p = fixture_v1()  # piste = projet
        p["tracks"][0]["id"] = "proj-demo-001"
        cases.append(p)
        for project in cases:
            with self.subTest(ids=all_ids(project)):
                self.assert_refused("duplicate_id", project)

    def test_meme_asset_reutilise_autorise(self):
        # asset_id/source est une référence : doublon légitime.
        result = migrate(fixture_v1())
        assets = [
            clip["asset_id"]
            for track in result.project["tracks"]
            for clip in track["clips"]
        ]
        self.assertEqual(assets.count("asset-intro"), 2)

    def test_temps_non_rationnels(self):
        bad_times = [
            2.5, 2.0, "5/2", True, None, [5, 2],
            {"num": 5}, {"den": 2},
            {"num": 5, "den": 0}, {"num": 5, "den": -2},
            {"num": -1, "den": 2}, {"num": 2, "den": 4},  # non réduite
            {"num": True, "den": 1}, {"num": 1.0, "den": 1},
            {"num": 1, "den": 1, "extra": {}},  # clé en trop
            {"num": 2 ** 64, "den": 1},  # démesuré
        ]
        for bad in bad_times:
            source = fixture_v1()
            source["tracks"][0]["clips"][0]["duration"] = bad
            with self.subTest(bad=bad):
                self.assert_refused("non_rational_time", source)

    def test_duree_nulle_et_depart_negatif_refuses(self):
        source = fixture_v1()
        source["tracks"][0]["clips"][0]["duration"] = {"num": 0, "den": 1}
        self.assert_refused("non_rational_time", source)
        source = fixture_v1()
        source["tracks"][0]["clips"][0]["start"] = {"num": -1, "den": 2}
        self.assert_refused("non_rational_time", source)

    def test_timebase_non_rationnelle_v2_et_v3(self):
        source = fixture_v2()
        source["timebase"] = 29.97
        self.assert_refused("non_rational_time", source)
        source = expected_v3_from_v1()
        source["settings"]["timebase"] = {"num": 60, "den": 2}
        self.assert_refused("non_rational_time", source)

    def test_collision_extra_valeurs_differentes(self):
        source = fixture_v1()
        source["extra"]["champ_inconnu_racine"] = "autre valeur"
        self.assert_refused("extra_collision", source)

    def test_collision_extra_valeur_identique_stricte_ok(self):
        source = fixture_v1()
        source["inconnu"] = 1
        source["extra"]["inconnu"] = 1
        result = migrate(source)
        self.assertEqual(result.project["extra"]["inconnu"], 1)

    def test_collision_extra_1_contre_true_refusee(self):
        # Égalité stricte JSON : 1 != True, donc collision réelle.
        source = fixture_v1()
        source["inconnu"] = 1
        source["extra"]["inconnu"] = True
        self.assert_refused("extra_collision", source)

    def test_schema_invalide_divers(self):
        cases = []
        p = fixture_v1(); p["fps"] = 0; cases.append(p)
        p = fixture_v1(); p["fps"] = 29.97; cases.append(p)
        p = fixture_v1(); p["fps"] = True; cases.append(p)
        p = fixture_v1(); p["tracks"] = {}; cases.append(p)
        p = fixture_v1(); del p["tracks"][0]["clips"][0]["id"]; cases.append(p)
        p = fixture_v1(); p["tracks"][0]["id"] = ""; cases.append(p)
        p = fixture_v1(); p["tracks"][0]["id"] = " bord "; cases.append(p)
        p = fixture_v1(); p["extra"] = []; cases.append(p)
        p = fixture_v1(); p["project_id"] = 42; cases.append(p)
        for project in cases:
            with self.subTest(project=str(project)[:80]):
                with self.assertRaises(MigrationRefused):
                    migrate(project)

    def test_valeurs_non_json_dans_extra_refusees(self):
        for bad in ({1, 2}, (1, 2), float("nan"), float("inf"),
                    {1: "clé int"}, object()):
            source = fixture_v1()
            source["extra"]["piege"] = bad
            with self.subTest(bad=type(bad).__name__):
                with self.assertRaises(MigrationRefused):
                    migrate(source)

    def test_surrogate_isole_refuse(self):
        source = fixture_v1()
        source["extra"]["piege"] = "\ud800"
        self.assert_refused("invalid_string", source)

    def test_imbrication_excessive_refusee_sans_crash(self):
        nested = current = []
        for _ in range(200):
            child = []
            current.append(child)
            current = child
        source = fixture_v1()
        source["extra"]["profond"] = nested
        self.assert_refused("too_deep", source)

    def test_racine_non_objet_refusee(self):
        for bad in ([], "projet", 42, None):
            with self.subTest(bad=bad):
                with self.assertRaises(MigrationRefused):
                    migrate(bad)


class ParseTexteStrictTest(unittest.TestCase):
    def test_parse_valide(self):
        parsed = parse_project_json(fixture_v1_text())
        self.assertEqual(validate_project(parsed), 1)

    def test_cle_dupliquee_refusee_meme_dans_extra(self):
        text = fixture_v1_text().replace(
            '"inconnu": 42', '"extra": {"a": 1, "a": 2}')
        with self.assertRaises(MigrationRefused) as ctx:
            parse_project_json(text)
        self.assertEqual(ctx.exception.code, "duplicate_key")

    def test_nan_infinity_refuses(self):
        for const in ("NaN", "Infinity", "-Infinity"):
            text = fixture_v1_text().replace('"inconnu": 42',
                                             f'"inconnu": {const}')
            with self.subTest(const=const):
                with self.assertRaises(MigrationRefused):
                    parse_project_json(text)

    def test_json_invalide_refuse(self):
        for text in ("{", "", "pas du json", "[1,2]"):
            with self.subTest(text=text):
                with self.assertRaises(MigrationRefused):
                    parse_project_json(text)

    def test_texte_imbrique_excessif_refuse_sans_crash(self):
        text = "[" * 5000 + "]" * 5000
        with self.assertRaises(MigrationRefused):
            parse_project_json(text)

    def test_cle_hostile_absente_des_messages(self):
        # Une clé inconnue hostile ne doit pas fuiter dans l'erreur
        # (injection de log) lors d'une collision extra.
        source = fixture_v1()
        hostile = "secret\nFAKE-LOG-LINE"
        source[hostile] = 1
        source["extra"][hostile] = 2
        with self.assertRaises(MigrationRefused) as ctx:
            migrate(source)
        self.assertEqual(ctx.exception.code, "extra_collision")
        self.assertNotIn("FAKE-LOG-LINE", str(ctx.exception))

    def test_temps_flottant_dans_texte_refuse(self):
        source = fixture_v1()
        source["tracks"][0]["clips"][0]["duration"] = 2.5
        text = json.dumps(source)
        with self.assertRaises(MigrationRefused) as ctx:
            migrate_text(text)
        self.assertEqual(ctx.exception.code, "non_rational_time")


if __name__ == "__main__":
    unittest.main()

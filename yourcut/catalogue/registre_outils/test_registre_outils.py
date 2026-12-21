"""Tests unittest du prototype de registre canonique (plan §8, fixtures P0)."""
import unittest

from yourcut.catalogue.registre_outils import (
    EXISTING_TOOLS, FROZEN_LEGACY, MAX_TOOLS, P0_FIXTURES,
    fingerprint, jaro_winkler, validate_ai_tool_reference, validate_call,
    validate_registry, validate_tool_name,
)


class TestFormatPlat(unittest.TestCase):
    def test_nom_canonique_nu_et_prefixe(self):
        for name in ("comment_create", "yourcut.comment_create"):
            r = validate_tool_name(name)
            self.assertTrue(r.ok, (name, r.errors))
            self.assertEqual(r.normalized, "comment_create")
            self.assertEqual((r.verb, r.effect), ("create", "write"))

    def test_non_plat(self):
        for name in ("collab.comment_create", "yourcut.collab.comment_create",
                     "publish.youtube"):
            r = validate_tool_name(name)
            self.assertFalse(r.ok, name)
            self.assertIn("not_flat", r.codes, name)

    def test_texte_libre_slash_parametres(self):
        for name in ("marketplace list/install", "publish_create(platform=youtube)",
                     "export mp4", "list/install"):
            self.assertIn("format", validate_tool_name(name).codes, name)

    def test_format_invalide(self):
        for name in ("Comment_Create", "comment-create", "checklist", "scripts",
                     "audio.mp3", "", "  ", None, 42, "yourcut.", "_create"):
            self.assertFalse(validate_tool_name(name).ok, repr(name))

    def test_effets_deduits_du_verbe(self):
        self.assertEqual(validate_tool_name("asset_list").effect, "read")
        self.assertEqual(validate_tool_name("export_preview").effect, "read")
        self.assertEqual(validate_tool_name("render_estimate_time").effect, "read")
        self.assertEqual(validate_tool_name("share_link_revoke").effect, "destructive")
        self.assertEqual(validate_tool_name("publish_cancel").effect, "destructive")


class TestVerbesBannisValeurs(unittest.TestCase):
    def test_verbe_final_liste_fermee(self):
        for name in ("render_estimate", "qa_audit", "asset_inspect",
                     "project_new", "clip_edit", "template_customise",
                     "publish_queue", "job_history"):
            self.assertIn("verb_not_closed", validate_tool_name(name).codes, name)
        for name in ("qa_check", "asset_probe", "project_create", "clip_trim",
                     "history_undo", "job_start", "plugin_install",
                     "project_duplicate", "project_archive_restore",
                     "collab_lock_acquire", "collab_review_decide",
                     "render_estimate_size", "job_priority_set", "keyframe_set"):
            self.assertTrue(validate_tool_name(name).ok, name)

    def test_bannis_manage_plan(self):
        for name in ("archive_manage", "metadata_manage", "export_plan",
                     "library_sync_plan", "job_handle", "render_process",
                     "backup_run", "thing_do"):
            self.assertIn("banned_segment", validate_tool_name(name).codes, name)
        # la simulation sans effet passe par _preview
        self.assertTrue(validate_tool_name("library_sync_preview").ok)

    def test_francais_et_ise(self):
        for name in ("idees_videos", "personnages_list", "projet_create",
                     "qc_montage", "template_customise", "sync_organisation"):
            r = validate_tool_name(name)
            self.assertFalse(r.ok, name)
            self.assertTrue({"french_segment", "banned_abbreviation"} & set(r.codes),
                            (name, r.codes))
        # pas de faux positif sur les mots anglais proches
        self.assertTrue(validate_tool_name("transition_set").ok)
        self.assertTrue(validate_tool_name("noise_reduction_update").ok)

    def test_abreviations(self):
        for name in ("qc_check", "a11y_audit", "media_db_list", "dam_list"):
            self.assertIn("banned_abbreviation",
                          validate_tool_name(name).codes, name)
        self.assertTrue(validate_tool_name("lut_apply").ok)
        self.assertTrue(validate_tool_name("qa_catalog_list").ok)

    def test_suffixes_valeurs(self):
        cases = {"export_mp4": "render_create", "audio_mp3": "render_create",
                 "publish_youtube": "publish_create",
                 "export_h264": "render_create", "delivery_dcp": "qa_file_check",
                 "genre_comedy": "template_apply", "role_admin": "collab_member_update",
                 "captions_srt": "export_interchange"}
        for name, family in cases.items():
            r = validate_tool_name(name)
            self.assertIn("value_as_tool", r.codes, name)
            suggestion = next(i.suggestion for i in r.errors
                              if i.code == "value_as_tool")
            self.assertIn(family, suggestion, name)

    def test_objet_singulier(self):
        for name in ("jobs_list", "projects_create", "comments_list"):
            self.assertIn("plural_object", validate_tool_name(name).codes, name)
        self.assertTrue(validate_tool_name("job_list").ok)
        self.assertTrue(validate_tool_name("captions_generate").ok)  # exception
        self.assertTrue(validate_tool_name("canvas_create").ok)      # exception


class TestQuasiHomonymes(unittest.TestCase):
    def test_empreinte(self):
        self.assertEqual(fingerprint("yourcut.jobs_set_priority"),
                         fingerprint("job_priority_set"))
        self.assertEqual(fingerprint("collab.comment_create"),
                         fingerprint("comment_collab_create"))
        self.assertEqual(fingerprint("qc_check"), fingerprint("qa_check"))
        self.assertNotEqual(fingerprint("qa_check"), fingerprint("qa_file_check"))

    def test_jaro_winkler_valeurs_connues(self):
        self.assertEqual(jaro_winkler("abc", "abc"), 1.0)
        self.assertEqual(jaro_winkler("", "abc"), 0.0)
        self.assertAlmostEqual(jaro_winkler("martha", "marhta"), 0.961, places=3)
        # mesuré : les frères canoniques du plan dépassent 0,90 (voir docstring)
        self.assertGreaterEqual(
            jaro_winkler("render_estimate_size", "render_estimate_time"), 0.90)

    def test_empreinte_egale_erreur(self):
        r = validate_tool_name("job_set_priority", existing=("job_priority_set",))
        self.assertIn("quasi_homonym", r.codes)
        r = validate_tool_name("jobs_priority_set", existing=("job_priority_set",))
        self.assertIn("quasi_homonym", r.codes)

    def test_variante_typo_meme_verbe_erreur(self):
        r = validate_tool_name("projct_create", existing=("project_create",))
        self.assertIn("quasi_homonym", r.codes)

    def test_frere_canonique_avertissement_pas_erreur(self):
        # P0.1 : la scission size/time ne doit pas être rejetée par le §8.3
        r = validate_tool_name("render_estimate_time",
                               existing=("render_estimate_size",))
        self.assertTrue(r.ok, r.errors)
        self.assertIn("quasi_homonym_warning",
                      tuple(i.code for i in r.warnings))
        r = validate_tool_name("render_batch_create", existing=("render_create",))
        self.assertTrue(r.ok, r.errors)

    def test_doublon_exact_et_alias_exempte(self):
        self.assertIn("duplicate_exact", validate_tool_name(
            "comment_create", existing=("comment_create",)).codes)
        r = validate_tool_name("comment_create", existing=("comment_create",),
                               aliases=("comment_create",))
        self.assertNotIn("duplicate_exact", r.codes)


class TestHeritesGeles(unittest.TestCase):
    def test_38_existants_valides(self):
        self.assertEqual(len(EXISTING_TOOLS), 38)
        for name in EXISTING_TOOLS:
            self.assertTrue(validate_tool_name(name).ok, name)

    def test_geles_listes_et_signales(self):
        self.assertTrue(FROZEN_LEGACY <= set(EXISTING_TOOLS))
        for name in ("qa_report", "render_status", "effect_catalog",
                     "timeline_apply_operations", "plan_preview",
                     "export_interchange"):
            r = validate_tool_name(name)
            self.assertTrue(r.ok and r.is_legacy_frozen, name)
            self.assertIn("legacy_frozen", tuple(i.code for i in r.warnings))

    def test_gele_non_reutilisable_en_nouveau(self):
        r = validate_tool_name("qa_report", is_new=True)
        self.assertIn("legacy_frozen_reused", r.codes)


class TestPlafondEtRegistre(unittest.TestCase):
    def _names(self, n):
        # noms distincts non quasi-homonymes (item0_list/item1_list le sont)
        roots = ("alpha bravo charlie delta echo foxtrot golf hotel india "
                 "juliet kilo lima mike november oscar papa quebec romeo "
                 "sierra tango uniform victor whiskey xray yankee zulu").split()
        verbs = "list get check create update".split()
        return [f"{r}_{v}" for r in roots for v in verbs][:n]

    def test_plafond_120(self):
        self.assertEqual(MAX_TOOLS, 120)
        self.assertTrue(validate_registry(self._names(120)).ok)
        r = validate_registry(self._names(121))
        self.assertFalse(r.ok)
        self.assertIn("budget_exceeded", r.codes)
        self.assertEqual(r.tool_count, 121)

    def test_ui_only_et_deprecie_hors_plafond(self):
        entries = self._names(120) + [
            {"name": "presence", "status": "ui_only"},
            {"name": "old_tool_list", "status": "deprecie"}]
        r = validate_registry(entries)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.tool_count, 120)

    def test_registre_existant_38(self):
        entries = [{"name": n, "status": "branche"} for n in EXISTING_TOOLS]
        r = validate_registry(entries)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.tool_count, 38)

    def test_nouvel_outil_exige_justification(self):
        r = validate_registry([{"name": "comment_create", "is_new": True}])
        self.assertIn("missing_justification", r.codes)
        r = validate_registry([{"name": "comment_create", "is_new": True,
                                "justification": "aucun outil commentaire existant"}])
        self.assertTrue(r.ok, r.errors)

    def test_effet_declare_incoherent(self):
        r = validate_registry([{"name": "asset_list", "effect": "write"}])
        self.assertIn("effect_mismatch", r.codes)

    def test_alias_jamais_outil(self):
        entries = [{"name": "render_create", "status": "branche"}]
        r = validate_registry(entries, aliases={"export_mp4": "render_create"})
        self.assertTrue(r.ok, r.errors)
        r = validate_registry(entries, aliases={"render_create": "render_create"})
        self.assertIn("alias_shadow", r.codes)
        r = validate_registry(entries, aliases={"export_mp4": "absent_create"})
        self.assertIn("alias_target_unknown", r.codes)

    def test_entrees_illisibles_sans_crash(self):
        r = validate_registry([None, 42, {"status": "canonique"}])
        self.assertFalse(r.ok)


class TestAppelsEtReferences(unittest.TestCase):
    def test_discriminants_obligatoires(self):
        self.assertIn("missing_discriminant",
                      validate_call("qa_check", {"kind": "checklist"}).codes)
        self.assertTrue(validate_call(
            "qa_check", {"kind": "checklist", "phase": "pre_publish"}).ok)
        self.assertIn("invalid_discriminant", validate_call(
            "collab_review_create", {"target_type": "media"}).codes)
        self.assertIn("missing_discriminant",
                      validate_call("publish_create", {}).codes)
        self.assertTrue(validate_call(
            "publish_create", {"platform": "youtube"}).ok)
        self.assertTrue(validate_call("comment_list", {}).ok)  # aucun discriminant

    def test_ai_tool_reference(self):
        self.assertTrue(validate_ai_tool_reference("ui_only").ok)
        self.assertTrue(validate_ai_tool_reference(
            "comment_create", registry_names=("comment_create",)).ok)
        self.assertTrue(validate_ai_tool_reference(
            "export_mp4", registry_names=("render_create",),
            aliases=("export_mp4",)).ok)  # alias connu : résolu par la matrice
        r = validate_ai_tool_reference("inconnu_create",
                                       registry_names=("comment_create",))
        self.assertIn("unknown_tool", r.codes)
        self.assertFalse(validate_ai_tool_reference("texte libre ici").ok)


class TestFixturesP0(unittest.TestCase):
    def test_huit_p0(self):
        self.assertEqual([f["id"] for f in P0_FIXTURES],
                         [f"P0.{i}" for i in range(1, 9)])

    def test_fixtures(self):
        for fixture in P0_FIXTURES:
            existing = fixture.get("existing", ())
            for name in fixture["accepted"]:
                r = validate_tool_name(name)
                self.assertTrue(r.ok, (fixture["id"], name, r.errors))
            for name, code in fixture["rejected"]:
                r = validate_tool_name(name, existing=existing)
                if code is None:
                    # forme valide mais absorbé sémantiquement : alias §7
                    self.assertTrue(r.ok, (fixture["id"], name, r.errors))
                    self.assertIn(name, fixture["aliases"])
                else:
                    self.assertFalse(r.ok, (fixture["id"], name))
                    self.assertIn(code, r.codes, (fixture["id"], name, r.codes))
            for name, args, code in fixture["calls"]:
                r = validate_call(name, args)
                if code is None:
                    self.assertTrue(r.ok, (fixture["id"], name, r.errors))
                else:
                    self.assertIn(code, r.codes, (fixture["id"], name))


if __name__ == "__main__":
    unittest.main()

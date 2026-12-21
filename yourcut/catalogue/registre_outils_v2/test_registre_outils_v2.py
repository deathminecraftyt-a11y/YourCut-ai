"""Tests du prototype registre v2 (QA qa-plan-corrections-qa-qa-bde §2/§4).

Chaque défaut reproduit avant codage a son test de non-régression :
statut inconnu compté 0, ui_only illisible vert, référence sur registre
vide verte, asset_import sans kind, template_apply(kind=genre) vert et
template_kind rejeté, alias en entrée rejeté plural_object sans
mécanisme tranché.
"""
import unittest
from datetime import date

from yourcut.catalogue.registre_outils_v2 import (
    B_REJECTED_NAMES, B_VALIDATED_NAMES, SCENARIO_CEILINGS,
    mcp_exposed_names, validate_b_names, validate_call_v2,
    validate_reference_v2, validate_registry_v2,
)

TODAY = date(2026, 12, 21)


def entry(name, status="canonique_v2", **over):
    base = {
        "branche": dict(palier="v2", enveloppe="existant",
                        proprietaire="registre", registered=True),
        "canonique_v2": dict(palier="v2", enveloppe="export",
                             proprietaire="E", registered=False,
                             justification="argument insuffisant : effet "
                                           "et scope distincts"),
        "canonique_maturite": dict(palier="maturite", enveloppe="systeme",
                                   proprietaire="E", registered=False,
                                   justification="argument insuffisant"),
        "propose_hors_v2": dict(palier="hors", enveloppe=None,
                                proprietaire="B", registered=False,
                                justification="spéculatif, à prouver",
                                echeance_revue="2027-03-01"),
        "deprecie": dict(palier="hors", enveloppe=None,
                         proprietaire="registre", registered=False,
                         remplacant="qa_check"),
    }[status]
    return {"name": name, "status": status, **base, **over}


def registre_minimal():
    return [entry("render_create", "branche"),
            entry("qa_check"),
            entry("lut_remove", "propose_hors_v2")]


class TestInvariantsStatuts(unittest.TestCase):
    def test_registre_valide_comptages(self):
        r = validate_registry_v2(registre_minimal(), aujourd_hui=TODAY)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.counts["branche"], 1)
        self.assertEqual(r.counts["canonique_v2"], 1)
        self.assertEqual(r.counts["propose_hors_v2"], 1)
        self.assertEqual(r.plafond_count, 2)   # propose hors plafond
        self.assertEqual(r.v2_count, 2)
        self.assertEqual(r.mcp_names, ("render_create",))

    def test_statut_inconnu_rejete_pas_compte_zero(self):
        # Reproduction v1 : 121 entrées statut inconnu, tool_count=0.
        entries = [{"name": f"tool_{i}_list", "status": "invente",
                    "palier": "v2", "enveloppe": "x", "proprietaire": "B",
                    "registered": False}
                   for i in range(121)]
        r = validate_registry_v2(entries, aujourd_hui=TODAY)
        self.assertFalse(r.ok)
        self.assertEqual(r.codes.count("unknown_status"), 121)

    def test_alias_et_ui_only_pas_des_statuts(self):
        for status in ("alias", "ui_only", "canonique"):
            e = entry("color_node_update")
            e["status"] = status
            r = validate_registry_v2([e], aujourd_hui=TODAY)
            self.assertIn("unknown_status", r.codes, status)

    def test_combinaisons_incoherentes(self):
        cas = [
            entry("qa_check", palier="hors"),                    # v2+hors
            entry("qa_check", registered=True),                  # v2+reg
            entry("render_create", "branche", registered=False),
            entry("render_create", "branche", palier="hors"),
            entry("system_encoder_list", "canonique_maturite",
                  palier="v2"),
            entry("lut_remove", "propose_hors_v2", enveloppe="couleur"),
            entry("lut_remove", "propose_hors_v2", registered=True),
            entry("qa_report", "deprecie", enveloppe="qa"),
        ]
        for e in cas:
            r = validate_registry_v2([e, entry("qa_check")],
                                     aujourd_hui=TODAY)
            self.assertFalse(r.ok, e)
            self.assertTrue(any(c.startswith("invariant_")
                                for c in r.codes), (e, r.codes))

    def test_champs_obligatoires_sans_defaut(self):
        for field in ("palier", "enveloppe", "proprietaire", "registered"):
            e = entry("qa_check")
            del e[field]
            r = validate_registry_v2([e], aujourd_hui=TODAY)
            self.assertIn("missing_field", r.codes, field)
        r = validate_registry_v2(["qa_check"], aujourd_hui=TODAY)
        self.assertIn("invalid_entry", r.codes)
        e = entry("qa_check", registered="false")
        self.assertIn("invalid_registered",
                      validate_registry_v2([e], aujourd_hui=TODAY).codes)
        e = entry("qa_check", proprietaire="  ")
        self.assertIn("missing_proprietaire",
                      validate_registry_v2([e], aujourd_hui=TODAY).codes)

    def test_champ_inconnu_et_date_illisible_refuses(self):
        e = entry("lut_remove", "propose_hors_v2")
        e["echeance_revues"] = e.pop("echeance_revue")  # typo
        r = validate_registry_v2([e], aujourd_hui=TODAY)
        self.assertIn("unknown_field", r.codes)
        self.assertIn("missing_echeance_revue", r.codes)
        r = validate_registry_v2([entry("qa_check")],
                                 aujourd_hui="pas-une-date")
        self.assertIn("invalid_aujourd_hui", r.codes)

    def test_deprecie_registered_compte_au_plafond(self):
        entries = [entry("qa_check"),
                   entry("archive_qa_check", "deprecie", registered=True,
                         remplacant="qa_check")]
        r = validate_registry_v2(entries, aujourd_hui=TODAY)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.plafond_count, 2)
        self.assertEqual(r.v2_count, 1)  # deprecie hors cible V2
        self.assertEqual(r.mcp_names, ("archive_qa_check",))
        entries[1]["registered"] = False
        r = validate_registry_v2(entries, aujourd_hui=TODAY)
        self.assertEqual((r.plafond_count, r.mcp_names), (1, ()))

    def test_deprecie_sans_remplacant_valide(self):
        e = entry("old_tool_check", "deprecie", remplacant="absent_check")
        r = validate_registry_v2([e], aujourd_hui=TODAY)
        self.assertIn("remplacant_unknown", r.codes)


class TestExpirationPropose(unittest.TestCase):
    def test_expire_erreur_pas_avertissement(self):
        e = entry("lut_remove", "propose_hors_v2",
                  echeance_revue="2026-12-20")
        r = validate_registry_v2([e], aujourd_hui=TODAY)
        self.assertIn("propose_expired", r.codes)
        self.assertFalse(r.ok)

    def test_echeance_jour_meme_valide(self):
        e = entry("lut_remove", "propose_hors_v2",
                  echeance_revue="2026-12-21")
        self.assertTrue(validate_registry_v2(
            [e], aujourd_hui=TODAY).ok)

    def test_sans_echeance_ou_trop_loin_ou_sans_date(self):
        e = entry("lut_remove", "propose_hors_v2")
        del e["echeance_revue"]
        self.assertIn("missing_echeance_revue", validate_registry_v2(
            [e], aujourd_hui=TODAY).codes)
        e = entry("lut_remove", "propose_hors_v2",
                  echeance_revue="2028-01-01")
        self.assertIn("propose_deadline_too_far", validate_registry_v2(
            [e], aujourd_hui=TODAY).codes)
        e = entry("lut_remove", "propose_hors_v2")
        self.assertIn("expiration_unverifiable",
                      validate_registry_v2([e]).codes)
        e = entry("lut_remove", "propose_hors_v2",
                  echeance_revue="demain")
        self.assertIn("invalid_echeance_revue", validate_registry_v2(
            [e], aujourd_hui=TODAY).codes)


class TestRegistreVideFailClosed(unittest.TestCase):
    def test_vide_absent_illisible(self):
        for entries in ([], None, "registre", 42):
            r = validate_registry_v2(entries, aujourd_hui=TODAY)
            self.assertIn("empty_registry", r.codes, entries)
            self.assertFalse(r.ok)

    def test_reference_sur_registre_vide_refusee_meme_ui_only(self):
        # Reproduction v1 : référence ok sur registre vide.
        for value in ("yourcut.color_skin_probe", "ui_only"):
            r = validate_reference_v2(value, [], aujourd_hui=TODAY)
            self.assertFalse(r.ok, value)
            self.assertIn("registry_invalid", r.codes)


class TestAliasMecanismeUnique(unittest.TestCase):
    ALIASES = [{"alias": "color_nodes_set", "target": "color_node_update"},
               {"alias": "qc_montage", "target": "qa_check",
                "forced_arguments": {"kind": "edit", "phase": "pre_export"}}]

    def entries(self):
        return [entry("color_node_update"), entry("qa_check")]

    def test_alias_table_separee_resout(self):
        r = validate_registry_v2(self.entries(), aliases=self.ALIASES,
                                 aujourd_hui=TODAY)
        self.assertTrue(r.ok, r.errors)
        ref = validate_reference_v2("yourcut.color_nodes_set",
                                    self.entries(), aliases=self.ALIASES,
                                    aujourd_hui=TODAY)
        self.assertTrue(ref.ok, ref.errors)
        self.assertEqual((ref.kind, ref.canonical_name),
                         ("alias", "color_node_update"))
        ref = validate_reference_v2("qc_montage", self.entries(),
                                    aliases=self.ALIASES,
                                    aujourd_hui=TODAY)
        self.assertEqual(ref.arguments,
                         {"kind": "edit", "phase": "pre_export"})

    def test_alias_jamais_mcp_ni_ombre_ni_cible_propose(self):
        self.assertNotIn("color_nodes_set",
                         mcp_exposed_names(self.entries()))
        shadow = [{"alias": "qa_check", "target": "color_node_update"}]
        r = validate_registry_v2(self.entries(), aliases=shadow,
                                 aujourd_hui=TODAY)
        self.assertIn("alias_shadow", r.codes)
        entries = self.entries() + [entry("lut_remove", "propose_hors_v2")]
        vers_propose = [{"alias": "lut_delete", "target": "lut_remove"}]
        r = validate_registry_v2(entries, aliases=vers_propose,
                                 aujourd_hui=TODAY)
        self.assertIn("alias_target_unknown", r.codes)

    def test_reference_deprecie_et_inconnue(self):
        entries = self.entries() + [
            entry("old_qa_check", "deprecie", remplacant="qa_check")]
        ref = validate_reference_v2("old_qa_check", entries,
                                    aujourd_hui=TODAY)
        self.assertIn("deprecated_tool", ref.codes)
        self.assertIn("qa_check", ref.errors[0].suggestion)
        ref = validate_reference_v2("outil_invente_check", entries,
                                    aujourd_hui=TODAY)
        self.assertIn("unknown_tool", ref.codes)
        ref = validate_reference_v2("ui_only", entries,
                                    aujourd_hui=TODAY)
        self.assertTrue(ref.ok)


class TestDiscriminants(unittest.TestCase):
    def test_asset_import_kind_obligatoire_ferme(self):
        # Reproduction v1 : {} et kind=video passaient sans déclaration.
        self.assertIn("missing_discriminant",
                      validate_call_v2("asset_import", {}).codes)
        self.assertTrue(validate_call_v2(
            "asset_import", {"kind": "lut"}).ok)
        self.assertIn("invalid_discriminant", validate_call_v2(
            "asset_import", {"kind": "executable"}).codes)

    def test_template_apply_template_kind(self):
        # Reproduction v1 : kind=genre ok, template_kind rejeté.
        r = validate_call_v2("template_apply", {"kind": "genre"})
        self.assertIn("discriminant_renamed", r.codes)
        self.assertTrue(validate_call_v2(
            "template_apply", {"template_kind": "title"}).ok)
        for suspended in ("genre", "workflow", "broadcast"):
            r = validate_call_v2("template_apply",
                                 {"template_kind": suspended})
            self.assertIn("invalid_discriminant", r.codes, suspended)
        self.assertIn("missing_discriminant",
                      validate_call_v2("template_apply", {}).codes)

    def test_color_denoise_kind_chroma_preserve(self):
        self.assertIn("missing_discriminant",
                      validate_call_v2("color_denoise_update", {}).codes)
        self.assertTrue(validate_call_v2(
            "color_denoise_update", {"kind": "chroma"}).ok)
        self.assertIn("invalid_discriminant", validate_call_v2(
            "color_denoise_update", {"kind": "audio"}).codes)

    def test_discriminants_v1_conserves_et_suggestion_genre(self):
        self.assertIn("missing_discriminant",
                      validate_call_v2("qa_check", {"kind": "edit"}).codes)
        self.assertTrue(validate_call_v2(
            "qa_check", {"kind": "edit", "phase": "pre_export"}).ok)
        r = validate_call_v2("template_comedy_apply", {})
        self.assertFalse(r.ok)
        suggestions = " ".join(e.suggestion for e in r.errors)
        self.assertIn("propose_hors_v2", suggestions)
        self.assertNotIn("template_apply(kind=genre", suggestions)


class TestNomsB(unittest.TestCase):
    def test_noms_b_valides_effets(self):
        results = validate_b_names()
        for name, effect in B_VALIDATED_NAMES.items():
            self.assertTrue(results[name].ok, (name, results[name].errors))
            self.assertEqual(results[name].effect, effect, name)

    def test_anciens_noms_b_rejetes(self):
        results = validate_b_names()
        for name in B_REJECTED_NAMES:
            self.assertFalse(results[name].ok, name)


class TestScenariosPlafond(unittest.TestCase):
    def _entries(self, n_v2):
        # Noms distincts non quasi-homonymes, générés et filtrés par
        # les propres règles v1 (empreinte + Jaro-Winkler même verbe).
        import itertools
        from yourcut.catalogue.registre_outils.validation import (
            fingerprint, jaro_winkler)
        words = ("alpha bravo charlie delta echo foxtrot golf hotel "
                 "india juliet kilo lima mike november oscar papa "
                 "quebec romeo sierra tango uniform victor whiskey "
                 "xray yankee zulu amber birch cedar dune ember flint "
                 "granite harbor ivory jasper kelp lagoon marble nectar "
                 "onyx pearl quartz ridge solar tundra umber velvet "
                 "willow xenon yellow zephyr").split()
        verbs = ["check", "list", "get", "create", "update", "probe",
                 "preview", "export"]
        names = []
        for i, (a, b) in enumerate(itertools.product(words, words)):
            if a == b:
                continue
            name = f"{a}_{b}_{verbs[i % len(verbs)]}"
            if all(fingerprint(name) != fingerprint(m) and not (
                    jaro_winkler(name, m) >= 0.90
                    and name.rsplit("_", 1)[1] == m.rsplit("_", 1)[1])
                    for m in names):
                names.append(name)
            if len(names) >= n_v2:
                break
        self.assertEqual(len(names), n_v2)
        return [entry(name) for name in names]

    def test_rapport_trois_scenarios_sans_choix(self):
        r = validate_registry_v2(self._entries(71), aujourd_hui=TODAY)
        self.assertTrue(r.ok, r.errors[:3])  # aucun scénario imposé
        self.assertEqual(tuple(r.scenario_report), SCENARIO_CEILINGS)
        self.assertFalse(r.scenario_report[70]["within"])
        self.assertEqual(r.scenario_report[70]["headroom"], -1)
        self.assertTrue(r.scenario_report[72]["within"])
        self.assertTrue(r.scenario_report[82]["within"])

    def test_scenario_explicite_contraignant(self):
        entries = self._entries(71)
        r = validate_registry_v2(entries, aujourd_hui=TODAY, scenario=70)
        self.assertIn("budget_scenario_exceeded", r.codes)
        r = validate_registry_v2(entries, aujourd_hui=TODAY, scenario=72)
        self.assertTrue(r.ok, r.errors[:3])
        r = validate_registry_v2(entries, aujourd_hui=TODAY, scenario=85)
        self.assertIn("unknown_scenario", r.codes)

    def test_plafond_dur_120_toujours(self):
        r = validate_registry_v2(self._entries(121), aujourd_hui=TODAY)
        self.assertIn("budget_exceeded", r.codes)
        self.assertEqual(r.plafond_count, 121)


if __name__ == "__main__":
    unittest.main()

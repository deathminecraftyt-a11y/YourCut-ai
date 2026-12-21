"""Tests du parser de décisions copiable — logique pure, aucun I/O."""
import unittest

from yourcut.catalogue.decision_gate_sim import (
    evaluate_gate, format_copiable, parse_decision_reply,
)

COMPLETE_A = "P0-1 A, P0-7 A, P0-9 A, G-oui"


def codes(result):
    return [e.code for e in result.errors]


class ValidReplies(unittest.TestCase):
    def test_complete_recommendations(self):
        r = parse_decision_reply(COMPLETE_A)
        self.assertEqual(r.status, "complete")
        self.assertEqual(r.choices, {"P0-1": "A", "P0-7": "A",
                                     "P0-9": "A", "G": "oui"})
        self.assertEqual(r.missing, ())
        self.assertEqual(r.errors, ())

    def test_complete_mixed_b_and_g_non(self):
        r = parse_decision_reply("P0-1 B, P0-7 A, P0-9 B, G-non")
        self.assertEqual(r.status, "complete")
        self.assertEqual(r.choices["G"], "non")

    def test_order_in_reply_is_free_but_output_canonical(self):
        r = parse_decision_reply("G-oui, P0-9 B, P0-1 A, P0-7 A")
        self.assertEqual([d.decision_id for d in r.decisions],
                         ["P0-1", "P0-7", "P0-9", "G"])

    def test_separators_case_and_code_fence(self):
        r = parse_decision_reply(
            "```\np0-1=a; P0-7: b\nP0–9 A, g oui\n```")
        self.assertEqual(r.status, "complete")
        self.assertEqual(r.choices["P0-7"], "B")

    def test_partial_never_invents_missing(self):
        r = parse_decision_reply("P0-1 A")
        self.assertEqual(r.status, "partial")
        self.assertEqual(r.choices, {"P0-1": "A"})
        self.assertEqual(r.missing, ("P0-7", "P0-9", "G"))

    def test_freeze_plus_explicit_deferral(self):
        r = parse_decision_reply("G-oui, décisions plus tard")
        self.assertEqual(r.status, "deferred")
        self.assertEqual(r.choices, {"G": "oui"})
        self.assertEqual(r.deferred, ("P0-1", "P0-7", "P0-9"))
        self.assertEqual(r.missing, ())

    def test_identical_duplicate_tolerated_with_warning(self):
        r = parse_decision_reply("P0-1 A, P0-1 A, G-oui")
        self.assertEqual(r.status, "partial")
        self.assertEqual(r.choices["P0-1"], "A")
        self.assertTrue(any(w.startswith("duplicate_identical:P0-1")
                            for w in r.warnings))

    def test_roundtrip_complete(self):
        r = parse_decision_reply("P0-1 B, P0-7 A, P0-9 B, G-non")
        again = parse_decision_reply(format_copiable(r))
        self.assertEqual(again.choices, r.choices)
        self.assertEqual(again.status, "complete")

    def test_deferral_alone_leaves_g_missing_not_invented(self):
        r = parse_decision_reply("décisions plus tard")
        self.assertEqual(r.status, "partial")
        self.assertEqual(r.deferred, ("P0-1", "P0-7", "P0-9"))
        self.assertEqual(r.missing, ("G",))

    def test_input_hash_stable_and_distinct(self):
        a = parse_decision_reply(COMPLETE_A)
        b = parse_decision_reply(COMPLETE_A)
        c = parse_decision_reply("P0-1 B, P0-7 A, P0-9 A, G-oui")
        self.assertEqual(a.input_sha256, b.input_sha256)
        self.assertNotEqual(a.input_sha256, c.input_sha256)


class RefusedReplies(unittest.TestCase):
    def assert_refused(self, text, code):
        r = parse_decision_reply(text)
        self.assertEqual(r.status, "refused", text)
        self.assertIn(code, codes(r), text)
        # Fail-closed : aucune décision partielle exposée.
        self.assertEqual(r.decisions, ())
        return r

    def test_global_yes_scope_ambiguous(self):
        for text in ("oui aux A", "tout en A", "A partout",
                     "oui pour tout", "je valide tout"):
            self.assert_refused(text, "ambiguous_scope")

    def test_global_yes_even_with_explicit_tokens(self):
        self.assert_refused("oui aux A, G-oui", "ambiguous_scope")

    def test_bare_yes(self):
        for text in ("oui", "ok", "d'accord", "vas-y"):
            self.assert_refused(text, "ambiguous_bare_yes")

    def test_placeholder(self):
        self.assert_refused("P0-1 _, P0-7 _, P0-9 _, G-oui",
                            "placeholder_not_filled")

    def test_contradictory_duplicate_refuses_whole_reply(self):
        self.assert_refused(
            "P0-1 A, P0-1 B, P0-7 A, P0-9 A, G-oui",
            "contradictory_decision")

    def test_out_of_scope_decisions_not_ignored(self):
        self.assert_refused("P0-1 A, P0-2 A, G-oui", "unknown_decision")
        self.assert_refused("P1-9 A, G-oui", "unknown_decision")

    def test_p0_10_is_not_p0_1(self):
        self.assert_refused("P0-10 A, G-oui", "unknown_decision")

    def test_g_lot_is_not_freeze_decision(self):
        self.assert_refused("G1 oui, P0-1 A", "unknown_decision")

    def test_unknown_option_letter(self):
        self.assert_refused("P0-1 C, G-oui", "malformed_decision")

    def test_missing_option_letter(self):
        self.assert_refused("P0-1, P0-7 A, G-oui", "malformed_decision")

    def test_bare_g(self):
        self.assert_refused("P0-1 A, G", "malformed_decision")

    def test_question_alternative_conditional_uncertainty_negation(self):
        self.assert_refused("P0-1 A ?", "ambiguous_question")
        self.assert_refused("P0-1 A ou B, G-oui", "ambiguous_alternative")
        self.assert_refused("P0-1 A si le scan passe, G-oui",
                            "ambiguous_conditional")
        self.assert_refused("peut-être P0-1 A, G-oui",
                            "ambiguous_uncertainty")
        self.assert_refused("pas P0-1 A, G-oui", "ambiguous_negation")

    def test_silent_alternatives_refused(self):
        # Passe critique : ces formes ne doivent pas être lues « A ».
        self.assert_refused("P0-1 A/B, G-oui", "ambiguous_alternative")
        self.assert_refused("P0-1 A et B, G-oui", "ambiguous_alternative")
        self.assert_refused("non G-oui, P0-1 A", "ambiguous_negation")

    def test_lowercase_a_verb_is_not_a_choice(self):
        self.assert_refused("P0-1 a été décidé, G-oui",
                            "malformed_decision")
        # …mais une minuscule après séparateur explicite est un choix.
        r = parse_decision_reply("p0-1=a, G-oui")
        self.assertEqual(r.choices.get("P0-1"), "A")

    def test_gel_word_alone_invents_nothing(self):
        self.assert_refused("gel oui", "no_decision_found")

    def test_g_non_is_not_a_free_negation(self):
        r = parse_decision_reply("P0-1 A, P0-7 A, P0-9 A, G-non")
        self.assertEqual(r.status, "complete")

    def test_deferral_plus_p_choice_contradictory(self):
        self.assert_refused("P0-1 A, décisions plus tard, G-oui",
                            "contradictory_deferral")

    def test_empty_too_long_and_no_decision(self):
        self.assert_refused("", "empty_input")
        self.assert_refused("   \n ", "empty_input")
        self.assert_refused("x" * 4001, "input_too_long")
        self.assert_refused("bonjour, merci", "no_decision_found")

    def test_non_string_raises(self):
        for bad in (None, 42, ["P0-1 A"]):
            with self.assertRaises(TypeError):
                parse_decision_reply(bad)


class GateEvaluation(unittest.TestCase):
    def test_complete_under_freeze_still_not_execution(self):
        gate = evaluate_gate(parse_decision_reply(COMPLETE_A))
        self.assertTrue(gate.decisions_complete)
        self.assertIs(gate.freeze_active, True)
        self.assertFalse(gate.execution_authorized)
        self.assertEqual(gate.replan_required, ())
        self.assertTrue(any("ordre explicite" in b
                            for b in gate.blockers))

    def test_b_choices_require_replan(self):
        gate = evaluate_gate(parse_decision_reply(
            "P0-1 B, P0-7 A, P0-9 B, G-oui"))
        self.assertEqual(gate.replan_required, ("P0-1", "P0-9"))

    def test_g_non_requires_clarification(self):
        gate = evaluate_gate(parse_decision_reply(
            "P0-1 A, P0-7 A, P0-9 A, G-non"))
        self.assertIs(gate.freeze_active, False)
        self.assertTrue(any("G-non" in b for b in gate.blockers))
        self.assertFalse(gate.execution_authorized)

    def test_missing_and_deferred_are_blockers_in_order(self):
        gate = evaluate_gate(parse_decision_reply(
            "G-oui, décisions plus tard"))
        self.assertFalse(gate.decisions_complete)
        self.assertIs(gate.freeze_active, True)
        self.assertEqual(len(gate.blockers), 3)

    def test_p0_9_without_p0_7_recorded_not_applicable(self):
        r = parse_decision_reply("P0-9 A, G-oui")
        self.assertEqual(r.choices["P0-9"], "A")  # enregistré tel quel
        gate = evaluate_gate(r)
        self.assertTrue(any("non applicable avant P0-7" in b
                            for b in gate.blockers))

    def test_refused_reply_gate(self):
        gate = evaluate_gate(parse_decision_reply("oui aux A"))
        self.assertFalse(gate.decisions_complete)
        self.assertIsNone(gate.freeze_active)
        self.assertFalse(gate.execution_authorized)

    def test_format_partial_marks_underscore_and_reparse_refused(self):
        r = parse_decision_reply("P0-1 A, G-oui")
        line = format_copiable(r)
        self.assertEqual(line, "P0-1 A, P0-7 _, P0-9 _, G-oui")
        self.assertEqual(parse_decision_reply(line).status, "refused")


if __name__ == "__main__":
    unittest.main()

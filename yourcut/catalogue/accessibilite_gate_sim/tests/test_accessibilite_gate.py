"""Tests de la garde accessibilité simulée (positifs + négatifs par règle)."""
import math
import unittest

from yourcut.catalogue.accessibilite_gate_sim import (
    Animation, Screen, UIElement, broken_screen, contrast_ratio, evaluate,
    quantum_editor_screen,
)
from yourcut.catalogue.accessibilite_gate_sim.gate import MAX_ELEMENTS


def button(element_id="btn", label="Action", **overrides):
    fields = dict(role="button", label=label, focusable=True,
                  width_px=48, height_px=48,
                  foreground="#FFFFFF", background="#1D4ED8")
    fields.update(overrides)
    return UIElement(element_id, **fields)


def screen_of(*elements):
    return Screen("test", tuple(elements))


class TestFixtures(unittest.TestCase):
    def test_quantum_editor_passes(self):
        report = evaluate(quantum_editor_screen())
        self.assertTrue(report.passed, report.violations)
        self.assertEqual(report.violations, ())
        self.assertEqual(report.focus_order, (
            "btn-lecture", "btn-couper", "btn-annuler",
            "curseur-volume", "onglet-video"))
        self.assertGreaterEqual(report.min_contrast_ratio, 4.5)
        self.assertEqual(report.min_touch_px, 44.0)

    def test_broken_screen_fails_with_each_family(self):
        report = evaluate(broken_screen())
        self.assertFalse(report.passed)
        self.assertEqual(set(report.codes()), {
            "ICON_WITHOUT_NAME", "TOUCH_TARGET_TOO_SMALL",
            "DUPLICATE_LABEL", "CONTRAST_AA_FAIL",
            "REDUCED_MOTION_IGNORED", "FOCUS_TRAP_CYCLE",
        })

    def test_deterministic_report(self):
        first, second = evaluate(broken_screen()), evaluate(broken_screen())
        self.assertEqual(first, second)
        keys = [(f.code, f.element_id or "") for f in first.violations]
        self.assertEqual(keys, sorted(keys))


class TestContrast(unittest.TestCase):
    def test_known_ratios(self):
        self.assertAlmostEqual(contrast_ratio("#000000", "#FFFFFF"), 21.0, places=6)
        self.assertAlmostEqual(contrast_ratio("#FFFFFF", "#FFFFFF"), 1.0, places=6)
        # Bornes AA connues : #767676 passe (4,54), #777777 échoue (4,48).
        self.assertGreaterEqual(contrast_ratio("#767676", "#FFFFFF"), 4.5)
        self.assertLess(contrast_ratio("#777777", "#FFFFFF"), 4.5)
        self.assertAlmostEqual(contrast_ratio("#000", "#FFF"), 21.0, places=6)
        # Symétrie.
        self.assertAlmostEqual(contrast_ratio("#1D4ED8", "#FFFFFF"),
                               contrast_ratio("#FFFFFF", "#1D4ED8"), places=9)

    def test_alpha_and_garbage_refused(self):
        for bad in ("#1D4ED880", "red", "#12345", "", "1D4ED8"):
            with self.assertRaises(ValueError):
                contrast_ratio(bad, "#FFFFFF")

    def test_large_text_threshold(self):
        grey = dict(foreground="#777777", background="#FFFFFF")
        normal = evaluate(screen_of(button(**grey)))
        self.assertIn("CONTRAST_AA_FAIL", normal.codes())
        large = evaluate(screen_of(button(font_size_pt=18, **grey)))
        self.assertTrue(large.passed, large.violations)
        bold14 = evaluate(screen_of(button(font_size_pt=14, bold=True, **grey)))
        self.assertTrue(bold14.passed, bold14.violations)
        plain14 = evaluate(screen_of(button(font_size_pt=14, **grey)))
        self.assertIn("CONTRAST_AA_FAIL", plain14.codes())

    def test_disabled_exempt_from_contrast(self):
        # WCAG 1.4.3 : les composants inactifs sont exemptés.
        report = evaluate(screen_of(button(
            disabled=True, foreground="#9CA3AF", background="#FFFFFF")))
        self.assertTrue(report.passed, report.violations)

    def test_undeclared_colors_fail_closed(self):
        report = evaluate(screen_of(button(foreground=None, background=None)))
        self.assertIn("CONTRAST_UNDECLARED", report.codes())
        half = evaluate(screen_of(button(background=None)))
        self.assertIn("CONTRAST_UNDECLARED", half.codes())


class TestLabelsAndIcons(unittest.TestCase):
    def test_missing_and_blank_labels(self):
        for label in (None, "", "   "):
            report = evaluate(screen_of(button(label=label)))
            self.assertIn("MISSING_LABEL", report.codes())

    def test_icon_without_name_dedicated_code(self):
        report = evaluate(screen_of(button(label=None, icon_only=True)))
        self.assertEqual(report.codes(), ("ICON_WITHOUT_NAME",))

    def test_duplicate_labels_normalised(self):
        report = evaluate(screen_of(
            button("a", "Exporter"), button("b", "  EXPORTER\t")))
        self.assertIn("DUPLICATE_LABEL", report.codes())
        self.assertFalse(report.passed)

    def test_generic_label_is_warning_only(self):
        report = evaluate(screen_of(button(label="Bouton")))
        self.assertTrue(report.passed)
        self.assertEqual([w.code for w in report.warnings], ["GENERIC_LABEL"])

    def test_hidden_interactive_ignored_for_labels(self):
        report = evaluate(screen_of(
            button("a", "Visible"),
            button("b", None, visible=False, focusable=False)))
        self.assertTrue(report.passed, report.violations)


class TestTouchTargets(unittest.TestCase):
    def test_boundary_44(self):
        self.assertTrue(evaluate(screen_of(
            button(width_px=44, height_px=44))).passed)
        for w, h in ((43.9, 48), (48, 43), (0, 48)):
            report = evaluate(screen_of(button(width_px=w, height_px=h)))
            self.assertIn("TOUCH_TARGET_TOO_SMALL", report.codes())

    def test_undeclared_size_fail_closed(self):
        report = evaluate(screen_of(button(width_px=None)))
        self.assertIn("TOUCH_TARGET_UNDECLARED", report.codes())


class TestReducedMotion(unittest.TestCase):
    def test_animation_without_variant_refused(self):
        report = evaluate(screen_of(button(
            animations=(Animation("glissement", 300),))))
        self.assertIn("REDUCED_MOTION_IGNORED", report.codes())

    def test_variant_and_zero_duration_pass(self):
        report = evaluate(screen_of(button(animations=(
            Animation("glissement", 300, respects_reduced_motion=True),
            Animation("instant", 0)))))
        self.assertTrue(report.passed, report.violations)

    def test_infinite_non_essential_refused_essential_warned(self):
        bad = evaluate(screen_of(button(
            animations=(Animation("pulsation", 900, iterations=None),))))
        self.assertIn("REDUCED_MOTION_IGNORED", bad.codes())
        spinner = evaluate(screen_of(button(animations=(
            Animation("spinner", 800, essential=True, iterations=None),))))
        self.assertTrue(spinner.passed)
        self.assertEqual([w.code for w in spinner.warnings],
                         ["ESSENTIAL_INFINITE_ANIMATION"])


class TestFocusOrder(unittest.TestCase):
    def test_sequential_order_and_positive_tab_index(self):
        report = evaluate(screen_of(
            button("a", "A"), button("b", "B", tab_index=2),
            button("c", "C", tab_index=1)))
        self.assertEqual(report.focus_order, ("c", "b", "a"))
        self.assertEqual([w.code for w in report.warnings],
                         ["POSITIVE_TAB_INDEX", "POSITIVE_TAB_INDEX"])

    def test_focus_trap_cycle(self):
        report = evaluate(screen_of(
            button("a", "A", focus_next="b"),
            button("b", "B", focus_next="a"),
            button("c", "C")))
        self.assertIn("FOCUS_TRAP_CYCLE", report.codes())
        self.assertFalse(report.passed)

    def test_full_cycle_is_also_a_trap(self):
        # Boucler sur tout l'écran sans jamais en sortir = piège.
        report = evaluate(screen_of(
            button("a", "A"), button("b", "B", focus_next="a")))
        self.assertIn("FOCUS_TRAP_CYCLE", report.codes())

    def test_explicit_skip_makes_unreachable(self):
        report = evaluate(screen_of(
            button("a", "A", focus_next="c"),
            button("b", "B"), button("c", "C")))
        self.assertIn("UNREACHABLE_BY_KEYBOARD", report.codes())
        unreachable = [f.element_id for f in report.violations
                       if f.code == "UNREACHABLE_BY_KEYBOARD"]
        self.assertEqual(unreachable, ["b"])

    def test_focus_next_invalid_target(self):
        for target in ("fantome", "cache"):
            elements = [button("a", "A", focus_next=target)]
            if target == "cache":
                elements.append(button("cache", "Caché", visible=False,
                                       focusable=False))
            report = evaluate(screen_of(*elements))
            self.assertIn("FOCUS_NEXT_INVALID", report.codes())

    def test_modal_trap_without_escape(self):
        modal = UIElement("modale", "dialog", label="Exporter",
                          traps_focus=True, has_escape=False)
        report = evaluate(screen_of(button(), modal))
        self.assertIn("FOCUS_TRAP_MODAL", report.codes())
        ok = UIElement("modale", "dialog", label="Exporter",
                       traps_focus=True, has_escape=True)
        self.assertTrue(evaluate(screen_of(button(), ok)).passed)

    def test_not_focusable_and_focusable_hidden(self):
        report = evaluate(screen_of(button(focusable=False)))
        self.assertIn("NOT_FOCUSABLE", report.codes())
        hidden = evaluate(screen_of(
            button("a", "A"),
            UIElement("h", "text", label="secret", focusable=True,
                      visible=False)))
        self.assertIn("FOCUSABLE_HIDDEN", hidden.codes())

    def test_tab_index_minus_one_needs_roving(self):
        report = evaluate(screen_of(
            button("a", "A"), button("b", "B", tab_index=-1)))
        self.assertIn("UNREACHABLE_BY_KEYBOARD", report.codes())

    def test_roving_group_must_have_exactly_one_tabbable(self):
        none_tabbable = evaluate(screen_of(
            button("a", "A", tab_index=-1, roving_group="g"),
            button("b", "B", tab_index=-1, roving_group="g")))
        self.assertIn("ROVING_GROUP_INVALID", none_tabbable.codes())
        two_tabbable = evaluate(screen_of(
            button("a", "A", tab_index=0, roving_group="g"),
            button("b", "B", tab_index=0, roving_group="g")))
        self.assertIn("ROVING_GROUP_INVALID", two_tabbable.codes())

    def test_disabled_excluded_from_tab_order(self):
        report = evaluate(screen_of(
            button("a", "A"), button("b", "B", disabled=True),
            button("c", "C")))
        self.assertTrue(report.passed, report.violations)
        self.assertEqual(report.focus_order, ("a", "c"))


class TestStructuralRefusals(unittest.TestCase):
    def test_duplicate_ids_and_empty_screen(self):
        report = evaluate(screen_of(button("a", "A"), button("a", "B")))
        self.assertIn("DUPLICATE_ID", report.codes())
        self.assertIn("EMPTY_SCREEN", evaluate(Screen("vide", ())).codes())

    def test_malformed_model_raises(self):
        with self.assertRaises(ValueError):
            button(width_px=-1)
        with self.assertRaises(ValueError):
            button(width_px=math.nan)
        with self.assertRaises(ValueError):
            button(height_px=math.inf)
        with self.assertRaises(TypeError):
            button(width_px=True)
        with self.assertRaises(ValueError):
            UIElement("x", "role-inconnu")
        with self.assertRaises(ValueError):
            button(foreground="#1D4ED8FF")
        with self.assertRaises(ValueError):
            button(tab_index=-2)
        with self.assertRaises(ValueError):
            Animation("x", -5)
        with self.assertRaises(ValueError):
            Animation("x", 100, iterations=0)
        with self.assertRaises(TypeError):
            evaluate("pas un écran")

    def test_oversized_screen_refused(self):
        elements = tuple(button(f"b{i}", f"Action {i}")
                         for i in range(MAX_ELEMENTS + 1))
        with self.assertRaises(ValueError):
            Screen("trop-grand", elements)


if __name__ == "__main__":
    unittest.main()

import unittest
from .automation_recipes import RecipeError, expand_batch, validate_recipe


class TestRecipes(unittest.TestCase):
    def test_order_and_approval(self):
        steps = validate_recipe({"steps": [
            {"step_id": "render", "tool": "yourcut.render_create",
             "params": {"project_id": "p1", "preset_id": "youtube-1080p"},
             "depends_on": ["import"]},
            {"step_id": "import", "tool": "yourcut.asset_import",
             "params": {"asset_id": "a1"}},
            {"step_id": "list", "tool": "yourcut.project_list", "params": {}},
        ]})
        self.assertEqual([s.step_id for s in steps], ["import", "list", "render"])
        self.assertEqual(steps[1].approval, "none_read")
        self.assertEqual(steps[2].approval, "approval_request_id")

    def test_rejects_free_script_and_paths(self):
        for bad in [
            {"steps": [{"step_id": "x", "tool": "yourcut.command_run", "params": {}}]},
            {"steps": [{"step_id": "x", "tool": "yourcut.shell_run", "params": {}}]},
            {"steps": [{"step_id": "x", "tool": "yourcut.asset_import",
                        "params": {"path": "/etc/passwd"}}]},
            {"steps": [{"step_id": "x", "tool": "yourcut.asset_import",
                        "params": {"asset_id": "https://evil.example/a.mp4"}}]},
            {"steps": [{"step_id": "x", "tool": "yourcut.render_create",
                        "params": {"command": "rm -rf /"}}]},
        ]:
            with self.assertRaises(RecipeError):
                validate_recipe(bad)

    def test_cycle_and_unknown_dep(self):
        with self.assertRaises(RecipeError):
            validate_recipe({"steps": [
                {"step_id": "a", "tool": "yourcut.project_list", "depends_on": ["b"]},
                {"step_id": "b", "tool": "yourcut.project_list", "depends_on": ["a"]}]})
        with self.assertRaises(RecipeError):
            validate_recipe({"steps": [
                {"step_id": "a", "tool": "yourcut.project_list", "depends_on": ["zz"]}]})

    def test_expand_batch(self):
        r = expand_batch("subtitles", ["a1", "a2"], "fr-shorts")
        self.assertEqual(len(r["steps"]), 3)
        self.assertEqual(r["steps"][-1]["tool"], "yourcut.qa_report")
        with self.assertRaises(RecipeError):
            expand_batch("render", ["/tmp/x.mp4"], "youtube-1080p")
        with self.assertRaises(RecipeError):
            expand_batch("nope", ["a1"], "p")


if __name__ == "__main__":
    unittest.main()

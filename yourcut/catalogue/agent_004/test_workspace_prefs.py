"""Tests agent 004 (ids 27-35) — lancer : python3 -m unittest discover -s yourcut/catalogue/agent_004"""
import unittest

from .workspace_prefs import (
    ProjectLock, WorkspaceError, backup_manifest_hash, find_shortcut_conflicts,
    plan_backup, project_info_summary, resolve_preferences, validate_profile,
    validate_shortcut_bindings,
)

SHA = "a" * 64


class Shortcuts(unittest.TestCase):
    def test_normalize_and_conflict(self):
        out = validate_shortcut_bindings(
            [{"command_id": "clip_split", "chord": "Shift+Ctrl+S", "scope": "timeline"}])
        self.assertEqual(out[0]["chord"], "ctrl+shift+s")
        conflicts = find_shortcut_conflicts([
            {"command_id": "clip_split", "chord": "ctrl+s"},
            {"command_id": "project_save", "chord": "Ctrl+S"},
            {"command_id": "clip_trim", "chord": "ctrl+s", "scope": "timeline"}])
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["command_ids"], ["clip_split", "project_save"])

    def test_invalid(self):
        for chord in ("", "ctrl+ctrl+s", "hyper+s", "ctrl+"):
            with self.assertRaises(WorkspaceError):
                validate_shortcut_bindings([{"command_id": "clip_split", "chord": chord}])


class Preferences(unittest.TestCase):
    def test_precedence_project_over_profile_over_global(self):
        merged = resolve_preferences(
            {"ui.theme": "dark", "timeline.snapping": True},
            {"ui.theme": "light", "audio.ducking_db": -10},
            {"ui.theme": "royal"})
        self.assertEqual(merged["ui.theme"], "royal")
        self.assertTrue(merged["timeline.snapping"])
        self.assertEqual(merged["audio.ducking_db"], -10)

    def test_unknown_secret_and_bool_trap_refused(self):
        for bad in ({"unknown.key": 1}, {"api_key": "x"},
                    {"autosave.interval_minutes": True}, {"ui.theme": 3}):
            with self.assertRaises(WorkspaceError):
                resolve_preferences(bad)

    def test_profile(self):
        p = validate_profile({"profile_id": "profil_montage", "name": " Montage ",
                              "preferences": {"ui.language": "fr"},
                              "shortcuts": [{"command_id": "clip_split", "chord": "b"}]})
        self.assertEqual(p["name"], "Montage")


class Backup(unittest.TestCase):
    def test_local_ready_external_and_cloud_blocked(self):
        entries = [{"asset_id": "asset_001", "sha256": SHA, "size_bytes": 10}]
        local = plan_backup("projet_demo", "local", entries)
        self.assertTrue(local["ready"])
        self.assertEqual(local["manifest_hash"], backup_manifest_hash(local))
        ext = plan_backup("projet_demo", "external", entries)
        self.assertEqual(ext["blockers"], ["approval_required"])
        cloud = plan_backup("projet_demo", "cloud", entries, approved=True)
        self.assertEqual(cloud["blockers"], ["cloud_account_required"])
        cloud_ok = plan_backup("projet_demo", "cloud", entries, approved=True,
                               cloud_account_connected=True)
        self.assertTrue(cloud_ok["ready"])

    def test_path_and_bad_hash_refused(self):
        with self.assertRaises(WorkspaceError):
            plan_backup("projet_demo", "local",
                        [{"asset_id": "../etc/passwd", "sha256": SHA, "size_bytes": 1}])
        with self.assertRaises(WorkspaceError):
            plan_backup("projet_demo", "local",
                        [{"asset_id": "asset_001", "sha256": "xyz", "size_bytes": 1}])


class LockAndInfo(unittest.TestCase):
    def test_lock_lifecycle(self):
        lock = ProjectLock("projet_demo")
        lock.acquire("user_nlox", "exclusive", now=100.0, ttl_seconds=60)
        self.assertTrue(lock.write_allowed("user_nlox", 110.0))
        self.assertFalse(lock.write_allowed("agent_ia", 110.0))
        with self.assertRaises(WorkspaceError):
            lock.acquire("agent_ia", "read_only", now=110.0, ttl_seconds=60)
        self.assertTrue(lock.write_allowed("agent_ia", 161.0))  # expire
        lock.acquire("agent_ia", "read_only", now=161.0, ttl_seconds=60)
        self.assertFalse(lock.write_allowed("agent_ia", 162.0))  # read_only: personne n'ecrit
        lock.release("agent_ia", 163.0)
        self.assertFalse(lock.status(163.0)["locked"])

    def test_info_summary_strips_secrets(self):
        info = project_info_summary({
            "project_id": "projet_demo", "name": "Demo", "revision": 3,
            "settings": {"language": "fr", "api_token": "NE_PAS_SORTIR"},
            "assets": [1, 2], "timelines": [1]})
        self.assertEqual(info["counts"]["assets"], 2)
        self.assertNotIn("api_token", info["settings"])


if __name__ == "__main__":
    unittest.main()

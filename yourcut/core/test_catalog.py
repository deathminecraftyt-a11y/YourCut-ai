"""Tests catalogue/allowlist tâche 26 (t15-a génération, t15-b niveau 0).

Fixture « 748-like » réduite : commandes représentatives issues des docs
t15 (ids réels cités) + remplissage synthétique jusqu'à 748, la taille
mesurée du registre FilmCraft v0.21.1. Aucun binaire Craft requis.
Lancer : python3 -m unittest yourcut.core.test_catalog -v
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from yourcut.core.catalog import (
    CallRefused, Catalog, CatalogError, Classification, build_allowlist,
    generate_catalog, is_dangerous_param, main, niveau0_reason,
    parse_params_doc,
)

# (id, params_doc, journal) — journal None = absent du JSON CLI FilmCraft.
REPRESENTATIVE = [
    # Lecture / écriture métier classables.
    ("markers.list", '{"sequenceId":str?}', False),
    ("markers.get", '{"markerId":str}', False),
    ("markers.search", '{"query":str}', None),
    ("markers.delete", '{"markerId":str}', True),
    ("timeline.addClip",
     '{"clipId":str,"trackId":str,"start":time}', True),
    ("timeline.delete", '{"clipIds":array}', True),
    ("timeline.state", "{}", False),
    ("captions.add", '{"text":str,"start":time}', True),
    ("captions.export", '{"path":str,"format":"srt|vtt"?}', True),
    ("captions.delete", '{"captionIds":array,"all":bool?}', True),
    ("mixer.setGain", '{"trackId":str,"gainDb":f64}', True),
    ("history.undo", "{}", True),
    ("quantum.newThing", '{"clipId":str}', True),  # futur upstream
    # Niveau 1 : seulement via outil sémantique gardé.
    ("file.exportMedia", '{"path":str,"preset":str?}', True),
    ("export.quick", '{"path":str}', True),
    ("edit.rippleDelete",
     '{"clipIds":array,"all":bool?,"force":bool?}', True),
    ("file.newProject",
     '{"name":str,"width":u32=1920,"mix":"Stereo|Mono|5.1|Adaptive"?}',
     True),
    # Niveau 0 : jamais exposé (t15-b).
    ("command_run", '{"id":str}', None),
    ("command_batch", '{"commands":array}', None),
    ("engine.execute", '{"id":str}', None),
    ("ui_click", '{"x":u32,"y":u32}', None),
    ("ui.set", '{"control":str,"value":str}', None),
    ("ui.screenshot", '{"path":str}', None),
    ("script.importText", '{"text":str}', True),
    ("script.pasteText", '{"text":str}', True),
    ("prefs.set", '{"key":str,"value":str}', True),
    ("prefs.get", '{"key":str}', False),
    ("shortcuts.import", '{"path":str}', True),
    ("shortcuts.list", "{}", False),
    ("history.clear", "{}", True),
    ("history.deleteRedoable", "{}", True),
    ("file.open", '{"path":str}', True),
    ("file.saveAs", '{"path":str}', True),
    ("file.revert", "{}", True),
    ("file.reveal", '{"path":str}', False),
    ("file.closeAllProjects", "{}", True),
    ("captions.import", '{"path":str}', True),
    ("lut.import", '{"path":str}', True),
    ("media.makeOffline", '{"itemIds":array,"deleteFiles":bool?}', True),
    ("media.replaceFootage", '{"itemId":str,"path":str}', True),
    ("mediaCache.clean", '{"all":bool?}', True),
    ("sequence.deleteRenderFiles", "{}", True),
    ("transcript.downloadModel", '{"model":str}', True),
    ("tts.downloadVoices", "{}", True),
    ("app.quit", "{}", True),
    ("plugin.load", '{"path":str}', True),
    ("future.publishVideo", '{"title":str}', True),
    ("future.shareLink", "{}", False),
]

RULES = {
    "exact": {
        "markers.list": "read",
        "timeline.addClip": "write",
        "mixer.setGain": "write",
        "file.exportMedia": "write",   # chemin libre -> rétrogradé garde
        "export.quick": "write",       # alias : même rétrogradation
        "edit.rippleDelete": "garde",
        "file.newProject": "garde",
        # Tentatives de déblocage niveau 0 : doivent échouer.
        "script.importText": "write",
        "ui_click": "read",
        "file.open": "read",
        "media.makeOffline": "write",
        "command_run": "write",
    },
    "prefixes": {
        "captions.": "write",
        "timeline.": "write",
        "markers.": "read",
    },
}

NIVEAU0_IDS = [cid for cid, _, _ in REPRESENTATIVE
               if cid.split(".")[0] in (
                   "command_run", "command_batch", "engine", "ui_click",
                   "ui", "script", "prefs", "shortcuts", "plugin",
                   "future")
               or cid in (
                   "history.clear", "history.deleteRedoable", "file.open",
                   "file.saveAs", "file.revert", "file.reveal",
                   "file.closeAllProjects", "captions.import", "lut.import",
                   "media.makeOffline", "media.replaceFootage",
                   "mediaCache.clean", "sequence.deleteRenderFiles",
                   "transcript.downloadModel", "tts.downloadVoices",
                   "app.quit")]


def fixture_748():
    """Registre synthétique de 748 commandes, forme du JSON CLI réel."""
    commands = [{
        "id": cid, "label": cid, "menu": "Test", "shortcut": None,
        "defaultShortcut": None, "shortcuts": [], "params": params,
        "enabled": True, "journal": journal,
    } for cid, params, journal in REPRESENTATIVE]
    for i in range(748 - len(commands)):
        commands.append({
            "id": f"filler.cmd{i:04d}", "label": f"Filler {i}",
            "menu": "Filler", "shortcut": None, "defaultShortcut": None,
            "shortcuts": [], "params": "{}", "enabled": i % 2 == 0,
        })
    return commands


def make_catalog():
    return generate_catalog({"filmcraft": fixture_748()}, RULES)


def make_allowlist(catalog=None):
    return build_allowlist(catalog or make_catalog(), [
        {"engine": "filmcraft", "id": "markers.list", "mode": "read",
         "allowed_params": ["sequenceId"]},
        {"engine": "filmcraft", "id": "timeline.addClip", "mode": "write",
         "tool": "yourcut.timeline_edit",
         "allowed_params": ["clipId", "trackId", "start"]},
        {"engine": "filmcraft", "id": "mixer.setGain",
         "allowed_params": ["trackId", "gainDb"]},
        {"engine": "filmcraft", "id": "captions.export", "mode": "garde",
         "tool": "yourcut.export_interchange",
         "allowed_params": ["format"]},
        {"engine": "filmcraft", "id": "edit.rippleDelete", "mode": "garde",
         "allowed_params": ["clipIds"]},
        {"engine": "filmcraft", "id": "file.newProject", "mode": "garde",
         "allowed_params": ["name", "width", "mix"]},
    ])


class GenerationTests(unittest.TestCase):
    def test_fixture_748_unique_sorted_deterministic(self):
        catalog = make_catalog()
        self.assertEqual(len(catalog), 748)
        keys = [(c.engine, c.id) for c in catalog]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(len(set(keys)), 748)
        shuffled = list(reversed(fixture_748()))
        again = generate_catalog({"filmcraft": shuffled}, RULES)
        self.assertEqual(catalog.sha256, again.sha256)
        self.assertEqual(catalog.counts()["total"], 748)

    def test_enabled_and_personal_shortcuts_never_frozen(self):
        payload = fixture_748()
        baseline = generate_catalog({"filmcraft": payload}, RULES)
        mutated = copy.deepcopy(payload)
        for entry in mutated:
            entry["enabled"] = not entry["enabled"]
            entry["shortcuts"] = ["Ctrl+Alt+Z"]
        self.assertEqual(
            baseline.sha256,
            generate_catalog({"filmcraft": mutated}, RULES).sha256)

    def test_payload_shapes_and_second_engine(self):
        catalog = generate_catalog({
            "filmcraft": json.dumps({"commands": fixture_748()[:3]}),
            "effectcraft": [{
                "id": "markers.list",  # même id, autre moteur : OK
                "params": {"type": "object",
                           "properties": {"compId": {"type": "string"}},
                           "required": ["compId"]},
                "journal": False,
            }],
        }, RULES)
        self.assertEqual(len(catalog), 4)
        self.assertIsNotNone(catalog.get("effectcraft", "markers.list"))

    def test_duplicate_id_and_malformed_payload_refused(self):
        dup = fixture_748()[:2] + [fixture_748()[0]]
        with self.assertRaises(CatalogError):
            generate_catalog({"filmcraft": dup}, RULES)
        with self.assertRaises(CatalogError):
            generate_catalog({"filmcraft": "{pas du json"}, RULES)
        with self.assertRaises(CatalogError):
            generate_catalog({"filmcraft": [{"label": "sans id"}]}, RULES)
        with self.assertRaises(CatalogError):
            generate_catalog({"filmcraft": [
                {"id": "x.y", "params": '{"a":???}'}]}, RULES)

    def test_diff_signals_upstream_additions_closed(self):
        before = make_catalog()
        payload = fixture_748() + [{
            "id": "brand.newDanger", "params": '{"path":str}',
            "journal": True, "enabled": True,
        }, {
            "id": "script.newTrick", "params": "{}", "journal": True,
            "enabled": True,
        }]
        after = generate_catalog({"filmcraft": payload}, RULES)
        diff = before.diff(after)
        self.assertEqual(diff["added"], [
            "filmcraft:brand.newDanger", "filmcraft:script.newTrick"])
        # Nouvelle commande upstream : fermée par défaut, script interdit.
        self.assertEqual(
            after.require("filmcraft", "brand.newDanger").classification,
            Classification.INTERNE)
        self.assertEqual(
            after.require("filmcraft", "script.newTrick").classification,
            Classification.INTERDIT)

    def test_tampered_catalog_reclosed_on_load(self):
        data = make_catalog().to_dict()
        for entry in data["commands"]:
            if entry["id"] == "script.importText":
                entry["classification"] = "read"
        reloaded = Catalog.from_dict(data)
        self.assertEqual(
            reloaded.require("filmcraft", "script.importText")
            .classification, Classification.INTERDIT)
        # Toute autre retouche casse le hash déclaré : rechargement refusé.
        data = make_catalog().to_dict()
        for entry in data["commands"]:
            if entry["id"] == "quantum.newThing":
                entry["classification"] = "write"
        with self.assertRaises(CatalogError):
            Catalog.from_dict(data)
        # Aller-retour intact : hash stable.
        intact = make_catalog()
        self.assertEqual(Catalog.from_dict(intact.to_dict()).sha256,
                         intact.sha256)


class ParamsDocTests(unittest.TestCase):
    def test_filmcraft_doc_string(self):
        specs = parse_params_doc(
            '{"name":str,"width":u32=1920,'
            '"mix":"Stereo|Mono|5.1|Adaptive"?,"clipId":str?}')
        by_name = {s.name: s for s in specs}
        self.assertTrue(by_name["name"].required)
        self.assertEqual(by_name["width"].default, 1920)
        self.assertFalse(by_name["mix"].required)
        self.assertEqual(by_name["mix"].choices,
                         ("Stereo", "Mono", "5.1", "Adaptive"))
        self.assertFalse(by_name["clipId"].required)
        self.assertEqual(parse_params_doc("{}"), ())
        self.assertEqual(parse_params_doc(None), ())

    def test_unparsable_doc_is_generation_error(self):
        for bad in ('{"a"}', '{"a":str,"a":str}', '{"a":???}'):
            with self.assertRaises(CatalogError, msg=bad):
                parse_params_doc(bad)

    def test_dangerous_param_names(self):
        for name in ("path", "paths", "outputPath", "template_path",
                     "folder", "force", "deleteFiles", "all", "overwrite",
                     "selection", "url"):
            self.assertTrue(is_dangerous_param(name), name)
        for name in ("clipId", "trackId", "text", "gainDb", "format"):
            self.assertFalse(is_dangerous_param(name), name)


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.catalog = make_catalog()

    def cls(self, cid):
        return self.catalog.require("filmcraft", cid).classification

    def test_default_closed(self):
        self.assertEqual(self.cls("quantum.newThing"),
                         Classification.INTERNE)
        self.assertEqual(self.cls("history.undo"), Classification.INTERNE)
        self.assertEqual(self.cls("filler.cmd0001"),
                         Classification.INTERNE)

    def test_read_write_by_rules(self):
        self.assertEqual(self.cls("markers.list"), Classification.READ)
        self.assertEqual(self.cls("markers.get"), Classification.READ)
        self.assertEqual(self.cls("timeline.addClip"),
                         Classification.WRITE)
        self.assertEqual(self.cls("timeline.delete"),
                         Classification.WRITE)
        self.assertEqual(self.cls("captions.add"), Classification.WRITE)

    def test_journal_contradictions_close(self):
        # read par préfixe sans journal=false prouvé.
        self.assertEqual(self.cls("markers.search"),
                         Classification.INTERNE)
        # read par préfixe contredit par journal=true.
        self.assertEqual(self.cls("markers.delete"),
                         Classification.INTERNE)
        # write par préfixe contredit par journal=false.
        self.assertEqual(self.cls("timeline.state"),
                         Classification.INTERNE)

    def test_free_path_downgrades_to_garde(self):
        self.assertEqual(self.cls("captions.export"),
                         Classification.GARDE)
        self.assertEqual(self.cls("file.exportMedia"),
                         Classification.GARDE)
        # Alias de la même écriture : même traitement, pas de contournement.
        self.assertEqual(self.cls("export.quick"), Classification.GARDE)
        self.assertEqual(self.cls("captions.delete"),
                         Classification.GARDE)  # paramètre all

    def test_niveau0_never_unlocked_by_rules(self):
        self.assertGreaterEqual(len(NIVEAU0_IDS), 25)
        for cid in NIVEAU0_IDS:
            with self.subTest(cid=cid):
                self.assertEqual(self.cls(cid), Classification.INTERDIT)
                self.assertIsNotNone(niveau0_reason(cid))

    def test_niveau0_aliases_and_case(self):
        for cid in ("UI.Click", "ui-drag", "Script_ImportText",
                    "file.DownloadThing", "media.uploadClip",
                    "engine.execute", "command-run"):
            with self.subTest(cid=cid):
                self.assertIsNotNone(niveau0_reason(cid))
        self.assertIsNone(niveau0_reason("timeline.addClip"))
        # Bus audio « send » : pas un envoi réseau.
        self.assertIsNone(niveau0_reason("mixer.sendLevel"))
        self.assertIsNotNone(niveau0_reason("file.sendToCloud"))


class AllowlistTests(unittest.TestCase):
    def setUp(self):
        self.catalog = make_catalog()
        self.allowlist = make_allowlist(self.catalog)

    def test_happy_paths_and_schema(self):
        self.assertEqual(
            self.allowlist.validate_call(
                "filmcraft", "markers.list", {"sequenceId": "seq1"}),
            {"sequenceId": "seq1"})
        self.assertEqual(
            self.allowlist.validate_call(
                "filmcraft", "timeline.addClip",
                {"clipId": "c1", "trackId": "v1", "start": 1.5},
                tool="yourcut.timeline_edit"),
            {"clipId": "c1", "trackId": "v1", "start": 1.5})
        entry = [e for e in self.allowlist.to_dict()["entries"]
                 if e["id"] == "captions.export"][0]
        schema = entry["params_schema"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["properties"]), {"format"})

    def test_hors_allowlist_refused_default_closed(self):
        for cid in ("quantum.newThing", "history.undo", "timeline.delete",
                    "inconnue.totalement"):
            with self.subTest(cid=cid):
                with self.assertRaises(CallRefused):
                    self.allowlist.validate_call("filmcraft", cid, {})

    def test_niveau0_refused_at_build_and_call(self):
        for cid in NIVEAU0_IDS:
            with self.subTest(cid=cid):
                with self.assertRaises(CatalogError):
                    build_allowlist(self.catalog, [{
                        "engine": "filmcraft", "id": cid,
                        "allowed_params": []}])
                with self.assertRaises(CallRefused):
                    self.allowlist.validate_call("filmcraft", cid, {})

    def test_wildcard_prefix_unknown_and_internal_refused(self):
        bad_specs = [
            {"engine": "filmcraft", "id": "timeline.*",
             "allowed_params": []},
            {"engine": "filmcraft", "id": "timeline.",
             "allowed_params": []},
            {"engine": "filmcraft", "id": "timeline.absente",
             "allowed_params": []},
            {"engine": "filmcraft", "id": "quantum.newThing",
             "allowed_params": ["clipId"]},          # interne
            {"engine": "filmcraft", "id": "markers.list", "mode": "write",
             "allowed_params": ["sequenceId"]},       # read en mode write
            {"engine": "filmcraft", "id": "timeline.addClip",
             "mode": "read",
             "allowed_params": ["clipId", "trackId", "start"]},
            {"engine": "filmcraft", "id": "captions.export",
             "mode": "write", "allowed_params": ["format"]},  # garde only
        ]
        for spec in bad_specs:
            with self.subTest(spec=spec["id"]):
                with self.assertRaises(CatalogError):
                    build_allowlist(self.catalog, [spec])

    def test_dangerous_params_never_allowlistable(self):
        for cid, param in (("captions.export", "path"),
                           ("edit.rippleDelete", "all"),
                           ("edit.rippleDelete", "force"),
                           ("file.exportMedia", "path")):
            with self.subTest(cid=cid, param=param):
                with self.assertRaises(CatalogError):
                    build_allowlist(self.catalog, [{
                        "engine": "filmcraft", "id": cid, "mode": "garde",
                        "allowed_params": [param]}])

    def test_dangerous_params_refused_at_call(self):
        with self.assertRaises(CallRefused):
            self.allowlist.validate_call(
                "filmcraft", "captions.export",
                {"format": "srt", "path": "/tmp/x.srt"},
                tool="yourcut.export_interchange")
        with self.assertRaises(CallRefused):
            self.allowlist.validate_call(
                "filmcraft", "edit.rippleDelete",
                {"clipIds": ["c1"], "deleteFiles": True})
        with self.assertRaises(CallRefused):
            self.allowlist.validate_call(
                "filmcraft", "edit.rippleDelete",
                {"clipIds": ["c1"], "all": True})

    def test_explicit_targets_required_no_selection_default(self):
        with self.assertRaises(CallRefused):
            self.allowlist.validate_call(
                "filmcraft", "edit.rippleDelete", {})
        with self.assertRaises(CallRefused):
            self.allowlist.validate_call(
                "filmcraft", "edit.rippleDelete", {"clipIds": []})
        with self.assertRaises(CallRefused):
            self.allowlist.validate_call(
                "filmcraft", "timeline.addClip",
                {"trackId": "v1", "start": 0},
                tool="yourcut.timeline_edit")
        self.assertEqual(
            self.allowlist.validate_call(
                "filmcraft", "edit.rippleDelete", {"clipIds": ["c1"]}),
            {"clipIds": ["c1"]})

    def test_param_subset_types_and_choices(self):
        refused = [
            ("markers.list", {"sequenceId": "s", "inconnu": 1}, None),
            ("mixer.setGain", {"trackId": "a1", "gainDb": "fort"}, None),
            ("mixer.setGain", {"trackId": "a1", "gainDb": True}, None),
            ("file.newProject", {"name": "P", "width": -5}, None),
            ("file.newProject", {"name": "P", "width": True}, None),
            ("file.newProject", {"name": "P", "width": 2 ** 40}, None),
            ("file.newProject", {"name": "P", "mix": "Quad"}, None),
            ("file.newProject", {"width": 1920}, None),  # name requis
            ("timeline.addClip",
             {"clipId": "c", "trackId": "v", "start": -1},
             "yourcut.timeline_edit"),                    # time >= 0
            ("timeline.addClip",
             {"clipId": "c", "trackId": "v", "start": 0},
             "yourcut.autre_outil"),                      # mauvais outil
            ("timeline.addClip",
             {"clipId": "c", "trackId": "v", "start": 0}, None),
        ]
        for cid, params, tool in refused:
            with self.subTest(cid=cid, params=params):
                with self.assertRaises(CallRefused):
                    self.allowlist.validate_call(
                        "filmcraft", cid, params, tool=tool)
        self.assertEqual(
            self.allowlist.validate_call(
                "filmcraft", "file.newProject",
                {"name": "Projet", "width": 1920, "mix": "Stereo"}),
            {"name": "Projet", "width": 1920, "mix": "Stereo"})

    def test_required_param_must_be_covered(self):
        # start requis par la commande, ni allowlisté ni serveur : refus.
        with self.assertRaises(CatalogError):
            build_allowlist(self.catalog, [{
                "engine": "filmcraft", "id": "timeline.addClip",
                "allowed_params": ["clipId", "trackId"]}])
        # Paramètre inconnu de la commande : refus.
        with self.assertRaises(CatalogError):
            build_allowlist(self.catalog, [{
                "engine": "filmcraft", "id": "markers.list",
                "allowed_params": ["sequenceId", "fantome"]}])


class CliTests(unittest.TestCase):
    def test_cli_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "filmcraft.json").write_text(
                json.dumps(fixture_748()), encoding="utf-8")
            (tmp / "rules.json").write_text(
                json.dumps(RULES), encoding="utf-8")
            out = tmp / "catalog.json"
            code = main([f"filmcraft={tmp / 'filmcraft.json'}",
                         "--rules", str(tmp / "rules.json"),
                         "--out", str(out)])
            self.assertEqual(code, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["schema"], "yourcut.catalog/1")
            self.assertEqual(data["counts"]["total"], 748)
            self.assertEqual(data["counts"]["interdit"],
                             len(NIVEAU0_IDS))
            self.assertTrue(data["sha256"])
            # Aucun enabled figé dans le catalogue généré.
            self.assertNotIn("enabled", json.dumps(data["commands"]))

    def test_cli_bad_source_returns_2(self):
        self.assertEqual(main(["sans-egal.json"]), 2)
        self.assertEqual(main(["filmcraft=/inexistant/x.json"]), 2)


if __name__ == "__main__":
    unittest.main()

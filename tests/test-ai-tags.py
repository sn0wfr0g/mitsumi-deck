import importlib.machinery, importlib.util, json, os, tempfile, unittest

_loader = importlib.machinery.SourceFileLoader(
    "aitags", os.path.join(os.path.dirname(__file__), "ai-tags"))
_spec = importlib.util.spec_from_loader("aitags", _loader)
mod = importlib.util.module_from_spec(_spec)
_loader.exec_module(mod)


class TagTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.lib = mod.TagLibrary(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def test_add_find_alias_search(self):
        self.lib.add("brass-lantern", "a brass lantern, carried often",
                      "look", aliases=["lantern"], weight=1.5)
        self.assertEqual(self.lib.find("LANTERN")["name"], "brass-lantern")
        self.assertEqual(len(self.lib.search("brass")), 1)
        self.assertEqual(len(self.lib.search("", "look")), 1)
        self.assertEqual(len(self.lib.search("", "mood")), 0)

    def test_duplicate_and_near_duplicate(self):
        self.lib.add("lantern", "a lantern")
        with self.assertRaises(mod.TagError):
            self.lib.add("lantern", "again")
        _tag, warnings = self.lib.add("lanterns", "a lantern, plural")
        self.assertIn("lantern", warnings)

    def test_edit_delete_trash(self):
        self.lib.add("mist", "low mist", "setting")
        tag = self.lib.edit("mist", weight=2.0, locked=True)
        self.assertEqual(tag["weight"], 2.0)
        self.assertTrue(tag["locked"])
        dest = self.lib.delete("mist")
        self.assertTrue(os.path.exists(dest))
        self.assertIsNone(self.lib.find("mist"))

    def test_resolve_weights_negative_unknown(self):
        self.lib.add("lantern", "a brass lantern", "look")
        self.lib.add("foghorn", "loud foghorn", "setting", negative=True)
        resolved, unknown = self.lib.resolve("lantern x2, foghorn, mystery")
        self.assertEqual(resolved[0]["weight"], 2.0)
        self.assertTrue(resolved[1]["negative"])
        self.assertEqual(unknown, ["mystery"])
        lines, avoid, _u = self.lib.resolve_text("lantern, foghorn, mystery")
        self.assertIn("a brass lantern", lines)
        self.assertIn("mystery", lines)       # pass through
        self.assertEqual(avoid, ["loud foghorn"])

    def test_preset_save_apply(self):
        self.lib.add("lantern", "a brass lantern", "look")
        self.lib.save_preset("harbor night", "lantern x1.5, unknown-thing",
                             heat="flirty", voice="female american warm",
                             dials={"alignment": "2"})
        applied = self.lib.apply_preset("harbor night")
        self.assertEqual(applied["heat"], "flirty")
        self.assertEqual(applied["tags"][0]["weight"], 1.5)
        self.assertEqual(applied["unknown"], ["unknown-thing"])
        self.assertEqual(applied["dials"], {"alignment": "2"})

    def test_export_import_conflicts(self):
        self.lib.add("lantern", "a brass lantern", "look")
        bundle = os.path.join(self.td.name, "bundle.json")
        self.assertEqual(self.lib.export_bundle(bundle), (1, 0))
        with tempfile.TemporaryDirectory() as other:
            lib2 = mod.TagLibrary(other)
            self.assertEqual(lib2.import_bundle(bundle), (1, 0, 0))
            self.assertEqual(lib2.import_bundle(bundle, "keep"), (0, 1, 0))
            added, _s, renamed = lib2.import_bundle(bundle, "rename")
            self.assertEqual((added, renamed), (1, 1))
            self.assertIsNotNone(lib2.find("lantern 2"))

    def test_corrupt_tag_listed_not_hidden(self):
        with open(os.path.join(self.td.name, "broken.json"), "w") as fh:
            fh.write("{nope")
        rows = self.lib.tags()
        self.assertEqual(len(rows), 1)
        self.assertIn("_corrupt", rows[0])

    def test_cli_smoke(self):
        root = self.td.name
        self.assertEqual(mod.main(["--root", root, "add", "lantern",
                                   "--meaning", "a brass lantern",
                                   "--category", "look"]), 0)
        self.assertEqual(mod.main(["--root", root, "list"]), 0)
        self.assertEqual(mod.main(["--root", root, "resolve",
                                   "lantern, mystery"]), 0)
        self.assertEqual(mod.main(["--root", root, "show", "nope"]), 1)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Tests for ai-library. Invented fixtures only, temp dirs only."""
import importlib.util
import io
import json
import os
import tarfile
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
import importlib.machinery
spec = importlib.util.spec_from_file_location(
    "ai_library", HERE / "ai-library",
    loader=importlib.machinery.SourceFileLoader(
        "ai_library", str(HERE / "ai-library")))
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class LibraryFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.base = base
        self.roots = lib.Roots(type("A", (), {
            "prompts_dir": str(base / "prompts"),
            "bedtime_dir": str(base / "bedtime"),
            "characters_dir": str(base / "characters"),
            "tags_dir": str(base / "tags"),
            "presets_dir": str(base / "presets"),
            "prefs_file": str(base / "bedtime" / "preferences.json"),
            "state_file": str(base / "library-state.json"),
            "trash_dir": str(base / ".trash"),
        })())
        write_json(self.roots.prompts / "p1.json", {
            "kind": "ai-prompt", "version": 1,
            "result": {"title": "Lantern Test", "prompt": "A keeper.",
                       "seed": "lighthouse", "notes": "",
                       "tags": "cozy, mystery", "custom_prompt": ""},
            "inputs": {"characters": ["Mara", "Ghost"]},
            "summary": ""})
        write_json(self.roots.characters / "mara.json", {
            "name": "Mara", "voice": "af_bella", "tags": ["cozy"],
            "dials": {"alignment": 2}})
        write_json(self.roots.tags / "cozy.json", {
            "name": "cozy", "definition": "warm and low-stakes",
            "category": "mood"})
        write_json(self.roots.tags / "orphan.json", {
            "name": "unused-tag", "definition": "never referenced"})
        write_json(self.roots.presets / "preset1.json", {
            "name": "Test Preset", "tags": ["cozy"], "heat": "flirty"})
        story = self.roots.bedtime / "20260101-lantern"
        write_json(story / "state.json", {
            "title": "Lantern Story", "shelf": "library",
            "seed": "Mara keeps the light", "tags": "cozy"})
        (story / "story.txt").write_text("Mara lit the lamp.",
                                         encoding="utf-8")
        draft = self.roots.bedtime / "20260102-draft"
        write_json(draft / "state.json",
                   {"title": "Old Draft", "shelf": "draft"})
        old = time.time() - 90 * 86400
        os.utime(draft / "state.json", (old, old))
        write_json(self.roots.prefs_file, {
            "voice_blends": {"Warm Mix": "af_bella(70)+af_sky(30)"}})
        self.state = lib.ManagerState(self.roots)

    def tearDown(self):
        self.tmp.cleanup()

    def items(self, **kw):
        return lib.collect(self.roots, self.state, **kw)


class ScanTests(LibraryFixture):
    def test_collect_all_types(self):
        kinds = {i.kind for i in self.items()}
        self.assertEqual(kinds, set(lib.TYPES))

    def test_missing_roots_empty_not_crash(self):
        roots = lib.Roots(type("A", (), {
            "prompts_dir": str(self.base / "nope"),
            "bedtime_dir": str(self.base / "nope2"),
            "characters_dir": str(self.base / "nope3"),
            "tags_dir": str(self.base / "nope4"),
            "presets_dir": str(self.base / "nope5"),
            "prefs_file": str(self.base / "nope.json"),
            "state_file": str(self.base / "s.json"),
            "trash_dir": str(self.base / ".trash"),
        })())
        self.assertEqual(lib.collect(roots), [])

    def test_corrupt_json_listed_not_hidden(self):
        (self.roots.prompts / "bad.json").write_text("{nope",
                                                     encoding="utf-8")
        bad = [i for i in self.items() if i.corrupt]
        self.assertEqual(len(bad), 1)
        self.assertIn("CORRUPT", lib.preview(bad[0]))
        self.assertTrue(any("Corrupt" in line
                            for line in lib.hygiene(self.items())))

    def test_query_and_type_filter(self):
        self.assertEqual(len(self.items(kind="tag")), 2)
        hits = self.items(query="lantern")
        self.assertTrue(all("lantern" in i.haystack() for i in hits))
        self.assertGreaterEqual(len(hits), 2)

    def test_sort_and_favorites_pin(self):
        items = self.items(sort="name")
        self.state.toggle_favorite(
            lib.find_item(items, "Warm Mix"))
        items = self.items(sort="name")
        self.assertEqual(items[0].name, "Warm Mix")
        self.assertTrue(items[0].favorite)

    def test_tags_json_mapping_read(self):
        write_json(self.roots.tags / "tags.json",
                   {"alpha": "first tag",
                    "beta": {"definition": "second"}})
        names = {i.name for i in self.items(kind="tag")}
        self.assertTrue({"alpha", "beta", "cozy"} <= names)


class ActionTests(LibraryFixture):
    def test_find_item_index_name_ambiguous(self):
        items = self.items(sort="name")
        self.assertIs(lib.find_item(items, "1"), items[0])
        self.assertEqual(lib.find_item(items, "Mara").kind, "character")
        with self.assertRaises(lib.LibraryError):
            lib.find_item(items, "zzz-no-match")
        with self.assertRaises(lib.LibraryError):
            lib.find_item(items, "99")

    def test_use_commands_explicit(self):
        items = self.items()
        self.assertEqual(
            lib.use_command(lib.find_item(items, "Lantern Test"))[:2],
            ["ai-bedtime", "--new"])
        self.assertIn("--resume", lib.use_command(
            lib.find_item(items, "Lantern Story")))
        self.assertIn("af_bella(70)+af_sky(30)", lib.use_command(
            lib.find_item(items, "Warm Mix")))

    def test_preview_cross_links_broken(self):
        items = self.items()
        text = lib.preview(lib.find_item(items, "Lantern Test"), items)
        self.assertIn("BROKEN", text)  # Ghost character missing
        mara = lib.preview(lib.find_item(items, "Mara"), items)
        self.assertIn("appears in story", mara)

    def test_duplicate_and_rename(self):
        items = self.items()
        target = lib.duplicate(lib.find_item(items, "Mara"), self.roots,
                               "Mara Variant")
        self.assertTrue(target.is_file())
        data = json.loads(target.read_text())
        self.assertEqual(data["name"], "Mara Variant")
        renamed = lib.rename(lib.find_item(self.items(), "Test Preset"),
                             self.roots, "Renamed Preset")
        self.assertTrue(renamed.is_file())
        self.assertEqual(
            json.loads(renamed.read_text())["name"], "Renamed Preset")

    def test_delete_library_story_needs_typed_confirm(self):
        story = lib.find_item(self.items(), "Lantern Story")
        with self.assertRaises(lib.LibraryError):
            lib.delete_to_trash(story, self.roots)
        self.assertTrue(story.path.exists())
        trashed = lib.delete_to_trash(story, self.roots,
                                      confirm="Lantern Story")
        self.assertTrue(trashed.exists())
        self.assertFalse(story.path.exists())

    def test_delete_blend_and_tag_recoverable(self):
        items = self.items()
        backup = lib.delete_to_trash(lib.find_item(items, "Warm Mix"),
                                     self.roots)
        self.assertTrue(backup.is_file())
        self.assertNotIn("Warm Mix",
                         {i.name for i in self.items(kind="blend")})

    def test_export_formats(self):
        item = lib.find_item(self.items(), "Lantern Test")
        spec_text = lib.export_format_spec(item)
        self.assertTrue(spec_text.startswith("##TITLE##"))
        self.assertTrue(spec_text.rstrip().endswith("##END##"))
        self.assertIn("Lantern Test", spec_text)
        out = self.base / "out.txt"
        lib.export_item(item, "spec", str(out))
        self.assertIn("##TAGS##", out.read_text())


class BundleHygieneTests(LibraryFixture):
    def test_bundle_round_trip_and_conflicts(self):
        bundle = self.base / "bundle.tar.gz"
        out, added = lib.export_bundle(self.roots, bundle)
        self.assertTrue(out.is_file())
        self.assertIn("prompts", added)
        # Import into fresh roots: everything added.
        fresh_base = self.base / "fresh"
        fresh = lib.Roots(type("A", (), {
            "prompts_dir": str(fresh_base / "prompts"),
            "bedtime_dir": str(fresh_base / "bedtime"),
            "characters_dir": str(fresh_base / "characters"),
            "tags_dir": str(fresh_base / "tags"),
            "presets_dir": str(fresh_base / "presets"),
            "prefs_file": str(fresh_base / "bedtime" /
                              "preferences.json"),
            "state_file": str(fresh_base / "s.json"),
            "trash_dir": str(fresh_base / ".trash"),
        })())
        report = lib.import_bundle(fresh, bundle,
                                   ask=lambda prompt: "k")
        self.assertTrue(report["added"])
        self.assertTrue((fresh.prompts / "p1.json").is_file())
        # Re-import: conflicts, keep wins, nothing overwritten.
        before = (fresh.prompts / "p1.json").read_text()
        report = lib.import_bundle(fresh, bundle,
                                   ask=lambda prompt: "k")
        self.assertTrue(report["kept"])
        self.assertEqual((fresh.prompts / "p1.json").read_text(), before)
        # Rename path.
        report = lib.import_bundle(fresh, bundle,
                                   ask=lambda prompt: "r")
        self.assertTrue(report["renamed"])

    def test_import_refuses_traversal(self):
        evil = self.base / "evil.tar.gz"
        with tarfile.open(evil, "w:gz") as tar:
            info = tarfile.TarInfo("prompts/../../evil.txt")
            payload = b"x"
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
        report = lib.import_bundle(self.roots, evil,
                                   ask=lambda prompt: "x")
        self.assertTrue(report["refused"])
        self.assertFalse((self.base / "evil.txt").exists())

    def test_hygiene_report(self):
        write_json(self.roots.characters / "mara2.json",
                   {"name": "Mara"})
        text = "\n".join(lib.hygiene(self.items()))
        self.assertIn("Duplicates", text)
        self.assertIn("Orphan tags", text)
        self.assertIn("Stale drafts", text)
        self.assertIn("Broken references", text)


class CliSmokeTests(LibraryFixture):
    def run_cli(self, argv, answers=()):
        answers = iter(answers)
        out = []
        code = lib.main(
            ["--prompts-dir", str(self.roots.prompts),
             "--bedtime-dir", str(self.roots.bedtime),
             "--characters-dir", str(self.roots.characters),
             "--tags-dir", str(self.roots.tags),
             "--presets-dir", str(self.roots.presets),
             "--prefs-file", str(self.roots.prefs_file),
             "--state-file", str(self.roots.state_file),
             "--trash-dir", str(self.roots.trash)] + argv,
            ask=lambda prompt="": next(answers),
            say=out.append)
        return code, "\n".join(out)

    def test_cli_list_show_use_hygiene(self):
        code, out = self.run_cli(["list"])
        self.assertEqual(code, 0)
        self.assertIn("Lantern Test", out)
        code, out = self.run_cli(["show", "Mara"])
        self.assertIn("af_bella", out)
        code, out = self.run_cli(["use", "Lantern Story"])
        self.assertIn("ai-bedtime --resume", out)
        code, out = self.run_cli(["hygiene"])
        self.assertIn("Stale drafts", out)
        code, out = self.run_cli(["show", "no-such-thing"])
        self.assertEqual(code, 1)

    def test_cli_type_filter_and_query(self):
        code, out = self.run_cli(["--type", "tags", "list", "cozy"])
        self.assertEqual(code, 0)
        self.assertIn("cozy", out)
        self.assertNotIn("Lantern", out)

    def test_cli_bundle_import_delete(self):
        bundle = str(self.base / "cli-bundle.tar.gz")
        code, out = self.run_cli(["bundle", bundle])
        self.assertEqual(code, 0)
        self.assertTrue(Path(bundle).is_file())
        code, out = self.run_cli(["delete", "Old Draft"])
        self.assertEqual(code, 0)
        self.assertIn("trashed", out)
        code, out = self.run_cli(["delete", "Lantern Story"])
        self.assertEqual(code, 1)  # needs confirm
        code, out = self.run_cli(
            ["delete", "Lantern Story", "--confirm", "Lantern Story"])
        self.assertEqual(code, 0)

    def test_picker_paths(self):
        # filter, preview by number, favorite, quit
        code, out = self.run_cli(
            ["pick"], answers=["mara", "1", "f1", "", "q"])
        self.assertEqual(code, 0)
        self.assertIn("Mara", out)
        # use path returns item and prints command
        answers = iter(["u1"])
        said = []
        item = lib.interactive_pick(
            self.roots, self.state,
            ask=lambda prompt="": next(answers), say=said.append)
        self.assertIsNotNone(item)
        self.assertTrue(any("ai-" in line for line in said))

    def test_build_off_actions(self):
        items = lib.collect(self.roots, self.state)
        by = {i.kind: i for i in items}
        story = by["story"]
        self.assertIn("--resume", lib.build_command(story, "resume"))
        self.assertIn("--fork", lib.build_command(story, "fork"))
        adv = lib.build_command(story, "adventure")
        self.assertEqual(adv[-2:], ["--mode", "adventure"])
        self.assertEqual(lib.build_command(story, "novelize")[0],
                         "novelize")
        for mode in ("bedtime", "adventure", "drift"):
            cmd = lib.build_command(by["prompt"], "start", mode)
            self.assertEqual(cmd[:4], ["ai-bedtime", "--new",
                                       "--mode", mode])
            self.assertIn("--seed", cmd)
        char = lib.build_command(by["character"], "build", "adventure")
        self.assertIn("--cast", char)
        tag = lib.build_command(by["tag"], "build")
        self.assertIn("--tags", tag)
        preset = lib.build_command(by["preset"], "build")
        self.assertIn("--seed", preset)
        with self.assertRaises(lib.LibraryError):
            lib.build_command(by["prompt"], "fork")

    def test_cli_use_dry_run_and_picker_g(self):
        code, out = self.run_cli(
            ["use", "Lantern Story", "--action", "fork", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("--fork", out)
        code, out = self.run_cli(
            ["use", "Lantern Story", "--action", "novelize",
             "--dry-run"])
        self.assertIn("novelize", out)
        # g<n> build-off submenu, then a = adventure
        answers = iter(["story", "g1", "a"])
        said = []
        item = lib.interactive_pick(
            self.roots, self.state,
            ask=lambda prompt="": next(answers), say=said.append)
        self.assertIsNotNone(item)
        self.assertTrue(any("--mode adventure" in line
                            for line in said))

    def test_help_exits_clean(self):
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                lib.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()

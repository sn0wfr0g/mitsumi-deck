#!/usr/bin/env python3
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("ai_prompt", str(HERE / "ai-prompt"))
spec = importlib.util.spec_from_loader(loader.name, loader)
ap = importlib.util.module_from_spec(spec)
loader.exec_module(ap)


def generated(title="The Neon Radio", tags="neon, radio, night"):
    return ("Sure! Here you go:\n"
            "**TITLE:** %s\n"
            "PROMPT: Write about an adult night clerk who finds a radio "
            "that plays tomorrow's weather and one honest warning.\n"
            "SEED: An adult night clerk in a desert motel finds a radio "
            "tuned one day ahead.\n"
            "NOTES: Mara - adult night clerk; the Starlight Motel; "
            "the radio warning is still open\n"
            "TAGS: %s\n"
            "CUSTOM_PROMPT: dry, warm, dialogue first\n"
            "END\ntrailing chatter" % (title, tags))


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.calls = []
        self.replies = []
        self.up = True
        self.context = 24576
        self.old = {k: getattr(ap, k) for k in
                    ("PROMPTS_DIR", "BEDTIME_DIR", "kobold_status",
                     "http_json", "bedtime_bin", "copy_clipboard")}
        ap.PROMPTS_DIR = self.home / "ai" / "prompts"
        ap.BEDTIME_DIR = self.home / "ai" / "bedtime"
        ap.kobold_status = lambda timeout=2: (
            (True, "loaded-model", self.context) if self.up
            else (False, None, None))
        ap.bedtime_bin = lambda: None
        ap.copy_clipboard = lambda text: False

        def fake_http(method, url, payload=None, timeout=5):
            self.assertEqual(method, "POST")
            self.assertTrue(url.endswith("/api/v1/generate"), url)
            self.calls.append(payload)
            if self.replies:
                text = self.replies.pop(0)
            elif payload["prompt"].startswith("You are condensing"):
                text = ("Summary %d: Mara, an adult night clerk, keeps "
                        "the Starlight Motel and a radio tuned one day "
                        "ahead; the warning thread stays open."
                        % len(self.calls))
            elif "reroll" in payload["prompt"]:
                text = generated("Tomorrow on the Dial")
            else:
                text = generated()
            return {"results": [{"text": text}]}

        ap.http_json = fake_http

    def tearDown(self):
        for key, value in self.old.items():
            setattr(ap, key, value)
        self.tmp.cleanup()

    def menu(self, lines):
        answers, out = iter(lines), []

        def ask(prompt=""):
            out.append(prompt)
            try:
                return next(answers)
            except StopIteration:
                raise EOFError()

        result = ap.run_menu(ask=ask, say=out.append, color=False)
        return result, "\n".join(out)

    def prompts_sent(self):
        return "\n".join(c["prompt"] for c in self.calls)

    def saved(self):
        rows = ap.saved_prompts()
        self.assertTrue(rows)
        return rows[0][1]

    def test_menu_shape_and_concept_all_options(self):
        result, out = self.menu([
            "2", "a radio that plays tomorrow",
            "1", "image prompt", "2", "desert motel",
            "3", "the radio dial", "4", "no cars",
            "5", "it is snowing", "6", "grainy film",
            "", "3", "b", "q"])
        self.assertEqual(result, 0)
        for text in ("MiTSUMi // ai-prompt", "[1] From a story",
                     "[2] From a concept", "[3] From tags only",
                     "[4] Saved prompts", "loaded-model",
                     "The Neon Radio", "[1] Reroll", "[2] Edit",
                     "[3] Save prompt", "[4] Export",
                     "[5] Send to ai-bedtime"):
            self.assertIn(text, out)
        sent = self.prompts_sent()
        for text in ("image prompt", "desert motel", "Focus on: the radio dial",
                     "Avoid: no cars", "Twist/change: it is snowing",
                     "grainy film", "a radio that plays tomorrow"):
            self.assertIn(text, sent)
        data = self.saved()
        self.assertEqual(data["inputs"]["purpose"], "image prompt")
        for text in ("the radio dial", "no cars", "it is snowing",
                     "grainy film"):
            self.assertIn(text, data["result"]["custom_prompt"])
        self.assertIn("desert motel", data["result"]["tags"])

    def test_story_file_tags_focus_fidelity_keep(self):
        story = self.home / "story.txt"
        story.write_text("Mara kept the motel. " * 40)
        _, out = self.menu([
            "1", "1", str(story), "3", "1 3",
            "2", "added-tags, neon", "3", "Mara and the warning",
            "5", "a sequel", "", "3", "b", "q"])
        self.assertIn("Reading the story", out)
        sent = self.prompts_sent()
        self.assertIn("never reproduce long passages verbatim", sent)
        self.assertIn("Fidelity: inspired-by", sent)
        self.assertIn("Keep: cast, plot", sent)
        self.assertIn("added-tags", sent)
        self.assertIn("Focus on: Mara and the warning", sent)
        data = self.saved()
        self.assertEqual(data["inputs"]["fidelity"], "inspired-by")
        self.assertEqual(data["inputs"]["keep"], ["cast", "plot"])
        self.assertIn("added-tags", data["result"]["tags"])
        self.assertTrue(data["summary"])

    def test_story_defaults_and_vibe_only(self):
        story = self.home / "s.txt"
        story.write_text("A quiet motel story. " * 20)
        self.menu(["1", "1", str(story), "", "", "",
                   "3", "b", "q"])
        data = self.saved()
        self.assertEqual(data["inputs"]["fidelity"], "loose")
        self.assertEqual(data["inputs"]["keep"], ["cast", "world"])
        self.assertEqual(data["inputs"]["purpose"],
                         "general story prompt")
        self.menu(["1", "1", str(story), "1", "1 4", "",
                   "3", "b", "q"])
        self.assertEqual(self.saved()["inputs"]["keep"], ["vibe only"])

    def test_pasted_story_end_marker(self):
        _, out = self.menu([
            "1", "2", "Mara found a radio.", "It knew tomorrow.", "END",
            "", "", "", "b", "q"])
        self.assertIn("END on its own line", out)
        self.assertIn("Mara found a radio.", self.prompts_sent())
        self.assertIn("The Neon Radio", out)

    def test_bedtime_story_as_one_input(self):
        path = ap.BEDTIME_DIR / "20260101-radio"
        path.mkdir(parents=True)
        (path / "state.json").write_text(json.dumps(
            {"title": "Radio Nights", "seed": "a motel radio",
             "tags": "neon", "shelf": "library"}))
        (path / "story.txt").write_text("Mara heard tomorrow. " * 20)
        trash = ap.BEDTIME_DIR / ".trash" / "gone"
        trash.mkdir(parents=True)
        (trash / "story.txt").write_text("SECRET TRASH")
        _, out = self.menu(["1", "3", "1", "", "", "",
                            "3", "b", "q"])
        self.assertIn("Radio Nights", out)
        self.assertIn("Mara heard tomorrow.", self.prompts_sent())
        self.assertNotIn("SECRET TRASH", self.prompts_sent())
        self.assertEqual(self.saved()["inputs"]["source_label"],
                         "Radio Nights")

    def test_tags_only(self):
        self.menu(["3", "rain, train, adult conductor",
                   "1", "writing prompt", "2", "the last stop",
                   "", "3", "b", "q"])
        data = self.saved()
        self.assertEqual(data["inputs"]["source"], "tags")
        self.assertIn("adult conductor", data["result"]["tags"])
        self.assertIn("the last stop", data["result"]["custom_prompt"])

    def test_long_story_chunking_and_cached_reroll(self):
        self.context = 4096
        story = self.home / "long.txt"
        story.write_text("\n\n".join(
            "Chapter %d. %s" % (i, "Mara walked the motel row. " * 60)
            for i in range(18)))
        _, out = self.menu(["1", "1", str(story), "", "", "",
                            "1", "b", "q"])
        summaries = [c for c in self.calls
                     if c["prompt"].startswith("You are condensing")]
        generations = [c for c in self.calls
                       if c["prompt"].startswith("You are a prompt")]
        self.assertGreaterEqual(len(summaries), 3)
        self.assertEqual(len(generations), 2)  # first + reroll only
        self.assertIn("Reading story chunk 1 of", out)
        self.assertIn("Tomorrow on the Dial", out)
        for call in summaries:
            self.assertEqual(call["max_context_length"], 4096)
            self.assertLess(len(call["prompt"]), 11000)
        # Every chapter reached some chunk: no silent truncation.
        sent = "\n".join(c["prompt"] for c in summaries)
        for i in range(18):
            self.assertIn("Chapter %d." % i, sent)

    def test_edit_save_load_and_exports_never_overwrite(self):
        _, out = self.menu([
            "2", "a radio", "",
            "2", "3", "An edited seed about a snowed-in motel.",
            "5", "edited, snow", "6", "edited notes in full", "b",
            "3", "3", "4", "1", "2", "3", "1", "4", "b", "b",
            "4", "1", "b", "q"])
        self.assertIn("An edited seed", out)
        self.assertIn("----- copy from here -----", out)
        self.assertIn("No wl-copy here", out)
        saved = list(ap.PROMPTS_DIR.glob("*.json"))
        self.assertEqual(len(saved), 2)  # second save uniquified
        exports = sorted(p.name for p in (ap.PROMPTS_DIR / "exports").iterdir())
        self.assertTrue(any(n.endswith(".md") for n in exports))
        self.assertTrue(any(n.endswith(".json") for n in exports))
        self.assertGreaterEqual(sum(n.endswith(".txt") for n in exports), 3)
        data = self.saved()
        self.assertEqual(data["result"]["tags"], "edited, snow")
        self.assertEqual(data["result"]["custom_prompt"],
                         "edited notes in full")
        md = next((ap.PROMPTS_DIR / "exports").glob("*.md")).read_text()
        self.assertIn("## Prompt", md)
        doc = json.loads(next(
            (ap.PROMPTS_DIR / "exports").glob("*.json")).read_text())
        self.assertEqual(doc["kind"], "ai-prompt")

    def test_bedtime_handoff_argv_mocked_not_launched(self):
        result = {"title": "Radio", "prompt": "Main prompt here.",
                   "seed": "A motel radio seed.",
                   "notes": "Mara; the motel",
                   "tags": ", ".join("tag%d" % i for i in range(120)),
                   "custom_prompt": "Focus on the dial."}
        seen = []
        ap.bedtime_bin = lambda: "/fake/ai-bedtime"
        ap.send_to_bedtime(result, runner=lambda argv: seen.append(argv))
        argv = seen[0]
        self.assertEqual(argv[:5], ["/fake/ai-bedtime", "--new",
                                    "--style", "custom", "--seed"])
        self.assertIn("--any-model", argv)
        self.assertLessEqual(len(argv[argv.index("--tags") + 1]), 500)
        custom = argv[argv.index("--custom-prompt") + 1]
        self.assertIn("tag119", custom)  # full tags survive
        self.assertIn("Mara; the motel", custom)
        ap.bedtime_bin = lambda: None
        with self.assertRaises(ap.PromptError):
            ap.send_to_bedtime(result, runner=lambda argv: self.fail())

    def test_kobold_down_keeps_inputs_and_returns(self):
        self.up = False
        result, out = self.menu(["2", "a radio", "",
                                 "b", "q"])
        self.assertEqual(result, 0)
        self.assertIn("KoboldCpp is down", out)
        self.assertIn("Your inputs are kept", out)
        self.assertIn("Nothing was loaded or switched", out)
        self.assertEqual(self.calls, [])

    def test_mangled_output_repair_then_success_and_bounded_failure(self):
        self.replies = ["uh, a story about stuff, no fields at all",
                        generated("Repaired Radio")]
        _, out = self.menu(["2", "a radio", "",
                            "b", "q"])
        self.assertIn("mangled the format", out)
        self.assertIn("Repaired Radio", out)
        self.assertIn("could not be parsed", self.calls[-1]["prompt"])
        self.replies = ["nope"] * 3
        with self.assertRaises(ap.PromptError):
            ap.generate_prompt({"source": "concept"}, "a radio", 4096,
                               say=lambda s: None)

    def test_parser_json_and_clean_override(self):
        parsed = ap.parse_generated(
            'chatter {"title":"T","prompt":"A long enough main prompt '
            'for a motel radio story.","seed":"seed","notes":["Mara",'
            '"motel"],"tags":"neon","custom_prompt":"dry"} tail')
        self.assertEqual(parsed["notes"], "Mara; motel")
        self.replies = [generated(tags="spicy, erotic, profanity, neon")]
        self.menu(["2", "a radio", "2", "clean, completely nonsexual",
                   "6", "spicy and crude", "", "3", "b", "q"])
        data = self.saved()
        self.assertNotIn("erotic", data["result"]["tags"])
        self.assertIn("nonsexual", data["result"]["tags"])
        self.assertIn("overrides the source", self.prompts_sent())
        self.assertIn("unambiguously adult", self.prompts_sent())

    def test_cli_concept_json_save_export_and_check(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ap.main([
                "--concept", "a motel radio", "--purpose",
                "roleplay opening", "--focus", "Mara", "--format",
                "json", "--save", "--export", "md"]), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["inputs"]["purpose"], "roleplay opening")
        self.assertTrue(list(ap.PROMPTS_DIR.glob("*.json")))
        self.assertTrue(list((ap.PROMPTS_DIR / "exports").glob("*.md")))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ap.main(["--check"]), 0)
        self.assertIn("loaded-model", out.getvalue())
        self.assertIn("ai-bedtime: not found (optional)", out.getvalue())
        with self.assertRaises(ap.PromptError):
            ap.main(["--concept", "x", "--tags-only", "y"])

    def test_clipboard_absent_never_fails(self):
        old = ap.shutil.which
        try:
            ap.shutil.which = lambda name: None
            self.assertFalse(self.old["copy_clipboard"]("text"))
        finally:
            ap.shutil.which = old

    def test_tuning_reedit_clear_and_paste_drain(self):
        # Edit a field, re-edit it, clear another: tuning is a menu,
        # not a one-way cascade of prompts.
        self.menu(["2", "a radio", "3", "first focus",
                   "3", "second focus", "4", "no cars", "4", "-",
                   "", "3", "b", "q"])
        data = self.saved()
        self.assertEqual(data["inputs"]["focus"], "second focus")
        self.assertNotIn("avoid", data["inputs"])
        # A multi-line paste queued on stdin joins into one field.
        read_fd, write_fd = os.pipe()
        os.write(write_fd, b"line two\nline three\n")
        os.close(write_fd)
        old_stdin = sys.stdin
        sys.stdin = os.fdopen(read_fd, "r")
        try:
            joined = ap._drain_paste("line one")
        finally:
            sys.stdin.close()
            sys.stdin = old_stdin
        self.assertEqual(joined, "line one line two line three")

    def test_installer_backs_up_and_starts_nothing(self):
        home = self.home / "install-home"
        binary = home / ".local" / "bin" / "ai-prompt"
        binary.parent.mkdir(parents=True)
        binary.write_text("OLD VERSION")
        env = dict(os.environ, HOME=str(home))
        done = subprocess.run([str(HERE / "install.sh")], env=env,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual((home / ".local" / "bin" /
                          "ai-prompt.old").read_text(), "OLD VERSION")
        self.assertTrue(os.access(binary, os.X_OK))
        self.assertIn("Nothing was started", done.stdout)



class QuickfireTests(PromptTests):
    def test_parse_quickfire_template(self):
        concept, found = ap.parse_quickfire(
            "a radio ##PURPOSE## bedtime story ##TAGS## neon, rain "
            "##FOCUS## the dial ##AVOID## cars ##TWIST## snow "
            "##TONE## grainy END")
        self.assertEqual(concept, "a radio")
        self.assertEqual(found["purpose"], "bedtime story")
        self.assertEqual(found["tone"], "grainy")

    def test_concept_quickfire_prefills_tuning(self):
        self.menu(["2",
                   "a radio ##PURPOSE## image prompt ##TAGS## neon "
                   "##FOCUS## the dial END",
                   "", "3", "b", "q"])
        data = self.saved()
        self.assertEqual(data["inputs"]["purpose"], "image prompt")
        self.assertEqual(data["inputs"]["focus"], "the dial")
        self.assertIn("neon", data["inputs"]["tags"])


class ConceptAnchorTests(unittest.TestCase):
    """Dec 29 2026 live bug: concept "fuzzywhitesnowfrog" produced
    an unrelated violinist epic. The concept must anchor verbatim."""

    def test_concept_anchored_verbatim(self):
        prompt = ap.build_generator_prompt(
            {"source": "concept"}, "fuzzywhitesnowfrog")
        self.assertIn("CONCEPT ANCHOR", prompt)
        self.assertIn("fuzzywhitesnowfrog", prompt)
        self.assertIn("never replace it", prompt)
        self.assertIn("main subject", prompt)

    def test_tags_anchored_and_story_not_concept_anchored(self):
        prompt = ap.build_generator_prompt(
            {"source": "tags"}, "neon, rain, motel")
        self.assertIn("TAG ANCHOR", prompt)
        self.assertIn("neon, rain, motel", prompt)
        prompt = ap.build_generator_prompt(
            {"source": "story"}, "a summary of an old tale")
        self.assertNotIn("CONCEPT ANCHOR", prompt)


if __name__ == "__main__":
    unittest.main(verbosity=2)

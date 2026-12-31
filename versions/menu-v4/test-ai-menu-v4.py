#!/usr/bin/env python3
# Tests for ai-menu v4: mocked probes/launches, no live services.
import importlib.util, io, os, re, sys, tarfile, tempfile, unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_loader(
    "ai_menu_v4", loader=None)
mod = importlib.util.module_from_spec(spec)
with open(os.path.join(HERE, "ai-menu")) as f:
    code = f.read()
mod.__file__ = os.path.join(HERE, "ai-menu")
exec(compile(code, mod.__file__, "exec"), mod.__dict__)

ANSI = re.compile(r"\033\[[0-9;]*m|\033\]8;;[^\033]*\033\\")


def plain_style():
    mod.ST = mod.Style(plain=True)
    return mod.ST


def color_style():
    mod.ST = mod.Style(plain=False, tty=True)
    return mod.ST


DOWN = {"kobold": (False, None), "tavern": False, "kokoro": False,
        "innkeeper": False, "ollama": False, "vram": None, "hog": None}
UP = {"kobold": (True, "Rocinante-12B-v1.1.Q5_K_M"), "tavern": True,
      "kokoro": True, "innkeeper": False, "ollama": True,
      "vram": (10914, 12288, 1374), "hog": None}
MODEL = {"rel": "rp/Rocinante-12B-v1.1.Q5_K_M.gguf",
         "name": "Rocinante-12B-v1.1.Q5_K_M.gguf", "ctx": 24576,
         "size_bytes": int(8.13 * 1024**3), "copies": []}


class TreeTests(unittest.TestCase):
    def setUp(self):
        plain_style()

    def test_sections_and_order(self):
        self.assertEqual([s for s, _ in mod.MENU],
                         ["PLAY", "MODELS", "MAKE", "MACHINE", "SYSTEM"])
        labels = [l for _n, _s, l, _a in mod.flat_items()]
        for want in ("Start MiTSUMi", "Bedtime", "Adventure",
                     "pIck a Model", "Load / Switch Model",
                     "Manage Models >", "PromPt", "Cards >",
                     "Library ManageR", "dOctor", "liGhts", "keyboarD",
                     "Status", "serVices", "sYstem Tools >",
                     "backUp My Scripts", "Stop Everything"):
            self.assertIn(want, labels)

    def test_shortcuts_unique_and_in_label(self):
        items = mod.flat_items()
        shortcuts = [s for _n, s, _l, _a in items]
        self.assertEqual(len(shortcuts), len(set(shortcuts)))
        for _n, s, label, _a in items:
            if s == "X":            # Stop: shown in key column instead
                continue
            self.assertIn(s, label, label)
            self.assertTrue(s.isupper())

    def test_submenu_shortcuts_unique(self):
        for name, (_title, items) in mod.SUBMENUS.items():
            shortcuts = [s for s, _l, _a in items]
            self.assertEqual(len(shortcuts), len(set(shortcuts)), name)

    def test_numbers_stable_and_quit_visible(self):
        items = mod.flat_items()
        self.assertEqual([n for n, *_ in items],
                         list(range(1, len(items) + 1)))
        lines = mod.menu_lines()
        self.assertIn("Quit", lines[-1])
        self.assertIn("0", lines[-1])

    def test_render_plain_no_escapes(self):
        text = "\n".join(mod.menu_lines())
        self.assertNotIn("\033", text)
        for section, _ in mod.MENU:
            self.assertIn(section, text)

    def test_render_color_skin(self):
        color_style()
        try:
            text = "\n".join(mod.menu_lines())
            self.assertIn("\033[1;97m", text)        # solid white labels
            self.assertIn("\033[1;96m", text)        # teal numbers
            self.assertIn("\033[1;38;5;198m", text)  # hot pink shortcut
            self.assertIn("38;5;141", text)          # gradient violet end
            self.assertIn("38;5;198", text)          # gradient pink end
            # No alternating row colors: every label starts white.
            self.assertNotIn("\033[36m", text)
            self.assertNotIn("\033[90m", text)
        finally:
            plain_style()

    def test_resolve_number_shortcut_quit(self):
        self.assertEqual(mod.resolve("1"), "start")
        self.assertEqual(mod.resolve("T"), "start")
        self.assertEqual(mod.resolve("3"), "adventure")
        self.assertEqual(mod.resolve("A"), "adventure")
        self.assertEqual(mod.resolve("X"), "stop")
        self.assertEqual(mod.resolve("0"), "quit")
        self.assertEqual(mod.resolve("q"), "quit")
        self.assertEqual(mod.resolve(""), "")
        self.assertIsNone(mod.resolve("99"))
        self.assertIsNone(mod.resolve("t"))   # lowercase is not Shift+T
        self.assertIsNone(mod.resolve("zzz"))


class ProbeRenderTests(unittest.TestCase):
    def setUp(self):
        plain_style()

    def test_all_down_renders_down_never_up(self):
        with mock.patch.object(mod, "picked_rel", return_value=""):
            lines, mismatch = mod.header_lines(DOWN, [])
        text = "\n".join(lines)
        self.assertIn("Kobold down", text)
        self.assertIn("Tavern down", text)
        self.assertIn("Kokoro down", text)
        self.assertNotIn(" up", text)
        self.assertFalse(mismatch)

    def test_up_renders_model_and_vram(self):
        with mock.patch.object(mod, "picked_rel",
                               return_value=MODEL["rel"]):
            lines, mismatch = mod.header_lines(UP, [MODEL])
        text = "\n".join(lines)
        self.assertIn("Rocinante-12B-v1.1.Q5_K_M", text)
        self.assertIn("Kobold up", text)
        self.assertIn("Ollama up", text)
        self.assertIn("10,914 / 12,288 MiB", text)
        self.assertFalse(mismatch)

    def test_mismatch_named(self):
        st = dict(UP, kobold=(True, "SomeOtherModel"))
        with mock.patch.object(mod, "picked_rel",
                               return_value=MODEL["rel"]):
            lines, mismatch = mod.header_lines(st, [MODEL])
        self.assertTrue(mismatch)
        self.assertIn("Picked is not running", "\n".join(lines))

    def test_stale_pick_named(self):
        with mock.patch.object(mod, "picked_rel", return_value="gone.gguf"):
            lines, _ = mod.header_lines(DOWN, [MODEL])
        self.assertIn("stale", "\n".join(lines))

    def test_probe_failure_defaults_down(self):
        def boom():
            raise RuntimeError("dead")
        jobs = {"kobold": boom, "vram": boom, "tavern": boom,
                "kokoro": boom, "innkeeper": boom, "ollama": boom}
        # probe_all swallows via thread death -> defaults fill in
        out = mod.probe_all(jobs={k: (lambda f=f: (_ for _ in ()).throw(
            RuntimeError("x"))) for k, f in jobs.items()})
        self.assertEqual(out["kobold"], (False, None))
        self.assertFalse(out["tavern"])
        self.assertIsNone(out["vram"])


class DispatchTests(unittest.TestCase):
    def setUp(self):
        plain_style()
        self.calls = []
        patcher = mock.patch.object(
            mod, "run", lambda argv: self.calls.append(list(argv)) or 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_dispatch_argv(self):
        cases = {
            "start": ["ai-nike"], "bedtime": ["ai-bedtime"],
            "prompt": ["ai-prompt"], "lights": ["ai-lights"],
            "keyboard": ["ai-kbd"], "status": ["ai-gpu"],
            "ollama": ["ai-models"], "deep-card": ["ai-makecard"],
            "missing": ["ai-import", "--missing"],
        }
        for action, argv in cases.items():
            self.calls.clear()
            mod.dispatch(action)
            self.assertEqual(self.calls, [argv], action)

    def test_load_goes_through_ai_load(self):
        with mock.patch.object(mod, "_kobold", return_value=(False, None)):
            mod.dispatch("load")
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.calls[0][0].endswith("ai-load"))

    def test_adventure_not_installed_flag(self):
        self.assertIsNone(mod.adventure_argv("usage: ai-bedtime [--new]"))
        self.assertEqual(
            mod.adventure_argv("usage: ai-bedtime [--adventure]"),
            ["ai-bedtime", "--adventure"])

    def test_adventure_missing_flag_says_plainly(self):
        fake = mock.Mock(returncode=0, stdout="usage: ai-bedtime", stderr="")
        with mock.patch.object(mod.shutil, "which", return_value="/x"), \
             mock.patch.object(mod.subprocess, "run", return_value=fake):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mod.adventure()
        self.assertEqual(rc, 127)
        self.assertIn("not installed yet", buf.getvalue())
        self.assertEqual(self.calls, [])   # nothing launched

    def test_library_missing_says_plainly(self):
        with mock.patch.dict(os.environ, {"AI_LIBRARY_BIN": "ai-library"}), \
             mock.patch.object(mod.shutil, "which", return_value=None):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mod.library_manager()
        self.assertEqual(rc, 127)
        self.assertIn("not installed yet", buf.getvalue())

    def test_fine_tune_no_fake_button(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            mod.dispatch("fine-tune")
        self.assertIn("not built yet", buf.getvalue())
        self.assertEqual(self.calls, [])

    def test_stop_requires_confirm(self):
        with mock.patch.object(mod, "ask", return_value="n"):
            buf = io.StringIO()
            with redirect_stdout(buf):
                mod.dispatch("stop")
        self.assertEqual(self.calls, [])
        with mock.patch.object(mod, "ask", return_value="y"):
            mod.dispatch("stop")
        self.assertEqual(self.calls, [["ai-stop"]])

    def test_backup_tarball_scripts_only(self):
        with tempfile.TemporaryDirectory() as td:
            bin_dir = os.path.join(td, "bin")
            dest = os.path.join(td, "backups")
            os.makedirs(bin_dir)
            for name in ("ai-menu", "ai-load", "ai_kbd.py", "other.txt"):
                with open(os.path.join(bin_dir, name), "w") as f:
                    f.write("x")
            with mock.patch.dict(os.environ, {"AI_BIN_DIR": bin_dir,
                                              "AI_BACKUP_DIR": dest}):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = mod.backup_scripts()
            self.assertEqual(rc, 0)
            tarballs = os.listdir(dest)
            self.assertEqual(len(tarballs), 1)
            with tarfile.open(os.path.join(dest, tarballs[0])) as tar:
                self.assertEqual(sorted(tar.getnames()),
                                 ["ai-load", "ai-menu", "ai_kbd.py"])


class PasteCascadeTests(unittest.TestCase):
    """Dec 30 2026: paste leftovers ("?" lines) redrew the deck over
    and over. Simulated paste over a real pipe."""

    def setUp(self):
        plain_style()

    def pipe_reader(self, data):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, data)
        os.close(write_fd)
        self.addCleanup(os.close, read_fd)
        return mod._PasteLineReader(read_fd)

    def test_ask_drains_paste_leftovers(self):
        reader = self.pipe_reader(b"?\n?\n?\n0\n")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mod.ask("> ", reader=reader), "?")
            # Leftovers drained: next prompt sees EOF, not "?" again.
            with self.assertRaises(mod.Quit):
                mod.ask("> ", reader=reader)

    def test_ask_bracketed_paste_markers_stripped(self):
        reader = self.pipe_reader(b"\x1b[200~3\x1b[201~\n")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mod.ask("> ", reader=reader), "3")

    def test_invalid_paste_shows_question_mark_once(self):
        old = mod._STDIN_READER
        mod._STDIN_READER = self.pipe_reader(b"?\n?\n?\n?\n")
        try:
            with mock.patch.object(mod, "probe_all",
                                   return_value=DOWN), \
                 mock.patch.object(mod, "get_models",
                                   return_value=[]):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = mod.main(["--plain"])
        finally:
            mod._STDIN_READER = old
        self.assertEqual(rc, 0)
        # One invalid answer -> one "?", not one per pasted line.
        self.assertEqual(buf.getvalue().count("> ?"), 1)


class KeyboardInterruptTests(unittest.TestCase):
    """Dec 31 2026: Ctrl-C at [Enter] back to menu dumped a traceback
    out of the paste reader's select(). Ctrl-C anywhere = clean quit."""

    def setUp(self):
        plain_style()

    def test_ask_reader_interrupt_becomes_quit(self):
        class Boom:
            def readline(self):
                raise KeyboardInterrupt
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(mod.Quit):
                mod.ask("> ", reader=Boom())

    def test_ask_drain_interrupt_becomes_quit(self):
        class Boom:
            def readline(self):
                return "3\n"
            def drain_lines(self):
                raise KeyboardInterrupt
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(mod.Quit):
                mod.ask("> ", reader=Boom())

    def test_pause_interrupt_is_quit(self):
        with mock.patch.object(
                mod, "ask",
                side_effect=mod.Quit):
            with self.assertRaises(mod.Quit):
                mod.pause()

    def test_main_interrupt_at_prompt_exits_clean(self):
        with mock.patch.object(mod, "probe_all", return_value=DOWN), \
             mock.patch.object(mod, "get_models", return_value=[]), \
             mock.patch.object(mod, "ask",
                               side_effect=KeyboardInterrupt):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(mod.main(["--plain"]), 0)

    def test_main_interrupt_in_dispatch_exits_clean(self):
        answers = iter(["1"])
        with mock.patch.object(mod, "probe_all", return_value=DOWN), \
             mock.patch.object(mod, "get_models", return_value=[]), \
             mock.patch.object(mod, "ask", lambda p: next(answers)), \
             mock.patch.object(mod, "dispatch",
                               side_effect=KeyboardInterrupt):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(mod.main(["--plain"]), 0)


class MainLoopTests(unittest.TestCase):
    def setUp(self):
        plain_style()

    def test_quit_and_invalid_then_quit(self):
        answers = iter(["99", "0"])
        with mock.patch.object(mod, "probe_all", return_value=DOWN), \
             mock.patch.object(mod, "get_models", return_value=[]), \
             mock.patch.object(mod, "ask", lambda p: next(answers)):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mod.main(["--plain"])
        self.assertEqual(rc, 0)
        self.assertIn("PLAY", buf.getvalue())
        self.assertIn("Quit", buf.getvalue())

    def test_number_dispatches_then_pause(self):
        answers = iter(["1", "", "q"])
        calls = []
        with mock.patch.object(mod, "probe_all", return_value=DOWN), \
             mock.patch.object(mod, "get_models", return_value=[]), \
             mock.patch.object(mod, "ask", lambda p: next(answers)), \
             mock.patch.object(mod, "run",
                               lambda argv: calls.append(list(argv)) or 0):
            with redirect_stdout(io.StringIO()):
                rc = mod.main(["--plain"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [["ai-nike"]])


class SmokeEveryPathTests(unittest.TestCase):
    """Every menu entry and submenu, mocked probes/launches only."""
    def setUp(self):
        plain_style()
        self.calls = []

    def drive(self, answers, extra=None):
        it = iter(answers)
        patches = [
            mock.patch.object(mod, "probe_all", return_value=DOWN),
            mock.patch.object(mod, "get_models", return_value=[]),
            mock.patch.object(mod, "ask", lambda p: next(it)),
            mock.patch.object(mod, "run",
                              lambda argv: self.calls.append(list(argv)) or 0),
            mock.patch.object(mod, "_tcp", return_value=False),
            mock.patch.object(mod, "_kobold", return_value=(False, None)),
        ] + (extra or [])
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = mod.main(["--plain"])
        return rc, buf.getvalue()

    def test_every_main_entry_by_number(self):
        # number -> (answers after entry, expected first argv or None)
        script = {
            1: ([], ["ai-nike"]), 2: ([], ["ai-bedtime"]),
            3: ([], None),                      # adventure: not installed
            4: ([], None),                      # picker: no models
            5: ([], None),                      # load via ai-load bin
            6: (["0"], None),                   # manage > back
            7: ([], ["ai-prompt"]),
            8: (["0"], None),                   # cards > back
            9: ([], None),                      # library: not installed
            10: ([], ["ai-gpu"]),                # doctor
            11: ([], ["ai-lights"]), 12: ([], ["ai-kbd"]),
            13: ([], ["ai-gpu"]),                # status
            14: (["0"], None),                  # services > back
            15: (["0"], None),                  # tools > back
            16: ([], None),                     # backup: no scripts here
            17: (["n"], None),                  # stop: declined
        }
        self.assertEqual(len(script), len(mod.flat_items()))
        for number, (after, argv) in script.items():
            self.calls.clear()
            with mock.patch.dict(os.environ,
                                 {"AI_BIN_DIR": "/nonexistent",
                                  "AI_LIBRARY_BIN": "ai-library-absent"}), \
                 mock.patch.object(mod.shutil, "which",
                                   return_value=None):
                rc, out = self.drive([str(number)] + after + ["", "0"])
            self.assertEqual(rc, 0, number)
            if argv:
                self.assertIn(argv, self.calls, number)

    def test_every_main_entry_by_shortcut(self):
        for _n, shortcut, _label, action in mod.flat_items():
            self.assertEqual(mod.resolve(shortcut), action)

    def test_every_submenu_entry_and_back(self):
        expected = {
            ("manage", "1"): None,              # guide prints
            ("manage", "2"): None,              # import menu, then back
            ("manage", "3"): None,              # check: picker, no models
            ("manage", "4"): ["ai-models"],
            ("cards", "1"): None,               # quick card: blank cancels
            ("cards", "2"): ["ai-makecard"],
            ("cards", "3"): ["ai-innkeeper"],
            ("cards", "4"): None,               # fine-tune: honest no
            ("tools", "1"): ["ai-import", "--missing"],
        }
        entry_number = {"manage": "6", "cards": "8", "tools": "15"}
        for (sub, num), argv in expected.items():
            self.calls.clear()
            extra_answers = ["0"] if (sub, num) == ("manage", "2") else \
                [""] if (sub, num) == ("cards", "1") else []
            rc, _out = self.drive(
                [entry_number[sub], num] + extra_answers + ["", "", "0"])
            self.assertEqual(rc, 0, (sub, num))
            if argv:
                self.assertIn(argv, self.calls, (sub, num))

    def test_quit_back_eof_from_screens(self):
        # q at main, 0 back from each submenu, EOF quits clean
        for entry in ("6", "8", "15", "14"):
            rc, _ = self.drive([entry, "0", "", "q"])
            self.assertEqual(rc, 0, entry)
        def eof(prompt):
            raise mod.Quit()
        with mock.patch.object(mod, "probe_all", return_value=DOWN), \
             mock.patch.object(mod, "get_models", return_value=[]), \
             mock.patch.object(mod, "ask", eof):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(mod.main(["--plain"]), 0)

    def test_narrow_terminal_rendering(self):
        for w in (60, 80, 200):
            with mock.patch.object(mod, "width", return_value=w):
                lines = [mod.banner()] + mod.menu_lines() + \
                    mod.header_lines(DOWN, [])[0]
                for line in lines:
                    visible = ANSI.sub("", line)
                    self.assertLessEqual(len(visible), max(w, 78), (w, line))

    def test_dead_services_no_stall_no_guess(self):
        import time as _time
        jobs = {k: (lambda: (_time.sleep(0.4), False)[1])
                for k in ("tavern", "kokoro", "innkeeper", "ollama")}
        jobs["kobold"] = lambda: (_time.sleep(0.4), (False, None))[1]
        jobs["vram"] = lambda: None
        start = _time.time()
        out = mod.probe_all(jobs=jobs)
        elapsed = _time.time() - start
        self.assertLess(elapsed, 1.5)   # parallel, not 5 x timeout serial
        self.assertEqual(out["kobold"], (False, None))


class SelfCheckTests(unittest.TestCase):
    def test_self_check_ok_when_all_present(self):
        ok, problems = mod.self_check(
            which=lambda c: "/bin/" + c,
            help_for=lambda c: "usage --adventure --mode")
        self.assertTrue(ok, problems)
        self.assertEqual(problems, [])

    def test_self_check_names_missing_and_stale(self):
        ok, problems = mod.self_check(
            which=lambda c: None if c in ("ai-library",) else "/bin/" + c,
            help_for=lambda c: "usage, no flags here")
        self.assertFalse(ok)
        text = "\n".join(problems)
        self.assertIn("ai-library", text)
        self.assertIn("STALE Adventure", text)


if __name__ == "__main__":
    unittest.main()

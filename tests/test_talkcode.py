import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
SCRIPT = ROOT / "scripts" / "talkcode.py"
tmp = tempfile.TemporaryDirectory()
os.environ["TALKCODE_HOME"] = tmp.name
import talkcode as e  # noqa: E402

FAKE = Path(tmp.name) / "fake_engine.py"      # a "voice" that appends what it is asked to say to spoken.txt (optionally slowly)
FAKE.write_text("import sys,time,os\nt=sys.stdin.buffer.read().decode()\ntime.sleep(float(os.environ.get('FAKE_DELAY','0')))\n"
                "open(os.path.join(os.environ['TALKCODE_HOME'],'spoken.txt'),'a',encoding='utf-8').write(t+'\\n')\n")
os.environ["TALKCODE_ENGINE"] = json.dumps([sys.executable, str(FAKE)])
D = Path(tmp.name)
SENTENCES = ["Sentence number %d is here and it is padded out so each group is long enough. " % i for i in range(1, 13)]
TEXT = "".join(SENTENCES)


def spoken():
    f = D / "spoken.txt"
    return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


def wait(cond, secs=15):
    t = time.time()
    while time.time() - t < secs:
        if cond():
            return True
        time.sleep(0.1)
    return False


class TalkCode(unittest.TestCase):
    def setUp(self):
        e.stop()
        for f in D.glob("*.txt"):
            if f.name != "fake_engine.py":
                f.unlink()
        (D / "pos").unlink(missing_ok=True)
        (D / "muted").unlink(missing_ok=True)
        (D / "speech.json").unlink(missing_ok=True)
        (D / "session").unlink(missing_ok=True)
        (D / "owner").unlink(missing_ok=True)
        for f in list(D.glob("ui-*.beat")) + list(D.glob("ui-*.focus")) + list(D.glob("s-*")):
            f.unlink()
        os.environ["FAKE_DELAY"] = "0"
        (D / "last.txt").write_text(TEXT, encoding="utf-8")

    def tearDown(self):
        e.stop()

    def test_clean_drops_code_links_and_symbols(self):
        out = e.clean("# Title\n```py\nprint(1)\n```\nSee https://x.io/a now. **bold**\n| a | b |")
        self.assertNotIn("print", out)
        self.assertNotIn("http", out)
        self.assertNotIn("*", out)
        self.assertIn("code omitted", out)

    def test_chunks_are_short_and_lose_nothing(self):
        cs = e.chunks(TEXT)
        self.assertTrue(all(len(c) <= 250 for c in cs))
        self.assertEqual(" ".join(cs).split(), TEXT.split())
        self.assertEqual(e.chunks("x" * 600), ["x" * 250, "x" * 250, "x" * 100])   # a word longer than a group is not dropped

    def test_reads_everything_then_forgets_position(self):
        e.read(1)
        self.assertEqual(" ".join(spoken()).split(), TEXT.split())
        self.assertFalse((D / "pos").exists())

    @unittest.skipUnless(sys.platform == "win32", "the Windows speech engine")
    def test_windows_default_voice_reports_the_word_it_is_saying(self):
        # Synthesised silently (no sound), but through the same script that speaks for real.
        voices = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                 "Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices().Count"],
                                capture_output=True, text=True, timeout=60).stdout.strip()
        if voices in ("", "0"):
            self.skipTest("no Windows voice installed on this machine")
        text = "First sentence is here. Second one now, with Árbol and café."
        (D / "gen").write_text("7")
        (D / "pos").write_text("3")
        (D / "timing.json").unlink(missing_ok=True)
        env = dict(os.environ, TALKCODE_SAPI_SILENT="1")
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", e.SAPI], input=text.encode("utf-8"),
                           env=env, capture_output=True, timeout=60)
        j = json.loads((D / "timing.json").read_text(encoding="utf-8"))
        self.assertEqual((j["gen"], j["chunk"], j["text"]), (7, 3, text), p.stderr.decode(errors="replace"))
        self.assertGreater(j["mark"][0], len(text) - 12, "the last mark should be at the final word")
        self.assertLess(j["mark"][0], len(text))

    def test_calibration_learns_speed_and_start_delays_from_timings(self):
        import random
        random.seed(1)
        def samples(cps, fresh, warm, noise=0.0):
            out = []
            for i, n in enumerate([250, 250, 120, 250, 80, 250, 250, 40, 250, 200]):
                kind = 1 if i % 4 == 0 else 0
                out.append((kind, n, n / cps + (fresh if kind else warm) + random.uniform(-noise, noise)))
            return out
        for cps, fresh, warm in [(17.0, 1.3, 0.55), (11.0, 0.4, 0.1), (28.0, 2.0, 0.9)]:   # three quite different voices and machines
            got = e.cal_fit(samples(cps, fresh, warm))
            self.assertAlmostEqual(got[0], cps, delta=cps * 0.03)
            self.assertAlmostEqual(got[1], fresh, delta=0.1)
            self.assertAlmostEqual(got[2], warm, delta=0.1)
        noisy = e.cal_fit(samples(17.0, 1.3, 0.55, noise=0.4))                              # real timings are never exact
        self.assertAlmostEqual(noisy[0], 17.0, delta=2.5)
        self.assertAlmostEqual(noisy[2], 0.55, delta=0.5)

    def test_calibration_starts_with_defaults_and_survives_odd_data(self):
        self.assertEqual(e.cal_fit([]), e.CAL_START)
        same = e.cal_fit([(0, 250, 15.0), (0, 250, 15.2), (0, 250, 14.8)])                  # all the same length: no slope to see
        self.assertTrue(5 <= same[0] <= 40 and 0 <= same[1] <= 3 and 0 <= same[2] <= 3)
        flat = e.cal_fit([(0, 250, 2.0), (0, 40, 2.0), (0, 120, 2.0)])                      # a voice whose time does not depend on length
        self.assertTrue(5 <= flat[0] <= 40)
        backwards = e.cal_fit([(0, 250, 2.0), (0, 40, 9.0), (0, 120, 5.0)])                 # longer text took less time: nonsense
        self.assertTrue(5 <= backwards[0] <= 40)

    def test_reading_records_how_this_voice_behaves_and_forgets_old_voices(self):
        (D / "calib.json").unlink(missing_ok=True)
        e.read()
        cal = json.loads((D / "calib.json").read_text(encoding="utf-8"))
        self.assertEqual(len(cal), 1)
        rows = next(iter(cal.values()))
        self.assertEqual(len(rows), len(e.chunks(TEXT)))
        self.assertEqual(rows[0][0], 1)                                                      # the first group started a fresh voice
        self.assertTrue(all(r[0] == 0 for r in rows[1:]))                                    # the rest were already warm
        for i in range(10):
            e.cal_learn("voice%d" % i, (0, 100, 5.0))
        self.assertLessEqual(len(json.loads((D / "calib.json").read_text(encoding="utf-8"))), e.CAL_VOICES)

    def test_a_reading_cut_short_by_a_stop_teaches_nothing(self):
        (D / "calib.json").unlink(missing_ok=True)
        os.environ["FAKE_DELAY"] = "2"
        e.restart()
        self.assertTrue(wait(lambda: (D / "pos").exists()), "reader never started")
        e.stop()                                                                             # cut short: its timing says nothing about the voice
        time.sleep(3.5)                                                                      # long enough for the stopped voice to have ended on its own
        self.assertFalse((D / "calib.json").exists(), "an interrupted reading was learned from")

    def test_closing_the_terminal_stops_the_voice(self):
        (D / "session").write_text("abc")
        beat = D / "ui-abc.beat"
        beat.write_text("1")                                  # the on-screen mod of that terminal is alive
        os.environ["FAKE_DELAY"] = "1.0"
        e.restart()
        self.assertTrue(wait(lambda: (D / "pos").exists()), "reader never started")
        old = time.time() - 60
        os.utime(beat, (old, old))                            # the terminal is closed: its heartbeat stops
        self.assertTrue(wait(lambda: not e.reading(), 10), "voice kept reading after the terminal closed")
        self.assertLess(len(spoken()), len(e.chunks(TEXT)))

    def test_the_voice_stops_at_once_when_the_program_that_asked_ends(self):
        owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])   # stands in for Claude Code
        try:
            (D / "owner").write_text(str(owner.pid))
            os.environ["FAKE_DELAY"] = "1.0"
            e.restart()
            self.assertTrue(wait(lambda: (D / "pos").exists()), "reader never started")
            self.assertTrue(e.reading())
            owner.kill()
            owner.wait()
            t = time.time()
            self.assertTrue(wait(lambda: not e.reading(), 3), "voice kept reading after its program ended")
            self.assertLess(time.time() - t, 3)
            self.assertLess(len(spoken()), len(e.chunks(TEXT)))
        finally:
            owner.kill()

    def test_the_owner_lookup_sees_this_process_tree(self):
        table = e.process_table()
        self.assertIn(os.getpid(), table)
        self.assertEqual(table[os.getpid()][0], os.getppid())
        self.assertIsNone(e.watch_owner())                    # no owner file: nothing to watch

    def test_a_goodbye_from_the_terminal_stops_the_voice(self):
        (D / "session").write_text("abc")
        beat = D / "ui-abc.beat"
        beat.write_text("1")
        os.environ["FAKE_DELAY"] = "1.0"
        e.restart()
        self.assertTrue(wait(lambda: (D / "pos").exists()), "reader never started")
        beat.write_text("bye")
        self.assertTrue(wait(lambda: not e.reading(), 10), "voice kept reading after the session ended")

    def test_a_stale_heartbeat_from_an_old_run_is_ignored(self):
        (D / "session").write_text("abc")
        beat = D / "ui-abc.beat"
        beat.write_text("1")
        old = time.time() - 3600
        os.utime(beat, (old, old))                            # left over from a terminal closed long ago; the mod is not running now
        e.read()
        self.assertEqual(" ".join(spoken()).split(), TEXT.split())

    def test_resume_starts_at_the_given_group(self):
        e.read(3)
        self.assertEqual(spoken(), e.chunks(TEXT)[2:])

    def test_stop_keeps_position_and_resume_continues_from_it(self):
        os.environ["FAKE_DELAY"] = "5"
        e.restart()
        self.assertTrue(wait(lambda: (D / "pos").exists()), "reader never started")
        self.assertTrue(e.stop())
        self.assertFalse(e.reading())
        self.assertTrue((D / "pos").exists(), "position must survive stop")
        n = int((D / "pos").read_text())
        os.environ["FAKE_DELAY"] = "0"
        (D / "spoken.txt").unlink(missing_ok=True)
        e.resume()
        self.assertTrue(wait(lambda: len(spoken()) == len(e.chunks(TEXT)) - n + 1), "resume did not finish")
        self.assertEqual(spoken(), e.chunks(TEXT)[n - 1:])

    def test_speech_json_follows_reading_stopped_idle(self):
        sj = D / "speech.json"

        def now():  # the file is replaced atomically; a read can still collide with the swap on Windows
            try:
                return json.loads(sj.read_text())
            except (OSError, ValueError):
                return {}

        os.environ["FAKE_DELAY"] = "5"
        e.restart()
        self.assertTrue(wait(lambda: now().get("state") == "reading"))
        s = now()
        self.assertEqual(s["chunk"], 1)
        self.assertEqual(s["total"], len(e.chunks(TEXT)))
        self.assertEqual(s["text"], e.chunks(TEXT)[0])
        e.stop()
        self.assertTrue(wait(lambda: now().get("state") == "stopped"))
        self.assertIn("elapsed", now())
        os.environ["FAKE_DELAY"] = "0"
        e.resume()
        self.assertTrue(wait(lambda: now().get("state") == "idle"))

    def test_a_key_in_one_terminal_reads_that_terminals_reply_not_the_one_in_the_background(self):
        a, b = "Terminal A says alpha alpha alpha alpha alpha alpha.", "Terminal B says bravo bravo bravo bravo bravo bravo."
        (D / "hotkeys.alive").write_text("1")                         # pretend the shortcut helper runs: hook_stop must not start one
        (D / "muted").write_text("1")                                 # replies are saved but not read yet
        for sid, text in (("aaa", a), ("bbb", b)):                    # each terminal finished a reply (B last)
            e.hook_stop(["x", "hook-stop", json.dumps({"session_id": sid, "last_assistant_message": text})])
        (D / "muted").unlink()
        os.environ["FAKE_DELAY"] = "5"
        (D / "spoken.txt").unlink(missing_ok=True)
        e.restart("aaa")                                              # A is reading in the background
        self.assertTrue(wait(lambda: e.reading()))
        self.assertEqual((D / "session").read_text(), "aaa")
        os.environ["FAKE_DELAY"] = "0"
        e.toggle("bbb")                                               # the key pressed in terminal B
        self.assertEqual((D / "session").read_text(), "bbb")
        self.assertTrue(wait(lambda: any("bravo" in x for x in spoken())), "B's reply was not read")
        self.assertTrue(wait(lambda: not e.reading()))
        self.assertFalse(any("alpha" in x for x in spoken()), "A's reply must not be read for B")
        e.toggle("bbb")                                               # same terminal again: the normal toggle
        self.assertTrue(wait(lambda: sum("bravo" in x for x in spoken()) >= 2), "toggle in its own terminal did nothing")

    def test_system_wide_shortcut_acts_on_the_terminal_that_has_the_focus(self):
        (D / "hotkeys.alive").write_text("1")
        (D / "muted").write_text("1")
        for sid, text in (("aaa", "Alpha alpha alpha alpha alpha alpha alpha."), ("bbb", "Bravo bravo bravo bravo bravo bravo bravo.")):
            e.hook_stop(["x", "hook-stop", json.dumps({"session_id": sid, "last_assistant_message": text})])
        (D / "muted").unlink()
        (D / "hotkeys.alive").unlink(missing_ok=True)
        (D / "spoken.txt").unlink(missing_ok=True)
        (D / "ui-aaa.focus").write_text("1")                          # terminal A is the one in front, though B replied last
        e.restart()                                                   # what Ctrl+Alt+R does: no terminal named
        self.assertTrue(wait(lambda: any("lpha" in x for x in spoken())), "the focused terminal's reply was not read")
        self.assertFalse(any("ravo" in x for x in spoken()))
        e.stop()
        (D / "ui-aaa.focus").unlink()
        (D / "ui-ccc.focus").write_text("1")                          # a terminal with no reply yet: nothing is read for it
        (D / "spoken.txt").unlink(missing_ok=True)
        e.restart()
        time.sleep(1)
        self.assertEqual(spoken(), [])
        (D / "ui-ccc.focus").unlink()

    def test_without_focus_info_a_reopened_terminal_does_not_get_a_closed_terminals_reply(self):
        (D / "hotkeys.alive").write_text("1")
        (D / "muted").write_text("1")
        e.hook_stop(["x", "hook-stop", json.dumps({"session_id": "old", "last_assistant_message": "Old terminal reply reply reply reply."})])
        e.hook_stop(["x", "hook-stop", json.dumps({"session_id": "new", "last_assistant_message": "Fresh terminal reply reply reply reply."})])
        (D / "muted").unlink()
        (D / "hotkeys.alive").unlink(missing_ok=True)
        (D / "session").write_text("old")                              # the closed terminal's reply is the current one
        (D / "ui-old.beat").write_text("bye")
        (D / "ui-new.beat").write_text("1")                            # the reopened terminal is alive
        self.assertEqual(e.focused_session(), "new")
        (D / "ui-old.beat").write_text("1")                            # both open and the current one is among them: keep it
        self.assertEqual(e.focused_session(), "")

    def test_replay_command_reads_the_reply_of_the_terminal_that_typed_it(self):
        (D / "hotkeys.alive").write_text("1")
        (D / "muted").write_text("1")
        for sid, text in (("aaa", "Alpha alpha alpha alpha alpha alpha alpha."), ("bbb", "Bravo bravo bravo bravo bravo bravo bravo.")):
            e.hook_stop(["x", "hook-stop", json.dumps({"session_id": sid, "last_assistant_message": text})])
        (D / "muted").unlink()
        (D / "ui-aaa.beat").write_text("1")
        (D / "ui-bbb.beat").write_text("1")
        (D / "spoken.txt").unlink(missing_ok=True)
        self.run_script("hook-prompt", stdin=json.dumps({"prompt": "/talkcode:replay", "session_id": "aaa"}))   # B replied last; A asks
        self.assertTrue(wait(lambda: any("lpha" in x for x in spoken())), "A's replay did not read A's reply")
        self.assertFalse(any("ravo" in x for x in spoken()))
        (D / "hotkeys.alive").unlink(missing_ok=True)

    def test_odd_session_ids_are_stored_cleaned_and_old_terminal_files_are_pruned(self):
        (D / "hotkeys.alive").write_text("1")
        (D / "muted").write_text("1")
        old = D / "s-gone.txt"
        old.write_text("old reply")
        t = time.time() - 3 * 86400
        os.utime(old, (t, t))
        e.hook_stop(["x", "hook-stop", json.dumps({"session_id": "thread_1/../x", "last_assistant_message": "Some reply text here."})])
        self.assertEqual((D / "session").read_text(), "thread1x")
        self.assertTrue((D / "s-thread1x.txt").exists())
        self.assertFalse(old.exists(), "a terminal's files from three days ago should be gone")
        (D / "muted").unlink()
        (D / "hotkeys.alive").unlink(missing_ok=True)

    def test_a_calibration_file_of_the_wrong_shape_does_not_stop_speech(self):
        for bad in ("[]", '{"v": [1]}', '{"v": 3}', '{"v": [[1, 2]]}'):
            (D / "calib.json").write_text(bad)
            e.cal_load()
            e.cal_fit(e.cal_load().get("v", []))
        (D / "calib.json").write_text("[]")
        e.read()
        self.assertEqual(" ".join(spoken()).split(), TEXT.split())
        (D / "calib.json").unlink(missing_ok=True)

    def test_toggle_stops_then_resumes(self):
        os.environ["FAKE_DELAY"] = "5"
        e.restart()
        self.assertTrue(wait(lambda: e.reading()))
        e.toggle()                                   # speaking -> stop
        self.assertFalse(e.reading())
        e.toggle()                                   # stopped -> resume
        self.assertTrue(wait(lambda: e.reading()))

    def test_hook_stop_reads_the_reply(self):
        payload = json.dumps({"last_assistant_message": "Hello from the hook. " * 3})
        r = subprocess.run([sys.executable, str(SCRIPT), "hook-stop"], input=payload, text=True, capture_output=True, env=os.environ, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")                # stdout of UserPromptSubmit-type hooks leaks into the conversation: keep it empty
        self.assertTrue(wait(lambda: spoken()), "hook did not speak")
        self.assertIn("Hello from the hook", " ".join(spoken()))
        (D / "hotkeys.quit").write_text("1")          # end the hotkey helper the hook started

    def test_speak_takes_json_argument_plain_stdin_and_alias_keys(self):
        run = lambda *a, **k: subprocess.run([sys.executable, str(SCRIPT), *a], text=True, capture_output=True, env=os.environ, timeout=30, **k)
        run("speak", json.dumps({"last-assistant-message": "Codex style reply."}))
        self.assertTrue(wait(lambda: any("Codex style reply" in x for x in spoken())), "argv JSON not spoken")
        (D / "spoken.txt").unlink()
        run("speak", input="Plain text on stdin.")
        self.assertTrue(wait(lambda: any("Plain text on stdin" in x for x in spoken())), "plain stdin not spoken")
        (D / "hotkeys.quit").write_text("1")

    def test_chunk_size_and_limit_are_configurable(self):
        os.environ["TALKCODE_CHUNK"], os.environ["TALKCODE_MAX_CHARS"] = "60", "100"
        try:
            self.assertTrue(all(len(c) <= 60 for c in e.chunks(TEXT)))
            self.assertLessEqual(len(e.clean(TEXT)), 100)
        finally:
            del os.environ["TALKCODE_CHUNK"], os.environ["TALKCODE_MAX_CHARS"]

    def run_script(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, text=True, capture_output=True, env=os.environ, timeout=30)

    def test_muted_reply_is_saved_but_not_spoken_and_replay_reads_it(self):
        e.set_muted(True)
        r = self.run_script("hook-stop", stdin=json.dumps({"last_assistant_message": "A reply that arrives while muted."}))
        self.assertEqual(r.stdout, "")
        time.sleep(1.5)
        self.assertEqual(spoken(), [], "muted: nothing should be spoken")
        self.assertIn("arrives while muted", (D / "last.txt").read_text(encoding="utf-8"))
        e.restart()                                    # Ctrl+Alt+R / replay must still work while muted
        self.assertTrue(wait(lambda: any("arrives while muted" in x for x in spoken())), "replay did not read the saved reply")
        (D / "hotkeys.quit").write_text("1")

    def test_hook_prompt_runs_our_slash_commands_without_a_model_call(self):
        for prompt, muted_after in (("/talkcode:mute", True), ("/talkcode:unmute", False), ("/mute", True), ("/unmute", False)):
            r = self.run_script("hook-prompt", stdin=json.dumps({"prompt": prompt}))
            out = json.loads(r.stdout)
            self.assertEqual(out["decision"], "block")          # the prompt never reaches the model
            self.assertTrue(out["reason"])
            self.assertEqual((D / "muted").exists(), muted_after, prompt)

    def test_hook_prompt_leaves_other_prompts_alone_and_prints_nothing(self):
        for prompt in ("hello", "/talkcode:mute please", "explain /mute", "/talkcode:setup", "", "/resume", "/stop", "/resume abc123"):
            r = self.run_script("hook-prompt", stdin=json.dumps({"prompt": prompt}))
            self.assertEqual((r.returncode, r.stdout), (0, ""), prompt)
            self.assertFalse((D / "muted").exists(), prompt)

    def test_reply_is_tied_to_its_terminal_session(self):
        # The follower shows a reply only in the terminal that asked for it, and another terminal's prompt must not silence it.
        os.environ["FAKE_DELAY"] = "10"                       # must outlast two hook runs even on a slow CI machine
        reply = json.dumps({"last_assistant_message": "Hello from terminal A. " * 6, "session_id": "A"})
        self.run_script("hook-stop", stdin=reply)
        sj = D / "speech.json"
        def now():
            try:
                return json.loads(sj.read_text())
            except (OSError, ValueError):
                return {}
        self.assertTrue(wait(lambda: now().get("state") == "reading"))
        self.assertEqual(now()["session"], "A")
        self.run_script("hook-prompt", stdin=json.dumps({"prompt": "hello", "session_id": "B"}))
        time.sleep(0.5)
        self.assertTrue(e.reading(), "another terminal's prompt silenced this terminal")
        self.run_script("hook-prompt", stdin=json.dumps({"prompt": "hello", "session_id": "A"}))
        self.assertTrue(wait(lambda: now().get("state") == "stopped"), "the owning terminal's prompt should silence it")

    def test_a_stop_during_reader_startup_keeps_it_silent(self):
        # The reader process takes a moment to start; a stop in that window must still win.
        g = e.gen()
        e.stop()                                                   # the user stops before the reader gets going
        e.read(1, g)                                               # the reader that was started for the old generation
        self.assertEqual(spoken(), [])

    def test_non_ascii_reply_survives_the_hook_on_any_code_page(self):
        reply = "Árbol Ýes naïve café 日本語 " * 4
        payload = json.dumps({"last_assistant_message": reply}, ensure_ascii=False).encode("utf-8")   # what Claude Code sends
        r = subprocess.run([sys.executable, str(SCRIPT), "hook-stop"], input=payload, capture_output=True, env=os.environ, timeout=30)
        self.assertEqual((r.returncode, r.stdout), (0, b""))
        self.assertTrue(wait(lambda: any("Árbol Ýes" in l and "日本語" in l for l in spoken())), "reply was garbled or dropped")

    def test_log_never_contains_reply_text_even_on_bad_input(self):
        log = D / "talkcode.log"
        log.unlink(missing_ok=True)
        secret = "confidential-merger-plan"
        payload = '{"last_assistant_message": "\\ud83d lone surrogate then %s done."}' % secret   # JSON escape for an unencodable character
        self.run_script("hook-stop", stdin=payload)
        time.sleep(1.0)
        self.assertNotIn(secret, log.read_text(encoding="utf-8") if log.exists() else "")

    def test_key_specs(self):
        self.assertEqual(e.parse_key("ctrl+alt+s"), (3, 0x53))
        self.assertEqual(e.parse_key("ctrl+alt+shift+r"), (7, 0x52))
        self.assertEqual(e.parse_key("ctrl+alt+f8"), (3, 0x77))
        for bad in ("s", "f8", "ctrl+alt+", "ctrl+alt+enter", "hyper+s", "ctrl+alt+f25"):
            self.assertIsNone(e.parse_key(bad), bad)              # a bare key would steal typing
        self.assertEqual(e.pretty("ctrl+alt+shift+s"), "Ctrl+Alt+Shift+S")
        self.assertEqual(e.pretty("ctrl+alt+f8"), "Ctrl+Alt+F8")
        os.environ["TALKCODE_KEYS"] = "ctrl+alt+k, ctrl+alt+l"
        try:
            self.assertEqual(e.key_pairs()[0], ("ctrl+alt+k", "ctrl+alt+l"))   # the user's own pair goes first
            os.environ["TALKCODE_KEYS"] = "nonsense"
            self.assertEqual(e.key_pairs(), e.DEFAULT_KEYS)
        finally:
            del os.environ["TALKCODE_KEYS"]

    def test_resume_hint_names_the_key_in_use_or_a_command(self):
        (D / "keys").unlink(missing_ok=True)
        self.assertEqual(e.keys_hint(), "/talkcode:resume")        # no helper: the command always works
        (D / "keys").write_text("Ctrl+Alt+F8|Ctrl+Alt+F9")
        self.assertEqual(e.keys_hint(), "Ctrl+Alt+F8")
        (D / "keys").write_text("none")
        self.assertEqual(e.keys_hint(), "/talkcode:resume")
        (D / "keys").unlink()

    def test_stop_and_resume_slash_commands(self):
        os.environ["FAKE_DELAY"] = "5"
        e.restart()
        self.assertTrue(wait(lambda: e.reading() and (D / "pos").exists()))
        out = json.loads(self.run_script("hook-prompt", stdin=json.dumps({"prompt": "/talkcode:stop"})).stdout)
        self.assertEqual(out["decision"], "block")
        self.assertFalse(e.reading())
        self.assertTrue((D / "pos").exists())
        os.environ["FAKE_DELAY"] = "0"
        json.loads(self.run_script("hook-prompt", stdin=json.dumps({"prompt": "/talkcode:resume"})).stdout)
        self.assertTrue(wait(lambda: not e.reading() and len(spoken()) > 0), "resume did not speak")

    @unittest.skipUnless(os.name == "nt", "RegisterHotKey is Windows-only")
    def test_helper_falls_back_when_the_usual_keys_are_taken(self):
        import ctypes
        u = ctypes.windll.user32
        held = []
        for hid, (mods, vk) in enumerate((e.parse_key(k) for pair in e.DEFAULT_KEYS[:2] for k in pair), 90):
            if u.RegisterHotKey(None, hid, mods | 0x4000, vk):
                held.append(hid)                                   # we are the "other app" that owns them
        try:
            e.spawn("hotkeys")
            self.assertTrue(wait(lambda: (D / "keys").exists(), 20), "helper never reported its keys")
            keys = (D / "keys").read_text()
            self.assertNotIn(keys.split("|")[0], ("Ctrl+Alt+S", "Ctrl+Alt+Shift+S"), "claimed a key another app holds")
            self.assertNotEqual(keys, "none")
        finally:
            (D / "hotkeys.quit").write_text("1")
            wait(lambda: not (D / "hotkeys.alive").exists(), 20)
            for hid in held:
                u.UnregisterHotKey(None, hid)

    def test_stop_never_kills_a_process_named_in_a_state_file(self):
        # Regression: PIDs are reused, so a stale PID in a file must never be killed.
        victim = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            for name in ("reader.pid", "hotkeys.pid", "alive", "gen", "pos"):
                (D / name).write_text(str(victim.pid))
            e.stop()
            e.resume()
            e.restart()
            e.stop()
            time.sleep(0.5)
            self.assertIsNone(victim.poll(), "an unrelated process was killed")
        finally:
            victim.kill()
            victim.wait()
            for name in ("reader.pid", "hotkeys.pid", "alive", "gen", "pos"):
                (D / name).unlink(missing_ok=True)

    def test_no_network_code(self):
        src = SCRIPT.read_text(encoding="utf-8")
        import re
        banned = r"^\s*(import|from)\s+(socket|ssl|urllib|http|requests|ftplib|smtplib|telnetlib|xmlrpc|asyncio)\b"
        self.assertIsNone(re.search(banned, src, re.M), "talkcode must not import network libraries")
        self.assertIsNotNone(re.search(banned, "import socket\n", re.M), "the check itself must be able to fail")

    @unittest.skipIf(sys.platform == "win32", "POSIX permissions")
    def test_stored_reply_is_owner_only(self):
        e.write_private(D / "last.txt", "secret")
        self.assertEqual(oct((D / "last.txt").stat().st_mode & 0o777), "0o600")
        self.assertEqual(oct(D.stat().st_mode & 0o777), "0o700")

    def test_clear_deletes_the_stored_reply(self):
        (D / "pos").write_text("2")
        r = subprocess.run([sys.executable, str(SCRIPT), "clear"], text=True, capture_output=True, env=os.environ, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertFalse((D / "last.txt").exists())
        self.assertFalse((D / "pos").exists())
        (D / "hotkeys.quit").unlink(missing_ok=True)

    def test_setup_keeps_the_original_backup_and_refuses_bad_json(self):
        p = D / "kb2.json"
        original = json.dumps({"bindings": [{"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor"}}]})
        p.write_text(original)
        e.setup(p)
        e.setup(p)                                    # a second run must not replace the backup with the modified file
        self.assertEqual(Path(str(p) + ".talkcode-backup").read_text(), original)
        p.write_text("{ not json")
        with self.assertRaises(SystemExit):
            e.setup(p)
        self.assertEqual(p.read_text(), "{ not json")  # untouched

    def test_setup_keeps_other_bindings(self):
        p = D / "kb.json"
        p.write_text(json.dumps({"bindings": [{"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor"}},
                                              {"context": "Global", "bindings": {"ctrl+t": "app:toggleTodos"}}]}))
        e.setup(p)
        b = json.loads(p.read_text())["bindings"]
        chat = next(x for x in b if x["context"] == "Chat")["bindings"]
        self.assertEqual(chat, {"ctrl+e": "chat:externalEditor", "space": None, "alt+d": "voice:pushToTalk"})
        self.assertEqual(len(b), 2)
        self.assertTrue(Path(str(p) + ".talkcode-backup").exists())


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""TalkCode: hear Claude Code's replies aloud, with stop / resume / restart. Python 3.8+ standard library only.

    talkcode.py hook-stop      Claude Code "Stop" hook: reads the reply aloud (JSON on stdin)
    talkcode.py speak [json|text]   the same for any agent: JSON or plain text, as an argument or on stdin
    talkcode.py hook-prompt    Claude Code "UserPromptSubmit" hook: silences the voice when you send a message
    talkcode.py toggle|restart|resume|stop     controls (the global hotkeys call these)
    talkcode.py mute|unmute|replay             turn read-aloud off/on; read the last reply (also /<name>:mute etc. in Claude Code)
    talkcode.py hotkeys        background helper for Ctrl+Alt+S (stop / resume) and Ctrl+Alt+R (restart)
    talkcode.py setup          set Claude Code's voice key to Alt+D (merges into ~/.claude/keybindings.json)
    talkcode.py say "text"     test the voice (replaces the stored reply)
    talkcode.py clear          delete the stored reply and end the hotkey helper
    talkcode.py quit           end the hotkey helper
    talkcode.py doctor         show what was detected
"""
import ctypes, hashlib, json, os, re, shlex, shutil, subprocess, sys, time
from pathlib import Path

NAME = "talkcode"                                       # plugin name: the slash commands are /<NAME>:mute etc.
WIN = sys.platform == "win32"
NOWIN = 0x08000000 if WIN else 0                       # CREATE_NO_WINDOW
DETACHED = (0x00000008 | 0x00000200 | 0x08000000) if WIN else 0   # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW


def state_dir():
    # ~/.talkcode on every OS: one place the on-screen follower can find, and outside AppData, which
    # Python from the Microsoft Store silently redirects.
    d = Path(os.environ["TALKCODE_HOME"]) if os.environ.get("TALKCODE_HOME") else Path.home() / ".talkcode"
    d.mkdir(parents=True, exist_ok=True)
    if not WIN and d.stat().st_uid == os.getuid():
        os.chmod(d, 0o700)                                # replies are stored here: owner only (a folder that is ours, whoever made it)
    return d


def write_private(path, text):
    """Atomic: write a temp file (owner-only on POSIX), then replace. A reader never sees a half-written file."""
    tmp = path.with_name("%s.%d.tmp" % (path.name, os.getpid()))
    tmp.write_text(text, encoding="utf-8")
    if not WIN:
        os.chmod(tmp, 0o600)
    for attempt in range(10):                            # Windows refuses the swap for a moment while a reader has the file open
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.02)
    os.replace(tmp, path)


def log(msg):
    try:
        with open(state_dir() / "talkcode.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n")
    except OSError:
        pass                                              # an unwritable log must never break a hook


# ---------- text ----------
def clean(text):
    text = text.encode("utf-8", "replace").decode("utf-8")   # a lone surrogate would crash the voice and put the reply in an error message
    """Make a reply speakable: no code blocks, tables, links or markdown symbols."""
    text = text[:200000]                                      # more than anyone listens to; keeps the patterns below fast
    text = re.sub(r"(?s)```.*?```", " code omitted. ", text)
    text = re.sub(r"(?m)^[ \t]*\|.*$", " ", text)
    text = re.sub(r"https?://\S+", " link ", text)
    text = re.sub(r"[#*`|>_-]", " ", text)
    return re.sub(r"[ \t]+", " ", text).strip()[:int(os.environ.get("TALKCODE_MAX_CHARS", 5000))]


def chunks(text, size=None):
    """Sentence groups of up to `size` characters (TALKCODE_CHUNK, default 250): the unit of resume."""
    size = size or int(os.environ.get("TALKCODE_CHUNK", 250))
    pat = r".{1,%d}(?:[.!?]\s|$)|.{1,%d}\s|.{1,%d}" % (size, size, size)
    return [m.strip() for m in re.findall(pat, text, re.S) if m.strip()]


# ---------- voice engine: the OS's own, reads text on stdin ----------
# Windows: the built-in speech engine, run through PowerShell as a command (not a script file, which a restricted execution
# policy would block). It speaks the text and, as the engine reports each word it is about to say, writes the character
# position to timing.json (see docs/integration.md), so the on-screen highlight follows the real voice instead of a guess.
# The model is loaded before the text arrives, so the next sentence group starts without a gap.
# The script ends by killing its own process: a normal PowerShell exit lingers 3 to 8 seconds releasing the speech engine,
# which would delay the next sentence group by that long (measured).
# TALKCODE_SAPI_SILENT=1 synthesises without playing, for the tests.
SAPI = r"""
[Console]::InputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($env:TALKCODE_SAPI_SILENT) { $s.SetOutputToNull() }
$d = if ($env:TALKCODE_HOME) { $env:TALKCODE_HOME } else { Join-Path $env:USERPROFILE '.talkcode' }
$t = [Console]::In.ReadToEnd()
function Num($n) { try { [int](Get-Content (Join-Path $d $n) -Raw) } catch { 0 } }
$g = Num 'gen'; $c = Num 'pos'
function Mark($p) {
  try {
    $j = @{ gen = $g; chunk = $c; text = $t; mark = @($p, [int64][DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()) } | ConvertTo-Json -Compress
    $f = Join-Path $d 'timing.json'; $tmp = "$f.$PID.tmp"
    [IO.File]::WriteAllText($tmp, $j, (New-Object Text.UTF8Encoding $false))
    Move-Item -Force $tmp $f
  } catch {}
}
Register-ObjectEvent $s SpeakProgress -SourceIdentifier tcp | Out-Null
Register-ObjectEvent $s SpeakCompleted -SourceIdentifier tcc | Out-Null
Mark 0
$s.SpeakAsync($t) | Out-Null
$done = $false
while (-not $done) {
  $e = Wait-Event -Timeout 2
  if (-not $e) { if ($s.State -eq 'Ready') { break } else { continue } }
  Remove-Event -EventIdentifier $e.EventIdentifier
  if ($e.SourceIdentifier -eq 'tcp') { Mark $e.SourceEventArgs.CharacterPosition } else { $done = $true }
}
[Diagnostics.Process]::GetCurrentProcess().Kill()
"""
def engine_argv():
    custom = os.environ.get("TALKCODE_ENGINE")        # your own voice, e.g. '["piper","--model","x.onnx","--output-raw"]'
    if custom:
        return json.loads(custom) if custom.lstrip().startswith("[") else shlex.split(custom, posix=not WIN)
    if WIN:
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI]
    if sys.platform == "darwin":
        return ["say"]
    for exe in ("espeak-ng", "espeak"):
        if shutil.which(exe):
            return [exe, "--stdin"]
    return None


# ---------- processes ----------
def kill_tree(pid):
    """Kill a voice process this program just started, and its children. Never call this with a PID read from a file:
    PIDs are reused, so a stale one could belong to an unrelated program."""
    if WIN:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NOWIN)
    else:
        import signal
        try:
            os.killpg(pid, signal.SIGKILL)            # the voice process is its own process group (see read)
        except OSError:
            pass


def spawn(*args):
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if WIN:
        kw["creationflags"] = DETACHED
    else:
        kw["start_new_session"] = True
    return subprocess.Popen([sys.executable, os.path.abspath(__file__), *args], **kw)


def mic_in_use():
    """Windows only: Claude's built-in voice input has the microphone open (so we must not talk over it)."""
    if not WIN:
        return False
    import winreg
    try:
        base = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged")
        for i in range(winreg.QueryInfoKey(base)[0]):
            name = winreg.EnumKey(base, i)
            if "claude" in name.lower():
                k = winreg.OpenKey(base, name)
                if winreg.QueryValueEx(k, "LastUsedTimeStart")[0] > winreg.QueryValueEx(k, "LastUsedTimeStop")[0]:
                    return True
    except OSError:
        pass
    return False


# ---------- reading, stop, resume ----------
def gen():
    """Generation counter. A reader runs only while the counter still has the value it started with, so
    stop() just increments it: no process is ever killed by a PID read from a file."""
    for attempt in range(5):
        try:
            return int((state_dir() / "gen").read_text())
        except FileNotFoundError:
            return 0
        except (OSError, ValueError):
            time.sleep(0.02)                             # caught mid-swap: look again rather than read it as "stopped"
    return 0


def publish(state, owner, force=False, **info):
    """Tell the on-screen follower what is being spoken (speech.json: state, sentence group, text, start time, speed).
    Only the reader that owns the current generation may report 'stopped' or 'idle', so a slow old reader can
    never overwrite a newer one."""
    d = state_dir()
    f = d / "speech.json"
    if state != "reading" and not force:
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("gen") != owner:
                return
        except (OSError, ValueError):
            pass
    try:
        session = (d / "session").read_text(encoding="utf-8").strip()   # which terminal's reply this is
    except OSError:
        session = ""
    try:
        write_private(f, json.dumps({"state": state, "gen": owner, "session": session, "hint": keys_hint(), "ts": int(time.time() * 1000), **info}))
    except OSError:
        pass                                             # the on-screen follower is optional: never let it break speaking


BEAT_STALE = 8   # seconds without a heartbeat from the terminal's on-screen mod before it counts as closed


def beat_file():
    """The heartbeat the on-screen mod writes once a second for this reply's session, or None."""
    try:
        sid = re.sub(r"[^A-Za-z0-9-]", "", (state_dir() / "session").read_text().strip())
    except OSError:
        return None
    return state_dir() / ("ui-%s.beat" % sid) if sid else None


def terminal_gone(f):
    """True once the terminal that asked for this reply has closed (its heartbeat stopped, or it said goodbye)."""
    try:
        return f.read_text().strip() == "bye" or time.time() - f.stat().st_mtime > BEAT_STALE
    except OSError:
        return False


SHELLS = {"bash", "sh", "zsh", "dash", "cmd", "powershell", "pwsh", "python", "python3", "pythonw", "py", "env", "timeout"}


def process_table():
    """pid -> (parent pid, program name) for every running process; {} if it cannot be read."""
    if not WIN:
        try:
            out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=5).stdout
            return {int(a): (int(b), c) for a, b, c in (l.split(None, 2) for l in out.splitlines() if l.strip())}
        except (OSError, ValueError, subprocess.SubprocessError):
            return {}

    class Entry(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("usage", ctypes.c_ulong), ("pid", ctypes.c_ulong), ("heap", ctypes.c_size_t),
                    ("module", ctypes.c_ulong), ("threads", ctypes.c_ulong), ("ppid", ctypes.c_ulong), ("pri", ctypes.c_long),
                    ("flags", ctypes.c_ulong), ("exe", ctypes.c_wchar * 260)]
    k, table = ctypes.windll.kernel32, {}
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = ctypes.c_void_p(k.CreateToolhelp32Snapshot(2, 0))
    e = Entry()
    e.size = ctypes.sizeof(Entry)
    ok = k.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        table[e.pid] = (e.ppid, e.exe)
        ok = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return table


def owner_pid():
    """The program that runs this hook, normally Claude Code itself: the first ancestor that is not a shell or Python."""
    table, pid, seen = process_table(), os.getppid(), set()
    while pid in table and pid not in seen:
        seen.add(pid)
        ppid, name = table[pid]
        base = re.sub(r"\.exe$", "", name.replace("\\", "/").rsplit("/", 1)[-1].lower())
        if base not in SHELLS and not base.startswith("python"):
            return pid
        pid = ppid
    return None


def watch_owner():
    """A function that says whether the program that asked for this reply has ended, or None if there is nothing to watch."""
    try:
        pid = int((state_dir() / "owner").read_text().strip())
    except (OSError, ValueError):
        return None
    if WIN:
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)         # SYNCHRONIZE: held open from now on, so a reused pid cannot fool us
        return (lambda: k.WaitForSingleObject(ctypes.c_void_p(h), 0) == 0) if h else None
    def alive():
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except OSError:
            return True
    return (lambda: not alive()) if alive() else None


# ---------- learning how this voice behaves, so the highlight needs no per-system guesses ----------
# Every sentence group that is read to the end gives one sample: (launched fresh?, characters, seconds from handing over the
# text to the voice process ending). Seconds = start delay + characters / speed, so groups of different lengths give both the
# voice's start delay (kept apart for a fresh launch and an already-running voice) and its speaking speed. Per voice, so a
# different voice, rate or machine is learned again by itself. Engines that report their own timing do not need this.
CAL_KEEP, CAL_VOICES = 24, 4
CAL_START = (14.0, 0.6, 0.2)     # speed (chars/s), fresh-launch delay, warm delay: used only until a voice has been timed


def cal_fit(samples):
    """(chars per second, fresh-launch delay, warm delay) from (fresh, chars, seconds) samples."""
    if not samples:
        return CAL_START
    by = {0: [], 1: []}
    for fresh, n, sec in samples:
        by[1 if fresh else 0].append((n, sec))
    num = den = 0.0
    for g in by.values():                                # the speed shows in how time grows with length, within each kind of start
        if len(g) > 1:
            mx, my = sum(n for n, _ in g) / len(g), sum(s for _, s in g) / len(g)
            num += sum((n - mx) * (s - my) for n, s in g)
            den += sum((n - mx) ** 2 for n, _ in g)
    if den > 2500 and num > 0:
        slope = num / den
    else:                                                # lengths too alike to tell speed from delay: keep the starting speed
        slope = 1.0 / CAL_START[0]                       # (a slow first start would otherwise be mistaken for slow speech)
    cps = min(40.0, max(5.0, 1.0 / slope))
    late = [CAL_START[1], CAL_START[2]]                  # [fresh launch, warm]
    for at, kind in ((0, 1), (1, 0)):                    # the delay is what is left after the speaking time
        g = by[kind]
        if g:
            late[at] = min(3.0, max(0.0, sum(s - n / cps for n, s in g) / len(g)))
    return cps, late[0], late[1]


def cal_load():
    try:
        cal = json.loads((state_dir() / "calib.json").read_text(encoding="utf-8"))
        return {k: [tuple(x) for x in v if len(x) == 3] for k, v in cal.items()}   # anything of another shape is ignored
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def cal_learn(key, sample):
    cal = cal_load()
    cal[key] = (cal.pop(key, []) + [list(sample)])[-CAL_KEEP:]   # most recently used voice goes last
    while len(cal) > CAL_VOICES:
        cal.pop(next(iter(cal)))
    write_private(state_dir() / "calib.json", json.dumps(cal))


def read(start=1, mine=None):
    """Runs in the detached reader process: speak sentence groups from `start`, recording where we are.
    `mine` is the generation the starter saw: if a stop happened while this process was still starting, it stays silent."""
    d = state_dir()
    mine = gen() if mine is None else mine
    if gen() != mine:
        return
    beat = beat_file()
    watch = beat is not None and beat.exists() and not terminal_gone(beat)   # only if the mod is running and its beat is fresh now
    warm = p = None                                    # the next sentence's voice (already loaded and waiting), and the current one
    gone = watch_owner()
    def closed(slow=True):                              # the terminal that asked for this reply has been closed
        return bool(gone and gone()) or bool(slow and watch and terminal_gone(beat))
    try:
        (d / "alive").write_text(str(mine))
        argv = engine_argv()
        if not argv:
            log("no voice engine found: install espeak-ng, or set TALKCODE_ENGINE")
            return
        cs = chunks((d / "last.txt").read_text(encoding="utf-8"))
        voice = hashlib.sha1(json.dumps(argv).encode("utf-8")).hexdigest()[:10]   # what was learned belongs to this voice
        def launch():                                   # a voice process that waits for its text on stdin
            kw = {} if WIN else {"start_new_session": True}
            return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN, **kw)

        todo = [(i, c) for i, c in enumerate(cs, 1) if i >= start]
        for n, (i, c) in enumerate(todo):
            cps, fresh_delay, warm_delay = cal_fit(cal_load().get(voice, []))   # what this voice has shown so far
            here = dict(chunk=i, total=len(cs), text=c, cps=cps)
            if closed():
                publish("idle", mine)                   # the terminal closed: nobody is listening for a resume either
                return
            if gen() != mine or mic_in_use():
                publish("stopped", mine, elapsed=0, t0=0, **here)
                return                                  # keep `pos`: resume picks up here
            (d / "pos").write_text(str(i))
            cold = warm is None
            p, warm = warm or launch(), None
            handed = time.time()
            t0 = handed + (fresh_delay if cold else warm_delay)   # when the first word is expected, from what this voice has shown
            publish("reading", mine, t0=int(t0 * 1000), **here)
            p.stdin.write(c.encode("utf-8"))
            p.stdin.close()
            if n + 1 < len(todo):
                warm = launch()                         # next sentence's voice loads while this one speaks: no gap between them
            ticks = 0
            while p.poll() is None:
                if gen() != mine or mic_in_use():
                    kill_tree(p.pid)                    # our own child, started a moment ago
                    publish("stopped", mine, t0=int(t0 * 1000), elapsed=max(0.0, round(time.time() - t0, 2)), **here)
                    return
                ticks += 1
                if closed(slow=ticks % 5 == 0):
                    kill_tree(p.pid)                    # our own child; the terminal that wanted this reading is gone
                    publish("idle", mine)
                    return
                if ticks % 3 == 0:
                    (d / "alive").write_text(str(mine))  # heartbeat for reading()
                time.sleep(0.1)
            if len(c) >= 5 and gen() == mine:            # a group read to the end, not cut short by a stop: one more sample of this voice
                cal_learn(voice, (int(cold), len(c), round(time.time() - handed, 2)))
        if gen() == mine:
            (d / "pos").unlink(missing_ok=True)         # finished: the next resume starts over
            publish("idle", mine)
    except Exception as e:
        log(f"reader error: {type(e).__name__}")
    finally:
        for child in (warm, p):                         # our own children only; poll() guards against a reused PID
            if child is not None and child.poll() is None:
                kill_tree(child.pid)
        if gen() == mine:
            (d / "alive").write_text("done")


def reading():
    f = state_dir() / "alive"
    try:
        return f.read_text() == str(gen()) and time.time() - f.stat().st_mtime < 1.5
    except OSError:
        return False


def stop():
    """Silence the voice. Returns True if it was speaking. The position stays saved for resume()."""
    was = reading()
    write_private(state_dir() / "gen", str(gen() + 1))
    return was


def start_at(n):
    d = state_dir()
    if (d / "last.txt").exists():
        write_private(d / "alive", str(gen()))             # "reading" from this moment, so a stop pressed while the reader starts is a stop
        spawn("_read", str(n), str(gen()))


def sid_of(sid):
    return re.sub(r"[^A-Za-z0-9-]", "", sid or "")


def focused_session():
    """The terminal the user is in right now, from the focus stamps each running mod keeps fresh while its window has the
    focus (ui-<session>.focus). '' when none is known (no mod, or the terminal does not report focus)."""
    best, newest = "", time.time() - 2.0
    for f in state_dir().glob("ui-*.focus"):
        try:
            if f.stat().st_mtime > newest:
                best, newest = f.name[3:-6], f.stat().st_mtime
        except OSError:
            pass
    if best:
        return best
    # No terminal reports focus. Keep the current reply if its terminal is still open; otherwise (it was closed and
    # reopened) take the newest reply among the terminals that are open now, rather than a closed terminal's.
    d = state_dir()
    live = [f.name[3:-5] for f in d.glob("ui-*.beat") if not terminal_gone(f)]
    try:
        cur = sid_of((d / "session").read_text(encoding="utf-8"))
    except OSError:
        cur = ""
    if not live or cur in live:
        return ""
    def stamp(sid):
        try:
            return (d / f"s-{sid}.txt").stat().st_mtime
        except OSError:
            return 0.0
    return max(live, key=stamp)


def focus(sid=None):
    """A key pressed in terminal `sid` (or, from a system-wide shortcut, whichever terminal has the focus): make its reply the
    current one, silencing whatever another terminal is reading. Returns "switched", "same" (it already is the current one,
    or no terminal is known), or "none" (that terminal has no reply, so there is nothing to read for it)."""
    d, sid = state_dir(), sid_of(sid) or focused_session()
    try:
        cur = sid_of((d / "session").read_text(encoding="utf-8"))
    except OSError:
        cur = ""
    if not sid or sid == cur:
        return "same"
    try:
        text = (d / f"s-{sid}.txt").read_text(encoding="utf-8")
    except OSError:
        return "none"
    stop()
    if cur:                                              # remember where the other terminal's reading was
        try:
            write_private(d / f"s-{cur}.pos", (d / "pos").read_text())
        except OSError:
            (d / f"s-{cur}.pos").unlink(missing_ok=True)
    write_private(d / "last.txt", text)
    write_private(d / "session", sid)
    for src, dst in ((f"s-{sid}.owner", "owner"), (f"s-{sid}.pos", "pos")):
        try:
            write_private(d / dst, (d / src).read_text())
        except OSError:
            (d / dst).unlink(missing_ok=True)
    publish("idle", gen(), force=True)
    return "switched"


def resume(sid=None):
    if focus(sid) == "none":
        return
    stop()
    try:
        n = int((state_dir() / "pos").read_text())
    except (OSError, ValueError):
        n = 1
    start_at(n)


def restart(sid=None):
    if focus(sid) == "none":
        return
    stop()
    start_at(1)


def toggle(sid=None):
    where = focus(sid)
    if where == "switched":                              # another terminal was current: read this one's reply
        resume()
    elif where == "same" and not stop():
        resume()


# ---------- Claude Code hooks (never print to stdout: UserPromptSubmit output is added to the conversation) ----------
def last_reply(data):
    for k in ("last_assistant_message", "last-assistant-message", "message", "text"):   # Claude Code, Codex, generic
        if data.get(k):
            return str(data[k])
    try:                                                 # fallback: newest assistant text in the transcript
        with open(data["transcript_path"], "rb") as f:   # only the tail: transcripts can be very large
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 262144))
            lines = f.read().decode("utf-8", "replace").splitlines()[-50:]
    except (KeyError, OSError, TypeError):
        return ""
    text = ""
    for line in lines:
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if o.get("type") == "assistant":
            parts = [c.get("text", "") for c in o.get("message", {}).get("content", []) if isinstance(c, dict) and c.get("type") == "text"]
            text = " ".join(parts) or text
    return text


def muted():
    return (state_dir() / "muted").exists()


def set_muted(on):
    f = state_dir() / "muted"
    if on:
        stop()
        f.write_text("1")
    else:
        f.unlink(missing_ok=True)


COMMANDS = {                                             # slash command -> (action, message shown to the user)
    "mute": (lambda sid=None: set_muted(True), "Read-aloud is off. Replies are still saved: Ctrl+Alt+R or /%s:replay reads the last one." % NAME),
    "unmute": (lambda sid=None: set_muted(False), "Read-aloud is on."),
    "replay": (lambda sid=None: restart(sid), "Reading the last reply again."),
    "stop": (lambda sid=None: stop(), "Stopped. /%s:resume continues from where you left off." % NAME),
    "resume": (lambda sid=None: resume(sid), "Resuming from where you stopped."),
}


def hook_prompt():
    """UserPromptSubmit: silence the voice. If the prompt is one of our own slash commands, run it here and block the
    prompt, so no model call (and no tokens) is spent. Prints nothing otherwise."""
    try:
        raw = "" if sys.stdin.isatty() else sys.stdin.read()
        data = json.loads(raw or "{}")
        prompt = str(data.get("prompt", "")).strip()
        mine = str(data.get("session_id") or "")
    except (ValueError, AttributeError, OSError):
        stop()
        return
    try:
        owner = (state_dir() / "session").read_text(encoding="utf-8").strip()
    except OSError:
        owner = ""
    mine, owner = sid_of(mine), sid_of(owner)
    if not (mine and owner and mine != owner):          # another terminal's prompt leaves this terminal's voice alone
        stop()
    m = re.fullmatch(r"/(?:%s:(mute|unmute|replay|stop|resume)|(mute|unmute|replay))" % re.escape(NAME), prompt)
    # ponytail: bare /resume and /stop are not ours (Claude Code has its own /resume), so only the namespaced form is taken
    if m:
        action, message = COMMANDS[m.group(1) or m.group(2)]
        action(mine)
        print(json.dumps({"decision": "block", "reason": message}))


def payload(argv):
    """The reply to speak: JSON or plain text, from the first argument or from stdin."""
    raw = argv[2] if len(argv) > 2 else ("" if sys.stdin.isatty() else sys.stdin.read())
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {"text": str(data)}
    except ValueError:
        return {"text": raw}


def hook_stop(argv):
    data = payload(argv)
    text = clean(last_reply(data))
    if not text:
        return
    stop()
    d = state_dir()
    write_private(d / "last.txt", text)                  # always kept, so replay works even while muted
    write_private(d / "session", sid_of(str(data.get("session_id") or "")))
    pid = owner_pid()                                    # who to watch: the voice stops the moment this program ends
    sid = sid_of(data.get("session_id"))
    for f in list(d.glob("s-*")) + list(d.glob("ui-*")):    # files of terminals that have long been closed
        try:
            if time.time() - f.stat().st_mtime > 2 * 86400:
                f.unlink()
        except OSError:
            pass
    if sid:                                              # each terminal keeps its own reply, so its own keys can reread it
        write_private(d / f"s-{sid}.txt", text)
        (d / f"s-{sid}.pos").unlink(missing_ok=True)
    if pid:
        write_private(d / "owner", str(pid))
        if sid:
            write_private(d / f"s-{sid}.owner", str(pid))
    else:
        (d / "owner").unlink(missing_ok=True)
    (d / "pos").unlink(missing_ok=True)
    publish("idle", gen(), force=True)                   # a new reply: clear the follower (a reader overrides this)
    if not muted():
        start_at(1)
    try:
        helper_running = time.time() - (d / "hotkeys.alive").stat().st_mtime < 90
    except OSError:
        helper_running = False
    if not helper_running:
        spawn("hotkeys")


# ---------- global hotkeys (a small helper that ends itself when idle) ----------
# A shortcut belongs to whichever program registered it first, and no program can take one back. So instead of fighting,
# try each pair in turn and use the first that is free. TALKCODE_KEYS="stop_key,restart_key" (e.g. "ctrl+alt+k,ctrl+alt+l") goes first.
DEFAULT_KEYS = [("ctrl+alt+s", "ctrl+alt+r"), ("ctrl+alt+shift+s", "ctrl+alt+shift+r"), ("ctrl+alt+f8", "ctrl+alt+f9")]


def key_pairs():
    mine = [tuple(k.strip().lower() for k in os.environ.get("TALKCODE_KEYS", "").split(","))]
    return (mine if len(mine[0]) == 2 and all(mine[0]) else []) + DEFAULT_KEYS


def parse_key(spec):
    """'ctrl+alt+shift+s' -> (Windows modifier bits, virtual-key code), or None if it is not a valid combination."""
    parts = spec.split("+")
    bits = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}
    if len(parts) < 2 or any(m not in bits for m in parts[:-1]):
        return None                                      # at least one modifier: a bare letter would steal typing
    key = parts[-1]
    if len(key) == 1 and key.isalnum():
        return sum(bits[m] for m in parts[:-1]), ord(key.upper())
    f = re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", key)
    return (sum(bits[m] for m in parts[:-1]), 0x6F + int(f.group(1))) if f else None


def pretty(spec):
    return "+".join(p.upper() if len(p) == 1 else p.capitalize() for p in spec.split("+"))


def keys_hint():
    """What to tell the user to press to resume: the shortcut actually claimed, or the slash command that always works."""
    try:
        first = (state_dir() / "keys").read_text(encoding="utf-8").split("|")[0].strip()
    except OSError:
        first = ""
    return first if first and first != "none" else "/%s:resume" % NAME


def hotkeys():
    d = state_dir()
    quit_file = d / "hotkeys.quit"
    quit_file.unlink(missing_ok=True)                    # a request meant for an earlier helper
    (d / "hotkeys.alive").write_text("1")                # claim the job first: a second Stop right behind this one starts no second helper

    def safe(action):                                    # one failed key press must not end the helper
        def run():
            try:
                action()
            except Exception as e:
                log(f"shortcut error: {type(e).__name__}")
        return run
    on_toggle, on_restart = safe(toggle), safe(restart)

    def housekeeping():
        """Heartbeat for hook-stop; True when the helper should end (asked to quit, or no reply for 12 hours)."""
        (d / "hotkeys.alive").write_text("1")
        try:
            return time.time() - (d / "last.txt").stat().st_mtime > 12 * 3600
        except OSError:
            return True

    try:
        if WIN:                                          # RegisterHotKey: no dependency, no polling of the keyboard
            import ctypes.wintypes as wt
            u = ctypes.windll.user32
            claimed = None
            for stop_k, restart_k in key_pairs():
                a, b = parse_key(stop_k), parse_key(restart_k)
                if a and b and u.RegisterHotKey(None, 1, a[0] | 0x4000, a[1]):      # 0x4000: no auto-repeat
                    if u.RegisterHotKey(None, 2, b[0] | 0x4000, b[1]):
                        claimed = (stop_k, restart_k)
                        break
                    u.UnregisterHotKey(None, 1)
                log("%s / %s is taken by another app or helper" % (stop_k, restart_k))
            if not claimed:
                write_private(d / "keys", "none")
                log("no free shortcut: use /%s:stop, /%s:resume and /%s:replay instead, or set TALKCODE_KEYS" % (NAME, NAME, NAME))
                return
            write_private(d / "keys", "%s|%s" % (pretty(claimed[0]), pretty(claimed[1])))
            msg, last = wt.MSG(), 0.0
            while not quit_file.exists():
                while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == 0x312:
                        on_toggle() if msg.wParam == 1 else on_restart()
                if time.time() - last > 30:
                    last = time.time()
                    if housekeeping():
                        break
                time.sleep(0.05)
            for hid in (1, 2):
                u.UnregisterHotKey(None, hid)
        else:
            # ponytail: pynput is the only optional dependency. macOS asks for Accessibility permission; Wayland is unsupported.
            try:
                from pynput import keyboard
            except ImportError:
                log("hotkeys need pynput: pip install pynput (without it, use the commands in the README)")
                return
            stop_k, restart_k = key_pairs()[0]
            pn = lambda spec: "+".join(("<%s>" % p if len(p) > 1 else p) for p in spec.split("+"))
            write_private(d / "keys", "%s|%s" % (pretty(stop_k), pretty(restart_k)))
            listener = keyboard.GlobalHotKeys({pn(stop_k): on_toggle, pn(restart_k): on_restart})
            listener.start()
            last = 0.0
            while listener.is_alive() and not quit_file.exists():
                if time.time() - last > 30:
                    last = time.time()
                    if housekeeping():
                        break
                time.sleep(0.5)
            listener.stop()
    finally:
        quit_file.unlink(missing_ok=True)
        (d / "hotkeys.alive").unlink(missing_ok=True)
        (d / "keys").unlink(missing_ok=True)


# ---------- setup / diagnostics ----------
def setup(path=None):
    """Move Claude Code's voice key from Space to Alt+D, keeping every other binding."""
    p = Path(path) if path else Path.home() / ".claude" / "keybindings.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {
            "$schema": "https://www.schemastore.org/claude-code-keybindings.json",
            "$docs": "https://code.claude.com/docs/en/keybindings", "bindings": []}
        if not isinstance(data.get("bindings"), list):
            raise ValueError("no 'bindings' list")
    except (ValueError, AttributeError) as e:
        raise SystemExit(f"{p} is not valid keybindings JSON ({e}). Nothing was changed; fix or remove the file and run setup again.")
    backup = Path(str(p) + ".talkcode-backup")
    if p.exists() and not backup.exists():               # keep the ORIGINAL, never overwrite it with a modified copy
        shutil.copyfile(p, backup)
    chat = next((b for b in data["bindings"] if b.get("context") == "Chat"), None)
    if chat is None:
        chat = {"context": "Chat", "bindings": {}}
        data["bindings"].append(chat)
    chat["bindings"].update({"space": None, "alt+d": "voice:pushToTalk"})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return p


def doctor():
    eng = engine_argv()
    print(f"python {sys.version.split()[0]} on {sys.platform}")
    print("voice engine:", eng[0] if eng else "NONE (install espeak-ng, or set TALKCODE_ENGINE)")
    kb = Path.home() / ".claude" / "keybindings.json"
    print("voice key Alt+D:", "set" if kb.exists() and "alt+d" in kb.read_text(encoding="utf-8") else "not set (run: talkcode.py setup)")
    print("read-aloud:", "OFF (muted)" if muted() else "on")
    print("state dir:", state_dir())


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "doctor"
    if cmd == "_read":
        read(int(argv[2]), int(argv[3]) if len(argv) > 3 else None)
    elif cmd in ("hook-stop", "speak"):
        hook_stop(argv)
    elif cmd == "hook-prompt":
        hook_prompt()
    elif cmd in ("mute", "unmute", "replay", "stop", "resume"):             # same actions as the slash commands (and the fallback for them)
        action, message = COMMANDS[cmd]
        action()
        print(message)
    elif cmd in ("toggle", "restart"):
        globals()[cmd](argv[3] if len(argv) > 3 and argv[2] == "--session" else None)
    elif cmd == "hotkeys":
        hotkeys()
    elif cmd == "setup":
        print("voice key set to Alt+D in", setup(), "- restart Claude Code, then run /voice if voice is not on yet")
    elif cmd == "say":
        stop()
        write_private(state_dir() / "last.txt", clean(" ".join(argv[2:]) or "TalkCode is working."))
        (state_dir() / "pos").unlink(missing_ok=True)
        start_at(1)
    elif cmd == "clear":                                 # forget the stored reply and end the hotkey helper
        stop()
        for f in ("last.txt", "pos", "speech.json", "session", "cps", "owner", "timing.json"):
            (state_dir() / f).unlink(missing_ok=True)
        for f in list(state_dir().glob("ui-*")) + list(state_dir().glob("s-*")):
            f.unlink(missing_ok=True)
        if (state_dir() / "hotkeys.alive").exists():
            write_private(state_dir() / "hotkeys.quit", "1")
        print("stored reply deleted")
    elif cmd == "quit":                                  # end the hotkey helper
        if (state_dir() / "hotkeys.alive").exists():
            write_private(state_dir() / "hotkeys.quit", "1")
    else:
        doctor()


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout):                # Claude Code sends UTF-8; the Windows default code page would garble it
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    try:
        main(sys.argv)
    except Exception as e:                               # a hook must never break Claude Code
        log(f"error: {type(e).__name__}")

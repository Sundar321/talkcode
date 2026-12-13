# TalkCode

**Talk to your terminal. It talks back.**

Hands-free voice for Claude Code. TalkCode reads each reply aloud when Claude finishes, and lets you stop, resume and restart it from the keyboard. It runs entirely on your machine.

![TalkCode: voice input with Alt+D, replies read aloud word by word, stop, resume and restart](assets/demo.gif)

Narrated versions with sound (about 1.5 minutes): [widescreen 1920x1080](assets/talkcode-demo-horizontal.mp4) and [vertical 1080x1920 for phones and social](assets/talkcode-demo-vertical.mp4).

<sub>Illustrated walkthrough, not a screen recording. The commands and shortcuts are the real ones, and the voice that reads the reply in the video is a Piper neural voice added for the demo. TalkCode itself uses your system's own voice by default; built-in neural voices are on the roadmap.</sub>

## Features

- **Read aloud.** Every reply is spoken when Claude finishes. Code blocks, tables and links are skipped so it sounds like speech.
- **Stop and resume.** `Ctrl+Alt+S` stops the voice. Press it again to continue from the sentence you stopped at.
- **Restart.** `Ctrl+Alt+R` reads the reply again from the beginning.
- **Follow along.** While a reply is read, the word being spoken is highlighted in Claude orange inside the reply itself, so you can see where you are. Bold, inline code, headings, bullets and indents are kept. Tables and code blocks are not read and are left exactly as Claude Code draws them. Stop it and the highlight stays put, with a note to press `Ctrl+Alt+S` to resume. It shows only in the terminal that asked for the reply, never in your other sessions. Links inside a block being read are shown as plain text. The word is an estimate from speaking speed and can drift by a word or two; the sentence is exact. On Windows the built-in voice reports each word as it is spoken, so the highlight stays in step. Elsewhere it is an estimate that TalkCode learns from your voice: it times each sentence group it reads and works out that voice's start delay and speaking speed, so it settles after the first reply and re-learns by itself if you change voice or speech rate. In a test with a neural voice it stayed within about a second. Any voice that reports its own timing (see [docs/integration.md](docs/integration.md)) makes it exact.
- **Voice input key.** `Alt+D` starts and stops Claude's built-in voice input, so Space stays free for typing. Claude's own speech-to-text is not replaced or modified.
- **Quiet when you want it.** `/talkcode:mute` turns read-aloud off and `/talkcode:unmute` turns it back on. Replies are still saved while muted, so `Ctrl+Alt+R` (or `/talkcode:replay`) reads the last one whenever you ask.
- **Silent when you act.** Sending a message silences the voice immediately. Closing the terminal or exiting Claude Code silences it too, within a fraction of a second.
- **Customisable.** Use any text-to-speech voice, tune chunk size and length, or drive it from any other coding agent. See [docs/integration.md](docs/integration.md).

## Install

```
/plugin marketplace add Sundar321/talkcode
/plugin install talkcode@talkcode
/talkcode:setup
```

Restart Claude Code. Run `/voice` if voice input is not enabled yet.

Requirements: Python 3.8 or newer on your PATH. Linux also needs `espeak-ng`.

## Shortcuts

| Shortcut | Action |
|---|---|
| `Alt+D` | Start / stop Claude's voice input |
| `Alt+S` / `Alt+R` | In the terminal you are typing in: stop or resume, reread, **that terminal's own reply** (works while another terminal is reading) |
| `Ctrl+Alt+S` | Stop reading; press again to resume where you stopped. Acts on the reply of the terminal that has the focus (Claude Code reports which one that is); if no terminal reports focus, on the most recent reply |
| `Ctrl+Alt+R` | Restart the reply from the beginning |

| Slash command | Action |
|---|---|
| `/talkcode:mute` | Turn read-aloud off. Replies are still saved. |
| `/talkcode:unmute` | Turn read-aloud on. |
| `/talkcode:replay` | Read the last reply again, even while muted. |
| `/talkcode:stop` | Stop reading. Works without any shortcut. |
| `/talkcode:resume` | Continue from where you stopped. Works without any shortcut. |
| `/talkcode:update` | Update TalkCode to the newest version, then restart Claude Code. |

The same actions are available from the command line, so they can be bound to any shortcut tool:
`python scripts/talkcode.py toggle | resume | restart | stop | mute | unmute | replay`

## Updating

Claude Code keeps a copy of the plugin, so a new version reaches you only when you update:

```
/talkcode:update
```

then restart Claude Code. (Or run `/plugin marketplace update talkcode` and `/plugin update talkcode@talkcode`.) After you restart, TalkCode shows one line saying what changed, taken from [CHANGELOG.md](CHANGELOG.md) with no network use. To also be told when an update is available, set `TALKCODE_UPDATE_CHECK=1`.

## Security and privacy

- Runs locally. No account, no API key, no telemetry. TalkCode makes no network request at all unless you opt in to the update check (`TALKCODE_UPDATE_CHECK=1`), which fetches the public `CHANGELOG.md` from GitHub once per session and sends nothing about you.
- Uses the operating system's own speech engine unless you configure another.
- No administrator rights and no dependencies beyond the Python standard library. The whole implementation is one readable file, `scripts/talkcode.py`.
- Hooks add nothing to the conversation and never block Claude: any failure is logged and ignored. The one thing a hook prints is a short reply to TalkCode's own slash commands. Where Claude Code lets a hook handle a prompt, those commands spend no tokens; otherwise a one-line command file runs the same action through the model.
- The reply being read is stored locally so it can be resumed: owner-only permissions on macOS and Linux, each terminal keeps its own last reply, files older than two days are deleted automatically, and `python scripts/talkcode.py clear` removes them all. Reply text is never passed on a command line or written to the log.
- TalkCode only ends voice processes it started itself. The shortcut helper exits after 12 hours without a reply, or on `talkcode.py quit`.
- `/talkcode:setup` edits only `~/.claude/keybindings.json`. It merges with your existing bindings, keeps the original as `.talkcode-backup`, and refuses to touch a file that is not valid JSON.

See [SECURITY.md](SECURITY.md) for the threat model and how to report a vulnerability.

## Platform support

| | Windows | macOS | Linux |
|---|---|---|---|
| Read aloud, stop, resume, restart | Tested | Automated tests only | Automated tests only |
| Global shortcuts | Built in | Needs `pip install pynput` and Accessibility permission | Needs `pip install pynput` (X11) |
| Stops when voice input opens the microphone | Implemented, not yet verified | Not yet | Not yet |
| Highlight follows the voice | Exact: the speech engine reports each word | Learned estimate | Learned estimate |

"Automated tests only" means the logic runs in CI on that system but has not been verified by ear. Reports and fixes are welcome.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `TALKCODE_ENGINE` | Command that reads text on stdin (your own voice) | OS voice |
| `TALKCODE_CHUNK` | Characters per resume step | 250 |
| `TALKCODE_MAX_CHARS` | Longest reply to read | 5000 |
| `TALKCODE_KEYS` | Your own stop and restart shortcuts, tried first: `stop_key,restart_key` such as `ctrl+alt+k,ctrl+alt+l` (modifiers plus a letter, digit or F1-F24) | none |
| `TALKCODE_UPDATE_CHECK` | Set to `1` to show a one-line notice when a newer version is published (one request to GitHub per session) | off |
| `TALKCODE_HOME` | Where state and logs are kept | `~/.talkcode` |

## Troubleshooting

`python scripts/talkcode.py doctor` prints the detected voice, key setup and state folder. Errors are logged to `talkcode.log` in that folder (`~/.talkcode`).

A shortcut belongs to whichever program registered it first, and no program can take one back, so TalkCode does not try to. If `Ctrl+Alt+S` and `Ctrl+Alt+R` are already used by another program, TalkCode claims the next free pair automatically (`Ctrl+Alt+Shift+S` and `Ctrl+Alt+Shift+R`, then `Ctrl+Alt+F8` and `Ctrl+Alt+F9`) and the "Stopped" note shows the keys it is actually using. To choose your own, set `TALKCODE_KEYS`. If none can be claimed, `/talkcode:stop`, `/talkcode:resume` and `/talkcode:replay` do the same things with no shortcut at all. The log (`~/.talkcode/talkcode.log`) records which keys were taken.

There is one voice. The shortcuts act on the reply of the terminal you are in (Claude Code reports which window has the focus; if none does, they use the current reply, or the newest one among your open terminals); the highlight and the "Stopped" note appear only in the terminal that asked for that reply, and a prompt typed in another terminal does not stop it.

## Known limitations

- One voice, one reply slot. If two terminals finish replies at nearly the same time, the later reply replaces the earlier one, and `/talkcode:replay` or the shortcuts act on whichever came last.
- Two shortcut helpers can occasionally start together if two replies finish in the same instant; the second claims the next free key pair. Harmless, and both end on their own.
- If Claude's voice input holds the microphone (Windows), TalkCode stays quiet and stops itself on purpose. The detection is unverified on other systems, and a stale microphone flag can keep it quiet until the flag clears.
- The voice stops when the program that asked for the reply (Claude Code) ends. TalkCode finds that program by looking up the process that runs its hook, which is verified on Windows only; on macOS and Linux it uses `ps` and is untested. A heartbeat from the on-screen mod is a backup that stops it after about 8 seconds. If neither applies, run `python scripts/talkcode.py stop`.
- A voice engine that hangs is not timed out. Run `python scripts/talkcode.py stop`.
- Replies over 5000 characters are cut off before reading; an unclosed code fence is treated as code; hyphens and underscores are dropped from spoken words.
- While a paragraph or list is highlighted it is redrawn by TalkCode, so fine details such as link styling can differ slightly until reading ends. The highlighted word can be off by a word or two.
- The log (`talkcode.log`) records errors only, never reply text, but it is not rotated.
- Not yet verified by a person: macOS and Linux behaviour, non-ASCII text through the Windows voice engine, and Claude Code versions other than the one this was built against.

## Contributing

```
python -m unittest discover -s tests -v
```

See [AGENTS.md](AGENTS.md) for the design constraints. For every release, raise `version` in `.claude-plugin/plugin.json` (installed copies only refresh when it changes) and add one line to `CHANGELOG.md`.

## License

MIT

## Credits

The voices in the demo videos were made with [Piper](https://github.com/rhasspy/piper) (not used by TalkCode itself). The narrator is the `ljspeech` voice, trained on the public-domain LJ Speech dataset. The reply voice is `hfc_female`; its training data is described in its model card in the [Piper voices repository](https://huggingface.co/rhasspy/piper-voices), and the Hi-Fi TTS dataset (NVIDIA) is released under CC BY 4.0.

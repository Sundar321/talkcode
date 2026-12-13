# Integration and customisation guide

TalkCode is a small command-line tool plus two hooks. Anything that can run a command can drive it, so it is not tied to Claude Code. This page is the contract.

## Commands

All commands are `python scripts/talkcode.py <command>`.

| Command | Effect |
|---|---|
| `speak [json\|text]` | Read a reply aloud, replacing any reply being read. Input is the first argument, or stdin if there is none. |
| `hook-stop` | Same as `speak`, named for Claude Code's `Stop` hook. |
| `hook-prompt` | Stop the voice. For "user sent a message" hooks. Also answers the plugin's own slash commands (`/talkcode:mute`, `/talkcode:unmute`, `/talkcode:replay`, `/talkcode:stop`, `/talkcode:resume`; bare `/mute`, `/unmute`, `/replay` too, never bare `/stop` or `/resume`) by printing a JSON block decision, so the prompt never reaches the model. Prints nothing for any other prompt. |
| `mute` | Turn read-aloud off. New replies are still saved. |
| `unmute` | Turn read-aloud on. |
| `replay` | Read the saved reply from the beginning, even while muted. |
| `stop` | Stop the voice. The position is kept. |
| `resume` | Continue from the saved position, or from the start if none. |
| `toggle` | Stop if speaking, otherwise resume. |
| `restart` | Read the current reply from the beginning. |
| `say [text]` | Speak a test phrase (replaces the stored reply). |
| `clear` | Delete the stored reply and end the shortcut helper. |
| `quit` | End the shortcut helper. It also ends itself after 12 hours without a reply. |
| `hotkeys` | Run the global-shortcut helper (started automatically by `speak`). |
| `setup` | Set Claude Code's voice key to Alt+D (merges `keybindings.json`). |
| `doctor` | Print the detected voice, key setup and state folder. |

## Input format

`speak` accepts either plain text or JSON. For JSON, the first non-empty field wins:

`last_assistant_message`, `last-assistant-message`, `message`, `text`

Claude Code's `Stop` hook sends `last_assistant_message`. If that is missing it falls back to `transcript_path` and reads the newest assistant text from the transcript.

Guarantees, so it is safe in any hook chain: always exits 0, prints nothing to stdout (the only exception is `hook-prompt` answering its own slash commands), returns immediately (speech runs in a detached process), and a new reply replaces the old one.

## Use a different voice

Set `TALKCODE_ENGINE` to a command that reads UTF-8 text on stdin, speaks it, and exits. It is run once per sentence group and killed on stop. Give a JSON array (recommended) or a plain command line:

```
TALKCODE_ENGINE='["say","-v","Samantha"]'
```

Pipelines need a wrapper script because commands are not run through a shell. A neural voice with [Piper](https://github.com/rhasspy/piper), where `speak.sh` pipes stdin to Piper and then to an audio player:

```
TALKCODE_ENGINE='["/path/to/speak.sh"]'
```

To add a built-in engine, extend `engine_argv()` in `scripts/talkcode.py`.

## Other coding agents

Any agent with an end-of-turn command hook can use `speak`; any agent with a "user submitted a prompt" hook can use `hook-prompt` or `stop`.

Claude Code (shipped in `hooks/hooks.json`):

```json
{ "hooks": {
  "Stop":             [{ "hooks": [{ "type": "command", "command": "bash \"${CLAUDE_PLUGIN_ROOT}/hooks/run.sh\" hook-stop" }] }],
  "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "bash \"${CLAUDE_PLUGIN_ROOT}/hooks/run.sh\" hook-prompt" }] }]
} }
```

Codex CLI and similar agents that call a program at the end of a turn and pass a JSON payload as the last argument: point the notification command at `speak`. This is untested; check your agent's documentation for the payload field name and file an issue if it is not in the list above.

```
notify = ["python", "/path/to/talkcode/scripts/talkcode.py", "speak"]
```

Agents without hooks but with a shell tool can be told to speak a summary themselves. Add this to the agent's instruction file (`AGENTS.md`, `CLAUDE.md`, and so on):

```
When you finish a task, run: python /path/to/talkcode/scripts/talkcode.py speak "<one-sentence summary>"
```

## Files

Kept in the state folder (`TALKCODE_HOME`, default `~/.talkcode`):

| File | Content |
|---|---|
| `last.txt` | The cleaned reply being read |
| `pos` | 1-based index of the sentence group being read; removed when a reply finishes |
| `session` | Session id of the terminal whose reply is in `last.txt` (from the hook's `session_id`). Another session's prompt does not silence this reply. |
| `muted` | Present while read-aloud is off |
| `speech.json` | What is being spoken now, for on-screen followers: `state` (`reading`, `stopped`, `idle`), `session` (the agent session that asked for the reply; followers must ignore other sessions), `hint` (what to press to resume), `chunk`, `total`, `text`, `t0` (epoch ms), `cps`, `elapsed`. Replaced atomically. The bundled Claude Code mod (`hooks/register.tsx`) reads it; other agents can too. |
| `cps` | Measured speaking speed in characters per second |
| `gen` | Counter that `stop` increments; the reader ends when it changes |
| `keys` | The stop and restart shortcuts the helper actually claimed (`Stop|Restart`), or `none`. Present only while the helper runs. |
| `timing.json` | Optional, written by a voice engine (not by TalkCode) so the highlight follows real playback instead of an estimate from speaking speed: `gen` and `chunk` (copy them from the `gen` and `pos` files when the text arrives), `text` (exactly what the engine received), and either `sent`, a list of `[first character, end character, start in epoch ms, length in ms]` added as each sentence starts playing, or `mark`, `[character, epoch ms]` rewritten each time the voice begins a word (the Windows speech engine reports this, and TalkCode's own Windows voice writes it). The highlight uses it only when `gen`, `chunk` and `text` match the reading in `speech.json`; otherwise, and for engines that write none, it estimates. |
| `calib.json` | What TalkCode has learned about each voice it has used (the four most recent): for every sentence group read to the end, whether the voice was freshly launched, the characters, and the seconds from handing over the text to the voice ending. From these it fits the voice's start delay and speaking speed, which place the highlight when the voice reports no timing of its own. Safe to delete; it is learned again. |
| `owner` | Process id of the program that ran the hook for the reply (the first ancestor that is not a shell or Python). The reader holds it open and stops within a tenth of a second of its ending, so closing the terminal silences the voice. |
| `alive`, `hotkeys.alive` | Heartbeats of the reader and the shortcut helper |
| `ui-<session>.beat` | Written once a second by the on-screen mod while its terminal is open, and set to `bye` when the session ends. The reader stops itself if the beat of the reply's session goes quiet for 8 seconds, which is how closing a terminal silences the voice. Ignored if the file is missing or already stale when reading starts, so agents without a follower are unaffected. |
| `talkcode.log` | Errors only. Never contains reply text. |

## Shortcuts

Windows registers `Ctrl+Alt+S` and `Ctrl+Alt+R` natively, falling back to other pairs if they are taken (see `TALKCODE_KEYS` in the README). macOS and Linux use `pynput` if installed. To use other keys, bind your own shortcut tool to the `toggle` and `restart` commands.

`s-<session>.txt|owner|pos` keep each terminal's own reply, and `ui-<session>.focus` is touched about twice a second while that terminal's window has the focus; system-wide shortcuts act on the terminal with the freshest focus stamp.

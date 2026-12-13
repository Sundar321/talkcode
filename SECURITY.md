# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately through the repository's **Security > Report a vulnerability** page (GitHub private vulnerability reporting). Do not open a public issue. Include the version, operating system, and steps to reproduce. We aim to acknowledge reports within 5 working days.

## What TalkCode touches

| Asset | How it is handled |
|---|---|
| Claude's reply text | Received from the agent's hook, cleaned, and stored in `last.txt` in the state folder so it can be resumed, and kept per terminal as `s-<session>.txt` so each terminal's shortcuts read its own reply. `last.txt` is replaced by the next reply; the per-terminal files are deleted after two days. `timing.json` (voice engines that report timing) holds the sentence being spoken. All are deleted by `talkcode.py clear`. On macOS and Linux the folder is `0700` and the file `0600`. On Windows it lives in the user profile (`~/.talkcode`). The same sentence group is also in `speech.json` while it is spoken, so the on-screen follower can show it; it is removed by `clear` too. |
| Text on the command line | Never. Reply text is passed to the voice engine on stdin only, so it does not appear in process listings. |
| Network | None by default. The Python code imports no networking library (enforced by a test). Only if you set `TALKCODE_UPDATE_CHECK=1`, the on-screen mod fetches the public `CHANGELOG.md` from GitHub once per session. The default voices are the operating system's own. |
| The conversation | Hooks add nothing to it. The only output is a short block decision for TalkCode's own slash commands, matched exactly (`/talkcode:mute`, `/talkcode:unmute`, `/talkcode:replay`, `/talkcode:stop`, `/talkcode:resume`; the bare `/mute`, `/unmute` and `/replay` also work, but bare `/stop` and `/resume` are never taken because Claude Code has its own `/resume`); any other prompt, including ones that merely contain those words, is never touched. |
| Microphone | Never opened by TalkCode. On Windows it only reads the OS flag that says whether Claude's voice input is using it. |
| Other files | Only `~/.claude/keybindings.json`, and only when you run `setup`. It is merged, never replaced, the original is backed up once, and invalid JSON aborts without writing. |
| Processes | TalkCode only ends voice processes it started itself. It never kills a process by a PID read from a file. |

## Threat model

In scope: untrusted text in a reply (it is only ever spoken, never executed or put on a command line), malformed hook input, stale or tampered state files, unexpected `keybindings.json` content, and runaway background processes (the hotkey helper exits after 12 hours without a reply, or on `talkcode.py quit`).

Out of scope: an attacker who can already run code as your user. Such an attacker can read the stored reply and your other files regardless of TalkCode. The voice engine you configure with `TALKCODE_ENGINE` is a command you choose and runs with your privileges.

## Supply chain

- No runtime dependencies. `pynput` is an optional, separately installed extra on macOS and Linux for global shortcuts.
- CI runs with read-only repository permissions, and Dependabot keeps the pinned GitHub Actions current.
- Before adopting in a regulated environment, pin the workflow actions to commit SHAs and review `scripts/talkcode.py` (one file).

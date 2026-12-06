# Notes for coding agents working in this repository

TalkCode reads coding-agent replies aloud, with stop, resume and restart. Everything lives in `scripts/talkcode.py`. The integration contract is in `docs/integration.md`.

## Constraints

- Python 3.8+ standard library only. The one optional dependency is `pynput` for macOS and Linux shortcuts, and it must stay optional.
- Hooks (`hook-stop`, `hook-prompt`, `speak`) must always exit 0, print nothing to stdout, and return immediately. A hook that prints or blocks breaks the host agent. The single exception: `hook-prompt` prints a JSON block decision, and only for the plugin's own slash commands (matched exactly, see `hook_prompt`). A test covers both sides.
- Never delete text or files outside the state folder, except the `keybindings.json` merge in `setup`, which must keep a backup and preserve other bindings.
- No network access and no telemetry. A test fails if a networking library is imported.
- Never kill a process using a PID read from a file (PIDs are reused). Stopping works by incrementing the `gen` counter, which the reader process watches.
- Reply text goes to the voice engine on stdin only, never on a command line, and never into the log.
- Read `SECURITY.md` before changing what is stored, killed or written.

- Every release: raise `version` in `.claude-plugin/plugin.json` and add one line `## X.Y.Z - what changed` at the top of `CHANGELOG.md`. Claude Code refreshes an installed copy only when the version changes, and the update notices read that line.
- The Python script makes no network requests. The only network use is the opt-in update check in `hooks/register.tsx`.

## Check your work

```
python -m unittest discover -s tests -v
```

Tests use a fake voice through `TALKCODE_ENGINE`, so they are silent and run on Windows, macOS and Linux. Add a test for any behaviour you change.

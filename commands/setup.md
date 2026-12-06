---
description: Set up TalkCode (moves Claude's voice-input key from Space to Alt+D and checks the voice)
allowed-tools: Bash
---

Run these two commands and show the user their output. Do nothing else.

```
bash "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" setup
bash "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" doctor
```

Then tell the user: restart Claude Code so the new key loads, run `/voice` if voice input is not enabled yet, and use
Ctrl+Alt+S to stop or resume the voice and Ctrl+Alt+R to restart it from the beginning.

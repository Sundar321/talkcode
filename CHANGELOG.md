# Changelog

One line per release. TalkCode shows the line for your version after an update. Keep each line short and in this exact form.

## 0.1.14 - Fix: /talkcode:replay uses its own terminal, old per-terminal files are cleaned up, and several hardening fixes from a full audit.
## 0.1.13 - Fix: after closing and reopening a terminal, the shortcuts read the open terminal's reply instead of the closed one's.
## 0.1.12 - Fix: Ctrl+Alt+S and Ctrl+Alt+R now act on the terminal you are in, not on another terminal's reply.
## 0.1.11 - Alt+S / Alt+R in a terminal now stop, resume or reread that terminal's own reply, even while another terminal is reading.
## 0.1.10 - Fix: a reading cut short by a stop no longer skews what is learned about the voice.
## 0.1.9 - New: the highlight learns each voice's start delay and speed, so it stays close to the speech on any system.
## 0.1.8 - Fix: on Windows the highlight now follows each spoken word exactly, using the built-in voice's own word events.
## 0.1.7 - New: voices can report real playback timing, so the highlight stays in step with the speech.
## 0.1.6 - New: a one-line "what's new" after updating, an opt-in update notice, and /talkcode:update.
## 0.1.5 - Fix: the voice now stops at once when you close the terminal.
## 0.1.4 - Fix: the voice also stops if the on-screen part goes quiet for 8 seconds.
## 0.1.3 - Fix: the word highlight now works in replies that contain tables.
## 0.1.2 - Fix: the word highlight did not show (an internal name clash).
## 0.1.1 - Change: the highlight keeps Claude's bold, code, lists and indents.
## 0.1.0 - First release: read aloud, stop, resume, restart, word highlight.

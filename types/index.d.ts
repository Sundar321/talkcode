// What this terminal's mod knows about the voice right now (see hooks/follow.ts).
export type Now = {
  state: 'reading' | 'stopped'
  chunk: number
  total: number
  text: string // the sentence group being spoken, as the voice receives it
  word: number // index of the word being spoken within `text`
  hint: string // what to press to resume: the shortcut in use, or a slash command
}

declare module 'claude-code' {
  interface PluginState {
    talkcode: { now: Now | null }
  }
}

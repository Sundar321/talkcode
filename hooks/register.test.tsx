import { expect, test } from 'claude-code/testing'

const NOW = { state: 'reading', chunk: 1, total: 1, text: 'Bold words and code here.', word: 1, hint: 'Ctrl+Alt+S' }
const MSG = (text: string) => ({
  plugin: 'talkcode',
  surface: 'terminal',
  component: 'AssistantMessage',
  props: { text, isFirstOfReply: true, isSummary: false },
}) as const

test('the word being read is highlighted inside the reply, with formatting kept', async ($, on) => {
  on('state.get', () => ({ value: { value: NOW, version: 1 } }))
  on('ui.render', ($, e) => { const { Text } = $.ui.resolve(e); return <Text>engine</Text> })
  const ui = await $.ui.mount(MSG('- **Bold** words and `code` here.') as never)
  const hit = await ui.find({ type: 'Text', text: /words/ })
  expect(hit).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /engine/ })).toBeUndefined()
  await ui.unmount()
})

test('a table is left to Claude Code', async ($, on) => {
  on('state.get', () => ({ value: { value: NOW, version: 1 } }))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
  const ui = await $.ui.mount(MSG('| Bold | words |\n|---|---|') as never)
  expect(await ui.find({ type: 'Text', text: /engine/ })).toBeDefined()
  await ui.unmount()
})

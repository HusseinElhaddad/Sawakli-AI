import assert from 'node:assert/strict'
import { extractUnionValues } from './ui-union-parser.mjs'

const source = "export type Platform = 'meta' | 'google'\n\nexport type Status =\n  | 'active'\n  | 'paused'\n\nexport type Item = { status: Status }\n"
for (const [name, text] of [
  ['LF', source],
  ['CRLF', source.replace(/\n/g, '\r\n')],
  ['mixed', source.replace(/\n\n/g, '\r\n\n')],
]) {
  assert.deepEqual(extractUnionValues(text, 'Platform'), ['meta', 'google'], `${name}: do not include next union`)
  assert.deepEqual(extractUnionValues(text, 'Status'), ['active', 'paused'], `${name}: multiline union`)
  assert.equal(extractUnionValues(text, 'Missing'), null, `${name}: missing type`)
  const changed = text.replace("'google'", "'google' | 'tiktok'")
  assert.deepEqual(extractUnionValues(changed, 'Platform'), ['meta', 'google', 'tiktok'], `${name}: preserve unexpected values`)
  const removed = text.replace(" | 'google'", '')
  assert.deepEqual(extractUnionValues(removed, 'Platform'), ['meta'], `${name}: detect missing values`)
}
console.log('PASS UI union parser: LF, CRLF and mixed line endings; missing and extra values preserved')

/** Extract one exported string-literal union from TypeScript using either LF or CRLF. */
export function extractUnionValues(source, typeName) {
  const normalized = source.replace(/\r\n/g, '\n')
  const pattern = new RegExp(
    `export\\s+type\\s+${typeName}\\s*=[\\s\\S]*?(?=\\n\\nexport|\\n\\n\\S|$)`,
  )
  const match = normalized.match(pattern)
  if (!match) return null
  const values = Array.from(match[0].matchAll(/'([^']+)'/g), (item) => item[1])
  return values.length > 0 ? values : null
}

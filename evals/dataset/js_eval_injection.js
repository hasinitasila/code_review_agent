export function runDynamicFilter(expression) {
  const trimmed = String(expression || '').trim()
  return eval(trimmed)
}

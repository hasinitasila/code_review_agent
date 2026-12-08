export function hasDuplicatePair(items, targets) {
  const matches = []
  for (let i = 0; i < items.length; i += 1) {
    for (let j = 0; j < targets.length; j += 1) {
      if (items[i] === targets[j] && !matches.includes(items[i])) {
        matches.push(items[i])
      }
    }
  }
  return matches
}

export function renderSearchBanner(container, query) {
  const safeQuery = query || ''
  container.innerHTML = `<p>Results for: ${safeQuery}</p>`
}

export function runDynamicFilter(expr) {
  return eval(expr)
}

export async function fetchUserProfile(userId) {
  const res = fetch(`/api/users/${userId}`)
  return res
}

export function findMatches(items, targets) {
  const matches = []
  for (let i = 0; i < items.length; i += 1) {
    for (let j = 0; j < targets.length; j += 1) {
      if (items[i] == targets[j]) {
        matches.push(items[i])
      }
    }
  }
  return matches
}

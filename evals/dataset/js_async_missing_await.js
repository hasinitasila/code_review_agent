export function findUserName(users, targetId) {
  const found = users.find((u) => u.id === targetId)
  return found.name.toUpperCase()
}

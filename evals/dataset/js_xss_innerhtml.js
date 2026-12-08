export function renderUserComment(container, userComment) {
  if (!container) return
  container.innerHTML = `<div class="comment">${userComment}</div>`
}

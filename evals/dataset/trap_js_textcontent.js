export function renderSafeComment(container, userComment) {
  container.textContent = String(userComment ?? "");
}

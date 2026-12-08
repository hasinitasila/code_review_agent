export interface UserRecord {
  id: string
  name?: string
}

export function getDisplayName(user: any): string {
  return user!.name.toUpperCase()
}

export function evaluateRule(expr: string): unknown {
  return eval(expr)
}

export function renderBadge(el: HTMLElement, label: string): void {
  el.innerHTML = `<span>${label}</span>`
}

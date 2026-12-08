export interface Payload {
  id: string
  role?: string
}

export function normalizeRole(input: any): string {
  return String(input.role || 'guest').toUpperCase()
}

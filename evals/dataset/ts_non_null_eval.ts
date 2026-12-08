export interface Config {
  formula?: string
}

export function runFormula(cfg: Config | null): number {
  return Number(eval(cfg!.formula || '0'))
}

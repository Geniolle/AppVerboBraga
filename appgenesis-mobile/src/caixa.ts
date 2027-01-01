// Contagem da caixa no app: as mesmas contas do servidor (cash.close_cash). Valores em centimos.

/** Valor digitado (12,50 ou 12.50) em centimos; null se não for um valor. */
export function parseCents(text: string): number | null {
  const value = Number(text.trim().replace(',', '.'));
  return text.trim() && Number.isFinite(value) && value >= 0 ? Math.round(value * 100) : null;
}

/** Total contado: soma de cada nota ou moeda (em centimos) vezes a quantidade. */
export function countedCents(pieces: Record<number, number>): number {
  return Object.entries(pieces).reduce((sum, [value, count]) => sum + Number(value) * count, 0);
}

/** Uma diferença entre contado e esperado exige nota, como no servidor. */
export function needsNote(counted: number, expected: number): boolean {
  return counted !== expected;
}

/** Entregue à Tesouraria: não pode passar do contado. */
export function deliveredOk(delivered: number, counted: number): boolean {
  return delivered >= 0 && delivered <= counted;
}

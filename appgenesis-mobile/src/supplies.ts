// Linhas do Scanner de Mercadorias antes de confirmar. Regras: docs/specs/mercadorias-v1.md.
import type { SuppliesProduct, SuppliesRead, SuppliesRegister } from './api';

export type Direction = SuppliesRegister['direction'];
export type Line = {
  id: number;
  /** null: por escolher, ou produto novo quando isNew. */
  product: number | null;
  isNew: boolean;
  name: string;
  category: number | null;
  quantity: string;
  expires: string;
  sure: boolean;
  similar: { number: number; name: string } | null;
};

const MAX_QUANTITY = 99999;

let lastId = 0;

export function emptyLine(): Line {
  lastId += 1;
  return {
    id: lastId, product: null, isNew: false, name: '', category: null, quantity: '1', expires: '', sure: true, similar: null,
  };
}

export const quantityOf = (line: Line): number => (/^\d{1,5}$/.test(line.quantity.trim()) ? Number(line.quantity) : 0);

/** Junta o que foi lido ao que já está na lista. O mesmo produto, ainda sem validade, soma na mesma linha. */
export function addRead(lines: Line[], read: SuppliesRead[], canCreate: boolean): Line[] {
  const next = [...lines];
  for (const item of read) {
    const index = next.findIndex((line) => !line.expires && (
      item.product !== null ? line.product === item.product
        : line.product === null && line.name.toLowerCase() === item.name.toLowerCase()));
    const same = next[index];
    if (same) {
      next[index] = { ...same, quantity: String(quantityOf(same) + item.quantity), sure: same.sure && item.sure };
      continue;
    }
    next.push({
      ...emptyLine(), product: item.product, isNew: item.product === null && canCreate, name: item.name,
      quantity: String(item.quantity), sure: item.sure, similar: item.similar,
    });
  }
  return next;
}

export function step(line: Line, by: number): Line {
  return { ...line, quantity: String(Math.min(MAX_QUANTITY, Math.max(1, quantityOf(line) + by))), sure: true };
}

/** O que falta nesta linha para se poder confirmar, ou "". O servidor volta a validar tudo. */
export function problem(line: Line, lines: Line[], direction: Direction, products: SuppliesProduct[]): string {
  if (line.isNew) {
    if (!line.name.trim()) return 'Escreva o nome do produto.';
    if (line.category === null) return 'Escolha a categoria do produto novo.';
  } else if (line.product === null) {
    return 'Escolha o produto.';
  }
  if (!quantityOf(line)) return 'Indique a quantidade.';
  if (direction === 'entry') return '';
  if (lines.some((other) => other.id !== line.id && other.product === line.product)) {
    return 'Este produto já está noutra linha. Junte as quantidades.';
  }
  const stock = products.find((product) => product.number === line.product)?.stock ?? 0;
  return quantityOf(line) > stock ? `Não há stock suficiente: só há ${stock}.` : '';
}

export const toBody = (lines: Line[]): SuppliesRegister['lines'] =>
  lines.map((line) => ({
    product: line.isNew ? null : line.product,
    name: line.isNew ? line.name.trim() : '',
    category: line.isNew ? line.category : null,
    quantity: quantityOf(line),
    expires_on: line.expires,
  }));

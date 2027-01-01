// Ponto de venda no app: cálculo do carrinho em centimos, igual ao servidor. Regras: docs/specs/livraria-pos-v1.md (secção App).
import type { PosBook, PosLine, PosMethod } from '@/api';

const MAX_QUANTITY = 9999;

// Arredondamento como o servidor (meio para cima). Percentagens em centesimos: 10 % = 1000.
export function lineDiscount(price: number, quantity: number, percent: number): number {
  return Math.floor((price * quantity * percent) / 10000 + 0.5);
}

export function lineTotal(line: PosLine): number {
  return line.price * line.quantity - lineDiscount(line.price, line.quantity, line.campaign);
}

export function cartTotal(lines: PosLine[]): number {
  return lines.reduce((sum, line) => sum + lineTotal(line), 0);
}

/** Acrescenta um livro ao carrinho, sem passar o stock quando a venda sem stock não está permitida. */
export function addBook(lines: PosLine[], book: PosBook, sellWithoutStock: boolean): PosLine[] {
  const current = lines.find((line) => line.book === book.number);
  const quantity = (current?.quantity ?? 0) + 1;
  if (quantity > MAX_QUANTITY) return lines;
  if (!sellWithoutStock && quantity > book.stock) return lines;
  if (current) return lines.map((line) => (line.book === book.number ? { ...line, quantity } : line));
  return [...lines, { book: book.number, title: book.title, price: book.price, campaign: book.campaign, quantity }];
}

/** Muda a quantidade; zero tira o livro do carrinho. */
export function setQuantity(lines: PosLine[], number: number, quantity: number, books: PosBook[], sellWithoutStock: boolean): PosLine[] {
  if (quantity <= 0) return lines.filter((line) => line.book !== number);
  const book = books.find((item) => item.number === number);
  if (!book || quantity > MAX_QUANTITY) return lines;
  if (!sellWithoutStock && quantity > book.stock) return lines;
  return lines.map((line) => (line.book === number ? { ...line, quantity } : line));
}

/** Livro cujo ISBN ou código de barras é o lido pela câmara. */
export function bookByCode<T extends { codes: string[] }>(books: T[], code: string): T | undefined {
  const wanted = code.replace(/[\s-]/g, '');
  return books.find((book) => book.codes.some((item) => item.replace(/[\s-]/g, '') === wanted));
}

const fold = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** Pesquisa por título, autor, editora ou código, sem distinguir maiúsculas nem acentos. */
export function searchBooks<T extends { title: string; author: string; publisher: string; codes: string[] }>(
  books: T[], query: string,
): T[] {
  const words = fold(query.trim()).split(/\s+/).filter(Boolean);
  if (!words.length) return books;
  return books.filter((book) => {
    const text = fold([book.title, book.author, book.publisher, ...book.codes].join(' '));
    return words.every((word) => text.includes(word));
  });
}

/** Troco em dinheiro: só com valor entregue igual ou acima do total. */
export function change(total: number, tendered: number | null): number | null {
  if (tendered === null || tendered < total) return null;
  return tendered - total;
}

export function isCash(methods: PosMethod[], methodId: number | null): boolean {
  return Boolean(methods.find((method) => method.id === methodId)?.cash);
}

/** Um identificador por tentativa de venda. Repetir a mesma tentativa não cria outra venda. */
export function newRequestId(): string {
  const bytes = new Uint8Array(16);
  if (globalThis.crypto?.getRandomValues) globalThis.crypto.getRandomValues(bytes);
  else for (let index = 0; index < bytes.length; index += 1) bytes[index] = Math.floor(Math.random() * 256);
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

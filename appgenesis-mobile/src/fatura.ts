// Rever uma fatura da Cantina no app: as mesmas contas do ecrã do site (invoices_v1.js). Quem calcula o custo gravado é o servidor.

export type InvoiceLine = {
  text: string;
  /** Número de um artigo, NEW, IGNORE ou vazio (por escolher). */
  choice: string;
  source: 'codigo' | 'memoria' | 'sugestao' | '';
  weighed: boolean;
  packages: string;
  units: string;
  paid: string;
  name: string;
  barcode: string;
  price: string;
  is_final: boolean;
};
export type InvoiceProduct = { number: number; name: string; barcode: string };

export const NEW = 'novo';
export const IGNORE = 'ignorar';
export const NEW_LABEL = '+ Artigo novo';
export const IGNORE_LABEL = 'Ignorar: não é da cantina';

export const SOURCE_LABELS: Record<InvoiceLine['source'], string> = {
  codigo: 'Pelo código de barras', memoria: 'Igual à última vez', sugestao: 'Sugestão: confirme o artigo', '': '',
};

export const blankLine = (): InvoiceLine => ({
  text: '', choice: '', source: '', weighed: false, packages: '', units: '1', paid: '', name: '', barcode: '', price: '',
  is_final: true,
});

/** Uma linha que a pessoa juntou e não chegou a usar não conta. */
export const isUsed = (line: InvoiceLine) => [line.choice, line.text, line.paid].some((value) => value.trim());

const numberOf = (text: string) => (text.trim() ? Number(text.trim().replace(',', '.')) : NaN);

/** Valor em cêntimos, com sinal (um desconto é negativo); null se não for um número. */
export function centsOf(text: string): number | null {
  const value = numberOf(text);
  return Number.isFinite(value) ? Math.round(value * 100) : null;
}

export const money = (cents: number) => `${(cents / 100).toFixed(2).replace('.', ',')} €`;

export function unitCost(line: InvoiceLine): string {
  const units = numberOf(line.packages) * numberOf(line.units);
  const paid = centsOf(line.paid);
  return units > 0 && paid !== null && paid >= 0 && line.choice !== IGNORE ? money(Math.round(paid / units)) : '-';
}

export function sums(lines: InvoiceLine[], total: string) {
  let kept = 0;
  let ignored = 0;
  for (const line of lines) {
    const paid = centsOf(line.paid) ?? 0;
    if (line.choice === IGNORE) ignored += paid;
    else kept += paid;
  }
  const invoice = centsOf(total);
  return { total: invoice, kept, ignored, difference: invoice === null ? null : invoice - kept - ignored };
}

export function choiceLabel(choice: string, products: InvoiceProduct[]): string {
  if (choice === NEW) return NEW_LABEL;
  if (choice === IGNORE) return IGNORE_LABEL;
  return products.find((product) => String(product.number) === choice)?.name ?? '';
}

export function choiceOf(label: string, products: InvoiceProduct[]): string {
  if (label === NEW_LABEL) return NEW;
  if (label === IGNORE_LABEL) return IGNORE;
  const product = products.find((item) => item.name === label);
  return product ? String(product.number) : '';
}

/** Um código que já é de um artigo escolhe esse artigo, em vez de criar outro. */
export function withCode(line: InvoiceLine, code: string, products: InvoiceProduct[]): InvoiceLine {
  const product = products.find((item) => item.barcode && item.barcode === code);
  return { ...line, barcode: code, ...(product ? { choice: String(product.number), source: 'codigo' as const } : {}) };
}

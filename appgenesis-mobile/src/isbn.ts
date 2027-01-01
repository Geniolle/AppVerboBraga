// Código lido no Catálogo ou no Scanner: um ISBN-13 (978 ou 979) vai para o campo ISBN; o resto é código de barras.
export function codeFields(code: string): { isbn: string; barcode: string } {
  const digits = code.replace(/[\s-]/g, '');
  if (/^97[89]\d{10}$/.test(digits)) return { isbn: digits, barcode: '' };
  return { isbn: '', barcode: code.trim() };
}

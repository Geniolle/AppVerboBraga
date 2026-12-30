// Regras dos formulários, sem ecrã. Quem decide campos, opções e obrigatórios é o servidor.
import type { FormField, FormGroup, RowValues } from '@/api';

export type Values = Record<string, string>;

export const valuesOf = (fields: FormField[]): Values =>
  Object.fromEntries(fields.filter((field) => field.supported).map((field) => [field.key, field.value]));

/** O que se envia. Registo novo (sem `base`): tudo o que se preenche. Edição: só o que mudou. */
export function valuesToSend(fields: FormField[], values: Values, base: Values | null): Values {
  return Object.fromEntries(
    fields
      .filter((field) => field.editable)
      .map((field): [string, string] => [field.key, (values[field.key] ?? '').trim()])
      .filter(([key, value]) => base === null || value !== (base[key] ?? '').trim()),
  );
}

/** Resposta do servidor a uma mudança: o que a pessoa escreveu entretanto fica. */
export function mergeValues(fields: FormField[], asked: Values, now: Values): Values {
  return Object.fromEntries(
    Object.entries(valuesOf(fields)).map(([key, value]) => {
      const typed = now[key];
      return [key, typed !== undefined && typed !== asked[key] ? typed : value];
    }),
  );
}

export const missingFields = (fields: FormField[], values: Values): FormField[] =>
  fields.filter((field) => field.editable && field.required && !(values[field.key] ?? '').trim());

export const splitChoices = (value: string): string[] =>
  value.split(',').map((part) => part.trim()).filter(Boolean);

/** Horas com dois algarismos: "0930" fica "09:30". */
export function maskTime(text: string): string {
  const digits = text.replace(/\D/g, '').slice(0, 4);
  return digits.length > 2 ? `${digits.slice(0, 2)}:${digits.slice(2)}` : digits;
}

const pad = (value: number) => String(value).padStart(2, '0');

/** Dias de um mês em semanas de segunda a domingo; '' fora do mês. `month`: 0 a 11. */
export function monthWeeks(year: number, month: number): string[][] {
  const before = (new Date(year, month, 1).getDay() + 6) % 7;
  const days = new Date(year, month + 1, 0).getDate();
  const cells = [
    ...Array.from({ length: before }, () => ''),
    ...Array.from({ length: days }, (_, index) => `${year}-${pad(month + 1)}-${pad(index + 1)}`),
  ];
  while (cells.length % 7) cells.push('');
  return Array.from({ length: cells.length / 7 }, (_, week) => cells.slice(week * 7, week * 7 + 7));
}

/** Textos para escolher uma pessoa: a primeira é a sugestão e dois nomes iguais ficam distintos. */
export function choiceLabels(options: { label: string }[]): string[] {
  return options.map(({ label }, index) => {
    const before = options.slice(0, index).filter((option) => option.label === label).length;
    return `${label}${before ? ` (${before + 1})` : ''}${index === 0 ? ' · sugestão' : ''}`;
  });
}

// ---------------------------------------------------------------------------
// Grupos de linhas (Meus dados)
// ---------------------------------------------------------------------------
/** Uma linha no ecrã. `id` vazio: linha nova. `slot` só serve para o ecrã a distinguir das outras. */
export type Row = { slot: string; id: string; fields: FormField[]; values: Values };

export const rowsOf = (group: FormGroup): Row[] =>
  group.rows.map((row) => ({ slot: row.id, id: row.id, fields: row.fields, values: valuesOf(row.fields) }));

export const isBlank = (row: Row): boolean => !Object.values(row.values).some((value) => value.trim());

export const newRow = (group: FormGroup, slot: string): Row => ({
  slot, id: '', fields: group.blank, values: valuesOf(group.blank),
});

/** Com um número de linhas pedido, completa até lá. Uma linha com dados nunca sai sozinha. */
export function fitRows(group: FormGroup, rows: Row[]): Row[] {
  if (group.count === null) return rows;
  const fitted = [...rows];
  for (let last = fitted.at(-1); last && fitted.length > group.count && !last.id && isBlank(last); last = fitted.at(-1)) {
    fitted.pop();
  }
  while (fitted.length < group.count) fitted.push(newRow(group, `nova-${fitted.length + 1}`));
  return fitted;
}

/** As linhas a enviar, ou null se nada mudou. Vai sempre o grupo inteiro: uma linha que falta apaga-se. */
export function rowsToSend(group: FormGroup, rows: Row[]): RowValues[] | null {
  const changed = rows.map((row) => ({ id: row.id, values: valuesToSend(row.fields, row.values, valuesOf(row.fields)) }));
  const same = rows.length >= group.rows.length
    && rows.every((row, index) => (row.id ? row.id === group.rows[index]?.id : isBlank(row)))
    && changed.every((row) => !Object.keys(row.values).length);
  return same ? null : changed;
}

/** Campos por preencher numa linha. Linha vazia num grupo com número pedido conta como limpa. */
export const missingInRow = (group: FormGroup, row: Row): FormField[] =>
  group.count !== null && isBlank(row) ? [] : missingFields(row.fields, row.values);

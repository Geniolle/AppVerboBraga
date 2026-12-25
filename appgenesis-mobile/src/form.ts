// Regras dos formulários, sem ecrã. Quem decide campos, opções e obrigatórios é o servidor.
import type { FormField } from '@/api';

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

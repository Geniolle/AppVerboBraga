// Como se mostram os valores que vêm do servidor, sempre em texto.
import type { AppRecord, Field, RecordPage } from '@/api';

const MONTHS = [
  'janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
  'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro',
];
const WEEKDAYS = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'];
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

export type DateParts = { day: string; weekday: string; month: string; monthKey: string; monthTitle: string };

const pad = (value: number) => String(value).padStart(2, '0');

export function todayIso(now = new Date()): string {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function dateParts(value: string | undefined): DateParts | null {
  const match = ISO_DATE.exec(value ?? '');
  if (!match) return null;
  const [, year, month, day] = match as unknown as [string, string, string, string];
  const date = new Date(Number(year), Number(month) - 1, Number(day));
  // 2027-02-31 passaria a março: não é uma data.
  if (date.getMonth() !== Number(month) - 1 || date.getDate() !== Number(day)) return null;
  const monthName = MONTHS[date.getMonth()] ?? '';
  return {
    day: String(date.getDate()),
    weekday: WEEKDAYS[date.getDay()] ?? '',
    month: monthName.slice(0, 3),
    monthKey: `${year}-${month}`,
    monthTitle: `${monthName.charAt(0).toUpperCase()}${monthName.slice(1)} ${year}`,
  };
}

export function displayValue(field: Field, value: string | undefined): string {
  const text = (value ?? '').trim();
  if (field.type === 'flag') return ['1', 'sim', 'true'].includes(text.toLowerCase()) ? 'Sim' : 'Não';
  if (field.type === 'date') {
    const parts = dateParts(text);
    if (parts) return `${text.slice(8)}/${text.slice(5, 7)}/${text.slice(0, 4)}`;
  }
  return text;
}

/** Endereço a abrir quando se toca no valor. Só tipos conhecidos: o texto foi escrito por outra pessoa. */
export function linkFor(field: Field, value: string): string | null {
  const text = value.trim();
  if (field.type === 'email') return /^[^\s@?&]+@[^\s@?&]+$/.test(text) ? `mailto:${text}` : null;
  if (field.type === 'phone') {
    const digits = text.replace(/[^\d+]/g, '');
    return digits.length >= 6 ? `tel:${digits}` : null;
  }
  return /^https?:\/\/\S+$/i.test(text) ? text : null;
}

export type CardData = {
  id: string;
  title: string;
  lines: string[];
  date: DateParts | null;
  dateIso: string;
  lastDateIso: string;
  inactive: boolean;
};

const isText = (field: Field) => !['flag', 'date', 'time'].includes(field.type);

/** Cartão de um registo: título, até duas informações, data e estado. */
export function toCard(record: AppRecord, fields: Field[]): CardData {
  const filled = fields.filter((field) => field.supported && record.values[field.key]);
  const columns = filled.filter((field) => field.in_list);
  // Sem colunas escolhidas no site, o servidor indica só o primeiro campo (ex.: a data): não chega para um cartão.
  const shown = columns.some(isText) ? columns : filled;
  const dates = filled.filter((field) => field.type === 'date' && dateParts(record.values[field.key]));
  const main = dates.find((field) => field.in_list) ?? dates[0];
  const texts = shown.filter((field) => field !== main);
  const titleField = texts.find(isText);
  // Todas as datas contam: uma ausência que ainda decorre não é "anterior".
  const isoDates = dates.map((field) => record.values[field.key] ?? '').sort();
  const first = main ? (record.values[main.key] ?? '') : '';
  return {
    id: record.id,
    title: titleField ? displayValue(titleField, record.values[titleField.key]) : 'Registo',
    lines: texts
      .filter((field) => field !== titleField)
      .slice(0, 2)
      .map((field) => `${field.label}: ${displayValue(field, record.values[field.key])}`),
    date: dateParts(first),
    dateIso: first,
    lastDateIso: isoDates[isoDates.length - 1] ?? '',
    inactive: record.state === 'inativo',
  };
}

/** Calendário: "a seguir" por ordem de data (inclui o que ainda decorre) e "anteriores" do mais recente. */
export function splitByDate(page: RecordPage, today = todayIso()): { next: CardData[]; past: CardData[] } {
  const cards = page.records.map((record) => toCard(record, page.fields));
  const isNext = (card: CardData) => !card.inactive && (!card.lastDateIso || card.lastDateIso >= today);
  // Sem data fica no fim.
  const order = (card: CardData) => card.dateIso || '9999';
  return {
    next: cards.filter(isNext).sort((a, b) => order(a).localeCompare(order(b))),
    past: cards.filter((card) => !isNext(card)).sort((a, b) => b.dateIso.localeCompare(a.dateIso)),
  };
}

export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const last = words.length > 1 ? words[words.length - 1] : undefined;
  return `${words[0]?.charAt(0) ?? ''}${last?.charAt(0) ?? ''}`.toUpperCase() || '?';
}

export function lastSeen(seconds: number, now = Date.now()): string {
  const minutes = Math.floor((now / 1000 - seconds) / 60);
  if (minutes < 2) return 'agora';
  if (minutes < 60) return `há ${minutes} minutos`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return hours === 1 ? 'há 1 hora' : `há ${hours} horas`;
  const days = Math.floor(hours / 24);
  return days === 1 ? 'há 1 dia' : `há ${days} dias`;
}

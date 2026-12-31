// Conversa com o Adam: contas simples, sem ecrã. Quem decide tudo o resto é o servidor.
import type { AdamCapability, AdamReply, AdamStatus } from '@/api';

/** `question`: a frase que originou a resposta, para reenviar com a sugestão escolhida. */
export type AdamTurn =
  | { id: number; from: 'pessoa'; text: string }
  | { id: number; from: 'adam'; reply: AdamReply; question: string };

const nextId = (turns: AdamTurn[]) => (turns[turns.length - 1]?.id ?? 0) + 1;

export const withQuestion = (turns: AdamTurn[], text: string): AdamTurn[] =>
  [...turns, { id: nextId(turns), from: 'pessoa', text }];

/** Duas perguntas na mesma frase trazem uma resposta para cada uma. */
export function withReply(turns: AdamTurn[], reply: AdamReply, question: string): AdamTurn[] {
  return [reply, ...(reply.more ?? [])].reduce<AdamTurn[]>(
    (all, item) => [...all, { id: nextId(all), from: 'adam', reply: item, question }], turns,
  );
}

/** Alteração à espera de Confirmar ou Cancelar: até lá não se escreve mais nada. */
export function pendingConfirmation(turns: AdamTurn[]): string {
  const last = turns[turns.length - 1];
  return last?.from === 'adam' ? last.reply.confirmation ?? '' : '';
}

const fold = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

export const searchActions = (items: AdamCapability[], query: string): AdamCapability[] =>
  items.filter((item) => fold(item.label).includes(fold(query.trim())));

export const suggestedActions = (status: AdamStatus): AdamCapability[] =>
  status.suggestions.flatMap((key) => status.capabilities.find((item) => item.key === key) ?? []);

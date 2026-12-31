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

/**
 * Língua para ouvir e se dá para o fazer sem sair do telemóvel. `installed`: as línguas já descarregadas no aparelho.
 * Outro português instalado vale mais do que enviar a voz para fora.
 */
export function speechChoice(installed: string[], phone: string): { lang: string; onDevice: boolean } {
  const clean = (code: string) => code.replace('_', '-');
  const isPortuguese = (code: string) => /^pt\b/i.test(clean(code));
  const wanted = isPortuguese(phone) && clean(phone).includes('-') ? clean(phone) : 'pt-PT';
  const portuguese = installed.filter(isPortuguese);
  const local = portuguese.find((code) => clean(code).toLowerCase() === wanted.toLowerCase()) ?? portuguese[0];
  return local ? { lang: local, onDevice: true } : { lang: wanted, onDevice: false };
}

/** O que se ouve junta-se ao que já estava escrito, sem passar o limite da mensagem. */
export const withSpeech = (written: string, heard: string, limit: number): string =>
  [written.trim(), heard.trim()].filter(Boolean).join(' ').slice(0, limit);

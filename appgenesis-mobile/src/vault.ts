import * as SecureStore from 'expo-secure-store';

// Só o token de renovação fica guardado: Keychain no iPhone, Keystore no Android.
const KEY = 'refresh_token';
const OPTIONS = { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };

export async function readRefreshToken(): Promise<string | null> {
  try {
    return await SecureStore.getItemAsync(KEY, OPTIONS);
  } catch {
    // Cofre ilegível (ex.: cópia de segurança noutro telemóvel): entra-se de novo.
    return null;
  }
}

export async function writeRefreshToken(token: string | null): Promise<void> {
  if (token === null) await SecureStore.deleteItemAsync(KEY, OPTIONS);
  else await SecureStore.setItemAsync(KEY, token, OPTIONS);
}

// Campanhas já vistas por esta pessoa neste telemóvel: o aviso aparece uma vez por campanha.
const seenKey = (person: string) => `campaigns_seen_${person}`;

export async function readSeenCampaigns(person: string): Promise<number[]> {
  try {
    const seen: unknown = JSON.parse((await SecureStore.getItemAsync(seenKey(person))) ?? '[]');
    return Array.isArray(seen) ? seen : [];
  } catch {
    // Na dúvida, mostra-se outra vez.
    return [];
  }
}

export const writeSeenCampaigns = (person: string, ids: number[]): Promise<void> =>
  SecureStore.setItemAsync(seenKey(person), JSON.stringify(ids)).catch(() => undefined);

// Aviso de que a voz pode sair do telemóvel: aceita-se uma vez por pessoa.
const voiceKey = (person: string) => `voice_accepted_${person}`;

export const readVoiceAccepted = (person: string): Promise<boolean> =>
  SecureStore.getItemAsync(voiceKey(person)).then((value) => value === '1', () => false);

export const writeVoiceAccepted = (person: string): Promise<void> =>
  SecureStore.setItemAsync(voiceKey(person), '1').catch(() => undefined);

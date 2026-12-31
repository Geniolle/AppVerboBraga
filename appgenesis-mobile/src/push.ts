import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import * as SecureStore from 'expo-secure-store';
import { AndroidImportance } from 'expo-notifications';
import { Platform } from 'react-native';

import * as api from '@/api';

export type PushResult = 'ligado' | 'desligado' | 'negado' | 'indisponivel';

const CHANNEL = 'avisos';
// Escolha do utilizador neste aparelho. Sobrevive a sair e entrar de novo.
const PREFERENCE_KEY = 'avisos-ligados';

async function savePreference(on: boolean) {
  await SecureStore.setItemAsync(PREFERENCE_KEY, on ? '1' : '0');
}

// Android precisa de um canal para mostrar notificações. Criado uma vez, antes do primeiro pedido.
async function ensureChannel() {
  if (Platform.OS !== 'android') return;
  await Notifications.setNotificationChannelAsync(CHANNEL, {
    name: 'Avisos do Gênesis',
    importance: AndroidImportance.DEFAULT,
  });
}

function projectId(): string | undefined {
  const eas = Constants.expoConfig?.extra?.eas as { projectId?: string } | undefined;
  return eas?.projectId;
}

/** Liga ou desliga as notificações deste aparelho. Só pede permissão quando o utilizador liga. */
export async function setPushConsent(enable: boolean): Promise<PushResult> {
  if (!enable) {
    await savePreference(false);
    await api.setPushEnabled(false);
    return 'desligado';
  }
  // Sem aparelho físico (simulador ou web) não há token de push.
  if (Platform.OS === 'web' || !Device.isDevice) return 'indisponivel';

  await ensureChannel();
  const current = await Notifications.getPermissionsAsync();
  const permission = current.granted ? current : await Notifications.requestPermissionsAsync();
  if (!permission.granted) return 'negado';

  const token = await Notifications.getExpoPushTokenAsync({ projectId: projectId() }).catch((reason: unknown) => {
    // O erro do sistema vem em inglês e com nomes de ficheiros: fica no registo, não no ecrã.
    console.warn('push', reason);
    throw new Error('Não foi possível ligar os avisos neste telemóvel. Verifique a internet e tente de novo.');
  });
  await api.registerPushToken(token.data);
  await savePreference(true);
  return 'ligado';
}

/** Ao entrar: se o utilizador deixou os avisos ligados, regista este aparelho outra vez. Nunca pede permissão. */
export async function restorePushConsent(): Promise<void> {
  if (Platform.OS === 'web' || !Device.isDevice) return;
  if ((await SecureStore.getItemAsync(PREFERENCE_KEY)) !== '1') return;
  const permission = await Notifications.getPermissionsAsync();
  if (!permission.granted) return;
  await ensureChannel();
  const token = await Notifications.getExpoPushTokenAsync({ projectId: projectId() });
  await api.registerPushToken(token.data);
}

// Toque numa notificação de pendência: abre o registo (menu e registo vêm em `data`, como no servidor).
export function listenPushTaps(open: (menu: string, record: string) => void): () => void {
  const subscription = Notifications.addNotificationResponseReceivedListener((response) => {
    const data = response.notification.request.content.data as { menu?: unknown; record?: unknown };
    if (typeof data.menu === 'string' && typeof data.record === 'string' && data.menu && data.record) {
      open(data.menu, data.record);
    }
  });
  return () => subscription.remove();
}

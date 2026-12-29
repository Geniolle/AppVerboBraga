import Constants from 'expo-constants';
import * as Device from 'expo-device';
import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Platform } from 'react-native';

import * as api from '@/api';

export type PushResult = 'ligado' | 'desligado' | 'negado' | 'indisponivel';

const CHANNEL = 'avisos';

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
    await api.setPushEnabled(false);
    return 'desligado';
  }
  // Sem aparelho físico (simulador ou web) não há token de push.
  if (Platform.OS === 'web' || !Device.isDevice) return 'indisponivel';

  await ensureChannel();
  const current = await Notifications.getPermissionsAsync();
  const permission = current.granted ? current : await Notifications.requestPermissionsAsync();
  if (!permission.granted) return 'negado';

  const token = await Notifications.getExpoPushTokenAsync({ projectId: projectId() });
  await api.registerPushToken(token.data);
  return 'ligado';
}

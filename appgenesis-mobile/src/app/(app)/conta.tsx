import Constants from 'expo-constants';
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, Switch, View } from 'react-native';

import * as api from '@/api';
import { initials, lastSeen } from '@/format';
import { setPushConsent } from '@/push';
import { useSession, useSignedIn } from '@/session';
import { useLoad } from '@/useLoad';
import { Button, Card, ErrorNote, Icon, Notice, Placeholder, Screen, Text, usePalette } from '@/ui';

export default function Account() {
  const signedIn = useSignedIn();
  const { leave } = useSession();
  const palette = usePalette();
  const { data: devices, error, loading, reload } = useLoad(api.getDevices);
  const [confirming, setConfirming] = useState('');
  const [busy, setBusy] = useState('');
  const [actionError, setActionError] = useState('');
  const [push, setPush] = useState<api.PushSetting | null>(null);
  const [pushBusy, setPushBusy] = useState(false);
  const [pushNote, setPushNote] = useState('');
  useEffect(() => {
    void api.getPushSetting().then(setPush).catch(() => setPush(null));
  }, []);
  if (!signedIn) return null;
  const { user, entity } = signedIn.profile;

  const revoke = async (id: string) => {
    if (confirming !== id) return setConfirming(id);
    setBusy(id);
    setActionError('');
    try {
      await api.revokeDevice(id);
      setConfirming('');
      await reload();
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : 'Não foi possível desligar o aparelho.');
    } finally {
      setBusy('');
    }
  };

  const togglePush = async (enable: boolean) => {
    setPushBusy(true);
    setPushNote('');
    try {
      const result = await setPushConsent(enable);
      if (result === 'negado') setPushNote('Sem permissão. Ative as notificações nas definições do telemóvel.');
      if (result === 'indisponivel') setPushNote('As notificações funcionam no telemóvel, com a app instalada.');
      setPush(await api.getPushSetting());
    } catch (reason) {
      setPushNote(reason instanceof Error ? reason.message : 'Não foi possível alterar as notificações.');
    } finally {
      setPushBusy(false);
    }
  };

  return (
    <Screen title="A minha conta" back>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.person}>
          <View style={[styles.avatar, { backgroundColor: palette.tint }]}>
            <Text size="screen" bold tone="primary" maxFontSizeMultiplier={1.2}>{initials(user.name)}</Text>
          </View>
          <Text size="heading" bold style={styles.center}>{user.name}</Text>
          <Text tone="muted" style={styles.center}>{user.email}</Text>
          <Text tone="muted" style={styles.center}>{entity.name}</Text>
        </View>

        <Text accessibilityRole="header" size="heading" bold>Notificações</Text>
        <Card style={styles.device}>
          <View style={styles.label}>
            <Text bold>Avisos no telemóvel</Text>
            <Text size="small" tone="muted">
              Aceito receber um aviso no telemóvel quando tiver uma escala para resolver ou à espera de confirmação.
              Ao ligar, o telemóvel pede a permissão.
            </Text>
          </View>
          <Switch
            accessibilityLabel="Avisos no telemóvel"
            value={push?.enabled ?? false}
            disabled={!push || pushBusy}
            onValueChange={(value) => void togglePush(value)}
            trackColor={{ true: palette.primary }}
          />
        </Card>
        <Notice message={pushNote} />

        <Text accessibilityRole="header" size="heading" bold>Aparelhos ligados</Text>
        <ErrorNote message={actionError} />
        {devices ? (
          devices.map((device) => (
            <Card key={device.id} style={styles.device}>
              <Icon name="ui-phone" color={palette.primary} />
              <View style={styles.label}>
                <Text bold>{device.name || 'Telemóvel'}</Text>
                <Text size="small" tone="muted">
                  {device.current ? 'Este aparelho' : `${device.entity_name}, usado ${lastSeen(device.last_seen_at)}`}
                </Text>
              </View>
              {device.current ? null : (
                <Button
                  plain
                  tone="error"
                  busy={busy === device.id}
                  label={confirming === device.id ? 'Confirmar' : 'Desligar'}
                  onPress={() => void revoke(device.id)}
                />
              )}
            </Card>
          ))
        ) : (
          <Placeholder loading={loading} message={error} action="Tentar de novo" onAction={() => void reload()} />
        )}

        <Button
          soft
          tone="error"
          label="Sair"
          style={styles.leave}
          busy={busy === 'sair'}
          onPress={() => {
            setBusy('sair');
            void leave();
          }}
        />
        <Text size="small" tone="muted" style={styles.center}>Versão {Constants.expoConfig?.version}</Text>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 20, paddingBottom: 32, gap: 12 },
  device: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  label: { flex: 1, minWidth: 0 },
  person: { alignItems: 'center', gap: 2, paddingVertical: 12 },
  avatar: { width: 84, height: 84, borderRadius: 42, alignItems: 'center', justifyContent: 'center', marginBottom: 10 },
  leave: { marginTop: 12 },
  center: { textAlign: 'center' },
});

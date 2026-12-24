import Constants from 'expo-constants';
import { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { lastSeen } from '@/format';
import { useSession, useSignedIn } from '@/session';
import { useLoad } from '@/useLoad';
import { Button, Card, ErrorNote, Icon, Placeholder, Screen, Text, usePalette } from '@/ui';

export default function Account() {
  const signedIn = useSignedIn();
  const { leave } = useSession();
  const palette = usePalette();
  const { data: devices, error, loading, reload } = useLoad(api.getDevices);
  const [confirming, setConfirming] = useState('');
  const [busy, setBusy] = useState('');
  const [actionError, setActionError] = useState('');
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

  return (
    <Screen title="A minha conta" back>
      <ScrollView contentContainerStyle={styles.content}>
        <Card>
          <Text size="heading" bold>{user.name}</Text>
          <Text tone="muted">{user.email}</Text>
          <Text tone="muted">{entity.name}</Text>
        </Card>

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
          label="Sair"
          busy={busy === 'sair'}
          onPress={() => {
            setBusy('sair');
            void leave();
          }}
        />
        <Text size="small" tone="muted" style={styles.version}>Versão {Constants.expoConfig?.version}</Text>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 16, paddingBottom: 32, gap: 12 },
  device: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  label: { flex: 1, minWidth: 0 },
  version: { textAlign: 'center' },
});

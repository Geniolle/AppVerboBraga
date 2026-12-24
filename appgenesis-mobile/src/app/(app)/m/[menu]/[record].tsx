import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { Linking, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { dateParts, displayValue, linkFor } from '@/format';
import { recordChanged, useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Button, Card, Confirm, ErrorNote, menuPath, Notice, Placeholder, Screen, Text, usePalette } from '@/ui';

export default function RecordScreen() {
  const { menu, record: id } = useLocalSearchParams<{ menu: string; record: string }>();
  const load = useCallback(() => api.getRecord(menu, id), [menu, id]);
  const { data, error, loading, reload } = useLoad(load);
  const notice = useChanges(reload);
  return (
    <Screen title={data?.menu.label ?? 'Registo'} back>
      {data ? (
        <ScrollView
          contentContainerStyle={styles.content}
          refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void reload()} />}>
          <ErrorNote message={error} />
          <Notice message={notice} />
          <Details detail={data} />
          <Actions detail={data} onChanged={() => void reload()} />
        </ScrollView>
      ) : (
        <Placeholder
          loading={loading}
          title="Não foi possível abrir o registo"
          message={error}
          action="Tentar de novo"
          onAction={() => void reload()}
        />
      )}
    </Screen>
  );
}

type Ask = { title: string; message: string; action: string; danger?: boolean; run: () => Promise<void> };

function Actions({ detail, onChanged }: { detail: api.RecordDetail; onChanged: () => void }) {
  const router = useRouter();
  const [ask, setAsk] = useState<Ask | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const { actions, record } = detail;
  const path = menuPath(detail.menu);
  const inactive = record.state === 'inativo';
  const edit = actions.includes('responder') ? 'Responder' : actions.includes('editar') ? 'Editar' : '';

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await work();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Não foi possível gravar.');
    }
    setBusy(false);
  };
  const changeState = async () => {
    const saved = await api.setRecordState(detail.menu.key, record.id, inactive ? 'ativo' : 'inativo');
    recordChanged('');
    setMessage(saved.message);
    onChanged();
  };
  const remove = async () => {
    const saved = await api.deleteRecord(detail.menu.key, record.id);
    recordChanged(saved.message);
    if (router.canGoBack()) router.back();
    else router.replace(path);
  };
  const askInactive = {
    title: 'Inativar este registo?', message: 'Deixa de aparecer nos ativos. Pode voltar a ativá-lo.',
    action: 'Inativar', run: changeState,
  };
  const askRemove = {
    title: 'Eliminar este registo?', message: 'O registo é apagado de vez, também no site.',
    action: 'Eliminar', danger: true, run: remove,
  };
  return (
    <View style={styles.actions}>
      <Notice message={message} />
      <ErrorNote message={error} />
      {edit ? (
        <Button label={edit} busy={busy} onPress={() => router.push(`${path}/editar/${encodeURIComponent(record.id)}`)} />
      ) : null}
      {actions.includes('estado') ? (
        <Button
          plain
          label={inactive ? 'Ativar' : 'Inativar'}
          busy={busy}
          onPress={() => (inactive ? void run(changeState) : setAsk(askInactive))}
        />
      ) : null}
      {actions.includes('eliminar') ? (
        <Button plain tone="error" label="Eliminar" busy={busy} onPress={() => setAsk(askRemove)} />
      ) : null}
      {ask ? <Confirm {...ask} onConfirm={() => void run(ask.run)} onClose={() => setAsk(null)} /> : null}
    </View>
  );
}

function Details({ detail }: { detail: api.RecordDetail }) {
  const palette = usePalette();
  const { fields, record } = detail;
  const filled = fields.filter((field) => field.supported && record.values[field.key]);
  // O servidor não manda o valor destes: diz-se o nome, sem afirmar que está preenchido.
  const onSite = fields.filter((field) => !field.supported);
  return (
    <>
      {record.state === 'inativo' ? <Text bold tone="muted">Registo inativo</Text> : null}
      <Card style={styles.card}>
        {filled.length === 0 ? <Text tone="muted" style={styles.row}>Este registo não tem valores para mostrar.</Text> : null}
        {filled.map((field, index) => (
          <View
            key={field.key}
            style={[styles.row, index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: palette.line }]}>
            <Text size="small" tone="muted">{field.label}</Text>
            <Value field={field} value={record.values[field.key] ?? ''} />
          </View>
        ))}
      </Card>
      {onSite.length ? (
        <Text size="small" tone="muted">Só no site, por agora: {onSite.map((field) => field.label).join(', ')}.</Text>
      ) : null}
    </>
  );
}

function Value({ field, value }: { field: api.Field; value: string }) {
  const [failed, setFailed] = useState(false);
  const link = linkFor(field, value);
  const weekday = field.type === 'date' ? dateParts(value)?.weekday : undefined;
  const text = displayValue(field, value) + (weekday ? `, ${weekday}` : '');
  if (!link) return <Text size="title" selectable>{text}</Text>;
  return (
    <Pressable
      accessibilityRole="link"
      style={styles.link}
      onPress={() => {
        setFailed(false);
        Linking.openURL(link).catch(() => setFailed(true));
      }}>
      <Text size="title" bold tone="primary">{text}</Text>
      {failed ? <Text size="small" tone="error">Este telemóvel não tem um app para abrir isto.</Text> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 16, paddingBottom: 24, gap: 12 },
  card: { paddingVertical: 2 },
  actions: { gap: 8 },
  row: { paddingVertical: 12, gap: 2 },
  link: { minHeight: 44, justifyContent: 'center' },
});

// Criar e editar um registo. O mesmo ecrã serve todos os menus: os campos vêm do servidor.
import { Stack, useRouter } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { BackHandler, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import * as api from '@/api';
import { FieldInput } from '@/fields';
import { mergeValues, missingFields, valuesOf, valuesToSend, type Values } from '@/form';
import { recordChanged } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Button, Chip, Confirm, ErrorNote, menuPath, Placeholder, Screen, Text } from '@/ui';

const TYPING_MS = 500;
const messageOf = (reason: unknown) => (reason instanceof Error ? reason.message : 'Não foi possível gravar.');

export function RecordFormScreen({ menu, id = '', tab: firstTab = '' }: { menu: string; id?: string; tab?: string }) {
  const router = useRouter();
  const [tab, setTab] = useState(firstTab);
  const [dirty, setDirty] = useState(false);
  // O que falta confirmar com texto por gravar: sair, ou mudar de aba.
  const [leaving, setLeaving] = useState<{ tab?: string } | null>(null);
  const load = useCallback(() => api.getForm(menu, { record_id: id, tab }), [menu, id, tab]);
  const { data, error, loading, reload } = useLoad(load);

  const close = () => (router.canGoBack() ? router.back() : router.replace(menuPath({ key: menu })));
  const go = (next: { tab?: string }) => {
    setDirty(false);
    if (next.tab === undefined) close();
    else setTab(next.tab);
  };
  const ask = (next: { tab?: string }) => (dirty ? setLeaving(next) : go(next));

  useEffect(() => {
    if (!dirty) return undefined;
    const listener = BackHandler.addEventListener('hardwareBackPress', () => {
      setLeaving({});
      return true;
    });
    return () => listener.remove();
  }, [dirty]);

  return (
    // Por fora do ecrã todo: por dentro, a conta do teclado não incluía o cabeçalho e tapava o Gravar.
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.fill}>
      <Screen title={id ? 'Editar registo' : 'Novo registo'} subtitle={data?.menu.label} back onBack={() => ask({})}>
        <Stack.Screen options={{ gestureEnabled: !dirty }} />
        {data && data.tabs.length > 1 ? (
          <View>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.tabs}>
              {data.tabs.map((item) => (
                <Chip
                  key={item.key}
                  label={item.label}
                  selected={item.key === (loading && tab ? tab : data.tab)}
                  onPress={() => (item.key === data.tab ? undefined : ask({ tab: item.key }))}
                />
              ))}
            </ScrollView>
          </View>
        ) : null}
        {data && !loading && !error ? (
          <FormBody
            key={data.tab}
            form={data}
            onDirty={() => setDirty(true)}
            onSaved={(message) => {
              recordChanged(message);
              setDirty(false);
              close();
            }}
          />
        ) : (
          <Placeholder
            loading={loading}
            title="Não foi possível abrir o formulário"
            message={error}
            action="Tentar de novo"
            onAction={() => void reload()}
          />
        )}
        {leaving ? (
          <Confirm
            title="Sair sem gravar?"
            message="O que escreveu neste formulário perde-se."
            action="Sair sem gravar"
            danger
            onConfirm={() => go(leaving)}
            onClose={() => setLeaving(null)}
          />
        ) : null}
      </Screen>
    </KeyboardAvoidingView>
  );
}

type FormState = { fields: api.FormField[]; values: Values; base: Values };

// Para cada data, a data mais recente já escolhida antes dela no formulário (ex.: o início, para a data fim).
function dateLimits(fields: api.FormField[], values: Values): Record<string, { iso: string; label: string }> {
  const limits: Record<string, { iso: string; label: string }> = {};
  let latest: { iso: string; label: string } | undefined;
  for (const field of fields) {
    if (field.type !== 'date') continue;
    if (latest) limits[field.key] = latest;
    const value = values[field.key] ?? '';
    if (value) latest = { iso: value, label: field.label };
  }
  return limits;
}

function dateOrderError(fields: api.FormField[], values: Values): string {
  const limits = dateLimits(fields, values);
  for (const field of fields) {
    const limit = limits[field.key];
    const value = values[field.key] ?? '';
    if (limit && value && value < limit.iso) return `${field.label} não pode ser antes de ${limit.label}.`;
  }
  return '';
}

function FormBody({ form, onDirty, onSaved }: { form: api.RecordForm; onDirty: () => void; onSaved: (message: string) => void }) {
  const insets = useSafeAreaInsets();
  const editing = Boolean(form.record_id);
  const [state, setState] = useState<FormState>(() => {
    const values = valuesOf(form.fields);
    return { fields: form.fields, values, base: values };
  });
  const [updating, setUpdating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [checked, setChecked] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const turn = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(
    () => () => {
      turn.current += 1;
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  const refresh = async ({ fields, values, base }: FormState, mine: number) => {
    try {
      const next = await api.getForm(form.menu.key, {
        record_id: form.record_id,
        tab: form.tab,
        values: valuesToSend(fields, values, editing ? base : null),
      });
      if (mine !== turn.current) return;
      setState((now) => ({
        fields: next.fields,
        values: mergeValues(next.fields, values, now.values),
        // Um campo que só agora apareceu também tem valor gravado, para se saber se muda.
        base: { ...valuesOf(next.fields), ...now.base },
      }));
    } catch (reason) {
      if (mine === turn.current) setError(messageOf(reason));
    }
    if (mine === turn.current) setUpdating(false);
  };

  const change = (field: api.FormField, value: string) => {
    const next = { ...state, values: { ...state.values, [field.key]: value } };
    setState(next);
    setError('');
    onDirty();
    // Com um pedido a caminho, qualquer mudança volta a pedir: a resposta tem de contar com ela.
    if (!field.refresh && !updating) return;
    const mine = ++turn.current;
    setUpdating(true);
    if (timer.current) clearTimeout(timer.current);
    const typed = !['list', 'date', 'flag'].includes(field.type);
    timer.current = setTimeout(() => void refresh(next, mine), typed ? TYPING_MS : 0);
  };

  const missing = missingFields(state.fields, state.values);
  const drawn = state.fields.filter((field) => field.supported && (field.editable || state.values[field.key]));
  const limits = dateLimits(drawn, state.values);
  const save = async () => {
    if (lock.current) return;
    setChecked(true);
    if (missing.length) return setError(`Falta preencher: ${missing.map((field) => field.label).join(', ')}.`);
    const order = dateOrderError(drawn, state.values);
    if (order) return setError(order);
    const values = valuesToSend(state.fields, state.values, editing ? state.base : null);
    if (editing && !Object.keys(values).length) return setError('Ainda não mudou nada.');
    lock.current = true;
    setSaving(true);
    setError('');
    try {
      const saved = editing
        ? await api.updateRecord(form.menu.key, form.record_id, values)
        : await api.createRecord(form.menu.key, form.tab, values);
      onSaved(saved.message);
    } catch (reason) {
      setError(messageOf(reason));
    }
    lock.current = false;
    setSaving(false);
  };

  const onSite = state.fields.filter((field) => !field.supported);
  if (form.site_only) {
    return (
      <Placeholder
        title="Este registo faz-se no site"
        message={`Tem campos obrigatórios que o aplicativo ainda não sabe preencher: ${onSite.map((field) => field.label).join(', ')}.`}
      />
    );
  }
  return (
    <View style={styles.fill}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
        <View style={styles.fields}>
          {drawn.map((field) => (
            <FieldInput
              key={field.key}
              field={field}
              value={state.values[field.key] ?? ''}
              minDate={limits[field.key]?.iso}
              onChange={(value) => change(field, value)}
              error={checked && missing.includes(field) ? 'Preencha este campo.' : undefined}
            />
          ))}
          {drawn.some((field) => field.editable) ? null : <Text tone="muted">Não há campos para preencher aqui.</Text>}
        </View>
        {onSite.length ? (
          <Text size="small" tone="muted">Só no site, por agora: {onSite.map((field) => field.label).join(', ')}.</Text>
        ) : null}
      </ScrollView>
      <View style={[styles.footer, { paddingBottom: insets.bottom + 12 }]}>
        <ErrorNote message={error} />
        <Button label="Gravar" busy={saving || updating} onPress={() => void save()} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  tabs: { gap: 8, paddingHorizontal: 20, paddingBottom: 10 },
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 24, gap: 16 },
  fields: { gap: 20 },
  footer: { paddingHorizontal: 20, paddingTop: 10, gap: 10 },
});

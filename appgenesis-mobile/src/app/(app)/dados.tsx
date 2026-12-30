// Meus dados: as mesmas abas, campos e regras do site. Grava-se uma aba de cada vez, como lá.
import { Stack, useRouter } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { BackHandler, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import * as api from '@/api';
import { FieldInput } from '@/fields';
import {
  fitRows, isBlank, mergeValues, missingFields, missingInRow, newRow, rowsOf, rowsToSend, valuesOf, valuesToSend,
  type Row, type Values,
} from '@/form';
import { useSession } from '@/session';
import { useLoad } from '@/useLoad';
import { Button, Card, Chip, Confirm, ErrorNote, Notice, Placeholder, Screen, Text } from '@/ui';

const TYPING_MS = 500;
const messageOf = (reason: unknown) => (reason instanceof Error ? reason.message : 'Não foi possível gravar.');

export default function MyData() {
  const router = useRouter();
  const { setUser } = useSession();
  const [tab, setTab] = useState('');
  const [dirty, setDirty] = useState(false);
  const [notice, setNotice] = useState('');
  // O que falta confirmar com texto por gravar: sair, ou mudar de aba.
  const [leaving, setLeaving] = useState<{ tab?: string } | null>(null);
  const load = useCallback(() => api.getMyData(tab), [tab]);
  const { data, error, loading, reload } = useLoad(load);

  const close = () => (router.canGoBack() ? router.back() : router.replace('/conta'));
  const go = (next: { tab?: string }) => {
    setDirty(false);
    setNotice('');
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
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.fill}>
      <Screen title={data?.menu.label || 'Meus dados'} back onBack={() => ask({})}>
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
          <Body
            key={data.tab}
            form={data}
            notice={notice}
            onDirty={() => {
              setDirty(true);
              setNotice('');
            }}
            onSaved={async (message, user) => {
              setUser(user);
              setDirty(false);
              setNotice(message);
              // O formulário volta a abrir com o que ficou gravado; as abas também podem mudar.
              await reload();
            }}
          />
        ) : (
          <Placeholder
            loading={loading}
            title="Não foi possível abrir os seus dados"
            message={error}
            action="Tentar de novo"
            onAction={() => void reload()}
          />
        )}
        {leaving ? (
          <Confirm
            title="Sair sem gravar?"
            message="O que mudou nesta aba perde-se."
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

type Rows = Record<string, Row[]>;
type State = { fields: api.FormField[]; values: Values; base: Values; groups: api.FormGroup[]; rows: Rows };

const fitAll = (groups: api.FormGroup[], rows: Rows): Rows =>
  Object.fromEntries(groups.map((group) => [group.key, fitRows(group, rows[group.key] ?? rowsOf(group))]));

function Body({ form, notice, onDirty, onSaved }: {
  form: api.ProfileForm;
  notice: string;
  onDirty: () => void;
  onSaved: (message: string, user: { name: string; email: string }) => Promise<void>;
}) {
  const insets = useSafeAreaInsets();
  const [state, setState] = useState<State>(() => {
    const values = valuesOf(form.fields);
    return { fields: form.fields, values, base: values, groups: form.groups, rows: fitAll(form.groups, {}) };
  });
  const [updating, setUpdating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [checked, setChecked] = useState(false);
  const [error, setError] = useState('');
  const lock = useRef(false);
  const slots = useRef(0);
  const turn = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(
    () => () => {
      turn.current += 1;
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  const refresh = async ({ fields, values, base }: State, mine: number) => {
    try {
      const next = await api.getMyData(form.tab, valuesToSend(fields, values, base));
      if (mine !== turn.current) return;
      setState((now) => ({
        fields: next.fields,
        values: mergeValues(next.fields, values, now.values),
        base: { ...valuesOf(next.fields), ...now.base },
        groups: next.groups,
        rows: fitAll(next.groups, now.rows),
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
    if (!field.refresh && !updating) return;
    const mine = ++turn.current;
    setUpdating(true);
    if (timer.current) clearTimeout(timer.current);
    const typed = !['list', 'date', 'flag'].includes(field.type);
    timer.current = setTimeout(() => void refresh(next, mine), typed ? TYPING_MS : 0);
  };

  const changeRows = (group: api.FormGroup, edit: (rows: Row[]) => Row[]) => {
    setState((now) => ({ ...now, rows: { ...now.rows, [group.key]: edit(now.rows[group.key] ?? []) } }));
    setError('');
    onDirty();
  };

  const addRow = (group: api.FormGroup) => {
    slots.current += 1;
    const row = newRow(group, `mais-${slots.current}`);
    changeRows(group, (rows) => [...rows, row]);
  };

  const missing = missingFields(state.fields, state.values);
  const missingRow = state.groups
    .flatMap((group) => (state.rows[group.key] ?? []).map((row, index) => ({ group, index, fields: missingInRow(group, row) })))
    .find((item) => item.fields.length);

  const save = async () => {
    if (lock.current) return;
    setChecked(true);
    if (missing.length) return setError(`Falta preencher: ${missing.map((field) => field.label).join(', ')}.`);
    if (missingRow) {
      const labels = missingRow.fields.map((field) => field.label).join(', ');
      return setError(`${missingRow.group.label} ${missingRow.index + 1}: falta preencher ${labels}.`);
    }
    const values = valuesToSend(state.fields, state.values, state.base);
    const groups: Record<string, api.RowValues[]> = {};
    for (const group of state.groups) {
      const rows = rowsToSend(group, state.rows[group.key] ?? []);
      if (rows) groups[group.key] = rows;
    }
    if (!Object.keys(values).length && !Object.keys(groups).length) return setError('Ainda não mudou nada.');
    lock.current = true;
    setSaving(true);
    setError('');
    try {
      const saved = await api.saveMyData(form.tab, values, groups);
      await onSaved(saved.message, saved.user);
    } catch (reason) {
      setError(messageOf(reason));
    }
    lock.current = false;
    setSaving(false);
  };

  const drawn = state.fields.filter((field) => field.supported);
  const canSave = form.can_edit && (drawn.some((field) => field.editable)
    || state.groups.some((group) => group.can_add || group.rows.some((row) => row.fields.some((field) => field.editable))));
  return (
    <View style={styles.fill}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
        <Notice message={notice} />
        {drawn.map((field) => (
          <FieldInput
            key={field.key}
            field={field}
            value={state.values[field.key] ?? ''}
            onChange={(value) => change(field, value)}
            error={checked && missing.includes(field) ? 'Preencha este campo.' : undefined}
          />
        ))}
        {state.groups.map((group) => (
          <Group
            key={group.key}
            group={group}
            rows={state.rows[group.key] ?? []}
            checked={checked}
            onRows={(edit) => changeRows(group, edit)}
            onAdd={() => addRow(group)}
          />
        ))}
        {drawn.length || state.groups.length ? null : <Text tone="muted">Não há dados para mostrar aqui.</Text>}
      </ScrollView>
      {canSave ? (
        <View style={[styles.footer, { paddingBottom: insets.bottom + 12 }]}>
          <ErrorNote message={error} />
          <Button label="Guardar" busy={saving || updating} onPress={() => void save()} />
        </View>
      ) : null}
    </View>
  );
}

function Group({ group, rows, checked, onRows, onAdd }: {
  group: api.FormGroup;
  rows: Row[];
  checked: boolean;
  onRows: (edit: (rows: Row[]) => Row[]) => void;
  onAdd: () => void;
}) {
  const counted = group.count !== null;
  const setValue = (slot: string, key: string, value: string) =>
    onRows((now) => now.map((row) => (row.slot === slot ? { ...row, values: { ...row.values, [key]: value } } : row)));
  const clear = (slot: string) =>
    onRows((now) => (counted
      ? now.map((row) => (row.slot === slot
        ? { ...row, values: Object.fromEntries(Object.keys(row.values).map((key) => [key, ''])) }
        : row))
      : now.filter((row) => row.slot !== slot)));
  return (
    <View style={styles.group}>
      <Text accessibilityRole="header" size="title" bold>{group.label}</Text>
      {rows.map((row, index) => {
        const name = `${group.item_label || group.label} ${index + 1}`;
        const missing = checked ? missingInRow(group, row) : [];
        return (
          <Card key={row.slot} style={styles.row}>
            <Text bold>{name}</Text>
            {row.fields.map((field) => (
              <FieldInput
                key={field.key}
                field={field}
                value={row.values[field.key] ?? ''}
                onChange={(value) => setValue(row.slot, field.key, value)}
                error={missing.includes(field) ? 'Preencha este campo.' : undefined}
              />
            ))}
            {group.can_add && !(counted && isBlank(row)) ? (
              <Button
                plain
                tone="error"
                label={counted ? 'Limpar' : 'Remover'}
                accessibilityLabel={`${counted ? 'Limpar' : 'Remover'} ${name}`}
                onPress={() => clear(row.slot)}
              />
            ) : null}
          </Card>
        );
      })}
      {rows.length ? null : (
        <Text tone="muted">
          {counted && group.can_add && group.quantity_label ? `Indique primeiro: ${group.quantity_label}` : 'Sem registos.'}
        </Text>
      )}
      {group.can_add && !counted && rows.length < group.max ? (
        <Button soft label="Acrescentar" onPress={onAdd} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  tabs: { gap: 8, paddingHorizontal: 20, paddingBottom: 10 },
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 24, gap: 20 },
  group: { gap: 12 },
  row: { flexDirection: 'column', alignItems: 'stretch', gap: 14 },
  footer: { paddingHorizontal: 20, paddingTop: 10, gap: 10 },
});

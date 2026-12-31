import { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator, FlatList, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, TextInput, View,
  type ScrollViewInstance,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { pendingConfirmation, searchActions, suggestedActions, withQuestion, withReply, withSpeech, type AdamTurn } from '@/adam';
import * as api from '@/api';
import { FieldInput } from '@/fields';
import { MicButton } from '@/MicButton';
import { useSession } from '@/session';
import { AdamFace, Button, Chip, ErrorNote, Icon, Placeholder, Screen, Sheet, Text, usePalette } from '@/ui';

const MAX_MESSAGE = 500;
const MAX_CHOICES = 6;
const messageOf = (error: unknown) => (error instanceof Error ? error.message : 'Não foi possível falar com o Adam.');

export default function Adam() {
  const { adam } = useSession();
  if (!adam) {
    return (
      <Screen title="Adam" back>
        <Placeholder title="O Adam não está disponível" message="Pode ter mudado no site. Peça acesso a um administrador da entidade." />
      </Screen>
    );
  }
  return <Conversation status={adam} />;
}

type Send = (shown: string, question: api.AdamQuestion) => void;

function Conversation({ status }: { status: api.AdamStatus }) {
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  const { adamTurns: turns, setAdamTurns: setTurns, refreshAdam } = useSession();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [listening, setListening] = useState(false);
  const [sheet, setSheet] = useState<'' | 'acoes' | 'historico'>('');
  const [form, setForm] = useState<{ capability: string; fields: string[] } | null>(null);
  const thread = useRef<ScrollViewInstance>(null);
  // Trava já: entre dois toques seguidos o estado ainda não mudou.
  const sending = useRef(false);
  const pending = pendingConfirmation(turns);

  const run = async (task: () => Promise<void>, failed?: () => void) => {
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    setError('');
    try {
      await task();
    } catch (reason) {
      failed?.();
      setError(messageOf(reason));
    } finally {
      sending.current = false;
      setBusy(false);
    }
  };

  const send: Send = (shown, question) => {
    const before = turns;
    const typed = text;
    const openForm = form;
    void run(
      async () => {
        setTurns((current) => withQuestion(current, shown));
        setText('');
        setForm(null);
        const reply = await api.askAdam(question);
        setTurns((current) => withReply(current, reply, question.message));
      },
      // Sem resposta, a conversa volta ao que estava e o que se escreveu não se perde.
      () => {
        setTurns(() => before);
        setText(typed);
        setForm(openForm);
      },
    );
  };
  const blocked = busy || listening || Boolean(pending);
  const write = () => {
    const message = text.trim();
    if (message && !blocked) send(message, { message });
  };
  const choose = (capability: api.AdamCapability) => {
    setSheet('');
    if (pending) return setError('Confirme ou cancele a operação pendente.');
    setError('');
    if (capability.fields.length) setForm({ capability: capability.key, fields: capability.fields });
    else send(capability.label, { message: capability.label, capability: capability.key });
  };
  const confirm = (cancel: boolean) =>
    run(async () => {
      const reply = await api.confirmAdam(pending, cancel);
      setTurns((current) => withReply(current, reply, ''));
      void refreshAdam();
    });
  const restart = () => {
    if (pending) return void confirm(true);
    setTurns(() => []);
    setForm(null);
    setText('');
    setError('');
    // O servidor também esquece o pedido em curso; a resposta não interessa.
    void api.askAdam({ message: 'cancelar' }).catch(() => undefined);
  };

  const last = turns[turns.length - 1];
  const missing = last?.from === 'adam' && last.reply.capability && last.reply.fields?.length
    ? { capability: last.reply.capability, fields: last.reply.fields } : null;
  const asked = form ?? missing;
  const capability = status.capabilities.find((item) => item.key === asked?.capability);
  return (
    // Por fora do ecrã todo, como nos formulários: assim o teclado não tapa a caixa de escrita.
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.fill}>
      <Screen title="Adam" subtitle="Assistente do Gênesis" back>
        <View style={styles.tools}>
          <Chip label="Ações" selected={false} onPress={() => setSheet('acoes')} />
          <Chip label="Histórico" selected={false} onPress={() => setSheet('historico')} />
          {turns.length ? <Chip label="Nova conversa" selected={false} onPress={restart} /> : null}
        </View>
        <ScrollView
          ref={thread}
          onContentSizeChange={() => thread.current?.scrollToEnd({ animated: true })}
          keyboardShouldPersistTaps="handled"
          style={styles.fill}
          contentContainerStyle={styles.thread}>
          <Bubble from="adam">
            <Text>Olá! Em que posso ajudar?</Text>
          </Bubble>
          {turns.length || form ? null : (
            <View style={styles.choices}>
              {suggestedActions(status).map((item) => (
                <Chip key={item.key} label={item.label} selected={false} onPress={() => choose(item)} />
              ))}
            </View>
          )}
          {turns.map((turn) => (
            <Turn key={turn.id} turn={turn} active={turn === last && !busy && !form} onChoose={choose} onSend={send} onBrowse={() => setSheet('acoes')} />
          ))}
          {pending && !busy ? (
            <View style={styles.confirm}>
              <Button label="Confirmar" style={styles.fill} onPress={() => void confirm(false)} />
              <Button soft label="Cancelar" style={styles.fill} onPress={() => void confirm(true)} />
            </View>
          ) : null}
          {asked && capability && !busy ? (
            <Fields
              key={`${last?.id ?? 0}-${asked.capability}-${asked.fields.join()}`}
              label={capability.label}
              capability={asked.capability}
              fields={asked.fields}
              onSend={send}
            />
          ) : null}
          {busy ? <ActivityIndicator color={palette.primary} accessibilityLabel="O Adam está a responder" style={styles.wait} /> : null}
          <ErrorNote message={error} />
        </ScrollView>
        <View style={[styles.compose, { paddingBottom: insets.bottom + 10, borderTopColor: palette.line }]}>
          <TextInput
            accessibilityLabel="Mensagem para o Adam"
            placeholder={pending ? 'Confirme ou cancele primeiro' : listening ? 'A ouvir…' : 'O que pretende fazer?'}
            placeholderTextColor={palette.muted}
            value={text}
            onChangeText={setText}
            editable={!pending && !listening}
            multiline
            maxLength={MAX_MESSAGE}
            style={[styles.input, { backgroundColor: palette.card, color: palette.text }]}
          />
          {status.voice ? (
            <MicButton
              text={text}
              disabled={busy || Boolean(pending)}
              onText={(written, heard) => setText(withSpeech(written, heard, MAX_MESSAGE))}
              onListening={setListening}
              onError={setError}
            />
          ) : null}
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Enviar"
            accessibilityState={{ disabled: blocked || !text.trim() }}
            disabled={blocked || !text.trim()}
            onPress={write}
            style={[styles.send, { backgroundColor: palette.primary, opacity: blocked || !text.trim() ? 0.4 : 1 }]}>
            <Icon name="ui-send" color={palette.onPrimary} />
          </Pressable>
        </View>
        {sheet === 'acoes' ? <Actions items={status.capabilities} onChoose={choose} onClose={() => setSheet('')} /> : null}
        {sheet === 'historico' ? <History status={status} onClose={() => setSheet('')} /> : null}
      </Screen>
    </KeyboardAvoidingView>
  );
}

// ---------------------------------------------------------------------------
// Mensagens
// ---------------------------------------------------------------------------
function Bubble({ from, children }: { from: 'pessoa' | 'adam'; children: React.ReactNode }) {
  const palette = usePalette();
  if (from === 'pessoa') {
    return <View style={[styles.bubble, styles.mine, { backgroundColor: palette.tint }]}>{children}</View>;
  }
  return (
    <View style={styles.answer}>
      <AdamFace size={28} />
      <View accessibilityLiveRegion="polite" style={[styles.bubble, styles.his, { backgroundColor: palette.card }]}>{children}</View>
    </View>
  );
}

/** Só a última resposta tem botões: escolher numa antiga responderia a outra pergunta. */
function Turn({ turn, active, onChoose, onSend, onBrowse }: {
  turn: AdamTurn; active: boolean; onChoose: (capability: api.AdamCapability) => void; onSend: Send; onBrowse: () => void;
}) {
  if (turn.from === 'pessoa') return <Bubble from="pessoa"><Text>{turn.text}</Text></Bubble>;
  const { reply, question } = turn;
  const capabilities = reply.capabilities ?? [];
  const pick = (item: api.AdamCapability) =>
    reply.suggested ? onSend(item.label, { message: question, capability: item.key, suggested: true }) : onChoose(item);
  const answer = (option: string) =>
    onSend(option, reply.capability && reply.option_field
      ? { message: option, capability: reply.capability, params: { [reply.option_field]: option } }
      : { message: option });
  return (
    <>
      <Bubble from="adam">
        <Text>{reply.message}</Text>
        {(reply.lines ?? []).map((line, index) => (
          <Text key={index} size="small">
            {line.map((item, position) => (
              <Text key={position} size="small">
                {position ? ' · ' : ''}<Text size="small" bold>{item.label}: </Text>{item.value}
              </Text>
            ))}
          </Text>
        ))}
        {reply.steps ? (
          <>
            <Text bold>{reply.steps.title}</Text>
            {reply.steps.items.map((step, index) => (
              <Text key={index} size="small">{index + 1}. <Text size="small" bold>{step.label}: </Text>{step.text}</Text>
            ))}
          </>
        ) : null}
      </Bubble>
      {active && (reply.options?.length || capabilities.length) ? (
        <View style={styles.choices}>
          {(reply.options ?? []).map((option) => <Chip key={option} label={option} selected={false} onPress={() => answer(option)} />)}
          {capabilities.slice(0, MAX_CHOICES).map((item) => <Chip key={item.key} label={item.label} selected={false} onPress={() => pick(item)} />)}
          {capabilities.length > MAX_CHOICES || reply.suggested ? <Chip label="Ver ações disponíveis" selected={false} onPress={onBrowse} /> : null}
        </View>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------------------------
// Dados que faltam: campos e listas vêm do servidor
// ---------------------------------------------------------------------------
function Fields({ label, capability, fields, onSend }: { label: string; capability: string; fields: string[]; onSend: Send }) {
  const palette = usePalette();
  const [form, setForm] = useState<api.AdamForm | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [checked, setChecked] = useState(false);
  const names = fields.join(',');
  const department = form?.fields.some((field) => field.refresh) ? values.department ?? '' : '';

  useEffect(() => {
    let active = true;
    api.getAdamForm(capability, names.split(','), department).then(
      (next) => {
        if (!active) return;
        setForm(next);
        setError('');
      },
      (reason: unknown) => {
        if (active) setError(messageOf(reason));
      },
    );
    return () => {
      active = false;
    };
  }, [capability, names, department, attempt]);

  const change = (field: api.AdamField, shown: string) => {
    const value = field.type === 'list' ? field.options.find((option) => option.label === shown)?.value ?? '' : shown;
    // Outro departamento, outras pessoas: a escolha anterior deixa de valer.
    setValues((current) => ({ ...current, [field.name]: value, ...(field.refresh ? { user: '' } : {}) }));
  };
  const shownValue = (field: api.AdamField) => {
    const value = values[field.name] ?? '';
    return field.type === 'list' ? field.options.find((option) => option.value === value)?.label ?? '' : value;
  };
  const submit = () => {
    if (!form) return;
    setChecked(true);
    if (form.fields.some((field) => !shownValue(field).trim())) return;
    const summary = form.fields.map((field) => `${field.label}: ${shownValue(field)}`).join(' · ');
    onSend(`${label}. ${summary}`, {
      message: label, capability, params: Object.fromEntries(form.fields.map((field) => [field.name, values[field.name] ?? ''])),
    });
  };
  return (
    <View style={[styles.form, { backgroundColor: palette.card }]}>
      <Text bold>{label}</Text>
      {form ? form.fields.map((field) => (
        <View key={field.name} style={styles.field}>
          <FieldInput
            field={{
              key: field.name, label: field.label, type: field.type, supported: true, editable: true, required: true,
              refresh: field.refresh, value: '', max_length: field.max_length, options: field.options.map((option) => option.label),
            }}
            value={shownValue(field)}
            onChange={(shown) => change(field, shown)}
            error={checked && !shownValue(field).trim() ? 'Preencha este campo.' : undefined}
          />
          {field.type === 'list' && !field.options.length && field.prompt ? <Text size="small" tone="muted">{field.prompt}</Text> : null}
        </View>
      )) : error ? null : <ActivityIndicator color={palette.primary} accessibilityLabel="A carregar" />}
      <ErrorNote message={error} />
      {error ? <Button plain label="Tentar de novo" onPress={() => setAttempt((value) => value + 1)} /> : null}
      {form ? <Button label="Continuar" onPress={submit} /> : null}
    </View>
  );
}

// ---------------------------------------------------------------------------
// Ações e histórico
// ---------------------------------------------------------------------------
function Actions({ items, onChoose, onClose }: { items: api.AdamCapability[]; onChoose: (item: api.AdamCapability) => void; onClose: () => void }) {
  const palette = usePalette();
  const [query, setQuery] = useState('');
  return (
    <Sheet title="Ações" onClose={onClose}>
      <TextInput
        accessibilityLabel="Pesquisar ação"
        placeholder="Pesquisar"
        placeholderTextColor={palette.muted}
        value={query}
        onChangeText={setQuery}
        autoCorrect={false}
        style={[styles.input, styles.search, { backgroundColor: palette.card, color: palette.text }]}
      />
      <FlatList
        data={searchActions(items, query)}
        keyExtractor={(item) => item.key}
        keyboardShouldPersistTaps="handled"
        style={styles.list}
        renderItem={({ item }) => (
          <Pressable accessibilityRole="button" onPress={() => onChoose(item)} style={[styles.row, { borderBottomColor: palette.line }]}>
            <Text>{item.label}</Text>
          </Pressable>
        )}
        ListEmptyComponent={<Text tone="muted">Nenhuma ação encontrada.</Text>}
      />
    </Sheet>
  );
}

function History({ status, onClose }: { status: api.AdamStatus; onClose: () => void }) {
  const palette = usePalette();
  const { refreshAdam } = useSession();
  useEffect(() => {
    void refreshAdam();
  }, [refreshAdam]);
  return (
    <Sheet title="Histórico recente" onClose={onClose}>
      <FlatList
        data={[...status.history].reverse()}
        keyExtractor={(item, index) => `${item.time}-${index}`}
        style={styles.list}
        renderItem={({ item }) => (
          <View style={[styles.row, { borderBottomColor: palette.line }]}>
            <Text>{status.capabilities.find((capability) => capability.key === item.capability)?.label ?? item.capability}</Text>
            <Text size="small" tone="muted">{new Date(item.time).toLocaleString('pt-PT')} · {item.state}</Text>
          </View>
        )}
        ListEmptyComponent={<Text tone="muted">Ainda não há pedidos.</Text>}
      />
    </Sheet>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  tools: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, paddingHorizontal: 20, paddingBottom: 8 },
  thread: { paddingHorizontal: 20, paddingVertical: 12, gap: 14 },
  answer: { flexDirection: 'row', alignItems: 'flex-end', gap: 8, paddingRight: 24 },
  bubble: { borderRadius: 18, paddingHorizontal: 16, paddingVertical: 12, gap: 8 },
  mine: { alignSelf: 'flex-end', maxWidth: '85%', borderBottomRightRadius: 6 },
  his: { flexShrink: 1, borderBottomLeftRadius: 6 },
  choices: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, paddingLeft: 36 },
  confirm: { flexDirection: 'row', gap: 10 },
  wait: { alignSelf: 'flex-start', marginLeft: 36 },
  form: { borderRadius: 18, padding: 16, gap: 14 },
  field: { gap: 4 },
  compose: { flexDirection: 'row', alignItems: 'flex-end', gap: 10, paddingHorizontal: 16, paddingTop: 10, borderTopWidth: StyleSheet.hairlineWidth },
  input: { flex: 1, minHeight: 48, maxHeight: 120, borderRadius: 24, paddingHorizontal: 18, paddingVertical: 12, fontSize: 16 },
  search: { flex: 0 },
  send: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center' },
  list: { flexGrow: 0 },
  row: { minHeight: 48, justifyContent: 'center', paddingVertical: 12, borderBottomWidth: StyleSheet.hairlineWidth },
});

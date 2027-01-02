// Rever uma fatura da Cantina no app e registar a compra. Regras: docs/specs/cantina-pos-v1.md
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Image, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, TextInput, useWindowDimensions, View, type TextInputProps } from 'react-native';

import * as api from '@/api';
import { BarcodeSheet } from '@/BarcodeSheet';
import {
  blankLine, choiceLabel, choiceOf, IGNORE, IGNORE_LABEL, isUsed, money, NEW, NEW_LABEL, SOURCE_LABELS, sums, unitCost,
  withCode, type InvoiceLine,
} from '@/fatura';
import { FieldInput } from '@/fields';
import { Button, Card, Confirm, ErrorNote, Notice, Placeholder, Screen, Sheet, Skeleton, Tag, Text, usePalette } from '@/ui';
import { recordChanged } from '@/useChanges';
import { useLoad } from '@/useLoad';

const POLL_MS = 3000;
const messageOf = (reason: unknown) => (reason instanceof Error ? reason.message : 'Não foi possível concluir. Tente outra vez.');

export default function InvoiceScreen() {
  const { number: param = '' } = useLocalSearchParams<{ number?: string }>();
  const number = Number(param);
  const load = useCallback(() => api.getInvoice(number), [number]);
  const { data, error, loading, reload } = useLoad(load);
  const reading = data?.state === 'reading';

  useEffect(() => {
    if (!reading) return;
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    const watch = async () => {
      // Sem rede: tenta outra vez.
      const state = await api.getInvoiceState(number).then((answer) => answer.state, () => 'reading' as const);
      if (closed) return;
      if (state !== 'reading') return void reload();
      timer = setTimeout(() => void watch(), POLL_MS);
    };
    timer = setTimeout(() => void watch(), POLL_MS);
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, [number, reading, reload]);

  let content;
  if (!data) {
    content = loading ? <Placeholder loading /> : (
      <View style={styles.block}>
        <ErrorNote message={error || 'Não foi possível abrir a fatura.'} />
        <Button label="Tentar outra vez" onPress={() => void reload()} />
      </View>
    );
  } else if (reading) {
    content = (
      <View style={styles.block} accessibilityLiveRegion="polite">
        <Text bold>A ler a fatura. Costuma demorar cerca de um minuto.</Text>
        <Text>Pode sair deste ecrã: ela fica à espera em Faturas.</Text>
        <Skeleton height={44} radius={12} />
        <Skeleton height={44} radius={12} />
        <Skeleton height={44} radius={12} />
        <Pages invoice={data} />
      </View>
    );
  } else if (data.state === 'done') {
    content = <Placeholder icon="file-text" title="Fatura registada" message="Esta fatura já é uma compra. Veja-a no site, em Compras e stock." />;
  } else {
    // A chave recomeça o formulário quando há uma leitura nova.
    content = <Review key={JSON.stringify(data.draft)} invoice={data} onReload={reload} />;
  }
  return (
    <Screen title={`Fatura ${param}`} back>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.fill}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">{content}</ScrollView>
      </KeyboardAvoidingView>
    </Screen>
  );
}

// ---------------------------------------------------------------------------
// Rever e registar
// ---------------------------------------------------------------------------
function Review({ invoice, onReload }: { invoice: api.Invoice; onReload: () => Promise<void> }) {
  const router = useRouter();
  const [draft, setDraft] = useState(() => ({
    ...invoice.draft, lines: invoice.draft.lines.length ? invoice.draft.lines : [blankLine()],
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [asking, setAsking] = useState<'read' | 'discard' | null>(null);
  const [scanning, setScanning] = useState<number | null>(null);
  const set = (values: Partial<api.InvoiceDraft>) => setDraft((current) => ({ ...current, ...values }));
  const setLine = (index: number, change: (line: InvoiceLine) => InvoiceLine) =>
    setDraft((current) => ({ ...current, lines: current.lines.map((line, at) => (at === index ? change(line) : line)) }));
  const total = sums(draft.lines, draft.total);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(false);
    }
  };
  const leave = (message: string) => {
    recordChanged(message);
    router.back();
  };
  const save = () => run(async () =>
    leave((await api.registerInvoice(invoice.number, { ...draft, lines: draft.lines.filter(isUsed) })).message));
  const readAgain = () => run(async () => {
    await api.readInvoiceAgain(invoice.number);
    await onReload();
  });
  const discard = () => run(async () => leave((await api.discardInvoice(invoice.number)).message));

  return (
    <View style={styles.block}>
      {invoice.state === 'failed' ? <ErrorNote message={invoice.problem} /> : null}
      {invoice.repeated ? <ErrorNote message={`Esta fatura já está na compra ${invoice.repeated}. Se for a mesma, descarte-a.`} /> : null}
      <Pages invoice={invoice} />
      {invoice.can_save ? (
        <>
          <Notice message="Confirme cada linha com a fatura. Nada entra no stock antes de guardar." />
          <Card style={styles.form}>
            <Line label="Fornecedor (obrigatório)" value={draft.supplier} onChangeText={(supplier) => set({ supplier })} autoCapitalize="words" />
            <FieldInput
              field={{ key: 'date', label: 'Data', type: 'date', supported: true, editable: true, required: true, refresh: false, value: '' }}
              value={draft.date}
              onChange={(date) => set({ date })}
            />
            <Line label="Número da fatura" value={draft.invoice} onChangeText={(value) => set({ invoice: value })} autoCapitalize="characters" />
            <Line label="Total da fatura em euros" value={draft.total} onChangeText={(value) => set({ total: value })} keyboardType="decimal-pad" />
            <Line label="Notas" value={draft.notes} onChangeText={(notes) => set({ notes })} multiline />
          </Card>
          {draft.lines.map((line, index) => (
            <LineCard
              key={index}
              position={index + 1}
              line={line}
              invoice={invoice}
              onChange={(values) => setLine(index, (current) => ({ ...current, ...values }))}
              onScan={() => setScanning(index)}
            />
          ))}
          <Button soft label="Juntar linha" onPress={() => set({ lines: [...draft.lines, blankLine()] })} />
          <Card style={styles.sums}>
            <Sum label="Total da fatura" value={total.total} />
            <Sum label="Entra no stock" value={total.kept} />
            <Sum label="Ficou de fora" value={total.ignored} />
            <Sum label="Diferença" value={total.difference} />
          </Card>
          {total.difference ? <ErrorNote message="As linhas não somam o total da fatura. Confirme os valores antes de guardar." /> : null}
          <ErrorNote message={error} />
          <Button label="Guardar" busy={busy} onPress={() => void save()} />
          <Button plain label="Cancelar" disabled={busy} onPress={() => router.back()} />
          <Button soft label="Ler outra vez" disabled={busy} onPress={() => setAsking('read')} />
        </>
      ) : <ErrorNote message={error} />}
      {invoice.can_discard ? <Button plain tone="error" label="Descartar fatura" disabled={busy} onPress={() => setAsking('discard')} /> : null}
      {asking === 'read' ? (
        <Confirm
          title="Ler outra vez" message="O que escreveu nas linhas perde-se e fica a leitura nova." action="Ler outra vez"
          onConfirm={() => void readAgain()} onClose={() => setAsking(null)}
        />
      ) : null}
      {asking === 'discard' ? (
        <Confirm
          danger title="Descartar fatura" message="Apaga a fatura e as fotografias. Não se pode desfazer." action="Descartar fatura"
          onConfirm={() => void discard()} onClose={() => setAsking(null)}
        />
      ) : null}
      {scanning !== null ? (
        <BarcodeSheet
          onClose={() => setScanning(null)}
          onCode={(code) => {
            setLine(scanning, (line) => withCode(line, code, invoice.products));
            setScanning(null);
          }}
        />
      ) : null}
    </View>
  );
}

function LineCard({
  position, line, invoice, onChange, onScan,
}: { position: number; line: InvoiceLine; invoice: api.Invoice; onChange: (values: Partial<InvoiceLine>) => void; onScan: () => void }) {
  const options = [
    ...(invoice.can_create_products ? [NEW_LABEL] : []), IGNORE_LABEL, ...invoice.products.map((product) => product.name),
  ];
  const ignored = line.choice === IGNORE;
  return (
    <Card style={styles.form}>
      <Text bold tone={ignored ? 'muted' : 'text'} style={ignored && styles.ignored}>{`${position}. ${line.text || 'Linha juntada à mão'}`}</Text>
      {line.source ? <Tag label={SOURCE_LABELS[line.source]} tone={line.source === 'sugestao' ? 'amarelo' : ''} /> : null}
      {line.weighed ? <Tag label="A peso: confirme as unidades" tone="amarelo" /> : null}
      <FieldInput
        field={{ key: 'choice', label: 'Artigo', type: 'list', supported: true, editable: true, required: true, refresh: false, value: '', options }}
        value={choiceLabel(line.choice, invoice.products)}
        // A pessoa escolheu: deixou de ser uma sugestão.
        onChange={(label) => onChange({ choice: choiceOf(label, invoice.products), source: '' })}
      />
      {ignored ? <Text tone="muted">{line.paid ? `${line.paid} €, fica de fora` : 'Fica de fora'}</Text> : (
        <>
          <View style={styles.pair}>
            <Line half label="Quantidade" value={line.packages} onChangeText={(packages) => onChange({ packages })} keyboardType="number-pad" />
            <Line half label="Unidades em cada" value={line.units} onChangeText={(units) => onChange({ units })} keyboardType="number-pad" />
          </View>
          <View style={styles.pair}>
            <Line half label="Valor pago em euros" value={line.paid} onChangeText={(paid) => onChange({ paid })} keyboardType="numbers-and-punctuation" />
            <View style={[styles.line, styles.fill]}>
              <Text size="small" bold>Custo unitário</Text>
              <Text size="title">{unitCost(line)}</Text>
            </View>
          </View>
        </>
      )}
      {line.choice === NEW ? (
        <>
          <Line label="Nome do artigo (obrigatório)" value={line.name} onChangeText={(name) => onChange({ name })} />
          <Line label="Código de barras (obrigatório)" value={line.barcode} onChangeText={(barcode) => onChange({ barcode })} autoCapitalize="none" />
          <Button soft label="Ler o código com a câmara" onPress={onScan} />
          <FieldInput
            field={{ key: 'final', label: 'Vende-se no ponto de venda', type: 'flag', supported: true, editable: true, required: false, refresh: false, value: '' }}
            value={line.is_final ? '1' : '0'}
            onChange={(value) => onChange({ is_final: value === '1' })}
          />
          {line.is_final ? (
            <Line label="Preço de venda em euros (obrigatório)" value={line.price} onChangeText={(price) => onChange({ price })} keyboardType="decimal-pad" />
          ) : null}
        </>
      ) : null}
    </Card>
  );
}

function Sum({ label, value }: { label: string; value: number | null }) {
  return (
    <View style={styles.sum}>
      <Text size="small" tone="muted">{label}</Text>
      <Text bold>{value === null ? '-' : money(value)}</Text>
    </View>
  );
}

function Line({ label, half, ...input }: TextInputProps & { label: string; half?: boolean }) {
  const palette = usePalette();
  return (
    <View style={[styles.line, half && styles.fill]}>
      <Text size="small" bold>{label}</Text>
      <TextInput
        {...input}
        accessibilityLabel={label}
        style={[styles.input, { backgroundColor: palette.bg, borderColor: palette.primary, color: palette.text }]}
      />
    </View>
  );
}

// ---------------------------------------------------------------------------
// Ver a fotografia da fatura
// ---------------------------------------------------------------------------
function Pages({ invoice }: { invoice: api.Invoice }) {
  const [page, setPage] = useState<number | null>(null);
  return (
    <>
      <View style={styles.pages}>
        {invoice.pages.map((number) => (
          <Button key={number} soft label={`Ver página ${number}`} onPress={() => setPage(number)} />
        ))}
      </View>
      {page !== null ? <PageSheet number={invoice.number} page={page} onClose={() => setPage(null)} /> : null}
    </>
  );
}

function PageSheet({ number, page, onClose }: { number: number; page: number; onClose: () => void }) {
  const window = useWindowDimensions();
  const load = useCallback(() => api.getInvoicePage(number, page), [number, page]);
  const { data, error, loading } = useLoad(load);
  const [zoomed, setZoomed] = useState(false);
  const [ratio, setRatio] = useState(3 / 4);
  const width = (window.width - 40) * (zoomed ? 2.5 : 1);
  return (
    <Sheet title={`Página ${page}`} onClose={onClose}>
      <ErrorNote message={error} />
      {loading && !data ? <Skeleton height={320} radius={12} /> : null}
      {data && !data.image ? <Text>Este ficheiro é um PDF. Abra-o no site, em Compras e stock.</Text> : null}
      {data?.image ? (
        <ScrollView style={{ maxHeight: window.height * 0.6 }}>
          <ScrollView horizontal>
            <Image
              source={{ uri: data.image }}
              accessibilityLabel={`Página ${page} da fatura`}
              onLoad={({ nativeEvent: { source } }) => source?.height && setRatio(source.width / source.height)}
              style={{ width, height: width / ratio }}
            />
          </ScrollView>
        </ScrollView>
      ) : null}
      {data?.image ? <Button soft label={zoomed ? 'Ver inteira' : 'Aumentar'} onPress={() => setZoomed(!zoomed)} /> : null}
      <Button plain label="Fechar" onPress={onClose} />
    </Sheet>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 28 },
  block: { gap: 16 },
  form: { gap: 14 },
  pair: { flexDirection: 'row', gap: 12 },
  line: { gap: 6 },
  input: { borderWidth: 1, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 10, fontSize: 17, minHeight: 48 },
  ignored: { textDecorationLine: 'line-through' },
  sums: { flexDirection: 'row', flexWrap: 'wrap', gap: 16 },
  sum: { gap: 2, minWidth: 110 },
  pages: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
});

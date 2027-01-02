// Scanner de Mercadorias: entrada ou saída, fotografias, a pessoa confirma e só então o stock muda.
// Regras: docs/specs/mercadorias-v1.md.
import { useState } from 'react';
import { Image, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import * as api from '@/api';
import { FieldInput } from '@/fields';
import { newRequestId } from '@/pos';
import { Shutter } from '@/Shutter';
import { addRead, emptyLine, problem, quantityOf, step as stepLine, toBody, type Direction, type Line } from '@/supplies';
import { recordChanged } from '@/useChanges';
import { useLoad } from '@/useLoad';
import {
  Button, Card, Chip, Confirm, ErrorNote, Notice, Placeholder, Screen, Skeleton, Text, usePalette,
} from '@/ui';

type Step = 'start' | 'photos' | 'reading' | 'failed' | 'review';
type Register = NonNullable<api.SuppliesStart['register']>;

const TITLES: Record<Direction, string> = { entry: 'Entrada', exit: 'Saída' };
// Até três fotografias no mesmo pedido: mais pequenas do que as de um livro.
const PHOTO_SIZE = '1920x1440';
const MAX_SHOWN = 30;
// O servidor respondeu e não gravou: a lista pode mudar. Qualquer outra falha deixa a dúvida.
const REFUSED = new Set(['MOVIMENTO_RECUSADO', 'PEDIDO_RECUSADO', 'PEDIDO_INVALIDO', api.SESSION_ENDED]);

const fold = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const messageOf = (reason: unknown, fallback: string) => (reason instanceof Error ? reason.message : fallback);
const inputField = (key: string, label: string, type: string, extra: Partial<api.FormField> = {}): api.FormField => ({
  key, label, type, supported: true, editable: true, required: false, refresh: false, value: '', ...extra,
});

export default function SuppliesScanner() {
  const { data, error: loadError, loading, reload } = useLoad(api.getSupplies);
  const [step, setStep] = useState<Step>('start');
  const [direction, setDirection] = useState<Direction>('entry');
  const [photos, setPhotos] = useState<string[]>([]);
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [leaving, setLeaving] = useState(false);
  // Muda a cada registo: o formulário recomeça com os valores iniciais e um código novo.
  const [round, setRound] = useState(0);

  const restart = (message = '') => {
    setPhotos([]);
    setLines([]);
    setError('');
    setNotice(message);
    setRound((value) => value + 1);
    setStep('start');
  };
  const begin = (chosen: Direction, scanner: boolean) => {
    setDirection(chosen);
    setNotice('');
    if (!scanner) setLines([emptyLine()]);
    setStep(scanner ? 'photos' : 'review');
  };

  const register = data?.register;
  const read = async () => {
    setStep('reading');
    setError('');
    try {
      const result = await api.readSupplies(photos);
      const canCreate = direction === 'entry' && Boolean(register?.can_create_products);
      setLines((current) => addRead(current, result.lines, canCreate));
      setPhotos([]);
      setStep('review');
    } catch (reason) {
      setError(messageOf(reason, 'Não foi possível ler as fotografias.'));
      setStep('failed');
    }
  };

  let content;
  if (!data) {
    content = loading ? <Placeholder loading /> : (
      <View style={styles.block}>
        <ErrorNote message={loadError || 'Não foi possível abrir o Scanner.'} />
        <Button label="Tentar outra vez" onPress={() => void reload()} />
      </View>
    );
  } else if (!register || step === 'start') {
    content = (
      <View style={styles.block}>
        <Notice message={notice} />
        {register ? (
          <>
            <Text bold>O que vai registar?</Text>
            <Button label="Entrada de mercadoria" onPress={() => begin('entry', register.scanner)} />
            <Button soft label="Saída de mercadoria" onPress={() => begin('exit', register.scanner)} />
            {register.scanner ? null : (
              <Text size="small" tone="muted">A leitura de fotografias não está ligada. Pode juntar os produtos à mão.</Text>
            )}
          </>
        ) : null}
        <StockList products={data.products} />
      </View>
    );
  } else if (step === 'reading') {
    content = (
      <View style={styles.block} accessibilityLiveRegion="polite">
        <Text bold>A reconhecer os produtos. Demora alguns segundos.</Text>
        <Skeleton height={44} radius={12} />
        <Skeleton height={44} radius={12} />
        <Skeleton height={44} radius={12} />
      </View>
    );
  } else if (step === 'failed') {
    content = (
      <View style={styles.block}>
        <ErrorNote message={error} />
        <Button label="Ler outra vez" onPress={() => void read()} />
        <Button soft label="Tirar outras fotografias" onPress={() => { setPhotos([]); setStep('photos'); }} />
        <Button
          plain
          label="Juntar os produtos à mão"
          onPress={() => {
            setPhotos([]);
            if (!lines.length) setLines([emptyLine()]);
            setStep('review');
          }}
        />
      </View>
    );
  } else if (step === 'photos') {
    const full = photos.length >= register.max_photos;
    content = (
      <View style={styles.block}>
        <Text bold>{`${TITLES[direction]}: fotografe os produtos`}</Text>
        <Text>
          {lines.length
            ? 'Fotografe só o que ainda não está na lista.'
            : `Pode mostrar vários produtos na mesma fotografia. Deixe todas as embalagens à vista. Até ${register.max_photos} fotografias de cada vez.`}
        </Text>
        {photos.length ? (
          <View style={styles.row}>
            {photos.map((uri, index) => (
              <Image key={uri} source={{ uri }} accessibilityLabel={`Fotografia ${index + 1}`} style={styles.thumb} />
            ))}
          </View>
        ) : null}
        {photos.length ? (
          <Button
            label={photos.length === 1 ? 'Ler a fotografia' : `Ler as ${photos.length} fotografias`}
            onPress={() => void read()}
          />
        ) : null}
        {full ? null : (
          <Shutter
            label={photos.length ? 'Fotografar mais' : 'Fotografar'}
            subject="os produtos"
            size={PHOTO_SIZE}
            onPhoto={(uri) => setPhotos((current) => [...current, uri])}
          />
        )}
        {photos.length ? <Button plain label="Repetir as fotografias" onPress={() => setPhotos([])} /> : null}
        <Button
          plain
          label={lines.length ? 'Voltar à lista' : 'Juntar os produtos à mão'}
          onPress={() => {
            setPhotos([]);
            if (!lines.length) setLines([emptyLine()]);
            setStep('review');
          }}
        />
        <Text size="small" tone="muted">
          As fotografias seguem para um serviço de leitura (Claude, da Anthropic) e não ficam guardadas. Fotografe só os
          produtos, sem pessoas.
        </Text>
      </View>
    );
  }
  const reviewing = Boolean(register) && step !== 'start';
  return (
    <Screen
      title="Scanner de mercadorias"
      subtitle={reviewing ? TITLES[direction] : undefined}
      back
      onBack={reviewing ? () => (lines.length || photos.length ? setLeaving(true) : restart()) : undefined}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.fill}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          {content}
          {data && register && reviewing ? (
            // Fica montado enquanto se fotografa mais: o que já foi escolhido não se perde.
            <View style={step === 'review' ? null : styles.hidden}>
              <Review
                key={round}
                direction={direction}
                register={register}
                products={data.products}
                lines={lines}
                onLines={setLines}
                onMore={register.scanner ? () => setStep('photos') : undefined}
                onSaved={(message) => {
                  recordChanged('');
                  restart(message);
                  void reload();
                }}
                onCancel={() => setLeaving(true)}
              />
            </View>
          ) : null}
        </ScrollView>
      </KeyboardAvoidingView>
      {leaving ? (
        <Confirm
          title="Sair sem confirmar?"
          message="A lista que está no ecrã perde-se."
          action="Sair"
          danger
          onConfirm={() => restart()}
          onClose={() => setLeaving(false)}
        />
      ) : null}
    </Screen>
  );
}

// ---------------------------------------------------------------------------
// Consultar o stock
// ---------------------------------------------------------------------------
function StockList({ products }: { products: api.SuppliesProduct[] }) {
  const palette = usePalette();
  const [query, setQuery] = useState('');
  const found = products.filter((product) => fold(product.name).includes(fold(query.trim())));
  return (
    <Card style={styles.form}>
      <Text bold>Stock</Text>
      <TextInput
        accessibilityLabel="Pesquisar produto"
        value={query}
        onChangeText={setQuery}
        placeholder="Pesquisar"
        placeholderTextColor={palette.muted}
        autoCorrect={false}
        style={[styles.input, { backgroundColor: palette.bg, borderColor: palette.line, color: palette.text }]}
      />
      {found.slice(0, MAX_SHOWN).map((product) => (
        <View key={product.number} style={styles.row} accessible accessibilityLabel={`${product.name}: ${product.stock}`}>
          <Text style={styles.fill}>{product.name}</Text>
          <Text bold>{String(product.stock)}</Text>
        </View>
      ))}
      {found.length ? null : <Text tone="muted">Nada encontrado.</Text>}
      {found.length > MAX_SHOWN ? (
        <Text size="small" tone="muted">{`Mais ${found.length - MAX_SHOWN}. Pesquise pelo nome.`}</Text>
      ) : null}
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Confirmar e gravar
// ---------------------------------------------------------------------------
function Review({
  direction, register, products, lines, onLines, onMore, onSaved, onCancel,
}: {
  direction: Direction; register: Register; products: api.SuppliesProduct[]; lines: Line[];
  onLines: (lines: Line[]) => void; onMore?: () => void; onSaved: (message: string) => void; onCancel: () => void;
}) {
  const [requestKey] = useState(() => newRequestId().replaceAll('-', ''));
  const [origin, setOrigin] = useState(register.defaults.origin);
  const [supplier, setSupplier] = useState('');
  const [total, setTotal] = useState('');
  const [reason, setReason] = useState(register.defaults.reason_id);
  const [department, setDepartment] = useState(register.defaults.department_id);
  const [notes, setNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  // Sem uma recusa clara do servidor, pode já estar gravado. Só se repete tal e qual, com o mesmo código.
  const [unsure, setUnsure] = useState(false);

  const entry = direction === 'entry';
  const purchase = entry && origin === 'purchase';
  const ready = lines.length > 0 && lines.every((line) => !problem(line, lines, direction, products))
    && (entry || (reason !== null && department !== null));
  const units = lines.reduce((sum, line) => sum + quantityOf(line), 0);
  const change = (next: Line) => onLines(lines.map((line) => (line.id === next.id ? next : line)));

  const save = async () => {
    setBusy(true);
    setError('');
    try {
      const saved = await api.registerSupplies({
        request_key: requestKey, direction, notes,
        origin: entry ? origin : '', supplier: purchase ? supplier : '', total: purchase ? total : '',
        reason: entry ? null : reason, department: entry ? null : department,
        lines: toBody(lines),
      });
      onSaved(saved.message);
    } catch (failure) {
      const lost = !(failure instanceof api.ApiError && REFUSED.has(failure.code));
      setUnsure(lost);
      setError(lost
        ? 'Não houve resposta do Gênesis. Carregue em Confirmar outra vez: não fica gravado duas vezes.'
        : messageOf(failure, 'Não foi possível gravar.'));
      setBusy(false);
    }
  };
  const named = (items: api.Named[], id: number | null) => items.find((item) => item.id === id)?.name ?? '';
  const pick = (items: api.Named[], name: string) => items.find((item) => item.name === name)?.id ?? null;
  return (
    <View style={styles.block}>
      <Notice message="Confirme os produtos e as quantidades. O stock só muda quando carregar em Confirmar." />
      <View pointerEvents={busy || unsure ? 'none' : 'auto'} style={[styles.block, unsure && styles.locked]}>
        {lines.map((line) => (
          <LineCard
            key={line.id}
            line={line}
            direction={direction}
            register={register}
            products={products}
            issue={problem(line, lines, direction, products)}
            onChange={change}
            onRemove={() => onLines(lines.filter((item) => item.id !== line.id))}
          />
        ))}
        <Button soft label="Juntar um produto à mão" onPress={() => onLines([...lines, emptyLine()])} />
        {onMore ? <Button soft label="Fotografar mais" onPress={onMore} /> : null}
        <Card style={styles.form}>
          {entry ? (
            <>
              <Text size="small" bold>Origem</Text>
              <View style={styles.row}>
                <Chip label="Doação" selected={!purchase} onPress={() => setOrigin('donation')} />
                <Chip label="Compra" selected={purchase} onPress={() => setOrigin('purchase')} />
              </View>
              {purchase ? (
                <>
                  <FieldInput field={inputField('supplier', 'Fornecedor', 'text', { max_length: 160 })} value={supplier} onChange={setSupplier} />
                  <FieldInput field={inputField('total', 'Valor pago em euros', 'number', { max_length: 12 })} value={total} onChange={setTotal} />
                </>
              ) : null}
            </>
          ) : (
            <>
              <FieldInput
                field={inputField('reason', 'Motivo', 'list', { required: true, options: register.reasons.map((item) => item.name) })}
                value={named(register.reasons, reason)}
                onChange={(name) => setReason(pick(register.reasons, name))}
              />
              <FieldInput
                field={inputField('department', 'Departamento', 'list', { required: true, options: register.departments.map((item) => item.name) })}
                value={named(register.departments, department)}
                onChange={(name) => setDepartment(pick(register.departments, name))}
              />
            </>
          )}
          <FieldInput field={inputField('notes', 'Notas', 'longtext', { max_length: 2000 })} value={notes} onChange={setNotes} />
        </Card>
      </View>
      <ErrorNote message={error} />
      <Button
        label={ready ? `Confirmar ${entry ? 'entrada' : 'saída'} de ${units} ${units === 1 ? 'unidade' : 'unidades'}` : 'Confirmar'}
        busy={busy}
        disabled={!ready}
        onPress={() => void save()}
      />
      <Button plain label="Cancelar" disabled={busy} onPress={onCancel} />
      {unsure ? <Text size="small" tone="muted">Se cancelar, veja no Histórico do site se já ficou gravado.</Text> : null}
    </View>
  );
}

function LineCard({
  line, direction, register, products, issue, onChange, onRemove,
}: {
  line: Line; direction: Direction; register: Register; products: api.SuppliesProduct[]; issue: string;
  onChange: (line: Line) => void; onRemove: () => void;
}) {
  const palette = usePalette();
  const product = products.find((item) => item.number === line.product);
  const canCreate = direction === 'entry' && register.can_create_products;
  const title = product?.name || line.name || 'Produto';
  const use = (number: number) => onChange({ ...line, product: number, isNew: false, similar: null });
  return (
    <Card style={styles.form}>
      {line.isNew ? (
        <>
          <Notice message="Produto novo. É criado quando confirmar." />
          <FieldInput field={inputField('name', 'Nome', 'text', { required: true, max_length: 160 })} value={line.name} onChange={(name) => onChange({ ...line, name })} />
          <FieldInput
            field={inputField('category', 'Categoria', 'list', { required: true, options: register.categories.map((item) => item.name) })}
            value={register.categories.find((item) => item.id === line.category)?.name ?? ''}
            onChange={(name) => onChange({ ...line, category: register.categories.find((item) => item.name === name)?.id ?? null })}
          />
        </>
      ) : (
        <>
          {!product && line.name ? <Notice message={`Na fotografia: ${line.name}. Não existe nos produtos.`} /> : null}
          <FieldInput
            field={inputField('product', 'Produto', 'list', { required: true, options: products.map((item) => item.name) })}
            value={product?.name ?? ''}
            onChange={(name) => onChange({
              ...line, product: products.find((item) => item.name === name)?.number ?? null, similar: null,
            })}
          />
          {product ? <Text size="small" tone="muted">{`Em stock: ${product.stock}`}</Text> : null}
        </>
      )}
      {line.similar ? (
        <Button soft label={`Usar o que já existe: ${line.similar.name}`} onPress={() => line.similar && use(line.similar.number)} />
      ) : null}
      {line.isNew ? (
        <Button plain label="Escolher um que já existe" onPress={() => onChange({ ...line, isNew: false })} />
      ) : canCreate && !product ? (
        <Button plain label="É um produto novo" onPress={() => onChange({ ...line, isNew: true })} />
      ) : null}
      <View style={styles.row}>
        <Text bold style={styles.fill}>Quantidade</Text>
        <Button soft label="−" accessibilityLabel={`Menos um: ${title}`} disabled={quantityOf(line) <= 1} onPress={() => onChange(stepLine(line, -1))} />
        <TextInput
          accessibilityLabel={`Quantidade de ${title}`}
          value={line.quantity}
          onChangeText={(quantity) => onChange({ ...line, quantity: quantity.replace(/\D/g, ''), sure: true })}
          keyboardType="number-pad"
          maxLength={5}
          selectTextOnFocus
          style={[styles.input, styles.quantity, { backgroundColor: palette.bg, borderColor: palette.primary, color: palette.text }]}
        />
        <Button soft label="+" accessibilityLabel={`Mais um: ${title}`} onPress={() => onChange(stepLine(line, 1))} />
      </View>
      {line.sure ? null : <Notice message="Não tenho a certeza. Conte as embalagens e confirme o produto." />}
      {direction === 'entry' ? (
        <FieldInput field={inputField('expires', 'Validade (opcional)', 'date')} value={line.expires} onChange={(expires) => onChange({ ...line, expires })} />
      ) : null}
      {issue ? <Text size="small" tone="error">{issue}</Text> : null}
      <Button plain tone="error" label="Retirar" accessibilityLabel={`Retirar ${title}`} onPress={onRemove} />
    </Card>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  hidden: { display: 'none' },
  locked: { opacity: 0.5 },
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 28 },
  block: { gap: 16 },
  form: { gap: 12 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  thumb: { width: 72, height: 96, borderRadius: 12 },
  input: { borderWidth: 1, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 10, fontSize: 17, minHeight: 48 },
  quantity: { width: 84, textAlign: 'center' },
});

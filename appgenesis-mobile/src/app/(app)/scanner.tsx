// Scanner de livros: fotografa a capa e a contracapa, e a pessoa confirma antes de guardar. Regras: docs/specs/livraria-pos-v1.md (secção 6.5).
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as Linking from 'expo-linking';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Image, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, TextInput, View, type TextInputProps } from 'react-native';

import * as api from '@/api';
import { codeFields } from '@/isbn';
import { AUTO_SEARCH_MIN_LENGTH, shouldAutoSearch } from '@/siteSearch';
import { FieldInput } from '@/fields';
import { recordChanged } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Button, Card, ErrorNote, Notice, Placeholder, Screen, Skeleton, Text, usePalette } from '@/ui';

type Step = 'front' | 'back' | 'reading' | 'failed' | 'form';

// O servidor reduz a 1600 píxeis: maior só demora a enviar. O Android usa o tamanho 4:3 mais próximo que o telemóvel tiver.
const PHOTO_SIZE = Platform.OS === 'android' ? '2560x1920' : undefined;

const messageOf = (reason: unknown) => (reason instanceof Error ? reason.message : 'Não foi possível ler o livro.');

// Código lido no Catálogo que não está no catálogo: o formulário começa com o código, sem fotografias.
// Atraso antes da busca automática: evita uma pesquisa por cada letra.
const AUTO_SEARCH_DELAY_MS = 800;

const bookFromCode = (code: string): api.ScannedBook => ({
  existing: '', same_title: '', title: '', ...codeFields(code),
  author: { name: '', similar: '' }, publisher: { name: '', similar: '' }, cover: '', notes: [],
});

export default function BookScanner() {
  const router = useRouter();
  const { code: readCode = '' } = useLocalSearchParams<{ code?: string }>();
  const manual = Boolean(readCode);
  const { data, error: loadError, loading, reload } = useLoad(api.getCatalog);
  const [step, setStep] = useState<Step>(manual ? 'form' : 'front');
  const [front, setFront] = useState('');
  const [back, setBack] = useState('');
  const [book, setBook] = useState<api.ScannedBook | null>(manual ? bookFromCode(readCode) : null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const restart = (message = '') => {
    setFront('');
    setBack('');
    setBook(null);
    setError('');
    setNotice(message);
    setStep('front');
  };

  const read = async (cover: string, rear: string) => {
    setStep('reading');
    setError('');
    setNotice('');
    try {
      const result = await api.scanBook(cover, rear);
      if (!('title' in result)) return restart(`Este livro já está no catálogo: ${result.existing}.`);
      setBook(result);
      setStep('form');
    } catch (reason) {
      setError(messageOf(reason));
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
  } else if (!data.scanner) {
    content = <Placeholder icon="book-open" title="Scanner indisponível" message="Não tem permissão para criar livros ou o serviço não está ligado." />;
  } else if (step === 'form' && book) {
    content = (
      <BookForm
        book={book}
        categories={data.scanner.categories}
        suppliers={data.scanner.suppliers}
        manual={manual}
        onSaved={(message) => {
          recordChanged(message);
          if (manual) return router.back();
          restart(`${message} Pode fotografar o livro seguinte.`);
        }}
        onCancel={() => (manual ? router.back() : restart())}
      />
    );
  } else if (step === 'reading') {
    content = (
      <View style={styles.block} accessibilityLiveRegion="polite">
        <Text bold>A ler o livro. Demora alguns segundos.</Text>
        <Skeleton height={44} radius={12} />
        <Skeleton height={44} radius={12} />
        <Skeleton height={44} radius={12} />
      </View>
    );
  } else if (step === 'failed') {
    content = (
      <View style={styles.block}>
        <ErrorNote message={error} />
        <Button label="Ler outra vez" onPress={() => void read(front, back)} />
        <Button plain label="Tirar outras fotografias" onPress={() => restart()} />
      </View>
    );
  } else {
    const rear = step === 'back';
    content = (
      <View style={styles.block}>
        <Notice message={notice} />
        <Text bold>{rear ? '2 de 2: contracapa' : '1 de 2: capa'}</Text>
        <Text>
          {rear
            ? 'Mostre o código de barras e o ISBN por inteiro, sem reflexos.'
            : 'Mostre a capa inteira, com luz e sem reflexos.'}
        </Text>
        <Shutter
          label={rear ? 'Fotografar a contracapa' : 'Fotografar a capa'}
          onPhoto={(uri) => {
            if (rear) {
              setBack(uri);
              return void read(front, uri);
            }
            setNotice('');
            setFront(uri);
            setStep('back');
          }}
        />
        {rear ? <Button soft label="Ler só com a capa" onPress={() => void read(front, '')} /> : null}
        {rear ? <Button plain label="Repetir a capa" onPress={() => restart()} /> : null}
        <Text size="small" tone="muted">
          As fotografias seguem para um serviço de leitura (Claude, da Anthropic) e não ficam guardadas. Fotografe só o livro.
        </Text>
      </View>
    );
  }
  return (
    <Screen title="Scanner de livros" back>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.fill}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">{content}</ScrollView>
      </KeyboardAvoidingView>
    </Screen>
  );
}

// ---------------------------------------------------------------------------
// Câmara
// ---------------------------------------------------------------------------
function Shutter({ label, onPhoto }: { label: string; onPhoto: (uri: string) => void }) {
  const [permission, ask] = useCameraPermissions();
  const camera = useRef<CameraView>(null);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    if (permission && !permission.granted && permission.canAskAgain) void ask();
  }, [permission, ask]);

  if (!permission) return <Skeleton height={380} radius={20} />;
  if (!permission.granted) {
    return (
      <View style={styles.block}>
        <Text>Para fotografar o livro, a app precisa da câmara.</Text>
        <Button
          label={permission.canAskAgain ? 'Usar a câmara' : 'Abrir as definições'}
          onPress={() => void (permission.canAskAgain ? ask() : Linking.openSettings())}
        />
      </View>
    );
  }
  const shoot = async () => {
    setBusy(true);
    setError('');
    try {
      const photo = await camera.current?.takePictureAsync({ quality: 0.7 });
      if (!photo) throw new Error();
      onPhoto(photo.uri);
    } catch {
      setError('Não foi possível tirar a fotografia. Tente outra vez.');
    } finally {
      setBusy(false);
    }
  };
  return (
    <View style={styles.block}>
      <View style={styles.frame}>
        <CameraView
          ref={camera}
          style={styles.fill}
          facing="back"
          pictureSize={PHOTO_SIZE}
          accessibilityLabel="Câmara para fotografar o livro"
          onCameraReady={() => setReady(true)}
          onMountError={() => setError('Não foi possível abrir a câmara. Feche as outras apps que a usam e tente de novo.')}
        />
      </View>
      <ErrorNote message={error} />
      <Button label={label} busy={busy} disabled={!ready} onPress={() => void shoot()} />
    </View>
  );
}

// ---------------------------------------------------------------------------
// Confirmar e guardar
// ---------------------------------------------------------------------------
function BookForm({
  book, categories, suppliers, manual, onSaved, onCancel,
}: {
  book: api.ScannedBook; categories: { id: number; name: string }[]; suppliers: api.Supplier[]; manual: boolean;
  onSaved: (message: string) => void; onCancel: () => void;
}) {
  const [title, setTitle] = useState(book.title);
  const [author, setAuthor] = useState(book.author.name);
  const [publisher, setPublisher] = useState(book.publisher.name);
  const [category, setCategory] = useState('');
  const [isbn, setIsbn] = useState(book.isbn);
  const [barcode, setBarcode] = useState(book.barcode);
  const [price, setPrice] = useState('');
  // A capa da foto fica por defeito; a do site substitui-a quando a pessoa escolhe um livro encontrado.
  const [cover, setCover] = useState(book.cover);
  const [coverNote, setCoverNote] = useState('');
  const [supplier, setSupplier] = useState(suppliers[0]?.name ?? '');
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [results, setResults] = useState<api.SiteBook[] | null>(null);
  const [incomplete, setIncomplete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  // Só a última pesquisa conta: uma resposta antiga não substitui a que a pessoa está a ver.
  const searchSeq = useRef(0);
  const picked = useRef('');

  const search = useCallback(async () => {
    const chosen = suppliers.find((item) => item.name === supplier);
    if (!chosen) return setSearchError('Escolha o fornecedor.');
    const seq = ++searchSeq.current;
    setSearching(true);
    setSearchError('');
    setCoverNote('');
    try {
      const found = await api.searchSite(chosen.id, title.trim(), isbn);
      if (seq !== searchSeq.current) return;
      setResults(found.results);
      setIncomplete(found.incomplete);
    } catch (reason) {
      if (seq !== searchSeq.current) return;
      setResults(null);
      setSearchError(reason instanceof Error ? reason.message : 'Não foi possível procurar no site.');
    } finally {
      if (seq === searchSeq.current) setSearching(false);
    }
  }, [isbn, supplier, suppliers, title]);

  // Ao escrever o título, procura sozinha depois de uma pausa; o botão continua para repetir.
  useEffect(() => {
    if (!suppliers.length || !shouldAutoSearch(title, picked.current)) return;
    const timer = setTimeout(() => void search(), AUTO_SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [search, suppliers.length, title]);

  const pick = async (found: api.SiteBook) => {
    picked.current = found.title;
    setTitle(found.title);
    if (found.isbns.length === 1) setIsbn(found.isbns[0] ?? '');
    setResults(null);
    if (!found.cover) return setCoverNote('O site não tem capa. Fica a foto.');
    try {
      const site = await api.siteCover(found.cover);
      setCover(site.cover);
      setCoverNote('Capa do site.');
    } catch {
      setCoverNote('Não foi possível abrir a capa do site. Fica a foto.');
    }
  };

  const save = async () => {
    setBusy(true);
    setError('');
    try {
      const saved = await api.saveScannedBook({
        title, author, publisher, isbn, barcode, price, cover,
        category: categories.find((item) => item.name === category)?.id ?? null,
      });
      onSaved(saved.message);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Não foi possível guardar o livro.');
      setBusy(false);
    }
  };
  const notes = [
    ...(book.same_title ? [`Já existe um livro com este título: ${book.same_title}. Confirme que é outro.`] : []),
    ...book.notes,
  ];
  return (
    <View style={styles.block}>
      <Notice message="Confirme os dados com o livro antes de guardar." />
      {notes.map((note) => <Notice key={note} message={note} />)}
      {cover ? <Image source={{ uri: cover }} accessibilityLabel="Capa que vai ficar no catálogo" resizeMode="contain" style={styles.cover} /> : null}
      {coverNote ? <Text size="small" tone="muted">{coverNote}</Text> : null}
      {suppliers.length ? (
        <Card style={styles.form}>
          <Text bold>Procurar no site do fornecedor</Text>
          <FieldInput
            field={{
              key: 'supplier', label: 'Fornecedor', type: 'list', supported: true, editable: true, required: false,
              refresh: false, value: '', options: suppliers.map((item) => item.name),
            }}
            value={supplier}
            onChange={(value) => setSupplier(value ?? '')}
          />
          <ErrorNote message={searchError} />
          <Button soft label="Procurar no site" busy={searching} disabled={title.trim().length < AUTO_SEARCH_MIN_LENGTH} onPress={() => void search()} />
          {!title.trim() && !results ? <Text size="small" tone="muted">Escreva o título para procurar no site.</Text> : null}
          {results && !results.length ? <Notice message="O site não tem este livro. Confirme os dados à mão." /> : null}
          {incomplete ? <Notice message="Algumas páginas do site não responderam. Pode haver mais resultados." /> : null}
          {results?.map((found) => (
            <Button
              key={`${found.title}-${found.isbns.join()}`}
              plain
              label={`${found.title}${found.isbns.length ? ` (${found.isbns.join(', ')})` : ''}`}
              onPress={() => void pick(found)}
            />
          ))}
        </Card>
      ) : null}
      <Card style={styles.form}>
        <Line label="Título (obrigatório)" value={title} onChangeText={setTitle} unread={!manual && !book.title} />
        <Line label="Autor" value={author} onChangeText={setAuthor} unread={!manual && !book.author.name} autoCapitalize="words" />
        <Suggestion name={book.author.similar} current={author} onUse={setAuthor} />
        <Line label="Editora" value={publisher} onChangeText={setPublisher} unread={!manual && !book.publisher.name} autoCapitalize="words" />
        <Suggestion name={book.publisher.similar} current={publisher} onUse={setPublisher} />
        {categories.length ? (
          <FieldInput
            field={{
              key: 'category', label: 'Categoria', type: 'list', supported: true, editable: true, required: false,
              refresh: false, value: '', options: categories.map((item) => item.name),
            }}
            value={category}
            onChange={setCategory}
          />
        ) : null}
        <Line label="ISBN" value={isbn} onChangeText={setIsbn} unread={!manual && !book.isbn} autoCapitalize="characters" />
        <Line label="Código de barras (se não for o ISBN)" value={barcode} onChangeText={setBarcode} keyboardType="number-pad" />
        <Line label="Preço em euros (obrigatório)" value={price} onChangeText={setPrice} keyboardType="decimal-pad" />
      </Card>
      <ErrorNote message={error} />
      <Button label="Guardar" busy={busy} disabled={!title.trim() || !price.trim()} onPress={() => void save()} />
      <Button plain label="Cancelar" disabled={busy} onPress={onCancel} />
    </View>
  );
}

/** O nome lido é parecido com um que já existe: um toque evita criar o mesmo autor duas vezes. */
function Suggestion({ name, current, onUse }: { name: string; current: string; onUse: (name: string) => void }) {
  if (!name || name === current) return null;
  return <Button soft label={`Usar o que já existe: ${name}`} onPress={() => onUse(name)} />;
}

function Line({ label, unread, ...input }: TextInputProps & { label: string; unread?: boolean }) {
  const palette = usePalette();
  const missing = unread && !input.value;
  return (
    <View style={styles.line}>
      <Text size="small" bold>{label}</Text>
      <TextInput
        {...input}
        accessibilityLabel={label}
        style={[styles.input, { backgroundColor: palette.bg, borderColor: palette.primary, color: palette.text }]}
      />
      {missing ? <Text size="small" tone="muted">Não foi possível ler. Escreva o que está no livro.</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 28 },
  block: { gap: 16 },
  // A mesma proporção da fotografia: o que se vê é o que se envia.
  frame: { aspectRatio: 3 / 4, width: '100%', maxWidth: 420, alignSelf: 'center', borderRadius: 20, overflow: 'hidden' },
  cover: { height: 200, width: '100%' },
  form: { gap: 16 },
  line: { gap: 6 },
  input: { borderWidth: 1, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 10, fontSize: 17, minHeight: 48 },
});

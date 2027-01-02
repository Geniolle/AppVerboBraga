// Catálogo da Livraria no app: consulta, com leitura de código, e entrada para o Scanner. Regras: docs/specs/livraria-pos-v1.md (secções 6.3 e 6.5).
import { CameraView, useCameraPermissions } from 'expo-camera';
import { useRouter } from 'expo-router';
import { useRef, useState } from 'react';
import { ScrollView, StyleSheet, TextInput, View } from 'react-native';

import * as api from '@/api';
import * as pos from '@/pos';
import { useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Button, Card, Chip, ErrorNote, Notice, Placeholder, Screen, Text, usePalette } from '@/ui';

const euros = (cents: number) => `${(cents / 100).toFixed(2).replace('.', ',')} €`;

export default function Catalogo() {
  const palette = usePalette();
  const router = useRouter();
  const { data: catalog, error, loading, reload } = useLoad(api.getCatalog);
  const books = catalog?.books;
  // Um livro guardado no Scanner aparece logo na pesquisa.
  const saved = useChanges(reload);
  const [query, setQuery] = useState('');
  const [chosen, setChosen] = useState<api.CatalogBook | null>(null);
  const [scanning, setScanning] = useState(false);
  const reading = useRef(false);
  const [notice, setNotice] = useState('');
  const [cameraPermission, askCamera] = useCameraPermissions();

  if (loading && !books) return <Screen title="Catálogo" back><Placeholder loading /></Screen>;
  if (!books) {
    return (
      <Screen title="Catálogo" back>
        <ErrorNote message={error || 'Não foi possível abrir o catálogo.'} />
        <Button label="Tentar outra vez" onPress={reload} />
      </Screen>
    );
  }

  const found = query.trim() ? pos.searchBooks(books, query).slice(0, 30) : [];

  const scanned = (code: string) => {
    // A câmara envia o mesmo código várias vezes: só a primeira leitura conta.
    if (reading.current) return;
    reading.current = true;
    const book = pos.bookByCode(books, code);
    setScanning(false);
    if (!book) {
      setNotice('');
      setChosen(null);
      if (catalog?.scanner) {
        router.push({ pathname: '/scanner', params: { code } });
        return;
      }
      setQuery(code);
      return;
    }
    setNotice('');
    setChosen(book);
  };

  const startScan = async () => {
    reading.current = false;
    if (!cameraPermission?.granted) {
      const result = await askCamera();
      if (!result.granted) {
        setNotice('Para ler o código do livro, a app precisa da câmara.');
        return;
      }
    }
    setNotice('');
    setScanning(true);
  };

  return (
    <Screen title="Catálogo" back>
      <ScrollView contentContainerStyle={styles.page} keyboardShouldPersistTaps="handled">
        {notice || saved ? <Notice message={notice || saved} /> : null}
        {catalog?.scanner && !scanning ? (
          <Button label="Scanner de livros" accessibilityLabel="Scanner: fotografar um livro novo" onPress={() => router.push('/scanner')} />
        ) : null}

        {scanning ? (
          <Card>
            <Text>Aponte para o código de barras ou ISBN do livro.</Text>
            <View style={styles.frame}>
              <CameraView
                style={styles.camera}
                accessibilityLabel="Câmara a ler o código do livro"
                barcodeScannerSettings={{ barcodeTypes: ['ean13', 'ean8', 'code128'] }}
                onBarcodeScanned={({ data }) => scanned(data)}
              />
            </View>
            <Button plain label="Fechar a câmara" onPress={() => setScanning(false)} />
          </Card>
        ) : (
          <View style={styles.row}>
            <TextInput
              accessibilityLabel="Pesquisar livro"
              value={query}
              onChangeText={setQuery}
              placeholder="Título, autor ou ISBN"
              placeholderTextColor={palette.muted}
              style={[styles.search, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
            />
            <Button soft label="Ler código" accessibilityLabel="Ler o código do livro" onPress={startScan} />
          </View>
        )}

        {chosen ? (
          <Card>
            <Text bold>{chosen.title}</Text>
            <Text tone="muted">{chosen.author || 'Sem autor'}{chosen.publisher ? ` · ${chosen.publisher}` : ''}</Text>
            <Text>Preço: {chosen.price > 0 ? euros(chosen.price) : 'sem preço'}</Text>
            <Text>Stock: {chosen.stock} · {chosen.availability_label}</Text>
            {chosen.category ? <Text tone="muted">Categoria: {chosen.category}</Text> : null}
            {chosen.codes.length ? <Text tone="muted">Código: {chosen.codes.join(' · ')}</Text> : null}
            <Button plain label="Fechar" onPress={() => setChosen(null)} />
          </Card>
        ) : null}

        {found.length > 0 ? (
          <Card>
            {found.map((book) => (
              <Chip
                key={book.number}
                label={`${book.title} · ${book.price > 0 ? euros(book.price) : 'sem preço'} · ${book.availability_label}`}
                selected={chosen?.number === book.number}
                onPress={() => setChosen(book)}
              />
            ))}
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  page: { gap: 12, paddingBottom: 24 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  search: { flex: 1, borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 16 },
  frame: { height: 260, borderRadius: 12, overflow: 'hidden', marginVertical: 8 },
  camera: { flex: 1 },
});

// Ponto de venda no app: vende com a mesma API do site. Só com ligação. Regras: docs/specs/livraria-pos-v1.md (secção App).
import { CameraView, useCameraPermissions } from 'expo-camera';
import { useRouter } from 'expo-router';
import { useRef, useState } from 'react';
import { ScrollView, StyleSheet, TextInput, View } from 'react-native';

import * as api from '@/api';
import { useLoad } from '@/useLoad';
import * as pos from '@/pos';
import { Button, Card, Chip, ErrorNote, Notice, Placeholder, Screen, Text, usePalette } from '@/ui';

const euros = (cents: number) => `${(cents / 100).toFixed(2).replace('.', ',')} €`;

/** Valor digitado (12,50 ou 12.50) em centimos; null se não for um valor. */
function parseCents(text: string): number | null {
  const value = Number(text.trim().replace(',', '.'));
  return text.trim() && Number.isFinite(value) && value >= 0 ? Math.round(value * 100) : null;
}

export default function Pos() {
  const router = useRouter();
  const palette = usePalette();
  const { data: state, error, loading, reload } = useLoad(api.getPos);
  const [lines, setLines] = useState<api.PosLine[]>([]);
  const [query, setQuery] = useState('');
  const [method, setMethod] = useState<number | null>(null);
  const [tendered, setTendered] = useState('');
  const [scanning, setScanning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');
  const [cameraPermission, askCamera] = useCameraPermissions();
  // A mesma tentativa usa sempre o mesmo código: repetir depois de uma falha de ligação não cria outra venda.
  const requestId = useRef(pos.newRequestId());
  const reading = useRef(false);

  if (loading && !state) return <Screen title="Ponto de venda" back><Placeholder loading /></Screen>;
  if (!state) {
    return (
      <Screen title="Ponto de venda" back>
        <ErrorNote message={error || 'Não foi possível abrir o ponto de venda.'} />
        <Button label="Tentar outra vez" onPress={reload} />
      </Screen>
    );
  }
  if (!state.can_sell) {
    return <Screen title="Ponto de venda" back><Placeholder icon="shopping-cart" title="Sem permissão para vender" message="Fale com o administrador da entidade." /></Screen>;
  }
  if (!state.cash || state.cash.stale) {
    return (
      <Screen title="Ponto de venda" back>
        <Placeholder
          icon="wallet"
          title={state.cash ? 'A caixa ficou de outro dia' : 'A caixa está fechada'}
          message="Abra ou feche a caixa no site. A venda só se faz com a caixa aberta."
          action="Voltar"
          onAction={() => router.back()}
        />
      </Screen>
    );
  }

  const sellable = (book: api.PosBook) => book.price > 0 && (state.sell_without_stock || book.stock > 0);
  const refusal = (book: api.PosBook) => `${book.price > 0 ? 'Sem stock' : 'Sem preço'}: ${book.title}.`;
  const books = query.trim() ? pos.searchBooks(state.books, query).slice(0, 30) : [];
  const total = pos.cartTotal(lines);
  const chosen = state.methods.find((item) => item.id === method) ?? null;
  const cash = pos.isCash(state.methods, method);
  const given = cash ? parseCents(tendered) : null;
  const back = pos.change(total, given);
  const canSell = !busy && lines.length > 0 && chosen !== null && (!cash || back !== null);

  const add = (book: api.PosBook) => {
    setLines((current) => pos.addBook(current, book, state.sell_without_stock));
    setNotice('');
  };

  const scanned = (code: string) => {
    if (reading.current) return;
    reading.current = true;
    const book = pos.bookByCode(state.books, code);
    if (!book) setFailure('Este código não está no catálogo.');
    else if (!sellable(book)) setFailure(refusal(book));
    else {
      add(book);
      setFailure('');
      setScanning(false);
    }
    setTimeout(() => {
      reading.current = false;
    }, 1500);
  };

  const startScan = async () => {
    if (!cameraPermission?.granted) {
      const result = await askCamera();
      if (!result.granted) {
        setFailure('Para ler o código do livro, a app precisa da câmara.');
        return;
      }
    }
    setFailure('');
    setScanning(true);
  };

  const sell = async () => {
    if (!chosen || lines.length === 0) return;
    setBusy(true);
    setFailure('');
    try {
      const body: api.PosSaleBody = {
        request_id: requestId.current,
        lines: lines.map((line) => ({
          book: line.book, quantity: line.quantity, price: line.price, percent: 0, campaign: line.campaign,
        })),
        payments: [{ method: chosen.id, amount: total, tendered: cash ? given : null }],
      };
      const result = await api.sellPos(body);
      requestId.current = pos.newRequestId();
      setLines([]);
      setTendered('');
      setMethod(null);
      setNotice(`Venda n.º ${result.sale.number} registada.${cash && back !== null ? ` Troco: ${euros(back)}.` : ''}`);
      await reload();
    } catch (reason) {
      if (reason instanceof api.ApiError && reason.code === 'POS_RECUSADO') {
        // Uma recusa de negócio fecha esta tentativa: o estado novo mostra o que mudou.
        requestId.current = pos.newRequestId();
        setFailure(reason.message);
        reload();
      } else {
        setFailure('Sem ligação. Toque em Vender outra vez: a venda não será duplicada.');
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen title="Ponto de venda" back>
      <ScrollView contentContainerStyle={styles.page} keyboardShouldPersistTaps="handled">
        {notice ? <Notice message={notice} /> : null}
        {failure ? <ErrorNote message={failure} /> : null}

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

        {books.length > 0 ? (
          <Card>
            {books.map((book) => (
              <Chip
                key={book.number}
                label={`${book.title} · ${book.price > 0 ? euros(book.price) : 'sem preço'}${book.stock > 0 || sellable(book) ? '' : ' · sem stock'}`}
                selected={false}
                onPress={() => (sellable(book) ? add(book) : setFailure(refusal(book)))}
              />
            ))}
          </Card>
        ) : null}

        <Card>
          <Text bold>Carrinho</Text>
          {lines.length === 0 ? <Text tone="muted">Ainda não há livros.</Text> : null}
          {lines.map((line) => (
            <View key={line.book} style={styles.row}>
              <Text style={styles.grow}>{line.title} · {euros(pos.lineTotal(line))}</Text>
              <Button soft label="−" accessibilityLabel={`Retirar um de ${line.title}`}
                onPress={() => setLines((current) => pos.setQuantity(current, line.book, line.quantity - 1, state.books, state.sell_without_stock))} />
              <Text>{line.quantity}</Text>
              <Button soft label="+" accessibilityLabel={`Acrescentar um de ${line.title}`}
                onPress={() => setLines((current) => pos.setQuantity(current, line.book, line.quantity + 1, state.books, state.sell_without_stock))} />
            </View>
          ))}
          <Text bold>Total: {euros(total)}</Text>
        </Card>

        <Card>
          <Text bold>Pagamento</Text>
          <View style={styles.row}>
            {state.methods.map((item) => (
              <Chip key={item.id} label={item.name} selected={method === item.id} onPress={() => setMethod(item.id)} />
            ))}
          </View>
          {cash ? (
            <>
              <TextInput
                accessibilityLabel="Valor entregue"
                value={tendered}
                onChangeText={setTendered}
                keyboardType="decimal-pad"
                placeholder="Valor entregue, ex.: 20,00"
                placeholderTextColor={palette.muted}
                style={[styles.search, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
              />
              {given !== null && back === null ? <Text tone="muted">Falta {euros(total - given)}.</Text> : null}
              {back !== null ? <Text bold>Troco: {euros(back)}</Text> : null}
            </>
          ) : null}
        </Card>

        <Button label={busy ? 'A registar…' : 'Vender'} busy={busy} onPress={sell} disabled={!canSell} />
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  page: { gap: 12, padding: 16 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
  grow: { flex: 1 },
  search: { flex: 1, minHeight: 44, borderWidth: 1, borderRadius: 12, paddingHorizontal: 12 },
  frame: { height: 220, borderRadius: 16, overflow: 'hidden' },
  camera: { flex: 1 },
});

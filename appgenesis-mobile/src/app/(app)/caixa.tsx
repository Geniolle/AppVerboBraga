// Caixa da Livraria no app: abrir, reforço ou retirada e fechar com a contagem. Regras: docs/specs/livraria-pos-v1.md (secção App, etapa 3).
import { useState } from 'react';
import { ScrollView, StyleSheet, TextInput, View } from 'react-native';

import * as api from '@/api';
import * as caixa from '@/caixa';
import { useLoad } from '@/useLoad';
import { Button, Card, Chip, ErrorNote, Notice, Placeholder, Screen, Text, usePalette } from '@/ui';

const euros = (cents: number) => `${(cents / 100).toFixed(2).replace('.', ',')} €`;
const piece = (cents: number) => (cents >= 100 ? `${cents / 100} €` : `${cents} cêntimos`);

export default function Caixa() {
  const palette = usePalette();
  const { data, error, loading, reload } = useLoad(api.getCaixa);
  // Vazio até a pessoa escrever: mostra a sugestão, que é o último valor contado.
  const [openingEdit, setOpeningEdit] = useState<string | null>(null);
  const [kind, setKind] = useState<'reinforcement' | 'handover'>('reinforcement');
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const [counts, setCounts] = useState<Record<number, string>>({});
  const [delivered, setDelivered] = useState('');
  const [closeNotes, setCloseNotes] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');

  if (loading && !data) return <Screen title="Caixa" back><Placeholder loading /></Screen>;
  if (!data) {
    return (
      <Screen title="Caixa" back>
        <ErrorNote message={error || 'Não foi possível abrir a caixa.'} />
        <Button label="Tentar outra vez" onPress={reload} />
      </Screen>
    );
  }
  if (!data.can_manage) {
    return <Screen title="Caixa" back><Placeholder icon="wallet" title="Sem permissão para a caixa" message="Fale com o administrador da entidade." /></Screen>;
  }

  const cash = data.cash;
  const suggested = String((data.suggested_opening / 100).toFixed(2)).replace('.', ',');
  const opening = openingEdit ?? suggested;
  const counted = caixa.countedCents(
    Object.fromEntries(data.denominations.map((value) => [value, Number(counts[value] || 0)])),
  );
  const expectedNow = cash?.expected ?? 0;
  const noteNeeded = caixa.needsNote(counted, expectedNow);
  const deliveredCents = caixa.parseCents(delivered) ?? 0;

  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setFailure('');
    setNotice('');
    try {
      await action();
      setNotice(done);
      setAmount('');
      setReason('');
      setCounts({});
      setDelivered('');
      setCloseNotes('');
      await reload();
    } catch (reason) {
      setFailure(reason instanceof Error ? reason.message : 'Sem ligação. Tente outra vez.');
      reload();
    } finally {
      setBusy(false);
    }
  };

  const open = () => {
    const cents = caixa.parseCents(opening);
    if (cents === null) return setFailure('Indique o fundo de abertura em euros.');
    return run(() => api.openCaixa(cents), 'Caixa aberta.');
  };

  const move = () => {
    const cents = caixa.parseCents(amount);
    if (!cents) return setFailure('Indique o valor do movimento.');
    if (!reason.trim()) return setFailure('Indique o motivo.');
    return run(() => api.moveCaixa({ kind, amount: cents, notes: reason.trim() }), 'Movimento registado.');
  };

  const close = () => {
    if (!cash) return;
    if (!caixa.deliveredOk(deliveredCents, counted)) return setFailure('Não pode entregar mais do que contou na gaveta.');
    if (noteNeeded && !closeNotes.trim()) return setFailure('Há uma diferença. Escreva uma nota antes de fechar.');
    const pieces = Object.fromEntries(data.denominations.map((value) => [value, Number(counts[value] || 0)]));
    return run(
      () => api.closeCaixa({ number: cash.number, expected: expectedNow, pieces, notes: closeNotes.trim(), delivered: deliveredCents }),
      'Caixa fechada.',
    );
  };

  return (
    <Screen title="Caixa" back>
      <ScrollView contentContainerStyle={styles.page} keyboardShouldPersistTaps="handled">
        {notice ? <Notice message={notice} /> : null}
        {failure ? <ErrorNote message={failure} /> : null}

        {!cash ? (
          <Card>
            <Text bold>A caixa está fechada</Text>
            <Text tone="muted">Indique o fundo de abertura, em euros.</Text>
            <View style={styles.row}>
              <TextInput
                accessibilityLabel="Fundo de abertura"
                value={opening}
                onChangeText={setOpeningEdit}
                keyboardType="decimal-pad"
                style={[styles.input, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
              />
              <Button label="Abrir caixa" busy={busy} disabled={busy} onPress={open} />
            </View>
          </Card>
        ) : (
          <>
            <Card>
              <Text bold>Caixa n.º {cash.number}</Text>
              <Text tone="muted">Aberta por {cash.opened_by} · {cash.opened_at}</Text>
              {cash.stale ? <Text>Ficou aberta noutro dia: feche-a antes de vender.</Text> : null}
              <Text>Fundo de abertura: {euros(cash.opening)}</Text>
              <Text>Vendas em dinheiro: {euros(cash.drawer_sales)}</Text>
              <Text>Reforços: {euros(cash.reinforcement)} · Retirado: {euros(cash.handover)}</Text>
              <Text bold>Esperado na gaveta: {euros(cash.expected)}</Text>
            </Card>

            <Card>
              <Text bold>Reforço ou retirada</Text>
              <View style={styles.row}>
                <Chip label="Reforço" selected={kind === 'reinforcement'} onPress={() => setKind('reinforcement')} />
                <Chip label="Retirada" selected={kind === 'handover'} onPress={() => setKind('handover')} />
              </View>
              <TextInput
                accessibilityLabel="Valor do movimento"
                value={amount}
                onChangeText={setAmount}
                keyboardType="decimal-pad"
                placeholder="Valor em euros"
                placeholderTextColor={palette.muted}
                style={[styles.input, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
              />
              <TextInput
                accessibilityLabel="Motivo do movimento"
                value={reason}
                onChangeText={setReason}
                placeholder="Motivo"
                placeholderTextColor={palette.muted}
                style={[styles.input, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
              />
              <Button label="Registar movimento" busy={busy} disabled={busy} onPress={move} />
            </Card>

            <Card>
              <Text bold>Fechar a caixa</Text>
              <Text tone="muted">Conte as notas e moedas da gaveta.</Text>
              {data.denominations.map((value) => (
                <View key={value} style={styles.row}>
                  <Text style={styles.grow}>{piece(value)}</Text>
                  <TextInput
                    accessibilityLabel={`Quantidade de ${piece(value)}`}
                    value={counts[value] ?? ''}
                    onChangeText={(text) => setCounts((current) => ({ ...current, [value]: text.replace(/\D/g, '') }))}
                    keyboardType="number-pad"
                    style={[styles.small, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
                  />
                </View>
              ))}
              <Text bold>Contado: {euros(counted)} · Esperado: {euros(expectedNow)}</Text>
              <TextInput
                accessibilityLabel="Entregar à Tesouraria"
                value={delivered}
                onChangeText={setDelivered}
                keyboardType="decimal-pad"
                placeholder="Entregue à Tesouraria, em euros"
                placeholderTextColor={palette.muted}
                style={[styles.input, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
              />
              <TextInput
                accessibilityLabel="Nota do fecho"
                value={closeNotes}
                onChangeText={setCloseNotes}
                placeholder={noteNeeded ? 'Nota obrigatória: há diferença' : 'Nota (opcional)'}
                placeholderTextColor={palette.muted}
                style={[styles.input, { color: palette.text, borderColor: palette.line, backgroundColor: palette.card }]}
              />
              <Button label="Fechar caixa" busy={busy} disabled={busy} onPress={close} />
            </Card>
          </>
        )}
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  page: { gap: 12, paddingBottom: 24 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
  grow: { flex: 1 },
  input: { borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 16 },
  small: { width: 90, borderWidth: 1, borderRadius: 10, paddingHorizontal: 10, paddingVertical: 8, fontSize: 16, textAlign: 'right' },
});

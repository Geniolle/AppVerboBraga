// Faturas da Cantina no app: enviar fotografias ou um PDF e ver as que estão por rever. Regras: docs/specs/cantina-pos-v1.md
import * as DocumentPicker from 'expo-document-picker';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import * as ImagePicker from 'expo-image-picker';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Image, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { Shutter } from '@/Shutter';
import { Button, Card, ErrorNote, Notice, Placeholder, Screen, Tag, Text } from '@/ui';
import { useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';

// O serviço de leitura não usa mais do que isto, e cinco fotografias têm de caber num só envio.
const MAX_SIDE = 2400;
const TONES: Record<api.InvoiceState, string> = { reading: '', failed: 'vermelho', pending: 'amarelo', done: 'verde' };

const messageOf = (reason: unknown) => (reason instanceof Error ? reason.message : 'Não foi possível enviar a fatura.');

async function shrink(uri: string): Promise<string> {
  const original = await ImageManipulator.manipulate(uri).renderAsync();
  const { width, height } = original;
  const image = Math.max(width, height) > MAX_SIDE
    ? await ImageManipulator.manipulate(original).resize(width > height ? { width: MAX_SIDE } : { height: MAX_SIDE }).renderAsync()
    : original;
  return (await image.saveAsync({ format: SaveFormat.JPEG, compress: 0.7 })).uri;
}

export default function Invoices() {
  const router = useRouter();
  const { data, error: loadError, loading, reload } = useLoad(api.getInvoices);
  const saved = useChanges(reload);
  const [photos, setPhotos] = useState<string[]>([]);
  const [shooting, setShooting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  if (!data) {
    return (
      <Screen title="Faturas" back>
        {loading ? <Placeholder loading /> : (
          <View style={styles.page}>
            <ErrorNote message={loadError || 'Não foi possível abrir as faturas.'} />
            <Button label="Tentar outra vez" onPress={() => void reload()} />
          </View>
        )}
      </Screen>
    );
  }

  const room = data.max_photos - photos.length;

  const send = async (prepare: () => Promise<api.InvoiceFile[]>) => {
    setBusy(true);
    setError('');
    try {
      const { number } = await api.sendInvoice(await prepare());
      setPhotos([]);
      setShooting(false);
      router.push({ pathname: '/fatura', params: { number: String(number) } });
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(false);
      void reload();
    }
  };

  const sendPhotos = () => send(async () => {
    const files: api.InvoiceFile[] = [];
    // Uma de cada vez: cinco fotografias abertas ao mesmo tempo enchem a memória do telemóvel.
    for (const [index, uri] of photos.entries()) files.push({ uri: await shrink(uri), name: `pagina-${index + 1}.jpg` });
    return files;
  });

  const pickPhotos = async () => {
    setError('');
    try {
      const picked = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ['images'], allowsMultipleSelection: true, orderedSelection: true, selectionLimit: room, quality: 1,
      });
      if (!picked.canceled) setPhotos([...photos, ...picked.assets.map((asset) => asset.uri)].slice(0, data.max_photos));
    } catch {
      setError('Não foi possível abrir as fotografias.');
    }
  };

  const pickPdf = async () => {
    setError('');
    try {
      const picked = await DocumentPicker.getDocumentAsync({ type: 'application/pdf', copyToCacheDirectory: true });
      const file = picked.assets?.[0];
      if (file) await send(async () => [{ uri: file.uri, name: 'fatura.pdf' }]);
    } catch {
      setError('Não foi possível abrir o ficheiro.');
    }
  };

  if (shooting) {
    return (
      <Screen title="Fotografar a fatura" back onBack={() => setShooting(false)}>
        <ScrollView contentContainerStyle={styles.page}>
          <Text bold>{`Fotografia ${photos.length + 1} de ${data.max_photos}, no máximo`}</Text>
          <Text>Mostre a folha inteira, com luz e sem sombras. Num talão comprido, tire várias e repita um pouco do fim da anterior.</Text>
          <Shutter
            subject="a fatura"
            label="Fotografar"
            onPhoto={(uri) => {
              setPhotos([...photos, uri]);
              setShooting(false);
            }}
          />
          <Button plain label="Cancelar" onPress={() => setShooting(false)} />
        </ScrollView>
      </Screen>
    );
  }

  return (
    <Screen title="Faturas" back>
      <ScrollView
        contentContainerStyle={styles.page}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void reload()} />}>
        <Notice message={saved} />
        <ErrorNote message={error || loadError} />
        {data.can_send ? (
          <Card style={styles.block}>
            {photos.length ? (
              <>
                <Text bold>{photos.length === 1 ? '1 fotografia' : `${photos.length} fotografias da mesma fatura`}</Text>
                <View style={styles.photos}>
                  {photos.map((uri, index) => (
                    <View key={uri} style={styles.photo}>
                      <Image source={{ uri }} accessibilityLabel={`Fotografia ${index + 1}`} style={styles.thumb} />
                      <Button
                        plain
                        label="Tirar"
                        accessibilityLabel={`Tirar a fotografia ${index + 1}`}
                        disabled={busy}
                        onPress={() => setPhotos(photos.filter((_, position) => position !== index))}
                      />
                    </View>
                  ))}
                </View>
                <Button label="Enviar a fatura" busy={busy} onPress={() => void sendPhotos()} />
                {room > 0 ? <Button soft label="Fotografar outra página" disabled={busy} onPress={() => setShooting(true)} /> : null}
                {room > 0 ? <Button plain label="Juntar da galeria" disabled={busy} onPress={() => void pickPhotos()} /> : null}
              </>
            ) : (
              <>
                <Button label="Fotografar a fatura" disabled={busy} onPress={() => setShooting(true)} />
                <Button soft label="Escolher da galeria" disabled={busy} onPress={() => void pickPhotos()} />
                <Button plain label="Enviar um PDF" busy={busy} onPress={() => void pickPdf()} />
              </>
            )}
            <Text size="small" tone="muted">
              A fatura segue para um serviço de leitura (Claude, da Anthropic) e fica guardada com a compra. Nada entra no stock antes de a rever.
            </Text>
          </Card>
        ) : null}
        <Text accessibilityRole="header" size="title" bold>Por rever</Text>
        {data.invoices.length ? data.invoices.map((row) => (
          <Pressable
            key={row.number}
            accessibilityRole="button"
            accessibilityLabel={`Fatura ${row.number}, ${row.supplier || 'sem fornecedor'}, ${row.state_label}`}
            onPress={() => router.push({ pathname: '/fatura', params: { number: String(row.number) } })}>
            <Card style={styles.row}>
              <View style={styles.rowText}>
                <Text bold>{row.supplier || `Fatura ${row.number}`}</Text>
                <Text size="small" tone="muted">{[row.invoice, row.total && `${row.total} €`, row.sent].filter(Boolean).join(' · ')}</Text>
              </View>
              <Tag label={row.state_label} tone={TONES[row.state]} />
            </Card>
          </Pressable>
        )) : <Text tone="muted">Sem faturas por rever.</Text>}
        <Text size="small" tone="muted">As compras registadas, o inventário e os movimentos veem-se no site, em Compras e stock.</Text>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  page: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 28, gap: 16 },
  block: { gap: 12 },
  photos: { flexDirection: 'row', flexWrap: 'wrap', gap: 12 },
  photo: { width: 88 },
  thumb: { width: 88, height: 116, borderRadius: 12 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  rowText: { flex: 1, minWidth: 0, gap: 2 },
});

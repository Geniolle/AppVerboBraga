import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import * as api from '@/api';
import { splitByDate, toCard, type CardData } from '@/format';
import { useSignedIn } from '@/session';
import { useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';
import {
  Check, Chip, Confirm, ErrorNote, type FloatingAction, FloatingButton, Icon, menuPath, Notice, Placeholder, RecordRow,
  Screen, Segments, Text, usePalette,
} from '@/ui';

const PAGE = 50;
type Row = { type: 'month'; key: string; title: string } | { type: 'card'; key: string; card: CardData; first: boolean };

function withMonths(cards: CardData[]): Row[] {
  const rows: Row[] = [];
  let current: string | null = null;
  for (const card of cards) {
    const month = card.date?.monthKey ?? '';
    const first = month !== current;
    if (first) rows.push({ type: 'month', key: `mes-${month}`, title: card.date?.monthTitle ?? 'Sem data' });
    current = month;
    rows.push({ type: 'card', key: card.id, card, first });
  }
  return rows;
}

export default function Records() {
  const { menu: menuKey } = useLocalSearchParams<{ menu: string }>();
  const menu = useSignedIn()?.menus.find((item) => item.key === menuKey);
  if (!menu) {
    return (
      <Screen title="Menu" back>
        <Placeholder title="Este menu não está disponível" message="Pode ter mudado no site. Volte ao Menu e atualize." />
      </Screen>
    );
  }
  // key: ao mudar de atalho, a pesquisa e os filtros do outro menu não passam para este.
  return <RecordList key={menu.key} menu={menu} />;
}

function RecordList({ menu }: { menu: api.Menu }) {
  const router = useRouter();
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  const calendar = menu.view === 'calendario';
  const [text, setText] = useState('');
  const [search, setSearch] = useState('');
  const [tab, setTab] = useState('');
  // Calendário: anteriores. Lista: inativos.
  const [second, setSecond] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setSearch(text.trim()), 350);
    return () => clearTimeout(timer);
  }, [text]);

  const state = calendar ? '' : second ? 'inativo' : 'ativo';
  const query = useMemo(() => ({ tab, q: search, state }), [tab, search, state]);
  const load = useCallback(
    () => (calendar ? api.getAllRecords(menu.key, query) : api.getRecords(menu.key, { ...query, limit: PAGE })),
    [calendar, menu.key, query],
  );
  const { data, error, loading, reload } = useLoad(load);
  const notice = useChanges(reload);

  // Páginas seguintes da lista. Pertencem à página que as pediu: mudar de filtro deita-as fora.
  const [more, setMore] = useState<{ page: api.RecordPage; records: api.AppRecord[]; error: string } | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const extra = more && more.page === data ? more : null;
  const loaded = (data?.records.length ?? 0) + (extra?.records.length ?? 0);
  const loadMore = async () => {
    if (calendar || !data || loading || loadingMore || loaded >= data.total) return;
    setLoadingMore(true);
    const before = extra?.records ?? [];
    try {
      const next = await api.getRecords(menu.key, { ...query, limit: PAGE, offset: loaded });
      // Um registo criado entretanto empurra os outros: sem repetir os que já estão.
      const known = new Set([...data.records, ...before].map((record) => record.id));
      setMore({ page: data, records: [...before, ...next.records.filter((record) => !known.has(record.id))], error: '' });
    } catch (reason) {
      setMore({ page: data, records: before, error: reason instanceof Error ? reason.message : 'Não foi possível carregar.' });
    } finally {
      setLoadingMore(false);
    }
  };

  const rows = useMemo<Row[]>(() => {
    if (!data) return [];
    if (calendar) {
      const { next, past } = splitByDate(data);
      return withMonths(second ? past : next);
    }
    return [...data.records, ...(extra?.records ?? [])].map((record, index) => ({
      type: 'card', key: record.id, card: toCard(record, data.fields), first: index === 0,
    }));
  }, [calendar, data, extra, second]);

  // Só se elimina o que o servidor marca com a ação "eliminar" (data igual ou posterior a hoje).
  const deletable = useMemo(
    () => new Set([...(data?.records ?? []), ...(extra?.records ?? [])].filter((record) => record.actions?.includes('eliminar')).map((record) => record.id)),
    [data, extra],
  );
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [bulkError, setBulkError] = useState('');
  const stopSelecting = () => {
    setSelecting(false);
    setPicked([]);
  };
  const toggle = (id: string) => setPicked((now) => (now.includes(id) ? now.filter((item) => item !== id) : [...now, id]));
  const removePicked = async () => {
    setConfirmRemove(false);
    setRemoving(true);
    setBulkError('');
    let failed = 0;
    for (const id of picked) {
      try {
        await api.deleteRecord(menu.key, id);
      } catch {
        failed += 1;
      }
    }
    setRemoving(false);
    stopSelecting();
    if (failed) setBulkError(`${failed} registo(s) não foram eliminados.`);
    void reload();
  };
  const actions: FloatingAction[] = [];
  if (data?.create_tabs.length) {
    actions.push({
      label: 'Novo registo',
      onPress: () => {
        const chosen = data.create_tabs.some((item) => item.key === tab) ? `?tab=${encodeURIComponent(tab)}` : '';
        router.push(`${menuPath(menu)}/novo${chosen}`);
      },
    });
  }
  if (deletable.size) {
    actions.push({
      label: 'Eliminar',
      onPress: () => {
        setBulkError('');
        setSelecting(true);
        setPicked([]);
      },
    });
  }

  const labels: [string, string] = calendar ? ['A seguir', 'Anteriores'] : ['Ativos', 'Inativos'];
  const emptyTitle = search ? 'Nada encontrado' : calendar && !second ? 'Nada marcado a partir de hoje' : 'Sem registos';
  return (
    <Screen title={menu.label} back={!menu.shortcut}>
      <View style={styles.filters}>
        <View style={[styles.search, { backgroundColor: palette.card }]}>
          <Icon name="ui-search" color={palette.muted} />
          <TextInput
            accessibilityLabel={`Pesquisar em ${menu.label}`}
            placeholder="Pesquisar"
            placeholderTextColor={palette.muted}
            value={text}
            onChangeText={setText}
            autoCorrect={false}
            clearButtonMode="while-editing"
            returnKeyType="search"
            maxLength={120}
            style={[styles.searchInput, { color: palette.text }]}
          />
        </View>
        <View style={styles.segments}>
          <Segments labels={labels} second={second} onChange={setSecond} />
        </View>
        {data && data.tabs.length > 1 ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
            <Chip label="Tudo" selected={!tab} onPress={() => setTab('')} />
            {data.tabs.map((item) => (
              <Chip key={item.key} label={item.label} selected={tab === item.key} onPress={() => setTab(item.key)} />
            ))}
          </ScrollView>
        ) : null}
      </View>
      {bulkError ? <ErrorNote message={bulkError} /> : null}
      <FlatList
        data={rows}
        extraData={[selecting, picked, deletable]}
        keyExtractor={(row) => row.key}
        contentContainerStyle={styles.list}
        keyboardShouldPersistTaps="handled"
        refreshing={loading && data !== null}
        onRefresh={() => void reload()}
        onEndReached={() => void loadMore()}
        onEndReachedThreshold={0.4}
        renderItem={({ item }) => {
          if (item.type === 'month') {
            return <Text accessibilityRole="header" bold tone="primary" style={styles.month}>{item.title}</Text>;
          }
          const id = item.card.id;
          const canDelete = deletable.has(id);
          if (!selecting) {
            return (
              <RecordRow
                card={item.card}
                first={item.first}
                onPress={() => router.push(`${menuPath(menu)}/${encodeURIComponent(id)}`)}
              />
            );
          }
          return (
            <RecordRow
              card={item.card}
              first={item.first}
              onPress={() => {
                if (canDelete) toggle(id);
              }}
              leading={<Check label={`Selecionar ${item.card.title}`} checked={picked.includes(id)} disabled={!canDelete} />}
            />
          );
        }}
        ListHeaderComponent={error && data ? <ErrorNote message={error} /> : <Notice message={notice} />}
        ListEmptyComponent={
          loading ? (
            <Placeholder loading />
          ) : error ? (
            data ? undefined : (
              <Placeholder title="Não foi possível carregar" message={error} action="Tentar de novo" onAction={() => void reload()} />
            )
          ) : (
            <Placeholder
              icon={search ? 'ui-search' : menu.icon}
              title={emptyTitle}
              message={search ? `Não há registos com "${search}".` : undefined}
            />
          )
        }
        ListFooterComponent={
          <View style={styles.footer}>
            {loadingMore ? <ActivityIndicator color={palette.primary} accessibilityLabel="A carregar mais" /> : null}
            {extra?.error ? <ErrorNote message={extra.error} /> : null}
            {calendar && data && data.total > data.records.length ? (
              <Text size="small" tone="muted">
                Há {data.total} registos; aqui estão os {data.records.length} criados mais recentemente. Pesquise para ver os outros.
              </Text>
            ) : null}
          </View>
        }
      />
      {selecting ? (
        // A barra de baixo ocupa ~80 px acima da margem do telemóvel; esta barra fica por cima dela.
        <View pointerEvents="box-none" style={[styles.selectBar, { bottom: insets.bottom + 96 }]}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Cancelar seleção"
            onPress={stopSelecting}
            style={({ pressed }) => [styles.selectCancel, { backgroundColor: palette.glass, borderColor: palette.glassLine, opacity: pressed ? 0.8 : 1 }]}>
            <Text bold>Cancelar</Text>
          </Pressable>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Eliminar selecionados"
            accessibilityState={{ disabled: !picked.length || removing }}
            disabled={!picked.length || removing}
            onPress={() => setConfirmRemove(true)}
            style={({ pressed }) => [styles.selectTrash, { backgroundColor: palette.error, opacity: !picked.length ? 0.4 : pressed ? 0.85 : 1 }]}>
            <Icon name="ui-trash" size={26} color={palette.onPrimary} />
          </Pressable>
        </View>
      ) : actions.length ? (
        <FloatingButton
          actions={actions}
          // A barra de baixo ocupa ~80 px acima da margem do telemóvel; o botão fica por cima dela.
          bottom={insets.bottom + 96}
        />
      ) : null}
      {confirmRemove ? (
        <Confirm
          title="Eliminar registos?"
          message={`Vai eliminar ${picked.length} registo(s). Não dá para desfazer.`}
          action="Eliminar"
          danger
          onConfirm={() => void removePicked()}
          onClose={() => setConfirmRemove(false)}
        />
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  filters: { gap: 12, paddingBottom: 8 },
  selectBar: { position: 'absolute', left: 20, right: 20, flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  selectCancel: { minHeight: 48, borderRadius: 24, borderWidth: 1, paddingHorizontal: 22, justifyContent: 'center' },
  selectTrash: { width: 60, height: 60, borderRadius: 30, alignItems: 'center', justifyContent: 'center' },
  segments: { paddingHorizontal: 20 },
  search: { flexDirection: 'row', alignItems: 'center', gap: 8, marginHorizontal: 20, paddingHorizontal: 14, borderRadius: 14 },
  searchInput: { flex: 1, minWidth: 0, minHeight: 48, fontSize: 16 },
  chips: { gap: 8, paddingHorizontal: 20 },
  // Espaço para o último registo não ficar por baixo do botão.
  list: { paddingHorizontal: 20, paddingBottom: 112 },
  month: { marginTop: 18, marginBottom: 2 },
  footer: { gap: 8, paddingTop: 12 },
});

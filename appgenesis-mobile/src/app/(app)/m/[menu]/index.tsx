import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import * as api from '@/api';
import { splitByDate, toCard, type CardData } from '@/format';
import { useSignedIn } from '@/session';
import { useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Button, Chip, ErrorNote, Icon, menuPath, Notice, Placeholder, RecordCard, Screen, Text, usePalette } from '@/ui';

const PAGE = 50;
type Row = { type: 'month'; key: string; title: string } | { type: 'card'; key: string; card: CardData };

function withMonths(cards: CardData[]): Row[] {
  const rows: Row[] = [];
  let current: string | null = null;
  for (const card of cards) {
    const month = card.date?.monthKey ?? '';
    if (month !== current) rows.push({ type: 'month', key: `mes-${month}`, title: card.date?.monthTitle ?? 'Sem data' });
    current = month;
    rows.push({ type: 'card', key: card.id, card });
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
    return [...data.records, ...(extra?.records ?? [])].map((record) => ({
      type: 'card', key: record.id, card: toCard(record, data.fields),
    }));
  }, [calendar, data, extra, second]);

  const [firstLabel, secondLabel] = calendar ? ['A seguir', 'Anteriores'] : ['Ativos', 'Inativos'];
  const emptyTitle = search ? 'Nada encontrado' : calendar && !second ? 'Nada marcado a partir de hoje' : 'Sem registos';
  return (
    <Screen title={menu.label} back={!menu.shortcut}>
      <View style={styles.filters}>
        <View style={[styles.search, { backgroundColor: palette.card, borderColor: palette.line }]}>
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
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
          <Chip label={firstLabel ?? ''} selected={!second} onPress={() => setSecond(false)} />
          <Chip label={secondLabel ?? ''} selected={second} onPress={() => setSecond(true)} />
        </ScrollView>
        {data && data.tabs.length > 1 ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips}>
            <Chip label="Todas as abas" selected={!tab} onPress={() => setTab('')} />
            {data.tabs.map((item) => (
              <Chip key={item.key} label={item.label} selected={tab === item.key} onPress={() => setTab(item.key)} />
            ))}
          </ScrollView>
        ) : null}
      </View>
      <FlatList
        data={rows}
        keyExtractor={(row) => row.key}
        contentContainerStyle={styles.list}
        keyboardShouldPersistTaps="handled"
        refreshing={loading && data !== null}
        onRefresh={() => void reload()}
        onEndReached={() => void loadMore()}
        onEndReachedThreshold={0.4}
        renderItem={({ item }) =>
          item.type === 'month' ? (
            <Text accessibilityRole="header" bold style={styles.month}>{item.title}</Text>
          ) : (
            <RecordCard
              card={item.card}
              onPress={() => router.push(`${menuPath(menu)}/${encodeURIComponent(item.card.id)}`)}
            />
          )
        }
        ListHeaderComponent={error && data ? <ErrorNote message={error} /> : <Notice message={notice} />}
        ListEmptyComponent={
          loading ? (
            <Placeholder loading />
          ) : error ? (
            data ? undefined : (
              <Placeholder title="Não foi possível carregar" message={error} action="Tentar de novo" onAction={() => void reload()} />
            )
          ) : (
            <Placeholder title={emptyTitle} message={search ? `Não há registos com "${search}".` : undefined} />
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
      {data?.create_tabs.length ? (
        // Sem a barra de baixo, o botão fica acima da navegação do telemóvel.
        <View style={[styles.create, !menu.shortcut && { paddingBottom: insets.bottom + 10 }]}>
          <Button
            label="Novo registo"
            onPress={() => {
              const chosen = data.create_tabs.some((item) => item.key === tab) ? `?tab=${encodeURIComponent(tab)}` : '';
              router.push(`${menuPath(menu)}/novo${chosen}`);
            }}
          />
        </View>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  filters: { gap: 10, paddingBottom: 10 },
  search: { flexDirection: 'row', alignItems: 'center', gap: 8, marginHorizontal: 16, paddingHorizontal: 12, borderWidth: 1, borderRadius: 14 },
  searchInput: { flex: 1, minWidth: 0, minHeight: 48, fontSize: 16 },
  chips: { gap: 8, paddingHorizontal: 16 },
  list: { paddingHorizontal: 16, paddingBottom: 24, gap: 10 },
  month: { marginTop: 8 },
  footer: { gap: 8 },
  create: { paddingHorizontal: 16, paddingVertical: 10 },
});

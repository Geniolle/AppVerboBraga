import { useRouter } from 'expo-router';
import { useCallback } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { splitByDate, toCard, todayIso, whenText, type CardData } from '@/format';
import { useSession, useSignedIn } from '@/session';
import { useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Card, ErrorNote, menuPath, Placeholder, RecordRow, Screen, Text, usePalette } from '@/ui';

const BLOCKS = 2;
const PER_BLOCK = 3;
// Mais um: o primeiro pode subir para o destaque.
const LOADED = PER_BLOCK + 1;

type BlockData = { menu: api.Menu; cards: CardData[]; error: string };

async function loadBlock(menu: api.Menu) {
  if (menu.view === 'calendario') {
    return splitByDate(await api.getAllRecords(menu.key, { state: 'ativo' })).next.slice(0, LOADED);
  }
  const page = await api.getRecords(menu.key, { state: 'ativo', limit: LOADED });
  return page.records.map((record) => toCard(record, page.fields));
}

/** O próximo compromisso. O que já decorre só aparece se não houver mais nada marcado. */
function pickNext(blocks: BlockData[], today: string) {
  const order = (iso: string) => (iso < today ? `9${iso}` : iso);
  return blocks
    .filter((block) => block.menu.view === 'calendario')
    .flatMap((block) => block.cards.filter((card) => card.dateIso).map((card) => ({ menu: block.menu, card })))
    .sort((a, b) => order(a.card.dateIso).localeCompare(order(b.card.dateIso)))[0];
}

export default function Home() {
  const signedIn = useSignedIn();
  const { reloadMenus } = useSession();
  const menus = signedIn?.menus;
  const load = useCallback(async () => {
    const recordMenus = (menus ?? []).filter((menu) => menu.kind === 'registos');
    const shortcuts = recordMenus.filter((menu) => menu.shortcut);
    const chosen = (shortcuts.length ? shortcuts : recordMenus).slice(0, BLOCKS);
    // Um menu com erro não esconde o outro.
    return Promise.all(
      chosen.map(async (menu) => {
        try {
          return { menu, cards: await loadBlock(menu), error: '' };
        } catch (error) {
          return { menu, cards: [], error: error instanceof Error ? error.message : 'Não foi possível carregar.' };
        }
      }),
    );
  }, [menus]);
  const { data, loading, reload } = useLoad(load);
  useChanges(reload);
  if (!signedIn) return null;

  const refresh = () => {
    // Menus novos voltam a carregar os blocos; sem ligação, os blocos mostram o erro.
    reloadMenus().catch(() => void reload());
  };
  const next = pickNext(data ?? [], todayIso());
  const blocks = (data ?? []).map((block) => {
    const promoted = next?.menu.key === block.menu.key;
    const cards = block.cards.filter((card) => !promoted || card.id !== next.card.id).slice(0, PER_BLOCK);
    return { ...block, cards, promoted };
  });
  // O que está vazio fica no fim.
  blocks.sort((a, b) => Number(!a.cards.length && !a.error) - Number(!b.cards.length && !b.error));
  const firstName = signedIn.profile.user.name.split(' ')[0];
  return (
    <Screen title={`Olá, ${firstName}`} subtitle={signedIn.profile.entity.name}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={loading && data !== null} onRefresh={refresh} />}>
        {data === null ? <Placeholder loading /> : null}
        {data?.length === 0 ? (
          <Placeholder
            icon="ui-menu"
            title="Ainda não há menus no aplicativo"
            message="Quem administra a entidade escolhe-os no site, em Definições."
            action="Atualizar"
            onAction={refresh}
          />
        ) : null}
        {next ? <Next {...next} /> : null}
        {blocks.map((block) => <Block key={block.menu.key} {...block} />)}
      </ScrollView>
    </Screen>
  );
}

function Next({ menu, card }: { menu: api.Menu; card: CardData }) {
  const router = useRouter();
  const palette = usePalette();
  return (
    <Pressable
      accessibilityRole="button"
      onPress={() => router.push(`${menuPath(menu)}/${encodeURIComponent(card.id)}`)}
      style={({ pressed }) => [styles.next, { backgroundColor: palette.primary, opacity: pressed ? 0.85 : 1 }]}>
      <View style={styles.nextTop}>
        <Text size="small" tone="onPrimary">A seguir</Text>
        <Text size="small" bold tone="onPrimary">{whenText(card.dateIso)}</Text>
      </View>
      <Text bold tone="onPrimary" numberOfLines={3} style={styles.nextTitle}>{card.title}</Text>
      <Text tone="onPrimary">{card.date?.long}</Text>
      {card.lines.length ? <Text tone="onPrimary" numberOfLines={2}>{card.lines.join(', ')}</Text> : null}
    </Pressable>
  );
}

function Block({ menu, cards, error, promoted }: BlockData & { promoted: boolean }) {
  const router = useRouter();
  const calendar = menu.view === 'calendario';
  const empty = promoted ? 'Nada mais marcado.' : calendar ? 'Nada marcado a partir de hoje.' : 'Ainda não há registos.';
  return (
    <View>
      <View style={styles.heading}>
        <Text accessibilityRole="header" size="heading" bold style={styles.fill}>{menu.label}</Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Ver tudo em ${menu.label}`}
          onPress={() => router.push(menuPath(menu))}
          style={styles.all}>
          <Text bold tone="primary">Ver tudo</Text>
        </Pressable>
      </View>
      <ErrorNote message={error} />
      {!error && !cards.length ? <Card><Text tone="muted">{empty}</Text></Card> : null}
      {cards.map((card, index) => (
        <RecordRow
          key={card.id}
          card={card}
          first={index === 0}
          onPress={() => router.push(`${menuPath(menu)}/${encodeURIComponent(card.id)}`)}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 28, gap: 24 },
  next: { borderRadius: 24, padding: 22, gap: 4 },
  nextTop: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, marginBottom: 14 },
  nextTitle: { fontSize: 24, lineHeight: 31 },
  heading: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  all: { minHeight: 44, justifyContent: 'center' },
});

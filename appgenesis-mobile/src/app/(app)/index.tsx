import { useRouter } from 'expo-router';
import { useCallback } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { splitByDate, toCard } from '@/format';
import { useSession, useSignedIn } from '@/session';
import { useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Button, Card, ErrorNote, menuPath, Placeholder, RecordCard, Screen, Text } from '@/ui';

const BLOCKS = 2;
const PER_BLOCK = 3;

async function loadBlock(menu: api.Menu) {
  if (menu.view === 'calendario') {
    return splitByDate(await api.getAllRecords(menu.key, { state: 'ativo' })).next.slice(0, PER_BLOCK);
  }
  const page = await api.getRecords(menu.key, { state: 'ativo', limit: PER_BLOCK });
  return page.records.map((record) => toCard(record, page.fields));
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
  const firstName = signedIn.profile.user.name.split(' ')[0];
  return (
    <Screen title={`Olá, ${firstName}`} subtitle={signedIn.profile.entity.name}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={loading && data !== null} onRefresh={refresh} />}>
        {data === null ? <Placeholder loading /> : null}
        {data?.length === 0 ? (
          <Placeholder
            title="Ainda não há menus no aplicativo"
            message="Quem administra a entidade escolhe-os no site, em Definições."
            action="Atualizar"
            onAction={refresh}
          />
        ) : null}
        {data?.map((block) => <Block key={block.menu.key} {...block} />)}
      </ScrollView>
    </Screen>
  );
}

function Block({ menu, cards, error }: { menu: api.Menu; cards: ReturnType<typeof toCard>[]; error: string }) {
  const router = useRouter();
  const calendar = menu.view === 'calendario';
  return (
    <View style={styles.block}>
      <Text accessibilityRole="header" size="heading" bold>{menu.label}</Text>
      <ErrorNote message={error} />
      {!error && !cards.length ? (
        <Card>
          <Text tone="muted">{calendar ? 'Nada marcado a partir de hoje.' : 'Ainda não há registos.'}</Text>
        </Card>
      ) : null}
      {cards.map((card) => (
        <RecordCard key={card.id} card={card} onPress={() => router.push(`${menuPath(menu)}/${encodeURIComponent(card.id)}`)} />
      ))}
      <Button plain label={`Ver tudo em ${menu.label}`} onPress={() => router.push(menuPath(menu))} />
    </View>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 16, paddingBottom: 24, gap: 20 },
  block: { gap: 10 },
});

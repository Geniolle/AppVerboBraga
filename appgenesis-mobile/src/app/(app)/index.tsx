import { useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { splitByDate, toCard, type CardData } from '@/format';
import { HomeCard } from '@/HomeCard';
import { useSession, useSignedIn } from '@/session';
import { recordChanged, useChanges } from '@/useChanges';
import { useLoad } from '@/useLoad';
import { Card, ErrorNote, menuPath, Notice, Placeholder, RecordRow, Screen, Text } from '@/ui';

const PER_BLOCK = 3;

type BlockData = { menu: api.Menu; cards: CardData[]; error: string };

/** Um menu com erro não esconde o resto. */
async function loadBlock(menu: api.Menu): Promise<BlockData> {
  try {
    if (menu.view === 'calendario') {
      const all = await api.getAllRecords(menu.key, { state: 'ativo' });
      return { menu, cards: splitByDate(all).next.slice(0, PER_BLOCK), error: '' };
    }
    const page = await api.getRecords(menu.key, { state: 'ativo', limit: PER_BLOCK });
    return { menu, cards: page.records.map((record) => toCard(record, page.fields)), error: '' };
  } catch (error) {
    return { menu, cards: [], error: error instanceof Error ? error.message : 'Não foi possível carregar.' };
  }
}

/** Primeiro os cartões do Home do site, pela ordem do servidor; por baixo, só os atalhos que nenhum deles resume. */
export default function Home() {
  const signedIn = useSignedIn();
  const { reloadMenus } = useSession();
  const menus = signedIn?.menus;
  const load = useCallback(async () => {
    const cards = await api.getHome();
    const covered = new Set(cards.flatMap((card) => card.menus));
    const others = (menus ?? []).filter((menu) => menu.kind === 'registos' && menu.shortcut && !covered.has(menu.key));
    const blocks = await Promise.all(others.map(loadBlock));
    return { cards, blocks: blocks.filter((block) => block.cards.length || block.error) };
  }, [menus]);
  const { data, error, loading, reload } = useLoad(load);
  const changed = useChanges(reload);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState({ message: '', error: '' });
  if (!signedIn) return null;

  const refresh = () => {
    setResult({ message: '', error: '' });
    // Menus novos voltam a carregar o ecrã; sem ligação, o ecrã mostra o erro.
    reloadMenus().catch(() => void reload());
  };
  const act = async (button: api.HomeButton, choices?: Record<string, string>) => {
    setBusy(true);
    setResult({ message: '', error: '' });
    try {
      const saved = await api.runHomeAction(button, choices);
      recordChanged('');
      setResult({ message: saved.message, error: '' });
    } catch (reason) {
      setResult({ message: '', error: reason instanceof Error ? reason.message : 'Não foi possível gravar.' });
    }
    // Também depois de um erro: outra pessoa pode ter decidido entretanto.
    await reload();
    setBusy(false);
  };
  const firstName = signedIn.profile.user.name.split(' ')[0];
  return (
    <Screen title={`Olá, ${firstName}`} subtitle={signedIn.profile.entity.name}>
      <View style={styles.notes}>
        <Notice message={result.message || changed} />
        <ErrorNote message={result.error || (data ? error : '')} />
      </View>
      {data ? (
        <ScrollView
          contentContainerStyle={styles.content}
          refreshControl={<RefreshControl refreshing={loading && !busy} onRefresh={refresh} />}>
          {data.cards.map((card) => (
            <HomeCard key={card.key} card={card} busy={busy} onAction={(button, choices) => void act(button, choices)} />
          ))}
          {!data.cards.length && menus?.length ? <Card><Text tone="muted">Sem pendências.</Text></Card> : null}
          {data.blocks.map((block) => <Block key={block.menu.key} {...block} />)}
          {!data.cards.length && !menus?.length ? (
            <Placeholder
              icon="ui-menu"
              title="Ainda não há menus no aplicativo"
              message="Quem administra a entidade escolhe-os no site, em Definições."
              action="Atualizar"
              onAction={refresh}
            />
          ) : null}
        </ScrollView>
      ) : (
        <Placeholder
          loading={loading}
          title="Não foi possível abrir o Início"
          message={error}
          action="Tentar de novo"
          onAction={refresh}
        />
      )}
    </Screen>
  );
}

function Block({ menu, cards, error }: BlockData) {
  const router = useRouter();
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
  notes: { paddingHorizontal: 20, gap: 8 },
  content: { paddingHorizontal: 20, paddingTop: 8, paddingBottom: 28, gap: 16 },
  heading: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  all: { minHeight: 44, justifyContent: 'center' },
});
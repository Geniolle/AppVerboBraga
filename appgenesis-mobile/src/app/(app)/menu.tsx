import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import type { Menu } from '@/api';
import { useSession, useSignedIn } from '@/session';
import { ErrorNote, Icon, menuPath, Placeholder, Screen, Text, usePalette } from '@/ui';

// Ecrãs do app para menus de módulo (a chave interna do menu leva ao ecrã). Regras: docs/specs/livraria-pos-v1.md, mercadorias-v1.md e cantina-pos-v1.md.
const OWN_SCREENS: Record<string, string> = {
  livraria_pos: '/pos', livraria_catalogo: '/catalogo', livraria_caixa: '/caixa', mercadorias_movimentos: '/mercadorias',
  cantina_compras: '/faturas',
};

export default function MenuScreen() {
  const router = useRouter();
  const palette = usePalette();
  const { reloadMenus } = useSession();
  const menus = useSignedIn()?.menus ?? [];
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const refresh = async () => {
    setRefreshing(true);
    setError('');
    await reloadMenus().catch((reason: Error) => setError(reason.message));
    setRefreshing(false);
  };

  const sections = new Map<string, Menu[]>();
  for (const menu of menus) sections.set(menu.section, [...(sections.get(menu.section) ?? []), menu]);

  return (
    <Screen title="Menu">
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} />}>
        <ErrorNote message={error} />
        {menus.length === 0 ? (
          <Placeholder
            icon="ui-menu"
            title="Ainda não há menus no aplicativo"
            message="Quem administra a entidade escolhe-os no site, em Definições."
          />
        ) : null}
        {[...sections].map(([section, items]) => (
          <View key={section} style={styles.section}>
            {section ? <Text accessibilityRole="header" size="small" bold tone="muted">{section}</Text> : null}
            <View>
              {items.map((menu, index) => {
                // Menus de site ficam desativados, exceto os que têm ecrã próprio no app.
                const ownScreen = OWN_SCREENS[menu.key];
                const onSite = menu.kind === 'site' && !ownScreen;
                return (
                  <Pressable
                    key={menu.key}
                    accessibilityRole="button"
                    accessibilityState={{ disabled: onSite }}
                    disabled={onSite}
                    onPress={() => router.push(ownScreen ?? menuPath(menu))}
                    style={({ pressed }) => [
                      styles.row,
                      index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: palette.line },
                      pressed && { opacity: 0.6 },
                    ]}>
                    <View style={[styles.icon, { backgroundColor: palette.tint }]}>
                      <Icon name={menu.icon} color={palette.primary} />
                    </View>
                    <View style={styles.label}>
                      <Text size="title" bold>{menu.label}</Text>
                      {onSite ? <Text size="small" tone="muted">Por agora, use este menu no site</Text> : null}
                    </View>
                    {onSite ? null : <Icon name="ui-next" color={palette.muted} />}
                  </Pressable>
                );
              })}
            </View>
          </View>
        ))}
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 20, paddingBottom: 28, gap: 24 },
  section: { gap: 4 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 16, minHeight: 68, paddingVertical: 10 },
  icon: { width: 46, height: 46, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
  label: { flex: 1 },
});

import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';

import type { Menu } from '@/api';
import { useSession, useSignedIn } from '@/session';
import { Card, ErrorNote, Icon, menuPath, Placeholder, Screen, Text, usePalette } from '@/ui';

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
            title="Ainda não há menus no aplicativo"
            message="Quem administra a entidade escolhe-os no site, em Definições."
          />
        ) : null}
        {[...sections].map(([section, items]) => (
          <View key={section} style={styles.section}>
            {section ? <Text accessibilityRole="header" bold tone="muted">{section}</Text> : null}
            <Card style={styles.list}>
              {items.map((menu, index) => {
                const onSite = menu.kind === 'site';
                return (
                  <Pressable
                    key={menu.key}
                    accessibilityRole="button"
                    accessibilityState={{ disabled: onSite }}
                    disabled={onSite}
                    onPress={() => router.push(menuPath(menu))}
                    style={({ pressed }) => [
                      styles.row,
                      index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: palette.line },
                      pressed && { opacity: 0.6 },
                    ]}>
                    <View style={[styles.icon, { backgroundColor: palette.tint }]}>
                      <Icon name={menu.icon} color={palette.primary} />
                    </View>
                    <View style={styles.label}>
                      <Text size="title">{menu.label}</Text>
                      {onSite ? <Text size="small" tone="muted">Por agora, use este menu no site</Text> : null}
                    </View>
                    {onSite ? null : <Icon name="ui-next" color={palette.muted} />}
                  </Pressable>
                );
              })}
            </Card>
          </View>
        ))}
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: 16, paddingBottom: 24, gap: 18 },
  section: { gap: 8 },
  list: { paddingVertical: 2 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 14, minHeight: 64, paddingVertical: 8 },
  icon: { width: 42, height: 42, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  label: { flex: 1 },
});

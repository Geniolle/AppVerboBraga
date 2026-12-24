// Peças comuns a todos os ecrãs. Cores do site (static/css/new_user/01_base_layout.css), em claro e escuro.
import { usePathname, useRouter } from 'expo-router';
import type { ReactNode } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text as NativeText,
  useColorScheme,
  View,
  type StyleProp,
  type TextProps,
  type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { SvgXml } from 'react-native-svg';

import type { Menu } from '@/api';
import { initials, type CardData } from '@/format';
import { ICONS } from '@/icons';
import { useSignedIn } from '@/session';

const LIGHT = {
  bg: '#f3f4f8', card: '#ffffff', line: '#d8dce4', text: '#262b36', muted: '#5f6878',
  primary: '#3f51b5', onPrimary: '#ffffff', tint: '#e6e9f8', error: '#a02a2a', errorBg: '#fdeeee',
};
const DARK: typeof LIGHT = {
  bg: '#12141b', card: '#1d202a', line: '#343948', text: '#eceef5', muted: '#a8afbf',
  primary: '#aab6ff', onPrimary: '#151b3d', tint: '#2a3052', error: '#ffb0a8', errorBg: '#3b1f1f',
};
export type Palette = typeof LIGHT;
export const usePalette = (): Palette => (useColorScheme() === 'dark' ? DARK : LIGHT);

const SIZES = { small: 14, body: 16, title: 17, heading: 20, screen: 26 } as const;

export function Text({
  size = 'body', tone = 'text', bold, style, ...props
}: TextProps & { size?: keyof typeof SIZES; tone?: keyof Palette; bold?: boolean }) {
  const palette = usePalette();
  const fontSize = SIZES[size];
  return (
    <NativeText
      {...props}
      style={[{ color: palette[tone], fontSize, lineHeight: fontSize * 1.35, fontWeight: bold ? '700' : '400' }, style]}
    />
  );
}

export function Icon({ name, size = 24, color }: { name: string; size?: number; color: string }) {
  const body = ICONS[name] ?? ICONS['file-text'];
  return (
    <SvgXml
      xml={`<svg viewBox="0 0 24 24" fill="${color}">${body}</svg>`}
      width={size}
      height={size}
      accessible={false}
    />
  );
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const palette = usePalette();
  return <View style={[styles.card, { backgroundColor: palette.card }, style]}>{children}</View>;
}

export function Button({
  label, onPress, busy, plain, tone = 'primary',
}: { label: string; onPress: () => void; busy?: boolean; plain?: boolean; tone?: 'primary' | 'error' }) {
  const palette = usePalette();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ busy, disabled: busy }}
      disabled={busy}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: plain ? 'transparent' : palette[tone], opacity: pressed || busy ? 0.7 : 1 },
      ]}>
      {busy ? (
        <ActivityIndicator color={plain ? palette[tone] : palette.onPrimary} accessibilityLabel={label} />
      ) : (
        <Text bold style={{ color: plain ? palette[tone] : palette.onPrimary }}>{label}</Text>
      )}
    </Pressable>
  );
}

export function Chip({ label, selected, onPress }: { label: string; selected: boolean; onPress: () => void }) {
  const palette = usePalette();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[styles.chip, { backgroundColor: selected ? palette.primary : palette.card }]}>
      <Text bold={selected} style={{ color: selected ? palette.onPrimary : palette.text }}>{label}</Text>
    </Pressable>
  );
}

export function ErrorNote({ message }: { message: string }) {
  const palette = usePalette();
  if (!message) return null;
  return (
    <View accessibilityRole="alert" accessibilityLiveRegion="polite" style={[styles.note, { backgroundColor: palette.errorBg }]}>
      <Text tone="error">{message}</Text>
    </View>
  );
}

export function Notice({ message }: { message: string }) {
  const palette = usePalette();
  if (!message) return null;
  return (
    <View accessibilityLiveRegion="polite" style={[styles.note, { backgroundColor: palette.tint }]}>
      <Text>{message}</Text>
    </View>
  );
}

/** Folha que sobe do fundo: opções, calendário e confirmações. */
export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  return (
    <Modal transparent animationType="fade" onRequestClose={onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={styles.sheetArea}>
        <Pressable accessibilityRole="button" accessibilityLabel="Fechar" onPress={onClose} style={styles.backdrop} />
        <View
          accessibilityViewIsModal
          style={[styles.sheet, { backgroundColor: palette.bg, paddingBottom: insets.bottom + 16 }]}>
          <Text accessibilityRole="header" size="heading" bold>{title}</Text>
          {children}
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

export function Confirm({
  title, message, action, danger, onConfirm, onClose,
}: { title: string; message: string; action: string; danger?: boolean; onConfirm: () => void; onClose: () => void }) {
  return (
    <Sheet title={title} onClose={onClose}>
      <Text>{message}</Text>
      <Button label={action} tone={danger ? 'error' : 'primary'} onPress={() => { onClose(); onConfirm(); }} />
      <Button plain label="Cancelar" onPress={onClose} />
    </Sheet>
  );
}

/** Vazio, erro ou a carregar: ocupa o lugar do conteúdo e diz o que fazer. */
export function Placeholder({
  loading, title, message, action, onAction,
}: { loading?: boolean; title?: string; message?: string; action?: string; onAction?: () => void }) {
  const palette = usePalette();
  if (loading) {
    return <ActivityIndicator size="large" color={palette.primary} style={styles.placeholder} accessibilityLabel="A carregar" />;
  }
  return (
    <View style={styles.placeholder}>
      {title ? <Text size="title" bold style={styles.center}>{title}</Text> : null}
      {message ? <Text tone="muted" style={styles.center}>{message}</Text> : null}
      {action && onAction ? <Button plain label={action} onPress={onAction} /> : null}
    </View>
  );
}

// ---------------------------------------------------------------------------
// Moldura: título em cima, navegação em baixo
// ---------------------------------------------------------------------------
export function Screen({
  title, subtitle, back, onBack, children,
}: { title: string; subtitle?: string; back?: boolean; onBack?: () => void; children: ReactNode }) {
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const signedIn = useSignedIn();
  const goBack = () => (router.canGoBack() ? router.back() : router.replace('/'));
  return (
    <View style={[styles.fill, { backgroundColor: palette.bg, paddingTop: insets.top }]}>
      <View style={styles.header}>
        {back ? (
          <Pressable accessibilityRole="button" accessibilityLabel="Voltar" onPress={onBack ?? goBack} style={styles.touch}>
            <Icon name="ui-back" color={palette.text} />
          </Pressable>
        ) : null}
        <View style={styles.fill}>
          <Text accessibilityRole="header" size={back ? 'heading' : 'screen'} bold numberOfLines={2}>{title}</Text>
          {subtitle ? <Text size="small" tone="muted" numberOfLines={1}>{subtitle}</Text> : null}
        </View>
        {!back && signedIn ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="A minha conta"
            onPress={() => router.push('/conta')}
            style={[styles.touch, styles.avatar, { backgroundColor: palette.primary }]}>
            <Text bold tone="onPrimary" maxFontSizeMultiplier={1.2}>{initials(signedIn.profile.user.name)}</Text>
          </Pressable>
        ) : null}
      </View>
      <View style={styles.fill}>{children}</View>
      {back ? null : <BottomBar />}
    </View>
  );
}

export const menuPath = (menu: Pick<Menu, 'key'>) => `/m/${encodeURIComponent(menu.key)}` as const;

function BottomBar() {
  const palette = usePalette();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const pathname = usePathname();
  const menus = useSignedIn()?.menus ?? [];
  const items = [
    { path: '/' as const, label: 'Início', icon: 'house' },
    ...menus
      .filter((menu) => menu.shortcut && menu.kind === 'registos')
      .map((menu) => ({ path: menuPath(menu), label: menu.label, icon: menu.icon })),
    { path: '/menu' as const, label: 'Menu', icon: 'ui-menu' },
  ];
  const open = (path: (typeof items)[number]['path']) => {
    if (path === pathname) return;
    // O Início fica sempre por baixo: o botão "voltar" do Android regressa a ele.
    if (path === '/') router.dismissTo('/');
    else if (pathname === '/') router.push(path);
    else router.replace(path);
  };
  return (
    <View
      accessibilityRole="tablist"
      style={[styles.bar, { backgroundColor: palette.card, borderTopColor: palette.line, paddingBottom: insets.bottom + 6 }]}>
      {items.map((item) => {
        const selected = decodeURIComponent(pathname) === decodeURIComponent(item.path);
        const color = selected ? palette.primary : palette.muted;
        return (
          <Pressable
            key={item.path}
            accessibilityRole="tab"
            accessibilityState={{ selected }}
            onPress={() => open(item.path)}
            style={styles.barItem}>
            <View style={[styles.barIcon, selected && { backgroundColor: palette.tint }]}>
              <Icon name={item.icon} color={color} />
            </View>
            <Text size="small" bold={selected} numberOfLines={1} maxFontSizeMultiplier={1.3} style={{ color }}>
              {item.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

// ---------------------------------------------------------------------------
// Registo em cartão
// ---------------------------------------------------------------------------
export function RecordCard({ card, onPress }: { card: CardData; onPress: () => void }) {
  const palette = usePalette();
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={({ pressed }) => ({ opacity: pressed ? 0.7 : 1 })}>
      <Card style={styles.record}>
        {card.date ? (
          <View style={[styles.date, { backgroundColor: palette.tint }]}>
            <Text size="heading" bold tone="primary" maxFontSizeMultiplier={1.3} style={styles.dateDay}>{card.date.day}</Text>
            <Text size="small" bold tone="primary" maxFontSizeMultiplier={1.3}>{card.date.month}</Text>
          </View>
        ) : null}
        <View style={styles.fill}>
          <Text size="title" bold numberOfLines={2}>{card.title}</Text>
          {card.date ? <Text size="small" tone="muted">{card.date.weekday}</Text> : null}
          {card.lines.map((line) => (
            <Text key={line} size="small" tone="muted" numberOfLines={1}>{line}</Text>
          ))}
          {card.inactive ? <Text size="small" bold tone="muted">Inativo</Text> : null}
        </View>
        <Icon name="ui-next" color={palette.muted} />
      </Card>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  card: { borderRadius: 16, padding: 14 },
  button: { minHeight: 50, borderRadius: 14, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 18, paddingVertical: 10 },
  chip: { minHeight: 44, borderRadius: 22, paddingHorizontal: 16, justifyContent: 'center' },
  note: { borderRadius: 12, padding: 12 },
  placeholder: { paddingVertical: 48, paddingHorizontal: 24, gap: 8, alignItems: 'center' },
  center: { textAlign: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 16, paddingVertical: 10, minHeight: 64 },
  touch: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  avatar: { borderRadius: 22 },
  bar: { flexDirection: 'row', borderTopWidth: StyleSheet.hairlineWidth, paddingTop: 6, paddingHorizontal: 6 },
  barItem: { flex: 1, minWidth: 0, alignItems: 'center', gap: 2, minHeight: 50 },
  barIcon: { borderRadius: 14, paddingHorizontal: 16, paddingVertical: 2 },
  record: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  date: { width: 52, borderRadius: 12, alignItems: 'center', paddingVertical: 6 },
  dateDay: { lineHeight: 24 },
  sheetArea: { flex: 1, justifyContent: 'flex-end' },
  backdrop: { ...StyleSheet.absoluteFill, backgroundColor: 'rgba(0,0,0,0.45)' },
  sheet: {
    maxHeight: '85%', width: '100%', maxWidth: 560, alignSelf: 'center', gap: 12, padding: 16,
    borderTopLeftRadius: 22, borderTopRightRadius: 22,
  },
});

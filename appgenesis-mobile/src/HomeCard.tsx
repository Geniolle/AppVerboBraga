// Um cartão do Início. O servidor manda grupos, linhas e botões já prontos: docs/specs/api-app-v1.md
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import * as api from '@/api';
import { FieldInput } from '@/fields';
import { choiceLabels } from '@/form';
import { Button, Card, Confirm, Icon, menuPath, Tag, Text, usePalette } from '@/ui';

const SHOWN = 3;
const LATER = 'Decidir depois';

export type RunAction = (button: api.HomeButton, choices?: Record<string, string>) => void;

export function HomeCard({ card, busy, onAction }: { card: api.HomeCard; busy: boolean; onAction: RunAction }) {
  const palette = usePalette();
  const ICON_COLOR: Record<string, string> = { vermelho: palette.error, amarelo: palette.warn };
  const open = useOpen();
  const router = useRouter();
  return (
    <Card style={styles.card}>
      <Opens link={card.open} about={card.title}>
        <View style={styles.top}>
          {card.icon ? <Icon name={card.icon} color={ICON_COLOR[card.tone ?? ''] ?? palette.primary} /> : null}
          <Text accessibilityRole="header" size="heading" bold style={styles.fill}>{card.title}</Text>
          {card.count === null ? null : <Text size="heading" bold tone="primary">{card.count}</Text>}
        </View>
      </Opens>
      {card.tag ? <Tag {...card.tag} /> : null}
      {card.note ? <Text size="small" tone="muted">{card.note}</Text> : null}
      {card.groups.map((group, index) => (
        <Group key={`${group.title}-${index}`} group={group} busy={busy} onAction={onAction} />
      ))}
      {card.open ? <Button soft label="Abrir" onPress={() => open(card.open)} /> : null}
      {card.scan ? <Button label="Fazer check-in" onPress={() => router.push('/checkin')} /> : null}
    </Card>
  );
}

function useOpen() {
  const router = useRouter();
  return (link: api.HomeLink | null) => {
    if (!link) return;
    const path = menuPath({ key: link.menu });
    router.push(link.record ? `${path}/${encodeURIComponent(link.record)}` : path);
  };
}

function Group({ group, busy, onAction }: { group: api.HomeGroup; busy: boolean; onAction: RunAction }) {
  const [all, setAll] = useState(false);
  const rows = all ? group.rows : group.rows.slice(0, SHOWN);
  const more = group.rows.length - SHOWN;
  return (
    <View style={styles.group}>
      {group.title ? (
        group.tone ? <Tag label={group.title} tone={group.tone} /> : <Text size="small" bold tone="muted">{group.title}</Text>
      ) : null}
      {!group.rows.length && group.empty ? <Text tone="muted">{group.empty}</Text> : null}
      {rows.map((row, index) => (
        // A escolha de quem fica pertence à linha: muda-se de linha, começa de novo.
        <Row key={row.buttons[0]?.record ?? row.open?.record ?? `${row.text}-${index}`} row={row} busy={busy} onAction={onAction} />
      ))}
      {more > 0 ? (
        <Pressable
          accessibilityRole="button"
          accessibilityState={{ expanded: all }}
          onPress={() => setAll(!all)}
          style={styles.more}>
          <Text bold tone="primary">{all ? 'Ver menos' : `Ver mais (${more})`}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

function Row({ row, busy, onAction }: { row: api.HomeRow; busy: boolean; onAction: RunAction }) {
  const palette = usePalette();
  const open = useOpen();
  const [asking, setAsking] = useState<api.HomeButton | null>(null);
  // Quem fica em cada lugar. Começa na sugestão do servidor, que vem em primeiro.
  const [choices, setChoices] = useState(() =>
    Object.fromEntries(row.places.map((place) => [place.record, place.options[0]?.id ?? ''])),
  );
  const run = (button: api.HomeButton) => onAction(button, row.places.length ? choices : undefined);
  return (
    <View style={styles.row}>
      <Opens link={row.open} about={[row.text, row.detail].filter(Boolean).join(', ')}>
        <View style={styles.fill}>
          <Text bold={Boolean(row.detail)}>{row.text}</Text>
          {row.detail ? <Text size="small" tone="muted">{row.detail}</Text> : null}
        </View>
        {row.tag ? <Tag {...row.tag} /> : null}
        {row.open ? <Icon name="ui-next" color={palette.muted} /> : null}
      </Opens>
      {row.places.map((place) => {
        if (!place.options.length) {
          return (
            <View key={place.record} style={styles.place}>
              <Text size="small" tone="muted">{place.label}: {place.empty}</Text>
              {place.open ? <Button soft label="Abrir a escala" onPress={() => open(place.open)} /> : null}
            </View>
          );
        }
        const labels = choiceLabels(place.options);
        const chosen = place.options.findIndex((option) => option.id === choices[place.record]);
        return (
          <FieldInput
            key={place.record}
            field={{
              key: place.record, label: place.label, type: 'list', supported: true, editable: true, required: false,
              refresh: false, value: '', options: [...labels, LATER],
            }}
            value={labels[chosen] ?? LATER}
            onChange={(label) =>
              setChoices({ ...choices, [place.record]: place.options[labels.indexOf(label)]?.id ?? '' })
            }
          />
        );
      })}
      {row.buttons.length ? (
        <View style={styles.buttons}>
          {row.buttons.map((button) => (
            <Button
              key={button.label}
              soft={button.soft}
              label={button.label}
              accessibilityLabel={`${button.label}: ${button.about}`}
              busy={busy}
              style={styles.button}
              onPress={() => (button.confirm ? setAsking(button) : run(button))}
            />
          ))}
        </View>
      ) : null}
      {asking?.confirm ? (
        <Confirm {...asking.confirm} action={asking.label} onConfirm={() => run(asking)} onClose={() => setAsking(null)} />
      ) : null}
    </View>
  );
}

/** A linha inteira abre o registo; sem registo para abrir, é só texto. */
function Opens({ link, about, children }: { link: api.HomeLink | null; about: string; children: React.ReactNode }) {
  const open = useOpen();
  if (!link) return <View style={styles.line}>{children}</View>;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`Abrir ${about}`}
      onPress={() => open(link)}
      style={({ pressed }) => [styles.line, styles.touch, pressed && styles.pressed]}>
      {children}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  card: { gap: 12 },
  top: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 10 },
  group: { gap: 4 },
  row: { gap: 10, paddingVertical: 6 },
  line: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  touch: { minHeight: 44 },
  pressed: { opacity: 0.6 },
  place: { gap: 8 },
  buttons: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  button: { flexGrow: 1, flexBasis: 120, minHeight: 46 },
  more: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
});
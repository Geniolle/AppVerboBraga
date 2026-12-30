// Um campo do formulário, conforme o tipo que o servidor indica.
import { useState } from 'react';
import { FlatList, Pressable, StyleSheet, Switch, TextInput, View, type KeyboardTypeOptions } from 'react-native';

import type { FormField } from '@/api';
import { maskTime, monthWeeks, splitChoices } from '@/form';
import { dateParts, displayValue, todayIso } from '@/format';
import { Button, Chip, Icon, Sheet, Text, usePalette } from '@/ui';

// minDate: data mais antiga já escolhida noutro campo de data do mesmo formulário (ex.: início).
type FieldProps = { field: FormField; value: string; onChange: (value: string) => void; error?: string; minDate?: string };
const SEARCH_FROM = 9;
const KEYBOARDS: Record<string, KeyboardTypeOptions> = {
  number: 'numbers-and-punctuation', email: 'email-address', phone: 'phone-pad', time: 'number-pad',
};

export function FieldInput(props: FieldProps) {
  const { field, value, error } = props;
  if (!field.editable) {
    return (
      <View style={styles.field}>
        <Text size="small" bold>{field.label}</Text>
        <Text>{displayValue({ ...field, tab: '', in_list: false }, value) || '–'}</Text>
      </View>
    );
  }
  return (
    <View style={styles.field}>
      {field.type === 'flag' ? null : (
        <Text size="small" bold>{field.required ? `${field.label} (obrigatório)` : field.label}</Text>
      )}
      <Control {...props} />
      {error ? <Text size="small" tone="error">{error}</Text> : null}
    </View>
  );
}

function Control({ field, value, onChange, error }: FieldProps) {
  const palette = usePalette();
  if (field.type === 'flag') {
    return (
      <View style={styles.flag}>
        <Text bold style={styles.fill}>{field.label}</Text>
        <Switch
          accessibilityLabel={field.label}
          value={['1', 'sim', 'true'].includes(value.toLowerCase())}
          onValueChange={(next) => onChange(next ? '1' : '0')}
          trackColor={{ true: palette.primary, false: palette.line }}
          thumbColor="#ffffff"
        />
      </View>
    );
  }
  if (field.type === 'list') return <Choice field={field} value={value} onChange={onChange} error={error} />;
  if (field.type === 'date') return <DateChoice field={field} value={value} onChange={onChange} error={error} />;
  const long = field.type === 'longtext';
  const plainText = field.type === 'text' || long;
  const name = field.type === 'nome';
  return (
    <TextInput
      accessibilityLabel={field.label}
      value={value}
      onChangeText={(text) => onChange(field.type === 'time' ? maskTime(text) : text)}
      keyboardType={KEYBOARDS[field.type] ?? 'default'}
      autoCapitalize={plainText ? 'sentences' : name ? 'words' : 'none'}
      autoCorrect={plainText}
      multiline={long}
      maxLength={field.max_length}
      placeholder={field.type === 'time' ? 'hh:mm' : undefined}
      placeholderTextColor={palette.muted}
      style={[
        styles.box, styles.input, long && styles.long,
        { backgroundColor: palette.bg, borderColor: error ? palette.error : palette.primary, color: palette.text },
      ]}
    />
  );
}

function Opener({
  label, text, icon, error, onPress,
}: { label: string; text: string; icon: string; error?: string; onPress: () => void }) {
  const palette = usePalette();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${label}: ${text || 'por escolher'}`}
      onPress={onPress}
      style={[styles.box, styles.opener, { backgroundColor: palette.bg, borderColor: error ? palette.error : palette.primary }]}>
      <Text size="title" tone={text ? 'text' : 'muted'} style={styles.fill}>{text || 'Escolher'}</Text>
      <Icon name={icon} color={palette.muted} />
    </Pressable>
  );
}

// ---------------------------------------------------------------------------
// Listas
// ---------------------------------------------------------------------------
function Choice({ field, value, onChange, error }: FieldProps) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Opener label={field.label} text={value} icon="ui-down" error={error} onPress={() => setOpen(true)} />
      {open ? <Options field={field} value={value} onChange={onChange} onClose={() => setOpen(false)} /> : null}
    </>
  );
}

function Options({ field, value, onChange, onClose }: FieldProps & { onClose: () => void }) {
  const palette = usePalette();
  const [search, setSearch] = useState('');
  const [chosen, setChosen] = useState(() => (field.multiple ? splitChoices(value) : [value].filter(Boolean)));
  const options = field.options ?? [];
  const shown = options.filter((option) => option.toLowerCase().includes(search.trim().toLowerCase()));
  const finish = (next: string) => {
    onClose();
    if (next !== value) onChange(next);
  };
  const press = (option: string) => {
    if (!field.multiple) return finish(option);
    setChosen(chosen.includes(option) ? chosen.filter((item) => item !== option) : [...chosen, option]);
  };
  return (
    <Sheet title={field.label} onClose={onClose}>
      {options.length >= SEARCH_FROM ? (
        <TextInput
          accessibilityLabel={`Pesquisar em ${field.label}`}
          placeholder="Pesquisar"
          placeholderTextColor={palette.muted}
          value={search}
          onChangeText={setSearch}
          autoCorrect={false}
          style={[styles.box, styles.input, { backgroundColor: palette.bg, borderColor: palette.primary, color: palette.text }]}
        />
      ) : null}
      <FlatList
        data={shown}
        keyExtractor={(option) => option}
        keyboardShouldPersistTaps="handled"
        style={styles.options}
        renderItem={({ item }) => {
          const selected = chosen.includes(item);
          return (
            <Pressable
              accessibilityRole={field.multiple ? 'checkbox' : 'button'}
              accessibilityLabel={item}
              accessibilityState={field.multiple ? { checked: selected } : { selected }}
              onPress={() => press(item)}
              style={[styles.option, { borderBottomColor: palette.line }, selected && { backgroundColor: palette.tint }]}>
              <Text size="title" bold={selected} style={styles.fill}>{item}</Text>
              {selected ? <Icon name="ui-check" color={palette.primary} /> : null}
            </Pressable>
          );
        }}
        ListEmptyComponent={
          <Text tone="muted">{search ? 'Nada encontrado.' : 'Sem opções. Preencha primeiro os outros campos.'}</Text>
        }
      />
      {field.multiple ? (
        <Button label="Concluir" onPress={() => finish(options.filter((option) => chosen.includes(option)).join(', '))} />
      ) : value ? (
        <Button plain label="Limpar" onPress={() => finish('')} />
      ) : null}
    </Sheet>
  );
}

// ---------------------------------------------------------------------------
// Datas
// ---------------------------------------------------------------------------
function DateChoice({ field, value, onChange, error, minDate }: FieldProps) {
  const [open, setOpen] = useState(false);
  const parts = dateParts(value);
  const text = parts ? `${value.slice(8)}/${value.slice(5, 7)}/${value.slice(0, 4)}, ${parts.weekday}` : value;
  const finish = (next: string) => {
    setOpen(false);
    if (next !== value) onChange(next);
  };
  return (
    <>
      <Opener label={field.label} text={text} icon="event" error={error} onPress={() => setOpen(true)} />
      {open ? (
        <Sheet title={field.label} onClose={() => setOpen(false)}>
          <Calendar value={parts ? value : ''} minDate={minDate} onPick={finish} />
          {value ? <Button plain label="Limpar" onPress={() => finish('')} /> : null}
        </Sheet>
      ) : null}
    </>
  );
}

// Abre no mês do valor, senão no mês de minDate (início), senão no mês de hoje. Dias antes de minDate não se escolhem.
function Calendar({ value, minDate = '', onPick }: { value: string; minDate?: string; onPick: (iso: string) => void }) {
  const palette = usePalette();
  const today = todayIso();
  const start = value || minDate || today;
  const [view, setView] = useState({ year: Number(start.slice(0, 4)), month: Number(start.slice(5, 7)) - 1 });
  const move = (months: number) => {
    const next = new Date(view.year, view.month + months, 1);
    setView({ year: next.getFullYear(), month: next.getMonth() });
  };
  const weeks = monthWeeks(view.year, view.month);
  const title = dateParts(weeks[1]?.[0])?.monthTitle ?? '';
  return (
    <View style={styles.calendar}>
      <View style={styles.moves}>
        <Pressable accessibilityRole="button" accessibilityLabel="Mês anterior" onPress={() => move(-1)} style={styles.arrow}>
          <Icon name="ui-prev" size={28} color={palette.primary} />
        </Pressable>
        <Text accessibilityRole="header" accessibilityLiveRegion="polite" size="title" bold style={[styles.fill, styles.center]}>{title}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel="Mês seguinte" onPress={() => move(1)} style={styles.arrow}>
          <Icon name="ui-next" size={28} color={palette.primary} />
        </Pressable>
      </View>
      <View style={styles.week}>
        {['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'].map((name) => (
          <Text key={name} size="small" tone="muted" maxFontSizeMultiplier={1.2} style={styles.dayName}>{name}</Text>
        ))}
      </View>
      {weeks.map((week) => (
        <View key={week.find(Boolean)} style={styles.week}>
          {week.map((iso, index) => {
            if (!iso) return <View key={`vazio-${index}`} style={styles.day} />;
            const day = dateParts(iso)?.day;
            const selected = iso === value;
            const early = Boolean(minDate) && iso < minDate;
            return (
              <Pressable
                key={iso}
                accessibilityRole="button"
                accessibilityLabel={`${day} de ${title}`}
                accessibilityState={{ selected, disabled: early }}
                disabled={early}
                onPress={() => onPick(iso)}
                style={[
                  styles.day,
                  iso === today && { backgroundColor: palette.tint },
                  selected && { backgroundColor: palette.primary },
                  early && { opacity: 0.35 },
                ]}>
                <Text bold={selected || iso === today} maxFontSizeMultiplier={1.3} tone={selected ? 'onPrimary' : 'text'}>
                  {day}
                </Text>
              </Pressable>
            );
          })}
        </View>
      ))}
      <View style={styles.years}>
        <Chip label="Ano anterior" selected={false} onPress={() => move(-12)} />
        <Chip label="Ano seguinte" selected={false} onPress={() => move(12)} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  center: { textAlign: 'center' },
  field: { gap: 6 },
  box: { minHeight: 54, borderWidth: 1, borderRadius: 16, paddingHorizontal: 16 },
  input: { fontSize: 17 },
  long: { minHeight: 120, paddingVertical: 12, textAlignVertical: 'top' },
  opener: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 10 },
  flag: { flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: 48 },
  options: { flexGrow: 0, flexShrink: 1 },
  option: {
    flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 52, paddingHorizontal: 10, paddingVertical: 10,
    borderBottomWidth: StyleSheet.hairlineWidth, borderRadius: 8,
  },
  calendar: { gap: 6 },
  moves: { flexDirection: 'row', alignItems: 'center' },
  arrow: { width: 48, height: 48, alignItems: 'center', justifyContent: 'center' },
  years: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, marginTop: 6 },
  week: { flexDirection: 'row' },
  dayName: { flex: 1, textAlign: 'center' },
  day: { flex: 1, minHeight: 44, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
});

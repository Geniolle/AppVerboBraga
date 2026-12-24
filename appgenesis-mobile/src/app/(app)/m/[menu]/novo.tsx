import { useLocalSearchParams } from 'expo-router';

import { RecordFormScreen } from '@/RecordForm';

export default function NewRecord() {
  const { menu, tab } = useLocalSearchParams<{ menu: string; tab?: string }>();
  return <RecordFormScreen menu={menu} tab={tab} />;
}

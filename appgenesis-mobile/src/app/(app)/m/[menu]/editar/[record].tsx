import { useLocalSearchParams } from 'expo-router';

import { RecordFormScreen } from '@/RecordForm';

export default function EditRecord() {
  const { menu, record } = useLocalSearchParams<{ menu: string; record: string }>();
  return <RecordFormScreen menu={menu} id={record} />;
}

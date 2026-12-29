// Aviso das campanhas da livraria, ao abrir o Início. Regras: docs/specs/livraria-campanhas-v1.md
import { ScrollView, StyleSheet, View } from 'react-native';

import type { Campaign } from '@/api';
import { Button, Sheet, Text } from '@/ui';

export function CampaignsNotice({ campaigns, onClose }: { campaigns: Campaign[]; onClose: () => void }) {
  return (
    <Sheet title={campaigns.length === 1 ? 'Campanha na livraria' : 'Campanhas na livraria'} onClose={onClose}>
      <ScrollView style={styles.list} contentContainerStyle={styles.content}>
        {campaigns.map((campaign) => (
          <View key={campaign.id} style={styles.campaign}>
            <Text size="title" bold>{campaign.title}</Text>
            {campaign.offer ? <Text size="heading" bold tone="primary">{campaign.offer}</Text> : null}
            {campaign.message ? <Text>{campaign.message}</Text> : null}
            <Text size="small" tone="muted">{campaign.until}</Text>
          </View>
        ))}
      </ScrollView>
      <Button label="Fechar" onPress={onClose} />
    </Sheet>
  );
}

const styles = StyleSheet.create({
  list: { flexGrow: 0, maxHeight: 360 },
  content: { gap: 20 },
  campaign: { gap: 6 },
});

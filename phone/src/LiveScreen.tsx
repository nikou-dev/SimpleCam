import { StyleSheet, Text, View } from 'react-native';

import { PhoneStreamView } from '../modules/phone-stream';
import { Button } from './Button';
import { good, useColors, waiting } from './theme';
import { useInsets } from './useInsets';

type Props = { pc: string; connected: boolean; onDisconnect: () => void };

export function LiveScreen({ pc, connected, onDisconnect }: Props) {
  const colors = useColors();
  const insets = useInsets();
  return (
    <View style={styles.fill}>
      <PhoneStreamView style={[styles.fill, { marginTop: insets.top }]} />
      <View style={[styles.bar, { backgroundColor: colors.back, paddingBottom: insets.bottom + 14 }]}>
        <View style={styles.status} accessibilityLiveRegion="polite">
          <View style={[styles.dot, { backgroundColor: connected ? good : waiting }]} />
          <Text numberOfLines={1} style={[styles.text, { color: colors.text }]}>
            {connected ? `Connected to ${pc}` : 'Lost the PC, reconnecting…'}
          </Text>
        </View>
        <Button title="Disconnect" onPress={onDisconnect} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: '#000' },
  bar: { flexDirection: 'row', alignItems: 'center', gap: 16, paddingTop: 14, paddingHorizontal: 20 },
  status: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 10 },
  dot: { width: 10, height: 10, borderRadius: 5 },
  text: { flexShrink: 1, fontSize: 15, fontWeight: '500' },
});

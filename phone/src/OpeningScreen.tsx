import { ActivityIndicator, Image, StyleSheet, Text, View } from 'react-native';

import { Button } from './Button';
import { useColors } from './theme';
import { useInsets } from './useInsets';

type Props = { pc: string; onCancel: () => void };

/** While the app tries the PC from last time. */
export function OpeningScreen({ pc, onCancel }: Props) {
  const colors = useColors();
  const insets = useInsets();
  return (
    <View style={[styles.fill, { backgroundColor: colors.back, paddingTop: insets.top }]}>
      <View style={styles.middle}>
        <Image source={require('../assets/logo.png')} style={styles.logo} />
        <Text style={[styles.text, { color: colors.text }]}>Connecting to {pc}</Text>
        <ActivityIndicator color={colors.faint} />
      </View>
      <View style={{ paddingBottom: insets.bottom + 24 }}>
        <Button title="Connect another way" onPress={onCancel} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, paddingHorizontal: 24 },
  middle: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 20 },
  logo: { width: 84, height: 84 },
  text: { fontSize: 18, fontWeight: '600', textAlign: 'center' },
});

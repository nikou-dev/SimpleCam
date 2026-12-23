import { Pressable, StyleSheet, Text } from 'react-native';

import { useColors } from './theme';

type Props = { title: string; onPress: () => void; main?: boolean; disabled?: boolean };

export function Button({ title, onPress, main = false, disabled = false }: Props) {
  const colors = useColors();
  const [normal, pressed] = main
    ? [colors.button, colors.buttonPressed]
    : [colors.second, colors.secondPressed];
  return (
    <Pressable
      accessibilityRole="button"
      disabled={disabled}
      onPress={onPress}
      style={(state) => [
        styles.button,
        { backgroundColor: state.pressed ? pressed : normal, opacity: disabled ? 0.5 : 1 },
      ]}>
      <Text style={[styles.text, { color: main ? colors.buttonText : colors.text }]}>{title}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: { minHeight: 50, borderRadius: 10, paddingHorizontal: 20, alignItems: 'center', justifyContent: 'center' },
  text: { fontSize: 16, fontWeight: '600' },
});

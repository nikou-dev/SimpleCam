import { useState } from 'react';
import { Image, KeyboardAvoidingView, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { Button } from './Button';
import { fromFields, PORT, type Target } from './target';
import { useColors } from './theme';
import { useInsets } from './useInsets';

type Props = {
  last: Target | null;
  busy: boolean;
  problem: string;
  onScan: () => void;
  onConnect: (target: Target) => void;
  onCancel: () => void;
};

export function ConnectScreen({ last, busy, problem, onScan, onConnect, onCancel }: Props) {
  const colors = useColors();
  const insets = useInsets();
  const [address, setAddress] = useState(last?.hosts[0] ?? '');
  const [port, setPort] = useState(String(last?.port ?? PORT));
  const [code, setCode] = useState(last?.code ?? '');
  const [mistake, setMistake] = useState('');

  const connect = () => {
    const target = fromFields(address, port, code);
    if (typeof target === 'string') {
      setMistake(target);
      return;
    }
    setMistake('');
    onConnect(target);
  };
  const scan = () => {
    setMistake('');
    onScan();
  };

  const field = [styles.field, { backgroundColor: colors.field, borderColor: colors.edge, color: colors.text }];
  const label = [styles.label, { color: colors.faint }];
  const message = mistake || problem;

  return (
    <KeyboardAvoidingView behavior="padding" style={[styles.fill, { backgroundColor: colors.back }]}>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[
          styles.content,
          { paddingTop: insets.top + 24, paddingBottom: insets.bottom + 24 },
        ]}>
        <Image source={require('../assets/logo.png')} style={styles.logo} />
        <Text style={[styles.title, { color: colors.text }]}>Connect to your PC</Text>
        <Text style={[styles.hint, { color: colors.faint }]}>
          Open SimpleCam on the PC. Both have to be on the same Wi-Fi.
        </Text>

        <View style={styles.main}>
          <Button main title="Scan QR code" onPress={scan} disabled={busy} />
        </View>

        <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.edge }]}>
          <Text style={[styles.heading, { color: colors.text }]}>Manual connection</Text>
          <View style={styles.row}>
            <View style={styles.wide}>
              <Text style={label}>Address</Text>
              <TextInput
                style={field}
                value={address}
                onChangeText={setAddress}
                editable={!busy}
                placeholder="192.168.1.20"
                placeholderTextColor={colors.faint}
                accessibilityLabel="Address"
                autoCapitalize="none"
                autoCorrect={false}
                inputMode="url"
              />
            </View>
            <View style={styles.narrow}>
              <Text style={label}>Port</Text>
              <TextInput
                style={field}
                value={port}
                onChangeText={setPort}
                editable={!busy}
                accessibilityLabel="Port"
                inputMode="numeric"
                maxLength={5}
              />
            </View>
          </View>
          <View>
            <Text style={label}>Code</Text>
            <TextInput
              style={field}
              value={code}
              onChangeText={setCode}
              editable={!busy}
              placeholder="123 456"
              placeholderTextColor={colors.faint}
              accessibilityLabel="Code"
              inputMode="numeric"
              maxLength={7}
              onSubmitEditing={connect}
            />
          </View>
          {busy ? (
            <Button title="Connecting… Tap to cancel" onPress={onCancel} />
          ) : (
            <Button title="Connect" onPress={connect} />
          )}
        </View>

        <Text accessibilityLiveRegion="polite" style={[styles.problem, { color: colors.problem }]}>
          {message}
        </Text>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { flexGrow: 1, justifyContent: 'center', paddingHorizontal: 24 },
  logo: { width: 84, height: 84, alignSelf: 'center' },
  title: { fontSize: 26, fontWeight: '700', textAlign: 'center', marginTop: 18 },
  hint: { fontSize: 15, lineHeight: 21, textAlign: 'center', marginTop: 8 },
  main: { marginTop: 28 },
  card: { marginTop: 18, borderWidth: 1, borderRadius: 12, padding: 16, gap: 14 },
  heading: { fontSize: 15, fontWeight: '600' },
  row: { flexDirection: 'row', gap: 12 },
  wide: { flex: 1 },
  narrow: { width: 88 },
  label: { fontSize: 13, marginBottom: 6 },
  field: { height: 48, borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, fontSize: 16 },
  problem: { minHeight: 42, marginTop: 14, fontSize: 14, lineHeight: 20, textAlign: 'center' },
});

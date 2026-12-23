import { CameraView } from 'expo-camera';
import { useRef, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { Button } from './Button';
import { fromQr, type Target } from './target';
import { useInsets } from './useInsets';

type Props = { onFound: (target: Target) => void; onCancel: () => void };

export function ScanScreen({ onFound, onCancel }: Props) {
  const insets = useInsets();
  const [wrong, setWrong] = useState(false);
  const done = useRef(false); // the scanner reports the same code many times

  const scanned = (text: string) => {
    if (done.current) return;
    const target = fromQr(text);
    if (!target) {
      setWrong(true);
      return;
    }
    done.current = true;
    onFound(target);
  };

  return (
    <View style={styles.fill}>
      <CameraView
        style={StyleSheet.absoluteFill}
        facing="back"
        barcodeScannerSettings={{ barcodeTypes: ['qr'] }}
        onBarcodeScanned={({ data }) => scanned(data)}
      />
      <View style={styles.middle} pointerEvents="none">
        <View style={styles.frame} />
        <Text style={styles.text}>
          {wrong ? 'That is another QR code. Scan the one in SimpleCam on the PC.' : 'Scan the QR code on the PC'}
        </Text>
      </View>
      <View style={[styles.bottom, { paddingBottom: insets.bottom + 24 }]}>
        <Button title="Cancel" onPress={onCancel} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, backgroundColor: '#000' },
  middle: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24 },
  frame: { width: 240, height: 240, borderWidth: 4, borderColor: '#ffc21a', borderRadius: 24 },
  text: {
    marginTop: 24,
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 20,
    overflow: 'hidden',
    backgroundColor: '#14141ad7',
    color: '#fff',
    fontSize: 15,
    textAlign: 'center',
  },
  bottom: { paddingHorizontal: 24 },
});

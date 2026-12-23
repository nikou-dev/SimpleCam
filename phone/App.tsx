import { useCameraPermissions } from 'expo-camera';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useRef, useState } from 'react';
import { AppState, BackHandler, Linking } from 'react-native';

import PhoneStream, { type CloseReason, type Status } from './modules/phone-stream';
import { ConnectScreen } from './src/ConnectScreen';
import { LiveScreen } from './src/LiveScreen';
import { OpeningScreen } from './src/OpeningScreen';
import { ScanScreen } from './src/ScanScreen';
import { load, save, type Target } from './src/target';

const PROBLEMS: Record<CloseReason, string> = {
  user: '',
  pc: 'The PC disconnected.',
  unreachable:
    "Can't reach the PC. Check that SimpleCam is open there, that both are on the same Wi-Fi, " +
    'and that Windows Firewall lets it through.',
  code: 'The code is wrong. Scan the QR code again, or type in the code that the PC shows now.',
  version: 'The PC app and this app are different versions. Update both.',
  wait: 'Too many wrong codes. Wait half a minute and try again.',
};

const AWAY = 10_000; // ms in the background after which coming back counts as opening the app again

export default function App() {
  const [permission, askPermission] = useCameraPermissions();
  const [scanning, setScanning] = useState(false);
  const [status, setStatus] = useState<Status>({ state: 'closed', reason: 'user' });
  const [pc, setPc] = useState('');
  const [problem, setProblem] = useState('');
  const [known, setKnown] = useState(() => load(PhoneStream.load()));
  const [opening, setOpening] = useState(known !== null); // trying the PC from last time by itself
  const trying = useRef<Target | null>(null);
  const left = useRef(0); // when the app went to the background

  const connect = (target: Target) => {
    trying.current = target;
    setScanning(false);
    setStatus({ state: 'connecting' });
    PhoneStream.connect(target.hosts, target.port, target.code);
  };

  /** When the app opens: straight to the PC from last time, without a word if that doesn't work. */
  const open = () => {
    const last = load(PhoneStream.load());
    if (!last || !permission?.granted) {
      setOpening(false);
      return;
    }
    setProblem('');
    setKnown(last);
    setOpening(true);
    connect(last);
  };

  useEffect(() => {
    const listener = PhoneStream.addListener('onStatus', (next) => {
      setStatus(next);
      if (next.state === 'connected') {
        setPc(next.pc);
        setOpening(false);
        if (trying.current) {
          const works = { ...trying.current, pc: next.pc };
          setKnown(works);
          PhoneStream.save(save(works));
        }
      } else if (next.state === 'closed') {
        setOpening(false);
        const failed = next.reason === 'unreachable' || next.reason === 'code';
        if (opening && failed) {
          setKnown(null); // don't fill in what doesn't work now
          if (next.reason === 'code') PhoneStream.save(''); // and never will again
        } else {
          setProblem(PROBLEMS[next.reason] ?? PROBLEMS.unreachable);
        }
      }
    });
    return () => listener.remove();
  }, [opening]);

  // Once, as soon as it is known whether the camera is allowed.
  const ready = permission !== null;
  useEffect(() => {
    if (ready) open();
  }, [ready]);

  useEffect(() => {
    const listener = AppState.addEventListener('change', (state) => {
      if (state === 'background') left.current = Date.now();
      if (state !== 'active' || !left.current) return;
      const long = Date.now() - left.current > AWAY;
      left.current = 0;
      if (long && status.state === 'closed' && !scanning) open();
    });
    return () => listener.remove();
  });

  const live = status.state === 'connected' || status.state === 'reconnecting';

  // The back button closes what is open before it leaves the app.
  useEffect(() => {
    const listener = BackHandler.addEventListener('hardwareBackPress', () => {
      if (scanning) setScanning(false);
      else if (status.state !== 'closed') PhoneStream.disconnect();
      else return false;
      return true;
    });
    return () => listener.remove();
  }, [scanning, status.state]);

  const withCamera = async (action: () => void) => {
    setProblem('');
    const answer = permission?.granted ? permission : await askPermission();
    if (answer.granted) {
      action();
    } else {
      setProblem('SimpleCam needs the camera. Allow it in the settings of the app.');
      if (!answer.canAskAgain) Linking.openSettings();
    }
  };

  return (
    <>
      <StatusBar style={live || scanning ? 'light' : 'auto'} />
      {live ? (
        <LiveScreen pc={pc} connected={status.state === 'connected'} onDisconnect={() => PhoneStream.disconnect()} />
      ) : scanning ? (
        <ScanScreen onFound={connect} onCancel={() => setScanning(false)} />
      ) : opening ? (
        <OpeningScreen pc={known?.pc ?? 'your PC'} onCancel={() => PhoneStream.disconnect()} />
      ) : (
        <ConnectScreen
          last={known}
          busy={status.state === 'connecting'}
          problem={problem}
          onScan={() => withCamera(() => setScanning(true))}
          onConnect={(target) => withCamera(() => connect(target))}
          onCancel={() => PhoneStream.disconnect()}
        />
      )}
    </>
  );
}

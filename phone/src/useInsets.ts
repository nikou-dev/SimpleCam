import { useEffect, useState } from 'react';
import { useWindowDimensions } from 'react-native';

import PhoneStream from '../modules/phone-stream';

/** The space that the status bar and the navigation bar take, because the app draws behind them. */
export function useInsets() {
  const { width, height } = useWindowDimensions();
  const [insets, setInsets] = useState(() => PhoneStream.insets());
  useEffect(() => setInsets(PhoneStream.insets()), [width, height]);
  return insets;
}

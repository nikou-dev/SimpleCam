import { NativeModule, requireNativeModule, requireNativeView } from 'expo';
import type { ViewProps } from 'react-native';

/** Why there is no connection anymore. "code", "version" and "wait" come from the PC. */
export type CloseReason = 'user' | 'pc' | 'unreachable' | 'code' | 'version' | 'wait';

export type Status =
  | { state: 'connecting' }
  | { state: 'connected'; pc: string }
  | { state: 'reconnecting' }
  | { state: 'closed'; reason: CloseReason };

declare class PhoneStreamModule extends NativeModule<{ onStatus: (status: Status) => void }> {
  connect(hosts: string[], port: number, code: string): void;
  disconnect(): void;
  /** The space that the bars of Android take at the top and the bottom. */
  insets(): { top: number; bottom: number };
  /** One small text that is kept between starts of the app. */
  load(): string;
  save(text: string): void;
}

export default requireNativeModule<PhoneStreamModule>('PhoneStream');

/** Shows the camera. The video goes to the PC only while this is on the screen. */
export const PhoneStreamView = requireNativeView<ViewProps>('PhoneStream');

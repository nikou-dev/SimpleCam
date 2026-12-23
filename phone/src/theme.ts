import { useColorScheme } from 'react-native';

// The same colors as the PC app.
const dark = {
  back: '#1e1e1e',
  card: '#28282f',
  edge: '#36363f',
  field: '#1b1b20',
  text: '#ffffff',
  faint: '#9a9aa6',
  button: '#ffffff',
  buttonPressed: '#dcdce6',
  buttonText: '#17171d',
  second: '#34343f',
  secondPressed: '#454552',
  problem: '#ffd54a',
};

const light: typeof dark = {
  back: '#f3f3f3',
  card: '#ffffff',
  edge: '#dfdfe6',
  field: '#f1f1f5',
  text: '#1a1a1a',
  faint: '#666672',
  button: '#2c2c36',
  buttonPressed: '#474754',
  buttonText: '#ffffff',
  second: '#e2e2e9',
  secondPressed: '#c6c6d0',
  problem: '#9a5b00',
};

export type Colors = typeof dark;

export const good = '#4fd1b5';
export const waiting = '#ffc21a';

export function useColors(): Colors {
  return useColorScheme() === 'light' ? light : dark;
}

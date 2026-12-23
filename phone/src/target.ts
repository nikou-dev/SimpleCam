/** Where the PC is, and the code that it wants. */
export type Target = { hosts: string[]; port: number; code: string };

export const PORT = 4765;

const HOST = /^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/i;

function port(text: string): number | null {
  const value = /^\d{1,5}$/.test(text) ? Number(text) : 0;
  return value >= 1 && value <= 65535 ? value : null;
}

/** simplecam://connect?hosts=192.168.1.20,10.0.0.5&port=4765&code=123456 */
export function fromQr(text: string): Target | null {
  const [start, query] = text.trim().split('?');
  if (start !== 'simplecam://connect' || !query) return null;
  const values: Record<string, string> = {};
  for (const part of query.split('&')) {
    const [name, value = ''] = part.split('=');
    values[name] = value;
  }
  const hosts = (values.hosts ?? '').split(',').filter((host) => HOST.test(host));
  const number = port(values.port ?? '');
  const code = values.code ?? '';
  return hosts.length && number && /^\d{6}$/.test(code) ? { hosts, port: number, code } : null;
}

/** What was typed in, or what is wrong with it. */
export function fromFields(address: string, portText: string, codeText: string): Target | string {
  // The whole address with the port may be typed in the first field.
  const [host, own] = address.trim().split(':');
  if (!HOST.test(host)) return 'Type the address that the PC app shows, like 192.168.1.20.';
  const number = port((own ?? portText).trim());
  if (!number) return 'The port is a number, like 4765.';
  const code = codeText.replace(/\s/g, '');
  if (!/^\d{6}$/.test(code)) return 'The code has 6 digits. The PC app shows it below the address.';
  return { hosts: [host], port: number, code };
}

/** The PC that worked last time. */
export type Known = Target & { pc: string };

export function save(known: Known): string {
  return JSON.stringify(known);
}

export function load(text: string): Known | null {
  try {
    const { hosts, port: number, code, pc } = JSON.parse(text);
    return Array.isArray(hosts) && typeof hosts[0] === 'string' && typeof number === 'number' && typeof code === 'string'
      ? { hosts, port: number, code, pc: typeof pc === 'string' ? pc : 'your PC' }
      : null;
  } catch {
    return null;
  }
}

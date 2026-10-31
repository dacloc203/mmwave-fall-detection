export type NetworkType = 'wifi' | 'sim';

export function parseNetwork(value: string): NetworkType | null {
  const normalized = value.trim().toLowerCase();
  if (['wifi', 'wi-fi', 'wlan'].includes(normalized)) return 'wifi';
  if (['sim', '4g', 'sim 4g', 'lte', 'cellular'].includes(normalized)) return 'sim';
  return null;
}

export function networkLabel(value: string): string {
  const type = parseNetwork(value);
  return type === 'wifi' ? 'Wi-Fi' : type === 'sim' ? 'SIM 4G' : value;
}

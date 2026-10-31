import AsyncStorage from '@react-native-async-storage/async-storage';

export interface AppSettings {
  notificationsEnabled: boolean;
  theme: 'light' | 'dark';
}
export const defaultSettings: AppSettings = { notificationsEnabled: true, theme: 'light' };
const KEY = '@radar/settings/v1';
let pending: Promise<unknown> = Promise.resolve();

function enqueue<T>(operation: () => Promise<T>): Promise<T> {
  const result = pending.then(operation);
  pending = result.catch(() => undefined);
  return result;
}
async function read(): Promise<AppSettings> {
  const raw = await AsyncStorage.getItem(KEY);
  if (!raw) return { ...defaultSettings };
  const value = JSON.parse(raw);
  return {
    notificationsEnabled: typeof value?.notificationsEnabled === 'boolean' ? value.notificationsEnabled : true,
    theme: value?.theme === 'dark' ? 'dark' : 'light',
  };
}
export const readAppSettings = () => enqueue(read);
export const saveAppSettings = (patch: Partial<AppSettings>) => enqueue(async () => {
  let current: AppSettings;
  try { current = await read(); }
  catch (error) {
    if (!(error instanceof SyntaxError)) throw error;
    // An explicit user edit can repair a damaged JSON entry. Do not silently
    // turn notifications on when the previous saved consent is unreadable.
    current = { ...defaultSettings, notificationsEnabled: false };
  }
  const next = { ...current, ...patch };
  await AsyncStorage.setItem(KEY, JSON.stringify(next));
  return next;
});

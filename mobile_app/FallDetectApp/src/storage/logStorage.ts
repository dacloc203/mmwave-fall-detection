import AsyncStorage from '@react-native-async-storage/async-storage';
import type { LogItem } from '../store/systemSlice';

const PREFIX = '@radar/log/v1/';
// Serialize operations in this JS runtime. Each event also has its own key so a
// background event never replaces a complete foreground history snapshot.
let pending: Promise<unknown> = Promise.resolve();
let latest: Promise<unknown> = pending;
function enqueue<T>(operation: () => Promise<T>): Promise<T> {
  const result = pending.then(operation);
  latest = result;
  pending = result.catch(() => undefined);
  return result;
}
export const flushLogWrites = () => latest;
export const saveLog = (log: LogItem) => enqueue(() =>
  AsyncStorage.setItem(PREFIX + encodeURIComponent(log.id), JSON.stringify(log)),
);
export const removeLogs = (ids: string[]) => enqueue(() =>
  AsyncStorage.multiRemove(ids.map(id => PREFIX + encodeURIComponent(id))),
);
export const clearSavedLogs = () => enqueue(async () => {
  const keys = (await AsyncStorage.getAllKeys()).filter(key => key.startsWith(PREFIX));
  await AsyncStorage.multiRemove(keys);
});
export const readLogs = () => enqueue(async (): Promise<LogItem[]> => {
  const keys = (await AsyncStorage.getAllKeys()).filter(key => key.startsWith(PREFIX));
  const entries = await AsyncStorage.multiGet(keys);
  return entries.flatMap(([, value]) => {
    try {
      const item = JSON.parse(value ?? 'null');
      if (item && typeof item.id === 'string' && typeof item.message === 'string' &&
          typeof item.time === 'string' && Number.isFinite(item.createdAt) &&
          ['info', 'warning', 'danger'].includes(item.type)) {
        return [item as LogItem];
      }
    } catch { /* A damaged entry must not prevent loading the rest. */ }
    return [];
  });
});

import AsyncStorage from '@react-native-async-storage/async-storage';
import type { LogItem } from '../store/systemSlice';

const PREFIX = '@radar/log/v1/';
const DELETED = '@radar/deleted/v1/';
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
export const saveLog = (log: LogItem) => enqueue(async () => {
  if (await AsyncStorage.getItem(DELETED + encodeURIComponent(log.id))) return false;
  await AsyncStorage.setItem(PREFIX + encodeURIComponent(log.id), JSON.stringify(log));
  return true;
});
export const removeLogs = (ids: string[]) => enqueue(async () => {
  // Persist tombstones before deleting data; a crash cannot resurrect the log.
  for (const id of ids) await AsyncStorage.setItem(DELETED + encodeURIComponent(id), '1');
  await AsyncStorage.multiRemove(ids.map(id => PREFIX + encodeURIComponent(id)));
});
export const clearSavedLogs = (ids: string[] = []) => enqueue(async () => {
  const keys = (await AsyncStorage.getAllKeys()).filter(key => key.startsWith(PREFIX));
  const encodedIds = new Set([...keys.map(key => key.slice(PREFIX.length)), ...ids.map(id => encodeURIComponent(id))]);
  for (const id of encodedIds) await AsyncStorage.setItem(DELETED + id, '1');
  await AsyncStorage.multiRemove(keys);
});
// Used by API/FCM/MQTT ingestion: persist first, then merge only non-deleted logs.
export const mergeSavedLogs = (logs: LogItem[]) => enqueue(async () => {
  const accepted: LogItem[] = [];
  for (const log of logs) {
    const id = encodeURIComponent(log.id);
    if (await AsyncStorage.getItem(DELETED + id)) continue;
    await AsyncStorage.setItem(PREFIX + id, JSON.stringify(log));
    accepted.push(log);
  }
  return accepted;
});
export const readHistoryCursor = (scope: string) => enqueue(() =>
  AsyncStorage.getItem('@radar/cursor/v1/' + encodeURIComponent(scope)),
);
export const writeHistoryCursor = (scope: string, cursor: string) => enqueue(() =>
  AsyncStorage.setItem('@radar/cursor/v1/' + encodeURIComponent(scope), cursor),
);
export const readLogs = () => enqueue(async (): Promise<LogItem[]> => {
  const all = await AsyncStorage.getAllKeys();
  const deleted = new Set(all.filter(key => key.startsWith(DELETED)).map(key => key.slice(DELETED.length)));
  const keys = all.filter(key => key.startsWith(PREFIX) && !deleted.has(key.slice(PREFIX.length)));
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

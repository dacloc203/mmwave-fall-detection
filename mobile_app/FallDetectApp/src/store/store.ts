import { configureStore, Middleware } from '@reduxjs/toolkit';
import systemReducer, {
  addLog, clearLogs, deleteLogs, restoreLogs, upsertLogs, setHistoryError,
} from './systemSlice';
import { clearSavedLogs, readLogs, removeLogs, saveLog, mergeSavedLogs } from '../storage/logStorage';
import settingsReducer, { applySettings, settingsStorageFailed } from './settingsSlice';
import { AppSettings, readAppSettings, saveAppSettings } from '../storage/settingsStorage';

const persistLogs: Middleware = api => next => action => {
  const clearingIds = clearLogs.match(action)
    ? (api.getState() as { system: { logs: { id: string }[] } }).system.logs.map(log => log.id) : [];
  const result = next(action);
  let write: Promise<unknown> | undefined;
  if (addLog.match(action)) write = saveLog(action.payload);
  if (deleteLogs.match(action)) write = removeLogs(action.payload);
  if (clearLogs.match(action)) write = clearSavedLogs(clearingIds);
  write?.catch(error => {
    api.dispatch(setHistoryError(true));
    console.warn('Không thể lưu nhật ký trên điện thoại:', error);
  });
  return result;
};
export const createAppStore = () => configureStore({
  reducer: { system: systemReducer, settings: settingsReducer },
  middleware: getDefaultMiddleware => getDefaultMiddleware().concat(persistLogs),
});
export const store = createAppStore();
export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;

export async function initializeAppSettings(target = store) {
  try {
    target.dispatch(applySettings(await readAppSettings()));
  } catch {
    target.dispatch(settingsStorageFailed());
  }
}

export async function updateAppSettings(patch: Partial<AppSettings>, target = store) {
  try {
    const settings = await saveAppSettings(patch);
    target.dispatch(applySettings(settings));
    return settings;
  } catch (error) {
    target.dispatch(settingsStorageFailed());
    throw error;
  }
}

const loading = new WeakMap<ReturnType<typeof createAppStore>, Promise<void>>();
export function initializeHistory(target = store, refresh = false): Promise<void> {
  const existing = loading.get(target);
  if (existing && !(refresh && target.getState().system.historyLoaded)) return existing;
  const operation = readLogs().then(logs => {
    target.dispatch(restoreLogs(logs));
  }).catch(error => {
    target.dispatch(setHistoryError(true));
    target.dispatch(restoreLogs([]));
    console.warn('Không thể đọc nhật ký trên điện thoại:', error);
    loading.delete(target);
  });
  loading.set(target, operation);
  return operation;
}

export async function ingestLogs(logs: import('./systemSlice').LogItem[], target = store) {
  await initializeHistory(target);
  const accepted = await mergeSavedLogs(logs);
  target.dispatch(upsertLogs(accepted));
}

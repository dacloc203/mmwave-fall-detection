import AsyncStorage from '@react-native-async-storage/async-storage';
import { createAppStore, initializeHistory, store } from '../src/store/store';
import { addLog, clearLogs, deleteLogs, setSystemPower } from '../src/store/systemSlice';
import { flushLogWrites, readLogs } from '../src/storage/logStorage';
import { recordBackgroundAlert } from '../src/services/backgroundAlerts';

const event = (id: string, createdAt = 1000) => ({
  id, createdAt, time: new Date(createdAt).toLocaleString('vi-VN'),
  message: id, type: 'info' as const,
});
beforeEach(async () => {
  store.dispatch(clearLogs());
  await flushLogWrites();
  jest.clearAllMocks();
});

test('restores logs in a new store but never restores a stale power state', async () => {
  const first = createAppStore();
  await initializeHistory(first);
  first.dispatch(setSystemPower(true));
  first.dispatch(addLog(event('power')));
  first.dispatch(addLog(event('fall', 2000)));
  await flushLogWrites();
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(restarted.getState().system.logs.map(log => log.id)).toEqual(['fall', 'power']);
  expect(restarted.getState().system.isSystemOn).toBeNull();
  expect(restarted.getState().system.radarConnected).toBeNull();
});

test('deletion and clearing survive a restart', async () => {
  const first = createAppStore();
  first.dispatch(addLog(event('a')));
  first.dispatch(addLog(event('b')));
  first.dispatch(deleteLogs(['a']));
  await flushLogWrites();
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(restarted.getState().system.logs.map(log => log.id)).toEqual(['b']);
  restarted.dispatch(clearLogs());
  await flushLogWrites();
  expect(await readLogs()).toEqual([]);
});

test('a late restore merges newly received events and concurrent writes preserve all events', async () => {
  const first = createAppStore();
  const loading = initializeHistory(first);
  for (let i = 0; i < 25; i++) first.dispatch(addLog(event(`event-${i}`, i)));
  await loading;
  await flushLogWrites();
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(first.getState().system.logs).toHaveLength(25);
  expect(restarted.getState().system.logs).toHaveLength(25);
});

test('background FCM events are durable and redelivery with the same ID is deduplicated', async () => {
  const message = { messageId: 'fcm-1', sentTime: 3000, data: { event_id: 'fall-1' } };
  await recordBackgroundAlert(message);
  await recordBackgroundAlert(message);
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(restarted.getState().system.logs).toEqual([
    expect.objectContaining({ id: 'event:fall-1', createdAt: 3000, type: 'danger' }),
  ]);
});

test('a corrupt entry does not prevent recovering other logs', async () => {
  await AsyncStorage.setItem('@radar/log/v1/bad', '{invalid json');
  const first = createAppStore();
  first.dispatch(addLog(event('good')));
  await flushLogWrites();
  expect((await readLogs()).map(log => log.id)).toEqual(['good']);
});

test('storage failure is surfaced to the UI and does not erase the in-memory log', async () => {
  const warning = jest.spyOn(console, 'warn').mockImplementation(() => {});
  jest.mocked(AsyncStorage.setItem).mockRejectedValueOnce(new Error('Disk full'));
  const first = createAppStore();
  first.dispatch(addLog(event('unsaved')));
  await expect(flushLogWrites()).rejects.toThrow('Disk full');
  expect(first.getState().system.historyError).toBe(true);
  expect(first.getState().system.logs).toHaveLength(1);
  warning.mockRestore();
});

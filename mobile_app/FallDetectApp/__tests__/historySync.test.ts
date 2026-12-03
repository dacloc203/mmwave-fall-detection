import AsyncStorage from '@react-native-async-storage/async-storage';
import { syncHistory } from '../src/services/historySync';
import { createAppStore } from '../src/store/store';
import { deleteLogs, clearLogs } from '../src/store/systemSlice';
import { flushLogWrites, readHistoryCursor, readLogs } from '../src/storage/logStorage';
import { recordBackgroundAlert } from '../src/services/backgroundAlerts';
import type { HistoryApiConfig } from '../src/config/historyApi';

const config: HistoryApiConfig = {
  baseUrl: 'https://history.example.test', deviceId: 'pi-01',
  getAccessToken: async () => 'test-session-token',
};
const scope = `${config.baseUrl}|${config.deviceId}`;
const power = (id = 'power-1') => ({
  event_id: id, device_id: 'pi-01', type: 'power_changed', power: true,
  occurred_at: '2026-10-28T01:00:00Z',
});
const response = (events: unknown[] = [power()], next_cursor = 'c1', has_more = false) => ({
  ok: true, status: 200,
  json: async () => ({ events, next_cursor, has_more }),
});
const originalFetch = globalThis.fetch;
let fetchMock: jest.Mock;
beforeEach(async () => {
  await flushLogWrites().catch(() => undefined);
  await AsyncStorage.clear();
  jest.clearAllMocks();
  fetchMock = jest.fn().mockResolvedValue(response());
  globalThis.fetch = fetchMock;
});
afterAll(() => { globalThis.fetch = originalFetch; });

test('disabled API never performs a request and missing auth does not send an anonymous request', async () => {
  const target = createAppStore();
  await syncHistory({ ...config, baseUrl: '', deviceId: '' }, target);
  expect(target.getState().system.serverSync).toBe('unconfigured');
  // A half-filled configuration is still unconfigured, not an API error.
  await syncHistory({ ...config, deviceId: '' }, target);
  expect(target.getState().system.serverSync).toBe('unconfigured');
  await syncHistory({ ...config, baseUrl: '' }, target);
  expect(target.getState().system.serverSync).toBe('unconfigured');
  await syncHistory({ ...config, getAccessToken: async () => null }, target);
  expect(target.getState().system.serverSync).toBe('auth-required');
  expect(fetchMock).not.toHaveBeenCalled();
});

test('rejects cleartext API configuration before requesting a token', async () => {
  const getAccessToken = jest.fn(config.getAccessToken);
  const target = createAppStore();
  await syncHistory({ ...config, baseUrl: 'http://history.example.test', getAccessToken }, target);
  expect(target.getState().system.serverSync).toBe('error');
  expect(getAccessToken).not.toHaveBeenCalled();
  expect(fetchMock).not.toHaveBeenCalled();
});

test('pages are durable, resume from cursor after restart and do not change current power', async () => {
  fetchMock.mockResolvedValueOnce(response([power()], 'c1', true))
    .mockResolvedValueOnce(response([power('power-2')], 'c2'));
  const first = createAppStore();
  await syncHistory(config, first);
  expect(first.getState().system.logs).toHaveLength(2);
  expect(first.getState().system.isSystemOn).toBeNull();
  expect(first.getState().system.hasFallen).toBe(false);
  expect(await readHistoryCursor(scope)).toBe('c2');
  expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer test-session-token');
  expect(fetchMock.mock.calls[1][0]).toContain('cursor=c1');
  fetchMock.mockResolvedValueOnce(response([], 'c2'));
  const restarted = createAppStore();
  await syncHistory(config, restarted);
  expect(fetchMock.mock.calls[2][0]).toContain('cursor=c2');
  expect(restarted.getState().system.logs).toHaveLength(2);
  expect(restarted.getState().system.serverSync).toBe('ready');
});

test.each([
  { ...power(), device_id: 'other-device' },
  { ...power(), occurred_at: 'invalid' },
  { ...power(), power: '1' },
])('rejects a malformed/foreign event without advancing cursor: %s', async event => {
  fetchMock.mockResolvedValueOnce(response([power('valid'), event]));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('error');
  expect(await readHistoryCursor(scope)).toBeNull();
  expect(await readLogs()).toEqual([]);
});

test('storage failure keeps cursor unchanged; retry is idempotent', async () => {
  jest.mocked(AsyncStorage.setItem).mockRejectedValueOnce(new Error('Disk full'));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(await readHistoryCursor(scope)).toBeNull();
  expect(target.getState().system.serverSync).toBe('error');
  await syncHistory(config, target);
  expect(target.getState().system.logs).toHaveLength(1);
  expect(await readHistoryCursor(scope)).toBe('c1');
});

test('an item hidden locally stays hidden when API replays it, including after restart', async () => {
  const target = createAppStore();
  await syncHistory(config, target);
  target.dispatch(deleteLogs(['event:power-1']));
  await flushLogWrites();
  fetchMock.mockResolvedValueOnce(response([power()], 'c2'));
  const restarted = createAppStore();
  await syncHistory(config, restarted);
  expect(restarted.getState().system.logs).toEqual([]);
  expect(await readLogs()).toEqual([]);
});

test('typed FCM and API deliveries of the same event create one record', async () => {
  const fall = { ...power('shared-fall'), type: 'fall' };
  await recordBackgroundAlert({ messageId: 'message-1', data: fall });
  fetchMock.mockResolvedValueOnce(response([fall]));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.logs).toHaveLength(1);
  expect(target.getState().system.logs[0].id).toBe('event:shared-fall');
});

test('API failure preserves local history and simultaneous retries share one request', async () => {
  const target = createAppStore();
  await syncHistory(config, target);
  let finish!: (value: unknown) => void;
  fetchMock.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
  const first = syncHistory(config, target);
  const second = syncHistory(config, target);
  expect(first).toBe(second);
  // Let auth/cursor operations finish before completing the HTTP request.
  while (!finish) await Promise.resolve();
  finish({ ok: false, status: 500 });
  await first;
  expect(target.getState().system.logs).toHaveLength(1);
  expect(target.getState().system.serverSync).toBe('error');
});

test('401 requests re-authentication without discarding data or cursor', async () => {
  fetchMock.mockResolvedValueOnce({ ok: false, status: 401 });
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('auth-required');
  expect(await readHistoryCursor(scope)).toBeNull();
});

test('cursor storage failure retries the same page without duplicating saved events', async () => {
  const originalWrite = jest.mocked(AsyncStorage.setItem).getMockImplementation()!;
  let fail = true;
  jest.mocked(AsyncStorage.setItem).mockImplementation((key, value) => {
    if (key.startsWith('@radar/cursor/') && fail) {
      fail = false;
      return Promise.reject(new Error('Cursor write failed'));
    }
    return originalWrite(key, value);
  });
  try {
    const target = createAppStore();
    await syncHistory(config, target);
    expect(await readHistoryCursor(scope)).toBeNull();
    expect(target.getState().system.logs).toHaveLength(1);
    await syncHistory(config, target);
    expect(target.getState().system.logs).toHaveLength(1);
    expect(await readHistoryCursor(scope)).toBe('c1');
  } finally {
    jest.mocked(AsyncStorage.setItem).mockImplementation(originalWrite);
  }
});

test('clearing local history does not resurrect server events on a full replay', async () => {
  const target = createAppStore();
  await syncHistory(config, target);
  target.dispatch(clearLogs());
  await flushLogWrites();
  // Simulate replay from the beginning without deleting local deletion markers.
  await AsyncStorage.removeItem('@radar/cursor/v1/' + encodeURIComponent(scope));
  const restarted = createAppStore();
  await syncHistory(config, restarted);
  expect(restarted.getState().system.logs).toEqual([]);
});

test('incomplete state FCM metadata is not silently saved as a fall', async () => {
  await expect(recordBackgroundAlert({ data: { type: 'power_changed', power: 'true' } })).rejects.toThrow();
  expect(await readLogs()).toEqual([]);
});

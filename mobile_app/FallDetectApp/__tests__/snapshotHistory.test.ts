import AsyncStorage from '@react-native-async-storage/async-storage';
import { syncHistory } from '../src/services/historySync';
import { createAppStore, initializeHistory } from '../src/store/store';
import { addLog, deleteLogs } from '../src/store/systemSlice';
import { flushLogWrites, readLogs } from '../src/storage/logStorage';
import { eventToLog, parseApiEvent, parseDeviceEvent } from '../src/services/events';
import { formatLogTime, visibleLogs } from '../src/services/logOrder';
import type { HistoryApiConfig } from '../src/config/historyApi';

const config: HistoryApiConfig = {
  baseUrl: 'https://history.example.test', deviceId: 'pi-01', format: 'snapshot',
  getAccessToken: async () => 'test-session-token',
};
// Reproduce actual EC2 rows: power=1 was incorrectly tagged SYSTEM_OFF.
const row = (id = 'log_15', payload = '1', timestamp = '2026-10-28T16:36:23Z') => ({
  id, topic: 'system/power', payload, event_type: 'SYSTEM_OFF', timestamp,
});
const response = (data: unknown[] = [row()], device_id = 'pi-01') => ({
  ok: true, status: 200,
  json: async () => ({ status: 'success', device_id, total_records: data.length, data }),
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

test('actual EC2 payload determines power and a re-sync corrects an already cached row immediately', async () => {
  const target = createAppStore();
  target.dispatch(addLog({
    id: 'event:log_15', createdAt: 1, time: 'stale display time',
    message: 'Hệ thống đã tắt', type: 'warning',
  }));
  await syncHistory(config, target);
  expect(fetchMock.mock.calls[0][0]).toBe('https://history.example.test/api/v1/logs?device_id=pi-01&limit=50');
  expect(target.getState().system.logs).toEqual([expect.objectContaining({
    id: 'event:log_15', source: 'server', message: 'Hệ thống đã khởi động',
    createdAt: Date.parse(row().timestamp), type: 'info',
  })]);
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(restarted.getState().system.logs).toEqual(target.getState().system.logs);
  expect(target.getState().system.isSystemOn).toBeNull();
});

test('shuffled pages and equal-second timestamps sort newest first with numeric DB sequence', async () => {
  const data = [row('log_2', '0', '2026-10-28T16:00:00Z'), row('log_9'), row('log_10'), row('log_16', '0', '2026-10-28T16:40:00Z')];
  fetchMock.mockResolvedValue(response(data));
  const target = createAppStore();
  await syncHistory(config, target);
  await syncHistory(config, target);
  expect(target.getState().system.logs.map(log => log.id)).toEqual([
    'event:log_16', 'event:log_10', 'event:log_9', 'event:log_2',
  ]);
  expect(target.getState().system.logs[0].message).toBe('Hệ thống đã tắt');
});

test('offset timestamps describe the same instant; timezone-less dates are rejected', () => {
  const utc = eventToLog(parseApiEvent(row(), 'pi-01'));
  const offset = eventToLog(parseApiEvent(row('log_15', '1', '2026-10-28T23:36:23+07:00'), 'pi-01'));
  expect(offset.createdAt).toBe(utc.createdAt);
  expect(offset.time).toBe(formatLogTime(utc.createdAt!));
  expect(() => parseApiEvent(row('log_15', '1', '2026-10-28T23:36:23'), 'pi-01')).toThrow();
});

test.each([
  [response([row()], 'other-device')],
  [response([row(), { ...row('log_16'), device_id: 'other-device' }])],
  [response([row(), { ...row('log_16'), payload: 'not-a-state' }])],
  [response([row(), { ...row('log_16'), topic: 'app/control/power' }])],
])('rejects wrong-device/malformed/command data before changing history', async reply => {
  fetchMock.mockResolvedValue(reply);
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('error');
  expect(await readLogs()).toEqual([]);
});

test('server view excludes uncorrelated phone logs without deleting them or merging real repeated power events', async () => {
  const target = createAppStore();
  target.dispatch(addLog({ id: 'old-random-phone-id', createdAt: Date.now(), time: 'old', message: 'Hệ thống đã khởi động', type: 'info' }));
  fetchMock.mockResolvedValue(response([row('log_15'), row('log_16')]));
  await syncHistory(config, target);
  expect(visibleLogs(target.getState().system.logs, true).map(log => log.id)).toEqual(['event:log_16', 'event:log_15']);
  expect(await readLogs()).toHaveLength(3);
  expect(visibleLogs(target.getState().system.logs, false)).toHaveLength(3);
});

test('deletions stay hidden across snapshot refresh and HTTP failures preserve cached history', async () => {
  const target = createAppStore();
  await syncHistory(config, target);
  fetchMock.mockResolvedValueOnce({ ok: false, status: 500 });
  await syncHistory(config, target);
  expect(target.getState().system.logs).toHaveLength(1);
  target.dispatch(deleteLogs(['event:log_15']));
  await flushLogWrites();
  await syncHistory(config, target);
  expect(target.getState().system.logs).toEqual([]);
  expect(await readLogs()).toEqual([]);
});

test('HTTP requires explicit compatibility opt-in; foreign redirects are rejected', async () => {
  const target = createAppStore();
  await syncHistory({ ...config, baseUrl: 'http://history.example.test', allowInsecureHttp: true }, target);
  expect(target.getState().system.serverSync).toBe('ready');
  fetchMock.mockResolvedValue({ ...response(), url: 'https://other.example.test/logs' });
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('error');
});

test('the MQTT/FCM structured contract remains supported independently of the API raw rows', () => {
  const power = parseDeviceEvent({
    event_id: 'original-power-event', device_id: 'pi-01', occurred_at: '2026-10-28T01:00:00Z',
    type: 'power_changed', power: false,
  }, 'pi-01');
  expect(eventToLog(power).message).toBe('Hệ thống đã tắt');
});

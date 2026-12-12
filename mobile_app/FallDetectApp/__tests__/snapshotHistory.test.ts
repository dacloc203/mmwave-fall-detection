import AsyncStorage from '@react-native-async-storage/async-storage';
import { syncHistory } from '../src/services/historySync';
import { createAppStore, initializeHistory } from '../src/store/store';
import { addLog, deleteLogs, setDeviceOnline, setRadarConnection, setSystemPower } from '../src/store/systemSlice';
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

test('an invalid MQTT test row does not block later valid falls or network history in the same snapshot', async () => {
  // Actual EC2 failure: log_26 published wifi to radar/fall_alert; log_27/28
  // correctly published 1. The bad row must not reject the complete snapshot.
  const data = [
    { id: 'log_28', topic: 'radar/fall_alert', payload: '1', event_type: 'FALL_DETECTED', timestamp: '2026-10-31T06:48:58Z' },
    { id: 'log_27', topic: 'radar/fall_alert', payload: '1', event_type: 'FALL_DETECTED', timestamp: '2026-10-31T06:48:37Z' },
    { id: 'log_26', topic: 'radar/fall_alert', payload: 'wifi', event_type: 'FALL_DETECTED', timestamp: '2026-10-31T06:48:32Z' },
    { id: 'log_25', topic: 'system/network', payload: 'wifi', event_type: 'NETWORK_SWITCH', timestamp: '2026-10-31T06:48:11Z' },
    { id: 'log_24', topic: 'system/network', payload: 'sim', event_type: 'NETWORK_SWITCH', timestamp: '2026-10-31T06:47:41Z' },
  ];
  fetchMock.mockResolvedValue(response(data));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('ready');
  expect(visibleLogs(target.getState().system.logs, true).map(log => log.id)).toEqual([
    'event:log_28', 'event:log_27', 'event:log_25', 'event:log_24',
  ]);
  expect(target.getState().system.logs.filter(log => log.type === 'danger')).toHaveLength(2);
  expect(target.getState().system.skippedHistoryRows).toBe(1);
  expect(target.getState().system.hasFallen).toBe(false); // Historical sync does not replay alarms.
  await syncHistory(config, target);
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(restarted.getState().system.logs).toEqual(target.getState().system.logs);
  expect(await readLogs()).toHaveLength(4);
});

test('actual EC2 payload determines power and a re-sync corrects an already cached row immediately', async () => {
  const target = createAppStore();
  target.dispatch(addLog({
    id: 'event:log_15', createdAt: 1, time: 'stale display time',
    message: 'Đã tạm dừng giám sát', type: 'warning',
  }));
  await syncHistory(config, target);
  expect(fetchMock.mock.calls[0][0]).toBe('https://history.example.test/api/v1/logs?device_id=pi-01&limit=50');
  expect(target.getState().system.logs).toEqual([expect.objectContaining({
    id: 'event:log_15', source: 'server', message: 'Đã bật chế độ giám sát',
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
  expect(target.getState().system.logs[0].message).toBe('Đã tạm dừng giám sát');
});

test('offset timestamps describe the same instant; timezone-less dates are rejected', () => {
  const utc = eventToLog(parseApiEvent(row(), 'pi-01'));
  const offset = eventToLog(parseApiEvent(row('log_15', '1', '2026-10-28T23:36:23+07:00'), 'pi-01'));
  expect(offset.createdAt).toBe(utc.createdAt);
  expect(offset.time).toBe(formatLogTime(utc.createdAt!));
  expect(() => parseApiEvent(row('log_15', '1', '2026-10-28T23:36:23'), 'pi-01')).toThrow();
});

test('rejects an envelope for another device before changing history', async () => {
  fetchMock.mockResolvedValue(response([row()], 'other-device'));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('error');
  expect(await readLogs()).toEqual([]);
});

test.each([
  { ...row('log_16'), device_id: 'other-device' },
  { ...row('log_16'), payload: 'not-a-state' },
  { ...row('log_16'), topic: 'app/control/power' },
  { ...row('log_16'), timestamp: 'invalid' },
  null,
])('skips a foreign/malformed/command row while keeping unrelated valid history: %s', async invalid => {
  fetchMock.mockResolvedValue(response([row(), invalid]));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('ready');
  expect(target.getState().system.skippedHistoryRows).toBe(1);
  expect(target.getState().system.logs.map(log => log.id)).toEqual(['event:log_15']);
  expect((await readLogs()).map(log => log.id)).toEqual(['event:log_15']);
});

test('an all-invalid snapshot is not reported as success and keeps the last successful timestamp', async () => {
  const target = createAppStore();
  await syncHistory(config, target);
  const successful = target.getState().system.lastServerSync;
  fetchMock.mockResolvedValue(response([{ ...row('log_26'), topic: 'radar/fall_alert', payload: 'wifi' }]));
  await syncHistory(config, target);
  expect(target.getState().system.serverSync).toBe('error');
  expect(target.getState().system.lastServerSync).toBe(successful);
  expect(target.getState().system.logs.map(log => log.id)).toEqual(['event:log_15']);
});

test('a corrected snapshot row is retried later instead of being permanently skipped', async () => {
  const target = createAppStore();
  fetchMock.mockResolvedValueOnce(response([row(), { ...row('log_26'), topic: 'radar/fall_alert', payload: 'wifi' }]));
  await syncHistory(config, target);
  fetchMock.mockResolvedValueOnce(response([row(), { ...row('log_26'), topic: 'radar/fall_alert', payload: '1' }]));
  await syncHistory(config, target);
  expect(target.getState().system.skippedHistoryRows).toBe(0);
  expect(target.getState().system.logs).toHaveLength(2);
  expect(target.getState().system.logs.find(log => log.id === 'event:log_26')?.type).toBe('danger');
});

test('server view excludes uncorrelated phone logs without deleting them or merging real repeated power events', async () => {
  const target = createAppStore();
  target.dispatch(addLog({ id: 'old-random-phone-id', createdAt: Date.now(), time: 'old', message: 'Đã bật chế độ giám sát', type: 'info' }));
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
  expect(eventToLog(power).message).toBe('Đã tạm dừng giám sát');
});

test('network confirmations from the server are imported even if the bridge label is wrong', async () => {
  fetchMock.mockResolvedValue(response([{
    ...row('log_20'), topic: 'system/network', payload: 'sim', event_type: 'UNKNOWN',
  }]));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(visibleLogs(target.getState().system.logs, true)).toEqual([expect.objectContaining({
    id: 'event:log_20', source: 'server', message: 'Thiết bị xác nhận mạng: SIM 4G',
  })]);
  expect(target.getState().system.networkType).toBeNull(); // History is not current hardware state.
});

test('old optimistic phone network logs are recovered as requests without rewriting their timestamps', () => {
  const old = {
    id: 'old-network', createdAt: 1234, time: 'old local time',
    message: 'Mất kết nối WiFi, chuyển sang SIM 4G', type: 'warning' as const,
  };
  expect(visibleLogs([old], true)).toEqual([expect.objectContaining({
    id: old.id, createdAt: 1234, kind: 'network_request', timeBasis: 'device',
    message: 'Yêu cầu chuyển mạng: SIM 4G (nhật ký cũ)',
  })]);
  expect(old.message).toBe('Mất kết nối WiFi, chuyển sang SIM 4G');
});

test('last sync uses the API clock even when the phone clock is slow; event time is never shifted', async () => {
  const serverTime = Date.parse('2026-10-31T05:38:01Z');
  const deviceClock = jest.spyOn(Date, 'now').mockReturnValue(serverTime - 51000);
  fetchMock.mockResolvedValue({
    ...response([row('log_19', '0', '2026-10-31T05:38:00Z')]),
    headers: { get: (name: string) => name === 'Date' ? 'Sat, 31 Oct 2026 05:38:01 GMT' : null },
  });
  try {
    const target = createAppStore();
    await syncHistory(config, target);
    expect(target.getState().system.lastServerSync).toBe(serverTime);
    expect(target.getState().system.lastServerSyncClock).toBe('server');
    expect(target.getState().system.serverClockSample?.offsetMs).toBeCloseTo(51000, -2);
    expect(target.getState().system.logs[0].createdAt).toBe(serverTime - 1000);
  } finally {
    deviceClock.mockRestore();
  }
});

test('confirmed shutdown and loss of connectivity are distinct logs, including after app restart', async () => {
  fetchMock.mockResolvedValue(response([
    { ...row('log_40', '0', '2026-10-31T07:00:00Z') },
    { ...row('log_41', 'offline', '2026-10-31T07:05:00Z'), topic: 'system/availability', event_type: 'DEVICE_OFFLINE' },
    { ...row('log_42', 'online', '2026-10-31T07:10:00Z'), topic: 'system/availability', event_type: 'DEVICE_ONLINE' },
  ]));
  const target = createAppStore();
  target.dispatch(setDeviceOnline(true));
  target.dispatch(setSystemPower(true));
  target.dispatch(setRadarConnection(true));
  await syncHistory(config, target);
  expect(target.getState().system.logs.map(log => log.message)).toEqual([
    'Thiết bị đã kết nối với máy chủ',
    'Thiết bị mất kết nối, chưa xác nhận được nguồn cấp',
    'Đã tạm dừng giám sát',
  ]);
  expect(target.getState().system.logs[1]).toMatchObject({ kind: 'availability_changed', type: 'warning', createdAt: Date.parse('2026-10-31T07:05:00Z') });
  expect(target.getState().system.deviceOnline).toBe(true);
  expect(target.getState().system.isSystemOn).toBe(true);
  expect(target.getState().system.radarConnected).toBe(true);
  expect(target.getState().system.hasFallen).toBe(false);
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(visibleLogs(restarted.getState().system.logs, true)).toEqual(target.getState().system.logs);
  await syncHistory(config, restarted);
  expect(restarted.getState().system.logs).toHaveLength(3);
});

test('unknown availability never becomes a power-off or a fall event', async () => {
  fetchMock.mockResolvedValue(response([row(), { ...row('log_41', 'no-power'), topic: 'system/availability' }]));
  const target = createAppStore();
  await syncHistory(config, target);
  expect(target.getState().system.logs).toHaveLength(1);
  expect(target.getState().system.skippedHistoryRows).toBe(1);
});

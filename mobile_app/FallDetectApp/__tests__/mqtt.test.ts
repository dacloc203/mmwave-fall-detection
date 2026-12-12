import Paho from 'paho-mqtt';
import { AppState } from 'react-native';
import notifee from '@notifee/react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { flushFallAlertOperations } from '../src/services/fallAlerts';
import { recordBackgroundAlert } from '../src/services/backgroundAlerts';
import { connectMQTT, disconnectMQTT, requestNetworkChange, NETWORK_CONFIRM_TIMEOUT_MS } from '../src/services/mqttService';
import { store } from '../src/store/store';
import { clearLogs, setFallAlert, completeHistorySync } from '../src/store/systemSlice';
import { flushLogWrites } from '../src/storage/logStorage';
import { historyApiConfig } from '../src/config/historyApi';
import * as historySync from '../src/services/historySync';
import { visibleLogs } from '../src/services/logOrder';
import * as clock from '../src/services/clock';
import { defaultSettings, saveAppSettings } from '../src/storage/settingsStorage';

jest.mock('paho-mqtt', () => ({
  __esModule: true,
  default: {
    Client: jest.fn(() => ({
      connect: jest.fn(), disconnect: jest.fn(), subscribe: jest.fn(), send: jest.fn(),
      isConnected: jest.fn(() => false),
    })),
    Message: jest.fn(),
  },
}));
const client = jest.mocked(Paho.Client).mock.results[0].value;
const originalAppState = AppState.currentState;
const receive = (topic: string, payloadString: string, retained = false) =>
  client.onMessageArrived({ destinationName: topic, payloadString, retained });

beforeEach(async () => {
  AppState.currentState = 'active';
  await flushFallAlertOperations();
  await AsyncStorage.removeItem('@radar/active-alert/v1');
  await saveAppSettings(defaultSettings);
  historyApiConfig.baseUrl = '';
  historyApiConfig.deviceId = '';
  historyApiConfig.format = 'cursor';
  disconnectMQTT();
  store.dispatch(clearLogs());
  store.dispatch(setFallAlert(false));
  await flushLogWrites();
  jest.clearAllMocks();
  client.isConnected.mockReturnValue(false);
  connectMQTT();
  client.onConnected();
  client.isConnected.mockReturnValue(true);
});

afterEach(() => { AppState.currentState = originalAppState; });

test('background MQTT persists the incident but leaves tray rendering to FCM', async () => {
  AppState.currentState = 'background';
  await receive('radar/fall_alert', '1');
  const state = {
    version: 1, device_id: 'pi-01', alert_id: 'background-mqtt', active: true, revision: 1,
    occurred_at: '2026-11-17T01:00:00Z', updated_at: '2026-11-17T01:00:00Z', reminder_seq: 1,
  };
  await receive('system/alert_reminder', JSON.stringify(state));
  expect(store.getState().system.hasFallen).toBe(true);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
  AppState.currentState = 'active';
  await receive('system/alert_reminder', JSON.stringify({ ...state, reminder_seq: 2 }));
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
});

test('disabling push keeps live fall state and durable logs while suppressing the MQTT notification', async () => {
  await saveAppSettings({ notificationsEnabled: false });
  await receive('radar/fall_alert', '1');
  await flushLogWrites();
  expect(store.getState().system.hasFallen).toBe(true);
  expect(store.getState().system.logs).toEqual([expect.objectContaining({ type: 'danger' })]);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
});

test('server history mode excludes local alert backups from its timeline; fall notifications still work', async () => {
  historyApiConfig.baseUrl = 'https://history.example.test';
  historyApiConfig.deviceId = 'pi-01';
  historyApiConfig.format = 'snapshot';
  const schedule = jest.spyOn(historySync, 'scheduleHistorySync').mockImplementation(() => {});
  try {
    receive('system/power', '0', true);
    expect(schedule).not.toHaveBeenCalled();
    receive('system/power', '1');
    await receive('radar/fall_alert', '1');
    await recordBackgroundAlert({ messageId: 'same-fall-delivered-by-fcm' });
    await flushLogWrites();
    expect(store.getState().system.isSystemOn).toBe(true);
    expect(store.getState().system.hasFallen).toBe(true);
    expect(visibleLogs(store.getState().system.logs, true)).toHaveLength(0);
    expect(store.getState().system.logs).toHaveLength(2); // Local MQTT/FCM backups, not duplicate server events.
    expect(schedule).toHaveBeenCalledTimes(2);
    expect(notifee.displayNotification).toHaveBeenCalled();
  } finally {
    schedule.mockRestore();
    historyApiConfig.baseUrl = '';
    historyApiConfig.deviceId = '';
    historyApiConfig.format = 'cursor';
  }
});

test('retained power/radar snapshots restore status without creating fake events', () => {
  expect(store.getState().system.isSystemOn).toBeNull();
  receive('system/power', '1', true);
  receive('system/radar_status', 'connected', true);
  expect(store.getState().system.isSystemOn).toBe(true);
  expect(store.getState().system.radarConnected).toBe(true);
  expect(store.getState().system.logs).toHaveLength(0);
  receive('radar/fall_alert', '1', true);
  expect(store.getState().system.hasFallen).toBe(false);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
});

test('live power/fall events are recorded and survive storage', async () => {
  receive('system/power', '0', true);
  receive('system/power', '1');
  await receive('radar/fall_alert', '1');
  await flushLogWrites();
  expect(store.getState().system.logs).toHaveLength(2);
  expect(store.getState().system.hasFallen).toBe(true);
});

test('connection loss invalidates stale state and reconnect re-subscribes', () => {
  receive('system/power', '1', true);
  client.onConnectionLost({ errorCode: 1, errorMessage: 'Disconnected' });
  expect(store.getState().system.isSystemOn).toBeNull();
  expect(store.getState().system.radarConnected).toBeNull();
  client.onConnected();
  expect(client.subscribe).toHaveBeenCalledWith('system/#', { qos: 1 });
  expect(client.subscribe).toHaveBeenCalledWith('radar/#', { qos: 1 });
  receive('system/power', '0', true);
  expect(store.getState().system.isSystemOn).toBe(false);
});

test('offline availability overrides stale retained power and online refreshes state', () => {
  receive('system/power', '1', true);
  receive('system/availability', 'offline', true);
  receive('system/power', '1', true);
  expect(store.getState().system.deviceOnline).toBe(false);
  expect(store.getState().system.isSystemOn).toBeNull();
  receive('system/availability', 'online');
  expect(client.subscribe).toHaveBeenCalledWith('system/power', { qos: 1 });
  receive('system/power', '1', true);
  expect(store.getState().system.isSystemOn).toBe(true);
});

test('returning to the foreground requests retained state again', () => {
  receive('system/power', '1', true);
  connectMQTT();
  expect(store.getState().system.isSystemOn).toBeNull();
  expect(client.connect).toHaveBeenCalledTimes(1);
});

test('a live snapshot with unchanged power is not a new power event', async () => {
  receive('system/power', '1', true);
  receive('system/power', '1');
  await flushLogWrites();
  expect(store.getState().system.logs).toHaveLength(0);
});

test('unmount while connecting does not leave a live connection later', () => {
  disconnectMQTT();
  client.isConnected.mockReturnValue(false);
  connectMQTT();
  disconnectMQTT();
  client.disconnect.mockClear();
  client.onConnected();
  expect(client.disconnect).toHaveBeenCalledTimes(1);
  expect(store.getState().system.brokerConnected).toBe(false);
});

test('network requests remain visible while actual network state waits for MQTT confirmation', async () => {
  historyApiConfig.baseUrl = 'https://history.example.test';
  historyApiConfig.deviceId = 'pi-01';
  historyApiConfig.format = 'snapshot';
  const schedule = jest.spyOn(historySync, 'scheduleHistorySync').mockImplementation(() => {});
  try {
    receive('system/network', 'wifi', true);
    expect(store.getState().system.networkType).toBe('wifi');
    expect(store.getState().system.logs).toEqual([]);
    expect(requestNetworkChange('sim')).toBe(true);
    expect(store.getState().system.networkType).toBe('wifi');
    expect(store.getState().system.requestedNetwork).toBe('sim');
    expect(client.send).toHaveBeenCalledWith(expect.objectContaining({ destinationName: 'app/control/network' }));
    const visible = visibleLogs(store.getState().system.logs, true);
    expect(visible).toEqual([expect.objectContaining({
      kind: 'network_request', source: 'app', message: 'Yêu cầu chuyển mạng: SIM 4G',
    })]);
    receive('system/network', 'sim');
    expect(store.getState().system.networkType).toBe('sim');
    expect(store.getState().system.requestedNetwork).toBeNull();
    expect(schedule).toHaveBeenCalledTimes(1);
    await flushLogWrites();
    disconnectMQTT();
    expect(store.getState().system.networkType).toBeNull();
  } finally {
    schedule.mockRestore();
    historyApiConfig.baseUrl = '';
    historyApiConfig.deviceId = '';
    historyApiConfig.format = 'cursor';
  }
});

test('failed MQTT sends do not create a network success/request record', () => {
  client.isConnected.mockReturnValue(false);
  expect(requestNetworkChange('sim')).toBe(false);
  expect(store.getState().system.logs).toEqual([]);
  expect(store.getState().system.requestedNetwork).toBeNull();
});

test('a local request uses the recently measured server clock without changing confirmed events', () => {
  const serverTime = Date.parse('2026-10-31T05:38:01Z');
  const deviceTime = serverTime - 51000;
  const now = jest.spyOn(Date, 'now').mockReturnValue(deviceTime);
  const elapsed = jest.spyOn(clock, 'monotonicTime').mockReturnValue(1000);
  try {
    store.dispatch(completeHistorySync({ serverTime, deviceTime, offsetMs: 51000, uncertaintyMs: 1000, monotonicAt: 1000 }));
    // The user fixes Android time before the next request. Do not re-apply
    // the previous +51s offset to the newly corrected wall clock.
    now.mockReturnValue(serverTime);
    expect(requestNetworkChange('sim')).toBe(true);
    expect(store.getState().system.logs).toEqual([expect.objectContaining({
      createdAt: serverTime, kind: 'network_request', timeBasis: 'server-estimate',
    })]);
  } finally {
    now.mockRestore();
    elapsed.mockRestore();
    store.dispatch(completeHistorySync(null));
  }
});

test('live network confirmations work without an API, repeated state and retained snapshots are not new events', async () => {
  receive('system/network', 'wifi', true);
  receive('system/network', 'SIM');
  receive('system/network', 'sim');
  receive('system/network', 'wifi', true);
  await flushLogWrites();
  expect(store.getState().system.logs).toEqual([expect.objectContaining({ message: 'Thiết bị xác nhận mạng: SIM 4G' })]);
});

test('device LWT is not a confirmed shutdown and retained replay does not create a new outage', async () => {
  receive('system/availability', 'online', true);
  receive('system/power', '1', true);
  receive('system/radar_status', 'connected', true);
  receive('system/availability', 'offline');
  receive('system/availability', 'offline');
  receive('system/availability', 'offline', true);
  await flushLogWrites();
  expect(store.getState().system.deviceOnline).toBe(false);
  expect(store.getState().system.isSystemOn).toBeNull();
  expect(store.getState().system.radarConnected).toBeNull();
  expect(store.getState().system.logs).toEqual([expect.objectContaining({
    message: 'Thiết bị mất kết nối, chưa xác nhận được nguồn cấp', type: 'warning', kind: 'availability_changed',
  })]);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
});

test('app shutdown keeps the device online; later power loss produces a separate outage log', async () => {
  receive('system/availability', 'online', true);
  receive('system/power', '1', true);
  receive('system/power', '0');
  expect(store.getState().system.deviceOnline).toBe(true);
  expect(store.getState().system.isSystemOn).toBe(false);
  receive('system/availability', 'offline');
  receive('system/availability', 'online');
  await flushLogWrites();
  expect(store.getState().system.logs.map(log => log.message)).toEqual(expect.arrayContaining([
    'Đã tạm dừng giám sát', 'Thiết bị mất kết nối, chưa xác nhận được nguồn cấp', 'Thiết bị đã kết nối với máy chủ',
  ]));
  expect(store.getState().system.logs).toHaveLength(3);
});

test('an offline phone connection is not evidence that the hardware lost power', async () => {
  receive('system/availability', 'online', true);
  receive('system/power', '1', true);
  client.onConnectionLost({ errorCode: 1, errorMessage: 'Phone disconnected' });
  await flushLogWrites();
  expect(store.getState().system.logs).toEqual([]);
});

test('live availability changes request server history without duplicating its retained snapshots', async () => {
  historyApiConfig.baseUrl = 'https://history.example.test';
  historyApiConfig.deviceId = 'pi-01';
  historyApiConfig.format = 'snapshot';
  const schedule = jest.spyOn(historySync, 'scheduleHistorySync').mockImplementation(() => {});
  try {
    receive('system/availability', 'online', true);
    receive('system/availability', 'offline', true);
    expect(schedule).not.toHaveBeenCalled();
    receive('system/availability', 'offline');
    receive('system/availability', 'online');
    expect(schedule).toHaveBeenCalledTimes(2);
    expect(store.getState().system.logs).toEqual([]);
  } finally {
    schedule.mockRestore();
    historyApiConfig.baseUrl = '';
    historyApiConfig.deviceId = '';
    historyApiConfig.format = 'cursor';
  }
});

test('choosing the current network or auto does not wait for a confirmation that never comes', () => {
  receive('system/network', 'wifi', true);
  expect(requestNetworkChange('wifi')).toBe(true);
  expect(store.getState().system.requestedNetwork).toBeNull();
  expect(requestNetworkChange('auto')).toBe(true);
  expect(store.getState().system.requestedNetwork).toBeNull();
  expect(client.send).toHaveBeenLastCalledWith(expect.objectContaining({ destinationName: 'app/control/network', retained: false }));
  expect(store.getState().system.logs.map(log => log.message)).toEqual(expect.arrayContaining([
    'Yêu cầu chuyển mạng: Wi-Fi', 'Yêu cầu chuyển mạng: Tự động',
  ]));
});

test('a request the device ignores stops showing as pending after the timeout', () => {
  jest.useFakeTimers();
  try {
    receive('system/network', 'sim', true);
    expect(requestNetworkChange('wifi')).toBe(true);
    expect(store.getState().system.requestedNetwork).toBe('wifi');
    jest.advanceTimersByTime(NETWORK_CONFIRM_TIMEOUT_MS.wifi - 1);
    expect(store.getState().system.requestedNetwork).toBe('wifi');
    jest.advanceTimersByTime(1);
    expect(store.getState().system.requestedNetwork).toBeNull();
    expect(store.getState().system.networkRequestTimedOut).toBe('wifi');
    expect(store.getState().system.logs.some(log => log.kind === 'network_request' && log.type === 'warning' &&
      log.message === 'Thiết bị chưa chuyển sang Wi-Fi sau 45 giây')).toBe(true);
    receive('system/network', 'wifi');
    expect(store.getState().system.networkRequestTimedOut).toBeNull();
  } finally {
    jest.useRealTimers();
  }
});

test('a confirmed switch cancels the pending timeout', () => {
  jest.useFakeTimers();
  try {
    receive('system/network', 'wifi', true);
    expect(requestNetworkChange('sim')).toBe(true);
    receive('system/network', 'sim');
    jest.advanceTimersByTime(NETWORK_CONFIRM_TIMEOUT_MS.sim);
    expect(store.getState().system.networkRequestTimedOut).toBeNull();
    expect(store.getState().system.logs.some(log => log.type === 'warning')).toBe(false);
  } finally {
    jest.useRealTimers();
  }
});

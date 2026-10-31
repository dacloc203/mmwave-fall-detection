import Paho from 'paho-mqtt';
import notifee from '@notifee/react-native';
import { recordBackgroundAlert } from '../src/services/backgroundAlerts';
import { connectMQTT, disconnectMQTT } from '../src/services/mqttService';
import { store } from '../src/store/store';
import { clearLogs, setFallAlert } from '../src/store/systemSlice';
import { flushLogWrites } from '../src/storage/logStorage';
import { historyApiConfig } from '../src/config/historyApi';
import * as historySync from '../src/services/historySync';
import { visibleLogs } from '../src/services/logOrder';

jest.mock('paho-mqtt', () => ({
  __esModule: true,
  default: {
    Client: jest.fn(() => ({
      connect: jest.fn(), disconnect: jest.fn(), subscribe: jest.fn(),
      isConnected: jest.fn(() => false),
    })),
    Message: jest.fn(),
  },
}));
const client = jest.mocked(Paho.Client).mock.results[0].value;
const receive = (topic: string, payloadString: string, retained = false) =>
  client.onMessageArrived({ destinationName: topic, payloadString, retained });

beforeEach(async () => {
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

test('server history mode excludes local alert backups from its timeline; fall notifications still work', async () => {
  historyApiConfig.baseUrl = 'https://history.example.test';
  historyApiConfig.deviceId = 'pi-01';
  historyApiConfig.format = 'snapshot';
  const schedule = jest.spyOn(historySync, 'scheduleHistorySync').mockImplementation(() => {});
  try {
    receive('system/power', '0', true);
    expect(schedule).not.toHaveBeenCalled();
    receive('system/power', '1');
    receive('radar/fall_alert', '1');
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
  receive('radar/fall_alert', '1');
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

test('structured MQTT and FCM events share a durable ID, including power changes', async () => {
  const data = {
    event_id: 'mqtt-shared-power', device_id: 'pi-01', type: 'power_changed',
    power: true, occurred_at: '2026-10-28T01:00:00Z',
  };
  await receive('system/events', JSON.stringify(data));
  await recordBackgroundAlert({ data: { ...data, power: 'true' } });
  expect(store.getState().system.logs).toHaveLength(1);
  expect(store.getState().system.logs[0]).toMatchObject({
    id: 'event:mqtt-shared-power', message: 'Hệ thống đã khởi động',
  });
  expect(store.getState().system.isSystemOn).toBeNull();
});

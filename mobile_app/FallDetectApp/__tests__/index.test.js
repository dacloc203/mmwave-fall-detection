import { AppRegistry } from 'react-native';
import { getMessaging, setBackgroundMessageHandler } from '@react-native-firebase/messaging';
import notifee, { AndroidImportance } from '@notifee/react-native';
import { Platform } from 'react-native';
import { saveAppSettings } from '../src/storage/settingsStorage';
import { readLogs, flushLogWrites } from '../src/storage/logStorage';
import { name as appName } from '../app.json';

jest.mock('../App', () => jest.fn(() => null));
jest.mock('@react-native-firebase/app', () => ({}));
// Firebase v26 exposes modular functions, with no default messaging() export.
jest.mock('@react-native-firebase/messaging', () => ({
  __esModule: true,
  getMessaging: jest.fn(() => ({ app: { name: '[DEFAULT]' } })),
  setBackgroundMessageHandler: jest.fn(),
}));

let register;
let platform;
beforeAll(() => {
  platform = jest.replaceProperty(Platform, 'OS', 'android');
  register = jest.spyOn(AppRegistry, 'registerComponent');
  require('../index');
});

afterAll(() => { register.mockRestore(); platform.restore(); });
beforeEach(async () => {
  notifee.displayNotification.mockClear();
  notifee.createChannel.mockClear();
  notifee.cancelAllNotifications.mockClear();
  await saveAppSettings({ notificationsEnabled: true });
});

test('registers background messaging and the app using the Firebase v26 API', () => {
  expect(setBackgroundMessageHandler).toHaveBeenCalledWith(
    getMessaging.mock.results[0].value,
    expect.any(Function),
  );
  expect(register).toHaveBeenCalledWith(appName, expect.any(Function));
  expect(register.mock.results[0].type).toBe('return');
});

test('displays a data-only background fall notification', async () => {
  const handler = setBackgroundMessageHandler.mock.calls[0][1];

  await handler({});

  expect(notifee.createChannel).toHaveBeenCalledWith(
    expect.objectContaining({ id: 'critical_alert', importance: AndroidImportance.HIGH }),
  );
  expect(notifee.displayNotification).toHaveBeenCalledWith(
    expect.objectContaining({
      title: '⚠️ PHÁT HIỆN TÉ NGÃ!',
      body: 'Hệ thống radar XM125 vừa ghi nhận sự cố bất thường.',
    }),
  );
});

test('notification payloads are left to the OS instead of displaying a duplicate', async () => {
  const handler = setBackgroundMessageHandler.mock.calls[0][1];
  await handler({ messageId: 'os-displayed', notification: { title: 'Fall alert', body: 'Fall detected' } });
  expect(notifee.displayNotification).not.toHaveBeenCalled();
});

test('a saved opt-out suppresses background alerts but still records the received event', async () => {
  await saveAppSettings({ notificationsEnabled: false });
  const handler = setBackgroundMessageHandler.mock.calls[0][1];
  await handler({ messageId: 'muted-receipt', sentTime: 3000, data: { event_id: 'muted-fall' } });
  await flushLogWrites();
  expect(notifee.displayNotification).not.toHaveBeenCalled();
  expect(notifee.cancelAllNotifications).toHaveBeenCalled();
  expect((await readLogs()).some(log => log.id === 'event:muted-fall')).toBe(true);
});

test('a typed power update does not display the fall alarm fallback', async () => {
  const handler = setBackgroundMessageHandler.mock.calls[0][1];
  await handler({ data: {
    event_id: 'power-notification', device_id: 'pi-01', type: 'power_changed',
    power: 'true', occurred_at: '2026-10-28T01:00:00Z',
  } });
  expect(notifee.displayNotification).toHaveBeenLastCalledWith(expect.objectContaining({
    title: 'Trạng thái hệ thống', body: 'Hệ thống đã khởi động',
  }));
});

test('a typed offline update is a connection notice instead of a false fall alarm', async () => {
  const handler = setBackgroundMessageHandler.mock.calls[0][1];
  await handler({ data: {
    event_id: 'device-offline-notification', device_id: 'pi-01', type: 'availability_changed',
    online: 'false', occurred_at: '2026-10-31T07:05:00Z',
  } });
  expect(notifee.displayNotification).toHaveBeenLastCalledWith(expect.objectContaining({
    title: 'Trạng thái kết nối', body: 'Thiết bị mất kết nối, chưa xác nhận được nguồn cấp',
  }));
  expect((await readLogs()).find(log => log.id === 'event:device-offline-notification')?.type).toBe('warning');
});

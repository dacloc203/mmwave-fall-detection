import { AppRegistry } from 'react-native';
import { getMessaging, setBackgroundMessageHandler } from '@react-native-firebase/messaging';
import notifee, { AndroidImportance } from '@notifee/react-native';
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
beforeAll(() => {
  register = jest.spyOn(AppRegistry, 'registerComponent');
  require('../index');
});

afterAll(() => register.mockRestore());

test('registers background messaging and the app using the Firebase v26 API', () => {
  expect(setBackgroundMessageHandler).toHaveBeenCalledWith(
    getMessaging.mock.results[0].value,
    expect.any(Function),
  );
  expect(register).toHaveBeenCalledWith(appName, expect.any(Function));
  expect(register.mock.results[0].type).toBe('return');
});

test.each([
  { title: 'Test fall alert', body: 'Radar detected a fall' },
  undefined,
])('displays a background fall notification for payload %s', async notification => {
  const handler = setBackgroundMessageHandler.mock.calls[0][1];

  await handler({ notification });

  expect(notifee.createChannel).toHaveBeenCalledWith(
    expect.objectContaining({ id: 'critical_alert', importance: AndroidImportance.HIGH }),
  );
  expect(notifee.displayNotification).toHaveBeenCalledWith(
    expect.objectContaining(notification ?? {
      title: '⚠️ PHÁT HIỆN TÉ NGÃ!',
      body: 'Hệ thống radar XM125 vừa ghi nhận sự cố bất thường.',
    }),
  );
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

/**
 * @format
 */

import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import App from '../App';
import { connectMQTT } from '../src/services/mqttService';
import { getMessaging, subscribeToTopic, unsubscribeFromTopic } from '@react-native-firebase/messaging';
import { AppState, AppStateStatus, StatusBar } from 'react-native';
import { NavigationContainer } from '@react-navigation/native';
import notifee from '@notifee/react-native';
import { defaultSettings, saveAppSettings } from '../src/storage/settingsStorage';
import { historyApiConfig } from '../src/config/historyApi';

jest.mock('@react-native-firebase/messaging', () => ({
  __esModule: true,
  getMessaging: jest.fn(() => ({ app: { name: '[DEFAULT]' } })),
  subscribeToTopic: jest.fn(() => Promise.resolve()),
  unsubscribeFromTopic: jest.fn(() => Promise.resolve()),
  onMessage: jest.fn(() => jest.fn()),
  onNotificationOpenedApp: jest.fn(() => jest.fn()),
  getInitialNotification: jest.fn(async () => null),
}));

jest.mock('../src/services/mqttService', () => ({
  connectMQTT: jest.fn(),
  disconnectMQTT: jest.fn(),
  publishMessage: jest.fn(),
  requestNetworkChange: jest.fn(() => true),
  acknowledgeFallAlert: jest.fn(async () => {}),
  retryFallAcknowledgements: jest.fn(async () => {}),
}));

test.each([false, true])('renders the dashboard and starts MQTT when FCM subscription fails=%s', async fails => {
  jest.clearAllMocks();
  const error = new Error('FCM subscription unavailable');
  if (fails) {
    jest.mocked(subscribeToTopic).mockRejectedValueOnce(error);
  }
  const logError = jest.spyOn(console, 'error').mockImplementation(() => {});
  const logWarning = jest.spyOn(console, 'warn').mockImplementation(() => {});
  jest.useFakeTimers();
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
  try {
    await ReactTestRenderer.act(async () => {
      renderer = ReactTestRenderer.create(<App />);
    });
    await ReactTestRenderer.act(async () => {
      jest.runOnlyPendingTimers();
    });

    expect(renderer!.root.findAllByProps({ children: 'Hệ Thống Giám Sát' }).length).toBeGreaterThan(0);
    expect(renderer!.root.findAllByProps({ children: 'CHƯA XÁC NHẬN' }).length).toBeGreaterThan(0);
    expect(renderer!.root.findByProps({ title: 'Chế độ giám sát' }).props.onPress).toBeUndefined();
    expect(connectMQTT).toHaveBeenCalledTimes(1);
    expect(getMessaging).toHaveBeenCalled();
    expect(subscribeToTopic).toHaveBeenCalledWith(
      jest.mocked(getMessaging).mock.results[0].value,
      'fall_alerts',
    );
    if (fails) {
      expect(logWarning).toHaveBeenCalledWith('Chưa cập nhật được đăng ký thông báo; sẽ thử lại khi mở ứng dụng.');
    } else {
      expect(logError).not.toHaveBeenCalled();
    }
  } finally {
    await ReactTestRenderer.act(async () => renderer?.unmount());
    jest.useRealTimers();
    logError.mockRestore();
    logWarning.mockRestore();
  }
});

test('reopening with saved dark mode and push disabled does not re-enable the FCM topic', async () => {
  await saveAppSettings({ theme: 'dark', notificationsEnabled: false });
  jest.clearAllMocks();
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
  try {
    await ReactTestRenderer.act(async () => { renderer = ReactTestRenderer.create(<App />); });
    expect(unsubscribeFromTopic).toHaveBeenCalledWith(expect.anything(), 'fall_alerts');
    expect(subscribeToTopic).not.toHaveBeenCalled();
    expect(notifee.requestPermission).not.toHaveBeenCalled();
    expect(renderer!.root.findByType(NavigationContainer).props.theme.dark).toBe(true);
    expect(renderer!.root.findByType(StatusBar).props.barStyle).toBe('light-content');
  } finally {
    await ReactTestRenderer.act(async () => { renderer?.unmount(); });
    await saveAppSettings(defaultSettings);
  }
});

test('polls history while active and stops when backgrounded or unmounted', async () => {
  jest.useFakeTimers();
  const originalFetch = globalThis.fetch;
  const fetchMock = jest.fn().mockResolvedValue({
    ok: true, status: 200,
    json: async () => ({ status: 'success', device_id: 'pi-01', data: [] }),
  });
  globalThis.fetch = fetchMock;
  Object.assign(historyApiConfig, {
    baseUrl: 'https://history.example.test', deviceId: 'pi-01', format: 'snapshot',
    getAccessToken: async () => 'test-session-token',
  });
  let change!: (status: AppStateStatus) => void;
  const listener = jest.spyOn(AppState, 'addEventListener').mockImplementation((_event, callback) => {
    change = callback;
    return { remove: jest.fn() };
  });
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
  try {
    await ReactTestRenderer.act(async () => { renderer = ReactTestRenderer.create(<App />); });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await ReactTestRenderer.act(async () => { jest.advanceTimersByTime(15000); });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await ReactTestRenderer.act(async () => { change('background'); jest.advanceTimersByTime(30000); });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await ReactTestRenderer.act(async () => { change('active'); });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await ReactTestRenderer.act(async () => { renderer?.unmount(); });
    renderer = undefined;
    await ReactTestRenderer.act(async () => { jest.advanceTimersByTime(30000); });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  } finally {
    await ReactTestRenderer.act(async () => { renderer?.unmount(); });
    listener.mockRestore();
    Object.assign(historyApiConfig, { baseUrl: '', deviceId: '', format: 'cursor', getAccessToken: async () => null });
    globalThis.fetch = originalFetch;
    jest.useRealTimers();
  }
});

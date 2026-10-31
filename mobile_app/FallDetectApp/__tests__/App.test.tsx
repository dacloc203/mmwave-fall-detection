/**
 * @format
 */

import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import App from '../App';
import { connectMQTT } from '../src/services/mqttService';
import { getMessaging, subscribeToTopic } from '@react-native-firebase/messaging';
import { AppState, AppStateStatus } from 'react-native';
import { historyApiConfig } from '../src/config/historyApi';

jest.mock('@react-native-firebase/messaging', () => ({
  __esModule: true,
  getMessaging: jest.fn(() => ({ app: { name: '[DEFAULT]' } })),
  subscribeToTopic: jest.fn(() => Promise.resolve()),
}));

jest.mock('../src/services/mqttService', () => ({
  connectMQTT: jest.fn(),
  disconnectMQTT: jest.fn(),
  publishMessage: jest.fn(),
  requestNetworkChange: jest.fn(() => true),
}));

test.each([false, true])('renders the dashboard and starts MQTT when FCM subscription fails=%s', async fails => {
  jest.clearAllMocks();
  const error = new Error('FCM subscription unavailable');
  if (fails) {
    jest.mocked(subscribeToTopic).mockRejectedValueOnce(error);
  }
  const logError = jest.spyOn(console, 'error').mockImplementation(() => {});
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
    expect(renderer!.root.findByProps({ title: 'Nguồn Hệ thống' }).props.onPress).toBeUndefined();
    expect(connectMQTT).toHaveBeenCalledTimes(1);
    expect(getMessaging).toHaveBeenCalledTimes(1);
    expect(subscribeToTopic).toHaveBeenCalledWith(
      jest.mocked(getMessaging).mock.results[0].value,
      'fall_alerts',
    );
    if (fails) {
      expect(logError).toHaveBeenCalledWith('❌ Lỗi khi khởi tạo Firebase/Notifee:', error);
    } else {
      expect(logError).not.toHaveBeenCalled();
    }
  } finally {
    await ReactTestRenderer.act(async () => renderer?.unmount());
    jest.useRealTimers();
    logError.mockRestore();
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

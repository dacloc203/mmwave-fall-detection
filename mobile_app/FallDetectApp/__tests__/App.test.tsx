/**
 * @format
 */

import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import App from '../App';
import { connectMQTT } from '../src/services/mqttService';
import { getMessaging, subscribeToTopic } from '@react-native-firebase/messaging';

jest.mock('@react-native-firebase/messaging', () => ({
  __esModule: true,
  getMessaging: jest.fn(() => ({ app: { name: '[DEFAULT]' } })),
  subscribeToTopic: jest.fn(() => Promise.resolve()),
}));

jest.mock('../src/services/mqttService', () => ({
  connectMQTT: jest.fn(),
  disconnectMQTT: jest.fn(),
  publishMessage: jest.fn(),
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

/**
 * @format
 */

import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import App from '../App';
import { connectMQTT } from '../src/services/mqttService';

jest.mock('../src/services/mqttService', () => ({
  connectMQTT: jest.fn(),
  publishMessage: jest.fn(),
}));

test('renders the dashboard and starts MQTT after mounting', async () => {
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
    expect(connectMQTT).toHaveBeenCalledTimes(1);
  } finally {
    await ReactTestRenderer.act(async () => renderer?.unmount());
    jest.useRealTimers();
  }
});

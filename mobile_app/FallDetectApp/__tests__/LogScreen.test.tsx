import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import { Provider } from 'react-redux';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { Text, TouchableOpacity } from 'react-native';
import LogScreen from '../src/screens/LogScreen';
import { createAppStore } from '../src/store/store';
import { completeHistorySync, setServerSync } from '../src/store/systemSlice';
import { formatLogTime } from '../src/services/logOrder';

test('the last successful sync time stays visible during retries and API errors', async () => {
  const target = createAppStore();
  const serverTime = Date.parse('2026-10-31T06:48:59Z');
  target.dispatch(completeHistorySync({ serverTime, deviceTime: serverTime, offsetMs: 0, uncertaintyMs: 1000 }));
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
  try {
    await ReactTestRenderer.act(async () => {
      renderer = ReactTestRenderer.create(
        <Provider store={target}><SafeAreaProvider><LogScreen /></SafeAreaProvider></Provider>,
      );
    });
    const label = `Đã đồng bộ (giờ máy chủ): ${formatLogTime(serverTime)}`;
    for (const status of ['ready', 'syncing', 'error', 'auth-required'] as const) {
      await ReactTestRenderer.act(async () => { target.dispatch(setServerSync(status)); });
      expect(renderer!.root.findAllByType(Text).some(node => node.props.children === label)).toBe(true);
      expect(renderer!.root.findAllByType(Text).some(node => node.props.children === 'Đồng bộ lại')).toBe(true);
      const retry = renderer!.root.findAllByType(TouchableOpacity).find(node => node.props.accessibilityRole === 'button');
      expect(retry?.props.disabled).toBe(status === 'syncing');
    }
  } finally {
    await ReactTestRenderer.act(async () => { renderer?.unmount(); });
  }
});

import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import { Modal, Platform, StyleSheet, Switch, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { Provider } from 'react-redux';
import AsyncStorage from '@react-native-async-storage/async-storage';
import notifee from '@notifee/react-native';
import { unsubscribeFromTopic } from '@react-native-firebase/messaging';
import { initializeAppSettings, store } from '../src/store/store';
import { readAppSettings } from '../src/storage/settingsStorage';
import SettingsScreen from '../src/screens/SettingsScreen';
import DashboardScreen from '../src/screens/DashboardScreen';
import LogScreen from '../src/screens/LogScreen';

jest.mock('../src/services/mqttService', () => ({ publishMessage: jest.fn(), requestNetworkChange: jest.fn() }));
let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
let platform: ReturnType<typeof jest.replaceProperty>;
beforeEach(async () => {
  platform = jest.replaceProperty(Platform, 'OS', 'android');
  await AsyncStorage.clear();
  await initializeAppSettings();
  jest.clearAllMocks();
});
afterEach(async () => {
  await ReactTestRenderer.act(async () => { renderer?.unmount(); });
  renderer = undefined;
  platform.restore();
});
async function render(children: React.ReactNode = <SettingsScreen />) {
  await ReactTestRenderer.act(async () => {
    renderer = ReactTestRenderer.create(<Provider store={store}><SafeAreaProvider>{children}</SafeAreaProvider></Provider>);
  });
}

test('choosing dark mode recolors settings, dashboard and history and persists the choice', async () => {
  await render(<><SettingsScreen /><DashboardScreen /><LogScreen /></>);
  await ReactTestRenderer.act(async () => {
    renderer!.root.findByProps({ accessibilityLabel: 'Chủ đề tối' }).props.onPress();
  });
  expect((await readAppSettings()).theme).toBe('dark');
  for (const screen of [DashboardScreen, LogScreen]) {
    const rootView = renderer!.root.findByType(screen).findAllByType(View)[0];
    expect(StyleSheet.flatten(rootView.props.style).backgroundColor).toBe('#11151D');
  }
  expect(renderer!.root.findByProps({ accessibilityLabel: 'Chủ đề tối' }).props.accessibilityState.checked).toBe(true);
});

test('notification switch persists opt-out and unsubscribes, while sound settings open the alert channel', async () => {
  await render();
  await ReactTestRenderer.act(async () => {
    renderer!.root.findByType(Switch).props.onValueChange(false);
  });
  expect((await readAppSettings()).notificationsEnabled).toBe(false);
  expect(unsubscribeFromTopic).toHaveBeenCalledWith(expect.anything(), 'fall_alerts');
  await ReactTestRenderer.act(async () => {
    renderer!.root.findByProps({ accessibilityLabel: 'Tùy chỉnh âm thanh thông báo' }).props.onPress();
  });
  expect(notifee.openNotificationSettings).toHaveBeenCalledWith('critical_alert');
});

test('about dialog opens and closes without leaving settings', async () => {
  await render();
  await ReactTestRenderer.act(async () => {
    renderer!.root.findByProps({ accessibilityLabel: 'Giới thiệu về ứng dụng' }).props.onPress();
  });
  expect(renderer!.root.findByType(Modal).props.visible).toBe(true);
  await ReactTestRenderer.act(async () => {
    renderer!.root.findByProps({ accessibilityLabel: 'Đóng giới thiệu' }).props.onPress();
  });
  expect(renderer!.root.findByType(Modal).props.visible).toBe(false);
});

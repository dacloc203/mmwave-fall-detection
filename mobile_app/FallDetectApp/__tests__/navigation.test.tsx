import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import { Provider } from 'react-redux';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { NavigationContainer, createNavigationContainerRef } from '@react-navigation/native';
import { createAppStore, initializeAppSettings } from '../src/store/store';
import AppNavigator from '../src/navigation/AppNavigator';
import SettingsScreen from '../src/screens/SettingsScreen';

jest.mock('../src/services/mqttService', () => ({ publishMessage: jest.fn(), requestNetworkChange: jest.fn() }));

test('the system settings drawer route opens the functional settings screen', async () => {
  const target = createAppStore();
  await initializeAppSettings(target);
  const navigation = createNavigationContainerRef<{ Home: undefined; Settings: undefined }>();
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
  try {
    await ReactTestRenderer.act(async () => {
      renderer = ReactTestRenderer.create(
        <Provider store={target}><SafeAreaProvider>
          <NavigationContainer ref={navigation}><AppNavigator /></NavigationContainer>
        </SafeAreaProvider></Provider>,
      );
    });
    await ReactTestRenderer.act(async () => { navigation.navigate('Settings'); });
    expect(renderer!.root.findAllByType(SettingsScreen)).toHaveLength(1);
    expect(renderer!.root.findAllByProps({ accessibilityLabel: 'Thông báo đẩy' }).length).toBeGreaterThan(0);
  } finally {
    await ReactTestRenderer.act(async () => { renderer?.unmount(); });
  }
});

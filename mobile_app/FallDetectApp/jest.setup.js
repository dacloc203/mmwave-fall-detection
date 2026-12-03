/* eslint-env jest */

// React Native's StatusBar keeps its last setImmediate handle in a static field.
// When a test mounts it under fake timers and a later test runs with real ones,
// Node's real clearImmediate receives the stale fake handle. Node does not
// validate it and decrements its internal immediate count, after which real
// immediates (used by React's act()) stall and tests hang. Ignore such handles.
{
  const realClearImmediate = global.clearImmediate;
  const probe = setImmediate(() => {});
  const ImmediatePrototype = Object.getPrototypeOf(probe);
  realClearImmediate(probe);
  global.clearImmediate = handle => {
    if (handle && Object.getPrototypeOf(handle) !== ImmediatePrototype) return;
    realClearImmediate(handle);
  };
}

jest.mock('@react-native-firebase/messaging', () => ({
  __esModule: true,
  getMessaging: jest.fn(() => ({ app: { name: '[DEFAULT]' } })),
  subscribeToTopic: jest.fn(async () => {}),
  unsubscribeFromTopic: jest.fn(async () => {}),
  setBackgroundMessageHandler: jest.fn(),
  onMessage: jest.fn(() => jest.fn()),
  onNotificationOpenedApp: jest.fn(() => jest.fn()),
  getInitialNotification: jest.fn(async () => null),
}));

// Unit tests must never call the configured production EC2 API.
jest.mock('./src/config/historyApi', () => ({
  historyApiConfig: { baseUrl: '', deviceId: '', getAccessToken: async () => null },
  usesServerHistory: () => {
    const config = require('./src/config/historyApi').historyApiConfig;
    return config.format === 'snapshot' && !!config.baseUrl && !!config.deviceId;
  },
}));

jest.mock('react-native-worklets', () => require('react-native-worklets/src/mock'));
// Reanimated's native initializer installs JSI CSS handlers unavailable in Jest.
jest.mock('react-native-reanimated/src/initializers', () => ({
  initializeReanimatedModule: jest.fn(),
}));
jest.mock('react-native-reanimated', () => require('react-native-reanimated/mock'));
jest.mock('react-native-safe-area-context', () =>
  require('react-native-safe-area-context/jest/mock').default,
);
jest.mock('@notifee/react-native', () => {
  const mock = require('@notifee/react-native/jest-mock');
  mock.getInitialNotification = jest.fn(async () => null);
  return mock;
});

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

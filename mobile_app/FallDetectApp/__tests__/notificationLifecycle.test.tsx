import React from 'react';
import ReactTestRenderer from 'react-test-renderer';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Platform, Modal } from 'react-native';
import { Provider } from 'react-redux';
import notifee, { EventType } from '@notifee/react-native';
import { onMessage, onNotificationOpenedApp, getInitialNotification } from '@react-native-firebase/messaging';
import ActiveFallAlert from '../src/components/ActiveFallAlert';
import AlertModal from '../src/components/AlertModal';
import { store, initializeAppSettings } from '../src/store/store';
import { setAlertStatus } from '../src/store/systemSlice';
import { acknowledgeFallAlert } from '../src/services/mqttService';
import { notificationAlertData, FallAlertState } from '../src/services/alertProtocol';
import { flushFallAlertOperations, receiveFallAlertState, prepareFallAcknowledgement } from '../src/services/fallAlerts';
import { listenForAlertNotifications, registerBackgroundNotificationPress } from '../src/services/remoteAlerts';
import { flushLogWrites } from '../src/storage/logStorage';

jest.mock('../src/services/mqttService', () => ({ acknowledgeFallAlert: jest.fn(async () => {}) }));
let sequence = 0;
const state = (): FallAlertState => ({
  version: 1, device_id: 'pi-01', alert_id: `lifecycle-${sequence}`, active: true, revision: 1,
  occurred_at: '2026-11-12T02:00:00Z', updated_at: '2026-11-12T02:00:00Z', reminder_seq: 1,
});
const settle = async () => {
  for (let i = 0; i < 8; i++) { await Promise.resolve(); await flushFallAlertOperations(); }
};

beforeEach(async () => {
  await settle();
  await flushLogWrites();
  await AsyncStorage.clear();
  store.dispatch(setAlertStatus({ active: false, pendingAcknowledgement: false }));
  await initializeAppSettings();
  jest.clearAllMocks();
  jest.mocked(notifee.getInitialNotification).mockResolvedValue(null);
  jest.mocked(getInitialNotification).mockResolvedValue(null);
  sequence++;
});

test('cold Android launch from a notification restores a visible global alert and does not acknowledge', async () => {
  const platform = jest.replaceProperty(Platform, 'OS', 'android');
  jest.mocked(notifee.getInitialNotification).mockResolvedValue({
    notification: { id: 'active-fall-alert', data: notificationAlertData(state()) },
    pressAction: { id: 'default' },
  });
  const stop = listenForAlertNotifications();
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
  try {
    await settle();
    await ReactTestRenderer.act(async () => {
      renderer = ReactTestRenderer.create(<Provider store={store}><ActiveFallAlert /></Provider>);
    });
    expect(renderer!.root.findByType(AlertModal).props.visible).toBe(true);
    expect(acknowledgeFallAlert).not.toHaveBeenCalled();
    expect(notifee.displayNotification).not.toHaveBeenCalled();
  } finally {
    await ReactTestRenderer.act(async () => { renderer?.unmount(); });
    stop(); platform.restore();
  }
});

test('foreground FCM delivery opens the global alert and cleanup removes listeners', async () => {
  const stop = listenForAlertNotifications();
  await settle();
  const delivery = jest.mocked(onMessage).mock.calls[0][1];
  await delivery({ data: notificationAlertData(state()) });
  await settle();
  expect(store.getState().system.hasFallen).toBe(true);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
  stop();
  expect(jest.mocked(onMessage).mock.results[0].value).toHaveBeenCalledTimes(1);
  expect(jest.mocked(onNotificationOpenedApp).mock.results[0].value).toHaveBeenCalledTimes(1);
});

test('cold launch from an OS-rendered Firebase notification restores the dialog without acknowledgement', async () => {
  const platform = jest.replaceProperty(Platform, 'OS', 'android');
  jest.mocked(getInitialNotification).mockResolvedValue({
    data: notificationAlertData(state()), notification: { title: 'Fall' },
  });
  const stop = listenForAlertNotifications();
  try {
    await settle();
    expect(store.getState().system.hasFallen).toBe(true);
    expect(acknowledgeFallAlert).not.toHaveBeenCalled();
    expect(notifee.displayNotification).not.toHaveBeenCalled();
  } finally { stop(); platform.restore(); }
});

test('background notification presses persist the alert; swiping it away never acknowledges it', async () => {
  registerBackgroundNotificationPress();
  const handler = jest.mocked(notifee.onBackgroundEvent).mock.calls[0][0];
  const notification = { id: 'active-fall-alert', data: notificationAlertData(state()) };
  await handler({ type: EventType.PRESS, detail: { notification } });
  expect(store.getState().system.hasFallen).toBe(true);
  await handler({ type: EventType.DISMISSED, detail: { notification } });
  expect(store.getState().system.hasFallen).toBe(true);
  expect(acknowledgeFallAlert).not.toHaveBeenCalled();
  await prepareFallAcknowledgement();
  await handler({ type: EventType.PRESS, detail: { notification } });
  expect(store.getState().system.hasFallen).toBe(false);
});

test('the modal confirmation invokes acknowledgement while Android Back does not', async () => {
  await receiveFallAlertState(state());
  let renderer: ReactTestRenderer.ReactTestRenderer | undefined;
  try {
    await ReactTestRenderer.act(async () => {
      renderer = ReactTestRenderer.create(<Provider store={store}><ActiveFallAlert /></Provider>);
    });
    const modal = renderer!.root.findByType(AlertModal);
    renderer!.root.findByType(Modal).props.onRequestClose();
    expect(acknowledgeFallAlert).not.toHaveBeenCalled();
    await ReactTestRenderer.act(async () => { await modal.props.onAcknowledge(); });
    expect(acknowledgeFallAlert).toHaveBeenCalledTimes(1);
  } finally { await ReactTestRenderer.act(async () => { renderer?.unmount(); }); }
});

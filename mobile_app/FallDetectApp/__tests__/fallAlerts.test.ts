import AsyncStorage from '@react-native-async-storage/async-storage';
import notifee from '@notifee/react-native';
import { Platform } from 'react-native';
import { store } from '../src/store/store';
import { setAlertStatus } from '../src/store/systemSlice';
import { readLogs, flushLogWrites } from '../src/storage/logStorage';
import { saveAppSettings, defaultSettings } from '../src/storage/settingsStorage';
import { FallAlertState, FALL_NOTIFICATION_ID, notificationAlertData } from '../src/services/alertProtocol';
import {
  receiveFallAlertState, receiveLegacyFall, restoreFallAlert, openFallNotification,
  prepareFallAcknowledgement, flushPendingFallAcknowledgements, flushFallAlertOperations,
} from '../src/services/fallAlerts';
import { handleRemoteAlert } from '../src/services/remoteAlerts';

let incident = 0;
const active = (patch: Partial<FallAlertState> = {}): FallAlertState => ({
  version: 1, device_id: 'pi-01', alert_id: `fall-${incident}`, active: true, revision: 1,
  occurred_at: '2026-11-12T01:00:00Z', updated_at: '2026-11-12T01:00:00Z', ...patch,
});

beforeEach(async () => {
  await flushFallAlertOperations();
  await flushLogWrites();
  await AsyncStorage.clear();
  await saveAppSettings(defaultSettings);
  store.dispatch(setAlertStatus({ active: false, pendingAcknowledgement: false }));
  jest.clearAllMocks();
  incident++;
});

test('retained active state survives Redux reset/restart without replaying an audible notification', async () => {
  await receiveFallAlertState(active());
  expect(store.getState().system.hasFallen).toBe(true);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
  store.dispatch(setAlertStatus({ active: false, pendingAcknowledgement: false }));
  await restoreFallAlert();
  expect(store.getState().system.hasFallen).toBe(true);
});

test('MQTT and FCM share reminder sequence; new reminders notify again but produce one incident log', async () => {
  const first = active({ reminder_seq: 1 });
  await Promise.all([
    receiveFallAlertState(first, true, 'mqtt'),
    handleRemoteAlert({ data: notificationAlertData(first) }),
  ]);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
  await handleRemoteAlert({ data: notificationAlertData(active({ reminder_seq: 2 })) }, false);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(2);
  expect(notifee.displayNotification).toHaveBeenLastCalledWith(expect.objectContaining({
    id: FALL_NOTIFICATION_ID, data: expect.objectContaining({ alert_id: first.alert_id, reminder_seq: '2' }),
    android: expect.objectContaining({ autoCancel: false, onlyAlertOnce: false }),
  }));
  await flushLogWrites();
  expect((await readLogs()).filter(log => log.id.endsWith(first.alert_id!))).toHaveLength(1);
});

test('local acknowledgement survives offline/restart and suppresses in-flight reminders and old taps', async () => {
  const first = active({ reminder_seq: 1 });
  await receiveFallAlertState(first, true);
  await prepareFallAcknowledgement();
  expect(store.getState().system).toMatchObject({ hasFallen: false, pendingAlertAcknowledgement: true });
  expect(notifee.cancelNotification).toHaveBeenCalledWith(FALL_NOTIFICATION_ID);
  const publish = jest.fn(() => false);
  await flushPendingFallAcknowledgements(publish);
  await receiveFallAlertState(active({ reminder_seq: 2 }), true);
  await openFallNotification(notificationAlertData(first));
  await restoreFallAlert();
  expect(store.getState().system.hasFallen).toBe(false);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
  publish.mockReturnValue(true);
  await flushPendingFallAcknowledgements(publish);
  expect(publish).toHaveBeenLastCalledWith('app/control/alert_ack', JSON.stringify({
    version: 1, device_id: 'pi-01', alert_id: first.alert_id, revision: 1,
  }), 1);
  expect(store.getState().system.pendingAlertAcknowledgement).toBe(true);
  await receiveFallAlertState(active({ active: false, revision: 2 }));
  expect(store.getState().system.pendingAlertAcknowledgement).toBe(false);
});

test('hardware/server clear cancels notification and an older delayed push cannot reopen the alert', async () => {
  await handleRemoteAlert({ data: notificationAlertData(active({ reminder_seq: 1 })) });
  await handleRemoteAlert({ data: notificationAlertData(active({ active: false, revision: 2 })) });
  await handleRemoteAlert({ data: notificationAlertData(active({ reminder_seq: 9 })) });
  await openFallNotification(notificationAlertData(active()));
  expect(store.getState().system.hasFallen).toBe(false);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
});

test('a new incident remains active despite stale acknowledgement and clear messages from the previous incident', async () => {
  await receiveFallAlertState(active());
  await prepareFallAcknowledgement();
  const next = active({ alert_id: `new-${incident}`, revision: 3, reminder_seq: 1 });
  await receiveFallAlertState(next, true);
  await receiveFallAlertState(active({ active: false, revision: 2 }));
  const publish = jest.fn(() => true);
  await flushPendingFallAcknowledgements(publish);
  expect(publish).not.toHaveBeenCalled();
  expect(store.getState().system).toMatchObject({ hasFallen: true, pendingAlertAcknowledgement: false });
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
});

test('pressing a current notification restores the alert without acknowledging or ringing it again', async () => {
  await openFallNotification(notificationAlertData(active({ reminder_seq: 1 })));
  expect(store.getState().system).toMatchObject({ hasFallen: true, pendingAlertAcknowledgement: false });
  expect(notifee.displayNotification).not.toHaveBeenCalled();
  const publish = jest.fn(() => true);
  await flushPendingFallAcknowledgements(publish);
  expect(publish).not.toHaveBeenCalled();
});

test('notification opt-out suppresses repeated push while preserving the active dialog', async () => {
  await saveAppSettings({ notificationsEnabled: false });
  await receiveFallAlertState(active({ reminder_seq: 1 }), true);
  await receiveFallAlertState(active({ reminder_seq: 2 }), true);
  expect(store.getState().system.hasFallen).toBe(true);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
  await saveAppSettings({ notificationsEnabled: true });
  await receiveFallAlertState(active({ reminder_seq: 3 }), true);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
});

test('malformed, foreign and conflicting states cannot replace an active alert', async () => {
  await receiveFallAlertState(active());
  expect(() => receiveFallAlertState(active({ device_id: 'other-device' }))).toThrow();
  expect(() => receiveFallAlertState({ ...active(), active: 'maybe' })).toThrow();
  expect(() => receiveFallAlertState({ ...active(), revision: 'NaN' })).toThrow();
  await expect(receiveFallAlertState(active({ active: false }))).rejects.toThrow('Conflicting');
  expect(store.getState().system.hasFallen).toBe(true);
});

test('a failed acknowledgement write does not hide the alert or cancel its notification', async () => {
  await receiveFallAlertState(active({ reminder_seq: 1 }), true);
  jest.mocked(notifee.cancelNotification).mockClear();
  jest.mocked(AsyncStorage.setItem).mockRejectedValueOnce(new Error('Disk full'));
  await expect(prepareFallAcknowledgement()).rejects.toThrow('Disk full');
  expect(store.getState().system.hasFallen).toBe(true);
  expect(notifee.cancelNotification).not.toHaveBeenCalled();
});

test('legacy bridge retains the dialog on open and old notification taps cannot undo acknowledgement', async () => {
  await receiveLegacyFall();
  store.dispatch(setAlertStatus({ active: false, pendingAcknowledgement: false }));
  await openFallNotification({ type: 'FALL_ALERT' });
  expect(store.getState().system.hasFallen).toBe(true);
  expect(await prepareFallAcknowledgement()).toBe(true);
  await openFallNotification({ type: 'FALL_ALERT' });
  expect(store.getState().system.hasFallen).toBe(false);
});

test('an old legacy confirmation never acknowledges a future coordinator incident', async () => {
  await receiveLegacyFall(false);
  await prepareFallAcknowledgement();
  await receiveFallAlertState(active({ active: false, alert_id: null, occurred_at: null, revision: 0 }));
  await receiveFallAlertState(active({ reminder_seq: 1 }), true);
  expect(store.getState().system).toMatchObject({ hasFallen: true, pendingAlertAcknowledgement: false });
});

test('a provisional raw alert waits for its coordinator ID instead of acknowledging an arbitrary future alert', async () => {
  await receiveFallAlertState(active({ active: false, alert_id: null, occurred_at: null, revision: 0 }));
  await receiveLegacyFall(false);
  await expect(prepareFallAcknowledgement()).rejects.toThrow('alert-id-pending');
  expect(store.getState().system.hasFallen).toBe(true);
  await receiveFallAlertState(active());
  await prepareFallAcknowledgement();
  expect(store.getState().system).toMatchObject({ hasFallen: false, pendingAlertAcknowledgement: true });
});

test('raw MQTT stays usable during a coordinator outage and does not double-ring on coordinator adoption', async () => {
  await receiveFallAlertState(active({ active: false, alert_id: null, occurred_at: null, revision: 0 }));
  expect(await receiveLegacyFall()).toBe(true);
  await receiveFallAlertState(active({ active: false, alert_id: null, occurred_at: null, revision: 0 }));
  expect(store.getState().system.hasFallen).toBe(true);
  await receiveFallAlertState(active({ reminder_seq: 1 }), true);
  expect(await receiveLegacyFall()).toBe(false);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
  await receiveFallAlertState(active({ reminder_seq: 2 }), true);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(2);
  expect(store.getState().system.hasFallen).toBe(true);
});

test('invalid resolved messages do not fall back to displaying a new fall', async () => {
  await handleRemoteAlert({ data: { type: 'FALL_RESOLVED' } });
  expect(store.getState().system.hasFallen).toBe(false);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
});

test('Android OS-rendered reminders persist without duplicate local notifications across MQTT copies', async () => {
  const first = active({ reminder_seq: 1 });
  await handleRemoteAlert({ data: notificationAlertData(first), notification: { title: 'Fall' } });
  expect(store.getState().system.hasFallen).toBe(true);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
  store.dispatch(setAlertStatus({ active: false, pendingAcknowledgement: false }));
  await restoreFallAlert();
  expect(store.getState().system.hasFallen).toBe(true);
  await receiveFallAlertState(first, true);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
  await handleRemoteAlert({
    data: notificationAlertData(active({ reminder_seq: 2 })), notification: { title: 'Fall' },
  }, false);
  expect(notifee.displayNotification).toHaveBeenCalledTimes(1);
});

test('confirmation and hardware clear remove OS notifications; late old pushes cannot remove a newer incident', async () => {
  const platform = jest.replaceProperty(Platform, 'OS', 'android');
  try {
    const first = active({ reminder_seq: 1 });
    const message = { data: notificationAlertData(first), notification: { title: 'Fall' } };
    const oldTag = `fall-pi-01-${first.alert_id}`;
    await handleRemoteAlert(message);
    await prepareFallAcknowledgement();
    expect(notifee.cancelNotification).toHaveBeenCalledWith('0', oldTag);
    await handleRemoteAlert(message);
    expect(store.getState().system.hasFallen).toBe(false);
    await handleRemoteAlert({ data: notificationAlertData(active({ active: false, revision: 2 })) });
    const next = active({ alert_id: `next-${incident}`, revision: 3, reminder_seq: 1 });
    await handleRemoteAlert({ data: notificationAlertData(next), notification: { title: 'Fall' } });
    jest.mocked(notifee.cancelNotification).mockClear();
    await restoreFallAlert();
    expect(notifee.cancelNotification).not.toHaveBeenCalled();
    await handleRemoteAlert(message);
    expect(notifee.cancelNotification).toHaveBeenCalledWith('0', oldTag);
    expect(notifee.cancelNotification).not.toHaveBeenCalledWith('0', `fall-pi-01-${next.alert_id}`);
    expect(notifee.cancelNotification).not.toHaveBeenCalledWith(FALL_NOTIFICATION_ID);
    expect(store.getState().system.hasFallen).toBe(true);
    await handleRemoteAlert({ data: notificationAlertData({ ...next, active: false, revision: 4 }) });
    expect(notifee.cancelNotification).toHaveBeenCalledWith('0', `fall-pi-01-${next.alert_id}`);
    expect(store.getState().system.hasFallen).toBe(false);
  } finally { platform.restore(); }
});

test('opt-out cleans up an OS notification received while topic unsubscription is pending', async () => {
  const platform = jest.replaceProperty(Platform, 'OS', 'android');
  try {
    await saveAppSettings({ notificationsEnabled: false });
    const first = active({ reminder_seq: 1 });
    await handleRemoteAlert({ data: notificationAlertData(first), notification: { title: 'Fall' } });
    expect(notifee.cancelNotification).toHaveBeenCalledWith('0', `fall-pi-01-${first.alert_id}`);
    expect(notifee.displayNotification).not.toHaveBeenCalled();
    expect(store.getState().system.hasFallen).toBe(true);
  } finally { platform.restore(); }
});

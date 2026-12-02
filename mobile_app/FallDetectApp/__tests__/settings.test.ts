import AsyncStorage from '@react-native-async-storage/async-storage';
import { Platform } from 'react-native';
import notifee from '@notifee/react-native';
import { subscribeToTopic, unsubscribeFromTopic } from '@react-native-firebase/messaging';
import { createAppStore, initializeAppSettings, initializeHistory, updateAppSettings } from '../src/store/store';
import { addLog } from '../src/store/systemSlice';
import { readAppSettings, saveAppSettings } from '../src/storage/settingsStorage';
import { flushLogWrites } from '../src/storage/logStorage';
import { displayAlertNotification, openAlertSoundSettings, syncNotificationSubscription } from '../src/services/notifications';

beforeEach(async () => {
  await flushLogWrites().catch(() => undefined);
  await AsyncStorage.clear();
  jest.clearAllMocks();
});

test('theme and notification choices survive restart and independent changes preserve each other', async () => {
  const first = createAppStore();
  await initializeAppSettings(first);
  await Promise.all([
    updateAppSettings({ theme: 'dark' }, first),
    updateAppSettings({ notificationsEnabled: false }, first),
  ]);
  const restarted = createAppStore();
  await initializeAppSettings(restarted);
  expect(restarted.getState().settings).toMatchObject({ theme: 'dark', notificationsEnabled: false, loaded: true, storageError: false });
});

test('saving preferences never clears event history or changes hardware power', async () => {
  const first = createAppStore();
  first.dispatch(addLog({ id: 'kept-fall', createdAt: 1000, time: 'test', message: 'Fall', type: 'danger' }));
  await flushLogWrites();
  await updateAppSettings({ theme: 'dark', notificationsEnabled: false }, first);
  const restarted = createAppStore();
  await initializeHistory(restarted);
  expect(restarted.getState().system.logs.map(log => log.id)).toEqual(['kept-fall']);
  expect(restarted.getState().system.isSystemOn).toBeNull();
});

test('a failed preference write keeps the saved choice and reports the storage failure', async () => {
  const target = createAppStore();
  await updateAppSettings({ notificationsEnabled: false }, target);
  jest.mocked(AsyncStorage.setItem).mockRejectedValueOnce(new Error('Disk full'));
  await expect(updateAppSettings({ notificationsEnabled: true }, target)).rejects.toThrow('Disk full');
  expect((await readAppSettings()).notificationsEnabled).toBe(false);
  expect(target.getState().settings.storageError).toBe(true);
  expect(await displayAlertNotification({ title: 'Fall', body: 'Test' })).toBe(false);
  expect(notifee.displayNotification).not.toHaveBeenCalled();
});

test('an explicit edit repairs corrupted preferences without implicitly enabling notifications', async () => {
  await AsyncStorage.setItem('@radar/settings/v1', '{invalid');
  const target = createAppStore();
  await initializeAppSettings(target);
  expect(target.getState().settings.storageError).toBe(true);
  await updateAppSettings({ theme: 'dark' }, target);
  expect(await readAppSettings()).toEqual({ notificationsEnabled: false, theme: 'dark' });
  expect(target.getState().settings.storageError).toBe(false);
});

test('topic subscription and local delivery follow the persisted preference', async () => {
  await saveAppSettings({ notificationsEnabled: false });
  await syncNotificationSubscription(true);
  expect(unsubscribeFromTopic).toHaveBeenCalledWith(expect.anything(), 'fall_alerts');
  expect(subscribeToTopic).not.toHaveBeenCalled();
  expect(notifee.requestPermission).not.toHaveBeenCalled();
  expect(await displayAlertNotification({ title: 'Muted', body: 'Muted' })).toBe(false);
  await saveAppSettings({ notificationsEnabled: true });
  await syncNotificationSubscription(true);
  expect(subscribeToTopic).toHaveBeenCalledWith(expect.anything(), 'fall_alerts');
  expect(notifee.requestPermission).toHaveBeenCalledTimes(1);
  expect(await displayAlertNotification({ title: 'Enabled', body: 'Enabled' })).toBe(true);
});

test('Android sound settings use the existing alert channel without resetting the user-selected sound', async () => {
  const platform = jest.replaceProperty(Platform, 'OS', 'android');
  try {
    await openAlertSoundSettings();
    expect(notifee.openNotificationSettings).toHaveBeenCalledWith('critical_alert');
    expect(notifee.createChannel).toHaveBeenCalledWith(expect.objectContaining({ id: 'critical_alert' }));
    expect(notifee.deleteChannel).not.toHaveBeenCalled();
    await displayAlertNotification({ title: 'Test', body: 'Selected sound' });
    expect(notifee.displayNotification).toHaveBeenCalledWith(expect.objectContaining({
      android: expect.objectContaining({ channelId: 'critical_alert' }),
    }));
  } finally { platform.restore(); }
});

import notifee, { EventType } from '@notifee/react-native';
import { Platform } from 'react-native';
import {
  getMessaging, onMessage, onNotificationOpenedApp, getInitialNotification,
} from '@react-native-firebase/messaging';
import { readAppSettings } from '../storage/settingsStorage';
import { recordBackgroundAlert, backgroundNotificationText, RemoteAlert } from './backgroundAlerts';
import { displayAlertNotification } from './notifications';
import { openFallNotification, receiveFallAlertState, receiveLegacyFall, restoreFallAlert } from './fallAlerts';

export async function handleRemoteAlert(message: RemoteAlert, background = true) {
  const data = message.data;
  if (data?.version !== undefined && (data.type === 'FALL_ALERT' || data.type === 'FALL_RESOLVED')) {
    // Android renders notification+data while quit/background. In foreground
    // Notifee renders it; data-only bridges remain supported.
    const displayedBySystem = background && !!message.notification;
    await receiveFallAlertState(data, !displayedBySystem, 'fcm', displayedBySystem);
    return;
  }
  if (data?.type === 'FALL_RESOLVED') return; // Missing version/ID: no false alarm.
  try { await recordBackgroundAlert(message); }
  catch (error) { console.warn('Không thể lưu cảnh báo nền:', error); }
  const legacyFall = !data?.type || data.type === 'FALL_ALERT' || data.type === 'fall';
  if (legacyFall) await receiveLegacyFall(!background || !message.notification);
  if (!(await readAppSettings()).notificationsEnabled) {
    await notifee.cancelAllNotifications();
    return;
  }
  if (!legacyFall && (!background || !message.notification)) {
    await displayAlertNotification(backgroundNotificationText(message));
  }
}

function isFallNotification(data?: Record<string, unknown>) {
  return data?.type === 'FALL_ALERT' || data?.type === 'FALL_RESOLVED' || data?.type === 'fall';
}
const warn = (error: unknown) => console.warn('Không thể đồng bộ cảnh báo:', error);

// Register once at the entry point, before Android starts a headless task.
export function registerBackgroundNotificationPress() {
  notifee.onBackgroundEvent(async ({ type, detail }) => {
    if (type === EventType.PRESS && isFallNotification(detail.notification?.data)) {
      await openFallNotification(detail.notification?.data);
    }
  });
}

export function listenForAlertNotifications() {
  const messaging = getMessaging();
  const unsubscribeMessage = onMessage(messaging, message => {
    void handleRemoteAlert(message, false).catch(warn);
  });
  const unsubscribePress = notifee.onForegroundEvent(({ type, detail }) => {
    if (type === EventType.PRESS && isFallNotification(detail.notification?.data)) {
      void openFallNotification(detail.notification?.data).catch(warn);
    }
  });
  // Notifee handles its own presses; Firebase handlers cover OS notifications
  // from the bridge and platforms where those handlers still fire.
  const unsubscribeFirebasePress = onNotificationOpenedApp(messaging, message => {
    if (isFallNotification(message.data)) void openFallNotification(message.data).catch(warn);
  });
  void (async () => {
    await restoreFallAlert();
    const initial = Platform.OS === 'android' ? await notifee.getInitialNotification() : null;
    if (initial && isFallNotification(initial.notification.data)) {
      await openFallNotification(initial.notification.data);
    }
    const firebaseInitial = await getInitialNotification(messaging);
    if (firebaseInitial && isFallNotification(firebaseInitial.data)) {
      await openFallNotification(firebaseInitial.data);
    }
  })().catch(warn);
  return () => { unsubscribeMessage(); unsubscribePress(); unsubscribeFirebasePress(); };
}

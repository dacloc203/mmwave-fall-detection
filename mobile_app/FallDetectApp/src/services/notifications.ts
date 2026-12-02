import { Platform } from 'react-native';
import notifee, { AndroidImportance } from '@notifee/react-native';
import { getMessaging, subscribeToTopic, unsubscribeFromTopic } from '@react-native-firebase/messaging';
import { readAppSettings } from '../storage/settingsStorage';
import { FallAlertState, FALL_NOTIFICATION_ID } from './alertProtocol';

export const ALERT_CHANNEL_ID = 'critical_alert';
const ALERT_TOPIC = 'fall_alerts';

// Firebase Android uses notification ID 0 with the server-provided tag.
// Target one incident so a delayed clear cannot remove a newer alert.
export async function cancelSystemFallNotification(state: FallAlertState) {
  if (Platform.OS === 'android' && state.alert_id) {
    await notifee.cancelNotification('0', `fall-${state.device_id}-${state.alert_id}`);
  }
}

export async function cancelFallNotifications(state: FallAlertState | null) {
  await notifee.cancelNotification(FALL_NOTIFICATION_ID);
  if (state) await cancelSystemFallNotification(state);
}

export async function ensureAlertChannel() {
  if (Platform.OS !== 'android') return ALERT_CHANNEL_ID;
  return notifee.createChannel({
    id: ALERT_CHANNEL_ID, name: 'Cảnh báo khẩn cấp',
    importance: AndroidImportance.HIGH, sound: 'default',
    vibration: true, vibrationPattern: [300, 500, 300, 500],
  });
}

// Serialize topic changes so a delayed subscribe cannot undo a newer opt-out.
let subscription: Promise<unknown> = Promise.resolve();
export function syncNotificationSubscription(requestPermission = false): Promise<void> {
  const operation = subscription.catch(() => undefined).then(async () => {
    const settings = await readAppSettings();
    if (settings.notificationsEnabled) {
      await ensureAlertChannel();
      if (requestPermission) await notifee.requestPermission();
      await subscribeToTopic(getMessaging(), ALERT_TOPIC);
    } else {
      await notifee.cancelAllNotifications();
      await unsubscribeFromTopic(getMessaging(), ALERT_TOPIC);
    }
  });
  subscription = operation;
  return operation;
}

export async function displayAlertNotification(text: { title: string; body: string }, id?: string, data?: Record<string, string>): Promise<boolean> {
  // Read disk on every delivery: the background/headless runtime must honor
  // the saved choice even before Redux or the application UI is hydrated.
  if (!(await readAppSettings()).notificationsEnabled) return false;
  const channelId = await ensureAlertChannel();
  if (!(await readAppSettings()).notificationsEnabled) return false;
  await notifee.displayNotification({
    ...text, ...(id ? { id } : {}), ...(data ? { data } : {}),
    android: {
      channelId, importance: AndroidImportance.HIGH, color: '#E74C3C',
      pressAction: { id: 'default' },
      ...(data ? { autoCancel: false, onlyAlertOnce: false } : {}),
    },
    ios: { sound: 'default' },
  });
  return true;
}

export async function openAlertSoundSettings() {
  await ensureAlertChannel();
  await notifee.openNotificationSettings(Platform.OS === 'android' ? ALERT_CHANNEL_ID : undefined);
}

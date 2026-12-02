import AsyncStorage from '@react-native-async-storage/async-storage';
import notifee from '@notifee/react-native';
import { historyApiConfig, usesServerHistory } from '../config/historyApi';
import { store, ingestLogs } from '../store/store';
import { setAlertStatus } from '../store/systemSlice';
import { displayAlertNotification, cancelFallNotifications, cancelSystemFallNotification } from './notifications';
import { readAppSettings } from '../storage/settingsStorage';
import {
  ALERT_ACK_TOPIC, FALL_NOTIFICATION_ID, FallAlertAcknowledgement, FallAlertState,
  notificationAlertData, parseFallAlertState,
} from './alertProtocol';

const KEY = '@radar/active-alert/v1';
const text = { title: '⚠️ PHÁT HIỆN TÉ NGÃ!', body: 'Hệ thống radar XM125 vừa ghi nhận sự cố bất thường.' };
interface SavedAlert {
  state: FallAlertState | null;
  legacy: boolean;
  legacyBaseRevision: number;
  legacyNotifiedAt: number | null;
  legacyDismissed: boolean;
  pending: FallAlertAcknowledgement[];
  notified: { alertId: string; sequence: number } | null;
  loggedAlertId: string | null;
}
const empty = (): SavedAlert => ({
  state: null, legacy: false, legacyBaseRevision: -1, legacyNotifiedAt: null,
  legacyDismissed: false,
  pending: [], notified: null, loggedAlertId: null,
});
const deviceId = () => historyApiConfig.deviceId || 'pi-01';
let operations: Promise<unknown> = Promise.resolve();

// Android headless FCM, MQTT, notification taps and UI acknowledgement share
// one serialized disk transaction chain. Always read disk before a delivery.
function enqueue<T>(operation: (saved: SavedAlert) => Promise<T>): Promise<T> {
  const result = operations.catch(() => undefined).then(async () => {
    const raw = await AsyncStorage.getItem(KEY);
    const saved: SavedAlert = raw ? JSON.parse(raw) : empty();
    if (saved.state) saved.state = parseFallAlertState(saved.state, deviceId());
    if (!Array.isArray(saved.pending)) throw new Error('Invalid saved alert acknowledgements');
    return operation(saved);
  });
  operations = result.catch(() => undefined);
  return result;
}
export const flushFallAlertOperations = () => operations;
async function save(saved: SavedAlert) { await AsyncStorage.setItem(KEY, JSON.stringify(saved)); }
function acknowledged(saved: SavedAlert) {
  return saved.pending.some(ack => ack.alert_id === saved.state?.alert_id);
}
function updateUI(saved: SavedAlert) {
  store.dispatch(setAlertStatus({
    active: saved.legacy || !!(saved.state?.active && !acknowledged(saved)),
    pendingAcknowledgement: saved.pending.length > 0,
  }));
}

export const restoreFallAlert = () => enqueue(async saved => {
  updateUI(saved);
  if (!saved.legacy && ((!saved.state && saved.legacyDismissed) || (saved.state && !saved.state.active) || acknowledged(saved))) {
    await cancelFallNotifications(saved.state);
  }
});

export function receiveFallAlertState(input: unknown, notify = false, source: 'mqtt' | 'fcm' = 'mqtt',
  displayedBySystem = false) {
  const state = parseFallAlertState(input, deviceId());
  return enqueue(async saved => {
    const previous = saved.state;
    if (previous && state.revision < previous.revision) {
      await cancelSystemFallNotification(state);
      return;
    }
    if (previous && state.revision === previous.revision &&
        (state.alert_id !== previous.alert_id || state.active !== previous.active)) {
      throw new Error('Conflicting alert revision');
    }
    const adoptingRawFall = saved.legacy && state.active;
    const keepRawFall = saved.legacy && !state.active && state.revision <= saved.legacyBaseRevision;
    saved.state = state;
    saved.legacy = keepRawFall;
    if (adoptingRawFall && state.alert_id && saved.legacyNotifiedAt !== null) {
      const elapsed = Date.now() - saved.legacyNotifiedAt;
      if (elapsed >= 0 && elapsed < 5000) {
        // Raw MQTT already rang for this incident. The coordinator's first
        // reminder (sequence 1) must not ring a second time immediately.
        saved.notified = { alertId: state.alert_id, sequence: 1 };
      }
    }
    saved.pending = saved.pending.filter(ack => ack.revision >= state.revision && state.active);
    await save(saved);
    updateUI(saved);
    if (previous && previous.alert_id !== state.alert_id) await cancelSystemFallNotification(previous);
    if (keepRawFall) return; // A stale idle snapshot cannot erase a new raw fall.
    if (!state.active || acknowledged(saved)) {
      await cancelFallNotifications(state);
      return;
    }
    if (state.alert_id && saved.loggedAlertId !== state.alert_id) {
      const createdAt = Date.parse(state.occurred_at!);
      try {
        await ingestLogs([{
          id: usesServerHistory() ? `receipt:alert:${state.alert_id}` : `event:${state.alert_id}`,
          source, createdAt, time: new Date(createdAt).toLocaleString('vi-VN'),
          message: 'Phát hiện sự cố té ngã!', type: 'danger',
        }]);
        saved.loggedAlertId = state.alert_id;
        await save(saved);
      } catch (error) { console.warn('Không thể lưu nhật ký cảnh báo:', error); }
    }
    // MQTT and FCM carry the same reminder sequence: show each reminder once.
    const sequence = state.reminder_seq;
    if (displayedBySystem) {
      if (!(await readAppSettings()).notificationsEnabled) {
        await cancelFallNotifications(state);
        return;
      }
      // Android already rendered it. Persist the cursor so a later MQTT copy
      // or foreground transition cannot ring the same reminder again.
      await notifee.cancelNotification(FALL_NOTIFICATION_ID);
      if (sequence !== undefined && state.alert_id &&
          (saved.notified?.alertId !== state.alert_id || saved.notified.sequence < sequence)) {
        saved.notified = { alertId: state.alert_id, sequence };
        await save(saved);
      }
      return;
    }
    if (!notify || sequence === undefined || !state.alert_id ||
        (saved.notified?.alertId === state.alert_id && saved.notified.sequence >= sequence)) return;
    await cancelSystemFallNotification(state);
    if (await displayAlertNotification(text, FALL_NOTIFICATION_ID, notificationAlertData(state))) {
      saved.notified = { alertId: state.alert_id, sequence };
      await save(saved);
    }
  });
}

// Raw MQTT remains an immediate fallback if the coordinator is unavailable.
// A known active incident (including one acknowledged locally) already owns it.
export const receiveLegacyFall = (notify = true) => enqueue(async saved => {
  if (saved.state?.active) return false;
  const first = !saved.legacy;
  if (first) saved.legacyNotifiedAt = null;
  saved.legacy = true;
  saved.legacyBaseRevision = saved.state?.revision ?? -1;
  saved.legacyDismissed = false;
  await save(saved);
  updateUI(saved);
  if (first && notify && await displayAlertNotification(text, FALL_NOTIFICATION_ID, { type: 'FALL_ALERT' })) {
    saved.legacyNotifiedAt = Date.now();
    await save(saved);
  }
  return true;
});

export const prepareFallAcknowledgement = () => enqueue(async saved => {
  const state = saved.state;
  if (saved.legacy && state && !state.active) {
    // Raw "1" has no event ID. Never attach a pending acknowledgement to an
    // arbitrary future incident if the coordinator missed the raw event.
    throw new Error('alert-id-pending');
  }
  if (state?.active && state.alert_id && !acknowledged(saved)) {
    saved.pending.push({ device_id: state.device_id, alert_id: state.alert_id, revision: state.revision });
  }
  const legacy = saved.legacy;
  saved.legacy = false;
  saved.legacyDismissed = true;
  await save(saved); // Do not hide the alarm if persistence fails.
  updateUI(saved);
  await cancelFallNotifications(state);
  return legacy;
});

export type AlertPublisher = (topic: string, payload: string, qos?: 0 | 1) => boolean;
export const flushPendingFallAcknowledgements = (publish: AlertPublisher) => enqueue(async saved => {
  for (const ack of saved.pending) {
    // Keep on disk until the server's newer retained state confirms resolution.
    // A socket send succeeding is not a server acknowledgement.
    if (!publish(ALERT_ACK_TOPIC, JSON.stringify({ version: 1, ...ack }), 1)) break;
  }
});

export async function openFallNotification(data?: Record<string, unknown>) {
  if (data?.version !== undefined) {
    await receiveFallAlertState(data, false, 'fcm');
  } else {
    await enqueue(async saved => {
      // Opening a tray item never acknowledges it, and never undoes a locally
      // acknowledged alert. New-protocol messages also have revision guards.
      if (!saved.state && !saved.legacyDismissed) {
        saved.legacy = true;
        await save(saved);
      }
      updateUI(saved);
    });
  }
  await restoreFallAlert();
}

import { ingestLogs } from '../store/store';
import { eventToLog, parseDeviceEvent } from './events';
import { usesServerHistory } from '../config/historyApi';

export interface RemoteAlert {
  messageId?: string;
  sentTime?: number;
  data?: Record<string, unknown>;
  notification?: { title?: string; body?: string };
}

// The EC2 bridge only sends fall notifications over FCM (FALL_ALERT /
// FALL_RESOLVED, or a legacy untyped fall). Device state reaches the app
// through retained MQTT topics, never through FCM.
export function isFallMessageType(type: unknown) {
  return type === undefined || type === 'FALL_ALERT' || type === 'fall';
}

export async function recordBackgroundAlert(message: RemoteAlert) {
  // Preserve notification receipts as a local backup. In snapshot mode they
  // use a separate namespace and are not mixed into the server timeline.
  const serverHistory = usesServerHistory();
  const data = message.data;
  if (!isFallMessageType(data?.type)) return;
  if (data?.type === 'fall' && data.event_id && data.device_id && data.occurred_at) {
    const event = parseDeviceEvent(data);
    const log = eventToLog(event, 'fcm');
    await ingestLogs([{ ...log, id: serverHistory ? `receipt:fcm:${message.messageId ?? event.event_id}` : log.id }]);
    return;
  }
  const createdAt = message.sentTime ?? Date.now();
  const eventId = typeof data?.event_id === 'string' ? data.event_id : undefined;
  // Persist before the headless task is allowed to finish.
  await ingestLogs([{
    id: serverHistory ? `receipt:fcm:${message.messageId ?? eventId ?? `${createdAt}:${Math.random()}`}` :
      eventId ? `event:${eventId}` : message.messageId ? `fcm:${message.messageId}` : `fcm:${createdAt}:${Math.random()}`,
    source: 'fcm',
    createdAt,
    time: new Date(createdAt).toLocaleString('vi-VN'),
    message: message.notification?.body ?? (typeof data?.body === 'string' ? data.body : 'Phát hiện sự cố té ngã!'),
    type: 'danger',
  }]);
}

import { ingestLogs } from '../store/store';
import { eventToLog, parseDeviceEvent } from './events';

interface RemoteAlert {
  messageId?: string;
  sentTime?: number;
  data?: Record<string, unknown>;
  notification?: { title?: string; body?: string };
}
export async function recordBackgroundAlert(message: RemoteAlert) {
  const data = message.data;
  if (data?.type && data.event_id && data.device_id && data.occurred_at) {
    const event = parseDeviceEvent({
      ...data,
      power: data.power === 'true' || data.power === '1' ? true : data.power === 'false' || data.power === '0' ? false : data.power,
      connected: data.connected === 'true' || data.connected === '1' ? true : data.connected === 'false' || data.connected === '0' ? false : data.connected,
    });
    await ingestLogs([eventToLog(event)]);
    return;
  }
  if (data?.type === 'power_changed' || data?.type === 'radar_status') {
    throw new Error('State FCM event is missing required metadata');
  }
  const createdAt = message.sentTime ?? Date.now();
  const eventId = typeof data?.event_id === 'string' ? data.event_id : undefined;
  // Persist before the headless task is allowed to finish.
  await ingestLogs([{
    id: eventId ? `event:${eventId}` : message.messageId ? `fcm:${message.messageId}` : `fcm:${createdAt}:${Math.random()}`,
    createdAt,
    time: new Date(createdAt).toLocaleString('vi-VN'),
    message: message.notification?.body ?? (typeof data?.body === 'string' ? data.body : 'Phát hiện sự cố té ngã!'),
    type: 'danger',
  }]);
}

export function backgroundNotificationText(message: RemoteAlert) {
  let title = '⚠️ PHÁT HIỆN TÉ NGÃ!';
  let body = 'Hệ thống radar XM125 vừa ghi nhận sự cố bất thường.';
  if (message.data?.type === 'power_changed' || message.data?.type === 'radar_status') {
    title = message.data.type === 'power_changed' ? 'Trạng thái hệ thống' : 'Trạng thái radar';
    body = 'Hệ thống vừa nhận được cập nhật trạng thái.';
    try {
      const data = message.data;
      body = eventToLog(parseDeviceEvent({
        ...data,
        power: data.power === 'true' || data.power === '1' ? true : data.power === 'false' || data.power === '0' ? false : data.power,
        connected: data.connected === 'true' || data.connected === '1' ? true : data.connected === 'false' || data.connected === '0' ? false : data.connected,
      })).message;
    } catch { /* Invalid state payload must not produce a false fall alarm. */ }
  }
  return {
    title: message.notification?.title ?? title,
    body: message.notification?.body ?? (typeof message.data?.body === 'string' ? message.data.body : body),
  };
}

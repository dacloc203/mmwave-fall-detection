import type { LogItem } from '../store/systemSlice';

export interface DeviceEvent {
  event_id: string;
  device_id: string;
  occurred_at: string;
  type: 'power_changed' | 'radar_status' | 'fall';
  power?: boolean;
  connected?: boolean;
}
export function parseDeviceEvent(input: unknown, expectedDevice?: string): DeviceEvent {
  if (!input || typeof input !== 'object') throw new Error('Invalid event');
  const event = input as DeviceEvent;
  if (typeof event.event_id !== 'string' || !event.event_id || event.event_id.length > 256 ||
      typeof event.device_id !== 'string' || !event.device_id ||
      (expectedDevice && event.device_id !== expectedDevice) ||
      typeof event.occurred_at !== 'string' || !event.occurred_at.endsWith('Z') ||
      !Number.isFinite(Date.parse(event.occurred_at))) throw new Error('Invalid event identity/time');
  if (event.type === 'power_changed' && typeof event.power === 'boolean') return event;
  if (event.type === 'radar_status' && typeof event.connected === 'boolean') return event;
  if (event.type === 'fall') return event;
  throw new Error('Invalid event type/value');
}
export function eventToLog(event: DeviceEvent): LogItem {
  const createdAt = Date.parse(event.occurred_at);
  return {
    // event_id must be globally unique and identical across MQTT, FCM and API.
    id: `event:${event.event_id}`,
    createdAt,
    time: new Date(createdAt).toLocaleString('vi-VN'),
    type: event.type === 'fall' ? 'danger' : event.type === 'power_changed' && !event.power ? 'warning' : 'info',
    message: event.type === 'fall' ? 'Phát hiện sự cố té ngã!' :
      event.type === 'power_changed' ? (event.power ? 'Hệ thống đã khởi động' : 'Hệ thống đã tắt') :
      event.connected ? 'Radar đã kết nối' : 'Radar mất kết nối',
  };
}

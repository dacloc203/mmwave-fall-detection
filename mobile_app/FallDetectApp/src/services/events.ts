import type { LogItem } from '../store/systemSlice';
import { formatLogTime } from './logOrder';
import { networkLabel } from './network';

// MQTT/FCM events retain their contract independently of raw FastAPI rows.
export interface DeviceEvent {
  event_id: string;
  device_id: string;
  occurred_at: string;
  type: 'power_changed' | 'radar_status' | 'fall' | 'network_switch' | 'availability_changed';
  power?: boolean;
  connected?: boolean;
  network?: string;
  online?: boolean;
  sequence?: number;
}

export function parseEventTime(value: unknown): number {
  // A timezone is mandatory. Never reinterpret a naive server date as UTC.
  if (typeof value !== 'string' ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value) ||
      !Number.isFinite(Date.parse(value))) throw new Error('Invalid event time');
  return Date.parse(value);
}

export function parseDeviceEvent(input: unknown, expectedDevice?: string): DeviceEvent {
  if (!input || typeof input !== 'object') throw new Error('Invalid event');
  const event = input as DeviceEvent;
  if (typeof event.event_id !== 'string' || !event.event_id || event.event_id.length > 256 ||
      typeof event.device_id !== 'string' || !event.device_id ||
      (expectedDevice && event.device_id !== expectedDevice)) throw new Error('Invalid event identity/device');
  parseEventTime(event.occurred_at);
  if (event.type === 'power_changed' && typeof event.power === 'boolean') return event;
  if (event.type === 'radar_status' && typeof event.connected === 'boolean') return event;
  if (event.type === 'fall') return event;
  if (event.type === 'network_switch' && typeof event.network === 'string') return event;
  if (event.type === 'availability_changed' && typeof event.online === 'boolean') return event;
  throw new Error('Invalid event type/value');
}

export function parseApiEvent(input: unknown, deviceId: string): DeviceEvent {
  if (!input || typeof input !== 'object') throw new Error('Invalid API event');
  const row = input as Record<string, unknown>;
  if (typeof row.id !== 'string' || !row.id || row.id.length > 256 ||
      typeof row.topic !== 'string' || typeof row.payload !== 'string' ||
      typeof row.event_type !== 'string' ||
      (row.device_id !== undefined && row.device_id !== deviceId)) throw new Error('Invalid API event fields');
  parseEventTime(row.timestamp);
  const sequence = /^log_(\d+)$/.exec(row.id)?.[1];
  const event = {
    event_id: row.id, device_id: deviceId, occurred_at: row.timestamp as string,
    sequence: sequence && Number.isSafeInteger(Number(sequence)) ? Number(sequence) : undefined,
  };
  const payload = row.payload.trim();
  const powerPayload = payload.toUpperCase();
  const availability = payload.toLowerCase();
  // The current bridge incorrectly labels power=1 as SYSTEM_OFF. The actual
  // confirmed state topic/payload is authoritative, never a command topic.
  if (row.topic === 'system/power' && ['1', '0', 'ON', 'OFF', 'TRUE', 'FALSE'].includes(powerPayload)) {
    return { ...event, type: 'power_changed', power: ['1', 'ON', 'TRUE'].includes(powerPayload) };
  }
  if (row.topic === 'radar/fall_alert' && payload === '1') return { ...event, type: 'fall' };
  if (row.topic === 'system/radar_status' && ['connected', 'disconnected'].includes(payload)) {
    return { ...event, type: 'radar_status', connected: payload === 'connected' };
  }
  if (row.topic === 'system/network' && payload) {
    return { ...event, type: 'network_switch', network: payload };
  }
  if (row.topic === 'system/availability' && ['online', 'offline'].includes(availability)) {
    return { ...event, type: 'availability_changed', online: availability === 'online' };
  }
  throw new Error('Unsupported API event topic/payload');
}

export function eventToLog(event: DeviceEvent, source?: LogItem['source']): LogItem {
  const createdAt = parseEventTime(event.occurred_at);
  return {
    id: `event:${event.event_id}`,
    createdAt, sequence: event.sequence, source,
    time: formatLogTime(createdAt),
    kind: event.type === 'availability_changed' ? 'availability_changed' : undefined,
    type: event.type === 'fall' ? 'danger' :
      (event.type === 'power_changed' && !event.power) || (event.type === 'availability_changed' && !event.online) ? 'warning' : 'info',
    message: event.type === 'fall' ? 'Phát hiện sự cố té ngã!' :
      event.type === 'power_changed' ? (event.power ? 'Đã bật chế độ giám sát' : 'Đã tạm dừng giám sát') :
      event.type === 'network_switch' ? `Thiết bị xác nhận mạng: ${networkLabel(event.network!)}` :
      event.type === 'availability_changed' ? availabilityMessage(event.online!) :
      event.connected ? 'Radar đã kết nối' : 'Radar mất kết nối',
  };
}

export function availabilityMessage(online: boolean): string {
  return online ? 'Thiết bị đã kết nối với máy chủ' : 'Thiết bị mất kết nối, chưa xác nhận được nguồn cấp';
}

export function parseApiSnapshotRows(rows: unknown[], deviceId: string): { logs: LogItem[]; skippedRows: number } {
  const logs: LogItem[] = [];
  let skippedRows = 0;
  for (const row of rows) {
    try {
      logs.push(eventToLog(parseApiEvent(row, deviceId), 'server'));
    } catch {
      // The snapshot API returns raw broker traffic. One invalid test payload,
      // foreign row or unsupported signal must not hide unrelated valid falls.
      // No cursor is advanced: corrected rows can be imported on the next poll.
      skippedRows++;
    }
  }
  return { logs, skippedRows };
}

import { parseEventTime } from './events';

export const ALERT_STATE_TOPIC = 'system/alert_state';
export const ALERT_REMINDER_TOPIC = 'system/alert_reminder';
export const ALERT_ACK_TOPIC = 'app/control/alert_ack';
export const FALL_NOTIFICATION_ID = 'active-fall-alert';

export interface FallAlertState {
  version: 1;
  device_id: string;
  alert_id: string | null;
  active: boolean;
  revision: number;
  occurred_at: string | null;
  updated_at: string;
  reminder_seq?: number;
}

export interface FallAlertAcknowledgement {
  device_id: string;
  alert_id: string;
  revision: number;
}

function integer(value: unknown): number {
  if (typeof value === 'string' && /^\d+$/.test(value)) value = Number(value);
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0) {
    throw new Error('Invalid alert sequence/revision');
  }
  return value;
}

// One contract for MQTT JSON, FCM string data, notification taps and disk.
export function parseFallAlertState(input: unknown, deviceId: string): FallAlertState {
  if (!input || typeof input !== 'object') throw new Error('Invalid alert state');
  const value = input as Record<string, unknown>;
  if (integer(value.version) !== 1 || value.device_id !== deviceId) throw new Error('Invalid alert version/device');
  const active = value.active === true || value.active === '1' || value.active === 'true' ? true :
    value.active === false || value.active === '0' || value.active === 'false' ? false : null;
  if (active === null) throw new Error('Invalid alert activity');
  const revision = integer(value.revision);
  const alertId = value.alert_id === '' || value.alert_id === null ? null : value.alert_id;
  if (alertId !== null && (typeof alertId !== 'string' || !alertId || alertId.length > 128)) {
    throw new Error('Invalid alert ID');
  }
  if (alertId === null && (active || revision !== 0)) throw new Error('Missing alert ID');
  if (alertId !== null && revision === 0) throw new Error('Missing alert revision');
  parseEventTime(value.updated_at);
  const occurredAt = alertId === null ? null : value.occurred_at;
  if (alertId !== null) parseEventTime(occurredAt);
  const reminderSeq = value.reminder_seq === undefined ? undefined : integer(value.reminder_seq);
  return {
    version: 1, device_id: deviceId, alert_id: alertId as string | null, active, revision,
    occurred_at: occurredAt as string | null, updated_at: value.updated_at as string,
    ...(reminderSeq === undefined ? {} : { reminder_seq: reminderSeq }),
  };
}

export function notificationAlertData(state: FallAlertState): Record<string, string> {
  return {
    type: state.active ? 'FALL_ALERT' : 'FALL_RESOLVED', version: '1',
    device_id: state.device_id, alert_id: state.alert_id ?? '',
    active: state.active ? '1' : '0', revision: String(state.revision),
    occurred_at: state.occurred_at ?? '', updated_at: state.updated_at,
    ...(state.reminder_seq === undefined ? {} : { reminder_seq: String(state.reminder_seq) }),
  };
}

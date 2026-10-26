import { initializeHistory, store } from '../store/store';
import { addLog } from '../store/systemSlice';
import { flushLogWrites } from '../storage/logStorage';

interface RemoteAlert {
  messageId?: string;
  sentTime?: number;
  data?: Record<string, unknown>;
  notification?: { title?: string; body?: string };
}
export async function recordBackgroundAlert(message: RemoteAlert) {
  await initializeHistory();
  const data = message.data;
  const createdAt = message.sentTime ?? Date.now();
  const eventId = typeof data?.event_id === 'string' ? data.event_id : undefined;
  store.dispatch(addLog({
    id: eventId ? `event:${eventId}` : message.messageId ? `fcm:${message.messageId}` : `fcm:${createdAt}:${Math.random()}`,
    createdAt,
    time: new Date(createdAt).toLocaleString('vi-VN'),
    message: message.notification?.body ?? (typeof data?.body === 'string' ? data.body : 'Phát hiện sự cố té ngã!'),
    type: 'danger',
  }));
  // Headless handlers must finish writing before Android can terminate them.
  await flushLogWrites();
}

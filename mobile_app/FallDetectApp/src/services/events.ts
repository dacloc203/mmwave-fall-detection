import type { LogItem } from '../store/systemSlice';

// 1. Cập nhật Interface khớp với JSON trả về từ FastAPI
export interface ApiEvent {
  id: string;
  topic: string;
  payload: string;
  event_type: string;
  timestamp: string;
}

export function parseDeviceEvent(input: unknown, expectedDevice?: string): ApiEvent {
  if (!input || typeof input !== 'object') throw new Error('Invalid event');
  const event = input as ApiEvent;

  // 2. Kiểm tra tính hợp lệ dựa trên cấu trúc trường dữ liệu mới
  if (typeof event.id !== 'string' || !event.id ||
      typeof event.timestamp !== 'string' || !event.timestamp.endsWith('Z') ||
      !Number.isFinite(Date.parse(event.timestamp))) {
    throw new Error('Invalid event identity/time');
  }

  return event;
}

export function eventToLog(event: ApiEvent): LogItem {
  const createdAt = Date.parse(event.timestamp);
  
  let type: 'danger' | 'warning' | 'info' = 'info';
  let message = 'Sự kiện không xác định';

  // 3. Phân loại sự kiện dựa trên event_type từ server
  if (event.event_type === 'FALL_DETECTED') {
    type = 'danger';
    message = 'Phát hiện sự cố té ngã!';
  } else if (event.event_type === 'SYSTEM_ON') {
    type = 'info';
    message = 'Hệ thống đã khởi động';
  } else if (event.event_type === 'SYSTEM_OFF') {
    type = 'warning';
    message = 'Hệ thống đã tắt';
  } else if (event.event_type === 'NETWORK_SWITCH') {
    type = 'info';
    message = `Chuyển đổi mạng: ${event.payload}`;
  }

  return {
    // Ghép tiền tố để tạo ID duy nhất cho giao diện
    id: `event:${event.id}`,
    createdAt,
    time: new Date(createdAt).toLocaleString('vi-VN'),
    type,
    message,
  };
}
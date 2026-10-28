import { historyApiConfig, HistoryApiConfig } from '../config/historyApi';
import { store, initializeHistory, ingestLogs } from '../store/store';
import { setServerSync } from '../store/systemSlice';
import { readHistoryCursor, writeHistoryCursor } from '../storage/logStorage';
import { eventToLog, parseDeviceEvent } from './events';

const inFlight = new WeakMap<typeof store, Promise<void>>();

export function syncHistory(config: HistoryApiConfig = historyApiConfig, target = store): Promise<void> {
  const running = inFlight.get(target);
  if (running) return running;
  const operation = synchronize(config, target).finally(() => inFlight.delete(target));
  inFlight.set(target, operation);
  return operation;
}

async function synchronize(config: HistoryApiConfig, target: typeof store) {
  if (!config.baseUrl && !config.deviceId) {
    target.dispatch(setServerSync('unconfigured'));
    return;
  }
  try {
    const base = new URL(config.baseUrl);
    
    // Tạm thời gỡ bỏ base.protocol !== 'https:' để tương thích với http://15.134.228.181:5000
    if (base.username || base.password || base.search || base.hash ||
        !/^[a-zA-Z0-9_-]{1,128}$/.test(config.deviceId)) throw new Error('Invalid history API configuration');
    
    const token = await config.getAccessToken();
    if (!token) {
      target.dispatch(setServerSync('auth-required'));
      return;
    }
    
    await initializeHistory(target);
    target.dispatch(setServerSync('syncing'));
    const baseUrl = config.baseUrl.replace(/\/+$/, '');
    
    // Đổi endpoint trỏ thẳng vào API FastAPI của hệ thống
    const url = `${baseUrl}/api/v1/logs?device_id=${encodeURIComponent(config.deviceId)}&limit=50`;
    
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    let body;
    
    try {
      const response = await fetch(url, {
        // Gửi token xác thực
        headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' },
        signal: controller.signal,
      });
      
      if (response.status === 401 || response.status === 403) {
        target.dispatch(setServerSync('auth-required'));
        return;
      }
      if (!response.ok) throw new Error('History API failed');
      
      body = await response.json();
    } finally {
      clearTimeout(timeout);
    }

    // Xác thực cấu trúc JSON trả về từ FastAPI (status: "success", data: [...])
    if (!body || body.status !== 'success' || !Array.isArray(body.data)) {
        throw new Error('Invalid history response format from FastAPI');
    }

    // Đưa toàn bộ mảng dữ liệu qua bộ lọc parseDeviceEvent hiện tại của App
    const logs = body.data.map((event: unknown) => eventToLog(parseDeviceEvent(event, config.deviceId)));
    await ingestLogs(logs, target);
    
    target.dispatch(setServerSync('ready'));
    
  } catch (error) {
    console.error('❌ CHI TIẾT LỖI ĐỒNG BỘ:', error); // Thêm dòng này để xem lỗi
    target.dispatch(setServerSync('error'));
  }
}
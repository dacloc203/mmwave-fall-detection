import Paho from 'paho-mqtt';
import { AppState } from 'react-native';
import { store } from '../store/store';
import { addLog, setSystemPower, setRadarConnection, setBrokerConnection, invalidateDeviceState, setDeviceOnline, setNetworkType, setRequestedNetwork, expireNetworkRequest } from '../store/systemSlice';

import { availabilityMessage } from './events';
import { usesServerHistory } from '../config/historyApi';
import { scheduleHistorySync, cancelScheduledHistorySync } from './historySync';
import { NetworkRequest, NetworkType, parseNetwork, networkLabel } from './network';
import { formatLogTime } from './logOrder';
import { monotonicTime } from './clock';
import { ALERT_STATE_TOPIC, ALERT_REMINDER_TOPIC } from './alertProtocol';
import { receiveFallAlertState, receiveLegacyFall, prepareFallAcknowledgement, flushPendingFallAcknowledgements } from './fallAlerts';
// THAY BẰNG IP PUBLIC MÁY CHỦ AWS CỦA BẠN (Ví dụ: '13.229.15.xx')
const MQTT_BROKER = '15.134.228.181'; 
const MQTT_PORT = 9001; // Dùng port WebSockets
const CLIENT_ID = `app_${Math.random().toString(16).substring(2, 8)}`;

const client = new Paho.Client(MQTT_BROKER, MQTT_PORT, CLIENT_ID) as Paho.Client & {
  onConnected?: () => void;
};
let connecting = false;
let desiredConnection = false;

function subscribeToState() {
  store.dispatch(invalidateDeviceState());
  client.subscribe('system/#', { qos: 1 });
  client.subscribe('radar/#', { qos: 1 });
  void retryFallAcknowledgements();
}

export const connectMQTT = () => {
  desiredConnection = true;
  if (client.isConnected()) {
    subscribeToState(); // Re-subscription requests the broker's retained snapshots.
    return;
  }
  if (connecting) return;
  connecting = true;
  client.onConnected = () => {
    connecting = false;
    if (!desiredConnection) {
      client.disconnect();
      return;
    }
    store.dispatch(setBrokerConnection(true));
    subscribeToState();
  };
  client.onConnectionLost = (responseObject) => {
    if (responseObject.errorCode !== 0) {
      console.log("Mất kết nối MQTT:", responseObject.errorMessage);
      connecting = true; // Paho owns reconnection after an established connection.
      store.dispatch(setBrokerConnection(false)); // <-- Báo App mất mạng
    }
  };

  client.onMessageArrived = (message) => {
    const topic = message.destinationName;
    const payload = message.payloadString;
    
    console.log(`Nhận tín hiệu [${topic}]: ${payload}`);

    // Xử lý các kịch bản từ phần cứng gửi lên
    if (topic === ALERT_STATE_TOPIC || topic === ALERT_REMINDER_TOPIC) {
      if (topic === ALERT_REMINDER_TOPIC && message.retained) return;
      try {
        return receiveFallAlertState(JSON.parse(payload), topic === ALERT_REMINDER_TOPIC && AppState.currentState === 'active')
          .then(() => retryFallAcknowledgements())
          .catch(error => console.warn('Không thể cập nhật cảnh báo:', error));
      } catch (error) {
        console.warn('Bản tin cảnh báo không hợp lệ:', error);
      }
    }
    else if (topic === 'system/availability') {
      if (payload !== 'online' && payload !== 'offline') return;
      const previousOnline = store.getState().system.deviceOnline;
      const wasOffline = previousOnline === false;
      const online = payload === 'online';
      store.dispatch(setDeviceOnline(online));
      if (!message.retained) {
        if (usesServerHistory()) scheduleHistorySync();
        else if (previousOnline !== online && (!online || wasOffline)) {
          const createdAt = Date.now();
          store.dispatch(addLog({
            id: `mqtt:availability:${createdAt}:${Math.random()}`, createdAt,
            source: 'mqtt', kind: 'availability_changed', time: formatLogTime(createdAt),
            message: availabilityMessage(online), type: online ? 'info' : 'warning',
          }));
        }
      }
      if (wasOffline && payload === 'online') {
        client.subscribe('system/power', { qos: 1 });
        client.subscribe('system/radar_status', { qos: 1 });
        client.subscribe('system/network', { qos: 1 });
      }
    }
    else if (topic === 'system/power') {
      if (store.getState().system.deviceOnline === false) return;
      if (payload !== '1' && payload !== '0') return;
      const previousPower = store.getState().system.isSystemOn;
      const isOn = payload === '1';
      store.dispatch(setSystemPower(isOn));

      if (!message.retained && usesServerHistory()) scheduleHistorySync();
      if (!usesServerHistory() && !message.retained && previousPower !== null && previousPower !== isOn) store.dispatch(addLog({
        id: Date.now().toString() + Math.random().toString(36).substr(2, 5),
        time: new Date().toLocaleString('vi-VN'),
        message: isOn ? 'Đã bật chế độ giám sát' : 'Đã tạm dừng giám sát',
        type: isOn ? 'info' : 'warning'
      }));
    } 
    else if (topic === 'system/network') {
      if (store.getState().system.deviceOnline === false) return;
      const network = parseNetwork(payload);
      if (!network) return;
      const previous = store.getState().system.networkType;
      store.dispatch(setNetworkType(network));
      if (!message.retained) {
        if (usesServerHistory()) scheduleHistorySync();
        else if (previous !== network) {
          const createdAt = Date.now();
          store.dispatch(addLog({
            id: `mqtt:network:${createdAt}:${Math.random()}`, createdAt,
            source: 'mqtt', time: formatLogTime(createdAt),
            message: `Thiết bị xác nhận mạng: ${networkLabel(network)}`, type: 'info',
          }));
        }
      }
    }
    else if (topic === 'system/radar_status') {
      if (store.getState().system.deviceOnline === false) return;
      if (payload === 'connected' || payload === 'disconnected') {
        store.dispatch(setRadarConnection(payload === 'connected'));
        if (!message.retained && usesServerHistory()) scheduleHistorySync();
      }
    }
    else if (topic === 'radar/fall_alert' && payload === '1' && !message.retained) {
      if (usesServerHistory()) scheduleHistorySync();
      return receiveLegacyFall(AppState.currentState === 'active').then(legacy => {
        if (legacy) store.dispatch(addLog({
          id: Date.now().toString() + Math.random().toString(36).substr(2, 5),
          time: new Date().toLocaleString('vi-VN'),
          message: 'Phát hiện sự cố té ngã!', type: 'danger', source: 'mqtt',
        }));
      }).catch(error => console.warn('Không thể lưu/hiển thị cảnh báo:', error));
    }
  };
  try {
    client.connect({
      reconnect: true,
      onFailure: err => {
        connecting = false;
        store.dispatch(setBrokerConnection(false));
        console.warn('Không thể kết nối MQTT:', err.errorMessage);
      },
    });
  } catch (error) {
    connecting = false;
    store.dispatch(setBrokerConnection(false));
    console.warn('Không thể khởi tạo MQTT:', error);
  }
};

export const disconnectMQTT = () => {
  cancelScheduledHistorySync();
  desiredConnection = false;
  if (connecting || client.isConnected()) {
    try { client.disconnect(); } catch { /* No active socket remains. */ }
  }
  connecting = false;
  if (networkRequestTimer) clearTimeout(networkRequestTimer);
  networkRequestTimer = undefined;
  store.dispatch(setBrokerConnection(false));
};

// Hàm hỗ trợ gửi lệnh điều khiển từ App xuống Mạch
export const publishMessage = (topic: string, message: string, qos: 0 | 1 = 0) => {
  if (!client.isConnected()) return false;
  try {
    const mqttMessage = new Paho.Message(message);
    mqttMessage.destinationName = topic;
    mqttMessage.qos = qos;
    mqttMessage.retained = false;
    client.send(mqttMessage);
    return true;
  } catch (error) {
    console.warn('Không thể gửi yêu cầu MQTT:', error);
    return false;
  }
};

export async function retryFallAcknowledgements() {
  try { await flushPendingFallAcknowledgements(publishMessage); }
  catch (error) { console.warn('Chưa gửi được xác nhận cảnh báo:', error); }
}

export async function acknowledgeFallAlert() {
  const legacy = await prepareFallAcknowledgement();
  if (legacy) publishMessage('app/control/alert', 'dismiss');
  await retryFallAcknowledgements();
}

// Thời gian chờ Pi xác nhận đường mạng mới trên system/network. Về Wi-Fi chỉ
// mất vài giây; bật module SIM, quay số PPP và nối lại MQTT có thể tới vài phút.
export const NETWORK_CONFIRM_TIMEOUT_MS: Record<NetworkType, number> = { wifi: 45000, sim: 180000 };
let networkRequestTimer: ReturnType<typeof setTimeout> | undefined;

function localRequestTime() {
  const deviceTime = Date.now();
  const sample = store.getState().system.serverClockSample;
  // Only use a recent, reliable clock comparison for the local request time.
  // Actual API event timestamps are never shifted to hide a clock error.
  const elapsedNow = monotonicTime();
  const elapsed = elapsedNow !== null && sample?.monotonicAt !== undefined ? elapsedNow - sample.monotonicAt : null;
  const serverReference = sample?.offsetMs !== null && sample?.offsetMs !== undefined &&
    elapsed !== null && elapsed >= 0 && elapsed < 300000
    ? sample.deviceTime + sample.offsetMs + elapsed : null;
  // Extrapolate with the monotonic clock so enabling automatic Android time
  // between sync and button press does not apply the old clock offset twice.
  return { deviceTime, createdAt: serverReference ?? deviceTime, timeBasis: serverReference === null ? 'device' as const : 'server-estimate' as const };
}

function addNetworkRequestLog(message: string, type: 'info' | 'warning') {
  const { deviceTime, createdAt, timeBasis } = localRequestTime();
  store.dispatch(addLog({
    id: `request:network:${deviceTime}:${Math.random()}`, createdAt,
    source: 'app', kind: 'network_request', timeBasis,
    time: formatLogTime(createdAt), type, message,
  }));
}

/** Lệnh cho Pi (app/control/network):
 * - 'wifi': về Wi-Fi ngay nếu Internet qua Wi-Fi đang tốt, sau đó tự động; nếu chưa tốt, Pi bỏ qua lệnh.
 * - 'sim': giữ mạng 4G cho tới khi có lệnh khác.
 * - 'auto': Wi-Fi ưu tiên, tự chuyển 4G khi mất Internet và quay lại khi Wi-Fi ổn định 30 giây. */
export function requestNetworkChange(network: NetworkRequest): boolean {
  const state = store.getState().system;
  if (!state.brokerConnected || state.deviceOnline === false) return false;
  if (!publishMessage('app/control/network', network)) return false;
  if (networkRequestTimer) clearTimeout(networkRequestTimer);
  networkRequestTimer = undefined;
  // 'auto' không có đích cố định; nếu đã ở sẵn mạng được chọn thì Pi không
  // gửi system/network mới, nên không chờ xác nhận trong hai trường hợp này.
  const awaited = network !== 'auto' && network !== state.networkType ? network : null;
  store.dispatch(setRequestedNetwork(awaited));
  addNetworkRequestLog(`Yêu cầu chuyển mạng: ${networkLabel(network)}`, 'info');
  if (awaited) {
    const timeout = NETWORK_CONFIRM_TIMEOUT_MS[awaited];
    networkRequestTimer = setTimeout(() => {
      networkRequestTimer = undefined;
      if (store.getState().system.requestedNetwork !== awaited) return;
      store.dispatch(expireNetworkRequest(awaited));
      addNetworkRequestLog(`Thiết bị chưa chuyển sang ${networkLabel(awaited)} sau ${timeout / 1000} giây`, 'warning');
    }, timeout);
  }
  return true;
}

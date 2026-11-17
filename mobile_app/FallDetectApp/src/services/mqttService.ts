import Paho from 'paho-mqtt';
import { store } from '../store/store';
import { setFallAlert, addLog, setSystemPower, setRadarConnection, setBrokerConnection, setDeviceOnline, setSimStatus } from '../store/systemSlice';
import { IotTracker } from './iotProtocol';

import notifee, { AndroidImportance } from '@notifee/react-native';
// THAY BẰNG IP PUBLIC MÁY CHỦ AWS CỦA BẠN (Ví dụ: '13.229.15.xx')
const MQTT_BROKER = '15.134.228.181'; 
const MQTT_PORT = 9001; // Dùng port WebSockets
const CLIENT_ID = `app_${Math.random().toString(16).substring(2, 8)}`;

const client = new Paho.Client(MQTT_BROKER, MQTT_PORT, CLIENT_ID);
const tracker = new IotTracker();
let healthTimer: ReturnType<typeof setInterval> | undefined;
let connecting = false;
let running = false;
let subscribed = false;

const triggerFallNotification = async () => {
  // Tạo kênh cảnh báo khẩn cấp (Bắt buộc trên Android)
  const channelId = await notifee.createChannel({
    id: 'critical_alert',
    name: 'Cảnh báo khẩn cấp',
    importance: AndroidImportance.HIGH,
    sound: 'default',
    vibration: true,
    vibrationPattern: [300, 500, 300, 500], // Tạo nhịp rung mạnh và chớp nhoáng
  });

  // Đẩy thông báo lên màn hình khóa/trung tâm thông báo
  await notifee.displayNotification({
    title: '⚠️ PHÁT HIỆN TÉ NGÃ!',
    body: 'Hệ thống radar XM125 vừa ghi nhận sự cố bất thường.',
    android: {
      channelId,
      importance: AndroidImportance.HIGH,
      color: '#E74C3C', 
      pressAction: {
        id: 'default', // Bấm vào thông báo sẽ tự động mở lại App
      },
    },
  });
};

export const connectMQTT = () => {
  if (running || client.isConnected() || connecting) return;
  running = true;
  connecting = true;
  if (healthTimer) clearInterval(healthTimer);
  healthTimer = setInterval(() => {
    if (!tracker.fresh(Date.now())) store.dispatch(setDeviceOnline(false));
  }, 1000);
  client.onConnectionLost = (responseObject) => {
    connecting = false;
    subscribed = false;
    tracker.disconnected();
    store.dispatch(setDeviceOnline(false));
    if (responseObject.errorCode !== 0) {
      console.log("Mất kết nối MQTT:", responseObject.errorMessage);
      store.dispatch(setRadarConnection(false)); // Cập nhật giao diện: Mất tín hiệu
      store.dispatch(setBrokerConnection(false)); // <-- Báo App mất mạng
    }
  };

  client.onMessageArrived = (message) => {
    const topic = message.destinationName;
    const payload = message.payloadString;
    
    console.log(`Nhận tín hiệu [${topic}]: ${payload}`);

    // Xử lý các kịch bản từ phần cứng gửi lên
    if (topic === 'system/heartbeat') {
      const heartbeat = tracker.heartbeat(payload, Date.now(), message.retained);
      if (!heartbeat) return;
      store.dispatch(setDeviceOnline(true));
      store.dispatch(setSystemPower(heartbeat.system_on));
      store.dispatch(setRadarConnection(heartbeat.system_on && heartbeat.radar_connected));
      store.dispatch(setSimStatus({ configured: heartbeat.sim != null,
        running: heartbeat.sim?.running === true, stage: heartbeat.sim?.stage ?? 'unconfigured' }));
    }
    else if (topic === 'system/availability') {
      const online = tracker.availability(payload, Date.now());
      if (online !== null) store.dispatch(setDeviceOnline(online));
    }
    else if (topic === 'system/alert_state') {
      const active = tracker.bridgeState(payload);
      if (active !== null) {
        const wasActive = store.getState().system.hasFallen;
        store.dispatch(setFallAlert(active));
        if (active && !wasActive && !message.retained) {
          triggerFallNotification().catch(error => console.warn('Không hiện được thông báo ngã:', error));
        }
      }
    }
    else if (topic === 'system/power') {
      const isOn = payload === '1';
      const changed = store.getState().system.isSystemOn !== isOn;
      store.dispatch(setSystemPower(isOn));

      if (changed) store.dispatch(addLog({
        id: Date.now().toString() + Math.random().toString(36).substr(2, 5),
        time: new Date().toLocaleTimeString('vi-VN'),
        message: isOn ? 'Hệ thống đã khởi động' : 'Hệ thống đã tắt',
        type: isOn ? 'info' : 'warning'
      }));
    } 
    else if (topic === 'system/radar_status') {
      store.dispatch(setRadarConnection(payload === 'connected' && tracker.fresh(Date.now())));
    }
    else if (topic === 'radar/fall_alert' && tracker.acceptFall(payload, store.getState().system.hasFallen, message.retained)) {
      store.dispatch(setFallAlert(true));
      store.dispatch(addLog({
        id: Date.now().toString() + Math.random().toString(36).substr(2, 5),
        time: new Date().toLocaleTimeString('vi-VN'),
        message: 'Phát hiện sự cố té ngã!',
        type: 'danger'
      }));
      
      // GỌI HÀM THÔNG BÁO TẠI ĐÂY (Nằm gọn bên trong khối điều kiện này)
      triggerFallNotification().catch(error => console.warn('Không hiện được thông báo ngã:', error));
    }
  };
  const connected = () => {
    if (!running) { client.disconnect(); return; }
    if (subscribed) return;
    connecting = false;
    subscribed = true;
    store.dispatch(setBrokerConnection(true));
    client.subscribe('system/#', { qos: 1 });
    client.subscribe('radar/#', { qos: 1 });
  };
  client.onConnected = connected;
  client.connect({
    reconnect: true,
    keepAliveInterval: 15,
    onSuccess: connected,
    onFailure: (err) => {
      connecting = false;
      tracker.disconnected();
      store.dispatch(setDeviceOnline(false));
      console.log("Lỗi kết nối MQTT:", err.errorMessage);
      store.dispatch(setBrokerConnection(false)); // <-- Báo App lỗi mạng
    }
  });
};

// Hàm hỗ trợ gửi lệnh điều khiển từ App xuống Mạch
export const publishMessage = (topic: string, message: string) => {
  if (topic === 'app/control/alert' && message === 'dismiss') tracker.dismiss();
  if (client.isConnected()) {
    const mqttMessage = new Paho.Message(message);
    mqttMessage.destinationName = topic;
    mqttMessage.qos = 1;
    mqttMessage.retained = false;
    try { client.send(mqttMessage); return true; }
    catch (error) { console.warn('Chưa gửi được lệnh tới Pi:', error); }
  }
  return false;
};

export const disconnectMQTT = () => {
  if (healthTimer) clearInterval(healthTimer);
  healthTimer = undefined;
  connecting = false;
  running = false;
  subscribed = false;
  tracker.disconnected();
  store.dispatch(setDeviceOnline(false));
  store.dispatch(setBrokerConnection(false));
  try { client.disconnect(); } catch { /* No transport exists if connect failed early. */ }
};

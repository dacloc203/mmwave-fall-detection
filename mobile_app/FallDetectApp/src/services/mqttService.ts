import Paho from 'paho-mqtt';
import { store } from '../store/store';
import { setFallAlert, addLog, setSystemPower, setRadarConnection, setBrokerConnection } from '../store/systemSlice';

import notifee, { AndroidImportance } from '@notifee/react-native';
// THAY BẰNG IP PUBLIC MÁY CHỦ AWS CỦA BẠN (Ví dụ: '13.229.15.xx')
const MQTT_BROKER = '15.134.228.181'; 
const MQTT_PORT = 9001; // Dùng port WebSockets
const CLIENT_ID = `app_${Math.random().toString(16).substring(2, 8)}`;

const client = new Paho.Client(MQTT_BROKER, MQTT_PORT, CLIENT_ID);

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
  client.onConnectionLost = (responseObject) => {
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
    if (topic === 'system/power') {
      const isOn = payload === '1';
      store.dispatch(setSystemPower(isOn));

      store.dispatch(addLog({
        id: Date.now().toString() + Math.random().toString(36).substr(2, 5),
        time: new Date().toLocaleTimeString('vi-VN'),
        message: isOn ? 'Hệ thống đã khởi động' : 'Hệ thống đã tắt',
        type: isOn ? 'info' : 'warning'
      }));
    } 
    else if (topic === 'system/radar_status') {
      store.dispatch(setRadarConnection(payload === 'connected'));
    }
    else if (topic === 'radar/fall_alert' && payload === '1') {
      store.dispatch(setFallAlert(true));
      store.dispatch(addLog({
        id: Date.now().toString() + Math.random().toString(36).substr(2, 5),
        time: new Date().toLocaleTimeString('vi-VN'),
        message: 'Phát hiện sự cố té ngã!',
        type: 'danger'
      }));
      
      // GỌI HÀM THÔNG BÁO TẠI ĐÂY (Nằm gọn bên trong khối điều kiện này)
      triggerFallNotification();
    }
  };
  client.connect({
    onSuccess: () => {
      console.log("Đã kết nối tới AWS Broker thành công!");
      store.dispatch(setBrokerConnection(true)); // <-- Báo App đã online
      client.subscribe('system/#');
      client.subscribe('radar/#');
    },
    onFailure: (err) => {
      console.log("Lỗi kết nối MQTT:", err.errorMessage);
      store.dispatch(setBrokerConnection(false)); // <-- Báo App lỗi mạng
    }
  });
};

// Hàm hỗ trợ gửi lệnh điều khiển từ App xuống Mạch
export const publishMessage = (topic: string, message: string) => {
  if (client.isConnected()) {
    const mqttMessage = new Paho.Message(message);
    mqttMessage.destinationName = topic;
    client.send(mqttMessage);
  }
};
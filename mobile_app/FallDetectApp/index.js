import { AppRegistry } from 'react-native';
import App from './App';
import { name as appName } from './app.json';

// Phải import app cốt lõi của Firebase trước
import '@react-native-firebase/app'; 
import {
  getMessaging,
  setBackgroundMessageHandler,
} from '@react-native-firebase/messaging';
import { recordBackgroundAlert } from './src/services/backgroundAlerts';
import notifee, { AndroidImportance } from '@notifee/react-native';

setBackgroundMessageHandler(getMessaging(), async remoteMessage => {
  try {
    await recordBackgroundAlert(remoteMessage);
  } catch (error) {
    console.warn('Không thể lưu cảnh báo nền:', error);
  }

  const channelId = await notifee.createChannel({
    id: 'critical_alert',
    name: 'Cảnh báo khẩn cấp',
    importance: AndroidImportance.HIGH,
    sound: 'default',
    vibration: true,
    vibrationPattern: [300, 500, 300, 500],
  });

  await notifee.displayNotification({
    title: remoteMessage.notification?.title || '⚠️ PHÁT HIỆN TÉ NGÃ!',
    body: remoteMessage.notification?.body || 'Hệ thống radar XM125 vừa ghi nhận sự cố bất thường.',
    android: {
      channelId,
      importance: AndroidImportance.HIGH,
      color: '#E74C3C',
      pressAction: {
        id: 'default',
      },
    },
  });
});

AppRegistry.registerComponent(appName, () => App);

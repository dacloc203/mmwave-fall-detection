import { AppRegistry } from 'react-native';
import App from './App';
import { name as appName } from './app.json';

// Phải import app cốt lõi của Firebase trước
import '@react-native-firebase/app'; 
import {
  getMessaging,
  setBackgroundMessageHandler,
} from '@react-native-firebase/messaging';
import { recordBackgroundAlert, backgroundNotificationText } from './src/services/backgroundAlerts';
import notifee from '@notifee/react-native';
import { readAppSettings } from './src/storage/settingsStorage';
import { displayAlertNotification } from './src/services/notifications';

setBackgroundMessageHandler(getMessaging(), async remoteMessage => {
  try {
    await recordBackgroundAlert(remoteMessage);
  } catch (error) {
    console.warn('Không thể lưu cảnh báo nền:', error);
  }

  try {
    if (!(await readAppSettings()).notificationsEnabled) {
      await notifee.cancelAllNotifications();
      return;
    }
    // notification payloads are already displayed by Android/iOS in the
    // background. Only render data-only messages here, avoiding double alerts.
    if (remoteMessage.notification) return;
    await displayAlertNotification(backgroundNotificationText(remoteMessage));
  } catch (error) {
    console.warn('Không thể hiển thị cảnh báo nền:', error);
  }
});

AppRegistry.registerComponent(appName, () => App);

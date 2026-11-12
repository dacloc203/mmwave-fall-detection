import { AppRegistry } from 'react-native';
import App from './App';
import { name as appName } from './app.json';

// Phải import app cốt lõi của Firebase trước
import '@react-native-firebase/app'; 
import {
  getMessaging,
  setBackgroundMessageHandler,
} from '@react-native-firebase/messaging';
import { handleRemoteAlert, registerBackgroundNotificationPress } from './src/services/remoteAlerts';

registerBackgroundNotificationPress();

setBackgroundMessageHandler(getMessaging(), async remoteMessage => {
  try {
    await handleRemoteAlert(remoteMessage, true);
  } catch (error) {
    console.warn('Không thể hiển thị cảnh báo nền:', error);
  }
});

AppRegistry.registerComponent(appName, () => App);

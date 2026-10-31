import { GestureHandlerRootView } from 'react-native-gesture-handler';
import React, { useEffect } from 'react';
import { syncHistory, cancelScheduledHistorySync } from './src/services/historySync';
import { historyApiConfig } from './src/config/historyApi';
import { AppState } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { NavigationContainer } from '@react-navigation/native';
import AppNavigator from './src/navigation/AppNavigator';


// 1. Import Provider của Redux và kho lưu trữ store
import { Provider } from 'react-redux';
import { store, initializeHistory } from './src/store/store';

// 2. Import dịch vụ kết nối MQTT
import { connectMQTT, disconnectMQTT } from './src/services/mqttService';

// Thêm dòng import Notifee
import notifee from '@notifee/react-native';

import {
  getMessaging,
  subscribeToTopic,
} from '@react-native-firebase/messaging';

export default function App() {
  
  // 3. Khởi tạo kết nối MQTT chạy ngầm ngay khi App vừa mở
  useEffect(() => {
    async function setupApp() {
      try {
        // Xin quyền thông báo (bắt buộc trên Android 13+)
        await notifee.requestPermission();
        
        // Đăng ký nhận cảnh báo từ topic
        await subscribeToTopic(getMessaging(), 'fall_alerts');
        console.log('✅ Đã đăng ký thành công Topic: fall_alerts');
      } catch (error) {
        console.error('❌ Lỗi khi khởi tạo Firebase/Notifee:', error);
      }
    }
    setupApp();
    
    let mounted = true;
    let active = AppState.currentState !== 'background' && AppState.currentState !== 'inactive';
    let polling: ReturnType<typeof setInterval> | undefined;
    const stopPolling = () => {
      if (polling) clearInterval(polling);
      polling = undefined;
      cancelScheduledHistorySync();
    };
    const synchronize = () => {
      void initializeHistory(store, true).then(() => {
        if (mounted && active) {
          connectMQTT();
          void syncHistory();
          if (!polling && historyApiConfig.baseUrl && historyApiConfig.deviceId) {
            polling = setInterval(() => { void syncHistory(); }, 15000);
          }
        }
      });
    };
    synchronize();
    const subscription = AppState.addEventListener('change', state => {
      active = state === 'active';
      if (state === 'active') synchronize();
      else stopPolling();
    });
    return () => {
      mounted = false;
      stopPolling();
      subscription.remove();
      disconnectMQTT();
    };
  }, []);
  return (
    // 4. Bọc Provider ở ngoài cùng để toàn bộ các màn hình đều lấy được dữ liệu từ Store
    <GestureHandlerRootView style={{ flex: 1 }}>
      <Provider store={store}>
        <SafeAreaProvider>
          <NavigationContainer>
            <AppNavigator />
          </NavigationContainer>
        </SafeAreaProvider>
      </Provider>
    </GestureHandlerRootView>
  );
}

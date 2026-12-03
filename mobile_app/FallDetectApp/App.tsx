import { GestureHandlerRootView } from 'react-native-gesture-handler';
import React, { useEffect } from 'react';
import { syncHistory, cancelScheduledHistorySync } from './src/services/historySync';
import { historyApiConfig } from './src/config/historyApi';
import { ActivityIndicator, AppState, StatusBar, StyleSheet, View } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { NavigationContainer } from '@react-navigation/native';
import AppNavigator from './src/navigation/AppNavigator';


// 1. Import Provider của Redux và kho lưu trữ store
import { Provider } from 'react-redux';
import { store, initializeHistory, initializeAppSettings, RootState } from './src/store/store';
import { useSelector } from 'react-redux';
import { useAppTheme } from './src/theme/useAppTheme';
import { syncNotificationSubscription } from './src/services/notifications';
import { listenForAlertNotifications } from './src/services/remoteAlerts';
import { restoreFallAlert } from './src/services/fallAlerts';
import ActiveFallAlert from './src/components/ActiveFallAlert';

// 2. Import dịch vụ kết nối MQTT
import { connectMQTT, disconnectMQTT, retryFallAcknowledgements } from './src/services/mqttService';

export default function App() {
  
  // 3. Khởi tạo kết nối MQTT chạy ngầm ngay khi App vừa mở
  useEffect(() => {
    const stopAlertListeners = listenForAlertNotifications();
    void initializeAppSettings().then(() => syncNotificationSubscription(true)).catch(() => {
      console.warn('Chưa cập nhật được đăng ký thông báo; sẽ thử lại khi mở ứng dụng.');
    });

    let mounted = true;
    let active = AppState.currentState !== 'background' && AppState.currentState !== 'inactive';
    let polling: ReturnType<typeof setInterval> | undefined;
    const stopPolling = () => {
      if (polling) clearInterval(polling);
      polling = undefined;
      cancelScheduledHistorySync();
    };
    const synchronize = () => {
      void restoreFallAlert().catch(error => console.warn('Không thể khôi phục cảnh báo:', error));
      void initializeHistory(store, true).then(() => {
        if (mounted && active) {
          connectMQTT();
          void syncHistory();
          if (!polling && historyApiConfig.baseUrl && historyApiConfig.deviceId) {
            polling = setInterval(() => { void syncHistory(); void retryFallAcknowledgements(); }, 15000);
          }
        }
      });
    };
    synchronize();
    const subscription = AppState.addEventListener('change', state => {
      active = state === 'active';
      if (state === 'active') {
        synchronize();
        void syncNotificationSubscription().catch(() => console.warn('Chưa cập nhật được đăng ký thông báo.'));
      }
      else stopPolling();
    });
    return () => {
      mounted = false;
      stopPolling();
      subscription.remove();
      stopAlertListeners();
      disconnectMQTT();
    };
  }, []);
  return (
    // 4. Bọc Provider ở ngoài cùng để toàn bộ các màn hình đều lấy được dữ liệu từ Store
    <GestureHandlerRootView style={styles.fill}>
      <Provider store={store}>
        <SafeAreaProvider>
          <ThemedNavigation />
        </SafeAreaProvider>
      </Provider>
    </GestureHandlerRootView>
  );
}


function ThemedNavigation() {
  const theme = useAppTheme();
  const loaded = useSelector((state: RootState) => state.settings.loaded);
  return (
    <View style={[styles.fill, { backgroundColor: theme.colors.background }]}>
      <StatusBar barStyle={theme.dark ? 'light-content' : 'dark-content'} />
      {loaded ? <><NavigationContainer theme={theme.navigation}><AppNavigator /></NavigationContainer><ActiveFallAlert /></> :
        <ActivityIndicator accessibilityLabel="Đang tải cài đặt" style={styles.fill} color={theme.colors.success} />}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
});

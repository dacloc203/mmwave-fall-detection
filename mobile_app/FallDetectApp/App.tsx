import 'react-native-gesture-handler';
import React, { useEffect } from 'react';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { NavigationContainer } from '@react-navigation/native';
import AppNavigator from './src/navigation/AppNavigator';

// 1. Import Provider của Redux và kho lưu trữ store
import { Provider } from 'react-redux';
import { store } from './src/store/store';

// 2. Import dịch vụ kết nối MQTT
import { connectMQTT } from './src/services/mqttService';

export default function App() {
  
  // 3. Khởi tạo kết nối MQTT chạy ngầm ngay khi App vừa mở
  useEffect(() => {
    connectMQTT();
  }, []);

  return (
    // 4. Bọc Provider ở ngoài cùng để toàn bộ các màn hình đều lấy được dữ liệu từ Store
    <Provider store={store}>
      <SafeAreaProvider>
        <NavigationContainer>
          <AppNavigator />
        </NavigationContainer>
      </SafeAreaProvider>
    </Provider>
  );
}
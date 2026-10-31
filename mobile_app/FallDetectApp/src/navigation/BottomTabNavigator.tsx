import React from 'react';
// 1. Đổi thư viện import sang material-top-tabs
import { createMaterialTopTabNavigator } from '@react-navigation/material-top-tabs';
import Icon from 'react-native-vector-icons/Ionicons';
import DashboardScreen from '../screens/DashboardScreen';
import LogScreen from '../screens/LogScreen';
import { useAppTheme } from '../theme/useAppTheme';

// 2. Khởi tạo Material Top Tab
const Tab = createMaterialTopTabNavigator();

export default function BottomTabNavigator() {
  const { colors } = useAppTheme();
  return (
    <Tab.Navigator
      // 3. Ép thanh Tab nằm ở dưới cùng thay vì trên cùng
      tabBarPosition="bottom" 
      screenOptions={({ route }) => ({
        swipeEnabled: true,       // Bật tính năng vuốt tay để chuyển trang
        animationEnabled: true,   // Bật hiệu ứng trượt khi bấm vào icon
        
        // Thiết kế thanh tab nổi (giữ nguyên style cũ của bạn)
        tabBarStyle: {
          position: 'absolute',
          bottom: 20,
          left: 20,
          right: 20,
          backgroundColor: colors.surface,
          borderRadius: 25,
          height: 65,
          elevation: 10,
          shadowColor: '#000',
          shadowOffset: { width: 0, height: 4 },
          shadowOpacity: 0.15,
          shadowRadius: 8,
          justifyContent: 'center', 
        },
        
        // Ẩn thanh gạch chân màu xanh mặc định của Material Tabs
        tabBarIndicatorStyle: {
          height: 0, 
        },
        
        tabBarShowIcon: true,
        tabBarActiveTintColor: colors.success,
        tabBarInactiveTintColor: colors.textSecondary,
        
        tabBarItemStyle: {
          padding: 0,
          flexDirection: 'column', // Xếp icon ở trên, chữ ở dưới
        },
        
        tabBarLabelStyle: {
          fontSize: 11,
          textTransform: 'none', // Không tự động viết hoa toàn bộ chữ
          fontWeight: '600',
          margin: 0,
        },
        
        tabBarIcon: ({ focused, color }) => {
          let iconName = '';
          if (route.name === 'Dashboard') {
            iconName = focused ? 'eye' : 'eye-outline';
          } else if (route.name === 'Logs') {
            iconName = focused ? 'receipt' : 'receipt-outline';
          }
          // Material Tabs không truyền sẵn size, ta tự đặt size là 24
          return <Icon name={iconName} size={24} color={color} />;
        },
      })}
    >
      <Tab.Screen name="Dashboard" component={DashboardScreen} options={{ tabBarLabel: 'Giám sát' }} />
      <Tab.Screen name="Logs" component={LogScreen} options={{ tabBarLabel: 'Nhật ký' }} />
    </Tab.Navigator>
  );
}
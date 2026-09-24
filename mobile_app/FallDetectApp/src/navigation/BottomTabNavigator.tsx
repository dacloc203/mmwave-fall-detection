import React from 'react';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import Icon from 'react-native-vector-icons/Ionicons'; // Import Vector Icons
import DashboardScreen from '../screens/DashboardScreen';
import LogScreen from '../screens/LogScreen';
import { colors } from '../theme/colors';

const Tab = createBottomTabNavigator();

export default function BottomTabNavigator() {
  return (
    <Tab.Navigator
      screenOptions={({ route }) => ({
        headerShown: false,
        tabBarStyle: {
          position: 'absolute',
          bottom: 20,
          left: 20,
          right: 20,
          backgroundColor: 'rgba(255, 255, 255, 0.95)', // Đổi sang nền trắng
          borderRadius: 25,
          height: 65,
          borderTopWidth: 0,
          elevation: 10,              
          shadowColor: '#000',       
          shadowOffset: { width: 0, height: 4 },
          shadowOpacity: 0.15, // Tăng opacity bóng đổ lên một chút
          shadowRadius: 8,
        },
        tabBarShowLabel: true,
        tabBarActiveTintColor: colors.success,
        tabBarInactiveTintColor: colors.textSecondary,
        tabBarIcon: ({ focused, color, size }) => {
          let iconName = '';
          if (route.name === 'Dashboard') {
            // Icon chip IC phần cứng cho Giám sát
            iconName = focused ? 'hardware-chip' : 'hardware-chip-outline';
          } else if (route.name === 'Logs') {
            // Icon văn bản cho Nhật ký
            iconName = focused ? 'receipt' : 'receipt-outline';
          }
          return <Icon name={iconName} size={size + 2} color={color} />;
        },
        tabBarItemStyle: {
          paddingVertical: 10,       // Căn chỉnh icon và chữ
        },
      })}
    >
      <Tab.Screen name="Dashboard" component={DashboardScreen} options={{ tabBarLabel: 'Giám sát' }} />
      <Tab.Screen name="Logs" component={LogScreen} options={{ tabBarLabel: 'Nhật ký' }} />
    </Tab.Navigator>
  );
}
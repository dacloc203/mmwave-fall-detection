import React from 'react';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import DashboardScreen from '../screens/DashboardScreen';
import LogScreen from '../screens/LogScreen';
import { colors } from '../theme/colors';
import { Text } from 'react-native';

const Tab = createBottomTabNavigator();

export default function BottomTabNavigator() {
  return (
    <Tab.Navigator
      screenOptions={({ route }) => ({
        headerShown: false,
        tabBarStyle: {
          backgroundColor: '#121212',
          borderTopColor: 'rgba(255,255,255,0.1)',
        },
        tabBarActiveTintColor: colors.success,
        tabBarInactiveTintColor: colors.textSecondary,
        tabBarIcon: ({ color }) => {
          // Bạn có thể cài react-native-vector-icons để dùng icon thật. Tạm dùng Text emoji:
          let icon = route.name === 'Dashboard' ? '🏠' : '📋';
          return <Text style={{ fontSize: 20, color }}>{icon}</Text>;
        },
      })}
    >
      <Tab.Screen name="Dashboard" component={DashboardScreen} options={{ tabBarLabel: 'Giám sát' }} />
      <Tab.Screen name="Logs" component={LogScreen} options={{ tabBarLabel: 'Nhật ký' }} />
    </Tab.Navigator>
  );
}
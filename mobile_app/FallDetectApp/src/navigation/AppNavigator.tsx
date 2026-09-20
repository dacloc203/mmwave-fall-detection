import React from 'react';
import { createDrawerNavigator } from '@react-navigation/drawer';
import BottomTabNavigator from './BottomTabNavigator';
import { colors } from '../theme/colors';

const Drawer = createDrawerNavigator();

export default function AppNavigator() {
  return (
    <Drawer.Navigator
      screenOptions={{
        headerStyle: { backgroundColor: '#121212' },
        headerTintColor: colors.text,
        drawerStyle: { backgroundColor: '#1E1E1E' },
        drawerActiveTintColor: colors.success,
        drawerInactiveTintColor: colors.textSecondary,
      }}
    >
      <Drawer.Screen 
        name="Home" 
        component={BottomTabNavigator} 
        options={{ title: 'Hệ Thống Té Ngã' }} 
      />
      {/* Bạn có thể thêm màn hình Settings ở đây sau */}
    </Drawer.Navigator>
  );
}
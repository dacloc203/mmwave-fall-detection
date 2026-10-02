import React from 'react';
import { TouchableOpacity, StyleSheet, View } from 'react-native';
import { 
  createDrawerNavigator, 
  DrawerContentScrollView, 
  DrawerItemList,
  useDrawerStatus 
} from '@react-navigation/drawer';
import { useNavigation, DrawerActions } from '@react-navigation/native'; // Thêm import này
import Icon from 'react-native-vector-icons/Ionicons';
import { BlurView } from '@react-native-community/blur';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import BottomTabNavigator from './BottomTabNavigator';
import { colors } from '../theme/colors';

const Drawer = createDrawerNavigator();

const PlaceholderSettings = () => (
  <View style={{ flex: 1, backgroundColor: '#F2F2F7' }} />
);

// Xóa bỏ nút bấm bị trùng lặp bên trong menu trượt
function CustomDrawerContent(props: any) {
  return (
    <DrawerContentScrollView {...props} contentContainerStyle={{ paddingTop: 120, paddingHorizontal: 10 }}>
      <DrawerItemList {...props} />
    </DrawerContentScrollView>
  );
}

function HomeWithBlur(props: any) {
  const isDrawerOpen = useDrawerStatus() === 'open';

  return (
    <View style={{ flex: 1 }}>
      <BottomTabNavigator {...props} />
      
      {isDrawerOpen && (
        <BlurView
          style={StyleSheet.absoluteFill} 
          blurType="light"                
          blurAmount={15}                 
          reducedTransparencyFallbackColor="rgba(255, 255, 255, 0.9)"
        />
      )}
    </View>
  );
}

export default function AppNavigator() {
  const navigation = useNavigation();
  const insets = useSafeAreaInsets();

  return (
    <View style={{ flex: 1 }}>
      <Drawer.Navigator
        drawerContent={(props) => <CustomDrawerContent {...props} />}
        screenOptions={{
          headerShown: false, // TẮT HOÀN TOÀN header mặc định của React Navigation
          
          drawerStyle: { 
            backgroundColor: 'transparent',
            width: 280,
          },
          overlayColor: 'rgba(255, 255, 255, 0.1)', 

          drawerItemStyle: {
            backgroundColor: '#FFFFFF',
            borderRadius: 16,
            marginBottom: 16,
            paddingVertical: 6,
            borderWidth: 1,
            borderColor: '#F0F0F0',
            elevation: 4,
            shadowColor: '#000',
            shadowOffset: { width: 0, height: 2 },
            shadowOpacity: 0.1,
            shadowRadius: 5,
          },
          drawerActiveTintColor: colors.success,
          drawerInactiveTintColor: colors.textSecondary,
          drawerActiveBackgroundColor: '#FFFFFF',
          drawerInactiveBackgroundColor: '#FFFFFF',
          drawerLabelStyle: {
            fontSize: 16,
            fontWeight: 'bold',
            marginLeft: -10,
          }
        }}
      >
        <Drawer.Screen 
          name="Home" 
          component={HomeWithBlur} 
          options={{ 
            drawerLabel: 'Trang chủ',
            drawerIcon: ({ color }) => <Icon name="home-outline" size={22} color={color} />
          }} 
        />
        <Drawer.Screen 
          name="Settings" 
          component={PlaceholderSettings} 
          options={{ 
            drawerLabel: 'Cài đặt hệ thống',
            drawerIcon: ({ color }) => <Icon name="settings-outline" size={22} color={color} />
          }} 
        />
      </Drawer.Navigator>

      {/* NÚT MENU DUY NHẤT - CỐ ĐỊNH TRÊN CÙNG */}
      <TouchableOpacity
        style={[
          styles.menuButton, 
          { 
            position: 'absolute', 
            top: insets.top + 10, 
            left: 20 
          }
        ]}
        // Lệnh toggleDrawer tự động đóng/mở menu tùy thuộc vào trạng thái hiện tại
        onPress={() => navigation.dispatch(DrawerActions.toggleDrawer())}
        activeOpacity={0.7}
      >
        <Icon name="menu" size={26} color="#1C1C1E" />
      </TouchableOpacity>
    </View>
  );
}

const styles = StyleSheet.create({
  menuButton: {
    width: 48,
    height: 48,
    backgroundColor: '#FFFFFF', 
    borderRadius: 24,           
    justifyContent: 'center',
    alignItems: 'center',
    elevation: 6,               
    shadowColor: '#000',        
    shadowOffset: { width: 0, height: 3 },
    shadowOpacity: 0.15,
    shadowRadius: 6,
  }
});
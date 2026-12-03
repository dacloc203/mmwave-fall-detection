import React from 'react';
import { TouchableOpacity, StyleSheet, View } from 'react-native';
import { 
  createDrawerNavigator, 
  DrawerContentComponentProps,
  DrawerContentScrollView, 
  DrawerItemList,
  useDrawerStatus 
} from '@react-navigation/drawer';
import { useNavigation, DrawerActions } from '@react-navigation/native'; // Thêm import này
import Icon from 'react-native-vector-icons/Ionicons';
import { BlurView } from '@react-native-community/blur';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import BottomTabNavigator from './BottomTabNavigator';
import { AppColors } from '../theme/colors';
import { useAppTheme, useThemeStyles } from '../theme/useAppTheme';
import SettingsScreen from '../screens/SettingsScreen';

const Drawer = createDrawerNavigator();


// Xóa bỏ nút bấm bị trùng lặp bên trong menu trượt
function CustomDrawerContent(props: DrawerContentComponentProps) {
  return (
    <DrawerContentScrollView {...props} contentContainerStyle={staticStyles.drawerContent}>
      <DrawerItemList {...props} />
    </DrawerContentScrollView>
  );
}

function HomeWithBlur(props: any) {
  const { dark, colors } = useAppTheme();
  const isDrawerOpen = useDrawerStatus() === 'open';

  return (
    <View style={staticStyles.fill}>
      <BottomTabNavigator {...props} />
      
      {isDrawerOpen && (
        <BlurView
          style={StyleSheet.absoluteFill} 
          blurType={dark ? 'dark' : 'light'}
          blurAmount={15}                 
          reducedTransparencyFallbackColor={colors.surface}
        />
      )}
    </View>
  );
}

// Render callbacks live outside the component so React Navigation receives
// stable references instead of new component types on every render.
const renderDrawerContent = (props: DrawerContentComponentProps) => <CustomDrawerContent {...props} />;
const renderHomeIcon = ({ color }: { color: string }) => <Icon name="home-outline" size={22} color={color} />;
const renderSettingsIcon = ({ color }: { color: string }) => <Icon name="settings-outline" size={22} color={color} />;

export default function AppNavigator() {
  const { colors } = useAppTheme();
  const styles = useThemeStyles(createStyles);
  const navigation = useNavigation();
  const insets = useSafeAreaInsets();

  return (
    <View style={staticStyles.fill}>
      <Drawer.Navigator
        drawerContent={renderDrawerContent}
        screenOptions={{
          headerShown: false, // TẮT HOÀN TOÀN header mặc định của React Navigation
          
          drawerStyle: { 
            backgroundColor: colors.surface,
            width: 280,
          },
          overlayColor: colors.overlay,

          drawerItemStyle: {
            backgroundColor: colors.surface,
            borderRadius: 16,
            marginBottom: 16,
            paddingVertical: 6,
            borderWidth: 1,
            borderColor: colors.border,
            elevation: 4,
            shadowColor: '#000',
            shadowOffset: { width: 0, height: 2 },
            shadowOpacity: 0.1,
            shadowRadius: 5,
          },
          drawerActiveTintColor: colors.success,
          drawerInactiveTintColor: colors.textSecondary,
          drawerActiveBackgroundColor: colors.selected,
          drawerInactiveBackgroundColor: colors.surface,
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
            drawerIcon: renderHomeIcon,
          }} 
        />
        <Drawer.Screen 
          name="Settings" 
          component={SettingsScreen}
          options={{ 
            drawerLabel: 'Cài đặt hệ thống',
            drawerIcon: renderSettingsIcon,
          }} 
        />
      </Drawer.Navigator>

      {/* NÚT MENU DUY NHẤT - CỐ ĐỊNH TRÊN CÙNG */}
      <TouchableOpacity
        style={[styles.menuButton, { top: insets.top + 10 }]}
        // Lệnh toggleDrawer tự động đóng/mở menu tùy thuộc vào trạng thái hiện tại
        onPress={() => navigation.dispatch(DrawerActions.toggleDrawer())}
        accessibilityRole="button"
        accessibilityLabel="Mở menu"
        activeOpacity={0.7}
      >
        <Icon name="menu" size={26} color={colors.text} />
      </TouchableOpacity>
    </View>
  );
}

const staticStyles = StyleSheet.create({
  fill: { flex: 1 },
  drawerContent: { paddingTop: 120, paddingHorizontal: 10 },
});

const createStyles = (colors: AppColors) => StyleSheet.create({
  menuButton: {
    position: 'absolute',
    left: 20,
    width: 48,
    height: 48,
    backgroundColor: colors.surface,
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

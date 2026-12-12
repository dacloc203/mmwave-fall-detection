import React, { useState } from 'react';
import { View, ScrollView, StyleSheet, Text, Image, Modal, TouchableOpacity, TouchableWithoutFeedback } from 'react-native';
import { BlurView } from '@react-native-community/blur'; 
import Icon from 'react-native-vector-icons/Ionicons'; 
import { SafeAreaView } from 'react-native-safe-area-context';
import { useSelector } from 'react-redux';
import { RootState } from '../store/store';
import { publishMessage, requestNetworkChange } from '../services/mqttService';
import type { NetworkRequest } from '../services/network';

import StatusPanel from '../components/StatusPanel';
import GlassCard from '../components/GlassCard';
import { AppColors } from '../theme/colors';
import { useAppTheme, useThemeStyles } from '../theme/useAppTheme';

export default function DashboardScreen() {
  const { colors, dark } = useAppTheme();
  const styles = useThemeStyles(createStyles);
  
  // Lấy trạng thái thực tế từ Redux Store (cập nhật tự động qua MQTT)
  const { isSystemOn, radarConnected, hasFallen, brokerConnected, deviceOnline, networkType, requestedNetwork, networkRequestTimedOut } = useSelector((state: RootState) => state.system);

  // Giữ lại state cục bộ cho UI (Modal và tuỳ chọn mạng)
  const [isNetworkModalVisible, setNetworkModalVisible] = useState<boolean>(false);
  const [networkError, setNetworkError] = useState<string | null>(null);

  // Gửi lệnh bật/tắt nguồn xuống Raspberry Pi
  const handleTogglePower = () => {
    if (!brokerConnected || isSystemOn === null) return;
    const newState = !isSystemOn;
    publishMessage('app/control/power', newState ? '1' : '0');
  };

  // Gửi lệnh yêu cầu phần cứng đổi mạng
  const handleNetworkChange = (type: NetworkRequest) => {
    if (!requestNetworkChange(type)) {
      setNetworkError('Chưa gửi được yêu cầu. Hãy kiểm tra kết nối thiết bị.');
      return;
    }
    setNetworkError(null);
    setNetworkModalVisible(false);
  };


  return (
    <View style={styles.background}>
      
      <View style={styles.logoContainer}>
        <Image 
          source={require('../assets/logoFET.png')} 
          style={styles.cornerLogo} 
          resizeMode="contain" 
        />
        <Image 
          source={require('../assets/logo-removebg.png')} 
          style={styles.cornerLogo} 
          resizeMode="contain" 
        />
      </View>

      <SafeAreaView style={styles.safeArea}>
        <ScrollView contentContainerStyle={styles.container} showsVerticalScrollIndicator={false}>
          
          <View style={styles.headerContainer}>
            <Text style={styles.headerTitle}>Hệ Thống Giám Sát</Text>
            {/* Khung hiển thị trạng thái kết nối thay cho subtitle cũ */}
            <View style={[
              styles.brokerStatusBadge, 
              brokerConnected ? styles.brokerConnected : styles.brokerDisconnected
            ]}>
              <View style={[
                styles.statusDot, 
                brokerConnected ? styles.dotConnected : styles.dotDisconnected
              ]} />
              <Text style={[
                styles.brokerStatusText, 
                brokerConnected ? styles.textConnected : styles.textDisconnected
              ]}>
                {brokerConnected ? 'Đã kết nối máy chủ AWS' : 'Đang kết nối Broker...'}
              </Text>
            </View>
          </View>

          {/* Panel chế độ giám sát: lệnh tắt chỉ tạm dừng nhận diện và cảnh báo, Raspberry Pi vẫn chạy và giữ kết nối */}
          <StatusPanel 
            title="Chế độ giám sát" 
            subtitle={deviceOnline === false ? 'Chưa xác nhận được nguồn cấp' : 'Raspberry Pi 4'}
            statusText={deviceOnline === false ? "THIẾT BỊ NGOẠI TUYẾN" : isSystemOn === null ? (brokerConnected ? "ĐANG ĐỒNG BỘ" : "CHƯA XÁC NHẬN") : isSystemOn ? "ĐANG GIÁM SÁT" : "ĐÃ TẠM DỪNG"}
            statusColor={isSystemOn === null ? colors.warning : isSystemOn ? colors.success : colors.danger}
            iconName="power-outline"
            iconLabel="Giám sát"
            onPress={brokerConnected && isSystemOn !== null ? handleTogglePower : undefined}
          />

          {/* Panel Radar: Chuỗi logic hiển thị trạng thái an toàn/mất kết nối/chưa bật nguồn */}
          <StatusPanel 
            title="Giám sát Té ngã" 
            subtitle="XM125"
            statusText={
              deviceOnline === false ? "THIẾT BỊ NGOẠI TUYẾN" :
              isSystemOn === null ? "CHƯA XÁC NHẬN" :
              !isSystemOn ? "ĐANG TẠM DỪNG" :
              radarConnected === null ? "ĐANG ĐỒNG BỘ RADAR" :
              !radarConnected ? "MẤT TÍN HIỆU" : 
              hasFallen ? "PHÁT HIỆN NGÃ!" : "BÌNH THƯỜNG"
            } 
            statusColor={
              isSystemOn === null || radarConnected === null ? colors.warning :
              !isSystemOn ? colors.muted :
              !radarConnected ? colors.warning : 
              hasFallen ? colors.danger : colors.success
            }
            iconName="pulse-outline"
            iconLabel="Radar"
          />

          <StatusPanel 
            title="Kết nối Mạng" 
            subtitle={requestedNetwork ? 'Đang chờ thiết bị xác nhận' : networkRequestTimedOut ? 'Thiết bị chưa chuyển mạng' : networkType === 'sim' ? 'A7680C' : 'Wi-Fi / SIM'}
            statusText={requestedNetwork ? 'ĐANG YÊU CẦU' : networkType === null ? 'CHƯA XÁC NHẬN' : networkType === 'wifi' ? 'WIFI' : 'SIM 4G'}
            statusColor={networkType === 'wifi' && !requestedNetwork ? colors.success : colors.warning}
            iconName={networkType === 'sim' ? 'cellular-outline' : 'wifi-outline'}
            iconLabel={networkType === 'sim' ? '4G' : 'WiFi'}
            onPress={() => setNetworkModalVisible(true)}
          />
          
          {networkType === 'sim' && (
            <GlassCard style={styles.alertCard}>
              <Text style={styles.alertText}>
                Hệ thống đang sử dụng module SIM A7680C để truyền dữ liệu.
              </Text>
            </GlassCard>
          )}

        </ScrollView>
      </SafeAreaView>

      <Modal
        visible={isNetworkModalVisible}
        transparent={true}
        animationType="fade"
        onRequestClose={() => setNetworkModalVisible(false)}
      >
        <TouchableWithoutFeedback onPress={() => setNetworkModalVisible(false)}>
          <View style={styles.modalOverlay}>
            
            <BlurView style={StyleSheet.absoluteFill} blurType={dark ? 'dark' : 'light'} blurAmount={5} reducedTransparencyFallbackColor={colors.overlay} />
            
            <TouchableWithoutFeedback>
              <View style={styles.modalContent}>
                <Text style={styles.modalTitle}>Chọn mạng kết nối</Text>
                {networkError && <Text style={{ color: colors.danger }}>{networkError}</Text>}
                
                <TouchableOpacity 
                  style={[styles.networkOption, networkType === 'wifi' && styles.networkOptionActive]}
                  onPress={() => handleNetworkChange('wifi')}
                >
                  <Icon name="wifi" size={24} color={networkType === 'wifi' ? colors.success : colors.muted} />
                  <View style={styles.networkOptionBody}>
                    <Text style={[styles.networkOptionText, networkType === 'wifi' && styles.wifiOptionTextActive]}>
                      Mạng Wi-Fi
                    </Text>
                    <Text style={styles.networkOptionHint}>Chuyển ngay khi Internet qua Wi-Fi ổn định, vẫn tự dùng 4G khi mất mạng</Text>
                  </View>
                </TouchableOpacity>

                <TouchableOpacity 
                  style={[styles.networkOption, networkType === 'sim' && styles.networkOptionActive]}
                  onPress={() => handleNetworkChange('sim')}
                >
                  <Icon name="cellular" size={24} color={networkType === 'sim' ? colors.warning : colors.muted} />
                  <View style={styles.networkOptionBody}>
                    <Text style={[styles.networkOptionText, networkType === 'sim' && styles.simOptionTextActive]}>
                      Mạng 4G (SIM A7680C)
                    </Text>
                    <Text style={styles.networkOptionHint}>Giữ mạng 4G cho đến khi chọn lại</Text>
                  </View>
                </TouchableOpacity>

                <TouchableOpacity 
                  style={styles.networkOption}
                  onPress={() => handleNetworkChange('auto')}
                >
                  <Icon name="swap-horizontal" size={24} color={colors.muted} />
                  <View style={styles.networkOptionBody}>
                    <Text style={styles.networkOptionText}>Tự động (Mặc định)</Text>
                    <Text style={styles.networkOptionHint}>Ưu tiên Wi-Fi, tự chuyển 4G khi mất Internet và quay lại khi Wi-Fi ổn định</Text>
                  </View>
                </TouchableOpacity>

              </View>
            </TouchableWithoutFeedback>
          </View>
        </TouchableWithoutFeedback>
      </Modal>

      {/* Modal cảnh báo nhận state từ Redux và có hàm tắt alert */}
    </View>
  );
}

const createStyles = (colors: AppColors) => StyleSheet.create({
  background: {
    flex: 1,
    backgroundColor: colors.background,
  },
  logoContainer: {
    position: 'absolute',
    top: 70,          
    right: 20, 
    flexDirection: 'row',
    alignItems: 'center',
    zIndex: 10,
    gap: 12,
  },
  cornerLogo: {
    width: 55,        
    height: 55,
  },
  safeArea: { 
    flex: 1, 
    zIndex: 1 
  },
  container: {
    flexGrow: 1,
    paddingHorizontal: 20,
    paddingTop: 100,
    paddingBottom: 110,
  },
  headerContainer: {
    marginBottom: 30,
    alignItems: 'flex-start',
  },
  headerTitle: { 
    fontSize: 28, 
    fontWeight: 'bold', 
    color: colors.text, 
    marginBottom: 8 
  },
  headerSubtitle: { 
    fontSize: 16, 
    color: colors.textSecondary 
  },
  alertCard: { 
    backgroundColor: colors.warningBackground,
    borderColor: colors.warning,
    borderWidth: 1, 
    elevation: 1 
  },
  alertText: { 
    color: colors.warningText,
    fontSize: 15, 
    fontWeight: '600', 
    lineHeight: 22 
  },
  modalOverlay: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingHorizontal: 20,
  },
  modalContent: {
    width: '100%',
    backgroundColor: colors.surface,
    borderRadius: 24,
    padding: 24,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.1,
    shadowRadius: 20,
    elevation: 10,
  },
  modalTitle: {
    fontSize: 20,
    fontWeight: 'bold',
    color: colors.text,
    marginBottom: 20,
    textAlign: 'center',
  },
  networkOption: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 16,
    borderRadius: 16,
    backgroundColor: colors.raised,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: 'transparent',
  },
  networkOptionActive: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.05,
    shadowRadius: 4,
    elevation: 2,
  },
  wifiOptionTextActive: {
    color: colors.success,
    fontWeight: 'bold',
  },
  simOptionTextActive: {
    color: colors.warning,
    fontWeight: 'bold',
  },
  networkOptionBody: {
    flex: 1,
    marginLeft: 15,
  },
  networkOptionHint: {
    fontSize: 13,
    lineHeight: 18,
    color: colors.textSecondary,
    marginTop: 4,
  },
  networkOptionText: {
    fontSize: 16,
    color: colors.text,
  },
  brokerStatusBadge: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 6,
    paddingHorizontal: 12,
    borderRadius: 20,
    marginTop: 8,
    borderWidth: 1,
    alignSelf: 'flex-start', // Ôm sát text thay vì kéo dài hết màn hình
  },
  brokerConnected: {
    backgroundColor: colors.onlineBackground,
    borderColor: colors.border,
  },
  brokerDisconnected: {
    backgroundColor: colors.offlineBackground,
    borderColor: colors.border,
  },
  statusDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    marginRight: 8,
  },
  dotConnected: {
    backgroundColor: colors.onlineText,
  },
  dotDisconnected: {
    backgroundColor: colors.offlineText,
  },
  brokerStatusText: {
    fontSize: 13,
    fontWeight: '600',
  },
  textConnected: {
    color: colors.onlineText,
  },
  textDisconnected: {
    color: colors.offlineText,
  },
});

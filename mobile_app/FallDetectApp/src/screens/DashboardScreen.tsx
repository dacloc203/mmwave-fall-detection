import React, { useState } from 'react';
import { View, ScrollView, StyleSheet, Text, StatusBar, Image, Modal, TouchableOpacity, TouchableWithoutFeedback } from 'react-native';
import { BlurView } from '@react-native-community/blur'; 
import Icon from 'react-native-vector-icons/Ionicons'; 
import { SafeAreaView } from 'react-native-safe-area-context';
import { useSelector, useDispatch } from 'react-redux';
import { RootState } from '../store/store';
import { setFallAlert, addLog } from '../store/systemSlice';
import { publishMessage } from '../services/mqttService';

import StatusPanel from '../components/StatusPanel';
import GlassCard from '../components/GlassCard';
import AlertModal from '../components/AlertModal';
import { colors } from '../theme/colors';

export default function DashboardScreen() {
  const dispatch = useDispatch();
  
  // Lấy trạng thái thực tế từ Redux Store (cập nhật tự động qua MQTT)
  const { isSystemOn, radarConnected, hasFallen, brokerConnected, deviceOnline} = useSelector((state: RootState) => state.system);

  // Giữ lại state cục bộ cho UI (Modal và tuỳ chọn mạng)
  const [networkType, setNetworkType] = useState<'WIFI' | 'SIM'>('WIFI');
  const [isNetworkModalVisible, setNetworkModalVisible] = useState<boolean>(false);

  // Gửi lệnh bật/tắt nguồn xuống Raspberry Pi
  const handleTogglePower = () => {
    if (!brokerConnected || isSystemOn === null) return;
    const newState = !isSystemOn;
    publishMessage('app/control/power', newState ? '1' : '0');
  };

  // Gửi lệnh yêu cầu phần cứng đổi mạng
  const handleNetworkChange = (type: 'WIFI' | 'SIM') => {
    setNetworkType(type);
    setNetworkModalVisible(false);
    publishMessage('app/control/network', type === 'WIFI' ? 'wifi' : 'sim');

    dispatch(addLog({
      id: Date.now().toString() + Math.random().toString(36).substr(2, 5),
      time: new Date().toLocaleTimeString('vi-VN'),
      message: type === 'WIFI' ? 'Đã chuyển sang mạng WiFi' : 'Mất kết nối WiFi, chuyển sang SIM 4G',
      type: type === 'WIFI' ? 'info' : 'warning'
    }));
  };

  // Tắt cảnh báo té ngã trên App và gửi lệnh tắt còi báo động xuống Pi (nếu có)
  const handleDismissAlert = () => {
    dispatch(setFallAlert(false));
    publishMessage('app/control/alert', 'dismiss'); 
  };

  return (
    <View style={styles.background}>
      {/* @ts-ignore */}
      <StatusBar barStyle="dark-content" backgroundColor="transparent" translucent={true} />
      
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

          {/* Panel Nguồn: Hiển thị trạng thái thực và cho phép bấm để bật/tắt */}
          <StatusPanel 
            title="Nguồn Hệ thống" 
            subtitle="Raspberry Pi 4"
            statusText={deviceOnline === false ? "THIẾT BỊ NGOẠI TUYẾN" : isSystemOn === null ? (brokerConnected ? "ĐANG ĐỒNG BỘ" : "CHƯA XÁC NHẬN") : isSystemOn ? "ĐANG HOẠT ĐỘNG" : "ĐÃ TẮT"}
            statusColor={isSystemOn === null ? colors.warning : isSystemOn ? colors.success : colors.danger}
            iconName="power-outline"
            iconLabel="Nguồn"
            onPress={brokerConnected && isSystemOn !== null ? handleTogglePower : undefined}
          />

          {/* Panel Radar: Chuỗi logic hiển thị trạng thái an toàn/mất kết nối/chưa bật nguồn */}
          <StatusPanel 
            title="Giám sát Té ngã" 
            subtitle="XM125"
            statusText={
              deviceOnline === false ? "THIẾT BỊ NGOẠI TUYẾN" :
              isSystemOn === null ? "CHƯA XÁC NHẬN NGUỒN" :
              !isSystemOn ? "CHỜ BẬT NGUỒN" :
              radarConnected === null ? "ĐANG ĐỒNG BỘ RADAR" :
              !radarConnected ? "MẤT TÍN HIỆU" : 
              hasFallen ? "PHÁT HIỆN NGÃ!" : "BÌNH THƯỜNG"
            } 
            statusColor={
              isSystemOn === null || radarConnected === null ? colors.warning :
              !isSystemOn ? '#7F8C8D' : 
              !radarConnected ? colors.warning : 
              hasFallen ? colors.danger : colors.success
            }
            iconName="pulse-outline"
            iconLabel="Radar"
          />

          <StatusPanel 
            title="Kết nối Mạng" 
            subtitle={networkType === 'WIFI' ? "WiFi" : "A7680C"}
            statusText={networkType === 'WIFI' ? "WIFI" : "SIM 4G"} 
            statusColor={networkType === 'WIFI' ? colors.success : colors.warning}
            iconName={networkType === 'WIFI' ? "wifi-outline" : "cellular-outline"}
            iconLabel={networkType === 'WIFI' ? "WiFi" : "4G"}
            onPress={() => setNetworkModalVisible(true)}
          />
          
          {networkType === 'SIM' && (
            <GlassCard style={styles.alertCard}>
              <Text style={styles.alertText}>
                ⚠️ Cảnh báo: Đã mất kết nối WiFi. Hệ thống đang sử dụng module SIM A7680C để truyền dữ liệu.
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
            
            <BlurView style={StyleSheet.absoluteFill} blurType="dark" blurAmount={5} reducedTransparencyFallbackColor="rgba(0,0,0,0.6)" />
            
            <TouchableWithoutFeedback>
              <View style={styles.modalContent}>
                <Text style={styles.modalTitle}>Chọn mạng kết nối</Text>
                
                <TouchableOpacity 
                  style={[styles.networkOption, networkType === 'WIFI' && styles.networkOptionActive]}
                  onPress={() => handleNetworkChange('WIFI')}
                >
                  <Icon name="wifi" size={24} color={networkType === 'WIFI' ? colors.success : '#7F8C8D'} />
                  <Text style={[styles.networkOptionText, networkType === 'WIFI' && {color: colors.success, fontWeight: 'bold'}]}>
                    Mạng WiFi (Mặc định)
                  </Text>
                </TouchableOpacity>

                <TouchableOpacity 
                  style={[styles.networkOption, networkType === 'SIM' && styles.networkOptionActive]}
                  onPress={() => handleNetworkChange('SIM')}
                >
                  <Icon name="cellular" size={24} color={networkType === 'SIM' ? colors.warning : '#7F8C8D'} />
                  <Text style={[styles.networkOptionText, networkType === 'SIM' && {color: colors.warning, fontWeight: 'bold'}]}>
                    Mạng 4G (SIM A7680C)
                  </Text>
                </TouchableOpacity>

              </View>
            </TouchableWithoutFeedback>
          </View>
        </TouchableWithoutFeedback>
      </Modal>

      {/* Modal cảnh báo nhận state từ Redux và có hàm tắt alert */}
      <AlertModal visible={hasFallen} onAcknowledge={handleDismissAlert} />
    </View>
  );
}

const styles = StyleSheet.create({
  background: {
    flex: 1,
    backgroundColor: '#F0F2F5',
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
    backgroundColor: '#FFF8D6', 
    borderColor: '#FFE58F', 
    borderWidth: 1, 
    elevation: 1 
  },
  alertText: { 
    color: '#D97706', 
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
    backgroundColor: '#FFFFFF',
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
    color: '#2C3E50',
    marginBottom: 20,
    textAlign: 'center',
  },
  networkOption: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: 16,
    borderRadius: 16,
    backgroundColor: '#F7F9FC',
    marginBottom: 12,
    borderWidth: 1,
    borderColor: 'transparent',
  },
  networkOptionActive: {
    backgroundColor: '#FFFFFF',
    borderColor: '#E0E0E0',
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.05,
    shadowRadius: 4,
    elevation: 2,
  },
  networkOptionText: {
    fontSize: 16,
    marginLeft: 16,
    color: '#2C3E50',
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
    backgroundColor: '#E8F5E9',
    borderColor: '#C8E6C9',
  },
  brokerDisconnected: {
    backgroundColor: '#FFEBEE',
    borderColor: '#FFCDD2',
  },
  statusDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    marginRight: 8,
  },
  dotConnected: {
    backgroundColor: '#4CAF50',
  },
  dotDisconnected: {
    backgroundColor: '#F44336',
  },
  brokerStatusText: {
    fontSize: 13,
    fontWeight: '600',
  },
  textConnected: {
    color: '#2E7D32',
  },
  textDisconnected: {
    color: '#C62828',
  },
});
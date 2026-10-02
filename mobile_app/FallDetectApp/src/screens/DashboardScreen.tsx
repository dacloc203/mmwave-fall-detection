import React, { useState } from 'react';
import { View, ScrollView, StyleSheet, Text, StatusBar, Image, Modal, TouchableOpacity, TouchableWithoutFeedback } from 'react-native';
import { BlurView } from '@react-native-community/blur'; 
import Icon from 'react-native-vector-icons/Ionicons'; 
import { SafeAreaView } from 'react-native-safe-area-context';
import StatusPanel from '../components/StatusPanel';
import GlassCard from '../components/GlassCard';
import AlertModal from '../components/AlertModal';
import { colors } from '../theme/colors';

export default function DashboardScreen() {
  const [isSystemOn, setIsSystemOn] = useState<boolean>(true);
  const [hasFallen, setHasFallen] = useState<boolean>(false);
  const [networkType, setNetworkType] = useState<'WIFI' | 'SIM'>('WIFI');
  const [isNetworkModalVisible, setNetworkModalVisible] = useState<boolean>(false);

  return (
    <View style={styles.background}>
      {/* @ts-ignore */}
      <StatusBar barStyle="dark-content" backgroundColor="transparent" translucent={true} />
      
      {/* Cụm Logo ở góc phải trên */}
      <View style={styles.logoContainer}>
        {/* Logo 1 (Cũ) */}
        <Image 
          source={require('../assets/logoFET.png')} 
          style={styles.cornerLogo} 
          resizeMode="contain" 
        />
        
        {/* Logo 2 (Mới) */}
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
            <Text style={styles.headerSubtitle}>Trạng thái thời gian thực</Text>
          </View>

          <StatusPanel 
            title="Nguồn Hệ thống" 
            subtitle="Raspberry Pi 4"
            statusText={isSystemOn ? "ĐANG BẬT" : "ĐÃ TẮT"} 
            statusColor={isSystemOn ? colors.success : colors.danger}
            iconName="power-outline"
            iconLabel="Nguồn"
          />

          <StatusPanel 
            title="Giám sát Té ngã" 
            subtitle="XM125"
            statusText={hasFallen ? "PHÁT HIỆN NGÃ" : "BÌNH THƯỜNG"} 
            statusColor={hasFallen ? colors.danger : colors.success}
            iconName="pulse-outline"
            iconLabel="Radar"
          />

          <StatusPanel 
            title="Kết nối Mạng" 
            subtitle={networkType === 'WIFI' ? "WiFi" : "A7680C"}
            statusText={networkType === 'WIFI' ? "WIFI" : "SIM"} 
            statusColor={networkType === 'WIFI' ? colors.success : colors.warning}
            iconName={networkType === 'WIFI' ? "wifi-outline" : "cellular-outline"}
            iconLabel={networkType === 'WIFI' ? "WiFi" : "4G"}
            onPress={() => setNetworkModalVisible(true)}
          />
          
          {networkType === 'SIM' && (
            <GlassCard style={styles.alertCard}>
              <Text style={styles.alertText}>
                ⚠️ Cảnh báo: Đã mất kết nối WiFi. Hệ thống tự động chuyển sang Module SIM để phát tín hiệu.
              </Text>
            </GlassCard>
          )}

        </ScrollView>
      </SafeAreaView>

      {/* Đưa Modal ra ngoài ScrollView và SafeAreaView để đảm bảo hiệu ứng làm mờ phủ kín toàn màn hình */}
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
                  onPress={() => { setNetworkType('WIFI'); setNetworkModalVisible(false); }}
                >
                  <Icon name="wifi" size={24} color={networkType === 'WIFI' ? colors.success : '#7F8C8D'} />
                  <Text style={[styles.networkOptionText, networkType === 'WIFI' && {color: colors.success, fontWeight: 'bold'}]}>
                    Mạng WiFi (Mặc định)
                  </Text>
                </TouchableOpacity>

                <TouchableOpacity 
                  style={[styles.networkOption, networkType === 'SIM' && styles.networkOptionActive]}
                  onPress={() => { setNetworkType('SIM'); setNetworkModalVisible(false); }}
                >
                  <Icon name="cellular" size={24} color={networkType === 'SIM' ? colors.warning : '#7F8C8D'} />
                  <Text style={[styles.networkOptionText, networkType === 'SIM' && {color: colors.warning, fontWeight: 'bold'}]}>
                    Mạng 4G (SIM)
                  </Text>
                </TouchableOpacity>

              </View>
            </TouchableWithoutFeedback>
          </View>
        </TouchableWithoutFeedback>
      </Modal>

      <AlertModal visible={hasFallen} onAcknowledge={() => setHasFallen(false)} />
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
  }
});
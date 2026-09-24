import React, { useState } from 'react';
import { View, ScrollView, StyleSheet, Text, StatusBar, Image } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import StatusPanel from '../components/StatusPanel';
import GlassCard from '../components/GlassCard';
import AlertModal from '../components/AlertModal';
import { colors } from '../theme/colors';

export default function DashboardScreen() {
  const [isSystemOn, setIsSystemOn] = useState<boolean>(true);
  const [hasFallen, setHasFallen] = useState<boolean>(false);
  const [networkType, setNetworkType] = useState<'WIFI' | 'SIM'>('SIM');

  return (
    <View style={styles.background}>
      {/* @ts-ignore */}
      <StatusBar barStyle="dark-content" backgroundColor="transparent" translucent={true} />
      
      {/* Watermark Logo đồng bộ góc phải */}
      <Image 
        source={require('../assets/logo.png')} 
        style={styles.watermark} 
        resizeMode="contain"
      />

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
            iconName="hardware-chip-outline"
          />

          <StatusPanel 
            title="Giám sát Té ngã" 
            subtitle="Cảm biến Radar"
            statusText={hasFallen ? "PHÁT HIỆN NGÃ" : "BÌNH THƯỜNG"} 
            statusColor={hasFallen ? colors.danger : colors.success}
            iconName="body-outline"
          />

          <StatusPanel 
            title="Kết nối Mạng" 
            subtitle="A5:42:71:1C:61:98"
            statusText={networkType === 'WIFI' ? "WIFI" : "SIM"} 
            statusColor={networkType === 'WIFI' ? colors.success : colors.warning}
            iconName={networkType === 'WIFI' ? "wifi-outline" : "cellular-outline"}
            />
          
          {networkType === 'SIM' && (
            <GlassCard style={styles.alertCard}>
              <Text style={styles.alertText}>
                ⚠️ Cảnh báo: Đã mất kết nối WiFi. Hệ thống tự động chuyển sang mô-đun SIM để phát tín hiệu.
              </Text>
            </GlassCard>
          )}
          
        </ScrollView>
      </SafeAreaView>

      <AlertModal visible={hasFallen} onAcknowledge={() => setHasFallen(false)} />
    </View>
  );
}

const styles = StyleSheet.create({
  background: {
    flex: 1,
    backgroundColor: '#F0F2F5', // BẮT BUỘC CHỈNH MÀU NÀY
  },
  watermark: {
    position: 'absolute',
    top: 40,
    right: -10,
    width: 140,
    height: 140,
    opacity: 0.15,
    zIndex: 0,
  },
  safeArea: { 
    flex: 1, 
    zIndex: 1 
  },
  container: {
    flexGrow: 1,
    paddingHorizontal: 20,
    paddingTop: 100,    // Đẩy toàn bộ nội dung xuống dưới để tránh nút 3 gạch
    paddingBottom: 110, // Tránh bị thanh Bottom Tab che mất
  },
  headerContainer: {
    marginBottom: 30,
    alignItems: 'flex-start', // Căn trái đồng bộ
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
  }
});
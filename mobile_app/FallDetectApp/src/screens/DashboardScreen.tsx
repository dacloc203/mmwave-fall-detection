import React, { useState } from 'react';
import { ImageBackground, ScrollView, StyleSheet, Text, View, StatusBar } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import StatusPanel from '../components/StatusPanel';
import GlassCard from '../components/GlassCard';
import { colors } from '../theme/colors';
import AlertModal from '../components/AlertModal';

export default function DashboardScreen() {
  // Dùng useState để chuẩn bị tích hợp MQTT và sửa lỗi TypeScript CFA
  const [isSystemOn, setIsSystemOn] = useState<boolean>(true);
  const [hasFallen, setHasFallen] = useState<boolean>(false);
  const [networkType, setNetworkType] = useState<'WIFI' | 'SIM'>('SIM');

  return (
    <ImageBackground
      source={require('../assets/background.png')}
      style={styles.background}
      resizeMode="cover"
    >
      {/* Lớp phủ làm tối background để nội dung không bị chìm */}
      <View style={styles.overlay}>
        {/* @ts-ignore: Bỏ qua cảnh báo thiếu type của thuộc tính translucent */}
        <StatusBar barStyle="light-content" translucent={true} backgroundColor="transparent" />
        
        <SafeAreaView style={styles.safeArea}>
          <ScrollView contentContainerStyle={styles.container}>
            <View style={styles.headerContainer}>
              <Text style={styles.headerTitle}>Hệ Thống Giám Sát</Text>
              <Text style={styles.headerSubtitle}>Trạng thái thời gian thực</Text>
            </View>

            <StatusPanel
              title="Nguồn Hệ thống"
              statusText={isSystemOn ? "ĐANG BẬT" : "ĐÃ TẮT"}
              statusColor={isSystemOn ? colors.success : colors.danger}
            />

            <StatusPanel
              title="Giám sát Té ngã"
              statusText={hasFallen ? "PHÁT HIỆN NGÃ!" : "BÌNH THƯỜNG"}
              statusColor={hasFallen ? colors.danger : colors.success}
            />

            <StatusPanel
              title="Kết nối Mạng"
              statusText={networkType === 'WIFI' ? "WIFI ỔN ĐỊNH" : "SIM DỰ PHÒNG"}
              statusColor={networkType === 'WIFI' ? colors.success : colors.warning}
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
      </View>

      {/* Thêm Modal Cảnh Báo */}
      <AlertModal 
        visible={hasFallen} 
        onAcknowledge={() => setHasFallen(false)} // Khi bấm xác nhận, tắt cảnh báo
      />
    </ImageBackground>
  );
}

const styles = StyleSheet.create({
  background: {
    flex: 1,
    width: '100%',
  },
  overlay: {
    flex: 1,
    backgroundColor: 'rgba(0, 0, 0, 0.7)', // Lớp kính đen che background
  },
  safeArea: {
    flex: 1,
  },
  container: {
    flexGrow: 1,
    padding: 20,
    paddingTop: 60,
  },
  headerContainer: {
    marginBottom: 40,
    alignItems: 'center',
  },
  headerTitle: {
    fontSize: 28,
    fontWeight: 'bold',
    color: colors.text,
    marginBottom: 8,
  },
  headerSubtitle: {
    fontSize: 16,
    color: colors.textSecondary,
  },
  alertCard: {
    backgroundColor: 'rgba(255, 214, 10, 0.15)',
    borderColor: colors.warning,
  },
  alertText: {
    color: colors.warning,
    fontSize: 15, // Tăng font chữ cảnh báo
    fontWeight: '500',
    lineHeight: 22,
  }
});
import React from 'react';
import { View, Text, StyleSheet, FlatList, Image } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import GlassCard from '../components/GlassCard';
import { colors } from '../theme/colors';

const mockLogs = [
  { id: '1', time: '14:30 - 17/09/2026', message: 'Phát hiện té ngã!', type: 'danger' },
  { id: '2', time: '10:15 - 17/09/2026', message: 'Mất kết nối WiFi, chuyển sang SIM', type: 'warning' },
  { id: '3', time: '08:00 - 17/09/2026', message: 'Hệ thống khởi động', type: 'success' },
];

export default function LogScreen() {
  const renderItem = ({ item }: { item: typeof mockLogs[0] }) => (
    <GlassCard style={styles.logCard}>
      <Text style={styles.timeText}>{item.time}</Text>
      <Text style={[
        styles.messageText, 
        { color: item.type === 'danger' ? colors.danger : item.type === 'warning' ? colors.warning : colors.success }
      ]}>
        {item.message}
      </Text>
    </GlassCard>
  );

  return (
    <View style={styles.background}>
      {/* Watermark Logo đồng bộ góc phải */}
      <Image 
        source={require('../assets/logo.png')} 
        style={styles.watermark} 
        resizeMode="contain"
      />``

      <SafeAreaView style={styles.safeArea}>
        <FlatList
          data={mockLogs}
          keyExtractor={item => item.id}
          contentContainerStyle={styles.container}
          showsVerticalScrollIndicator={false}
          
          // Đưa Header vào trong FlatList để đồng bộ thao tác cuộn và padding
          ListHeaderComponent={
            <View style={styles.headerContainer}>
              <Text style={styles.headerTitle}>Nhật ký hoạt động</Text>
              <Text style={styles.headerSubtitle}>Lịch sử cảnh báo hệ thống</Text>
            </View>
          }
          
          renderItem={renderItem}
        />
      </SafeAreaView>
    </View>
  );
}

const styles = StyleSheet.create({
  background: { 
    flex: 1, 
    backgroundColor: '#F0F2F5', 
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
    paddingHorizontal: 20,
    paddingTop: 100,    // Đẩy nội dung xuống dưới giống Dashboard
    paddingBottom: 110,
  },
  headerContainer: {
    marginBottom: 30,
    alignItems: 'flex-start', // Căn trái đồng bộ
  },
  headerTitle: { 
    fontSize: 28, // Chữ to bằng Dashboard
    fontWeight: 'bold', 
    color: colors.text, 
    marginBottom: 8 
  },
  headerSubtitle: { 
    fontSize: 16, 
    color: colors.textSecondary 
  },
  logCard: { 
    paddingVertical: 20,  // Căn chỉnh khoảng không trong thẻ cho cân đối
    paddingHorizontal: 20,
  },
  timeText: { 
    color: colors.textSecondary, 
    fontSize: 14, // Tăng nhẹ cỡ chữ thời gian
    marginBottom: 6 
  },
  messageText: { 
    fontSize: 18, // Tăng cỡ chữ nội dung chính
    fontWeight: 'bold' 
  }
});
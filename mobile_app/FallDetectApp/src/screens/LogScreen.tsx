import React from 'react';
import { View, Text, StyleSheet, ImageBackground, FlatList } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import GlassCard from '../components/GlassCard';
import { colors } from '../theme/colors';

// Dữ liệu mẫu (sau này sẽ lấy từ AsyncStorage/Redux)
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
    <ImageBackground source={require('../assets/background.png')} style={styles.background} resizeMode="cover">
      <View style={styles.overlay}>
        <SafeAreaView style={styles.safeArea}>
          <Text style={styles.headerTitle}>Nhật ký hoạt động</Text>
          <FlatList
            data={mockLogs}
            keyExtractor={item => item.id}
            renderItem={renderItem}
            contentContainerStyle={styles.listContainer}
          />
        </SafeAreaView>
      </View>
    </ImageBackground>
  );
}

const styles = StyleSheet.create({
  background: { flex: 1, width: '100%' },
  overlay: { flex: 1, backgroundColor: 'rgba(0, 0, 0, 0.7)' },
  safeArea: { flex: 1, paddingHorizontal: 20, paddingTop: 20 },
  headerTitle: { fontSize: 24, fontWeight: 'bold', color: colors.text, marginBottom: 20, textAlign: 'center' },
  listContainer: { paddingBottom: 20 },
  logCard: { paddingVertical: 16, marginBottom: 12 },
  timeText: { color: colors.textSecondary, fontSize: 12, marginBottom: 4 },
  messageText: { fontSize: 16, fontWeight: 'bold' }
});
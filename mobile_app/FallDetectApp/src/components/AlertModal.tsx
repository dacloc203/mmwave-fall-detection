import React from 'react';
import { AppColors } from '../theme/colors';
import { useThemeStyles } from '../theme/useAppTheme';
import { Modal, View, Text, StyleSheet, TouchableOpacity } from 'react-native';


interface AlertModalProps {
  visible: boolean;
  onAcknowledge: () => void;
  busy?: boolean;
  error?: string | null;
}

export default function AlertModal({ visible, onAcknowledge, busy = false, error }: AlertModalProps) {
  const styles = useThemeStyles(createStyles);
  return (
    <Modal visible={visible} transparent={true} animationType="fade" onRequestClose={() => undefined}>
      <View style={styles.container}>
        <View style={styles.alertBox}>
          <Text style={styles.icon}>⚠️</Text>
          <Text style={styles.title}>CẢNH BÁO TÉ NGÃ!</Text>
          <Text style={styles.message}>Hệ thống phát hiện có người vừa té ngã. Vui lòng kiểm tra ngay lập tức!</Text>
          
          {error && <Text accessibilityRole="alert" style={styles.message}>{error}</Text>}
          <TouchableOpacity style={styles.button} onPress={onAcknowledge} disabled={busy} accessibilityRole="button">
            <Text style={styles.buttonText}>{busy ? 'ĐANG XÁC NHẬN…' : 'ĐÃ HIỂU & XÁC NHẬN'}</Text>
          </TouchableOpacity>
        </View>
      </View>
    </Modal>
  );
}

const createStyles = (colors: AppColors) => StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: 'rgba(255, 69, 58, 0.85)', // Nền đỏ mờ
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
  },
  alertBox: {
    backgroundColor: colors.surface,
    padding: 30,
    borderRadius: 20,
    alignItems: 'center',
    width: '100%',
    borderColor: colors.danger,
    borderWidth: 2,
  },
  icon: { fontSize: 50, marginBottom: 10 },
  title: { fontSize: 24, fontWeight: '900', color: colors.danger, marginBottom: 15, textAlign: 'center' },
  message: { fontSize: 16, color: colors.text, textAlign: 'center', marginBottom: 30, lineHeight: 24 },
  button: {
    backgroundColor: colors.danger,
    paddingVertical: 15,
    paddingHorizontal: 30,
    borderRadius: 30,
    width: '100%',
  },
  buttonText: { color: colors.background, fontSize: 16, fontWeight: 'bold', textAlign: 'center' }
});

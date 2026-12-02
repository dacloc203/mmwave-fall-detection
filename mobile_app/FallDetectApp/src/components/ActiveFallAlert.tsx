import React, { useState } from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { useSelector } from 'react-redux';
import { RootState } from '../store/store';
import { acknowledgeFallAlert } from '../services/mqttService';
import AlertModal from './AlertModal';
import { useAppTheme } from '../theme/useAppTheme';

export default function ActiveFallAlert() {
  const { hasFallen, pendingAlertAcknowledgement } = useSelector((state: RootState) => state.system);
  const { colors } = useAppTheme();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const acknowledge = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try { await acknowledgeFallAlert(); }
    catch (failure) {
      setError(failure instanceof Error && failure.message === 'alert-id-pending'
        ? 'Đang chờ đồng bộ mã cảnh báo. Vui lòng kiểm tra kết nối và xác nhận lại.'
        : 'Chưa lưu được xác nhận. Vui lòng thử lại.');
    }
    finally { setBusy(false); }
  };
  return <>
    <AlertModal visible={hasFallen} onAcknowledge={acknowledge} busy={busy} error={error} />
    {pendingAlertAcknowledgement && !hasFallen &&
      <View style={[styles.pending, { backgroundColor: colors.surface }]} accessibilityRole="alert">
        <Text style={{ color: colors.text }}>Đã xác nhận trên điện thoại. Đang chờ máy chủ nhận xác nhận để dừng cảnh báo trên các thiết bị.</Text>
      </View>}
  </>;
}

const styles = StyleSheet.create({ pending: { position: 'absolute', left: 16, right: 16, bottom: 24, padding: 12, borderRadius: 12 } });

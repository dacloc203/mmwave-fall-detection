import React, { useEffect, useState } from 'react';
import { AppState, Modal, Platform, ScrollView, StyleSheet, Switch, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useSelector } from 'react-redux';
import Icon from 'react-native-vector-icons/Ionicons';
import notifee, { AuthorizationStatus } from '@notifee/react-native';
import { RootState, updateAppSettings } from '../store/store';
import { ALERT_CHANNEL_ID, displayAlertNotification, openAlertSoundSettings, syncNotificationSubscription } from '../services/notifications';
import { AppColors } from '../theme/colors';
import { useAppTheme, useThemeStyles } from '../theme/useAppTheme';

async function notificationsBlocked() {
  const permission = await notifee.getNotificationSettings();
  const channelBlocked = Platform.OS === 'android' ? await notifee.isChannelBlocked(ALERT_CHANNEL_ID) : false;
  return permission.authorizationStatus === AuthorizationStatus.DENIED || channelBlocked;
}

export default function SettingsScreen() {
  const { colors } = useAppTheme();
  const styles = useThemeStyles(createStyles);
  const settings = useSelector((state: RootState) => state.settings);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [osBlocked, setOsBlocked] = useState(false);
  const [about, setAbout] = useState(false);

  useEffect(() => {
    let mounted = true;
    const refresh = async () => {
      try {
        const blocked = await notificationsBlocked();
        if (mounted) setOsBlocked(blocked);
      } catch { if (mounted) setMessage('Chưa kiểm tra được quyền thông báo.'); }
    };
    void refresh();
    const listener = AppState.addEventListener('change', state => { if (state === 'active') void refresh(); });
    return () => { mounted = false; listener.remove(); };
  }, []);

  const toggleNotifications = async (enabled: boolean) => {
    setBusy(true);
    setMessage(null);
    let saved = false;
    try {
      await updateAppSettings({ notificationsEnabled: enabled });
      saved = true;
      await syncNotificationSubscription(enabled);
      setOsBlocked(await notificationsBlocked());
    } catch {
      setMessage(saved ? 'Đã lưu lựa chọn. Chưa cập nhật được nhận thông báo; hãy thử lại khi có mạng.' : 'Không lưu được cài đặt. Hãy thử lại.');
    } finally { setBusy(false); }
  };
  const chooseTheme = async (theme: 'light' | 'dark') => {
    try { await updateAppSettings({ theme }); setMessage(null); }
    catch { setMessage('Không lưu được chủ đề. Hãy thử lại.'); }
  };
  const soundSettings = async () => {
    try { await openAlertSoundSettings(); }
    catch { setMessage('Không mở được cài đặt âm thanh.'); }
  };
  const preview = async () => {
    try {
      const shown = await displayAlertNotification({ title: 'Kiểm tra âm thanh', body: 'Đây là thông báo kiểm tra từ FallDetect.' }, 'settings-preview');
      if (!shown) setMessage('Hãy bật thông báo để nghe thử.');
    } catch { setMessage('Không phát được thông báo kiểm tra.'); }
  };

  return (
    <SafeAreaView style={styles.background}>
      <ScrollView contentContainerStyle={styles.content}>
        <Text style={styles.title}>Cài đặt hệ thống</Text>
        <Text style={styles.description}>Tùy chỉnh trải nghiệm sử dụng FallDetect.</Text>

        <Text style={styles.sectionTitle}>Thông báo</Text>
        <View style={styles.card}>
          <View style={styles.row}>
            <View style={styles.rowText}>
              <Text style={styles.label}>Thông báo đẩy</Text>
              <Text style={styles.detail}>Nhận cảnh báo khi phát hiện té ngã.</Text>
            </View>
            <Switch accessibilityLabel="Thông báo đẩy" value={settings.notificationsEnabled}
              disabled={busy || !settings.loaded} onValueChange={value => { void toggleNotifications(value); }}
              trackColor={{ false: colors.border, true: colors.success }} thumbColor="#FFFFFF" />
          </View>
          <Text style={styles.detail}>Nhật ký và cảnh báo trên trang giám sát vẫn được cập nhật khi tắt thông báo đẩy.</Text>
          {osBlocked && <View style={styles.notice}>
            <Text style={styles.label}>Android đang chặn thông báo.</Text>
            <TouchableOpacity accessibilityRole="button" onPress={() => { void notifee.openNotificationSettings().catch(() => setMessage('Không mở được cài đặt thông báo.')); }}>
              <Text style={styles.link}>Mở quyền thông báo</Text>
            </TouchableOpacity>
          </View>}
          <TouchableOpacity accessibilityRole="button" disabled={busy} style={styles.linkRow} onPress={() => { void toggleNotifications(settings.notificationsEnabled); }}>
            <Text style={styles.link}>{busy ? 'Đang cập nhật…' : 'Cập nhật nhận thông báo'}</Text>
          </TouchableOpacity>
        </View>

        <Text style={styles.sectionTitle}>Âm thanh thông báo</Text>
        <View style={styles.card}>
          <TouchableOpacity accessibilityRole="button" accessibilityLabel="Tùy chỉnh âm thanh thông báo" style={styles.row} onPress={() => { void soundSettings(); }}>
            <Icon name="musical-notes-outline" size={24} color={colors.success} />
            <View style={styles.rowText}>
              <Text style={styles.label}>Chọn âm thanh cảnh báo</Text>
              <Text style={styles.detail}>Chọn chuông, rung hoặc im lặng trong cài đặt thông báo của {Platform.OS === 'android' ? 'Android' : 'thiết bị'}.</Text>
            </View>
            <Icon name="chevron-forward" size={20} color={colors.muted} />
          </TouchableOpacity>
          <TouchableOpacity accessibilityRole="button" disabled={!settings.notificationsEnabled || osBlocked || busy} onPress={() => { void preview(); }} style={styles.linkRow}>
            <Text style={[styles.link, (!settings.notificationsEnabled || osBlocked) && styles.disabled]}>Gửi thông báo nghe thử</Text>
          </TouchableOpacity>
        </View>

        <Text style={styles.sectionTitle}>Giao diện</Text>
        <View style={styles.card}>
          <Text style={styles.label}>Chủ đề</Text>
          <View style={styles.themeRow}>
            {(['light', 'dark'] as const).map(mode => <TouchableOpacity key={mode}
              accessibilityRole="radio" accessibilityState={{ checked: settings.theme === mode }}
              accessibilityLabel={mode === 'light' ? 'Chủ đề sáng' : 'Chủ đề tối'}
              style={[styles.themeOption, settings.theme === mode && styles.selected]} onPress={() => { void chooseTheme(mode); }}>
              <Icon name={mode === 'light' ? 'sunny-outline' : 'moon-outline'} size={24} color={colors.text} />
              <Text style={styles.label}>{mode === 'light' ? 'Sáng' : 'Tối'}</Text>
              {settings.theme === mode && <Icon name="checkmark-circle" size={18} color={colors.success} />}
            </TouchableOpacity>)}
          </View>
        </View>

        <TouchableOpacity accessibilityRole="button" accessibilityLabel="Giới thiệu về ứng dụng" style={[styles.card, styles.row]} onPress={() => setAbout(true)}>
          <Icon name="information-circle-outline" size={26} color={colors.success} />
          <Text style={[styles.label, styles.rowText]}>Giới thiệu về ứng dụng</Text>
          <Icon name="chevron-forward" size={20} color={colors.muted} />
        </TouchableOpacity>
        {settings.storageError && <Text style={styles.error}>Chưa đọc hoặc lưu được cài đặt trên điện thoại.</Text>}
        {message && <Text accessibilityRole="alert" style={styles.error}>{message}</Text>}
      </ScrollView>

      <Modal transparent visible={about} animationType="fade" onRequestClose={() => setAbout(false)}>
        <View style={styles.modalOverlay}>
          <View style={styles.card}>
            <Icon name="shield-checkmark-outline" size={48} color={colors.success} />
            <Text style={styles.title}>FallDetect</Text>
            <Text style={styles.label}>Giám sát và cảnh báo té ngã</Text>
            <Text style={styles.aboutText}>Ứng dụng kết nối hệ thống radar XM125 và Raspberry Pi để theo dõi trạng thái, nhận cảnh báo té ngã và xem lịch sử hoạt động.</Text>
            <Text style={styles.aboutText}>Dữ liệu được đồng bộ qua máy chủ AWS. Thông báo cảnh báo được gửi đến điện thoại qua Firebase.</Text>
            <TouchableOpacity accessibilityRole="button" accessibilityLabel="Đóng giới thiệu" onPress={() => setAbout(false)} style={styles.closeButton}><Text style={styles.closeText}>Đóng</Text></TouchableOpacity>
          </View>
        </View>
      </Modal>
    </SafeAreaView>
  );
}

const createStyles = (colors: AppColors) => StyleSheet.create({
  background: { flex: 1, backgroundColor: colors.background },
  content: { paddingTop: 90, paddingHorizontal: 20, paddingBottom: 40 },
  title: { fontSize: 27, fontWeight: 'bold', color: colors.text, marginBottom: 8 },
  description: { color: colors.textSecondary, fontSize: 15, marginBottom: 22 },
  sectionTitle: { color: colors.textSecondary, fontSize: 14, fontWeight: '700', marginBottom: 10, marginTop: 12 },
  card: { padding: 18, backgroundColor: colors.surface, borderRadius: 20, marginBottom: 16, borderWidth: 1, borderColor: colors.border },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  rowText: { flex: 1 },
  label: { fontSize: 16, fontWeight: '600', color: colors.text },
  detail: { fontSize: 13, lineHeight: 20, color: colors.textSecondary, marginTop: 6 },
  link: { color: colors.success, fontWeight: '600', fontSize: 14 },
  linkRow: { marginTop: 16, paddingVertical: 8 },
  notice: { backgroundColor: colors.warningBackground, borderRadius: 12, padding: 12, marginTop: 14, gap: 8 },
  themeRow: { flexDirection: 'row', gap: 12, marginTop: 14 },
  themeOption: { flex: 1, minHeight: 70, padding: 12, borderRadius: 14, borderWidth: 1, borderColor: colors.border, alignItems: 'center', gap: 6 },
  selected: { backgroundColor: colors.selected, borderColor: colors.success },
  disabled: { color: colors.muted, opacity: 0.6 },
  error: { color: colors.danger, marginBottom: 12, lineHeight: 21 },
  modalOverlay: { flex: 1, justifyContent: 'center', backgroundColor: colors.overlay, padding: 24 },
  aboutText: { fontSize: 15, lineHeight: 23, color: colors.text, marginTop: 14 },
  closeButton: { marginTop: 22, backgroundColor: colors.success, borderRadius: 14, padding: 14, alignItems: 'center' },
  closeText: { color: colors.background, fontWeight: 'bold', fontSize: 16 },
});

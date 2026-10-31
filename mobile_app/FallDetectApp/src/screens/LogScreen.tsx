import React, { useState } from 'react';
import { View, Text, StyleSheet, ScrollView, Image, TouchableOpacity, Modal, TouchableWithoutFeedback } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { BlurView } from '@react-native-community/blur';
import Icon from 'react-native-vector-icons/Ionicons';
import { useSelector, useDispatch } from 'react-redux';
import { RootState } from '../store/store';
import { syncHistory } from '../services/historySync';
import { deleteLogs } from '../store/systemSlice';
import { usesServerHistory } from '../config/historyApi';
import { formatLogTime, visibleLogs } from '../services/logOrder';
import { AppColors } from '../theme/colors';
import { useAppTheme, useThemeStyles } from '../theme/useAppTheme';

export default function LogScreen() {
  const { colors, dark } = useAppTheme();
  const styles = useThemeStyles(createStyles);
  const dispatch = useDispatch();
  
  // 1. Rút danh sách log thực tế từ Redux Store
  const { logs: storedLogs, historyLoaded, historyError, serverSync, lastServerSync, lastServerSyncClock } = useSelector((state: RootState) => state.system);
  const serverHistory = usesServerHistory();
  const logs = visibleLogs(storedLogs, serverHistory);
  
  // 2. Quản lý danh sách các ID đang được chọn
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  
  // 3. Quản lý Modal xác nhận xóa
  const [isDeleteModalVisible, setDeleteModalVisible] = useState(false);

  // Hàm chọn/bỏ chọn 1 mục
  const toggleSelection = (id: string) => {
    if (!historyLoaded) return;
    setSelectedIds(prev => 
      prev.includes(id) ? prev.filter(item => item !== id) : [...prev, id]
    );
  };

  // Hàm chọn tất cả / bỏ chọn tất cả
  const toggleSelectAll = () => {
    if (!historyLoaded) return;
    if (selectedIds.length === logs.length && logs.length > 0) {
      setSelectedIds([]); // Nếu đang chọn hết thì bỏ chọn
    } else {
      setSelectedIds(logs.map(log => log.id)); // Chọn tất cả
    }
  };

  // Hàm thực hiện xóa thông qua Redux
  const confirmDelete = () => {
    if (!historyLoaded) return;
    dispatch(deleteLogs(selectedIds)); // Đẩy mảng ID cần xóa lên Redux xử lý
    setSelectedIds([]); // Xóa xong thì làm rỗng mảng chọn
    setDeleteModalVisible(false);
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
        <View style={styles.container}>
          
          <View style={styles.headerContainer}>
            <Text style={styles.headerTitle}>Nhật ký hoạt động</Text>
            <Text style={styles.headerSubtitle}>Lịch sử cảnh báo hệ thống</Text>
            <Text style={{ color: colors.textSecondary }}>{
              lastServerSync !== null ? `Đã đồng bộ (giờ ${lastServerSyncClock === 'server' ? 'máy chủ' : 'thiết bị'}): ${formatLogTime(lastServerSync)}` :
              serverSync === 'unconfigured' ? 'Lịch sử đang lưu trên điện thoại' :
              serverSync === 'syncing' ? 'Đang đồng bộ lịch sử máy chủ…' :
              serverSync === 'auth-required' ? 'Chưa xác thực được với máy chủ lịch sử' :
              serverSync === 'error' ? 'Chưa đồng bộ được máy chủ; nhật ký trên máy vẫn được giữ' :
              'Chưa có lần đồng bộ thành công'
            }</Text>
            {serverSync !== 'unconfigured' && <TouchableOpacity
              accessibilityRole="button"
              disabled={serverSync === 'syncing'}
              onPress={() => { void syncHistory(); }}
            ><Text style={{ color: colors.success }}>Đồng bộ lại</Text></TouchableOpacity>}
            {!historyLoaded && <Text style={{ color: colors.textSecondary }}>Đang tải nhật ký…</Text>}
            {historyError && <Text style={{ color: colors.danger }}>Không thể đọc hoặc lưu một số nhật ký. Hãy kiểm tra bộ nhớ điện thoại.</Text>}
          </View>

          <View style={styles.logBoxContainer}>
            <BlurView
              style={StyleSheet.absoluteFill}
              blurType={dark ? 'dark' : 'light'}
              blurAmount={15}
              reducedTransparencyFallbackColor={colors.surface}
            />
            
            <View style={styles.logBoxOverlay}>
              <ScrollView 
                contentContainerStyle={styles.scrollContent}
                showsVerticalScrollIndicator={true}
              >
                {logs.length === 0 ? (
                  <Text style={styles.emptyText}>Không có nhật ký nào</Text>
                ) : (
                  logs.map((item, index) => {
                    const isSelected = selectedIds.includes(item.id);
                    // Đổi màu đỏ nếu là cảnh báo té ngã (type: 'danger' từ MQTT Service), nếu không giữ màu đen
                    const isDanger = item.type === 'danger'; 
                    
                    return (
                      <TouchableOpacity 
                        key={item.id} 
                        style={[styles.logRow, index !== logs.length - 1 && styles.borderBottom]}
                        activeOpacity={0.7}
                        onPress={() => toggleSelection(item.id)}
                      >
                        <Icon 
                          name={isSelected ? "checkbox" : "square-outline"} 
                          size={22} 
                          color={isSelected ? "#007AFF" : "#A0A0A0"} 
                          style={styles.checkboxIcon}
                        />
                        <View style={styles.activityColumn}>
                          <Text
                            style={[
                              styles.activityText,
                              isSelected && { color: colors.success },
                              (!isSelected && isDanger) && { color: colors.danger },
                              (!isSelected && item.kind === 'availability_changed' && item.type === 'warning') && { color: colors.warningText }
                            ]}
                            numberOfLines={item.kind === 'availability_changed' ? 4 : 2}
                          >
                            {item.message}
                          </Text>
                          {item.kind === 'network_request' && <Text style={styles.requestText}>
                            Yêu cầu trên điện thoại · {item.timeBasis === 'server-estimate' ? 'giờ tham chiếu máy chủ' : 'giờ thiết bị'}
                          </Text>}
                        </View>
                        <Text style={styles.timeText}>
                          {item.createdAt !== undefined ? formatLogTime(item.createdAt) : item.time}
                        </Text>
                      </TouchableOpacity>
                    );
                  })
                )}
              </ScrollView>
            </View>
          </View>

          <View style={styles.actionButtonsContainer}>
            <TouchableOpacity 
              style={styles.actionBtn} 
              activeOpacity={0.7} 
              onPress={toggleSelectAll}
            >
              <Icon name="checkmark-done-outline" size={20} color={colors.text} />
              <Text style={styles.actionBtnText}>
                {selectedIds.length === logs.length && logs.length > 0 ? "Bỏ chọn" : "Chọn tất cả"}
              </Text>
            </TouchableOpacity>

            <TouchableOpacity 
              style={[styles.actionBtn, styles.deleteBtn, selectedIds.length === 0 && styles.disabledBtn]} 
              activeOpacity={0.7} 
              onPress={() => setDeleteModalVisible(true)}
              disabled={selectedIds.length === 0}
            >
              <Icon name="trash-outline" size={20} color={selectedIds.length === 0 ? colors.muted : colors.background} />
              <Text style={[styles.actionBtnText, { color: selectedIds.length === 0 ? colors.muted : colors.background }]}>
                Xóa ({selectedIds.length})
              </Text>
            </TouchableOpacity>
          </View>

        </View>
      </SafeAreaView>

      <Modal
        visible={isDeleteModalVisible}
        transparent={true}
        animationType="fade"
        onRequestClose={() => setDeleteModalVisible(false)}
      >
        <TouchableWithoutFeedback onPress={() => setDeleteModalVisible(false)}>
          <View style={styles.modalOverlay}>
            <BlurView style={StyleSheet.absoluteFill} blurType="dark" blurAmount={5} reducedTransparencyFallbackColor={colors.overlay} />
            
            <TouchableWithoutFeedback>
              <View style={styles.modalContent}>
                <Text style={styles.modalTitle}>Xác nhận xóa</Text>
                <Text style={styles.modalMessage}>
                  Bạn có chắc chắn muốn xóa {selectedIds.length} nhật ký đã chọn? Hành động này không thể hoàn tác.
                </Text>
                
                <View style={styles.modalButtons}>
                  <TouchableOpacity style={styles.cancelBtn} onPress={() => setDeleteModalVisible(false)}>
                    <Text style={styles.cancelBtnText}>Hủy</Text>
                  </TouchableOpacity>
                  
                  <TouchableOpacity style={styles.confirmDeleteBtn} onPress={confirmDelete}>
                    <Text style={styles.confirmDeleteBtnText}>Xóa ngay</Text>
                  </TouchableOpacity>
                </View>
              </View>
            </TouchableWithoutFeedback>
          </View>
        </TouchableWithoutFeedback>
      </Modal>

    </View>
  );
}

const createStyles = (colors: AppColors) => StyleSheet.create({
  background: { 
    flex: 1, 
    backgroundColor: colors.background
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
    flex: 1,
    paddingHorizontal: 20,
    paddingTop: 100,
    paddingBottom: 110,
  },
  headerContainer: {
    marginBottom: 20,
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
  logBoxContainer: {
    flex: 1,                
    borderRadius: 24,
    overflow: 'hidden',
    elevation: 4,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.1,
    shadowRadius: 8,
    marginBottom: 20,       
  },
  logBoxOverlay: {
    flex: 1,
    backgroundColor: colors.logOverlay,
  },
  scrollContent: {
    padding: 20,
  },
  emptyText: {
    textAlign: 'center',
    color: colors.textSecondary,
    marginTop: 40,
    fontStyle: 'italic',
  },
  logRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 16,
  },
  borderBottom: {
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  checkboxIcon: {
    marginRight: 12,         
  },
  activityColumn: {
    flex: 1,
    paddingRight: 15,
  },
  requestText: {
    fontSize: 11,
    color: colors.textSecondary,
    marginTop: 4,
  },
  activityText: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.text,
  },
  timeText: {
    fontSize: 13,
    fontWeight: '400',
    color: colors.textSecondary,
    textAlign: 'right',
  },
  actionButtonsContainer: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    gap: 12,                
  },
  actionBtn: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.surface,
    paddingVertical: 14,
    borderRadius: 16,
    elevation: 2,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.1,
    shadowRadius: 4,
  },
  deleteBtn: {
    backgroundColor: colors.danger,
  },
  disabledBtn: {
    backgroundColor: colors.border,
    elevation: 0,
  },
  actionBtnText: {
    fontSize: 15,
    fontWeight: 'bold',
    color: colors.text,
    marginLeft: 8,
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
    elevation: 10,
  },
  modalTitle: {
    fontSize: 20,
    fontWeight: 'bold',
    color: colors.danger,
    marginBottom: 10,
    textAlign: 'center',
  },
  modalMessage: {
    fontSize: 15,
    color: colors.text,
    textAlign: 'center',
    marginBottom: 24,
    lineHeight: 22,
  },
  modalButtons: {
    flexDirection: 'row',
    gap: 12,
  },
  cancelBtn: {
    flex: 1,
    backgroundColor: colors.background,
    paddingVertical: 14,
    borderRadius: 12,
    alignItems: 'center',
  },
  cancelBtnText: {
    fontSize: 16,
    fontWeight: 'bold',
    color: colors.textSecondary,
  },
  confirmDeleteBtn: {
    flex: 1,
    backgroundColor: colors.danger,
    paddingVertical: 14,
    borderRadius: 12,
    alignItems: 'center',
  },
  confirmDeleteBtnText: {
    fontSize: 16,
    fontWeight: 'bold',
    color: colors.surface,
  }
});

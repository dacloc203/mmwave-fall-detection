import React, { useState } from 'react';
import { View, Text, StyleSheet, ScrollView, Image, TouchableOpacity, Modal, TouchableWithoutFeedback } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { BlurView } from '@react-native-community/blur';
import Icon from 'react-native-vector-icons/Ionicons';

// Dữ liệu mẫu ban đầu
const initialLogs = [
  { id: '1', time: '14:30 - 17/09', message: 'Phát hiện té ngã!' },
  { id: '2', time: '10:15 - 17/09', message: 'Mất kết nối WiFi, chuyển sang SIM' },
  { id: '3', time: '08:00 - 17/09', message: 'Hệ thống khởi động' },
  { id: '4', time: '07:55 - 17/09', message: 'Kết nối thành công với cảm biến' },
  { id: '5', time: '07:50 - 17/09', message: 'Bật nguồn hệ thống' },
  { id: '6', time: '22:00 - 16/09', message: 'Hệ thống tắt' },
  { id: '7', time: '18:15 - 16/09', message: 'Cập nhật Firmware v1.2' },
  { id: '8', time: '08:00 - 16/09', message: 'Hệ thống khởi động' },
  { id: '9', time: '07:55 - 16/09', message: 'Kết nối thành công với cảm biến' },
  { id: '10', time: '07:50 - 16/09', message: 'Bật nguồn hệ thống' },
];

export default function LogScreen() {
  // 1. Quản lý danh sách log (để có thể xóa)
  const [logs, setLogs] = useState(initialLogs);
  
  // 2. Quản lý danh sách các ID đang được chọn
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  
  // 3. Quản lý Modal xác nhận xóa
  const [isDeleteModalVisible, setDeleteModalVisible] = useState(false);

  // Hàm chọn/bỏ chọn 1 mục
  const toggleSelection = (id: string) => {
    setSelectedIds(prev => 
      prev.includes(id) ? prev.filter(item => item !== id) : [...prev, id]
    );
  };

  // Hàm chọn tất cả / bỏ chọn tất cả
  const toggleSelectAll = () => {
    if (selectedIds.length === logs.length && logs.length > 0) {
      setSelectedIds([]); // Nếu đang chọn hết thì bỏ chọn
    } else {
      setSelectedIds(logs.map(log => log.id)); // Chọn tất cả
    }
  };

  // Hàm thực hiện xóa
  const confirmDelete = () => {
    setLogs(prev => prev.filter(log => !selectedIds.includes(log.id)));
    setSelectedIds([]); // Xóa xong thì làm rỗng mảng chọn
    setDeleteModalVisible(false);
  };

  return (
    <View style={styles.background}>
      {/* Cụm Logo ở góc phải trên */}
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
          </View>

          {/* KHỐI HỘP THỐNG NHẤT (LOG BOX) */}
          <View style={styles.logBoxContainer}>
            <BlurView
              style={StyleSheet.absoluteFill}
              blurType="light"
              blurAmount={15}
              reducedTransparencyFallbackColor="#E5E5EA"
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
                    return (
                      <TouchableOpacity 
                        key={item.id} 
                        style={[styles.logRow, index !== logs.length - 1 && styles.borderBottom]}
                        activeOpacity={0.7}
                        onPress={() => toggleSelection(item.id)} // Bấm vào dòng để chọn
                      >
                        {/* Ô Checkbox */}
                        <Icon 
                          name={isSelected ? "checkbox" : "square-outline"} 
                          size={22} 
                          color={isSelected ? "#007AFF" : "#A0A0A0"} 
                          style={styles.checkboxIcon}
                        />
                        <Text style={[styles.activityText, isSelected && { color: '#007AFF' }]} numberOfLines={2}>
                          {item.message}
                        </Text>
                        <Text style={styles.timeText}>
                          {item.time}
                        </Text>
                      </TouchableOpacity>
                    );
                  })
                )}
              </ScrollView>
            </View>
          </View>

          {/* KHU VỰC 2 NÚT NHẤN BÊN DƯỚI */}
          <View style={styles.actionButtonsContainer}>
            {/* Nút Chọn tất cả */}
            <TouchableOpacity 
              style={styles.actionBtn} 
              activeOpacity={0.7} 
              onPress={toggleSelectAll}
            >
              <Icon name="checkmark-done-outline" size={20} color="#2C3E50" />
              <Text style={styles.actionBtnText}>
                {selectedIds.length === logs.length && logs.length > 0 ? "Bỏ chọn" : "Chọn tất cả"}
              </Text>
            </TouchableOpacity>

            {/* Nút Xóa (Đổi màu xám nếu không chọn mục nào) */}
            <TouchableOpacity 
              style={[styles.actionBtn, styles.deleteBtn, selectedIds.length === 0 && styles.disabledBtn]} 
              activeOpacity={0.7} 
              onPress={() => setDeleteModalVisible(true)}
              disabled={selectedIds.length === 0} // Khóa nút nếu chưa chọn log
            >
              <Icon name="trash-outline" size={20} color={selectedIds.length === 0 ? "#95A5A6" : "#FFFFFF"} />
              <Text style={[styles.actionBtnText, { color: selectedIds.length === 0 ? "#95A5A6" : "#FFFFFF" }]}>
                Xóa ({selectedIds.length})
              </Text>
            </TouchableOpacity>
          </View>

        </View>
      </SafeAreaView>

      {/* MODAL XÁC NHẬN XÓA */}
      <Modal
        visible={isDeleteModalVisible}
        transparent={true}
        animationType="fade"
        onRequestClose={() => setDeleteModalVisible(false)}
      >
        <TouchableWithoutFeedback onPress={() => setDeleteModalVisible(false)}>
          <View style={styles.modalOverlay}>
            <BlurView style={StyleSheet.absoluteFill} blurType="dark" blurAmount={5} reducedTransparencyFallbackColor="rgba(0,0,0,0.6)" />
            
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

const styles = StyleSheet.create({
  background: { 
    flex: 1, 
    backgroundColor: '#F0F2F5' 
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
    color: '#000000',
    marginBottom: 8 
  },
  headerSubtitle: { 
    fontSize: 16, 
    color: 'rgba(0, 0, 0, 0.5)' 
  },
  
  /* --- STYLES CHO KHỐI LOG BOX --- */
  logBoxContainer: {
    flex: 1,                 // Tự giãn lấy khoảng trống còn lại
    borderRadius: 24,
    overflow: 'hidden',
    elevation: 4,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.1,
    shadowRadius: 8,
    marginBottom: 20,        // Tạo khoảng trống dưới đáy cho 2 nút nhấn
  },
  logBoxOverlay: {
    flex: 1,
    backgroundColor: 'rgba(230, 230, 235, 0.45)',
  },
  scrollContent: {
    padding: 20,
  },
  emptyText: {
    textAlign: 'center',
    color: 'rgba(0,0,0,0.5)',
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
    borderBottomColor: 'rgba(0, 0, 0, 0.08)',
  },
  checkboxIcon: {
    marginRight: 12,         // Khoảng cách từ ô vuông đến chữ
  },
  activityText: {
    flex: 1,
    fontSize: 15,
    fontWeight: '600',
    color: '#000000',
    paddingRight: 15,
  },
  timeText: {
    fontSize: 13,
    fontWeight: '400',
    color: 'rgba(0, 0, 0, 0.45)',
    textAlign: 'right',
  },

  /* --- STYLES CHO 2 NÚT CHỨC NĂNG --- */
  actionButtonsContainer: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    gap: 12,                 // Khoảng cách giữa 2 nút
  },
  actionBtn: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#FFFFFF',
    paddingVertical: 14,
    borderRadius: 16,
    elevation: 2,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.1,
    shadowRadius: 4,
  },
  deleteBtn: {
    backgroundColor: '#E74C3C', // Nút xóa màu đỏ
  },
  disabledBtn: {
    backgroundColor: '#E0E0E0', // Xám mờ khi không có mục nào được chọn
    elevation: 0,
  },
  actionBtnText: {
    fontSize: 15,
    fontWeight: 'bold',
    color: '#2C3E50',
    marginLeft: 8,
  },

  /* --- STYLES CHO MODAL XÓA --- */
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
    elevation: 10,
  },
  modalTitle: {
    fontSize: 20,
    fontWeight: 'bold',
    color: '#E74C3C',        // Tiêu đề màu đỏ cảnh báo
    marginBottom: 10,
    textAlign: 'center',
  },
  modalMessage: {
    fontSize: 15,
    color: '#2C3E50',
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
    backgroundColor: '#F0F2F5',
    paddingVertical: 14,
    borderRadius: 12,
    alignItems: 'center',
  },
  cancelBtnText: {
    fontSize: 16,
    fontWeight: 'bold',
    color: '#7F8C8D',
  },
  confirmDeleteBtn: {
    flex: 1,
    backgroundColor: '#E74C3C',
    paddingVertical: 14,
    borderRadius: 12,
    alignItems: 'center',
  },
  confirmDeleteBtnText: {
    fontSize: 16,
    fontWeight: 'bold',
    color: '#FFFFFF',
  }
});
import React from 'react';
import { View, Text, StyleSheet, TouchableOpacity } from 'react-native'; // Thêm TouchableOpacity
import Icon from 'react-native-vector-icons/Ionicons';
import GlassCard from './GlassCard';

interface StatusPanelProps {
  title: string;
  subtitle: string;
  statusText: string;
  statusColor: string;
  iconName: string;
  iconLabel: string;
  onPress?: () => void; // Khai báo thêm thuộc tính onPress (có dấu ? nghĩa là không bắt buộc)
}

export default function StatusPanel({ title, subtitle, statusText, statusColor, iconName, iconLabel, onPress }: StatusPanelProps) {
  
  // Đóng gói nội dung bên trong lại
  const Content = (
    <View style={styles.container}>
      <View style={styles.iconBox}>
        <Icon name={iconName} size={28} color="#A0A0A0" />
        <Text style={styles.iconMiniText}>{iconLabel}</Text>
      </View>
      <View style={styles.textContainer}>
        <Text style={styles.title}>{title}</Text>
        <Text style={styles.subtitle}>{subtitle}</Text>
      </View>
      <View style={styles.btnDarkShadow}>
        <View style={styles.btnLightShadow}>
          <View style={styles.btnInner}>
            <Text style={[styles.statusText, { color: statusColor }]}>{statusText}</Text>
          </View>
        </View>
      </View>
    </View>
  );

  return (
    <GlassCard>
      {/* Nếu có truyền lệnh onPress thì bọc TouchableOpacity, nếu không thì hiện bình thường */}
      {onPress ? (
        <TouchableOpacity activeOpacity={0.6} onPress={onPress}>
          {Content}
        </TouchableOpacity>
      ) : (
        Content
      )}
    </GlassCard>
  );
}
const NEO_BG = '#F0F2F5';

const styles = StyleSheet.create({
  container: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  iconBox: {
    width: 65,
    height: 65,
    backgroundColor: '#1E1E1E', // Khối đen bo tròn
    borderRadius: 20,
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 16,
  },
  iconMiniText: {
    color: '#A0A0A0',
    fontSize: 10,
    marginTop: 2,
    fontWeight: '500',
  },
  textContainer: {
    flex: 1,
    justifyContent: 'center',
  },
  title: {
    fontSize: 18,
    fontWeight: 'bold',
    color: '#2C3E50',
    marginBottom: 4,
  },
  subtitle: {
    fontSize: 13,
    color: '#7F8C8D',
  },
  
  /* --- Bố cục Nút bấm nổi --- */
  btnDarkShadow: {
    backgroundColor: NEO_BG,
    borderRadius: 12,
    shadowColor: '#A6B4C8',
    shadowOffset: { width: 3, height: 3 },
    shadowOpacity: 0.5,
    shadowRadius: 5,
    elevation: 3,
  },
  btnLightShadow: {
    backgroundColor: NEO_BG,
    borderRadius: 12,
    shadowColor: '#FFFFFF',
    shadowOffset: { width: -3, height: -3 },
    shadowOpacity: 0.9,
    shadowRadius: 5,
  },
  btnInner: {
    backgroundColor: NEO_BG,
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: 12,
  },
  statusText: {
    fontSize: 13,
    fontWeight: 'bold',
  }
});
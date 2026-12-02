import React from 'react';
import { AppColors } from '../theme/colors';
import { useAppTheme, useThemeStyles } from '../theme/useAppTheme';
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
  const { colors } = useAppTheme();
  const styles = useThemeStyles(createStyles);
  
  // Đóng gói nội dung bên trong lại
  const Content = (
    <View style={styles.container}>
      <View style={styles.iconBox}>
        <Icon name={iconName} size={28} color={colors.iconText} />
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


const createStyles = (colors: AppColors) => StyleSheet.create({
  container: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  iconBox: {
    width: 65,
    height: 65,
    backgroundColor: colors.iconBackground, // Khối đen bo tròn
    borderRadius: 20,
    justifyContent: 'center',
    alignItems: 'center',
    marginRight: 16,
  },
  iconMiniText: {
    color: colors.iconText,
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
    color: colors.text,
    marginBottom: 4,
  },
  subtitle: {
    fontSize: 13,
    color: colors.textSecondary,
  },
  
  /* --- Bố cục Nút bấm nổi --- */
  btnDarkShadow: {
    backgroundColor: colors.card,
    borderRadius: 12,
    shadowColor: colors.shadow,
    shadowOffset: { width: 3, height: 3 },
    shadowOpacity: 0.5,
    shadowRadius: 5,
    elevation: 3,
  },
  btnLightShadow: {
    backgroundColor: colors.card,
    borderRadius: 12,
    shadowColor: colors.highlight,
    shadowOffset: { width: -3, height: -3 },
    shadowOpacity: 0.9,
    shadowRadius: 5,
  },
  btnInner: {
    backgroundColor: colors.card,
    paddingVertical: 10,
    paddingHorizontal: 14,
    borderRadius: 12,
  },
  statusText: {
    fontSize: 13,
    fontWeight: 'bold',
  }
});